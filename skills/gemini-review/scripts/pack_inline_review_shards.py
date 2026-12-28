#!/usr/bin/env python3
"""pack_inline_review_shards.py — 1-Second Deterministic <=26KB Inline Shard Packer for Review, Audit & Wave-1 Workers.

Pure Python 3.9+ stdlib. Eliminates ad-hoc Python trial-and-error against the 28 KB inline
prompt cap AND removes the `materialize_contrib` / `stage_for_device` bottleneck for Cloud
subagents across both Wave-3 Review/Audit and Wave-1 Parallel Coding.

Modes (`mode`):
  - `auto` (default): uses `git diff --unified=3` against `base`; if `base == "HEAD"` and the
    working tree is clean (post-commit), automatically falls back to `HEAD~1..HEAD` instead of
    emitting empty shards! If `files` includes directories or committed non-diff files, auto-switches
    to `audit` source-sampling mode.
  - `diff`: strict git diff sharding (`HEAD` -> auto `HEAD~1..HEAD` fallback when clean).
  - `audit`: walks directories/files (or repo source tree) and packs bounded source snapshots for
    3 orthogonal read-only red-team tracks (`@rev-seams`, `@rev-security`, `@rev-tests`).
  - `worker`: Wave-1 Parallel Coding Inline Micro-Shards (`@worker-1..k`) with strictly disjoint
    `Owned Files`, complete untouched source per file, explicit `overflow_files` (for Wave 1b) &
    `oversized_files` (for local sliced `dev_ast_patch`), and a zero-bridge JSON `dev_ast_patch`
    return protocol (zero `materialize_contrib` / zero `stage_for_device` required!).

Safety Guarantees:
  1. Hard mathematical byte cap: every shard `prompt_bundle` is strictly `<= max_kb * 1024` UTF-8 bytes.
  2. Fail-Closed Empty Guard: NEVER returns `ok: True` with 0-file empty shards (`EMPTY_REVIEW_BUNDLE`).
  3. Unexpanded `$VAR` path guard (`UNEXPANDED_ENV_VAR`) on `workspace_dir` and `contracts_file`.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
from typing import Any

_UNEXPANDED_VAR_RE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*|\$\{[^}]+\}")
_SKIP_EXTS = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".pdf", ".zip", ".tar", ".gz",
    ".glb", ".gltf", ".stl", ".step", ".stp", ".woff", ".woff2", ".ttf", ".pyc", ".pyo",
    ".sqlite", ".sqlite3", ".db", ".lock", ".tsbuildinfo", ".svg", ".map", ".min.js",
})
_SKIP_DIRS = frozenset({
    "__pycache__", "node_modules", ".git", ".venv", "venv", "dist", "build",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".next", "coverage",
})
_CODE_EXTS = frozenset({
    ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java",
    ".kt", ".cs", ".cpp", ".c", ".h", ".sql", ".sh", ".yaml", ".yml", ".json", ".toml", ".md",
})
_VALID_MODES = frozenset({"auto", "diff", "audit", "worker"})

_TRACKS: tuple[dict[str, str], ...] = (
    {
        "track": "seams",
        "agent": "@rev-seams",
        "mission": (
            "Hunt Broken Seams, Undefined Names (F821), Cross-Layer DTO/API/Enum Parity, "
            "Route Shadowing, and Unwired Entrypoints. Return <= 4 KB ranked findings (file:line + "
            "What/Problem/Fix/If skipped) + Verdict: Ship|Hold."
        ),
    },
    {
        "track": "security",
        "agent": "@rev-security",
        "mission": (
            "Hunt Security Holes, RBAC/IDOR Gaps, Fail-Open Gates, Path/Shell Injection, "
            "DB Migration/Savepoint/Multi-Worker State Races, and Production Fakery/Stubs. "
            "Return <= 4 KB ranked findings (file:line + 4-part) + Verdict: Ship|Hold."
        ),
    },
    {
        "track": "tests",
        "agent": "@rev-tests",
        "mission": (
            "Hunt Tautological/Fake-Green Tests, Missing Negative/Boundary Cases, "
            "N+1/Event-Loop Scale Stalls, Doc-vs-Code Drift, and Dead/Lean Waste. "
            "Return <= 4 KB ranked findings (file:line + 4-part) + Verdict: Ship|Hold."
        ),
    },
)


def _utf8_truncate(text: str, max_bytes: int, marker: str = "\n... [TRUNCATED]\n") -> tuple[str, bool]:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text, False
    m_bytes = marker.encode("utf-8")
    keep = max(0, max_bytes - len(m_bytes))
    clipped = raw[:keep].decode("utf-8", errors="ignore").rstrip()
    return clipped + marker, True


def _check_abs_path(raw: str, label: str) -> tuple[pathlib.Path | None, str]:
    s = (raw or "").strip()
    if not s:
        return None, ""
    exp = os.path.expandvars(s)
    if _UNEXPANDED_VAR_RE.search(exp):
        return None, (
            f"UNEXPANDED_ENV_VAR: `{label}` contains unset shell variable `{s}`. "
            "Pass a resolved absolute path."
        )
    return pathlib.Path(exp).expanduser().resolve(), ""


def _should_skip_rel(rel: str) -> bool:
    norm = rel.replace("\\", "/").lstrip("./")
    parts = norm.split("/")
    if any(p in _SKIP_DIRS for p in parts):
        return True
    suffix = pathlib.PurePosixPath(norm).suffix.lower()
    if suffix in _SKIP_EXTS:
        return True
    base = parts[-1].lower()
    if base in {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "uv.lock"}:
        return True
    return False


def _lang_hint(rel: str) -> str:
    ext = pathlib.PurePosixPath(rel).suffix.lower()
    return {
        ".py": "python", ".ts": "ts", ".tsx": "tsx", ".js": "js", ".jsx": "jsx",
        ".json": "json", ".sql": "sql", ".sh": "bash", ".md": "markdown",
        ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".go": "go", ".rs": "rust",
    }.get(ext, "")


def _git_out(repo: pathlib.Path, args: list[str]) -> tuple[int, str]:
    r = subprocess.run(
        ["git", "--no-pager", "-c", "core.quotepath=false", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    return r.returncode, r.stdout or ""


def _has_parent_commit(repo: pathlib.Path) -> bool:
    rc, out = _git_out(repo, ["rev-parse", "--verify", "--quiet", "HEAD~1"])
    return rc == 0 and bool(out.strip())


def _walk_source_files(repo: pathlib.Path, roots: list[str] | None, max_files: int = 240) -> list[str]:
    """Walk target files/directories (or repo root) returning deterministic sorted relative code paths."""
    targets: list[pathlib.Path] = []
    if roots:
        for r in roots:
            norm = r.strip().replace("\\", "/").lstrip("./")
            if not norm:
                continue
            p = (repo / norm).resolve()
            try:
                p.relative_to(repo)
            except ValueError:
                continue
            if p.exists():
                targets.append(p)
    else:
        targets.append(repo)

    found: list[str] = []
    seen: set[str] = set()
    for t in targets:
        if t.is_file():
            rel = t.relative_to(repo).as_posix()
            if rel not in seen and not _should_skip_rel(rel):
                seen.add(rel)
                found.append(rel)
            continue
        for dirpath, dirnames, filenames in os.walk(t):
            dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS and not d.startswith("."))
            for fn in sorted(filenames):
                fp = pathlib.Path(dirpath) / fn
                rel = fp.relative_to(repo).as_posix()
                if rel in seen or _should_skip_rel(rel):
                    continue
                if pathlib.PurePosixPath(rel).suffix.lower() not in _CODE_EXTS:
                    continue
                seen.add(rel)
                found.append(rel)
                if len(found) >= max_files:
                    return sorted(found)
    return sorted(found)


def _discover_diff_files(repo: pathlib.Path, base: str, explicit_files: list[str] | None) -> list[str]:
    if explicit_files:
        expanded = _walk_source_files(repo, explicit_files)
        # Also retain explicit relative paths that might be deleted files in git diff
        out = list(expanded)
        for f in explicit_files:
            rel = f.strip().replace("\\", "/").lstrip("./")
            if rel and not (repo / rel).is_dir() and not _should_skip_rel(rel) and rel not in out:
                out.append(rel)
        return sorted(dict.fromkeys(out))

    changed: set[str] = set()
    _, diff_names = _git_out(repo, ["diff", "--no-ext-diff", "--name-only", base])
    if not diff_names.strip() and ".." not in base:
        _, diff_names = _git_out(repo, ["diff", "--no-ext-diff", "--name-only"])
    for ln in diff_names.splitlines():
        rel = ln.strip()
        if rel and not _should_skip_rel(rel):
            changed.add(rel)
    if ".." not in base:
        _, untracked = _git_out(repo, ["ls-files", "--others", "--exclude-standard"])
        for ln in untracked.splitlines():
            rel = ln.strip()
            if rel and not _should_skip_rel(rel):
                changed.add(rel)
    return sorted(changed)


def _get_file_diff(repo: pathlib.Path, rel: str, base: str) -> str:
    _, diff_txt = _git_out(repo, ["diff", "--no-ext-diff", "--unified=3", base, "--", rel])
    diff_txt = diff_txt.strip()
    if not diff_txt and ".." not in base:
        _, diff_txt = _git_out(repo, ["diff", "--no-ext-diff", "--unified=3", "--", rel])
        diff_txt = diff_txt.strip()
    if diff_txt:
        return diff_txt
    # Only treat untracked files as full additions when diffing working tree
    if ".." not in base:
        _, tracked = _git_out(repo, ["ls-files", "--error-unmatch", rel])
        fp = repo / rel
        if not tracked.strip() and fp.is_file():
            try:
                body = fp.read_text("utf-8", errors="replace")
            except OSError:
                return ""
            head_lines = body.splitlines()[:220]
            added = "\n".join(f"+{ln}" for ln in head_lines)
            return f"--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1,{len(head_lines)} @@\n{added}"
    return ""


def _read_source_file(repo: pathlib.Path, rel: str, *, numbered: bool = False, max_lines: int = 0) -> str:
    fp = repo / rel
    if not fp.is_file():
        return ""
    try:
        raw = fp.read_text("utf-8", errors="replace")
    except OSError:
        return ""
    if not numbered and max_lines <= 0:
        return raw
    lines = raw.splitlines()
    if max_lines > 0 and len(lines) > max_lines:
        lines = lines[:max_lines] + [f"... [TRUNCATED AFTER {max_lines} LINES]"]
    if numbered:
        return "\n".join(f"L{idx}: {ln}" for idx, ln in enumerate(lines, start=1))
    return "\n".join(lines)


def _classify_track(rel: str, num_shards: int) -> int:
    if num_shards <= 1:
        return 0
    low = rel.lower()
    if num_shards >= 3 and (
        "test" in low or low.endswith((".md", ".rst")) or "/scripts/" in low or low.startswith("scripts/")
    ):
        return 2
    if any(
        k in low
        for k in ("auth", "perm", "rbac", "sec", "token", "migrat", "alembic", "model", "db", "lock", "gateway", "agent", "cache", "board")
    ):
        return 1
    return 0


def _classify_worker_tier(rel: str, num_shards: int) -> int:
    if num_shards <= 1:
        return 0
    low = rel.lower()
    top = low.split("/", 1)[0]
    if num_shards >= 3 and ("test" in low or top in {"tests", "scripts", "docs"}):
        return 2
    if top in {"frontend", "web", "ui", "client"} or low.endswith((".tsx", ".ts", ".jsx", ".css", ".html")):
        return 1
    return 0


def _load_contracts_excerpt(cf_path: pathlib.Path | None, budget_bytes: int) -> str:
    if cf_path is None or not cf_path.is_file():
        return ""
    raw_c = cf_path.read_text("utf-8", errors="replace")
    txt, _ = _utf8_truncate(raw_c, max(1024, budget_bytes), "\n... [CONTRACTS TRUNCATED]\n")
    return txt


def _pack_worker_micro_shards(
    repo_root: pathlib.Path,
    *,
    files: list[str] | None,
    contracts_file: pathlib.Path | None,
    task_summary: str,
    max_kb: int,
    shards: int,
    ws_path: pathlib.Path | None,
) -> dict[str, Any]:
    """Pack Wave-1 disjoint Owned-Files micro-shards (<=max_kb each) with zero-bridge JSON edit return protocol."""
    target_files = _walk_source_files(repo_root, files)
    if not target_files:
        return {
            "ok": False,
            "mode": "worker",
            "error": (
                "EMPTY_WORKER_BUNDLE: No matching readable source files found for `files`. "
                "Pass explicit relative file paths or directories."
            ),
            "total_changed_files": 0,
            "shards": [],
        }

    eff_kb = max(8, min(int(max_kb), 28))
    max_bytes = eff_kb * 1024
    num_shards = max(1, min(int(shards), 3))

    contracts_txt = _load_contracts_excerpt(contracts_file, min(4096, max_bytes // 5))
    prefix_lines = [
        "[SHARED_WORKER_BUNDLE — INLINE MICRO-SHARD | ZERO materialize_contrib / ZERO stage_for_device | HARD STEP CAP <= 10]",
        "Rules: Read ONLY the verbatim files below. Do NOT call client:*, execute_bash installs, network, or nested subagents.",
        "Return Contract (<= 4 KB): `STATUS: DONE | BLOCKED`, `CONTRACT_GAP:` (for unowned files), and ONE ```json``` block matching `dev_ast_patch`:",
        '```json\n[{"path": "<owned_file>", "hunks": [{"old": "<exact_verbatim_snippet>", "new": "<replacement>"}]}]\n```',
        "Every `old` snippet MUST match the provided file text verbatim (multi-line unique context). Edit ONLY your Owned Files.",
    ]
    if task_summary.strip():
        prefix_lines.extend(["", f"Shared Task Objective: {task_summary.strip()[:800]}"])
    if contracts_txt:
        prefix_lines.extend(["", "## Locked Contracts Excerpt", contracts_txt])
    shared_prefix = "\n".join(prefix_lines).rstrip() + "\n"
    shared_prefix, _ = _utf8_truncate(shared_prefix, max(1536, max_bytes // 3))
    prefix_bytes = len(shared_prefix.encode("utf-8"))

    # Reserve headroom for worker-specific tail + file headers
    usable_per_shard = max(2048, max_bytes - prefix_bytes - 768)

    file_blocks: list[tuple[str, str, int]] = []
    oversized_files: list[dict[str, Any]] = []
    for rel in target_files:
        src = _read_source_file(repo_root, rel, numbered=False)
        lang = _lang_hint(rel)
        block = f"### OWNED FILE: {rel}\n```{lang}\n{src.rstrip()}\n```\n"
        b_len = len(block.encode("utf-8"))
        if b_len > usable_per_shard:
            oversized_files.append({
                "path": rel,
                "bytes": b_len,
                "reason": (
                    f"Exceeds single inline shard payload ({b_len} B > {usable_per_shard} B). "
                    "Handle via local `dev_pack_slices` + `dev_ast_patch` or `contrib://` when `materialize_contrib` is available."
                ),
            })
        else:
            file_blocks.append((rel, block, b_len))

    if not file_blocks:
        return {
            "ok": False,
            "mode": "worker",
            "error": (
                "ALL_FILES_OVERSIZED_FOR_INLINE_WORKER: Every target file exceeds the inline worker "
                f"payload budget ({usable_per_shard} B). Use local `dev_pack_slices` + `dev_ast_patch` "
                "or `dev_snapshot_pack` (`contrib://` when `materialize_contrib` is available)."
            ),
            "total_changed_files": len(target_files),
            "oversized_files": oversized_files,
            "overflow_files": [],
            "shards": [],
        }

    # Disjoint bin-packing by tier affinity first, balancing across shards without splitting or truncating files!
    buckets: list[list[tuple[str, str, int]]] = [[] for _ in range(num_shards)]
    bucket_bytes = [0] * num_shards
    overflow_files: list[str] = []

    # Sort descending within tier by size (First-Fit Decreasing) for tight bin utilization
    for rel, block, b_len in sorted(file_blocks, key=lambda x: (-x[2], x[0])):
        pref = _classify_worker_tier(rel, num_shards)
        # Try preferred bucket if it fits and isn't heavily overloaded, else least-filled fitting bucket
        candidates = [pref] + sorted(
            (i for i in range(num_shards) if i != pref),
            key=lambda i: bucket_bytes[i],
        )
        placed = False
        for idx in candidates:
            if bucket_bytes[idx] + b_len + 16 <= usable_per_shard:
                buckets[idx].append((rel, block, b_len))
                bucket_bytes[idx] += b_len + 16
                placed = True
                break
        if not placed:
            overflow_files.append(rel)

    out_dir = (ws_path / "artifacts" / "swarm" / "worker_shards") if ws_path is not None else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)

    shard_results: list[dict[str, Any]] = []
    worker_idx = 0
    for items in buckets:
        if not items:
            continue
        worker_idx += 1
        agent = f"@worker-{worker_idx}"
        owned = [rel for rel, _, _ in items]
        owned_bullet = "\n".join(f"- {rel}" for rel in owned)
        tail = (
            f"\n[WORKER_ASSIGNMENT]\n"
            f"Worker: {agent}\n"
            f"Owned Files (edit ONLY these):\n{owned_bullet}\n"
            f"Output: STATUS + CONTRACT_GAP (if any) + ONE ```json``` edit array for `dev_ast_patch`.\n"
        )
        tail_bytes = len(tail.encode("utf-8"))
        files_blob = "\n".join(block for _, block, _ in items)
        body = f"{shared_prefix}\n{files_blob}\n"
        body, was_cut = _utf8_truncate(body, max_bytes - tail_bytes)
        prompt_bundle = body + tail
        if len(prompt_bundle.encode("utf-8")) > max_bytes:
            prompt_bundle, _ = _utf8_truncate(prompt_bundle, max_bytes)
            was_cut = True

        shard_path = ""
        if out_dir is not None:
            sp = out_dir / f"worker_{worker_idx}.md"
            sp.write_text(prompt_bundle, encoding="utf-8")
            shard_path = str(sp.resolve())

        shard_results.append({
            "index": worker_idx,
            "track": f"worker-{worker_idx}",
            "agent": agent,
            "bytes": len(prompt_bundle.encode("utf-8")),
            "file_count": len(owned),
            "files": owned,
            "owned_files": owned,
            "truncated": bool(was_cut),
            "shared_all_mode": False,
            "path": shard_path,
            "prompt_bundle": prompt_bundle,
        })

    task_rows = "\n".join(
        f"- [/] W1 {s['agent']} running ({s['file_count']} owned files, {s['bytes']} B)"
        for s in shard_results
    )
    return {
        "ok": True,
        "mode": "worker",
        "effective_mode": "worker",
        "repo": str(repo_root),
        "max_kb": eff_kb,
        "max_bytes": max_bytes,
        "total_changed_files": sum(s["file_count"] for s in shard_results),
        "packed_file_count": sum(s["file_count"] for s in shard_results),
        "overflow_files": sorted(overflow_files),
        "oversized_files": oversized_files,
        "shared_all_mode": False,
        "shards": shard_results,
        "overview_task_rows": task_rows,
        "overview_sync_hint": (
            "Dispatch all Wave-1 @worker-* shards in parallel via `invoke_subagent` (zero `materialize_contrib` needed), "
            "update Mac-local `artifacts/planner/task.md` via `client:write_to_file`, then apply returned JSON edits "
            "in 1 turn via `dev_ast_patch(edits=..., best_effort=True, run_verify=True, verify_seams=True)`."
        ),
    }


def pack_inline_review_shards(
    repo: pathlib.Path,
    *,
    base: str = "HEAD",
    files: list[str] | None = None,
    contracts_file: str = "",
    max_kb: int = 26,
    shards: int = 3,
    workspace_dir: str = "",
    mode: str = "auto",
    task_summary: str = "",
) -> dict[str, Any]:
    """Build 1..3 strictly bounded `<= max_kb` UTF-8 inline shards for Review, Audit, or Wave-1 Workers."""
    repo_root = repo.resolve()
    ws_path, ws_err = _check_abs_path(workspace_dir, "workspace_dir")
    if ws_err:
        return {"ok": False, "error": ws_err}
    cf_path, cf_err = _check_abs_path(contracts_file, "contracts_file")
    if cf_err:
        return {"ok": False, "error": cf_err}

    norm_mode = (mode or "auto").strip().lower()
    if norm_mode not in _VALID_MODES:
        return {"ok": False, "error": f"INVALID_MODE: `{mode}` must be one of {sorted(_VALID_MODES)}."}

    if norm_mode == "worker":
        return _pack_worker_micro_shards(
            repo_root,
            files=files,
            contracts_file=cf_path,
            task_summary=task_summary,
            max_kb=max_kb,
            shards=shards,
            ws_path=ws_path,
        )

    eff_kb = max(4, min(int(max_kb), 28))
    max_bytes = eff_kb * 1024
    num_shards = max(1, min(int(shards), len(_TRACKS)))
    active_tracks = list(_TRACKS[:num_shards])

    effective_mode = norm_mode
    effective_base = base
    fallback_reason = ""

    # Auto-detect directory targets -> switch directly to `audit` source-sampling mode
    has_dir_target = bool(
        files and any((repo_root / f.strip().replace("\\", "/").lstrip("./")).is_dir() for f in files if f.strip())
    )
    if effective_mode == "auto" and has_dir_target:
        effective_mode = "audit"
        fallback_reason = "directory_target_used_audit_source_mode"

    items_data: list[tuple[str, str, str]] = []  # (rel, content_text, block_kind: "diff"|"source")

    if effective_mode in ("auto", "diff"):
        changed = _discover_diff_files(repo_root, effective_base, files)
        for rel in changed:
            dtxt = _get_file_diff(repo_root, rel, effective_base)
            if dtxt:
                items_data.append((rel, dtxt, "diff"))

        # Clean-commit auto-fallback: when HEAD worktree is clean and no explicit files given, review last commit!
        if not items_data and not files and effective_base == "HEAD" and _has_parent_commit(repo_root):
            effective_base = "HEAD~1..HEAD"
            fallback_reason = "clean_worktree_used_last_commit"
            changed = _discover_diff_files(repo_root, effective_base, None)
            for rel in changed:
                dtxt = _get_file_diff(repo_root, rel, effective_base)
                if dtxt:
                    items_data.append((rel, dtxt, "diff"))

        # Auto-mode explicit committed files with no diff -> switch to audit source reading
        if not items_data and files and effective_mode == "auto":
            effective_mode = "audit"
            fallback_reason = "committed_files_used_audit_source_mode"

    if effective_mode == "audit":
        audit_files = _walk_source_files(repo_root, files)
        for rel in audit_files:
            src = _read_source_file(repo_root, rel, numbered=True, max_lines=220)
            if src.strip():
                items_data.append((rel, src, "source"))

    # Fail-Closed Empty Guard: NEVER emit 3 empty shards that waste 30-45s on empty subagents!
    if not items_data:
        return {
            "ok": False,
            "mode": norm_mode,
            "effective_mode": effective_mode,
            "base": base,
            "effective_base": effective_base,
            "fallback_reason": fallback_reason,
            "error": (
                "EMPTY_REVIEW_BUNDLE: No uncommitted diff, recent commit diff (HEAD~1..HEAD), or matching "
                "source files found. Do NOT dispatch empty Cloud subagents; pass `base='<rev1>..<rev2>'` "
                "or `mode='audit', files=['<dir_or_file>']`."
            ),
            "total_changed_files": 0,
            "shards": [],
        }

    contracts_txt = _load_contracts_excerpt(cf_path, max_bytes // 4)
    file_idx = "\n".join(f"- {rel}" for rel, _, _ in items_data[:60])
    if len(items_data) > 60:
        file_idx += f"\n- ... (+{len(items_data) - 60} more)"
    mode_tag = f"Mode: {effective_mode} | Base: {effective_base}"
    if fallback_reason:
        mode_tag += f" ({fallback_reason})"
    prefix_parts = [
        "[SHARED_REVIEW_BUNDLE — BYTE-IDENTICAL PREFIX | HARD STEP CAP <= 8 | READ-ONLY | NO client:* / NO NETWORK]",
        f"{mode_tag} | Files ({len(items_data)}):",
        file_idx,
    ]
    if contracts_txt:
        prefix_parts.extend(["", "## Locked Contracts Excerpt", contracts_txt])
    shared_prefix = "\n".join(prefix_parts).rstrip() + "\n"
    shared_prefix, _ = _utf8_truncate(shared_prefix, max(1024, max_bytes // 3))

    def _format_block(rel: str, text: str, kind: str) -> str:
        if kind == "diff":
            return f"### DIFF: {rel}\n```diff\n{text}\n```"
        lang = _lang_hint(rel)
        return f"### FILE: {rel}\n```{lang}\n{text}\n```"

    full_blob = "\n\n".join(_format_block(rel, txt, kind) for rel, txt, kind in items_data)
    max_mission_bytes = max(len(t["mission"].encode("utf-8")) for t in active_tracks) + 180

    full_candidate = f"{shared_prefix}\n{full_blob}\n"
    shared_all_mode = len(full_candidate.encode("utf-8")) + max_mission_bytes <= max_bytes

    buckets: list[list[tuple[str, str, str]]] = [[] for _ in range(num_shards)]
    if not shared_all_mode:
        bucket_sizes = [0] * num_shards
        for rel, txt, kind in items_data:
            idx = _classify_track(rel, num_shards)
            min_idx = min(range(num_shards), key=lambda i: bucket_sizes[i])
            if bucket_sizes[idx] > max_bytes and bucket_sizes[min_idx] < bucket_sizes[idx]:
                idx = min_idx
            buckets[idx].append((rel, txt, kind))
            bucket_sizes[idx] += len(txt.encode("utf-8"))

    out_dir = (ws_path / "artifacts" / "review") if ws_path is not None else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)

    shard_results: list[dict[str, Any]] = []
    for i, trk in enumerate(active_tracks):
        tail = (
            f"\n[TRACK_ASSIGNMENT]\n"
            f"Agent: {trk['agent']} ({trk['track']})\n"
            f"Mission: {trk['mission']}\n"
        )
        tail_bytes = len(tail.encode("utf-8"))
        prefix_bytes = len(shared_prefix.encode("utf-8"))
        diff_budget = max(512, max_bytes - prefix_bytes - tail_bytes - 32)

        if shared_all_mode:
            trk_files = [rel for rel, _, _ in items_data]
            diff_section = full_blob
            truncated = False
        else:
            items = buckets[i]
            trk_files = [rel for rel, _, _ in items]
            parts: list[str] = []
            used = 0
            truncated = False
            per_file_cap = max(1024, diff_budget // max(1, len(items)))
            for rel, txt, kind in items:
                rem = diff_budget - used
                if rem < 256:
                    truncated = True
                    break
                lang = "diff" if kind == "diff" else _lang_hint(rel)
                hdr_tag = "DIFF" if kind == "diff" else "FILE"
                block_hdr = f"### {hdr_tag}: {rel}\n```{lang}\n"
                block_ftr = "\n```\n"
                avail = max(
                    128,
                    min(rem, max(per_file_cap, rem // 2)) - len(block_hdr.encode("utf-8")) - len(block_ftr.encode("utf-8")),
                )
                clipped_d, was_cut = _utf8_truncate(txt, avail, "\n... [FILE TRUNCATED]\n")
                if was_cut:
                    truncated = True
                block = f"{block_hdr}{clipped_d}{block_ftr}"
                if used + len(block.encode("utf-8")) > diff_budget:
                    block, _ = _utf8_truncate(block, max(128, diff_budget - used))
                    truncated = True
                parts.append(block)
                used += len(block.encode("utf-8"))
            diff_section = "\n".join(parts) if parts else "(No assigned files in this shard; audit shared contracts & global invariants.)"

        bundle_body = f"{shared_prefix}\n{diff_section}\n"
        bundle_body, body_cut = _utf8_truncate(bundle_body, max_bytes - tail_bytes)
        prompt_bundle = bundle_body + tail
        if len(prompt_bundle.encode("utf-8")) > max_bytes:
            prompt_bundle, _ = _utf8_truncate(prompt_bundle, max_bytes)
            body_cut = True

        shard_path = ""
        if out_dir is not None:
            sp = out_dir / f"shard_{i + 1}_{trk['track']}.md"
            sp.write_text(prompt_bundle, encoding="utf-8")
            shard_path = str(sp.resolve())

        shard_results.append({
            "index": i + 1,
            "track": trk["track"],
            "agent": trk["agent"],
            "bytes": len(prompt_bundle.encode("utf-8")),
            "file_count": len(trk_files),
            "files": trk_files,
            "truncated": bool(truncated or body_cut),
            "shared_all_mode": shared_all_mode,
            "path": shard_path,
            "prompt_bundle": prompt_bundle,
        })

    task_rows = "\n".join(f"- [/] W3 {s['agent']} running ({s['file_count']} files, {s['bytes']} B)" for s in shard_results)
    return {
        "ok": True,
        "mode": norm_mode,
        "effective_mode": effective_mode,
        "repo": str(repo_root),
        "base": base,
        "effective_base": effective_base,
        "fallback_reason": fallback_reason,
        "max_kb": eff_kb,
        "max_bytes": max_bytes,
        "total_changed_files": len(items_data),
        "shared_all_mode": shared_all_mode,
        "shards": shard_results,
        "overview_task_rows": task_rows,
        "overview_sync_hint": (
            "Dispatch all shards via `invoke_subagent` FIRST, update Mac-local `artifacts/planner/task.md` via "
            "`client:write_to_file` (NEVER unprefixed Cloud `write_to_file`), and run local `dev_fast_verify` "
            "during the ~20s Cloud review window."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pack 1..3 deterministic <=26KB inline shards for Review, Audit, or Wave-1 Workers.")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--mode", default="auto", choices=sorted(_VALID_MODES))
    ap.add_argument("--files", nargs="*", default=None)
    ap.add_argument("--contracts", default="")
    ap.add_argument("--task-summary", default="")
    ap.add_argument("--max-kb", type=int, default=26)
    ap.add_argument("--shards", type=int, default=3)
    ap.add_argument("--workspace-dir", default="")
    ap.add_argument("--json", action="store_true")
    ns = ap.parse_args(argv)

    res = pack_inline_review_shards(
        pathlib.Path(ns.repo),
        base=ns.base,
        files=ns.files,
        contracts_file=ns.contracts,
        max_kb=ns.max_kb,
        shards=ns.shards,
        workspace_dir=ns.workspace_dir,
        mode=ns.mode,
        task_summary=ns.task_summary,
    )
    if ns.json or not res.get("ok"):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for s in res["shards"]:
            print(f"=== Shard {s['index']}: {s['agent']} ({s['bytes']} B, {s['file_count']} files) ===")
            if s["path"]:
                print(f"Saved: {s['path']}")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
