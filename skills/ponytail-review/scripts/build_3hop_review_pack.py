#!/usr/bin/env python3
"""build_3hop_review_pack.py — Complete 3-Hop Diff + Existing Host Context Packer for `ponytail-review`.

Bundled with `ponytail-review`. Compatible with Python 3.9–3.13+ (including macOS /usr/bin/python3).
Eliminates Cloud Subagent blindness to unstaged host files and cuts local review round-trips:
  1. Automated seam/security/route-shadowing radar (runs `verify_seams_and_gates.py` if provided).
  2. Modified files (`git diff HEAD` for staged+unstaged, or `--base`, auto-falling back to `HEAD~1..HEAD` when working tree has 0 source changes) + newly added source files.
  3. 1-Hop Upstream Host Context: sibling routers sharing touched prefixes.
  4. 1-Hop Downstream Host Context: exact AST signatures & definitions of every existing internal repo module imported (absolute or relative) by touched Python files.
"""
from __future__ import annotations

import argparse
import ast
import pathlib
import re
import subprocess
import sys

if sys.version_info < (3, 9):
    raise SystemExit("build_3hop_review_pack.py requires Python 3.9+ (ast.unparse).")

SKIP_PREFIXES = (
    "node_modules/",
    ".venv/",
    "backend/.venv/",
    "backend/static/workstation-agents/",
    "Users/",
    "_tmp",
    "tmp_",
    ".hcm_",
    ".claude/",
    ".cursor/",
    "dist/",
    "frontend/dist/",
    "outputs/",
)

SOURCE_ROOT_ALLOW = (
    "backend/",
    "frontend/",
    "packages/",
    "scripts/",
    "docs/design/",
    "src/",
    "app/",
    "crates/",
    "lib/",
)


def _is_relevant_repo_file(rel: str) -> bool:
    if not rel or any(rel.startswith(p) for p in SKIP_PREFIXES) or "/__pycache__/" in rel:
        return False
    first = rel.split("/", 1)[0]
    if first.startswith(".") and first != ".github":
        return False
    if rel.startswith(SOURCE_ROOT_ALLOW) or first.endswith(("_agent", "_gateway", "_portal")):
        return True
    return rel in ("pyproject.toml", "package.json")


def _discover_changes(repo: pathlib.Path, base_ref: str = "") -> tuple[list[str], list[str], str]:
    modified: list[str] = []
    added: list[str] = []

    if base_ref:
        r = subprocess.run(["git", "diff", "--name-status", base_ref], cwd=repo, capture_output=True, text=True, check=False)
        for ln in r.stdout.splitlines():
            parts = ln.split("\t")
            if len(parts) < 2 or parts[0].startswith("D"):
                continue
            rel = parts[-1].strip().strip('"')
            if _is_relevant_repo_file(rel) and (repo / rel).is_file():
                if parts[0].startswith("A"):
                    added.append(rel)
                else:
                    modified.append(rel)
        return sorted(dict.fromkeys(modified)), sorted(dict.fromkeys(added)), base_ref

    r = subprocess.run(["git", "status", "-uall", "--porcelain"], cwd=repo, capture_output=True, text=True, check=False)
    for raw in r.stdout.splitlines():
        if len(raw) < 4 or "D" in raw[:2]:
            continue
        st = raw[:2]
        rel = raw[3:].strip().strip('"').split(" -> ")[-1].strip('"')
        if not _is_relevant_repo_file(rel) or not (repo / rel).is_file():
            continue
        if st == "??" or "A" in st:
            added.append(rel)
        else:
            modified.append(rel)

    if modified or added:
        return sorted(dict.fromkeys(modified)), sorted(dict.fromkeys(added)), ""

    return _discover_changes(repo, base_ref="HEAD~1..HEAD")


def _resolve_internal_import(
    repo: pathlib.Path,
    mod_name: str | None,
    level: int = 0,
    current_file: pathlib.Path | None = None,
) -> pathlib.Path | None:
    if level > 0 and current_file is not None:
        base_dir = current_file.parent
        for _ in range(level - 1):
            base_dir = base_dir.parent
        target = base_dir / pathlib.Path(*mod_name.split(".")) if mod_name else base_dir
        if target.with_suffix(".py").is_file():
            return target.with_suffix(".py")
        if (target / "__init__.py").is_file():
            return target / "__init__.py"
        return None

    if not mod_name:
        return None
    if mod_name.startswith("app."):
        rel_base = pathlib.Path("backend") / pathlib.Path(*mod_name.split("."))
    elif mod_name.startswith("plm_"):
        parts = mod_name.split(".")
        for cand_root in (repo / "packages", repo):
            p = cand_root / pathlib.Path(*parts)
            if p.with_suffix(".py").is_file():
                return p.with_suffix(".py")
            if (p / "__init__.py").is_file():
                return p / "__init__.py"
        return None
    else:
        return None

    py_f = repo / rel_base.with_suffix(".py")
    if py_f.is_file():
        return py_f
    init_f = repo / rel_base / "__init__.py"
    if init_f.is_file():
        return init_f
    return None


def _extract_host_callee_outline(fp: pathlib.Path, repo: pathlib.Path, imported_symbols: set[str]) -> str:
    rel = str(fp.relative_to(repo))
    src = fp.read_text("utf-8", errors="replace")
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return ""
    lines = [f"### Host File `{rel}` (imported symbols: {', '.join(sorted(imported_symbols)) or '*'})"]
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if imported_symbols and node.name not in imported_symbols:
                continue
            tname = ""
            for b in node.body:
                if isinstance(b, ast.Assign):
                    for t in b.targets:
                        if isinstance(t, ast.Name) and t.id == "__tablename__" and isinstance(b.value, ast.Constant):
                            tname = str(b.value.value)
            lines.append(f"- L{node.lineno}: `class {node.name}`" + (f" (`__tablename__ = '{tname}'`)" if tname else ""))
            for b in node.body:
                if isinstance(b, ast.AnnAssign) and isinstance(b.target, ast.Name):
                    lines.append(f"  - col `{b.target.id}: {ast.unparse(b.annotation)}`")
                elif isinstance(b, (ast.FunctionDef, ast.AsyncFunctionDef)) and (not b.name.startswith("_") or b.name == "__init__"):
                    kw = "async def" if isinstance(b, ast.AsyncFunctionDef) else "def"
                    ret = f" -> {ast.unparse(b.returns)}" if b.returns else ""
                    lines.append(f"  - L{b.lineno}: `{kw} {b.name}({ast.unparse(b.args)}){ret}`")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if imported_symbols and node.name not in imported_symbols:
                continue
            kw = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
            lines.append(f"- L{node.lineno}: `{kw} {node.name}({ast.unparse(node.args)}){ret}`")
    return "\n".join(lines) if len(lines) > 1 else ""


def main() -> int:
    ap = argparse.ArgumentParser(description="Build complete 3-hop diff + host context pack for ponytail-review.")
    ap.add_argument("--repo", default=".", help="Repository root")
    ap.add_argument("--base", default="", help="Optional git diff range (e.g. HEAD~1..HEAD)")
    ap.add_argument("--seam-script", default="", help="Optional path to verify_seams_and_gates.py to embed radar")
    ap.add_argument("--max-kb", type=int, default=220, help="Maximum output size in KB")
    ap.add_argument("--out", required=True, help="Output markdown path")
    ns = ap.parse_args()

    repo = pathlib.Path(ns.repo).resolve()
    modified, added, eff_base = _discover_changes(repo, base_ref=ns.base)
    touched_set = set(modified) | set(added)

    sections: list[str] = [
        f"# 3-Hop Adversarial Review Pack (`{repo.name}`, scope: `{eff_base or 'working_tree'}`)",
        f"- Modified files ({len(modified)}): {', '.join(modified[:30])}" + (" ..." if len(modified) > 30 else ""),
        f"- Added source files ({len(added)}): {', '.join(added[:30])}" + (" ..." if len(added) > 30 else ""),
        "",
    ]

    if ns.seam_script and pathlib.Path(ns.seam_script).is_file():
        cmd = [sys.executable, ns.seam_script, "--repo", str(repo)] + (["--base", eff_base] if eff_base else [])
        r = subprocess.run(cmd, capture_output=True, text=True, check=False)
        sections.extend(["## 1. Automated Seam & Delta Gate Radar", "```text", (r.stdout or "").strip(), "```", ""])

    host_imports: dict[pathlib.Path, set[str]] = {}
    touched_prefixes: set[str] = set()

    for rel in sorted(touched_set):
        if not rel.endswith(".py"):
            continue
        cur_fp = repo / rel
        txt = cur_fp.read_text("utf-8", errors="replace")
        for pm in re.finditer(r'APIRouter\([^)]*prefix\s*=\s*["\']([^"\']+)["\']', txt):
            touched_prefixes.add(pm.group(1))
        try:
            tree = ast.parse(txt)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or node.level > 0):
                target_fp = _resolve_internal_import(repo, node.module, level=node.level, current_file=cur_fp)
                if target_fp and target_fp.is_relative_to(repo) and str(target_fp.relative_to(repo)) not in touched_set:
                    bucket = host_imports.setdefault(target_fp, set())
                    for alias in node.names:
                        if alias.name != "*":
                            bucket.add(alias.name)
                for alias in node.names:
                    sub_mod = f"{node.module}.{alias.name}" if node.module else alias.name
                    sub_fp = _resolve_internal_import(repo, sub_mod, level=node.level, current_file=cur_fp)
                    if sub_fp and sub_fp.is_relative_to(repo) and str(sub_fp.relative_to(repo)) not in touched_set:
                        host_imports.setdefault(sub_fp, set())

    sibling_router_lines: list[str] = []
    routers_dir = repo / "backend/app/routers"
    if touched_prefixes and routers_dir.is_dir():
        for rfp in sorted(routers_dir.rglob("*.py")):
            rrel = str(rfp.relative_to(repo))
            if rrel in touched_set:
                continue
            rtxt = rfp.read_text("utf-8", errors="replace")
            for pref in touched_prefixes:
                if f'"{pref}"' in rtxt or f"'{pref}'" in rtxt:
                    routes = re.findall(r'@[A-Za-z0-9_]+\.(get|post|put|patch|delete|websocket)\(\s*["\']([^"\']*)["\']', rtxt)
                    r_list = ", ".join(f"{v.upper()} {pref}{p}" for v, p in routes)
                    sibling_router_lines.append(f"- `{rrel}` shares prefix `{pref}` -> occupied routes: {r_list}")

    sections.append("## 2. 1-Hop Existing Host Context (Sibling Routers & Imported Host Callees)")
    if sibling_router_lines:
        sections.append("### Sibling Untouched Routers Sharing Prefix (Check for Shadowing!)")
        sections.extend(sibling_router_lines)
        sections.append("")

    for hfp in sorted(host_imports)[:35]:
        outline = _extract_host_callee_outline(hfp, repo, host_imports[hfp])
        if outline:
            sections.append(outline)
            sections.append("")

    budget_chars = ns.max_kb * 1024
    diff_cap = max(30_000, int(budget_chars * 0.45))
    if modified:
        diff_cmd = (["git", "diff", "-U5", eff_base] if eff_base else ["git", "diff", "HEAD", "-U5"]) + ["--", *modified]
        diff_r = subprocess.run(diff_cmd, cwd=repo, capture_output=True, text=True, check=False)
        sections.extend(["## 3. Unified Git Diff (Modified Files)", "```diff", diff_r.stdout[:diff_cap], "```", ""])

    def _rank_new(p: str) -> int:
        if "/tests/" in f"/{p}" or "test_" in p:
            return 2
        if p.endswith(".md"):
            return 3
        return 0

    current_len = sum(len(s) for s in sections)
    sections.append("## 4. Newly Added Source Files")
    for rel in sorted(added, key=lambda x: (_rank_new(x), x)):
        if not rel.endswith((".py", ".ts", ".tsx", ".pas", ".sh", ".ps1", ".tmpl")):
            continue
        content = (repo / rel).read_text("utf-8", errors="replace")
        snippet = content if len(content) <= 12_000 else (content[:11_500] + "\n... [truncated]")
        entry = f"### `[NEW] {rel}` ({len(content.splitlines())}L)\n```\n{snippet}\n```\n"
        if current_len + len(entry) > budget_chars:
            sections.append(f"- *(Budget cap reached at {ns.max_kb} KB; remaining added files omitted)*")
            break
        sections.append(entry)
        current_len += len(entry)

    out_p = pathlib.Path(ns.out).expanduser().resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    final_md = "\n".join(sections)
    out_p.write_text(final_md, "utf-8")
    print(
        f"Built 3-hop review pack: {out_p} ({len(final_md) // 1024} KB, "
        f"scope={eff_base or 'working_tree'}, {len(modified)} modified + {len(added)} added files, "
        f"{len(host_imports)} host callees extracted)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
