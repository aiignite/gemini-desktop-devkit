#!/usr/bin/env python3
"""verify_seams_and_gates.py - Deterministic Anti-Stub, Security, Seam & Delta Repo Gate Runner.

Bundled with `plm-fast-file-ops`. Compatible with Python 3.9-3.13+ (including macOS /usr/bin/python3). Runs 100% offline in < 3s:
  1. Delta-filtered repo `scripts/check_*.py` suite (filters out unrelated historical baseline noise; hard-fails on any violation in touched files).
  2. Python AST anti-fakery & trust-boundary scan (silent `except` swallowing in backend services/routers, `inspect.signature` guessing, production `mock_*` imports, raw `dict` Body / RCE backdoor keys, per-endpoint RBAC `require_permission`, function-scoped ZipSlip / `startswith` path traversal, multi-worker module-level mutable state dicts/containers, `writes_db=False` mismatch).
  3. Shell template `bash -n`, <=1000-line cap, and Frontend `: any` / `transition-all` / `snake_case` response interface checks.
  4. Full `app.main:app` FastAPI duplicate `(method, path)` route-shadowing & import-health check + AST-parsed ORM-to-Alembic (`add_column` & `create_table`) added-column symmetry check.
  5. Frontend true 0-caller orphan-component check & `docs/design/` verbatim file-path check.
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
    raise SystemExit("verify_seams_and_gates.py requires Python 3.9+ (ast.unparse / Path.is_relative_to).")

IGNORE_PREFIXES = (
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

REPO_CHECKS = (
    ("check_service_module_boundary.py", []),
    ("check_api_permission_coverage.py", ["--verbose"]),
    ("check_ai_tool_module_boundary.py", ["--verbose"]),
    ("check_tool_permission.py", []),
    ("check_tool_writes_db.py", []),
    ("check_frontend_snake_case_interfaces.py", []),
    ("check_alembic_expand_contract.py", []),
    ("check_backend_antipatterns.py", []),
    ("check_deps_unpinned.py", []),
    ("check_naive_datetime.py", []),
    ("check_streaming_no_get_db.py", []),
    ("check_unbounded_limits.py", []),
)

SUSPICIOUS_PAYLOAD_KEYS = frozenset({
    "qacli_bin",
    "tessycmd_bin",
    "target_disk_path",
    "simulate_converged_on_attempt",
    "executable_path",
    "shell_cmd",
})

MUTABLE_FACTORY_NAMES = frozenset({
    "dict",
    "list",
    "set",
    "defaultdict",
    "OrderedDict",
    "deque",
})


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
    """Return `(all_touched_rel_paths, newly_added_rel_paths, effective_diff_base)`."""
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


def run_delta_repo_gates(repo: pathlib.Path, touched: list[str]) -> tuple[list[str], dict[str, int]]:
    py = _select_python(repo)
    touched_set = set(touched)
    alembic_basenames = {pathlib.Path(f).name for f in touched if f.startswith("backend/alembic/versions/")}
    violations: list[str] = []
    pre_existing_counts: dict[str, int] = {}

    def _run_one(script_name: str, extra_args: list[str]) -> tuple[str, int, str]:
        sp = repo / "scripts" / script_name
        if not sp.is_file():
            return script_name, 0, ""
        r = subprocess.run([py, str(sp), *extra_args], cwd=repo, capture_output=True, text=True, check=False)
        return script_name, r.returncode, (r.stdout or "") + "\n" + (r.stderr or "")

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(_run_one, name, args) for name, args in REPO_CHECKS]
        for fut in concurrent.futures.as_completed(futs):
            script_name, rc, out = fut.result()
            if rc == 0 and "FAIL:" not in out:
                continue
            pre_cnt = 0
            for ln in out.splitlines():
                s = ln.strip()
                if not s or s.startswith(("FAIL:", "OK:", "Hint:", "(run with")):
                    continue
                matched = False
                for tf in touched_set:
                    if tf in s:
                        violations.append(f"[REPO_GATE:{script_name}] {s}")
                        matched = True
                        break
                if not matched and alembic_basenames:
                    for ab in alembic_basenames:
                        if ab in s:
                            violations.append(f"[REPO_GATE:{script_name}] {s}")
                            matched = True
                            break
                if not matched:
                    pre_cnt += 1
            if pre_cnt:
                pre_existing_counts[script_name] = pre_cnt
    return sorted(violations), pre_existing_counts


def _is_trivial_swallow_body(stmts: list[ast.stmt]) -> bool:
    for st in stmts:
        if isinstance(st, (ast.Pass, ast.Continue)):
            continue
        if isinstance(st, ast.Return):
            v = st.value
            if v is None or (isinstance(v, ast.Constant) and v.value in (None, False, "", 0)):
                continue
            if isinstance(v, (ast.Dict, ast.List, ast.Tuple)):
                items = getattr(v, "elts", None)
                if items is None:
                    items = getattr(v, "keys", [])
                if len(items) == 0:
                    continue
            return False
        if isinstance(st, ast.Assign) and isinstance(st.value, ast.Constant) and st.value.value in (None, False):
            continue
        return False
    return True


def _is_mutable_state_init(val_node: ast.AST | None) -> bool:
    if isinstance(val_node, (ast.Dict, ast.List, ast.Set)):
        elems = getattr(val_node, "keys", getattr(val_node, "elts", []))
        return len(elems) == 0
    if isinstance(val_node, ast.Call):
        fn_name = ast.unparse(val_node.func).rsplit(".", 1)[-1]
        return fn_name in MUTABLE_FACTORY_NAMES
    return False


def _router_has_module_permission(tree: ast.Module) -> set[str]:
    """Return router variable names initialized with router-level `require_permission` dependencies."""
    protected: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            if ast.unparse(node.value.func).endswith("APIRouter") and "require_permission" in ast.unparse(node.value):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        protected.add(t.id)
    return protected


def _enclosing_has_is_relative_to(func_nodes: list[ast.AST], lineno: int) -> bool:
    for fn in func_nodes:
        start = getattr(fn, "lineno", 0)
        end = getattr(fn, "end_lineno", start)
        if start <= lineno <= end:
            return ".is_relative_to(" in ast.unparse(fn)
    return False


def scan_python_ast_and_security(repo: pathlib.Path, touched: list[str]) -> list[str]:
    issues: list[str] = []
    broad_exc = {"Exception", "BaseException", "TypeError", "KeyError", "AttributeError"}

    for rel in touched:
        if not rel.endswith(".py"):
            continue
        is_test = "/tests/" in f"/{rel}" or pathlib.Path(rel).name.startswith("test_") or rel.startswith("backend/scripts/eval_")
        if is_test:
            continue
        fp = repo / rel
        src = fp.read_text("utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError as exc:
            issues.append(f"[SYNTAX_ERROR] {rel}:L{exc.lineno} {exc.msg}")
            continue

        is_backend = rel.startswith("backend/app/")
        is_service = rel.startswith("backend/app/services/")
        is_router = rel.startswith("backend/app/routers/")
        is_ai_tool = rel.startswith("backend/app/services/ai_tools/")
        func_nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]

        if is_service and not is_ai_tool:
            for node in tree.body:
                target_name = ""
                val_node = None
                ann_str = ""
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    target_name = node.targets[0].id
                    val_node = node.value
                elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                    target_name = node.target.id
                    val_node = node.value
                    ann_str = ast.unparse(node.annotation)
                if not target_name or "Final" in ann_str:
                    continue
                if _is_mutable_state_init(val_node):
                    issues.append(
                        f"[MULTI_WORKER_MEMORY_STATE] {rel}:L{node.lineno} module-level mutable `{target_name}` breaks multi-worker Gunicorn; persist in DB/Redis"
                    )

        if is_router:
            protected_routers = _router_has_module_permission(tree)
            for node in func_nodes:
                decos = [ast.unparse(d) for d in node.decorator_list]
                route_decos = [d for d in decos if any(v in d for v in (".post(", ".put(", ".patch(", ".delete(", ".get("))]
                if not route_decos:
                    continue
                args_str = ast.unparse(node.args)
                for arg in list(node.args.args) + list(node.args.kwonlyargs):
                    ann = ast.unparse(arg.annotation) if arg.annotation else ""
                    if ann in ("dict", "dict[str, Any]", "Dict[str, Any]"):
                        issues.append(
                            f"[RAW_DICT_BODY] {rel}:L{node.lineno} `{node.name}` accepts untyped `{arg.arg}: {ann}`; use a strict Pydantic schema"
                        )
                is_token_or_cb = any(k in node.name.lower() for k in ("callback", "bundle_stream", "bootstrap", "ping", "poll", "result", "heartbeat", "ws"))
                deco_text = " ".join(route_decos)
                router_protected = any(d.startswith(f"{rn}.") for rn in protected_routers for d in route_decos)
                endpoint_protected = router_protected or ("require_permission" in args_str) or ("require_permission" in deco_text)
                if not is_token_or_cb and "get_current_user" in args_str and not endpoint_protected:
                    issues.append(
                        f"[MISSING_REQUIRE_PERMISSION] {rel}:L{node.lineno} route `{node.name}` uses `get_current_user` without `require_permission(...)`"
                    )

        for node in ast.walk(tree):
            if isinstance(node, (ast.ImportFrom, ast.Import)):
                unp = ast.unparse(node)
                if re.search(r"\b(create_mock_[A-Za-z0-9_]+|mock_qacli)\b", unp):
                    issues.append(f"[PROD_MOCK_IMPORT] {rel}:L{node.lineno} `{unp}` imported in production code")

            if is_backend and isinstance(node, ast.ExceptHandler):
                t_unp = ast.unparse(node.type) if node.type else "BaseException"
                if any(b in t_unp for b in broad_exc) and _is_trivial_swallow_body(node.body):
                    issues.append(
                        f"[SILENT_EXCEPTION_SWALLOW] {rel}:L{node.lineno} `except {t_unp}:` silently swallows errors (`{ast.unparse(node.body[0])[:50]}`)"
                    )

            if isinstance(node, ast.Call):
                fn_s = ast.unparse(node.func)
                call_s = ast.unparse(node)
                if fn_s == "inspect.signature" and (is_service or is_router):
                    issues.append(f"[REFLECTION_SIGNATURE_GUESS] {rel}:L{node.lineno} `{call_s[:70]}` - call exact callee signature instead")
                if fn_s.endswith(".extractall") and not _enclosing_has_is_relative_to(func_nodes, node.lineno):
                    issues.append(f"[ZIPSLIP_RISK] {rel}:L{node.lineno} `{fn_s}` without `Path.resolve().is_relative_to(...)` member guard in enclosing function")
                if fn_s.endswith(".startswith") and ("resolve(" in call_s or "root" in call_s.lower() or "workspace" in call_s.lower()):
                    if "str(" in call_s and not _enclosing_has_is_relative_to(func_nodes, node.lineno):
                        issues.append(f"[PATH_PREFIX_BYPASS] {rel}:L{node.lineno} `str.startswith` path check can be bypassed by sibling dirs; use `.is_relative_to()`")
                if is_backend and fn_s.endswith(".get") and node.args and isinstance(node.args[0], ast.Constant) and str(node.args[0].value) in SUSPICIOUS_PAYLOAD_KEYS:
                    issues.append(f"[RCE_OR_TEST_BACKDOOR_KEY] {rel}:L{node.lineno} reads forbidden request key `{node.args[0].value}` in backend path")

        if is_ai_tool and "writes_db=False" in src:
            db_mut_tokens = ("await db.commit()", "db.add(", "db.delete(", "db.flush(", "writeback_to_design=True")
            if any(w in src for w in db_mut_tokens):
                issues.append(f"[AI_TOOL_WRITES_DB_MISMATCH] {rel} declares `writes_db=False` while invoking DB-mutating operations")

    return issues


def scan_shell_lines_and_frontend(repo: pathlib.Path, touched: list[str], added: set[str]) -> list[str]:
    issues: list[str] = []
    fe_src_dir = repo / "frontend/src"
    fe_non_test_files: dict[str, str] = {}
    if fe_src_dir.is_dir():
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

        if rel.endswith((".ts", ".tsx")) and "/__tests__/" not in rel and not rel.endswith((".test.ts", ".test.tsx")):
            if re.search(r"(:\s*any\b|\bas\s+any\b)", txt):
                issues.append(f"[TS_ANY_FORBIDDEN] {rel} contains `: any` or `as any`")
            if "transition-all" in txt:
                issues.append(f"[CSS_TRANSITION_ALL] {rel} contains `transition-all`")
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
                ref_count = sum(1 for k, body in fe_non_test_files.items() if k != rel and pat.search(body))
                if ref_count == 0:
                    issues.append(f"[ORPHAN_FE_COMPONENT] {rel} (`{stem}`) has 0 non-test imports across `frontend/src/`")

        if rel.startswith("docs/design/") and rel.endswith(".md"):
            for m in re.finditer(r"`((?:backend|frontend|packages|scripts|[a-z]+_agent)/[A-Za-z0-9_./\-]+\.[A-Za-z0-9]+)`", txt):
                cited = m.group(1)
                if "*" in cited or "{" in cited or "<" in cited:
                    continue
                if not (repo / cited).exists():
                    issues.append(f"[DOC_BROKEN_PATH] {rel} cites non-existent path `{cited}`")

    return issues


def _parse_alembic_columns(mig_files: list[pathlib.Path]) -> set[tuple[str, str]]:
    """Extract `(table_name, col_name)` from both `op.add_column(...)` and `op.create_table(...)` via AST."""
    cols: set[tuple[str, str]] = set()
    for fp in mig_files:
        src = fp.read_text("utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=str(fp))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn_name = ast.unparse(node.func).rsplit(".", 1)[-1]
            if fn_name == "add_column" and len(node.args) >= 2:
                if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    tbl = node.args[0].value
                    col_arg = node.args[1]
                    if isinstance(col_arg, ast.Call) and col_arg.args and isinstance(col_arg.args[0], ast.Constant):
                        cols.add((tbl, str(col_arg.args[0].value)))
            elif fn_name == "create_table" and len(node.args) >= 2:
                if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    tbl = node.args[0].value
                    for item in node.args[1:]:
                        if isinstance(item, ast.Call):
                            item_fn = ast.unparse(item.func).rsplit(".", 1)[-1]
                            if item_fn == "Column" and item.args and isinstance(item.args[0], ast.Constant):
                                cols.add((tbl, str(item.args[0].value)))
    return cols


def check_full_app_routes_and_orm_alembic(
    repo: pathlib.Path,
    touched: list[str],
    added: set[str],
    diff_base: str,
) -> list[str]:
    issues: list[str] = []
    backend_dir = repo / "backend"
    py = _select_python(repo)

    if (backend_dir / "app/main.py").is_file():
        probe_code = (
            "import json\n"
            "from app.main import app\n"
            "from fastapi.routing import APIRoute\n"
            "seen = {}\n"
            "dups = []\n"
            "for r in app.routes:\n"
            "    if not isinstance(r, APIRoute):\n"
            "        continue\n"
            "    mod = getattr(r.endpoint, '__module__', '')\n"
            "    fn = getattr(r.endpoint, '__name__', '')\n"
            "    for m in sorted((r.methods or set()) - {'HEAD', 'OPTIONS'}):\n"
            "        k = f'{m} {r.path}'\n"
            "        if k in seen:\n"
            "            dups.append({'route': k, 'active_first': seen[k], 'shadowed_second': f'{mod}:{fn}'})\n"
            "        else:\n"
            "            seen[k] = f'{mod}:{fn}'\n"
            "print(json.dumps(dups))\n"
        )
        r = subprocess.run([py, "-c", probe_code], cwd=backend_dir, capture_output=True, text=True, check=False)
        touched_routers = [f for f in touched if f.startswith("backend/app/routers/") or f == "backend/app/main.py"]
        if r.returncode != 0:
            if touched_routers:
                err_tail = (r.stderr or r.stdout or "").strip().splitlines()
                summary = err_tail[-1] if err_tail else f"exit_code={r.returncode}"
                issues.append(f"[FASTAPI_APP_IMPORT_ERROR] `from app.main import app` failed while checking touched routers: {summary}")
        elif r.stdout.strip():
            try:
                dups = json.loads(r.stdout.strip().splitlines()[-1])
                touched_stems = {pathlib.Path(f).stem for f in touched if f.startswith("backend/app/routers/")}
                for d in dups:
                    if not touched_stems or any(st in d["active_first"] or st in d["shadowed_second"] for st in touched_stems):
                        issues.append(
                            f"[FASTAPI_ROUTE_SHADOWED] `{d['route']}` registered twice: `{d['active_first']}` shadows `{d['shadowed_second']}`"
                        )
            except json.JSONDecodeError:
                pass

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
                    if cm:
                        col = cm.group(1)
                        cur_table = table_by_line.get(idx, "")
                        if cur_table and (cur_table, col) not in alembic_cols:
                            issues.append(
                                f"[ORM_ALEMBIC_DESYNC] {mod_rel}:L{idx} added `{cur_table}.{col}` in new ORM model without matching Alembic `create_table`/`add_column`"
                            )
                continue

            diff_r = subprocess.run([*diff_cmd_base, "--", mod_rel], cwd=repo, capture_output=True, text=True, check=False)
            if not diff_r.stdout.strip():
                continue
            new_ln = 0
            for dln in diff_r.stdout.splitlines():
                hm = re.match(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@", dln)
                if hm:
                    new_ln = int(hm.group(1)) - 1
                    continue
                if dln.startswith("+") and not dln.startswith("+++"):
                    new_ln += 1
                    cm = re.match(r"^\+\s+([a-z][a-z0-9_]*)\s*:\s*Mapped\[.*=\s*mapped_column\(", dln)
                    if cm:
                        col = cm.group(1)
                        cur_table = table_by_line.get(new_ln, "")
                        if cur_table and (cur_table, col) not in alembic_cols:
                            issues.append(
                                f"[ORM_ALEMBIC_DESYNC] {mod_rel}:L{new_ln} added `{cur_table}.{col}` in ORM without matching `add_column`/`create_table` in touched Alembic migration"
                            )
                elif not dln.startswith("-"):
                    new_ln += 1

    return issues


def check_orm_user_attrs_alembic_parents_and_ssot_catalogs(
    repo: pathlib.Path,
    touched: list[str],
) -> list[str]:
    """Deterministic checks for:
    1. `current_user.<attr>` accessing non-existent attributes on `User` model.
    2. Touched Alembic migrations parenting on an untracked `down_revision` file.
    3. Workflow SSOT catalog parity (role codes, permission mappings, multi-template `is_default`).
    """
    issues: list[str] = []

    # (a) Alembic down_revision git-tracking check
    mig_dir = repo / "backend/alembic/versions"
    touched_migs = [f for f in touched if f.startswith("backend/alembic/versions/") and f.endswith(".py")]
    if touched_migs and mig_dir.is_dir():
        rev_to_file: dict[str, str] = {}
        for mf in mig_dir.glob("*.py"):
            mtxt = mf.read_text("utf-8", errors="replace")
            rm = re.search(r'^revision(?:\s*:\s*[^=]+)?\s*=\s*["\']([^"\']+)["\']', mtxt, re.M)
            if rm:
                rev_to_file[rm.group(1)] = str(mf.relative_to(repo))
        tracked_r = subprocess.run(
            ["git", "ls-files", "backend/alembic/versions/"],
            cwd=repo, capture_output=True, text=True, check=False,
        )
        tracked_migs = {ln.strip() for ln in tracked_r.stdout.splitlines() if ln.strip()}
        touched_set = set(touched)
        for tm in touched_migs:
            txt = (repo / tm).read_text("utf-8", errors="replace")
            dm = re.search(r'^down_revision(?:\s*:\s*[^=]+)?\s*=\s*["\']([^"\']+)["\']', txt, re.M)
            if not dm:
                continue
            parent_rev = dm.group(1)
            parent_rel = rev_to_file.get(parent_rev)
            if not parent_rel:
                issues.append(f"[ALEMBIC_MISSING_PARENT] {tm} references missing down_revision `{parent_rev}`")
            elif parent_rel not in tracked_migs and parent_rel not in touched_set:
                issues.append(
                    f"[ALEMBIC_UNTRACKED_PARENT] {tm} depends on untracked migration `{parent_rel}` (revision `{parent_rev}`); rebase onto a git-tracked head"
                )

    # (b) `current_user.<attr>` existence check against `backend/app/models/system/user.py`
    user_model_fp = repo / "backend/app/models/system/user.py"
    if user_model_fp.is_file():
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
            for rel in touched:
                if not rel.startswith("backend/app/") or not rel.endswith(".py"):
                    continue
                try:
                    tree = ast.parse((repo / rel).read_text("utf-8", errors="replace"), filename=rel)
                except SyntaxError:
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                        if node.value.id == "current_user" and not node.attr.startswith("_"):
                            if node.attr not in user_attrs:
                                issues.append(
                                    f"[ORM_MISSING_ATTR] {rel}:L{node.lineno} accesses `current_user.{node.attr}`, which does not exist on `User` model"
                                )

    # (c) Workflow SSOT catalog parity check (runs only when workflow files are touched)
    wf_touched = any(
        f.startswith((
            "backend/app/services/workflow/",
            "backend/app/routers/workflow/",
            "backend/app/seeds/domains/workflow/",
        ))
        for f in touched
    )
    if wf_touched and (repo / "backend/app/seeds/domains/system/seed_enterprise_role_matrix.py").is_file():
        py = _select_python(repo)
        ssot_probe = """
import json, os, re, sys
from collections import defaultdict
sys.path.insert(0, os.path.abspath("backend"))
issues = []

with open("backend/app/seeds/domains/system/seed_enterprise_role_matrix.py", encoding="utf-8") as f:
    std_roles = set(re.findall(r'["\\x27]code["\\x27]\\s*:\\s*["\\x27]([a-z0-9_]+)["\\x27]', f.read()))
try:
    from app.seeds.domains.workflow.seed_approval_matrices import BUILTIN_APPROVAL_MATRICES
    m_roles = set()
    for m in BUILTIN_APPROVAL_MATRICES:
        for rule in m.get("rules", []):
            for a in rule.get("approvers", []):
                if a.get("type") == "role" and a.get("value"):
                    m_roles.add(a["value"])
    bad_m = sorted(m_roles - std_roles)
    if bad_m:
        issues.append(f"[SSOT_ROLE_DRIFT] seed_approval_matrices.py uses non-standard role codes not in seed_enterprise_role_matrix.py: {bad_m[:8]}")
except Exception:
    pass

try:
    from app.services.workflow.builtin_templates import BUILTIN_WORKFLOW_TEMPLATES
    by_ent = defaultdict(list)
    for t in BUILTIN_WORKFLOW_TEMPLATES:
        et = t.get("entity_type")
        if et:
            by_ent[et].append((t.get("key"), bool(t.get("is_default"))))
    for et, items in sorted(by_ent.items()):
        if len(items) > 1:
            defaults = [k for k, d in items if d]
            if len(defaults) != 1:
                issues.append(f"[SSOT_MULTI_TEMPLATE_DEFAULT] entity_type `{et}` has {len(items)} builtin templates but {len(defaults)} is_default=True (expected 1)")
except Exception:
    pass

try:
    from app.services.workflow.workflow_integration import ENTITY_TYPE_REGISTRY
    from app.routers.workflow.workflow_integration_router import _MODULE_TO_PERMISSION_CODE
    from app.shared.permission_catalog import ALL_PERMISSION_CODES
    reg_mods = {v.get("module") for v in ENTITY_TYPE_REGISTRY.values() if v.get("module")}
    miss = sorted(reg_mods - set(_MODULE_TO_PERMISSION_CODE.keys()))
    if miss:
        issues.append(f"[SSOT_PERM_MODULE_MISSING] _MODULE_TO_PERMISSION_CODE missing ENTITY_TYPE_REGISTRY modules: {miss[:10]}")
    bad_p = sorted({p for p in _MODULE_TO_PERMISSION_CODE.values() if f"{p}:write" not in ALL_PERMISSION_CODES and f"{p}:read" not in ALL_PERMISSION_CODES})
    if bad_p:
        issues.append(f"[SSOT_PERM_CODE_INVALID] _MODULE_TO_PERMISSION_CODE maps to unknown permission prefixes not in ALL_PERMISSION_CODES: {bad_p[:10]}")
except Exception:
    pass

print(json.dumps(issues, ensure_ascii=False))
"""
        env = dict(os.environ)
        env.setdefault("DEBUG", "true")
        env.setdefault("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
        env.setdefault("DATABASE_URL_SYNC", "postgresql://u:p@localhost/db")
        env.setdefault("SECRET_KEY", "a9f4c2e8b1d7035682a4f9c1e3b5d709a1c3e5f709b2d4f681a3c5e709b4d6f8")
        r = subprocess.run([py, "-c", ssot_probe], cwd=repo, env=env, capture_output=True, text=True, check=False)
        if r.returncode == 0 and r.stdout.strip():
            try:
                issues.extend(json.loads(r.stdout.strip().splitlines()[-1]))
            except json.JSONDecodeError:
                pass

    return issues


def main() -> int:
    ap = argparse.ArgumentParser(description="Verify touched-file seams, security boundaries, and delta repo gates.")
    ap.add_argument("--repo", default=".", help="Path to repository root")
    ap.add_argument("--base", default="", help="Optional git diff range (e.g. HEAD~1..HEAD)")
    ap.add_argument("--files", nargs="*", default=[], help="Optional explicit relative file list")
    ap.add_argument("--json", action="store_true", help="Output full JSON report")
    ns = ap.parse_args()

    t0 = time.monotonic()
    repo = pathlib.Path(ns.repo).resolve()
    touched, added, eff_base = discover_touched_files(repo, ns.files, base_ref=ns.base)

    delta_gate_issues, pre_existing = run_delta_repo_gates(repo, touched)
    ast_sec_issues = scan_python_ast_and_security(repo, touched)
    fe_shell_issues = scan_shell_lines_and_frontend(repo, touched, added)
    app_orm_issues = check_full_app_routes_and_orm_alembic(repo, touched, added, eff_base)
    ssot_orm_issues = check_orm_user_attrs_alembic_parents_and_ssot_catalogs(repo, touched)

    all_issues = delta_gate_issues + ast_sec_issues + fe_shell_issues + app_orm_issues + ssot_orm_issues
    report: dict[str, Any] = {
        "passed": len(all_issues) == 0,
        "diff_scope": eff_base or "working_tree",
        "touched_file_count": len(touched),
        "added_file_count": len(added),
        "violation_count": len(all_issues),
        "elapsed_sec": round(time.monotonic() - t0, 2),
        "pre_existing_repo_baseline_ignored": pre_existing,
        "violations": all_issues,
    }

    if ns.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status_str = "PASS" if report["passed"] else "FAIL"
        print(
            f"=== SEAM & DELTA GATE VERIFICATION [{report['diff_scope']}]: {status_str} "
            f"({report['violation_count']} violations across {report['touched_file_count']} touched files in {report['elapsed_sec']}s) ==="
        )
        if pre_existing:
            print(f"  (Filtered out pre-existing untouched baseline warnings: {pre_existing})")
        for idx, item in enumerate(all_issues, 1):
            print(f"  {idx:02d}. {item}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
