#!/usr/bin/env python3
"""verify_seams_and_gates.py - Deterministic Anti-Stub, Security, Seam & Delta Repo Gate Runner.

Bundled with `gemini-workspace`. Compatible with Python 3.9-3.13+ (including macOS /usr/bin/python3).
Designed for Gemini App's 8-second local sync budget:
  1. Domain-routed fast repo `scripts/check_*.py` runner (default mode runs only gates relevant to touched paths; `--all-gates` runs full-repo radar).
  2. Delegates pure-stdlib AST/security/anti-fake-closure probes (`UNDEFINED_NAME`/F821, single-arg `require_permission`, default-True gate `Query`, `WorkerSettings` staticmethod, Alembic single-head, stub enrichers, dead events, orphan bridges) to `_ast_probes.py`.
  3. Conditional + parallel `app.main:app` FastAPI route-shadowing check (runs ONLY when routers/main/modules are touched, in parallel with repo gates).
  4. Shell template `bash -n`, <=1000-line cap, Frontend `: any` / `transition-all` / `snake_case` / orphan checks, ORM-Alembic symmetry, `current_user.<attr>`, and Workflow SSOT parity.
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
from typing import Any

if sys.version_info < (3, 9):
    raise SystemExit("verify_seams_and_gates.py requires Python 3.9+.")

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _ast_probes import scan_python_ast_and_security, sort_violations_by_severity  # noqa: E402

IGNORE_PREFIXES = (
    "node_modules/",
    ".venv/",
    "backend/.venv/",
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

# Optional repo-configured domain checks loaded from `.gemini-devkit.json` (`guardrails.domain_checks`).
# Default built-in checks stay generic across any repository.
CORE_CHECK_DOMAINS: dict[str, tuple[str, ...]] = {}
REPO_CHECK_EXTRA_ARGS: dict[str, list[str]] = {}
EXCLUDED_AUTO_CHECKS: frozenset[str] = frozenset()


def _is_relevant_repo_file(rel: str) -> bool:
    if not rel or any(rel.startswith(p) for p in IGNORE_PREFIXES) or "/__pycache__/" in rel:
        return False
    first = rel.split("/", 1)[0]
    if first.startswith(".") and first != ".github":
        return False
    if rel.startswith(SOURCE_ROOT_ALLOW) or first.endswith(("_agent", "_gateway", "_portal")):
        return True
    return rel in ("pyproject.toml", "package.json")


def _safe_is_file(p: pathlib.Path) -> bool:
    try:
        return p.is_file()
    except OSError:
        return False


def discover_touched_files(
    repo: pathlib.Path,
    explicit_files: list[str],
    base_ref: str = "",
) -> tuple[list[str], set[str], str]:
    if explicit_files:
        cleaned = [f.strip().lstrip("./") for f in explicit_files if f.strip() and _safe_is_file(repo / f.strip())]
        return sorted(dict.fromkeys(cleaned)), set(), base_ref

    touched: list[str] = []
    added: set[str] = set()

    if base_ref:
        r = subprocess.run(["git", "-c", "core.quotepath=false", "diff", "--name-status", base_ref], cwd=repo, capture_output=True, text=True, check=False)
        for ln in r.stdout.splitlines():
            parts = ln.split("\t")
            if len(parts) < 2 or parts[0].startswith("D"):
                continue
            rel = parts[-1].strip().strip('"')
            if _is_relevant_repo_file(rel) and _safe_is_file(repo / rel):
                touched.append(rel)
                if parts[0].startswith("A"):
                    added.add(rel)
        return sorted(dict.fromkeys(touched)), added, base_ref

    proc = subprocess.run(["git", "-c", "core.quotepath=false", "status", "-uall", "--porcelain"], cwd=repo, capture_output=True, text=True, check=False)
    for raw in proc.stdout.splitlines():
        if len(raw) < 4 or "D" in raw[:2]:
            continue
        status = raw[:2]
        rel = raw[3:].strip().strip('"').split(" -> ")[-1].strip('"')
        if _is_relevant_repo_file(rel) and _safe_is_file(repo / rel):
            touched.append(rel)
            if status == "??" or "A" in status:
                added.add(rel)

    if touched:
        return sorted(dict.fromkeys(touched)), added, ""
    return discover_touched_files(repo, [], base_ref="HEAD~1..HEAD")


def _select_python(repo: pathlib.Path) -> str:
    venv_py = repo / "backend/.venv/bin/python"
    return str(venv_py) if venv_py.is_file() else sys.executable


def collect_diff_added_lines(repo: pathlib.Path, touched: list[str], diff_base: str) -> dict[str, set[int]]:
    """Collect added/modified line numbers per file for diff-scoped noise filtering."""
    py_targets = [
        f for f in touched
        if f.endswith(".py") and (f.startswith("backend/app/routers/") or f.split("/", 1)[0].endswith("_agent"))
    ]
    if not py_targets or not (repo / ".git").exists():
        return {}
    cmd = ["git", "diff", "-U0", diff_base] if diff_base else ["git", "diff", "HEAD", "-U0"]
    r = subprocess.run([*cmd, "--", *py_targets], cwd=repo, capture_output=True, text=True, check=False)
    added_lines: dict[str, set[int]] = {}
    cur_file = ""
    for ln in r.stdout.splitlines():
        if ln.startswith("+++ b/"):
            cur_file = ln[6:].strip()
            added_lines.setdefault(cur_file, set())
        elif ln.startswith("@@ ") and cur_file:
            m = re.search(r"\+(\d+)(?:,(\d+))?", ln)
            if m:
                start = int(m.group(1))
                cnt = int(m.group(2)) if m.group(2) is not None else 1
                added_lines[cur_file].update(range(start, start + max(cnt, 1)))
    return added_lines


def discover_repo_checks(repo: pathlib.Path, touched: list[str], all_gates: bool = False) -> list[tuple[str, list[str]]]:
    scripts_dir = repo / "scripts"
    if not scripts_dir.is_dir():
        return []
    guardrails = _load_devkit_guardrails(repo)
    extra_args_map: dict[str, list[str]] = {**REPO_CHECK_EXTRA_ARGS}
    raw_extra = guardrails.get("domain_check_args") or {}
    if isinstance(raw_extra, dict):
        for k, v in raw_extra.items():
            if isinstance(v, list):
                extra_args_map[str(k)] = [str(x) for x in v]
    excluded = set(EXCLUDED_AUTO_CHECKS) | {str(x) for x in (guardrails.get("excluded_auto_checks") or [])}
    if all_gates:
        return [
            (p.name, extra_args_map.get(p.name, []))
            for p in sorted(scripts_dir.glob("check_*.py"))
            if p.name not in excluded
        ]
    domains: dict[str, tuple[str, ...]] = dict(CORE_CHECK_DOMAINS)
    cfg_domains = guardrails.get("domain_checks") or {}
    if isinstance(cfg_domains, dict):
        for name, prefixes in cfg_domains.items():
            if isinstance(prefixes, list) and prefixes:
                domains[str(name)] = tuple(str(p) for p in prefixes)
    selected: list[tuple[str, list[str]]] = []
    for name, prefixes in domains.items():
        if not (scripts_dir / name).is_file():
            continue
        if any(f.startswith(prefixes) for f in touched):
            selected.append((name, extra_args_map.get(name, [])))
    return selected


def _extract_router_static_routes(fp: pathlib.Path, rel: str) -> list[list[str]]:
    """Pure-AST extraction of (METHOD PATH, rel:fn) for a single FastAPI router file."""
    try:
        tree = ast.parse(fp.read_text("utf-8", errors="replace"), filename=rel)
    except SyntaxError:
        return []
    router_prefixes: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            fn_name = ast.unparse(node.value.func).rsplit(".", 1)[-1]
            if fn_name == "APIRouter":
                pref = ""
                for kw in node.value.keywords:
                    if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        pref = kw.value.value.rstrip("/")
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        router_prefixes[t.id] = pref
    routes: list[list[str]] = []
    http_verbs = {"get", "post", "put", "patch", "delete"}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                continue
            verb = dec.func.attr.lower()
            if verb not in http_verbs or not isinstance(dec.func.value, ast.Name):
                continue
            rname = dec.func.value.id
            if rname not in router_prefixes:
                continue
            sub = ""
            if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                sub = dec.args[0].value
            full_path = (router_prefixes[rname] + "/" + sub.lstrip("/")).rstrip("/") or "/"
            routes.append([f"{verb.upper()} {full_path}", f"{rel}:{node.name}"])
    return routes


def _probe_static_fastapi_routes(
    repo: pathlib.Path,
    touched: list[str],
    cache: Any | None = None,
) -> list[str]:
    """<25ms prefix-prefiltered AST static route-shadowing graph replacing 16.85s `app.main` cold import."""
    touched_routers = [f for f in touched if f.startswith("backend/app/routers/") and f.endswith(".py")]
    if not touched_routers:
        return []
    routers_dir = repo / "backend/app/routers"
    if not routers_dir.is_dir():
        return []

    from _cache_store import script_version_hash
    ver = script_version_hash(pathlib.Path(__file__))
    touched_set = set(touched_routers)
    seen: dict[str, str] = {}
    issues: list[str] = []
    new_entries: list[tuple[pathlib.Path, str, object]] = []

    # Step 1: Parse touched routers first to extract their exact route prefixes (usually 1-3 prefixes)
    touched_prefixes: set[str] = set()
    scan_all = False
    for trel in sorted(touched_set):
        tfp = repo / trel
        if not tfp.is_file():
            continue
        t_routes = _extract_router_static_routes(tfp, trel)
        if cache is not None:
            new_entries.append((tfp, trel, t_routes))
        for route_key, owner in t_routes:
            parts = route_key.split(" ", 1)
            path_part = parts[1] if len(parts) == 2 else ""
            segs = [s for s in path_part.split("/") if s]
            if segs:
                touched_prefixes.add("/" + segs[0])
            else:
                scan_all = True
            if route_key in seen:
                issues.append(f"[FASTAPI_ROUTE_SHADOWED] `{route_key}` registered twice: `{seen[route_key]}` shadows `{owner}`")
            else:
                seen[route_key] = owner

    if not seen:
        return issues

    # Step 2: Substring-prefilter remaining routers so 760 unrelated files skip ast.parse() completely
    for rfp in sorted(routers_dir.rglob("*.py")):
        rrel = str(rfp.relative_to(repo))
        if rrel in touched_set:
            continue
        routes = cache.get_file("static_routes", rfp, rrel, ver) if cache is not None else None
        if routes is None:
            if not scan_all and touched_prefixes:
                try:
                    raw_txt = rfp.read_text("utf-8", errors="ignore")
                except OSError:
                    continue
                if not any(pref in raw_txt for pref in touched_prefixes):
                    continue
            routes = _extract_router_static_routes(rfp, rrel)
            if cache is not None:
                new_entries.append((rfp, rrel, routes))
        for route_key, owner in routes:
            if route_key in seen:
                first_owner = seen[route_key]
                first_file = first_owner.rsplit(":", 1)[0]
                if rrel in touched_set or first_file in touched_set:
                    issues.append(
                        f"[FASTAPI_ROUTE_SHADOWED] `{route_key}` registered twice: `{first_owner}` shadows `{owner}`"
                    )
            else:
                seen[route_key] = owner

    if cache is not None and new_entries:
        cache.set_files("static_routes", ver, new_entries)
    return issues


def _probe_fastapi_routes(
    repo: pathlib.Path,
    touched: list[str],
    all_gates: bool = False,
    real_app_probe: bool = False,
    cache: Any | None = None,
) -> list[str]:
    """Fast static AST route check by default; real `app.main` import when main/modules touched or forced."""
    touched_routers = [
        f for f in touched
        if f.startswith(("backend/app/routers/", "backend/app/modules/")) or f == "backend/app/main.py"
    ]
    if not touched_routers:
        return []
    need_real_import = (
        real_app_probe
        or all_gates
        or any(f == "backend/app/main.py" or f.startswith("backend/app/modules/") for f in touched_routers)
    )
    if not need_real_import:
        return _probe_static_fastapi_routes(repo, touched, cache=cache)

    backend_dir = repo / "backend"
    if not (backend_dir / "app/main.py").is_file():
        return []
    py = _select_python(repo)
    probe_code = (
        "import json\n"
        "from app.main import app\n"
        "from fastapi.routing import APIRoute\n"
        "seen, dups = {}, []\n"
        "for r in app.routes:\n"
        "    if not isinstance(r, APIRoute): continue\n"
        "    mod, fn = getattr(r.endpoint, '__module__', ''), getattr(r.endpoint, '__name__', '')\n"
        "    for m in sorted((r.methods or set()) - {'HEAD', 'OPTIONS'}):\n"
        "        k = f'{m} {r.path}'\n"
        "        if k in seen: dups.append({'route': k, 'active_first': seen[k], 'shadowed_second': f'{mod}:{fn}'})\n"
        "        else: seen[k] = f'{mod}:{fn}'\n"
        "print(json.dumps(dups))\n"
    )
    r = subprocess.run([py, "-c", probe_code], cwd=backend_dir, capture_output=True, text=True, check=False)
    issues: list[str] = []
    if r.returncode != 0:
        err_tail = (r.stderr or r.stdout or "").strip().splitlines()
        summary = err_tail[-1] if err_tail else f"exit_code={r.returncode}"
        issues.append(f"[FASTAPI_APP_IMPORT_ERROR] `from app.main import app` failed while checking touched routers: {summary}")
    elif r.stdout.strip():
        try:
            dups = json.loads(r.stdout.strip().splitlines()[-1])
            touched_stems = {pathlib.Path(f).stem for f in touched_routers}
            for d in dups:
                if any(st in d["active_first"] or st in d["shadowed_second"] for st in touched_stems):
                    issues.append(
                        f"[FASTAPI_ROUTE_SHADOWED] `{d['route']}` registered twice: `{d['active_first']}` shadows `{d['shadowed_second']}`"
                    )
        except json.JSONDecodeError:
            pass
    return issues


def run_delta_repo_gates_and_routes(
    repo: pathlib.Path,
    touched: list[str],
    all_gates: bool = False,
    real_app_probe: bool = False,
    cache: Any | None = None,
    gate_timeout: int = 8,
) -> tuple[list[str], dict[str, int], dict[str, str]]:
    """Run domain-routed `scripts/check_*.py` AND conditional route probe in parallel (with L3 per-gate cache)."""
    import hashlib
    from _cache_store import file_sha256

    py = _select_python(repo)
    touched_set = set(touched)
    alembic_basenames = {pathlib.Path(f).name for f in touched if f.startswith("backend/alembic/versions/")}
    docs_stats_coupled = any(
        f.startswith(("backend/alembic/versions/", "backend/app/modules/")) or f == "AGENTS.md"
        for f in touched
    )
    violations: list[str] = []
    pre_existing_counts: dict[str, int] = {}
    gate_summary: dict[str, str] = {}
    checks = discover_repo_checks(repo, touched, all_gates=all_gates)

    head_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=False).stdout.strip()
    touched_hashes = {f: file_sha256(repo / f) for f in touched}

    def _gate_cache_key(script_name: str, extra_args: list[str]) -> str:
        sp = repo / "scripts" / script_name
        h = hashlib.sha256()
        h.update(f"{script_name}|{extra_args}|{head_sha}|{file_sha256(sp)}".encode("utf-8"))
        prefixes = CORE_CHECK_DOMAINS.get(script_name, ())
        rel_files = [f for f in sorted(touched) if not prefixes or f.startswith(prefixes)]
        for rf in rel_files:
            h.update(f"|{rf}:{touched_hashes.get(rf, '')}".encode("utf-8"))
        return h.hexdigest()[:24]

    pending_checks: list[tuple[str, list[str], str]] = []
    cached_results: list[tuple[str, int, str]] = []
    for name, args in checks:
        gkey = _gate_cache_key(name, args) if cache is not None and not all_gates else ""
        hit = cache.get_kv("repo_gate_v1", gkey) if (cache is not None and gkey) else None
        if hit is not None:
            cached_results.append((name, int(hit["rc"]), str(hit["out"])))
        else:
            pending_checks.append((name, args, gkey))

    def _run_one(script_name: str, extra_args: list[str], gkey: str) -> tuple[str, int, str, str]:
        sp = repo / "scripts" / script_name
        if not sp.is_file():
            return script_name, 0, "", gkey
        try:
            r = subprocess.run([py, str(sp), *extra_args], cwd=repo, capture_output=True, text=True, check=False, timeout=gate_timeout)
            return script_name, r.returncode, (r.stdout or "") + "\n" + (r.stderr or ""), gkey
        except subprocess.TimeoutExpired:
            return script_name, 124, f"TIMEOUT (>{gate_timeout}s): {script_name}", gkey

    all_gate_outputs: list[tuple[str, int, str]] = list(cached_results)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        route_fut = pool.submit(_probe_fastapi_routes, repo, touched, all_gates, real_app_probe, cache)
        futs = [pool.submit(_run_one, name, args, gkey) for name, args, gkey in pending_checks]
        for fut in concurrent.futures.as_completed(futs):
            script_name, rc, out, gkey = fut.result()
            all_gate_outputs.append((script_name, rc, out))
            if cache is not None and gkey and rc != 124:
                cache.set_kv("repo_gate_v1", gkey, {"rc": rc, "out": out})
        violations.extend(route_fut.result())

    for script_name, rc, out in sorted(all_gate_outputs, key=lambda x: x[0]):
        failed = rc != 0 or "FAIL:" in out
        gate_summary[script_name] = "PASS" if not failed else f"FAIL (exit {rc})"
        if not failed:
            continue
        if script_name == "check_docs_stats.py" and docs_stats_coupled:
            err_lines = [ln.strip() for ln in out.splitlines() if ln.strip() and not ln.strip().startswith(("OK:", "Hint:"))]
            violations.append(f"[REPO_GATE:check_docs_stats.py] {' | '.join(err_lines[:4]) or f'exit {rc}'}")
            continue
        pre_cnt = 0
        matched_any = False
        has_repo_path_line = False
        err_lines_all: list[str] = []
        for ln in out.splitlines():
            s = ln.strip()
            if not s or s.startswith(("OK:", "Hint:", "(run with")):
                continue
            err_lines_all.append(s)
            if s.startswith("FAIL:"):
                continue
            if re.search(r"\b(?:backend|frontend|packages|scripts)/[\w./-]+\.(?:py|ts|tsx|json|md)\b", s):
                has_repo_path_line = True
            matched = False
            for tf in touched_set:
                if tf in s:
                    violations.append(f"[REPO_GATE:{script_name}] {s}")
                    matched = True
                    matched_any = True
                    break
            if not matched and alembic_basenames:
                for ab in alembic_basenames:
                    if ab in s:
                        violations.append(f"[REPO_GATE:{script_name}] {s}")
                        matched = True
                        matched_any = True
                        break
            if not matched:
                pre_cnt += 1
        # Never silently swallow rc != 0 summary/count gates that output no per-file paths
        if rc != 0 and not matched_any and not has_repo_path_line:
            domain_prefixes = CORE_CHECK_DOMAINS.get(script_name)
            domain_hit = bool(all_gates) or (domain_prefixes is None) or any(
                tf.startswith(domain_prefixes) for tf in touched_set
            )
            if domain_hit:
                tail = " | ".join(err_lines_all[:4]) or f"exit {rc}"
                violations.append(f"[P0-BLOCKER][REPO_GATE:{script_name}] {tail}")
                pre_cnt = 0
        if pre_cnt:
            pre_existing_counts[script_name] = pre_cnt

    # Config-driven repo gate commands from .gemini-devkit.json (hooks.gate_cmds)
    cfg_p = repo / ".gemini-devkit.json"
    if cfg_p.is_file():
        try:
            cfg_obj = json.loads(cfg_p.read_text("utf-8"))
            gate_cmds = (cfg_obj.get("hooks") or {}).get("gate_cmds") or []
            for gitem in gate_cmds:
                if not isinstance(gitem, dict):
                    continue
                gname = str(gitem.get("name") or "").strip()
                gcmd = str(gitem.get("cmd") or "").strip()
                prefixes = tuple(str(p) for p in (gitem.get("when_prefix") or []))
                if not gname or not gcmd:
                    continue
                # Skip if already covered as a scripts/check_*.py run above
                if any(gcmd.endswith(sn) for sn in gate_summary):
                    continue
                hit = bool(all_gates) or (not prefixes) or any(
                    any(tf.startswith(px) or px in tf for px in prefixes) for tf in touched_set
                )
                if not hit:
                    continue
                try:
                    gr = subprocess.run(gcmd, shell=True, cwd=repo, capture_output=True, text=True, check=False, timeout=gate_timeout)
                    gout = ((gr.stdout or "") + "\n" + (gr.stderr or "")).strip()
                    gate_summary[f"cfg:{gname}"] = "PASS" if gr.returncode == 0 else f"FAIL (exit {gr.returncode})"
                    if gr.returncode != 0:
                        g_lines = [l.strip() for l in gout.splitlines() if l.strip()][:4]
                        violations.append(f"[P0-BLOCKER][CONFIG_GATE:{gname}] {' | '.join(g_lines) or f'exit {gr.returncode}'}")
                except subprocess.TimeoutExpired:
                    gate_summary[f"cfg:{gname}"] = f"FAIL (timeout >{gate_timeout}s)"
                    violations.append(f"[P0-BLOCKER][CONFIG_GATE:{gname}] TIMEOUT (>{gate_timeout}s)")
        except Exception:
            pass

    return sorted(violations), dict(sorted(pre_existing_counts.items())), dict(sorted(gate_summary.items()))


def scan_shell_lines_and_frontend(repo: pathlib.Path, touched: list[str], added: set[str]) -> list[str]:
    issues: list[str] = []
    fe_src_dir = repo / "frontend/src"
    fe_non_test_files: dict[str, str] = {}
    need_fe_orphan = any(r in added and r.startswith("frontend/src/components/") and r.endswith(".tsx") for r in touched)
    if need_fe_orphan and fe_src_dir.is_dir():
        for p in fe_src_dir.rglob("*"):
            if p.suffix in {".ts", ".tsx"} and "/__tests__/" not in str(p) and not p.name.endswith((".test.ts", ".test.tsx")):
                fe_non_test_files[str(p.relative_to(repo))] = p.read_text("utf-8", errors="replace")

    for rel in touched:
        fp = repo / rel
        txt = fp.read_text("utf-8", errors="replace")
        lc = len(txt.splitlines())

        if rel.endswith((".sh", ".sh.tmpl")):
            sanitized = re.sub(r"@@[A-Z0-9_]+@@", "placeholder_token", txt)
            with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=True, encoding="utf-8") as tf:
                tf.write(sanitized)
                tf.flush()
                r = subprocess.run(["bash", "-n", tf.name], capture_output=True, text=True, check=False)
                if r.returncode != 0:
                    issues.append(f"[SHELL_SYNTAX_ERROR] {rel}: {r.stderr.strip()}")

        if rel.endswith((".py", ".ts", ".tsx")) and lc > 1000 and rel in added:
            issues.append(f"[FILE_OVER_1000L] {rel} ({lc} lines > 1000 cap)")

        if rel.endswith((".test.ts", ".test.tsx")) or ("/__tests__/" in rel and rel.endswith((".ts", ".tsx"))):
            for m in re.finditer(r"vi\.mock\(\s*['\"]([^'\"]*contexts/AppContext)['\"]\s*,\s*([\s\S]{1,420}?)\)\s*;", txt):
                factory_body = m.group(2)
                if not any(tok in factory_body for tok in ("importOriginal", "importActual", "AppContextInstance")):
                    issues.append(
                        f"[VITEST_APPCONTEXT_MISSING_IMPORT_ORIGINAL] {rel} mocks `{m.group(1)}` without `importOriginal`/`AppContextInstance`, breaking shared `DataTable` (`useContext(AppContextInstance)`)"
                    )

        if rel.endswith((".ts", ".tsx")) and "/__tests__/" not in rel and not rel.endswith((".test.ts", ".test.tsx")):
            if re.search(r"(:\s*any\b|\bas\s+any\b)", txt):
                issues.append(f"[TS_ANY_FORBIDDEN] {rel} contains `: any` or `as any`")
            if "transition-all" in txt:
                issues.append(f"[CSS_TRANSITION_ALL] {rel} contains `transition-all`")
            if re.search(r"\bwindow\.(?:prompt|confirm|alert)\s*\(", txt):
                issues.append(f"[FE_BROWSER_DIALOG_FORBIDDEN] {rel} uses blocking `window.prompt/confirm/alert`; replace with controlled Modal")
            for m in re.finditer(r"interface\s+([A-Za-z0-9_]+)\s*\{([^}]+)\}", txt, re.S):
                iname, ibody = m.group(1), m.group(2)
                if iname.endswith(("Params", "Query", "QueryParams")):
                    continue
                snake_fields = [fm.group(1) for fm in re.finditer(r"^\s*([a-z]+_[a-z0-9_]+)\??\s*:", ibody, re.M)]
                if len(snake_fields) >= 2:
                    issues.append(
                        f"[FE_SNAKE_CASE_INTERFACE] {rel} interface `{iname}` uses snake_case ({', '.join(snake_fields[:4])}); `client.ts` converts responses to camelCase"
                    )
            if rel in added and rel.startswith("frontend/src/components/") and rel.endswith(".tsx") and fe_non_test_files:
                stem = fp.stem
                pat = re.compile(rf"\b{re.escape(stem)}\b")
                if sum(1 for k, body in fe_non_test_files.items() if k != rel and pat.search(body)) == 0:
                    issues.append(f"[ORPHAN_FE_COMPONENT] {rel} (`{stem}`) has 0 non-test imports across `frontend/src/`")

        if rel.startswith("docs/design/") and rel.endswith(".md"):
            for m in re.finditer(r"`((?:backend|frontend|packages|scripts|[a-z]+_agent)/[A-Za-z0-9_./\-]+\.[A-Za-z0-9]+)`", txt):
                cited = m.group(1)
                if "*" not in cited and "{" not in cited and "<" not in cited and not (repo / cited).exists():
                    issues.append(f"[DOC_BROKEN_PATH] {rel} cites non-existent path `{cited}`")

    return issues


def _parse_alembic_columns(mig_files: list[pathlib.Path]) -> set[tuple[str, str]]:
    cols: set[tuple[str, str]] = set()
    for fp in mig_files:
        try:
            tree = ast.parse(fp.read_text("utf-8", errors="replace"), filename=str(fp))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn_name = ast.unparse(node.func).rsplit(".", 1)[-1]
            if fn_name == "add_column" and len(node.args) >= 2:
                if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    tbl, col_arg = node.args[0].value, node.args[1]
                    if isinstance(col_arg, ast.Call) and col_arg.args and isinstance(col_arg.args[0], ast.Constant):
                        cols.add((tbl, str(col_arg.args[0].value)))
            elif fn_name == "create_table" and len(node.args) >= 2:
                if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    tbl = node.args[0].value
                    for item in node.args[1:]:
                        if isinstance(item, ast.Call) and ast.unparse(item.func).rsplit(".", 1)[-1] == "Column":
                            if item.args and isinstance(item.args[0], ast.Constant):
                                cols.add((tbl, str(item.args[0].value)))
    return cols


def check_orm_alembic_and_ssot(repo: pathlib.Path, touched: list[str], added: set[str], diff_base: str) -> list[str]:
    issues: list[str] = []

    # (a) ORM-to-Alembic column symmetry
    touched_models = [f for f in touched if f.startswith("backend/app/models/") and f.endswith(".py")]
    touched_mig = [repo / f for f in touched if f.startswith("backend/alembic/versions/") and f.endswith(".py")]
    if touched_models:
        alembic_cols = _parse_alembic_columns(touched_mig)
        diff_cmd_base = ["git", "diff", "-U30", diff_base] if diff_base else ["git", "diff", "HEAD", "-U30"]
        for mod_rel in touched_models:
            full_lines = (repo / mod_rel).read_text("utf-8", errors="replace").splitlines()
            table_by_line: dict[int, str] = {}
            t_cur = ""
            for idx, ln in enumerate(full_lines, 1):
                tm = re.search(r'__tablename__\s*=\s*["\']([a-z0-9_]+)["\']', ln)
                if tm:
                    t_cur = tm.group(1)
                table_by_line[idx] = t_cur
            if mod_rel in added:
                for idx, ln in enumerate(full_lines, 1):
                    cm = re.match(r"^\s+([a-z][a-z0-9_]*)\s*:\s*Mapped\[.*=\s*mapped_column\(", ln)
                    if cm and table_by_line.get(idx) and (table_by_line[idx], cm.group(1)) not in alembic_cols:
                        issues.append(f"[ORM_ALEMBIC_DESYNC] {mod_rel}:L{idx} added `{table_by_line[idx]}.{cm.group(1)}` without matching Alembic migration")
                continue
            diff_r = subprocess.run([*diff_cmd_base, "--", mod_rel], cwd=repo, capture_output=True, text=True, check=False)
            new_ln = 0
            for dln in diff_r.stdout.splitlines():
                hm = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", dln)
                if hm:
                    new_ln = int(hm.group(1)) - 1
                    continue
                if dln.startswith("+") and not dln.startswith("+++"):
                    new_ln += 1
                    cm = re.match(r"^\+\s+([a-z][a-z0-9_]*)\s*:\s*Mapped\[.*=\s*mapped_column\(", dln)
                    if cm and table_by_line.get(new_ln) and (table_by_line[new_ln], cm.group(1)) not in alembic_cols:
                        issues.append(f"[ORM_ALEMBIC_DESYNC] {mod_rel}:L{new_ln} added `{table_by_line[new_ln]}.{cm.group(1)}` without matching Alembic migration")
                elif not dln.startswith("-"):
                    new_ln += 1

    # (b) Alembic down_revision git-tracking check
    mig_dir = repo / "backend/alembic/versions"
    touched_migs = [f for f in touched if f.startswith("backend/alembic/versions/") and f.endswith(".py")]
    if touched_migs and mig_dir.is_dir():
        rev_to_file: dict[str, str] = {}
        for mf in mig_dir.glob("*.py"):
            rm = re.search(r'^revision(?:\s*:\s*[^=]+)?\s*=\s*["\']([^"\']+)["\']', mf.read_text("utf-8", errors="replace"), re.M)
            if rm:
                rev_to_file[rm.group(1)] = str(mf.relative_to(repo))
        tracked_r = subprocess.run(["git", "ls-files", "backend/alembic/versions/"], cwd=repo, capture_output=True, text=True, check=False)
        tracked_migs = {ln.strip() for ln in tracked_r.stdout.splitlines() if ln.strip()}
        touched_set = set(touched)
        for tm in touched_migs:
            dm = re.search(r'^down_revision(?:\s*:\s*[^=]+)?\s*=\s*["\']([^"\']+)["\']', (repo / tm).read_text("utf-8", errors="replace"), re.M)
            if not dm:
                continue
            parent_rev = dm.group(1)
            parent_rel = rev_to_file.get(parent_rev)
            if not parent_rel:
                issues.append(f"[ALEMBIC_MISSING_PARENT] {tm} references missing down_revision `{parent_rev}`")
            elif parent_rel not in tracked_migs:
                issues.append(f"[ALEMBIC_UNTRACKED_PARENT] {tm} depends on untracked migration `{parent_rel}` (`{parent_rev}`)")

    # (c) `current_user.<attr>` existence check (configured via `guardrails.user_model_path` or common fallback)
    user_rel = str(_load_devkit_guardrails(repo).get("user_model_path") or "backend/app/models/system/user.py")
    user_model_fp = repo / user_rel
    be_py = [f for f in touched if f.startswith("backend/app/") and f.endswith(".py")]
    if be_py and user_model_fp.is_file():
        user_attrs = {"id", "created_at", "updated_at", "is_deleted", "__tablename__"}
        try:
            utree = ast.parse(user_model_fp.read_text("utf-8", errors="replace"))
            for node in utree.body:
                if isinstance(node, ast.ClassDef) and node.name == "User":
                    for item in node.body:
                        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                            user_attrs.add(item.target.id)
                        elif isinstance(item, ast.Assign):
                            for t in item.targets:
                                if isinstance(t, ast.Name):
                                    user_attrs.add(t.id)
                        elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            user_attrs.add(item.name)
        except SyntaxError:
            user_attrs = set()
        if user_attrs:
            for rel in be_py:
                try:
                    tree = ast.parse((repo / rel).read_text("utf-8", errors="replace"), filename=rel)
                except SyntaxError:
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                        if node.value.id == "current_user" and not node.attr.startswith("_") and node.attr not in user_attrs:
                            issues.append(f"[ORM_MISSING_ATTR] {rel}:L{node.lineno} accesses `current_user.{node.attr}` not on `User` model")

    return issues


def _load_devkit_guardrails(repo: pathlib.Path) -> dict[str, Any]:
    cfg_p = repo / ".gemini-devkit.json"
    if not cfg_p.is_file():
        return {}
    try:
        raw = json.loads(cfg_p.read_text("utf-8", errors="replace"))
        return raw.get("guardrails", {}) if isinstance(raw, dict) else {}
    except Exception:
        return {}


def check_workstation_agent_mirror_sync(repo: pathlib.Path, touched: list[str]) -> list[str]:
    """Verify touched source files stay byte-synced with configured `guardrails.mirror_sync_rules` in `.gemini-devkit.json`."""
    guardrails = _load_devkit_guardrails(repo)
    rules = guardrails.get("mirror_sync_rules") or []
    if not isinstance(rules, list) or not rules:
        return []
    from _cache_store import file_sha256
    issues: list[str] = []
    for rel in touched:
        src_fp = repo / rel
        if not src_fp.is_file():
            continue
        for rule in rules:
            if not isinstance(rule, dict):
                continue
            pat = str(rule.get("source_regex") or "").strip()
            mirror_tpl = str(rule.get("mirror_template") or "").strip()
            if not pat or not mirror_tpl:
                continue
            m = re.match(pat, rel)
            if not m:
                continue
            try:
                mirror_rel = m.expand(mirror_tpl)
            except re.error:
                continue
            mirror_fp = repo / mirror_rel
            if mirror_fp.parent.is_dir():
                if not mirror_fp.is_file():
                    issues.append(f"[MIRROR_DESYNC] {rel} is missing from configured mirror `{mirror_rel}`")
                elif file_sha256(src_fp) != file_sha256(mirror_fp):
                    issues.append(f"[MIRROR_DESYNC] {rel} differs from configured mirror `{mirror_rel}`; sync before delivery")
    return issues


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify touched-file seams, security boundaries, and delta repo gates.")
    ap.add_argument("--repo", default=".", help="Path to repository root")
    ap.add_argument("--base", default="", help="Optional git diff range (e.g. HEAD~1..HEAD)")
    ap.add_argument("--files", nargs="*", default=[], help="Optional explicit relative file list")
    ap.add_argument("--all-gates", action="store_true", help="Run full-repo check_*.py radar instead of domain-routed fast mode")
    ap.add_argument("--gate-timeout", type=int, default=20, help="Per-script timeout in seconds for repo check_*.py gates (default: 20)")
    ap.add_argument("--real-app-probe", action="store_true", help="Force real `from app.main import app` import probe")
    ap.add_argument("--no-cache", action="store_true", help="Disable L1/L2/L3 out-of-repo cache")
    ap.add_argument("--stable-output", action="store_true", help="Omit volatile elapsed_sec from stdout header for KV-cache stability")
    ap.add_argument("--top", type=int, default=20, help="Max violations printed to stdout (default: 20, 0 = all)")
    ap.add_argument("--full-report", default="", help="Path to write full JSON report when stdout is truncated")
    ap.add_argument("--json", action="store_true", help="Output full JSON report")
    ns = ap.parse_args()

    from _cache_store import DevkitCache, compute_worktree_fingerprint

    t0 = time.monotonic()
    repo = pathlib.Path(ns.repo).resolve()
    touched, added, eff_base = discover_touched_files(repo, ns.files, base_ref=ns.base)

    guardrails = _load_devkit_guardrails(repo)
    extra_high_risk = set(guardrails.get("high_risk_paths") or [])
    perm_map_rel = str(guardrails.get("permission_map_path") or "").strip()
    if perm_map_rel:
        extra_high_risk.add(perm_map_rel)
    high_risk_touched = any(
        f.startswith("backend/alembic/versions/")
        or f == "backend/app/main.py"
        or f in extra_high_risk
        for f in touched
    )
    use_l3_whole = (not ns.no_cache) and (not ns.all_gates) and (not high_risk_touched)
    script_self = pathlib.Path(__file__).resolve()
    ast_probe_paths = [
        p for p in (
            script_self.parent / "_ast_probes.py",
            script_self.parent / "_ast_probes_rules.py",
            script_self.parent / "_ast_probes_types.py",
        )
        if p.is_file()
    ]
    checks_for_fp = discover_repo_checks(repo, touched, all_gates=ns.all_gates)
    gate_paths = [repo / "scripts" / name for name, _ in checks_for_fp if (repo / "scripts" / name).is_file()]

    report: dict[str, Any] | None = None
    cache_hit = False
    l3_key = ""

    with DevkitCache(repo, disabled=ns.no_cache) as cache:
        if use_l3_whole:
            fp_hash = compute_worktree_fingerprint(
                repo,
                touched,
                extra_paths=[script_self, *ast_probe_paths, *gate_paths],
                base_ref=eff_base,
            )
            l3_key = f"{'real' if ns.real_app_probe else 'fast'}:{fp_hash}"
            cached_rep = cache.get_kv("seams_report_v1", l3_key)
            if isinstance(cached_rep, dict):
                report = dict(cached_rep)
                report["cache_hit"] = True
                report["elapsed_sec"] = round(time.monotonic() - t0, 2)
                cache_hit = True

        if report is None:
            diff_added_lines = collect_diff_added_lines(repo, touched, eff_base)
            delta_gate_issues, pre_existing, gate_summary = run_delta_repo_gates_and_routes(
                repo,
                touched,
                all_gates=ns.all_gates,
                real_app_probe=ns.real_app_probe,
                cache=cache,
                gate_timeout=ns.gate_timeout,
            )
            ast_sec_issues = scan_python_ast_and_security(
                repo,
                touched,
                added=added,
                diff_added_lines=diff_added_lines,
                use_cache=not ns.no_cache,
            )
            fe_shell_issues = scan_shell_lines_and_frontend(repo, touched, added)
            orm_ssot_issues = check_orm_alembic_and_ssot(repo, touched, added, eff_base)
            agent_mirror_issues = check_workstation_agent_mirror_sync(repo, touched)

            all_issues = sort_violations_by_severity(
                list(dict.fromkeys(delta_gate_issues + ast_sec_issues + fe_shell_issues + orm_ssot_issues + agent_mirror_issues))
            )
            report = {
                "passed": len(all_issues) == 0,
                "mode": "all_gates" if ns.all_gates else "domain_fast",
                "diff_scope": eff_base or "working_tree",
                "touched_file_count": len(touched),
                "added_file_count": len(added),
                "gates_run": len(gate_summary),
                "violation_count": len(all_issues),
                "cache_hit": False,
                "elapsed_sec": round(time.monotonic() - t0, 2),
                "pre_existing_repo_baseline_ignored": pre_existing,
                "violations": all_issues,
            }
            if ns.all_gates:
                report["repo_gate_summary"] = gate_summary
            if use_l3_whole and l3_key:
                cache.set_kv("seams_report_v1", l3_key, report)

    all_issues = list(report["violations"])
    pre_existing = dict(report.get("pre_existing_repo_baseline_ignored") or {})
    gate_summary = dict(report.get("repo_gate_summary") or {})

    truncated = ns.top > 0 and len(all_issues) > ns.top
    full_report_path = ""
    if truncated or ns.full_report:
        ws_dir = os.environ.get("GEMINI_WORKSPACE_DIR", "").strip()
        default_out = pathlib.Path(ws_dir) / "seams_report.json" if ws_dir else pathlib.Path("/tmp/seams_report.json")
        out_p = pathlib.Path(ns.full_report).expanduser().resolve() if ns.full_report else default_out
        try:
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            full_report_path = str(out_p)
        except OSError:
            full_report_path = ""

    if ns.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status_str = "PASS" if report["passed"] else "FAIL"
        timing_part = "" if ns.stable_output else f" in {report['elapsed_sec']}s"
        cache_tag = " [cached]" if cache_hit and not ns.stable_output else ""
        print(
            f"=== SEAM & DELTA GATE [{report['mode']} | {report['diff_scope']}]: {status_str} "
            f"({report['violation_count']} violations across {report['touched_file_count']} files, {report['gates_run']} gates{timing_part}){cache_tag} ==="
        )
        if ns.all_gates:
            failed_gates = {k: v for k, v in gate_summary.items() if v != "PASS"}
            print(f"  [ALL_GATES] {len(gate_summary)} discovered: {len(gate_summary) - len(failed_gates)} PASS, {len(failed_gates)} FAIL -> {failed_gates}")
        if pre_existing:
            print(f"  (Filtered out pre-existing untouched baseline warnings: {pre_existing})")
        shown = all_issues[: ns.top] if truncated else all_issues
        for idx, item in enumerate(shown, 1):
            print(f"  {idx:02d}. {item}")
        if truncated:
            rem = len(all_issues) - len(shown)
            loc_hint = f" full JSON saved to {full_report_path};" if full_report_path else ""
            print(f"  ... (+{rem} more violations omitted to save context tokens;{loc_hint} pass --top 0 to print all)")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
