#!/usr/bin/env python3
"""design_preflight.py — Deterministic Fact Table & Anti-False-Target Preflight for `plm-design-fast`.

Compatible with Python 3.9-3.13+ (including macOS /usr/bin/python3).
Runs offline before writing a `docs/design/` blueprint so the author never guesses:
  1. Exact line counts vs. 1,000-line `--strict-lines` budget.
  2. Matching `api_permission_map.py` rules (`ENFORCE_RULES`, `SENSITIVE_READ_RULES`, `EXEMPT_RULES`).
  3. Unowned downstream local `app.services.*` imports (hidden SQL/transaction sinks).
  4. 1-hop upstream callers & associated test files (via `git grep`).
  5. ADR-001 `service_module_boundary_baseline.json` watch-list hits.
  6. Hotspot reality hints (actual `await`, `setInterval`, `flushSync`, `begin_nested`+`commit`, `# noqa: F841`).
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
    raise SystemExit("design_preflight.py requires Python 3.9+.")

FILE_REF_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])((?:backend|frontend|packages|scripts)/[A-Za-z0-9_./-]+\.(?:tsx|jsx|json|py|ts|js|sql))"
)
PREFIX_RE = re.compile(r'APIRouter\([^)]*prefix\s*=\s*["\']([^"\']+)["\']')
ROUTE_STR_RE = re.compile(r'["\'](?:/api/v1)?(/[a-z][a-z0-9_-]*(?:/[a-z0-9_{}-]+)*)["\']')


def _extract_files_from_spec(spec_path: pathlib.Path) -> list[str]:
    md_files = sorted(spec_path.rglob("*.md")) if spec_path.is_dir() else [spec_path]
    found: list[str] = []
    seen: set[str] = set()
    for mf in md_files:
        txt = mf.read_text("utf-8", errors="replace")
        for m in FILE_REF_RE.finditer(txt):
            rel = m.group(1).rstrip(".,;:)")
            if rel not in seen:
                seen.add(rel)
                found.append(rel)
    return found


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
    """Return {'enforce': [(prefix, module, actions)], 'sensitive_read': [...], 'exempt': [...]}."""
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
            pref, mod_or_reason, rest = m.group(1), m.group(2), m.group(3)
            tier_m = re.search(r'tier\s*=\s*["\']([^"\']+)["\']', rest)
            extra = f"tier={tier_m.group(1)}" if tier_m else ""
            out[kind].append((pref, mod_or_reason, extra))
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
        raw = json.loads(bp.read_text("utf-8", errors="replace"))
    except Exception:
        return set()
    hits: set[str] = set()
    txt = json.dumps(raw)
    for m in FILE_REF_RE.finditer(txt):
        hits.add(m.group(1))
    if cache is not None and ckey:
        cache.set_kv("l2_boundary_baseline", ckey, sorted(hits))
    return hits


def _load_file_growth_baseline(repo: pathlib.Path, cache=None, sha_fn=None) -> dict[str, int]:
    gp = repo / "scripts/monolith_line_baseline.json"
    if not gp.is_file():
        return {}
    ckey = f"file_growth:{sha_fn(gp)[:16]}" if (cache is not None and sha_fn is not None) else ""
    if cache is not None and ckey:
        cached = cache.get_kv("l2_file_growth_baseline", ckey)
        if isinstance(cached, dict):
            return {str(k): int(v) for k, v in cached.items()}
    try:
        raw = json.loads(gp.read_text("utf-8", errors="replace"))
    except Exception:
        return {}
    files = raw.get("files") if isinstance(raw, dict) else {}
    out = {str(k): int(v) for k, v in (files or {}).items()}
    if cache is not None and ckey:
        cache.set_kv("l2_file_growth_baseline", ckey, out)
    return out


def _git_grep_refs(repo: pathlib.Path, rel: str) -> tuple[list[str], list[str]]:
    """Return (non_test_callers[:8], test_files[:8]) referencing this file's stem/module."""
    p = pathlib.Path(rel)
    stem = p.stem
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
    return callers[:8], tests[:8]


def _inspect_python_file(fp: pathlib.Path, target_set: set[str]) -> tuple[set[str], list[str], list[str]]:
    src = fp.read_text("utf-8", errors="replace")
    prefixes = set(PREFIX_RE.findall(src))
    hints: list[str] = []
    unowned_services: list[str] = []

    await_cnt = len(re.findall(r"\bawait\b", src))
    exec_cnt = len(re.findall(r"\bdb\.execute\b", src))
    if exec_cnt or await_cnt >= 8:
        hints.append(f"await={await_cnt}, db.execute={exec_cnt}")
    if "noqa: F841" in src:
        hints.append("has `# noqa: F841` (check dead await!)")
    if "begin_nested" in src and ".commit(" in src:
        hints.append("has `begin_nested` + `.commit()` (check savepoint breakage!)")

    try:
        tree = ast.parse(src)
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("app.services."):
                cand = "backend/" + node.module.replace(".", "/") + ".py"
                if cand not in target_set and cand not in unowned_services:
                    unowned_services.append(cand)
    except SyntaxError:
        hints.append("SYNTAX ERROR")

    return prefixes, unowned_services[:8], hints


def _inspect_ts_file(fp: pathlib.Path) -> tuple[set[str], list[str]]:
    src = fp.read_text("utf-8", errors="replace")
    lines = src.splitlines()
    prefixes: set[str] = set()
    hints: list[str] = []

    for m in ROUTE_STR_RE.finditer(src):
        val = m.group(1)
        if any(val.startswith(p) for p in ("/system/", "/quality/", "/projects", "/project-roles", "/rpa", "/srm", "/ai", "/material", "/equipment", "/product-dev")):
            prefixes.add(val)

    for idx, ln in enumerate(lines, 1):
        if "setInterval(" in ln:
            hints.append(f"L{idx} `setInterval` (read full body: local UI vs network?)")
        if "flushSync(" in ln:
            hints.append(f"L{idx} `flushSync` (check caller: hot path vs export capture?)")
        if "limit: 10000" in ln or "limit=10000" in ln:
            hints.append(f"L{idx} `limit=10000`")
        if "useVirtualizer(" in ln:
            hints.append(f"L{idx} `useVirtualizer` (check `measureElement` & container height)")
    return prefixes, hints[:6]




def _derive_keywords(targets: list[str], explicit_kw: list[str]) -> list[str]:
    stop = {
        "backend", "frontend", "src", "app", "pages", "services", "routers", "models",
        "components", "modules", "tests", "test", "index", "main", "utils", "types", "shared",
    }
    kws: list[str] = []
    seen: set[str] = set()
    for raw in explicit_kw:
        for tok in re.split(r"[,\s/._-]+", raw.strip().lower()):
            if len(tok) >= 2 and tok not in stop and tok not in seen:
                seen.add(tok)
                kws.append(tok)
    for rel in targets:
        for part in re.split(r"[/._-]+", pathlib.Path(rel).with_suffix("").as_posix().lower()):
            if len(part) >= 3 and part not in stop and part not in seen:
                seen.add(part)
                kws.append(part)
    return kws[:12]


def _discover_local_skills_and_spec_index(
    repo: pathlib.Path, keywords: list[str]
) -> tuple[list[tuple[str, str]], list[str]]:
    if not keywords:
        return [], []
    skill_hits: list[tuple[int, str, str]] = []
    for root_rel in (".claude/skills", ".cursor/skills", ".agents/skills"):
        sroot = repo / root_rel
        if not sroot.is_dir():
            continue
        for smd in sorted(sroot.glob("*/SKILL.md")):
            sname = smd.parent.name
            if sname.startswith("gemini-"):
                continue
            head = "\n".join(smd.read_text("utf-8", errors="replace").splitlines()[:30])
            hay = f"{sname} {head}".lower()
            score = sum(3 if kw in sname.lower() else (1 if kw in hay else 0) for kw in keywords)
            if score > 0:
                desc_m = re.search(r"^description:\s*(.+)$", head, re.M)
                desc = (desc_m.group(1).strip().strip("'\"") if desc_m else head.splitlines()[0])[:120]
                skill_hits.append((score, str(smd.relative_to(repo)), desc))
    skill_hits.sort(key=lambda x: (-x[0], x[1]))
    top_skills = [(rel, desc) for _, rel, desc in skill_hits[:5]]

    idx_hits: list[tuple[int, int, str]] = []
    idx_file = repo / "docs/spec-design-index.md"
    if idx_file.is_file():
        for lineno, ln in enumerate(idx_file.read_text("utf-8", errors="replace").splitlines(), 1):
            if "design/" not in ln and "plans/" not in ln and "analysis/" not in ln:
                continue
            low = ln.lower()
            score = sum(1 for kw in keywords if kw in low)
            if score > 0:
                idx_hits.append((score, lineno, ln.strip()[:180]))
    idx_hits.sort(key=lambda x: (-x[0], -x[1]))
    top_idx = [f"L{lineno}: {snippet}" for _, lineno, snippet in idx_hits[:8]]
    return top_skills, top_idx


def main() -> int:
    ap = argparse.ArgumentParser(description="Generate deterministic design preflight fact table.")
    ap.add_argument("--repo", default=".", help="Repository root")
    ap.add_argument("--files", nargs="*", default=[], help="Explicit repo-relative file paths")
    ap.add_argument("--spec", default="", help="Optional blueprint .md file or directory to extract referenced files")
    ap.add_argument("--keywords", nargs="*", default=[], help="Optional domain keywords to auto-match local skills and spec-design-index lines")
    ap.add_argument("--no-cache", action="store_true", help="Disable out-of-repo L2 preflight cache")
    ap.add_argument("--out", default="", help="Optional output markdown file")
    ns = ap.parse_args()

    repo = pathlib.Path(ns.repo).resolve()
    targets: list[str] = []
    seen: set[str] = set()
    for f in ns.files:
        f_clean = f.strip()
        if f_clean and f_clean not in seen:
            seen.add(f_clean)
            targets.append(f_clean)
    if ns.spec:
        sp = pathlib.Path(ns.spec).expanduser()
        if not sp.is_absolute():
            sp = (repo / sp).resolve()
        for f in _extract_files_from_spec(sp):
            if f not in seen:
                seen.add(f)
                targets.append(f)

    if not targets:
        raise SystemExit("No target files provided via --files or --spec.")

    target_set = set(targets)
    cache, sha_fn = _get_devkit_cache(repo, disabled=ns.no_cache)
    try:
        perm_map = _parse_api_permission_map(repo, cache=cache, sha_fn=sha_fn)
        boundary_set = _load_boundary_baseline(repo, cache=cache, sha_fn=sha_fn)
        growth_map = _load_file_growth_baseline(repo, cache=cache, sha_fn=sha_fn)
    finally:
        if cache is not None:
            cache.close()

    out: list[str] = [
        "# Design Preflight Deterministic Fact Table",
        "",
        f"> Repo: `{repo.name}` | Files analyzed: {len(targets)} | Rule: Never guess line counts, permissions, or callers.",
        "",
        "## 1. Line Budget & Boundary Summary",
        "",
        "| File | Lines | Budget Status | Boundary Watch |",
        "| :--- | ---: | :--- | :--- |",
    ]

    detail_blocks: list[str] = ["## 2. Per-File 1-Hop Context, Permissions & Reality Hints", ""]
    missing: list[str] = []

    for rel in targets:
        fp = (repo / rel).resolve()
        if not fp.is_file():
            missing.append(rel)
            out.append(f"| `{rel}` | — | MISSING ON DISK | — |")
            continue

        line_cnt = len(fp.read_text("utf-8", errors="replace").splitlines())
        cap = growth_map.get(rel)
        if cap is not None:
            left = cap - line_cnt
            if left <= 0:
                budget = f"FILE_GROWTH CAP {cap}L ({left}L left — extract helper)"
            elif left <= 50:
                budget = f"NEAR GROWTH CAP {cap}L ({left}L left)"
            else:
                budget = f"GROWTH CAP {cap}L ({left}L left)"
        elif line_cnt > 1000:
            budget = f"OVER 1000L (+{line_cnt - 1000}L)"
        elif line_cnt >= 850:
            budget = "NEAR 1000L"
        else:
            budget = "OK"
        b_flag = "ADR-001 BASELINE" if rel in boundary_set else "—"
        out.append(f"| `{rel}` | {line_cnt} | {budget} | {b_flag} |")

        prefixes: set[str] = set()
        unowned_svcs: list[str] = []
        hints: list[str] = []
        if fp.suffix == ".py":
            prefixes, unowned_svcs, hints = _inspect_python_file(fp, target_set)
        elif fp.suffix in {".ts", ".tsx"}:
            prefixes, hints = _inspect_ts_file(fp)

        perm_hits = _match_perm_rules(prefixes, perm_map) if prefixes else []
        callers, tests = _git_grep_refs(repo, rel)

        if perm_hits or unowned_svcs or hints or callers or tests:
            detail_blocks.append(f"### `{rel}` ({line_cnt}L)")
            if perm_hits:
                detail_blocks.append("- **Permission Map**: " + "; ".join(perm_hits))
            if unowned_svcs:
                detail_blocks.append("- **Unowned Imported Services**: " + ", ".join(f"`{s}`" for s in unowned_svcs))
            if hints:
                detail_blocks.append("- **Reality Hints**: " + "; ".join(hints))
            if callers:
                detail_blocks.append("- **Upstream Callers**: " + ", ".join(f"`{c}`" for c in callers))
            if tests:
                detail_blocks.append("- **Affected Tests**: " + ", ".join(f"`{t}`" for t in tests))
            detail_blocks.append("")

    if missing:
        out.extend(["", f"> Missing files ({len(missing)}): " + ", ".join(f"`{m}`" for m in missing)])

    kws = _derive_keywords(targets, ns.keywords)
    local_skills, spec_lines = _discover_local_skills_and_spec_index(repo, kws)
    discovery_blocks: list[str] = []
    if local_skills:
        discovery_blocks.extend(["## 3. Matched Repo-Local SSOT Skills (Read Only Relevant 1-2)", ""])
        for srel, sdesc in local_skills:
            discovery_blocks.append(f"- `{srel}` — {sdesc}")
        discovery_blocks.append("")
    if spec_lines:
        discovery_blocks.extend(["## 4. Matched `docs/spec-design-index.md` Slices (Never Read Full 800L+ Index)", ""])
        for sln in spec_lines:
            discovery_blocks.append(f"- {sln}")
        discovery_blocks.append("")

    rendered = "\n".join(out + [""] + detail_blocks + discovery_blocks).rstrip() + "\n"
    if ns.out:
        op = pathlib.Path(ns.out).expanduser().resolve()
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(rendered, "utf-8")
        print(f"Wrote design preflight table to {op} ({len(targets)} files, {len(missing)} missing)")
    else:
        sys.stdout.write(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
