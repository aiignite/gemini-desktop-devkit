#!/usr/bin/env python3
"""
dev_turbo_v2.py — Gemini 1M+ Long-Context & Cloud VM Patch-Bridge Extensions for dev_turbo.py.

Provides four focused primitives designed specifically for Gemini Desktop Task Mode + Cloud VM:
  - `resolve_devkit_home`: 3-tier portable devkit root resolution (env -> ~/.gemini-devkit -> repo -> self)
  - `build_domain_pack`: byte-deterministic full-source domain packer (1-2 hop imports + tests, KV-Cache friendly)
  - `apply_unified_patch`: atomic `git apply --check` + post-apply Python/JSON syntax validation with rollback
  - `tick_task_file`: <10ms checklist updater (`- [x]` / `- [/]`) for `$GEMINI_WORKSPACE_DIR/artifacts/planner/task.md`
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import pathlib
import re
import time
from typing import Any

PY_IMPORT_RE = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_][A-Za-z0-9_.]*)", re.M)
TS_IMPORT_RE = re.compile(r"(?:from|import)\s*(?:\(\s*)?['\"](\.\.?(?:/[^'\"]*)?)['\"]")
DIFF_FILE_RE = re.compile(r"^(?:\+\+\+|---)\s+(?:[ab]/)?(.+?)(?:\t.*)?$", re.M)
CHECKLIST_LINE_RE = re.compile(r"^(\s*[-*]\s+)\[([ xX/])\](\s+.*)$")


def resolve_devkit_home(repo: pathlib.Path | None = None) -> pathlib.Path:
    """Resolve devkit root via 3-tier portable order: env -> ~/.gemini-devkit -> repo -> package self."""
    env_home = os.environ.get("GEMINI_DEVKIT_HOME", "").strip()
    if env_home:
        cand = pathlib.Path(env_home).expanduser().resolve()
        if (cand / "skills").is_dir():
            return cand
    home_link = pathlib.Path.home() / ".gemini-devkit"
    if (home_link / "skills").is_dir():
        return home_link.resolve()
    if repo is not None:
        in_repo = repo / "packages/gemini-desktop-devkit"
        if (in_repo / "skills").is_dir():
            return in_repo.resolve()
    return pathlib.Path(__file__).resolve().parent.parent


def _resolve_import_candidates(repo: pathlib.Path, rel_file: str, txt: str) -> list[str]:
    """Resolve 1-hop local Python and TS/JS relative imports to repo-relative file paths."""
    found: set[str] = set()
    fp = repo / rel_file
    suffix = fp.suffix.lower()

    if suffix == ".py":
        for mod in PY_IMPORT_RE.findall(txt):
            mod_path = mod.replace(".", "/")
            for prefix in ("", "backend/", "src/"):
                for cand in (f"{prefix}{mod_path}.py", f"{prefix}{mod_path}/__init__.py"):
                    if (repo / cand).is_file():
                        found.add(cand)
                        break
    elif suffix in {".ts", ".tsx", ".js", ".jsx", ".mjs"}:
        exts = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", "/index.ts", "/index.tsx", "/index.js")
        for raw_imp in TS_IMPORT_RE.findall(txt):
            clean = raw_imp.split("?", 1)[0]
            base = (fp.parent / clean).resolve()
            stripped = re.sub(r"\.(js|jsx|mjs)$", "", str(base))
            for cand_str in [str(base) + e for e in exts] + [stripped + ".ts", stripped + ".tsx"]:
                cp = pathlib.Path(cand_str)
                if cp.is_file():
                    try:
                        found.add(str(cp.relative_to(repo)).replace("\\", "/"))
                    except ValueError:
                        pass
                    break
    return sorted(found)


def _discover_matching_tests(repo: pathlib.Path, rel_files: list[str]) -> list[str]:
    """Locate corresponding unit tests for target source files."""
    tests: set[str] = set()
    for rel in rel_files:
        fp = pathlib.Path(rel)
        stem = fp.stem
        parent_name = fp.parent.name
        candidates = [
            f"tests/test_{stem}.py",
            f"tests/{parent_name}/test_{stem}.py",
            f"backend/tests/test_{stem}.py",
            f"backend/tests/{parent_name}/test_{stem}.py",
            str(fp.with_suffix(".test.ts")),
            str(fp.with_suffix(".test.tsx")),
            str(fp.with_suffix(".spec.ts")),
            str(fp.with_suffix(".spec.tsx")),
        ]
        for c in candidates:
            if (repo / c).is_file():
                tests.add(c.replace("\\", "/"))
    return sorted(tests)


def _compact_py_outline(rel: str, txt: str) -> str:
    """Compact AST outline for oversized (>24KB) non-seed imported infrastructure files."""
    try:
        tree = ast.parse(txt)
    except SyntaxError:
        return "\n".join(txt.splitlines()[:80]) + "\n# ... [OUTLINE FALLBACK]"
    lines = [f"# [COMPACT AST OUTLINE — oversized infra dependency ({len(txt.splitlines())}L)]"]
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            lines.append(f"class {node.name}:  # L{node.lineno}-L{node.end_lineno}")
            for sub in node.body[:30]:
                if isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                    lines.append(f"    {sub.target.id}: {ast.unparse(sub.annotation) if sub.annotation else 'Any'}  # L{sub.lineno}")
                elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and not sub.name.startswith("_"):
                    lines.append(f"    {'async def' if isinstance(sub, ast.AsyncFunctionDef) else 'def'} {sub.name}({ast.unparse(sub.args)})  # L{sub.lineno}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lines.append(f"{'async def' if isinstance(node, ast.AsyncFunctionDef) else 'def'} {node.name}({ast.unparse(node.args)})  # L{node.lineno}")
        elif isinstance(node, ast.Assign):
            lines.extend(f"{t.id} = ...  # L{node.lineno}" for t in node.targets if isinstance(t, ast.Name) and t.id.isupper())
    return "\n".join(lines[:140])


def _seed_domain_tokens(seed_files: list[str]) -> set[str]:
    generic = {"app", "src", "backend", "frontend", "packages", "lib", "routers", "services", "models", "schemas", "components", "pages", "utils", "shared", "core", "api", "tests"}
    toks: set[str] = set()
    for rel in seed_files:
        parts = pathlib.PurePosixPath(rel).parts
        toks.update(seg.lower() for seg in parts[:-1] if len(seg) >= 2 and seg.lower() not in generic)
        toks.update(p for p in re.split(r"[_-]+", pathlib.PurePosixPath(rel).stem.lower()) if len(p) >= 3 and p not in generic)
    return toks


def build_domain_pack(
    repo: pathlib.Path,
    targets: list[str],
    budget_kb: int = 120,
    include_tests: bool = True,
    max_hops: int = 2,
    include_rules: bool = False,
) -> str:
    """Pack full readable source of target modules + prioritized 1-2 hop imports + tests into one KV-Cache friendly bundle.

    Deterministic output: paths sorted lexicographically, zero volatile timestamps, byte-bounded by `budget_kb`.
    Skips redundant AGENTS.md/CLAUDE.md by default (already loaded in session rules) and compacts >24KB infra deps to AST outlines.
    """
    budget_bytes = max(8 * 1024, int(budget_kb) * 1024)
    infra_full_cap = 24 * 1024

    # 1. Expand targets (files or directories)
    seed_files: list[str] = []
    for raw in targets:
        clean = raw.strip().lstrip("/")
        if not clean:
            continue
        p = (repo / clean).resolve()
        try:
            p.relative_to(repo.resolve())
        except ValueError:
            continue
        if p.is_file():
            seed_files.append(str(p.relative_to(repo.resolve())).replace("\\", "/"))
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in {
                    ".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".json", ".md", ".sql",
                }:
                    rel_c = str(child.relative_to(repo.resolve())).replace("\\", "/")
                    if not any(part in {".git", "node_modules", "__pycache__", ".venv", "dist", "build"} for part in child.parts):
                        seed_files.append(rel_c)

    seed_files = sorted(dict.fromkeys(seed_files))
    seed_set = set(seed_files)
    dom_tokens = _seed_domain_tokens(seed_files)

    # 2. BFS up to max_hops local imports, preserving hop depth
    visited: set[str] = set(seed_files)
    frontier: list[str] = list(seed_files)
    hop_levels: list[list[str]] = []
    for _ in range(max(0, min(max_hops, 2))):
        next_frontier: list[str] = []
        level_hits: list[str] = []
        for rel in frontier:
            fp = repo / rel
            if not fp.is_file():
                continue
            try:
                txt = fp.read_text("utf-8", errors="ignore")
            except OSError:
                continue
            for imp_rel in _resolve_import_candidates(repo, rel, txt):
                if imp_rel not in visited:
                    visited.add(imp_rel)
                    level_hits.append(imp_rel)
                    next_frontier.append(imp_rel)
        hop_levels.append(level_hits)
        frontier = next_frontier

    def _is_same_domain(rel: str) -> bool:
        low = rel.lower()
        return any(tok in low for tok in dom_tokens)

    prioritized_hops: list[str] = []
    for lvl in hop_levels:
        same = sorted(r for r in lvl if _is_same_domain(r))
        other = sorted(r for r in lvl if not _is_same_domain(r))
        prioritized_hops.extend(same)
        prioritized_hops.extend(other)

    # 3. Matching tests + optional project rules (opt-in since AGENTS.md is already in session context)
    test_files: list[str] = []
    if include_tests:
        for tf in _discover_matching_tests(repo, seed_files + prioritized_hops):
            if tf not in visited:
                test_files.append(tf)
                visited.add(tf)

    rule_files: list[str] = []
    if include_rules:
        for rule_name in ("AGENTS.md", "CLAUDE.md"):
            rp = repo / rule_name
            if rp.is_file() and rp.stat().st_size <= 24 * 1024 and rule_name not in visited:
                rule_files.append(rule_name)
                visited.add(rule_name)

    # Priority ordering: seeds -> 1-hop same-domain -> 1-hop other -> 2-hop -> tests -> optional rules
    ordered_candidates = seed_files + prioritized_hops + sorted(test_files) + rule_files

    selected_blocks: list[tuple[str, int, int, str]] = []
    omitted: list[str] = []
    used_bytes = 0
    header_reserve = 2048

    for rel in ordered_candidates:
        fp = repo / rel
        if not fp.is_file():
            continue
        try:
            content = fp.read_text("utf-8", errors="replace").rstrip("\n")
        except OSError:
            continue
        if rel not in seed_set and rel.endswith(".py") and len(content.encode("utf-8")) > infra_full_cap:
            content = _compact_py_outline(rel, content)
        block = f"=== FILE: {rel} ===\n{content}\n\n"
        b_len = len(block.encode("utf-8"))
        remaining = budget_bytes - header_reserve - used_bytes
        if b_len > remaining:
            if not selected_blocks:
                # Enforce hard budget cap even when the very first target file exceeds budget_kb
                cap_bytes = max(1024, budget_bytes - header_reserve)
                note = f"\n# ... [TRUNCATED to fit {budget_kb}KB budget]\n\n"
                head_cap = max(256, cap_bytes - len(note.encode("utf-8")) - len(f"=== FILE: {rel} ===\n".encode("utf-8")))
                clipped = content.encode("utf-8")[:head_cap].decode("utf-8", errors="ignore").rstrip("\n")
                block = f"=== FILE: {rel} ===\n{clipped}{note}"
                b_len = len(block.encode("utf-8"))
                line_count = clipped.count("\n") + 1 if clipped else 0
                selected_blocks.append((rel, line_count, b_len, block))
                used_bytes += b_len
                continue
            omitted.append(rel)
            continue
        line_count = content.count("\n") + 1 if content else 0
        selected_blocks.append((rel, line_count, b_len, block))
        used_bytes += b_len

    # Re-sort body deterministically by relative path for maximum Prefix KV-Cache stability
    selected_blocks.sort(key=lambda item: item[0])

    lines = [
        "# DOMAIN CONTEXT PACK (Deterministic Full-Source Bundle)",
        f"Targets: {', '.join(targets) if targets else '(none)'}",
        f"Included: {len(selected_blocks)} files | Bytes: {used_bytes} / {budget_bytes} | Omitted: {len(omitted)}",
        "",
        "## Table of Contents",
    ]
    for rel, lc, bl, _ in selected_blocks:
        lines.append(f"- `{rel}` ({lc} lines, {bl} B)")
    if omitted:
        lines.append(f"- _(Omitted due to {budget_kb}KB budget: {', '.join(omitted[:15])})_")
    lines.append("")

    for _, _, _, blk in selected_blocks:
        lines.append(blk.rstrip("\n"))
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _unquote_git_path(raw: str) -> str:
    import patch_engine as _pe

    return _pe.unquote_git_path(raw)


def _extract_patch_paths(patch_text: str) -> tuple[list[str], list[str], list[str]]:
    import patch_engine as _pe

    return _pe.extract_patch_paths(patch_text)


def _path_in_allowed(rel: str, allowed_norm: list[str]) -> bool:
    import patch_engine as _pe

    return _pe.path_in_allowed(rel, allowed_norm)


def apply_unified_patch(
    repo: pathlib.Path,
    patch_paths: list[str],
    dry_run: bool = False,
    validate_syntax: bool = True,
    allowed_files: list[str] | None = None,
    partial_ok: bool = False,
) -> dict[str, Any]:
    """Atomically apply unified `.patch` files with Owned-Files gate, optional Partial Quorum & rollback."""
    import patch_engine as _pe

    return _pe.apply_unified_patch_batch(
        repo,
        patch_paths,
        resolve_path_fn=resolve_mcp_path,
        dry_run=dry_run,
        validate_syntax=validate_syntax,
        allowed_files=allowed_files,
        partial_ok=partial_ok,
    )


_TASK_WAVE_HEADING_RE = re.compile(
    r"^(?:#{1,4}\s*)?((?:Wave|Phase|阶段|波次)\s*[0-9A-Za-z._-]+[^\n]{0,60})$",
    re.IGNORECASE,
)
_TASK_SWARM_LINE_RE = re.compile(
    r"(?:^|(?<![A-Za-z0-9_]))(@(?:lead|planner|tester|reviewer|worker(?:-[a-zA-Z0-9_]+)?|rev-[a-zA-Z0-9_]+))\b[:\s\-—·]*(.*)$",
    re.IGNORECASE,
)


def _norm_board_agent_status(raw: str) -> str:
    low = (raw or "").strip().lower()
    if low == "done":
        return "done"
    if low in ("running", "rework", "fallback_local"):
        return "running"
    if low in ("blocked", "stalled", "failed", "abandoned"):
        return "blocked"
    if low == "queued":
        return "queued"
    if any(k in low for k in ("block", "fail", "error", "stall", "阻塞", "失败")):
        return "blocked"
    if any(k in low for k in ("done", "complete", "pass", "ship", "已完成", "通过")) or "✓" in raw or "✅" in raw:
        return "done"
    if any(k in low for k in ("queue", "pending", "wait", "排队", "待命")):
        return "queued"
    return "running"


def _format_wave_heading(wave: str) -> str:
    raw = (wave or "Wave 0.5").strip()
    if re.match(r"^(?:Wave|Phase|阶段|波次)\b", raw, re.IGNORECASE):
        return raw
    return f"Wave {raw}"


def build_geminishell_board_payload(
    data: dict[str, Any],
    stalled_map: dict[str, dict[str, Any]],
    overview_steps: list[dict[str, str]],
) -> dict[str, Any]:
    """Build GeminiShell-compliant `.agent/swarm/board.json` payload."""
    state_map = {"done": "done", "in_progress": "doing", "pending": "todo"}
    checklist = [
        {"state": state_map.get(str(s.get("status", "pending")), "todo"), "text": str(s.get("label", "")).strip()}
        for s in overview_steps
        if str(s.get("label", "")).strip()
    ]
    agents_out: list[dict[str, str]] = []
    raw_agents: dict[str, dict[str, Any]] = data.get("agents", {}) or {}
    has_lead = any(str(k).lower() == "@lead" for k in raw_agents)
    if not has_lead:
        closed = str(data.get("status", "active")).lower() == "closed"
        w_str = str(data.get("wave", "Wave 0.5"))
        w_m = re.search(r"(\d+(?:\.\d+)?)", w_str)
        w_num = float(w_m.group(1)) if w_m else 0.5
        lead_status = "done" if (closed or w_num >= 3.0) else "running"
        lead_detail = "Swarm 已完成关闭" if closed else (
            "Merge & Local Gates 已完成" if w_num >= 3.0 else f"{w_str} 协调推进中"
        )
        agents_out.append({"role": "@lead", "status": lead_status, "detail": lead_detail})
    for ag_name, ag in sorted(
        raw_agents.items(),
        key=lambda kv: (VALID_SWARM_ROLES.index(kv[1]["role"]) if kv[1].get("role") in VALID_SWARM_ROLES else 99, kv[0]),
    ):
        st_raw = "stalled" if ag_name in stalled_map else str(ag.get("state", "queued"))
        role_key = ag_name if ag_name.startswith("@") else f"@{ag_name}"
        detail = str(ag.get("note", "")).strip() or st_raw
        agents_out.append({
            "role": role_key,
            "status": _norm_board_agent_status(st_raw),
            "detail": detail[:160],
        })
    return {
        "wave": _format_wave_heading(str(data.get("wave") or "Wave 0.5")),
        "checklist": checklist,
        "agents": agents_out,
    }


def _build_board_payload_from_task_md(md_text: str, wave_override: str = "") -> dict[str, Any]:
    wave_label = wave_override.strip()
    checklist: list[dict[str, str]] = []
    agents_map: dict[str, dict[str, str]] = {}
    agents_order: list[str] = []
    for raw_ln in md_text.splitlines():
        stripped = raw_ln.strip()
        if not stripped:
            continue
        wm = _TASK_WAVE_HEADING_RE.match(stripped)
        if wm and not wave_label:
            wave_label = wm.group(1).strip()[:80]
        cm = CHECKLIST_LINE_RE.match(raw_ln)
        if cm:
            tok = cm.group(2).lower()
            txt = cm.group(3).strip()
            st = "done" if tok == "x" else ("doing" if tok == "/" else "todo")
            checklist.append({"state": st, "text": txt[:240]})
        sm = _TASK_SWARM_LINE_RE.search(stripped)
        if sm:
            role = sm.group(1).lower()
            detail = sm.group(2).strip()[:160]
            st = _norm_board_agent_status(detail or stripped)
            if role not in agents_map:
                agents_order.append(role)
            agents_map[role] = {"role": role, "status": st, "detail": detail or st}
    if not agents_order:
        any_doing = any(c["state"] == "doing" for c in checklist)
        all_done = bool(checklist) and all(c["state"] == "done" for c in checklist)
        active_txt = next((c["text"] for c in checklist if c["state"] == "doing"), "")
        agents_order.append("@lead")
        agents_map["@lead"] = {
            "role": "@lead",
            "status": "done" if all_done else ("running" if any_doing else "queued"),
            "detail": active_txt[:160] if active_txt else ("全部步骤已完成" if all_done else "待执行"),
        }
    return {
        "wave": _format_wave_heading(wave_label or "Phase 1"),
        "checklist": checklist,
        "agents": [agents_map[r] for r in agents_order],
    }


def _infer_repo_root_for_task(task_path: pathlib.Path, repo_dir: str = "") -> pathlib.Path | None:
    if repo_dir.strip():
        rp, err = resolve_mcp_path(repo_dir, "repo_dir")
        if not err and rp is not None and rp.is_dir():
            return rp
        return None
    if task_path.parent.name == "planner" and task_path.parent.parent.name == "artifacts":
        cand = task_path.parent.parent.parent
        if (cand / ".git").exists() or (cand / ".agent").is_dir():
            return cand
    return None


def tick_task_file(
    task_path: pathlib.Path,
    done_match: str = "",
    active_match: str = "",
    reset_match: str = "",
    *,
    wave: str = "",
    repo_dir: str = "",
    sync_board: bool = True,
) -> dict[str, Any]:
    """Update Markdown checklist checkboxes (`[x]`, `[/]`, `[ ]`) in <10ms and optionally sync `.agent/swarm/board.json`."""
    if not task_path.is_file():
        return {"ok": False, "path": str(task_path), "error": f"Task file not found: {task_path}", "updated": []}
    lines = task_path.read_text("utf-8").splitlines()
    updated: list[dict[str, Any]] = []
    done_hit = False
    active_hit = False
    reset_hit = False

    for idx, line in enumerate(lines):
        m = CHECKLIST_LINE_RE.match(line)
        if not m:
            continue
        prefix, cur_state, rest = m.group(1), m.group(2), m.group(3)
        new_state = cur_state
        if done_match and not done_hit and done_match.lower() in rest.lower():
            new_state = "x"
            done_hit = True
        elif active_match and not active_hit and active_match.lower() in rest.lower():
            new_state = "/"
            active_hit = True
        elif reset_match and not reset_hit and reset_match.lower() in rest.lower():
            new_state = " "
            reset_hit = True
        if new_state != cur_state:
            lines[idx] = f"{prefix}[{new_state}]{rest}"
            updated.append({"line": idx + 1, "from": cur_state, "to": new_state, "text": rest.strip()})

    rendered = "\n".join(lines) + "\n"
    if updated:
        task_path.write_text(rendered, encoding="utf-8")

    board_json_path = ""
    board_payload: dict[str, Any] | None = None
    if sync_board:
        board_payload = _build_board_payload_from_task_md(rendered, wave_override=wave)
        repo_root = _infer_repo_root_for_task(task_path, repo_dir=repo_dir)
        if repo_root is not None:
            bfp = repo_root / ".agent" / "swarm" / "board.json"
            bfp.parent.mkdir(parents=True, exist_ok=True)
            bfp.write_text(json.dumps(board_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            board_json_path = str(bfp)

    return {
        "ok": True,
        "path": str(task_path),
        "updated_count": len(updated),
        "updated": updated,
        "board_json": board_json_path,
        "board_payload": board_payload,
    }


VALID_SWARM_ROLES = ("lead", "planner", "worker", "monitor", "tester", "reviewer")
VALID_SWARM_STATES = (
    "queued",
    "running",
    "done",
    "stalled",
    "blocked",
    "rework",
    "abandoned",
    "fallback_local",
    "failed",
)

SWARM_TASK_START = "<!-- SWARM_PROGRESS_START -->"
SWARM_TASK_END = "<!-- SWARM_PROGRESS_END -->"


def _default_swarm_board_dir() -> pathlib.Path:
    ws = os.environ.get("GEMINI_WORKSPACE_DIR", "").strip()
    if ws:
        return pathlib.Path(ws).expanduser().resolve() / "artifacts" / "swarm"
    return pathlib.Path("/tmp/gemini-devkit-swarm")


def _resolve_sync_task_path(sync_task: str, board_dir: pathlib.Path) -> tuple[pathlib.Path | None, str]:
    val = (sync_task or "").strip()
    if val.lower() in {"none", "off", "false", "0"}:
        return None, ""
    if val and val.lower() != "auto":
        return resolve_mcp_path(val, "sync_task")
    if board_dir.name == "swarm" and board_dir.parent.name == "artifacts":
        return board_dir.parent / "planner" / "task.md", ""
    ws = os.environ.get("GEMINI_WORKSPACE_DIR", "").strip()
    if ws:
        return pathlib.Path(ws).expanduser().resolve() / "artifacts" / "planner" / "task.md", ""
    return None, ""


def _render_swarm_task_block(
    data: dict[str, Any],
    stalled_map: dict[str, dict[str, Any]],
) -> str:
    """Render flat 1-level per-agent checklist so Gemini.app Overview -> Progress & GeminiShell show every @agent live."""
    import swarm_board_html as _sbh

    steps = _sbh.build_overview_steps(data, stalled_map)
    cb_map = {"done": "x", "in_progress": "/", "pending": " "}
    wave_hdr = _format_wave_heading(str(data.get("wave") or "Wave 0.5"))
    lines = [
        SWARM_TASK_START,
        f"## {wave_hdr} — {data.get('goal', 'Gemini-Native Swarm')}",
    ]
    for step in steps:
        cb = cb_map.get(step.get("status", "pending"), " ")
        lines.append(f"- [{cb}] {step['label']}")
    lines.append(SWARM_TASK_END)
    return "\n".join(lines)


def _sync_swarm_progress_to_task_md(task_fp: pathlib.Path, goal: str, block: str) -> None:
    task_fp.parent.mkdir(parents=True, exist_ok=True)
    if task_fp.is_file():
        existing = task_fp.read_text("utf-8", errors="ignore")
        s_idx = existing.find(SWARM_TASK_START)
        e_idx = existing.find(SWARM_TASK_END)
        if s_idx != -1 and e_idx != -1 and e_idx >= s_idx:
            updated = existing[:s_idx] + block + existing[e_idx + len(SWARM_TASK_END):]
        else:
            sep = "\n\n" if existing.strip() else ""
            updated = existing.rstrip() + sep + block + "\n"
    else:
        updated = f"# Task Progress — {goal}\n\n{block}\n"
    task_fp.write_text(updated if updated.endswith("\n") else updated + "\n", encoding="utf-8")


def _render_board_html(
    board_md_fp: pathlib.Path,
    data: dict[str, Any],
    stalled_agents: list[dict[str, Any]],
    title: str,
    now_ts: float,
) -> pathlib.Path:
    import swarm_board_html as _sbh

    html_text = _sbh.render_swarm_board_html(data, stalled_agents, title, now_epoch=now_ts)
    html_fp = board_md_fp.with_suffix(".html")
    if not html_fp.is_file() or html_fp.read_text("utf-8", errors="ignore") != html_text:
        html_fp.write_text(html_text, encoding="utf-8")
    return html_fp


_UNEXPANDED_VAR_RE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*|\$\{[^}]+\}")


def resolve_mcp_path(raw: str, label: str) -> tuple[pathlib.Path | None, str]:
    s = (raw or "").strip()
    if not s:
        return None, ""
    expanded = os.path.expandvars(s)
    if _UNEXPANDED_VAR_RE.search(expanded):
        return None, (
            f"UNEXPANDED_ENV_VAR: `{label}` contains unset shell variable `{s}`. "
            "MCP JSON args are not shell-expanded; pass the resolved absolute path instead."
        )
    return pathlib.Path(expanded).expanduser().resolve(), ""


def update_swarm_board(
    action: str,
    board_dir: pathlib.Path | str | None = None,
    *,
    workspace_dir: str = "",
    goal: str = "",
    wave: str = "",
    agent: str = "",
    role: str = "worker",
    state: str = "running",
    owned_files: list[str] | None = None,
    artifact: str = "",
    note: str = "",
    conv_id: str = "",
    max_retries: int = 1,
    stall_timeout_sec: int = 240,
    sync_task: str = "auto",
    render_html: bool = False,
    verify_round: int = 0,
    verdict: str = "",
    must_fix_count: int = -1,
    force_close: bool = False,
    repo_dir: str = "",
    now_epoch: float | None = None,
) -> dict[str, Any]:
    """Maintain multi-role Swarm Overview Pane (`BOARD.md` + `board_state.json` + GeminiShell `board.json`), Watchdog & Verifier Ship gate."""
    if isinstance(board_dir, str):
        bdir_parsed, b_err = resolve_mcp_path(board_dir, "board_dir")
        if b_err:
            return {"ok": False, "error": b_err}
    else:
        bdir_parsed = board_dir.resolve() if board_dir is not None else None
    ws_parsed, ws_err = resolve_mcp_path(workspace_dir, "workspace_dir")
    if ws_err:
        return {"ok": False, "error": ws_err}
    repo_parsed, repo_err = resolve_mcp_path(repo_dir, "repo_dir")
    if repo_err:
        return {"ok": False, "error": repo_err}

    if bdir_parsed is not None:
        bdir = bdir_parsed
    elif ws_parsed is not None:
        bdir = ws_parsed / "artifacts" / "swarm"
    else:
        bdir = _default_swarm_board_dir().resolve()
    task_fp, st_err = _resolve_sync_task_path(sync_task, bdir)
    if st_err:
        return {"ok": False, "error": st_err}
    bdir.mkdir(parents=True, exist_ok=True)
    state_fp, board_md_fp = bdir / "board_state.json", bdir / "BOARD.md"
    now_ts = float(now_epoch) if now_epoch is not None else time.time()
    data: dict[str, Any] = {}
    if state_fp.is_file() and action != "init":
        try:
            data = json.loads(state_fp.read_text("utf-8"))
        except Exception:
            data = {}

    data.setdefault("goal", goal or "Multi-Role Cloud VM Swarm")
    data.setdefault("wave", wave or "Wave 0.5")
    data.setdefault("status", "active")
    data.setdefault("agents", {})
    data.setdefault("timeline", [])
    data.setdefault("verify_round", 0)
    data.setdefault("verdict", "")
    data.setdefault("must_fix_count", 0)

    if goal:
        data["goal"] = goal
    if wave:
        data["wave"] = wave

    norm_verdict = verdict.strip().lower()
    if norm_verdict and norm_verdict not in ("pending", "hold", "ship"):
        return {"ok": False, "error": f"Invalid verdict `{verdict}`; expected pending|hold|ship"}

    ts_label = time.strftime("%H:%M:%S", time.localtime(now_ts))
    if action == "init":
        data.update({"status": "active", "created_epoch": now_ts, "verify_round": 0, "verdict": "", "must_fix_count": 0})
        data["timeline"] = [f"[{ts_label}] Swarm initialized: {data['goal']} ({data['wave']})"]
    elif action == "upsert":
        if not agent.strip():
            return {"ok": False, "error": "action='upsert' requires non-empty `agent` name"}
        norm_role, norm_state = role.strip().lower(), state.strip().lower()
        if norm_role not in VALID_SWARM_ROLES:
            return {"ok": False, "error": f"Invalid role `{role}`; expected one of {VALID_SWARM_ROLES}"}
        if norm_state not in VALID_SWARM_STATES:
            return {"ok": False, "error": f"Invalid state `{state}`; expected one of {VALID_SWARM_STATES}"}
        if (norm_verdict or verify_round > 0 or must_fix_count >= 0) and norm_role != "reviewer":
            return {
                "ok": False,
                "error": (
                    f"VERDICT_ROLE_FORBIDDEN: Only role='reviewer' may record verdict/verify_round/must_fix_count "
                    f"(got role='{norm_role}' for agent='{agent}')."
                ),
            }
        prev = data["agents"].get(agent, {})
        retry_count = int(prev.get("retry_count", 0))
        if prev and norm_state == "running" and str(prev.get("state", "")) in ("stalled", "abandoned", "failed", "rework", "blocked"):
            retry_count += 1
        eff_max_retries = max(0, int(max_retries)) if max_retries is not None else int(prev.get("max_retries", 1))
        data["agents"][agent] = {
            "agent": agent, "role": norm_role, "state": norm_state,
            "owned_files": owned_files if owned_files is not None else prev.get("owned_files", []),
            "artifact": artifact or prev.get("artifact", ""),
            "note": note if note else prev.get("note", ""),
            "conversation_id": conv_id.strip() or prev.get("conversation_id", ""),
            "retry_count": retry_count, "max_retries": eff_max_retries,
            "started_epoch": prev.get("started_epoch", now_ts), "updated_epoch": now_ts,
        }
        msg = f"[{ts_label}] {agent} ({norm_role}) -> {norm_state}"
        if retry_count > 0 and norm_state == "running":
            msg += f" [retry {retry_count}/{eff_max_retries}]"
        if note:
            msg += f": {note}"
        data["timeline"].append(msg)
        if verify_round > 0:
            data["verify_round"] = int(verify_round)
        if norm_verdict:
            if verify_round <= 0 and norm_verdict in ("hold", "ship"):
                data["verify_round"] = int(data.get("verify_round", 0)) + 1
            data["verdict"] = norm_verdict
            if norm_verdict == "ship":
                data["must_fix_count"] = 0
        if must_fix_count >= 0:
            data["must_fix_count"] = int(must_fix_count)
        if norm_verdict in ("hold", "ship"):
            data["timeline"].append(
                f"[{ts_label}] Verifier Round {data['verify_round']}: {norm_verdict.upper()} (must_fix={data['must_fix_count']})"
            )
        data["timeline"] = data["timeline"][-30:]
    elif action == "close":
        if not force_close and (data.get("verdict") == "hold" or int(data.get("must_fix_count", 0)) > 0):
            return {
                "ok": False,
                "error": (
                    f"VERIFIER_HOLD_BLOCKED: Cannot close swarm while latest verifier verdict is "
                    f"`{data.get('verdict') or 'hold'}` (round={data.get('verify_round', 1)}, "
                    f"must_fix={data.get('must_fix_count', 0)}). Rework findings and run a cold-start "
                    f"Delta Re-Verify to record verdict='ship' (or pass force_close=True)."
                ),
                "verify_round": int(data.get("verify_round", 0)),
                "verdict": str(data.get("verdict", "")),
                "must_fix_count": int(data.get("must_fix_count", 0)),
                "verifier_next_action": "escalate_to_user" if int(data.get("verify_round", 0)) >= 2 else "rework_then_delta_reverify",
            }
        unfinished = [
            f"{k}({v.get('state')})"
            for k, v in sorted(data["agents"].items())
            if str(v.get("state", "")).lower() in ("queued", "running", "rework", "stalled", "failed", "blocked")
        ]
        if not force_close and unfinished:
            return {
                "ok": False,
                "error": (
                    f"ACTIVE_OR_FAILED_AGENTS_BLOCKED: Cannot close swarm while agents are still unfinished/alerted: "
                    f"{', '.join(unfinished)}. Transition them to done/abandoned/fallback_local or pass force_close=True."
                ),
                "unfinished_agents": unfinished,
            }
        has_work_or_rev = any(
            str(v.get("role", "")).lower() in ("worker", "reviewer")
            for v in data["agents"].values()
        )
        if not force_close and has_work_or_rev and str(data.get("verdict", "")).lower() != "ship":
            return {
                "ok": False,
                "error": (
                    f"VERIFIER_NOT_SHIPPED: Cannot close swarm without a Wave-3 @reviewer verdict='ship' "
                    f"(current verdict='{data.get('verdict') or 'none'}'). Run cold-start Wave-3 review first "
                    f"or pass force_close=True."
                ),
                "verify_round": int(data.get("verify_round", 0)),
                "verdict": str(data.get("verdict", "")),
                "verifier_next_action": "run_wave3_reviewer",
            }
        data["status"] = "closed"
        data["timeline"].append(f"[{ts_label}] Swarm closed" + (f": {note}" if note else ""))
        data["timeline"] = data["timeline"][-30:]
    elif action != "check-stalls":
        return {"ok": False, "error": f"Unsupported action `{action}`; use init|upsert|check-stalls|close"}

    # Watchdog stall evaluation across all running agents with anti-deadlock circuit breaker
    stalled_agents: list[dict[str, Any]] = []
    for ag_name, ag in sorted(data["agents"].items()):
        idle_sec = max(0.0, now_ts - float(ag.get("updated_epoch", now_ts)))
        if ag.get("state") == "running" and idle_sec >= stall_timeout_sec:
            ag["state"] = "stalled"
            r_cnt = int(ag.get("retry_count", 0))
            r_max = int(ag.get("max_retries", 1))
            if r_cnt >= r_max:
                rec_action = "fallback_local_lead"
            elif ag.get("role") == "worker" and len(ag.get("owned_files") or []) > 5:
                rec_action = "escalate_to_planner"
            else:
                rec_action = "respawn_slimmer"
            stalled_agents.append({
                "agent": ag_name,
                "role": ag.get("role", "worker"),
                "conversation_id": ag.get("conversation_id", ""),
                "idle_sec": round(idle_sec, 1),
                "retry_count": r_cnt,
                "max_retries": r_max,
                "recommended_action": rec_action,
            })

    done_agents = sorted(k for k, v in data["agents"].items() if v.get("state") == "done")
    fallback_local_agents = sorted(
        k for k, v in data["agents"].items() if v.get("state") in ("abandoned", "fallback_local")
    )

    state_fp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Render clean Markdown Overview Pane (`BOARD.md`)
    v_hdr = f" | **Verify**: `R{data['verify_round']}:{data['verdict'] or 'pending'}`" if (data.get("verify_round") or data.get("verdict")) else ""
    md_lines = [
        f"# Swarm Overview Pane — {data['goal']}",
        "",
        f"> **Status**: `{data['status']}` | **Wave**: `{data['wave']}` | **Agents**: `{len(data['agents'])}` | **Done**: `{len(done_agents)}` | **Stalled**: `{len(stalled_agents)}`{v_hdr}",
        "",
        "## Role Roster & Live Progress",
        "",
        "| Role | Agent | State | Retries | Owned Files | Artifact / Patch | Notes |",
        "| :--- | :--- | :---: | :---: | :--- | :--- | :--- |",
    ]
    for ag_name, ag in sorted(data["agents"].items(), key=lambda kv: (VALID_SWARM_ROLES.index(kv[1]["role"]) if kv[1]["role"] in VALID_SWARM_ROLES else 99, kv[0])):
        owned_str = ", ".join(f"`{f}`" for f in (ag.get("owned_files") or [])[:4])
        if len(ag.get("owned_files") or []) > 4:
            owned_str += f" (+{len(ag['owned_files']) - 4})"
        retries_str = f"{int(ag.get('retry_count', 0))}/{int(ag.get('max_retries', 1))}"
        conv_short = str(ag.get("conversation_id", ""))[:12]
        note_cell = ag.get("note") or "—"
        if conv_short:
            note_cell = f"`{conv_short}` {note_cell}".strip()
        md_lines.append(
            f"| `{ag['role']}` | `{ag_name}` | **{ag['state']}** | `{retries_str}` | {owned_str or '—'} | `{ag.get('artifact') or '—'}` | {note_cell} |"
        )
    if stalled_agents:
        md_lines.extend(["", "## Watchdog Stall Alerts (Anti-Deadlock Circuit Breaker)"])
        for st_ag in stalled_agents:
            cid_hint = f" conv=`{st_ag['conversation_id'][:12]}`" if st_ag.get("conversation_id") else ""
            md_lines.append(
                f"- `{st_ag['agent']}` (`{st_ag['role']}`{cid_hint}) idle **{st_ag['idle_sec']}s** "
                f"(>= {stall_timeout_sec}s, retries `{st_ag['retry_count']}/{st_ag['max_retries']}`) -> "
                f"action: `{st_ag['recommended_action']}`"
            )
    md_lines.extend(["", "## Milestone Timeline"])
    for ev in data["timeline"]:
        md_lines.append(f"- {ev}")
    board_md_fp.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    import swarm_board_html as _sbh

    stalled_map = {st_ag["agent"]: st_ag for st_ag in stalled_agents}
    sidebar_md = _render_swarm_task_block(data, stalled_map)
    overview_steps = _sbh.build_overview_steps(data, stalled_map)
    board_payload = build_geminishell_board_payload(data, stalled_map, overview_steps)
    board_json_fp = bdir / "board.json"
    board_json_text = json.dumps(board_payload, ensure_ascii=False, indent=2) + "\n"
    board_json_fp.write_text(board_json_text, encoding="utf-8")
    repo_board_fp: pathlib.Path | None = None
    if repo_parsed is not None and repo_parsed.is_dir():
        repo_board_fp = repo_parsed / ".agent" / "swarm" / "board.json"
        if repo_board_fp.resolve() != board_json_fp.resolve():
            repo_board_fp.parent.mkdir(parents=True, exist_ok=True)
            repo_board_fp.write_text(board_json_text, encoding="utf-8")
    if task_fp is not None:
        _sync_swarm_progress_to_task_md(task_fp, str(data.get("goal", "Multi-Role Swarm")), sidebar_md)

    board_html_fp = _render_board_html(board_md_fp, data, stalled_agents, f"Swarm Overview — {data['goal']}", now_ts) if render_html else None

    cur_v = str(data.get("verdict", ""))
    cur_r = int(data.get("verify_round", 0))
    v_next = "ready_to_close" if cur_v == "ship" else (("escalate_to_user" if cur_r >= 2 else "rework_then_delta_reverify") if cur_v == "hold" else "")
    return {
        "ok": True, "action": action, "board_md": str(board_md_fp),
        "board_json": str(board_json_fp),
        "repo_board_json": str(repo_board_fp) if repo_board_fp else "",
        "board_payload": board_payload,
        "board_html": str(board_html_fp) if board_html_fp else "",
        "state_json": str(state_fp), "task_md": str(task_fp) if task_fp else "",
        "progress_synced": task_fp is not None,
        "overview_sync_required": True,
        "overview_sync_hint": (
            "Mac-connected Gemini.app Overview -> Progress watches ONLY Mac-local `artifacts/planner/task.md`. "
            "Write `sidebar_markdown` verbatim into that Mac-local file using `client:write_to_file` "
            "(NEVER unprefixed Cloud `write_to_file`, which writes into the isolated Linux VM and leaves Overview frozen!). "
            "Each @agent is already a flat top-level `- [x]`/`- [/]`/`- [ ]` row."
        ),
        "overview_steps": overview_steps,
        "sidebar_markdown": sidebar_md,
        "agent_count": len(data["agents"]), "done_agents": done_agents,
        "stalled_agents": stalled_agents, "fallback_local_agents": fallback_local_agents,
        "partial_quorum_ready": bool(done_agents and stalled_agents),
        "verify_round": cur_r, "verdict": cur_v,
        "must_fix_count": int(data.get("must_fix_count", 0)),
        "verifier_next_action": v_next,
        "status": data["status"], "wave": data["wave"],
    }


def register_subcommands(sub: argparse._SubParsersAction) -> None:
    p_dom = sub.add_parser("domain-pack", help="Pack full-source 1-2 hop domain bundle (Gemini 1M+ KV-Cache friendly)")
    p_dom.add_argument("targets", nargs="+"); p_dom.add_argument("--repo", default=".")
    p_dom.add_argument("--budget-kb", type=int, default=120); p_dom.add_argument("--no-tests", action="store_true")
    p_dom.add_argument("--include-rules", action="store_true"); p_dom.add_argument("--max-hops", type=int, default=2); p_dom.add_argument("--out", default="")

    p_pat = sub.add_parser("apply-patch", help="Atomically apply unified .patch file(s) with Owned-Files gate & AST rollback")
    p_pat.add_argument("patches", nargs="+"); p_pat.add_argument("--repo", default=".")
    p_pat.add_argument("--allowed-files", nargs="*", default=[]); p_pat.add_argument("--dry-run", action="store_true"); p_pat.add_argument("--no-syntax-check", action="store_true")

    p_tick = sub.add_parser("task-tick", help="Tick Markdown checklist items ([x] / [/] / [ ]) in <10ms")
    p_tick.add_argument("--file", required=True); p_tick.add_argument("--done", default=""); p_tick.add_argument("--active", default=""); p_tick.add_argument("--reset", default="")

    p_brd = sub.add_parser("swarm-board", help="Update Swarm Overview Pane (BOARD.md/task.md), Watchdog & Verifier Ship gate")
    p_brd.add_argument("action", choices=("init", "upsert", "check-stalls", "close"))
    p_brd.add_argument("--board-dir", default=""); p_brd.add_argument("--workspace-dir", default=""); p_brd.add_argument("--goal", default=""); p_brd.add_argument("--wave", default="")
    p_brd.add_argument("--agent", default=""); p_brd.add_argument("--role", default="worker"); p_brd.add_argument("--state", default="running")
    p_brd.add_argument("--owned", nargs="*", default=None); p_brd.add_argument("--artifact", default=""); p_brd.add_argument("--note", default="")
    p_brd.add_argument("--conv-id", default=""); p_brd.add_argument("--max-retries", type=int, default=1); p_brd.add_argument("--stall-timeout", type=int, default=240)
    p_brd.add_argument("--sync-task", default="auto"); p_brd.add_argument("--html", action="store_true"); p_brd.add_argument("--no-html", action="store_true")
    p_brd.add_argument("--verify-round", type=int, default=0); p_brd.add_argument("--verdict", default=""); p_brd.add_argument("--must-fix", type=int, default=-1); p_brd.add_argument("--force-close", action="store_true")
    import inline_shards; inline_shards.register_subcommand(sub)


def dispatch_subcommand(args: argparse.Namespace, repo: pathlib.Path) -> int | None:
    if args.cmd == "domain-pack":
        bundle = build_domain_pack(repo, targets=args.targets, budget_kb=args.budget_kb, include_tests=not args.no_tests, max_hops=args.max_hops, include_rules=bool(args.include_rules))
        if args.out:
            out_p = pathlib.Path(args.out).expanduser().resolve()
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(bundle, encoding="utf-8")
            print(f"Wrote domain-pack to {out_p} ({len(bundle.encode('utf-8'))} B)")
        else:
            print(bundle)
        return 0
    if args.cmd == "apply-patch":
        res = apply_unified_patch(repo, patch_paths=args.patches, dry_run=args.dry_run, validate_syntax=not args.no_syntax_check, allowed_files=args.allowed_files or None)
        print(json.dumps(res, ensure_ascii=False, indent=2)); return 0 if res["ok"] else 1
    if args.cmd == "task-tick":
        res = tick_task_file(pathlib.Path(args.file).expanduser().resolve(), done_match=args.done, active_match=args.active, reset_match=args.reset)
        print(json.dumps(res, ensure_ascii=False, indent=2)); return 0 if res["ok"] else 1
    if args.cmd == "swarm-board":
        bdir = pathlib.Path(args.board_dir).expanduser().resolve() if args.board_dir else None
        res = update_swarm_board(
            action=args.action, board_dir=bdir, workspace_dir=args.workspace_dir, goal=args.goal, wave=args.wave, agent=args.agent, role=args.role,
            state=args.state, owned_files=args.owned, artifact=args.artifact, note=args.note, conv_id=args.conv_id,
            max_retries=args.max_retries, stall_timeout_sec=args.stall_timeout, sync_task=args.sync_task,
            render_html=bool(args.html) and not bool(args.no_html), verify_round=args.verify_round, verdict=args.verdict,
            must_fix_count=args.must_fix, force_close=bool(args.force_close),
        )
        print(json.dumps(res, ensure_ascii=False, indent=2)); return 0 if res["ok"] else 1
    import inline_shards; return inline_shards.dispatch_subcommand(args, repo)
