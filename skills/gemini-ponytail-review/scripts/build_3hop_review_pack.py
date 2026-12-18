#!/usr/bin/env python3
"""build_3hop_review_pack.py — Complete 3-Hop Code & Design Spec Context Packer for `gemini-ponytail-review`.

Bundled with `gemini-ponytail-review`. Compatible with Python 3.9-3.13+ (including macOS /usr/bin/python3).
Supports two modes:
  - Code Review Mode (default / `--base`): packs `git diff` + added files + seam radar + sibling routers + imported host callees.
  - Design Spec Review Mode (`--spec <md_file_or_dir>`): parses `docs/design/*.md` referenced files, then packs:
      1. Line-budget (`> 1000L`), `api_permission_map.py` (`SENSITIVE_READ_RULES` / `ENFORCE_RULES`), and ADR-001 boundary radar.
      2. 1-Hop Upstream Callers & Affected Test files (via `git grep`).
      3. 1-Hop Sibling Routers sharing touched prefixes.
      4. 1-Hop Downstream Unowned Host Callees (AST outlines of imported local Python Services/Models not in the spec).
      5. Blueprint specification excerpts (budget-capped).
"""
from __future__ import annotations

import argparse
import ast
import json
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

FILE_REF_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])((?:backend|frontend|packages|scripts)/[A-Za-z0-9_./-]+\.(?:tsx|jsx|json|py|ts|js|sql))"
)
ROUTE_STR_RE = re.compile(r'["\'](?:/api/v1)?(/[a-z][a-z0-9_-]*(?:/[a-z0-9_{}-]+)*)["\']')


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


def _get_devkit_cache(repo: pathlib.Path, disabled: bool = False):
    try:
        file_ops_scripts = pathlib.Path(__file__).resolve().parents[2] / "gemini-file-ops/scripts"
        if file_ops_scripts.is_dir() and str(file_ops_scripts) not in sys.path:
            sys.path.insert(0, str(file_ops_scripts))
        from _cache_store import DevkitCache, file_sha256
        return DevkitCache(repo, disabled=disabled), file_sha256
    except Exception:
        return None, None


def _parse_api_permission_map(repo: pathlib.Path, cache=None, sha_fn=None) -> dict[str, list[tuple[str, str, str]]]:
    out: dict[str, list[tuple[str, str, str]]] = {"enforce": [], "sensitive_read": [], "exempt": []}
    pm_path = repo / "backend/app/shared/api_permission_map.py"
    if not pm_path.is_file():
        return out
    ckey = f"perm_map:{sha_fn(pm_path)[:16]}" if (cache is not None and sha_fn is not None) else ""
    if cache is not None and ckey:
        cached = cache.get_kv("l2_perm_map", ckey)
        if isinstance(cached, dict):
            return {k: [tuple(x) for x in v] for k, v in cached.items()}
    src = pm_path.read_text("utf-8", errors="replace")
    for kind, fn in (("enforce", "enforce"), ("sensitive_read", "sensitive_read"), ("exempt", "exempt")):
        pat = re.compile(rf"\b{fn}\(\s*[\"']([^\"']+)[\"']\s*,\s*[\"']([^\"']*)[\"']([^)]*)\)", re.S)
        for m in pat.finditer(src):
            tier_m = re.search(r'tier\s*=\s*["\']([^"\']+)["\']', m.group(3))
            out[kind].append((m.group(1), m.group(2), f"tier={tier_m.group(1)}" if tier_m else ""))
    if cache is not None and ckey:
        cache.set_kv("l2_perm_map", ckey, out)
    return out


def _match_perm_rules(prefixes: set[str], perm_map: dict[str, list[tuple[str, str, str]]]) -> list[str]:
    hits: list[str] = []
    for raw_p in sorted(prefixes):
        p = raw_p.removeprefix("/api/v1")
        for kind in ("sensitive_read", "enforce", "exempt"):
            best: tuple[str, str, str] | None = None
            for pref, mod, extra in perm_map[kind]:
                if p == pref or p.startswith(pref.rstrip("/") + "/") or (pref.endswith("/") and p.startswith(pref)):
                    if best is None or len(pref) > len(best[0]):
                        best = (pref, mod, extra)
            if best:
                tag = f"{kind.upper()} `{best[0]}` -> `{best[1]}`" + (f" ({best[2]})" if best[2] else "")
                if tag not in hits:
                    hits.append(tag)
    return hits


def _load_boundary_baseline(repo: pathlib.Path, cache=None, sha_fn=None) -> set[str]:
    bp = repo / "scripts/service_module_boundary_baseline.json"
    if not bp.is_file():
        return set()
    ckey = f"boundary:{sha_fn(bp)[:16]}" if (cache is not None and sha_fn is not None) else ""
    if cache is not None and ckey:
        cached = cache.get_kv("l2_boundary_baseline", ckey)
        if isinstance(cached, list):
            return set(cached)
    try:
        txt = json.dumps(json.loads(bp.read_text("utf-8", errors="replace")))
        res = {m.group(1) for m in FILE_REF_RE.finditer(txt)}
    except Exception:
        return set()
    if cache is not None and ckey:
        cache.set_kv("l2_boundary_baseline", ckey, sorted(res))
    return res


def _git_grep_refs(repo: pathlib.Path, rel: str) -> tuple[list[str], list[str]]:
    stem = pathlib.Path(rel).stem
    if stem in {"__init__", "index", "types", "main", "utils"}:
        return [], []
    r = subprocess.run(
        ["git", "grep", "-l", "-F", stem, "--", "backend/", "frontend/src/"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    callers: list[str] = []
    tests: list[str] = []
    for ln in r.stdout.splitlines():
        ref = ln.strip()
        if not ref or ref == rel:
            continue
        if "/tests/" in f"/{ref}" or ".test." in ref or "test_" in pathlib.Path(ref).name:
            tests.append(ref)
        else:
            callers.append(ref)
    return callers[:6], tests[:6]


def _collect_host_context(
    repo: pathlib.Path, touched_set: set[str]
) -> tuple[dict[pathlib.Path, set[str]], list[str]]:
    host_imports: dict[pathlib.Path, set[str]] = {}
    touched_prefixes: set[str] = set()

    for rel in sorted(touched_set):
        if not rel.endswith(".py"):
            continue
        cur_fp = repo / rel
        if not cur_fp.is_file():
            continue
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
    return host_imports, sibling_router_lines


def _run_spec_mode(repo: pathlib.Path, spec_arg: str, max_kb: int, out_path: str, no_cache: bool = False) -> int:
    sp = pathlib.Path(spec_arg).expanduser()
    if not sp.is_absolute():
        sp = (repo / sp).resolve()
    md_files = sorted(sp.rglob("*.md")) if sp.is_dir() else [sp]
    if not md_files or not any(f.is_file() for f in md_files):
        raise SystemExit(f"Spec path not found: {spec_arg}")

    spec_refs: list[str] = []
    seen: set[str] = set()
    spec_prefixes: set[str] = set()
    for mf in md_files:
        txt = mf.read_text("utf-8", errors="replace")
        for m in FILE_REF_RE.finditer(txt):
            rel = m.group(1).rstrip(".,;:)")
            if rel not in seen:
                seen.add(rel)
                spec_refs.append(rel)
        for rm in ROUTE_STR_RE.finditer(txt):
            val = rm.group(1)
            if any(val.startswith(p) for p in ("/system/", "/quality/", "/projects", "/project-roles", "/rpa", "/srm", "/ai", "/material", "/equipment", "/product-dev")):
                spec_prefixes.add(val)

    existing_refs = [r for r in spec_refs if (repo / r).is_file()]
    missing_refs = [r for r in spec_refs if not (repo / r).is_file()]
    touched_set = set(existing_refs)
    cache, sha_fn = _get_devkit_cache(repo, disabled=no_cache)
    try:
        perm_map = _parse_api_permission_map(repo, cache=cache, sha_fn=sha_fn)
        boundary_set = _load_boundary_baseline(repo, cache=cache, sha_fn=sha_fn)
    finally:
        if cache is not None:
            cache.close()
    host_imports, sibling_router_lines = _collect_host_context(repo, touched_set)

    sections: list[str] = [
        f"# 3-Hop Design Spec Review Pack (`{repo.name}`, spec: `{spec_arg}`)",
        f"- Blueprint files ({len(md_files)}): {', '.join(f.name for f in md_files)}",
        f"- Referenced repo files: {len(existing_refs)} existing, {len(missing_refs)} missing on disk",
        "",
        "## 1. Spec Preflight Radar (Line Counts, Permissions & ADR-001 Boundaries)",
        "",
        "| File | Lines | Budget | Boundary | Permission Map / Upstream Callers & Tests |",
        "| :--- | ---: | :--- | :--- | :--- |",
    ]

    for rel in existing_refs:
        fp = repo / rel
        src = fp.read_text("utf-8", errors="replace")
        lcnt = len(src.splitlines())
        budget = f"OVER 1000L (+{lcnt - 1000})" if lcnt > 1000 else ("NEAR 1000L" if lcnt >= 850 else "OK")
        bflag = "ADR-001" if rel in boundary_set else "—"
        local_prefs: set[str] = set()
        if fp.suffix == ".py":
            local_prefs.update(re.findall(r'APIRouter\([^)]*prefix\s*=\s*["\']([^"\']+)["\']', src))
        perms = _match_perm_rules(local_prefs, perm_map) if local_prefs else []
        callers, tests = _git_grep_refs(repo, rel)
        notes: list[str] = []
        if perms:
            notes.append("PERMS: " + "; ".join(perms[:3]))
        if callers:
            notes.append(f"callers({len(callers)}): " + ", ".join(pathlib.Path(c).name for c in callers[:3]))
        if tests:
            notes.append(f"tests({len(tests)}): " + ", ".join(pathlib.Path(t).name for t in tests[:3]))
        sections.append(f"| `{rel}` | {lcnt} | {budget} | {bflag} | {' / '.join(notes) or '—'} |")

    if spec_prefixes:
        spec_perm_hits = _match_perm_rules(spec_prefixes, perm_map)
        if spec_perm_hits:
            sections.extend(["", "### API Routes Mentioned in Spec -> `api_permission_map.py` Matches"])
            sections.extend(f"- {h}" for h in spec_perm_hits)

    if missing_refs:
        sections.extend(["", f"- **Missing / New Files Referenced ({len(missing_refs)})**: " + ", ".join(f"`{m}`" for m in missing_refs[:25])])

    sections.extend(["", "## 2. 1-Hop Unowned Host Context (Sibling Routers & Imported Services/Models)"])
    if sibling_router_lines:
        sections.append("### Sibling Untouched Routers Sharing Prefix")
        sections.extend(sibling_router_lines)
        sections.append("")

    for hfp in sorted(host_imports)[:35]:
        outline = _extract_host_callee_outline(hfp, repo, host_imports[hfp])
        if outline:
            sections.append(outline)
            sections.append("")

    budget_chars = max_kb * 1024
    current_len = sum(len(s) for s in sections)
    sections.append("## 3. Blueprint Spec Content")
    for mf in md_files:
        content = mf.read_text("utf-8", errors="replace")
        snippet = content if len(content) <= 18_000 else (content[:17_500] + "\n... [truncated]")
        entry = f"### `{mf.name}` ({len(content.splitlines())}L)\n{snippet}\n"
        if current_len + len(entry) > budget_chars:
            sections.append(f"- *(Budget cap reached at {max_kb} KB; remaining spec content omitted)*")
            break
        sections.append(entry)
        current_len += len(entry)

    out_p = pathlib.Path(out_path).expanduser().resolve()
    out_p.parent.mkdir(parents=True, exist_ok=True)
    final_md = "\n".join(sections)
    out_p.write_text(final_md, "utf-8")
    print(
        f"Built 3-hop spec review pack: {out_p} ({len(final_md) // 1024} KB, "
        f"{len(md_files)} spec files, {len(existing_refs)} existing + {len(missing_refs)} missing refs, "
        f"{len(host_imports)} unowned host callees extracted)"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build complete 3-hop diff or design spec + host context pack for gemini-ponytail-review.")
    ap.add_argument("--repo", default=".", help="Repository root")
    ap.add_argument("--base", default="", help="Optional git diff range (e.g. HEAD~1..HEAD)")
    ap.add_argument("--spec", default="", help="Design Spec Review Mode: path to blueprint .md file or directory")
    ap.add_argument("--seam-script", default="", help="Optional path to verify_seams_and_gates.py to embed radar")
    ap.add_argument("--no-cache", action="store_true", help="Disable out-of-repo L2/L3 cache (and pass through to --seam-script)")
    ap.add_argument("--max-kb", type=int, default=220, help="Maximum output size in KB")
    ap.add_argument("--out", required=True, help="Output markdown path")
    ns = ap.parse_args()

    repo = pathlib.Path(ns.repo).resolve()
    if ns.spec:
        return _run_spec_mode(repo, ns.spec, ns.max_kb, ns.out, no_cache=ns.no_cache)

    modified, added, eff_base = _discover_changes(repo, base_ref=ns.base)
    touched_set = set(modified) | set(added)

    sections: list[str] = [
        f"# 3-Hop Adversarial Review Pack (`{repo.name}`, scope: `{eff_base or 'working_tree'}`)",
        f"- Modified files ({len(modified)}): {', '.join(modified[:30])}" + (" ..." if len(modified) > 30 else ""),
        f"- Added source files ({len(added)}): {', '.join(added[:30])}" + (" ..." if len(added) > 30 else ""),
        "",
    ]

    if ns.seam_script and pathlib.Path(ns.seam_script).is_file():
        cmd = [sys.executable, ns.seam_script, "--repo", str(repo), "--stable-output"]
        if eff_base:
            cmd.extend(["--base", eff_base])
        if ns.no_cache:
            cmd.append("--no-cache")
        r = subprocess.run(cmd, capture_output=True, text=True, check=False)
        sections.extend(["## 1. Automated Seam & Delta Gate Radar", "```text", (r.stdout or "").strip(), "```", ""])

    host_imports, sibling_router_lines = _collect_host_context(repo, touched_set)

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
    if sibling_router_lines:
        print(f"  [INDEX] Sibling routers sharing prefix: {len(sibling_router_lines)} route line(s)")
    if ns.seam_script:
        for ln in sections:
            if "=== SEAM & DELTA GATE" in ln or "[P0-BLOCKER]" in ln:
                for sub in ln.splitlines():
                    if "=== SEAM & DELTA GATE" in sub or "[P0-BLOCKER]" in sub:
                        print(f"  [RADAR] {sub.strip()[:160]}")
    print(f"  [HINT] Bundle via `pack_repo_snapshot.py --auto-3hop --extra-file \"{out_p}\"` to pass to Cloud subagents at 0 Token.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
