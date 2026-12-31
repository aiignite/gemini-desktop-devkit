#!/usr/bin/env python3
"""
dev_turbo.py — Universal zero-popup local codebase probe, contract packer & concurrent verifier.

Works on ANY repository (Python, TypeScript/JS, Go, Rust, Monorepo) without hardcoded domain assumptions.
Optionally reads `<repo>/.gemini-devkit.json` for custom verify lanes, gate_cmds, ignore dirs, and skill roots.

Subcommands:
  map         [--repo .] [--write]              Generate compact repository architecture map (<10KB)
  ctx         <keywords...> [--repo .]          Single-turn <0.5s domain context + AST outline + local skills
  domain-pack <targets...> [--budget-kb 120]    Full-source 1-2 hop domain bundle (Gemini 1M+ KV-Cache friendly)
  audit-pack  <targets...> [--repo .]           <0.3s 3-hop topology + house rules + Python/TS static audit radar
  pack        [--files ...] [--slices ...]      32KB-capped multi-file outline & exact line-range slicer
  trace       <symbol> [--callers-only]         Denoised symbol call-chain search ([DEF] vs [CALL])
  debt        [paths...] [--strict] [--json]    Scan `shortcut:` / `ponytail:` technical debt ledger & triggers
  check-docs  <files...> [--repo .]             Verify Markdown doc links & inline code file paths exist on disk
  skills      [keyword] [--read]                Discover & inspect local SSOT skills (.claude/.cursor/.agents)
  apply-patch <patches...> [--dry-run]          Atomic unified `.patch` apply with Python/JSON syntax rollback
  task-tick   --file <task.md> [--done/--active] <10ms checklist ticker for planner task.md
  verify      <files...> [--pytest ...]         Concurrent syntax, lint, guardrails, doc-paths, gates & tests
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import os
import pathlib
import py_compile
import re
import shlex
import shutil
import subprocess
import time
from typing import Any

DEFAULT_IGNORE_DIRS = {
    ".git", "node_modules", ".venv", "venv", "dist", "build", "__pycache__",
    ".next", ".nuxt", "target", "coverage", ".pytest_cache", ".mypy_cache",
    ".ruff_cache", ".tmp_agent", "backups",
}

DEFAULT_SKILL_ROOTS = [".claude/skills", ".cursor/skills", ".agents/skills"]
CODE_EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".java", ".vue", ".svelte"}
TS_REL_IMPORT_RE = re.compile(r"(?:from|import)\s*(?:\(\s*)?['\"](\.\.?(?:\/[^'\"]*)?)['\"]")
SHORTCUT_RE = re.compile(r"(?:#|//|/\*+)\s*(shortcut|ponytail|gemini-ponytail)\s*:\s*(.+?)(?:\*/)?$", re.IGNORECASE)
_SHELL_META_RE = re.compile(r"[;&|`$><\r\n]")


def _sanitize_cli_args(raw: str) -> str:
    """Safely tokenize & shlex.quote test CLI args, rejecting shell metacharacters."""
    s = raw.strip()
    if not s:
        return ""
    if _SHELL_META_RE.search(s):
        raise ValueError(f"Unsafe shell metacharacters rejected in test args: {s!r}")
    return " ".join(shlex.quote(tok) for tok in shlex.split(s))
TRIGGER_HINT_RE = re.compile(
    r"(?:,|;|—|--|\bwhen\b|\bif\b|\bonce\b|\bafter\b|\bexceeds?\b|\bupgrade\b|\breplace\b|\bremove\b|当|超过|达到|待|一旦|若)",
    re.IGNORECASE,
)
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]+)\)")
MD_INLINE_PATH_RE = re.compile(
    r"`([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+\.[A-Za-z0-9_]+(?::L?\d+(?:-L?\d+)?)?)`"
)
PLANNED_LINE_HINT_RE = re.compile(
    r"(?:\[NEW\]|\(new\)|新建|新增|待建|拟新增|拟建|已删除|删除|removed|deleted|planned|proposed|示例|example)",
    re.IGNORECASE,
)


def _find_rg_bin() -> str | None:
    found = shutil.which("rg")
    if found:
        return found
    for cand in ("/opt/homebrew/bin/rg", "/usr/local/bin/rg"):
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    return None


def _check_ts_relative_imports(repo: pathlib.Path, rel: str, txt: str) -> list[str]:
    base_dir = (repo / rel).parent
    errs: list[str] = []
    exts = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".json", "/index.ts", "/index.tsx", "/index.js")
    for idx, ln in enumerate(txt.splitlines(), 1):
        s = ln.strip()
        if s.startswith(("//", "*")):
            continue
        for m in TS_REL_IMPORT_RE.finditer(ln):
            raw_imp = m.group(1).split("?")[0]
            cand_base = (base_dir / raw_imp).resolve()
            stripped = re.sub(r"\.(js|jsx|mjs)$", "", str(cand_base))
            found = any(pathlib.Path(str(cand_base) + ext).is_file() for ext in exts) or any(
                pathlib.Path(stripped + ext).is_file() for ext in (".ts", ".tsx")
            )
            if not found:
                errs.append(f"{rel}:{idx}: BROKEN_RELATIVE_IMPORT `{raw_imp}` does not resolve on disk")
    return errs[:10]


def check_doc_code_paths(repo: pathlib.Path, doc_files: list[str]) -> list[str]:
    """Verify Markdown links and repo-scoped inline backtick code paths exist on disk."""
    errs: list[str] = []
    top_entries = {p.name for p in repo.iterdir()} if repo.is_dir() else set()

    for raw_doc in doc_files:
        rel_doc = raw_doc.strip().lstrip("/")
        if not rel_doc.endswith(".md"):
            continue
        doc_fp = (repo / rel_doc).resolve()
        if not doc_fp.is_file():
            continue
        txt = doc_fp.read_text("utf-8", errors="ignore")
        in_fence = False
        for idx, ln in enumerate(txt.splitlines(), 1):
            stripped = ln.strip()
            if stripped.startswith("```"):
                in_fence = not in_fence
                continue
            if in_fence or PLANNED_LINE_HINT_RE.search(ln):
                continue

            # 1. Markdown links `[label](path#L10)` or `file:///abs/path#L10`
            for m_link in MD_LINK_RE.finditer(ln):
                target = m_link.group(1).strip()
                if target.startswith(("http://", "https://", "mailto:", "#", "data:")):
                    continue
                clean = target.split("#", 1)[0].split("?", 1)[0]
                if not clean:
                    continue
                if clean.startswith("file://"):
                    abs_p = pathlib.Path(clean.removeprefix("file://"))
                    try:
                        abs_p.relative_to(repo)
                    except ValueError:
                        continue
                    if not abs_p.exists():
                        errs.append(f"{rel_doc}:{idx}: MISSING_DOC_CODE_PATH `{clean}` does not exist on disk")
                else:
                    cand_rel = (doc_fp.parent / clean).resolve()
                    cand_root = (repo / clean.lstrip("/")).resolve()
                    if not cand_rel.exists() and not cand_root.exists():
                        errs.append(f"{rel_doc}:{idx}: MISSING_DOC_CODE_PATH `{clean}` does not exist on disk")

            # 2. Inline backtick repo-relative paths `` `backend/app/foo.py` ``
            for m_code in MD_INLINE_PATH_RE.finditer(ln):
                raw_ref = m_code.group(1)
                clean_ref = re.sub(r":L?\d+(?:-L?\d+)?$", "", raw_ref)
                first_seg = clean_ref.split("/", 1)[0]
                if first_seg in (".", "..") or first_seg not in top_entries:
                    continue
                if not (repo / clean_ref).exists():
                    errs.append(f"{rel_doc}:{idx}: MISSING_DOC_CODE_PATH `{clean_ref}` does not exist on disk")
    return errs[:30]


def load_devkit_config(repo: pathlib.Path) -> dict[str, Any]:
    cfg_path = repo / ".gemini-devkit.json"
    base: dict[str, Any] = {
        "project_name": repo.name, "map_output": "docs/AI_MAP.md",
        "skill_roots": list(DEFAULT_SKILL_ROOTS), "doc_roots": ["docs", "README.md", "AGENTS.md", "CLAUDE.md"],
        "ignore_dirs": sorted(DEFAULT_IGNORE_DIRS),
        "verify_lanes": {
            "python_syntax": True, "ruff_undefined": "ruff check --select F821 {py_files}",
            "tsc": "", "pytest": "pytest {pytest_args} -q", "vitest": "npx vitest run {vitest_args}",
        },
        "guardrails": {
            "max_new_file_lines": 1000, "monolith_baseline": "", "forbid_ts_any": True,
            "check_ts_relative_imports": True, "check_doc_code_paths": True,
        },
        "hooks": {"design_pack_cmd": "", "audit_pack_cmd": "", "verify_cmd": "", "gate_cmds": []},
    }
    if cfg_path.is_file():
        try:
            for k, v in json.loads(cfg_path.read_text("utf-8")).items():
                base[k] = {**base[k], **v} if (isinstance(v, dict) and isinstance(base.get(k), dict)) else v
        except Exception:
            pass
    return base


def _ignore_set(cfg: dict[str, Any]) -> set[str]:
    return set(cfg.get("ignore_dirs") or DEFAULT_IGNORE_DIRS)


_GIT_LS_CACHE: dict[tuple[str, int, int, int], list[pathlib.Path]] = {}


def list_repo_files(repo: pathlib.Path, cfg: dict[str, Any], limit: int = 50000) -> list[pathlib.Path]:
    ignored = _ignore_set(cfg)
    idx_fp = repo / ".git/index"
    if idx_fp.is_file():
        try:
            st = idx_fp.stat()
            ckey = (str(repo.resolve()), st.st_mtime_ns, st.st_size, limit)
            if ckey in _GIT_LS_CACHE:
                return list(_GIT_LS_CACHE[ckey])
            r = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=str(repo), capture_output=True, check=False, timeout=15)
            if r.returncode == 0 and r.stdout:
                out = [
                    repo / rel
                    for raw in r.stdout.split(b"\x00")
                    if raw
                    for rel in (raw.decode("utf-8", "surrogateescape"),)
                    if not rel.rsplit("/", 1)[-1].startswith(".DS_Store") and not any(p in ignored for p in rel.split("/")[:-1]) and (repo / rel).is_file()
                ][:limit]
                if out:
                    _GIT_LS_CACHE.clear()
                    _GIT_LS_CACHE[ckey] = out
                    return list(out)
        except (OSError, subprocess.SubprocessError):
            pass
    results: list[pathlib.Path] = []
    for root, dirs, files in os.walk(repo):
        dirs[:] = sorted(d for d in dirs if d not in ignored and not d.startswith(".git"))
        for fname in sorted(files):
            if not fname.startswith(".DS_Store"):
                results.append(pathlib.Path(root) / fname)
                if len(results) >= limit:
                    return results
    return results


def discover_local_skills(repo: pathlib.Path, cfg: dict[str, Any]) -> list[dict[str, str]]:
    skills: list[dict[str, str]] = []
    seen: set[str] = set()
    for root_rel in cfg.get("skill_roots") or DEFAULT_SKILL_ROOTS:
        root_dir = repo / root_rel
        if not root_dir.is_dir():
            continue
        for skill_md in sorted(root_dir.glob("*/SKILL.md")):
            name = skill_md.parent.name
            rel = str(skill_md.relative_to(repo))
            if rel in seen:
                continue
            seen.add(rel)
            desc = ""
            try:
                head = skill_md.read_text("utf-8", errors="ignore")[:1200]
                m_name = re.search(r"^name:\s*(.+)$", head, re.MULTILINE)
                m_desc = re.search(r"^description:\s*(.+)$", head, re.MULTILINE)
                if m_name:
                    name = m_name.group(1).strip().strip("'\"")
                if m_desc:
                    desc = m_desc.group(1).strip().strip("'\"")
            except Exception:
                pass
            skills.append({"name": name, "path": rel, "description": desc[:180]})
    return skills


def outline_file(path: pathlib.Path, repo: pathlib.Path) -> str:
    rel = str(path.relative_to(repo))
    try:
        text = path.read_text("utf-8", errors="ignore")
    except Exception as exc:
        return f"### {rel} (unreadable: {exc})"
    lines = text.splitlines()
    header = f"### {rel} ({len(lines)} lines)"
    suffix = path.suffix.lower()
    items: list[str] = []

    if suffix == ".py":
        try:
            tree = ast.parse(text)
            for node in tree.body:
                if isinstance(node, ast.ClassDef):
                    bases = [ast.unparse(b) for b in node.bases] if node.bases else []
                    base_str = f"({', '.join(bases)})" if bases else ""
                    items.append(f"- L{node.lineno}-L{node.end_lineno} `class {node.name}{base_str}`")
                    for sub in node.body[:28]:
                        if isinstance(sub, ast.AnnAssign) and isinstance(sub.target, ast.Name):
                            cname = sub.target.id
                            ann_s = ast.unparse(sub.annotation) if sub.annotation else "Any"
                            val_s = ast.unparse(sub.value) if sub.value else ""
                            pk_s = f" [PK!=id:{cname}]" if ("primary_key=True" in val_s and cname != "id") else ""
                            trap_s = (
                                " [STR-UUID-TRAP]"
                                if (
                                    cname.endswith(("_id", "_uid"))
                                    and ("str" in ann_s or "String" in val_s)
                                    and "UUID" not in ann_s
                                    and "UUID" not in val_s
                                )
                                else ""
                            )
                            if pk_s or trap_s:
                                items.append(f"  - L{sub.lineno} `{cname}: {ann_s}`{pk_s}{trap_s}")
                        elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            args = ", ".join(a.arg for a in sub.args.args[:6])
                            items.append(f"  - L{sub.lineno}-L{sub.end_lineno} `{sub.name}({args})`")
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    args = ", ".join(a.arg for a in node.args.args[:6])
                    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                    items.append(f"- L{node.lineno}-L{node.end_lineno} `{prefix} {node.name}({args})`")
        except SyntaxError as exc:
            items.append(f"- [SyntaxError L{exc.lineno}] {exc.msg}")
    elif suffix in {".ts", ".tsx", ".js", ".jsx"}:
        pat = re.compile(
            r"^\s*(export\s+(?:default\s+)?)?(async\s+)?(function|class|interface|type|const|enum)\s+([A-Za-z0-9_]+)"
        )
        for i, ln in enumerate(lines, 1):
            m = pat.match(ln)
            if m:
                items.append(f"- L{i} `{ln.strip()[:110]}`")
    elif suffix == ".go":
        pat = re.compile(r"^(func|type)\s+(.+?)\s*[\{\(]")
        for i, ln in enumerate(lines, 1):
            if pat.match(ln):
                items.append(f"- L{i} `{ln.strip()[:110]}`")
    elif suffix == ".rs":
        pat = re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?(fn|struct|enum|trait|impl)\s+([A-Za-z0-9_<>, ]+)")
        for i, ln in enumerate(lines, 1):
            if pat.match(ln):
                items.append(f"- L{i} `{ln.strip()[:110]}`")
    elif suffix == ".md":
        for i, ln in enumerate(lines, 1):
            if ln.startswith("#"):
                items.append(f"- L{i} {ln.strip()[:100]}")

    if not items:
        return header + "\n- (no top-level symbols extracted)"
    return header + "\n" + "\n".join(items[:60])


def build_repo_map(repo: pathlib.Path, cfg: dict[str, Any]) -> str:
    ignored = _ignore_set(cfg)
    top_dirs: list[tuple[str, list[str], int]] = []
    manifest_files: list[str] = []

    for child in sorted(repo.iterdir()):
        if child.name in ignored or child.name.startswith("."):
            continue
        if child.is_file():
            if child.name in {
                "package.json",
                "pyproject.toml",
                "Cargo.toml",
                "go.mod",
                "Makefile",
                "AGENTS.md",
                "CLAUDE.md",
                "README.md",
                ".gemini-devkit.json",
            }:
                manifest_files.append(child.name)
            continue
        subs = sorted(
            d.name for d in child.iterdir() if d.is_dir() and d.name not in ignored and not d.name.startswith(".")
        )[:12]
        code_cnt = sum(
            1 for p in child.rglob("*") if p.is_file() and not any(part in ignored for part in p.parts)
        )
        top_dirs.append((child.name, subs, code_cnt))

    skills = discover_local_skills(repo, cfg)
    out = [
        f"# Architecture Map — {cfg.get('project_name', repo.name)}",
        "",
        f"> Generated by `dev_turbo.py map` | Root: `{repo.name}` | Local skills: `{len(skills)}`",
        "",
        "## Root Manifests",
        "- " + (", ".join(f"`{m}`" for m in manifest_files) if manifest_files else "(none)"),
        "",
        "## Directory Overview",
        "| Directory | Subdirectories (sample) | File Count |",
        "| :--- | :--- | ---: |",
    ]
    for name, subs, cnt in top_dirs[:40]:
        sub_str = ", ".join(f"`{s}`" for s in subs) if subs else "-"
        out.append(f"| `{name}/` | {sub_str} | {cnt} |")

    if skills:
        out += ["", "## Local SSOT Skills (Sample)", "| Skill | Path | Summary |", "| :--- | :--- | :--- |"]
        for sk in skills[:25]:
            out.append(f"| `{sk['name']}` | `{sk['path']}` | {sk['description'][:90]} |")

    return "\n".join(out) + "\n"


def resolve_files(repo: pathlib.Path, cfg: dict[str, Any], keywords: list[str], limit: int = 16) -> list[pathlib.Path]:
    all_files = list_repo_files(repo, cfg)
    kws = [k.lower() for k in keywords if k.strip()]
    scored: list[tuple[int, pathlib.Path]] = []
    for f in all_files:
        rel = str(f.relative_to(repo))
        low = rel.lower()
        score = 0
        for kw in kws:
            if f.stem.lower() == kw:
                score += 10
            elif kw in f.name.lower():
                score += 6
            elif kw in low:
                score += 3
        if score > 0:
            if f.suffix.lower() in CODE_EXTENSIONS:
                score += 2
            scored.append((score, f))
    scored.sort(key=lambda x: (-x[0], len(str(x[1]))))
    return [f for _, f in scored[:limit]]


def build_context_pack(
    repo: pathlib.Path,
    keywords: list[str],
    target_files: list[str] | None = None,
    max_chars: int = 28000,
) -> str:
    cfg = load_devkit_config(repo)
    hook_cmd = str((cfg.get("hooks") or {}).get("design_pack_cmd") or "").strip()
    if hook_cmd:
        kw_str = " ".join(shlex.quote(k) for k in keywords if k.strip())
        files_str = " ".join(shlex.quote(f) for f in (target_files or []) if f.strip())
        files_flag = f"--files {files_str}" if files_str else ""
        rendered = hook_cmd.format(
            repo=shlex.quote(str(repo)),
            keywords=kw_str,
            files=files_str,
            files_flag=files_flag,
        ).strip()
        try:
            r = subprocess.run(rendered, shell=True, cwd=str(repo), capture_output=True, text=True, timeout=30)
            if r.returncode == 0 and r.stdout.strip():
                out_txt = r.stdout.strip()
                if len(out_txt) > max_chars:
                    return out_txt[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(out_txt)} chars]"
                return out_txt
        except Exception:
            pass

    parts: list[str] = [
        f"# Context Pack: {', '.join(keywords) or repo.name}",
        f"> Repo: `{repo.name}` | Config: `{'.gemini-devkit.json' if (repo / '.gemini-devkit.json').is_file() else 'auto'}`",
    ]

    skills = discover_local_skills(repo, cfg)
    low_kws = [k.lower() for k in keywords if k.strip()]
    matched_skills = [
        s
        for s in skills
        if not low_kws
        or any(k in s["name"].lower() or k in s["description"].lower() for k in low_kws)
    ]
    if matched_skills:
        parts.append("## Matching Local Skills")
        for s in matched_skills[:10]:
            parts.append(f"- `{s['name']}` (`{s['path']}`): {s['description']}")

    selected: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()
    for rel in target_files or []:
        p = _safe_in_repo(repo, rel)
        if p and p.is_file() and p not in seen:
            selected.append(p); seen.add(p)
    for f in resolve_files(repo, cfg, keywords, limit=14):
        if f not in seen: selected.append(f); seen.add(f)

    parts.append("## Symbol Outlines & Contracts")
    for f in selected:
        parts.append(outline_file(f, repo))

    joined = "\n\n".join(parts)
    if len(joined) > max_chars:
        return joined[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(joined)} chars]"
    return joined


def build_audit_pack(
    repo: pathlib.Path,
    targets: list[str],
    max_chars: int = 28000,
) -> str:
    try:
        from engine import audit_engine as _audit_engine
    except ImportError:
        import audit_engine as _audit_engine  # type: ignore[no-redef]

    cfg = load_devkit_config(repo)
    return _audit_engine.build_universal_audit_pack(
        repo,
        cfg,
        None,
        targets,
        max_chars=max_chars,
    )


def _safe_in_repo(repo: pathlib.Path, raw: str) -> pathlib.Path | None:
    s = raw.strip().replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    if not s or s.startswith("/") or ".." in pathlib.PurePosixPath(s).parts:
        return None
    p, r = (repo / s).resolve(), repo.resolve()
    return p if (p == r or r in p.parents) else None


def pack_slices(
    repo: pathlib.Path,
    files: list[str] | None = None,
    slices: list[str] | None = None,
    grep: str = "",
    max_chars: int = 32000,
    outline_only: bool = False,
) -> str:
    out: list[str] = []
    for rel in files or []:
        p = _safe_in_repo(repo, rel)
        out.append(outline_file(p, repo) if p and p.is_file() else f"### {rel} (outside repo or not found)")
    if outline_only:
        text = "\n\n".join(out) if out else "(empty outline)"
        if len(text) > max_chars:
            return text[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(text)} chars]"
        return text
    for spec in slices or []:
        if ":" not in spec:
            p = _safe_in_repo(repo, spec)
            if p and p.is_file():
                lines = p.read_text("utf-8", errors="ignore").splitlines()
                out.append(f"### {spec} (L1-L{min(120, len(lines))}/{len(lines)})\n```\n" + "\n".join(f"{i}: {ln}" for i, ln in enumerate(lines[:120], 1)) + "\n```")
            else:
                out.append(f"### {spec} (outside repo or not found)")
            continue
        rel, rng_str = spec.rsplit(":", 1)
        p = _safe_in_repo(repo, rel)
        if not p or not p.is_file():
            out.append(f"### {rel} (outside repo or not found)"); continue
        lines = p.read_text("utf-8", errors="ignore").splitlines()
        for part in (x.strip() for x in rng_str.split(",")):
            if "-" in part:
                s_s, e_s = part.split("-", 1)
                s_i, e_i = max(1, int(s_s)), min(len(lines), int(e_s))
            else:
                s_i = e_i = max(1, min(len(lines), int(part)))
            out.append(f"### {rel}:{s_i}-{e_i} (total {len(lines)})\n```\n" + "\n".join(f"{i}: {lines[i - 1]}" for i in range(s_i, e_i + 1)) + "\n```")

    if grep:
        out.append("## Ripgrep Matches\n" + trace_symbol(repo, grep, scopes=files or [], max_results=40))

    text = "\n\n".join(out) if out else "(empty pack)"
    if len(text) > max_chars:
        return text[:max_chars] + f"\n\n... [TRUNCATED at {max_chars}/{len(text)} chars]"
    return text


def _is_symbol_definition(line_body: str, symbol: str) -> bool:
    esc = re.escape(symbol)
    s = line_body.strip()
    patterns = (
        rf"^(?:async\s+)?def\s+{esc}\b",
        rf"^class\s+{esc}\b",
        rf"^(?:export\s+(?:default\s+)?)?(?:async\s+)?(?:function|class|interface|type|const|let|var|enum)\s+{esc}\b",
        rf"^(?:func(?:\s*\([^)]*\))?|type)\s+{esc}\b",
        rf"^(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:fn|struct|enum|trait|type|const)\s+{esc}\b",
    )
    return any(re.search(pat, s) for pat in patterns)


def trace_symbol(
    repo: pathlib.Path,
    symbol: str,
    scopes: list[str] | None = None,
    max_results: int = 60,
    callers_only: bool = False,
) -> str:
    cfg = load_devkit_config(repo)
    rg_bin = _find_rg_bin()
    raw_hits: list[tuple[str, str, str]] = []

    if rg_bin:
        cmd = [rg_bin, "-n", "--no-heading", "--max-count", "20", "--fixed-strings", symbol]
        for ig in _ignore_set(cfg):
            cmd.extend(["--glob", f"!{ig}/**"])
        if scopes:
            cmd.extend(scopes)
        else:
            cmd.append(".")
        res = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, timeout=20)
        for ln in res.stdout.splitlines():
            if not ln.strip():
                continue
            parts = ln.split(":", 2)
            if len(parts) == 3:
                rel_p = parts[0].removeprefix("./")
                raw_hits.append((rel_p, parts[1], parts[2].strip()[:140]))
    else:
        for f in list_repo_files(repo, cfg):
            rel_p = str(f.relative_to(repo))
            if scopes and not any(rel_p.startswith(sc.rstrip("/")) for sc in scopes):
                continue
            try:
                if f.stat().st_size > 2_000_000:
                    continue
                for idx, ln in enumerate(f.read_text("utf-8", errors="ignore").splitlines(), 1):
                    if symbol in ln:
                        raw_hits.append((rel_p, str(idx), ln.strip()[:140]))
                        if len(raw_hits) >= max_results * 3:
                            break
            except Exception:
                continue

    formatted: list[str] = []
    for rel_p, lno, body in raw_hits:
        is_def = _is_symbol_definition(body, symbol)
        if callers_only and is_def:
            continue
        tag = "DEF" if is_def else "CALL"
        formatted.append(f"{rel_p}:{lno}: [{tag}] {body}")
        if len(formatted) >= max_results:
            break
    return "\n".join(formatted) if formatted else "(no matches)"


def scan_shortcut_debt(repo: pathlib.Path, paths: list[str] | None = None) -> dict[str, Any]:
    """Scan repository for `# shortcut:` / `// shortcut:` / `ponytail:` technical debt markers."""
    import io, tokenize

    cfg = load_devkit_config(repo)
    scoped = [p.strip().lstrip("/") for p in (paths or []) if p.strip()]
    rg_bin, debt_exts = _find_rg_bin(), CODE_EXTENSIONS | {".sh", ".yaml", ".yml", ".toml"}
    candidates: list[tuple[str, int, str]] = []
    if rg_bin:
        cmd = [rg_bin, "-n", "--no-heading", "-i", r"(?:#|//|/\*+)\s*(?:shortcut|ponytail|gemini-ponytail)\s*:", "--glob", "!*.md"]
        for ig in _ignore_set(cfg): cmd.extend(["--glob", f"!{ig}/**"])
        cmd.extend(scoped or ["."])
        res = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, timeout=20)
        for ln in res.stdout.splitlines():
            parts = ln.split(":", 2)
            if len(parts) == 3 and parts[1].isdigit():
                rel_p = parts[0].removeprefix("./")
                if pathlib.Path(rel_p).suffix.lower() in debt_exts: candidates.append((rel_p, int(parts[1]), parts[2]))
    else:
        for f in list_repo_files(repo, cfg):
            rel_p = str(f.relative_to(repo))
            if (scoped and not any(rel_p == sc or rel_p.startswith(sc.rstrip("/") + "/") for sc in scoped)) or f.suffix.lower() not in debt_exts: continue
            try:
                candidates.extend((rel_p, idx, ln) for idx, ln in enumerate(f.read_text("utf-8", errors="ignore").splitlines(), 1) if "shortcut" in ln.lower() or "ponytail" in ln.lower())
            except Exception: continue
    py_comments: dict[str, dict[int, str]] = {}
    items: list[dict[str, Any]] = []
    for rel_p, lno, ln in candidates:
        if rel_p.endswith(".py"):
            if rel_p not in py_comments:
                cmap: dict[int, str] = {}
                try:
                    src = (repo / rel_p).read_text("utf-8", errors="ignore")
                    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
                        if tok.type == tokenize.COMMENT: cmap[tok.start[0]] = tok.string
                except (OSError, tokenize.TokenError): pass
                py_comments[rel_p] = cmap
            ln = py_comments[rel_p].get(lno, "")
            if not ln: continue
        else:
            quoted_marker_re = re.compile(r"['\"`]\s*(?:#|//|/\*+)\s*(?:shortcut|ponytail|gemini-ponytail)\s*:", re.I)
            if quoted_marker_re.search(ln): continue
        m = SHORTCUT_RE.search(ln)
        if not m: continue
        tag, payload = m.group(1).lower(), m.group(2).strip()
        has_trigger = bool(TRIGGER_HINT_RE.search(payload))
        sep = "," if "," in payload else (";" if ";" in payload else "")
        reason, upgrade_when = ([x.strip() for x in payload.split(sep, 1)] if sep else [payload, payload if has_trigger else ""])
        items.append({"path": rel_p, "line": lno, "tag": tag, "reason": reason, "upgrade_when": upgrade_when, "has_trigger": has_trigger, "raw": payload})
    missing_cnt = sum(1 for it in items if not it["has_trigger"])
    return {"ok": missing_cnt == 0, "count": len(items), "missing_trigger_count": missing_cnt, "items": items}


def _run_gate_cmds(
    repo: pathlib.Path,
    gate_specs: list[Any],
    target_files: list[str],
) -> tuple[list[dict[str, Any]], list[str]]:
    if not gate_specs:
        return [], []
    files_str = " ".join(shlex.quote(f) for f in target_files)
    runnable: list[tuple[int, str, str]] = []

    for idx, spec in enumerate(gate_specs, 1):
        if isinstance(spec, str):
            cmd_tpl = spec.strip()
            name = f"gate_{idx}"
            prefixes: list[str] = []
            always = True
        elif isinstance(spec, dict):
            cmd_tpl = str(spec.get("cmd") or "").strip()
            name = str(spec.get("name") or f"gate_{idx}")
            prefixes = [str(p).lstrip("/") for p in (spec.get("when_prefix") or []) if str(p).strip()]
            always = bool(spec.get("always", not prefixes))
        else:
            continue
        if not cmd_tpl:
            continue
        if prefixes and target_files and not any(
            any(tf.startswith(pref) for pref in prefixes) for tf in target_files
        ):
            continue
        if prefixes and not target_files and not always:
            continue
        rendered = cmd_tpl.format(repo=shlex.quote(str(repo)), files=files_str).strip()
        runnable.append((idx, name, rendered))

    if not runnable:
        return [], []

    def _exec_gate(item: tuple[int, str, str]) -> tuple[int, dict[str, Any], str | None]:
        idx, name, rendered = item
        st = time.monotonic()
        r = subprocess.run(rendered, shell=True, cwd=str(repo), capture_output=True, text=True, timeout=90)
        out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()
        ok = r.returncode == 0
        rec = {
            "name": name,
            "ok": ok,
            "command": rendered,
            "returncode": r.returncode,
            "elapsed_sec": round(time.monotonic() - st, 2),
            "output": out[-1200:],
        }
        issue = None if ok else (f"gate[{name}]: " + (out[-600:] or f"exited with code {r.returncode}"))
        return idx, rec, issue

    ordered_out: list[tuple[int, dict[str, Any], str | None]] = []
    max_w = min(4, len(runnable))
    if max_w == 1:
        ordered_out.append(_exec_gate(runnable[0]))
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_w) as ex:
            ordered_out = sorted(ex.map(_exec_gate, runnable), key=lambda x: x[0])

    results = [rec for _, rec, _ in ordered_out]
    issues = [iss for _, _, iss in ordered_out if iss]
    return results, issues


def run_verify(
    repo: pathlib.Path,
    files: list[str] | None = None,
    pytest_args: str = "",
    vitest_args: str = "",
    run_tsc: bool | None = None,
) -> dict[str, Any]:
    t0 = time.monotonic()
    cfg = load_devkit_config(repo)
    target_files = [f.strip().lstrip("/") for f in (files or []) if f.strip()]
    guard_cfg = cfg.get("guardrails", {})
    hooks_cfg = cfg.get("hooks") or {}
    gate_specs = list(hooks_cfg.get("gate_cmds") or [])
    doc_issues = (
        check_doc_code_paths(repo, target_files)
        if bool(guard_cfg.get("check_doc_code_paths", True))
        else []
    )

    try:
        safe_pytest = _sanitize_cli_args(pytest_args)
        safe_vitest = _sanitize_cli_args(vitest_args)
    except ValueError as exc:
        return {"ok": False, "elapsed_sec": round(time.monotonic() - t0, 2), "lanes": {}, "issues": [str(exc)]}

    # Optional project-specific deep verification hook (e.g., monorepo warm-daemon verifier)
    hook_verify = str(hooks_cfg.get("verify_cmd") or "").strip()
    if hook_verify:
        files_str = " ".join(shlex.quote(f) for f in target_files)
        pt_flag = f"--pytest {shlex.quote(pytest_args.strip())}" if safe_pytest else ""
        vt_flag = f"--vitest {shlex.quote(vitest_args.strip())}" if safe_vitest else ""
        rendered = hook_verify.format(
            repo=shlex.quote(str(repo)),
            files=files_str,
            pytest_args=safe_pytest,
            pytest_flag=pt_flag,
            vitest_args=safe_vitest,
            vitest_flag=vt_flag,
        ).strip()
        r = subprocess.run(rendered, shell=True, cwd=str(repo), capture_output=True, text=True, timeout=120)
        out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()
        gate_results, gate_issues = _run_gate_cmds(repo, gate_specs, target_files)
        hook_issues: list[str] = []
        if r.returncode != 0:
            hook_issues.append(out[-800:] or f"Hook exited with code {r.returncode}")
        hook_issues.extend(doc_issues)
        hook_issues.extend(gate_issues)
        res_payload: dict[str, Any] = {
            "ok": r.returncode == 0 and not doc_issues and not gate_issues,
            "mode": "project_hook",
            "command": rendered,
            "elapsed_sec": round(time.monotonic() - t0, 2),
            "output": out[-3000:],
            "issues": hook_issues,
        }
        if gate_results:
            res_payload["gates"] = gate_results
        return res_payload

    lanes_cfg = cfg.get("verify_lanes", {})
    max_lines = int(guard_cfg.get("max_new_file_lines", 1000))
    forbid_any = bool(guard_cfg.get("forbid_ts_any", True))
    check_rel_imp = bool(guard_cfg.get("check_ts_relative_imports", True))
    baseline_caps: dict[str, int] = {}
    base_rel = str(guard_cfg.get("monolith_baseline") or "").strip()
    if base_rel and (repo / base_rel).is_file():
        try:
            b_data = json.loads((repo / base_rel).read_text("utf-8"))
            baseline_caps = {
                str(k): int(v)
                for k, v in (b_data.get("files", b_data) or {}).items()
                if isinstance(v, (int, float))
            }
        except Exception:
            baseline_caps = {}

    py_files = [f for f in target_files if f.endswith(".py") and (repo / f).is_file()]
    ts_files = [f for f in target_files if f.endswith((".ts", ".tsx")) and (repo / f).is_file()]

    issues: list[str] = []
    lane_results: dict[str, dict[str, Any]] = {}

    def _lane_static() -> dict[str, Any]:
        local_issues: list[str] = list(doc_issues)
        for rel in target_files:
            p = repo / rel
            if not p.is_file():
                continue
            txt = p.read_text("utf-8", errors="ignore")
            n_lines = len(txt.splitlines())
            eff_cap = baseline_caps.get(rel, max_lines)
            if n_lines > eff_cap:
                local_issues.append(f"{rel}: {n_lines} lines exceeds guardrail cap {eff_cap}")
            if rel.endswith(".py") and lanes_cfg.get("python_syntax", True):
                try:
                    py_compile.compile(str(p), doraise=True)
                except py_compile.PyCompileError as exc:
                    local_issues.append(f"{rel}: Python syntax error: {exc.msg}")
            if rel.endswith((".ts", ".tsx")):
                if forbid_any:
                    for i, ln in enumerate(txt.splitlines(), 1):
                        if re.search(r"(:\s*any\b|\bas\s+any\b)", ln):
                            local_issues.append(f"{rel}:{i}: forbidden TypeScript 'any'")
                if check_rel_imp:
                    local_issues.extend(_check_ts_relative_imports(repo, rel, txt))
        if py_files and lanes_cfg.get("ruff_undefined") and shutil.which("ruff"):
            cmd_str = str(lanes_cfg["ruff_undefined"]).format(py_files=" ".join(shlex.quote(f) for f in py_files))
            r = subprocess.run(cmd_str, shell=True, cwd=str(repo), capture_output=True, text=True, timeout=30)
            if r.returncode != 0:
                local_issues.append("ruff: " + (r.stdout + r.stderr).strip()[:600])
        return {"ok": len(local_issues) == 0, "issues": local_issues}

    def _lane_cmd(name: str, cmd_str: str) -> dict[str, Any]:
        st = time.monotonic()
        r = subprocess.run(cmd_str, shell=True, cwd=str(repo), capture_output=True, text=True, timeout=120)
        out = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip()
        return {
            "ok": r.returncode == 0,
            "returncode": r.returncode,
            "elapsed_sec": round(time.monotonic() - st, 2),
            "output": out[-1600:],
        }

    futures: dict[str, concurrent.futures.Future[Any]] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
        futures["static"] = ex.submit(_lane_static)
        if safe_pytest:
            pt_tpl = str(lanes_cfg.get("pytest") or "pytest {pytest_args} -q")
            futures["pytest"] = ex.submit(_lane_cmd, "pytest", pt_tpl.format(pytest_args=safe_pytest))
        if safe_vitest:
            vt_tpl = str(lanes_cfg.get("vitest") or "npx vitest run {vitest_args}")
            futures["vitest"] = ex.submit(_lane_cmd, "vitest", vt_tpl.format(vitest_args=safe_vitest))
        tsc_cmd = str(lanes_cfg.get("tsc") or "").strip()
        should_tsc = run_tsc if run_tsc is not None else bool(ts_files and tsc_cmd)
        if should_tsc and tsc_cmd:
            futures["tsc"] = ex.submit(_lane_cmd, "tsc", tsc_cmd)
        if gate_specs:
            futures["_gates"] = ex.submit(_run_gate_cmds, repo, gate_specs, target_files)

        for name, fut in futures.items():
            res = fut.result()
            if name == "_gates":
                gate_results, gate_issues = res
                if gate_results:
                    lane_results["gates"] = {"ok": len(gate_issues) == 0, "gates": gate_results}
                    issues.extend(gate_issues)
            else:
                lane_results[name] = res
                if name == "static":
                    issues.extend(res.get("issues", []))

    return {
        "ok": all(v.get("ok", False) for v in lane_results.values()),
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "lanes": lane_results,
        "issues": issues,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dev_turbo.py", description="Universal fast local codebase probe & verifier")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_map = sub.add_parser("map", help="Generate compact architecture map")
    p_map.add_argument("--repo", default="."); p_map.add_argument("--write", action="store_true")
    p_ctx = sub.add_parser("ctx", help="Pack domain context, outlines & matching skills")
    p_ctx.add_argument("keywords", nargs="*"); p_ctx.add_argument("--repo", default="."); p_ctx.add_argument("--files", nargs="*", default=[]); p_ctx.add_argument("--max-chars", type=int, default=28000)
    p_aud = sub.add_parser("audit-pack", help="3-hop topology + house rules + static AST/TS audit radar")
    p_aud.add_argument("targets", nargs="*"); p_aud.add_argument("--repo", default="."); p_aud.add_argument("--max-chars", type=int, default=28000)
    p_pack = sub.add_parser("pack", help="Pack file outlines & targeted line slices")
    p_pack.add_argument("--repo", default="."); p_pack.add_argument("--files", nargs="*", default=[]); p_pack.add_argument("--slices", nargs="*", default=[]); p_pack.add_argument("--grep", default=""); p_pack.add_argument("--max-chars", type=int, default=32000)
    p_trace = sub.add_parser("trace", help="Denoised symbol trace ([DEF] vs [CALL])")
    p_trace.add_argument("symbol"); p_trace.add_argument("--repo", default="."); p_trace.add_argument("--scope", nargs="*", default=[]); p_trace.add_argument("--callers-only", action="store_true")
    p_debt = sub.add_parser("debt", help="Scan `shortcut:` / `ponytail:` technical debt ledger")
    p_debt.add_argument("paths", nargs="*", default=[]); p_debt.add_argument("--repo", default="."); p_debt.add_argument("--json", action="store_true"); p_debt.add_argument("--strict", action="store_true")
    p_docs = sub.add_parser("check-docs", help="Verify Markdown links and inline code paths exist on disk")
    p_docs.add_argument("files", nargs="+"); p_docs.add_argument("--repo", default=".")
    p_sk = sub.add_parser("skills", help="List or search local repository skills")
    p_sk.add_argument("keyword", nargs="?", default=""); p_sk.add_argument("--repo", default="."); p_sk.add_argument("--read", action="store_true")
    p_ver = sub.add_parser("verify", help="Run concurrent verification lanes")
    p_ver.add_argument("files", nargs="*"); p_ver.add_argument("--repo", default="."); p_ver.add_argument("--pytest", default=""); p_ver.add_argument("--vitest", default=""); p_ver.add_argument("--tsc", action="store_true")

    import sys as _sys
    _eng_dir = str(pathlib.Path(__file__).resolve().parent)
    if _eng_dir not in _sys.path:
        _sys.path.insert(0, _eng_dir)
    import dev_turbo_v2
    dev_turbo_v2.register_subcommands(sub)

    args = ap.parse_args(argv)
    repo = pathlib.Path(getattr(args, "repo", ".")).resolve()
    v2_rc = dev_turbo_v2.dispatch_subcommand(args, repo)
    if v2_rc is not None:
        return v2_rc
    cfg = load_devkit_config(repo)

    if args.cmd == "map":
        md = build_repo_map(repo, cfg)
        if args.write:
            out_path = repo / str(cfg.get("map_output", "docs/AI_MAP.md"))
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(md, "utf-8")
            print(f"Wrote {out_path} ({len(md)} chars)")
        else:
            print(md)
        return 0

    if args.cmd == "ctx":
        print(build_context_pack(repo, args.keywords, target_files=args.files, max_chars=args.max_chars)); return 0
    if args.cmd == "audit-pack":
        print(build_audit_pack(repo, targets=args.targets, max_chars=args.max_chars)); return 0
    if args.cmd == "pack":
        print(pack_slices(repo, files=args.files, slices=args.slices, grep=args.grep, max_chars=args.max_chars)); return 0
    if args.cmd == "trace":
        print(trace_symbol(repo, args.symbol, scopes=args.scope, callers_only=args.callers_only)); return 0
    if args.cmd == "debt":
        ledger = scan_shortcut_debt(repo, paths=args.paths)
        if args.json:
            print(json.dumps(ledger, ensure_ascii=False, indent=2))
        else:
            print(f"=== SHORTCUT DEBT LEDGER ({ledger['count']} items, {ledger['missing_trigger_count']} missing trigger) ===")
            for it in ledger["items"]:
                warn = " [MISSING_TRIGGER]" if not it["has_trigger"] else ""
                print(f"- {it['path']}:{it['line']} [{it['tag']}]{warn}: {it['raw']}")
        return 1 if (args.strict and not ledger["ok"]) else 0
    if args.cmd == "check-docs":
        errs = check_doc_code_paths(repo, args.files)
        for e in errs:
            print(e)
        return 1 if errs else 0
    if args.cmd == "skills":
        skills = discover_local_skills(repo, cfg)
        kw = args.keyword.lower().strip()
        for s in [s for s in skills if not kw or kw in s["name"].lower() or kw in s["description"].lower()]:
            print(f"- {s['name']} | {s['path']} | {s['description']}")
            if args.read:
                print((repo / s["path"]).read_text("utf-8", errors="ignore")[:4000] + "\n" + "-" * 60)
        return 0
    if args.cmd == "verify":
        res = run_verify(repo, files=args.files, pytest_args=args.pytest, vitest_args=args.vitest, run_tsc=args.tsc or None)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
