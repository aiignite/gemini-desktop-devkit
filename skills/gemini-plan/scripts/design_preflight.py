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

    # Lock / editable status constants (avoid state-machine drift in blueprints)
    for m in re.finditer(r"^\s*((?:EDITABLE|LOCKED)_STATUSES\b[^\n]{0,100})", src, re.M):
        hints.append(f"lock_const: `{m.group(1).strip()}`")

    return prefixes, unowned_services[:8], hints


def _extract_model_tables_and_classes(fp: pathlib.Path) -> tuple[list[str], list[str]]:
    src = fp.read_text("utf-8", errors="replace")
    tables = list(dict.fromkeys(re.findall(r'__tablename__\s*=\s*["\']([a-z0-9_]+)["\']', src)))
    classes = list(dict.fromkeys(re.findall(r"^class\s+([A-Z][A-Za-z0-9_]*)\s*\([^)]*Base[^)]*\)", src, re.M)))
    return tables, classes


def _find_reverse_fk_refs(repo: pathlib.Path, tables: list[str], self_rel: str, keywords: list[str] | None = None) -> list[str]:
    """Find models/migrations holding ForeignKey references to target __tablename__s (balanced per table)."""
    kws = [k.lower() for k in (keywords or []) if len(k) >= 3]
    ordered = sorted(
        tables,
        key=lambda t: (-sum(1 for k in kws if k in t.lower()), t),
    )
    hits: list[str] = []
    seen: set[str] = set()
    for tbl in ordered[:16]:
        r = subprocess.run(
            ["git", "grep", "-n", "-F", f"{tbl}.", "--", "backend/app/models/", "backend/alembic/versions/"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        )
        per_tbl = 0
        # Prefer model files before migrations so ORM FKs always surface first
        lines = sorted(
            r.stdout.splitlines(),
            key=lambda s: (0 if s.startswith("backend/app/models/") else 1, s),
        )
        for ln in lines:
            if "ForeignKey" not in ln and "create_foreign_key" not in ln and ".id" not in ln:
                continue
            parts = ln.split(":", 2)
            if len(parts) < 3:
                continue
            ref_file, lno = parts[0].strip(), parts[1].strip()
            tag = f"`{tbl}` self-FK ({ref_file}:L{lno})" if ref_file == self_rel else f"`{tbl}` <- `{ref_file}:L{lno}`"
            if tag not in seen:
                seen.add(tag)
                hits.append(tag)
                per_tbl += 1
            if per_tbl >= 3 or len(hits) >= 16:
                break
        if len(hits) >= 16:
            break
    return hits


def _find_module_api_consumers(repo: pathlib.Path, tables: list[str], classes: list[str]) -> list[str]:
    """Find backend/app/modules/*/module_api.py methods touching target ORM classes/tables and their downstream callers."""
    tokens = [c for c in classes if len(c) >= 4][:10] + [t for t in tables if len(t) >= 5][:10]
    if not tokens:
        return []
    hits: list[str] = []
    seen: set[str] = set()
    mod_root = repo / "backend/app/modules"
    if not mod_root.is_dir():
        return []
    for api_file in sorted(mod_root.glob("*/module_api.py")):
        src = api_file.read_text("utf-8", errors="replace")
        if not any(tok in src for tok in tokens):
            continue
        rel_api = str(api_file.relative_to(repo))
        cur_fn = ""
        matched_fns: list[str] = []
        for ln in src.splitlines():
            fm = re.match(r"^\s*(?:async\s+)?def\s+([a-zA-Z0-9_]+)\s*\(", ln)
            if fm:
                cur_fn = fm.group(1)
            elif cur_fn and not cur_fn.startswith("_") and any(tok in ln for tok in tokens):
                if cur_fn not in matched_fns:
                    matched_fns.append(cur_fn)
        for fn in matched_fns[:6]:
            r = subprocess.run(
                ["git", "grep", "-l", "-F", fn, "--", "backend/app/services/", "backend/app/routers/"],
                cwd=repo,
                capture_output=True,
                text=True,
                check=False,
            )
            callers = [c.strip() for c in r.stdout.splitlines() if c.strip() and c.strip() != rel_api][:4]
            tag = f"`{rel_api}::{fn}`" + (f" -> {', '.join(f'`{c}`' for c in callers)}" if callers else "")
            if tag not in seen:
                seen.add(tag)
                hits.append(tag)
            if len(hits) >= 8:
                return hits
    return hits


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
        if "LOCKED_STATUSES" in ln or "EDITABLE_STATUSES" in ln:
            hints.append(f"L{idx} lock_const: `{ln.strip()[:90]}`")
    return prefixes, hints[:8]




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


def _load_devkit_contract_config(repo: pathlib.Path) -> dict[str, object]:
    cfg_p = repo / ".gemini-devkit.json"
    if not cfg_p.is_file():
        return {}
    try:
        data = json.loads(cfg_p.read_text("utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _match_glob_or_sub(rel: str, pattern: str) -> bool:
    import fnmatch
    norm = rel.replace("\\", "/")
    pat = pattern.replace("\\", "/")
    if fnmatch.fnmatch(norm, pat) or fnmatch.fnmatch(norm, f"*{pat}*"):
        return True
    if "**/" in pat:
        tail = pat.split("**/", 1)[1]
        if fnmatch.fnmatch(norm, f"*{tail}") or fnmatch.fnmatch(pathlib.Path(norm).name, tail):
            return True
    return False


def _evaluate_config_contracts(
    repo: pathlib.Path,
    targets: list[str],
    keywords: list[str],
) -> tuple[list[tuple[str, list[str]]], list[tuple[str, list[str], str]]]:
    """Evaluate repo-agnostic host_contract_cards and companion_rules from .gemini-devkit.json."""
    cfg = _load_devkit_contract_config(repo)
    kw_lower = {k.lower() for k in keywords if k}
    matched_cards: list[tuple[str, list[str]]] = []
    for card in cfg.get("host_contract_cards", []) or []:
        if not isinstance(card, dict):
            continue
        globs = [str(g) for g in (card.get("when_any_path_glob") or [])]
        ckws = [str(k).lower() for k in (card.get("when_any_keyword") or [])]
        hit = any(_match_glob_or_sub(t, g) for t in targets for g in globs) or any(
            ck in kw or kw in ck for ck in ckws for kw in kw_lower
        )
        if hit:
            title = str(card.get("title") or card.get("id") or "Host Contract")
            rules = [str(r) for r in (card.get("rules") or [])]
            if rules:
                matched_cards.append((title, rules))

    matched_companions: list[tuple[str, list[str], str]] = []
    for rule in cfg.get("companion_rules", []) or []:
        if not isinstance(rule, dict):
            continue
        pat = str(rule.get("when_path_glob") or "")
        if not pat:
            continue
        hit_files = [t for t in targets if _match_glob_or_sub(t, pat)]
        if hit_files:
            reqs = [str(r) for r in (rule.get("required_companions") or [])]
            note = str(rule.get("note") or "")
            if reqs:
                matched_companions.append((", ".join(f"`{f}`" for f in hit_files[:4]), reqs, note))
    return matched_cards, matched_companions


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

    if not targets and not ns.keywords:
        raise SystemExit("No target files or --keywords provided.")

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

    kws = _derive_keywords(targets, ns.keywords)
    detail_blocks: list[str] = ["## 2. Per-File 1-Hop Context, Permissions, Reverse FKs & ModuleAPI Consumers", ""]
    missing: list[str] = []
    monolith_alerts: list[str] = []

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
                monolith_alerts.append(f"`{rel}` ({line_cnt}L/{cap}L cap)")
            elif left <= 50:
                budget = f"NEAR GROWTH CAP {cap}L ({left}L left)"
                monolith_alerts.append(f"`{rel}` ({line_cnt}L/{cap}L cap)")
            else:
                budget = f"GROWTH CAP {cap}L ({left}L left)"
        elif line_cnt > 1000:
            budget = f"OVER 1000L (+{line_cnt - 1000}L)"
            monolith_alerts.append(f"`{rel}` ({line_cnt}L > 1000L)")
        elif line_cnt >= 850:
            budget = "NEAR 1000L"
            monolith_alerts.append(f"`{rel}` ({line_cnt}L, {1000 - line_cnt}L left)")
        else:
            budget = "OK"
        b_flag = "ADR-001 BASELINE" if rel in boundary_set else "—"
        out.append(f"| `{rel}` | {line_cnt} | {budget} | {b_flag} |")

        prefixes: set[str] = set()
        unowned_svcs: list[str] = []
        hints: list[str] = []
        rev_fks: list[str] = []
        mod_apis: list[str] = []
        if fp.suffix == ".py":
            prefixes, unowned_svcs, hints = _inspect_python_file(fp, target_set)
            tables, classes = _extract_model_tables_and_classes(fp)
            if tables:
                rev_fks = _find_reverse_fk_refs(repo, tables, rel, keywords=kws)
            if tables or classes:
                mod_apis = _find_module_api_consumers(repo, tables, classes)
        elif fp.suffix in {".ts", ".tsx"}:
            prefixes, hints = _inspect_ts_file(fp)

        perm_hits = _match_perm_rules(prefixes, perm_map) if prefixes else []
        callers, tests = _git_grep_refs(repo, rel)

        if perm_hits or unowned_svcs or hints or callers or tests or rev_fks or mod_apis:
            detail_blocks.append(f"### `{rel}` ({line_cnt}L)")
            if perm_hits:
                detail_blocks.append("- **Permission Map**: " + "; ".join(perm_hits))
            if unowned_svcs:
                detail_blocks.append("- **Unowned Imported Services**: " + ", ".join(f"`{s}`" for s in unowned_svcs))
            if rev_fks:
                detail_blocks.append("- **Reverse FK Refs (Guard Soft-Delete/Merge)**: " + "; ".join(rev_fks))
            if mod_apis:
                detail_blocks.append("- **Cross-Module `ModuleAPI` Consumers**: " + "; ".join(mod_apis))
            if hints:
                detail_blocks.append("- **Reality Hints**: " + "; ".join(hints))
            if callers:
                detail_blocks.append("- **Upstream Callers**: " + ", ".join(f"`{c}`" for c in callers))
            if tests:
                detail_blocks.append("- **Affected Tests**: " + ", ".join(f"`{t}`" for t in tests))
            detail_blocks.append("")

    if monolith_alerts:
        out.extend([
            "",
            "> **MONOLITH SPLIT REQUIRED** (zero net growth / <= 1000L): " + ", ".join(monolith_alerts) + ". Extract new model/service/router files instead of appending.",
            "> **ALEMBIC GUARD**: Any new migration MUST set `revision` <= 32 chars (PostgreSQL `alembic_version.version_num VARCHAR(32)`).",
        ])

    if missing:
        out.extend(["", f"> Missing files ({len(missing)}): " + ", ".join(f"`{m}`" for m in missing)])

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

    host_cards, companion_hits = _evaluate_config_contracts(repo, targets, kws)
    if host_cards:
        discovery_blocks.extend(["## 5. Host Contract Cards (From `.gemini-devkit.json`)", ""])
        for title, rules in host_cards:
            discovery_blocks.append(f"### {title}")
            for r in rules:
                discovery_blocks.append(f"- {r}")
            discovery_blocks.append("")
    if companion_hits:
        discovery_blocks.extend(["## 6. Mandatory Companion Checklists (From `.gemini-devkit.json`)", ""])
        for files_str, reqs, note in companion_hits:
            discovery_blocks.append(f"- Triggered by {files_str}:")
            for req in reqs:
                discovery_blocks.append(f"  - [ ] {req}")
            if note:
                discovery_blocks.append(f"  - Note: {note}")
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
