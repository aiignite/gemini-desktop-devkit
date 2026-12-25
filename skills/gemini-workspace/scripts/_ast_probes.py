#!/usr/bin/env python3
"""_ast_probes.py — Pure-Stdlib Python AST & Anti-Fake-Closure Probes (Dual-Plane: Local Mac + Cloud VM).

Zero third-party or `.venv` dependencies. Compatible with Python 3.9-3.13+.
Can be imported by `verify_seams_and_gates.py` OR run standalone on an unpacked Cloud VM snapshot:
  python3 _ast_probes.py --repo /working_dir/<id>/repo_snapshot [--files f1.py f2.py]
"""
from __future__ import annotations

import argparse
import ast
import builtins
import json
import pathlib
import re
import subprocess
import sys

if str(pathlib.Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _ast_probes_rules import (  # noqa: E402,F401
    EXEMPT_PUBLIC_ROUTER_NAMES,
    FILTER_SCOPE_PARAMS,
    GATE_QUERY_KEYWORDS,
    MUTABLE_FACTORY_NAMES,
    P0_BLOCKER_PREFIXES,
    PYTHON_BUILTINS,
    QUERY_FN_PREFIXES,
    SUSPICIOUS_PAYLOAD_KEYS,
    _enclosing_has_is_relative_to,
    _extract_evaluate_only_gates,
    _extract_template_scenes,
    _find_ai_tool_missing_metadata,
    _find_ai_tool_schema_param_drift,
    _find_bytes_regex_errors,
    _find_decimal_non_finite,
    _find_fake_solver_backend_claim,
    _find_pg_is_not_literals,
    _find_sync_io_in_async,
    _find_unbounded_upload_reads,
    _find_unsafe_model_file_reads,
    _find_unused_filter_params,
    _is_mutable_state_init,
    _is_query_default_true,
    _is_stub_ignored_db_fn,
    _is_trivial_swallow_body,
    _router_has_module_permission,
    check_alembic_single_head,
    check_undefined_names,
    sort_violations_by_severity,
)
from _ast_probes_types import (  # noqa: E402,F401
    _fast_grep_backend,
    _find_dataclass_missing_attrs,
    _find_sqlite_partial_index_missing_where,
    _find_unawaited_coroutines,
)

def _scan_single_python_file(fp: pathlib.Path, rel: str) -> dict[str, object]:
    """Pure single-file AST & security probe (cacheable in L1 by mtime+size+sha256)."""
    src = fp.read_text("utf-8", errors="replace")
    try:
        tree = ast.parse(src, filename=rel)
    except SyntaxError as exc:
        return {
            "issues": [f"[SYNTAX_ERROR] {rel}:L{exc.lineno} {exc.msg}"],
            "missing_perm": [],
            "published_events": [],
            "evaluate_only_gates": [],
            "template_scenes": [],
            "is_orphan_candidate": False,
        }

    issues: list[str] = list(check_undefined_names(tree, rel))
    issues.extend(_find_bytes_regex_errors(tree, rel))
    issues.extend(_find_unawaited_coroutines(tree, rel, fp))
    issues.extend(_find_dataclass_missing_attrs(tree, rel, fp))
    missing_perm: list[list[object]] = []
    published_events: list[list[object]] = []
    evaluate_only_gates: list[list[object]] = []
    template_scenes: list[list[object]] = []
    broad_exc = {"Exception", "BaseException", "TypeError", "KeyError", "AttributeError"}

    is_backend = rel.startswith("backend/app/")
    is_service = rel.startswith("backend/app/services/")
    is_module_api = rel.startswith("backend/app/modules/") and fp.name.endswith("module_api.py")
    is_router = rel.startswith("backend/app/routers/")
    is_ai_tool = rel.startswith("backend/app/services/ai_tools/")
    func_nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]

    if is_backend:
        issues.extend(_find_pg_is_not_literals(tree, rel))
        if rel.startswith("backend/app/models/"):
            issues.extend(_find_sqlite_partial_index_missing_where(tree, rel))
        issues.extend(_find_unsafe_model_file_reads(func_nodes, rel))
        issues.extend(_find_decimal_non_finite(func_nodes, rel))
        template_scenes = _extract_template_scenes(tree)
        if fp.name.endswith("_gates.py"):
            evaluate_only_gates = _extract_evaluate_only_gates(tree)
    if is_service and not is_ai_tool:
        issues.extend(_find_fake_solver_backend_claim(tree, rel))
    if is_ai_tool:
        issues.extend(_find_ai_tool_schema_param_drift(tree, rel))
        issues.extend(_find_ai_tool_missing_metadata(tree, rel))

    # ARQ WorkerSettings `redis_settings` defined as @staticmethod/def instead of RedisSettings attribute
    if is_backend:
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and "WorkerSettings" in node.name:
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == "redis_settings":
                        issues.append(
                            f"[WORKER_SETTINGS_STATICMETHOD] {rel}:L{item.lineno} `{node.name}.redis_settings` is a method/staticmethod; ARQ requires a RedisSettings attribute"
                        )

    is_orphan_candidate = is_backend and fp.name.endswith(("_bridge.py", "_adapter.py", "_stamp_service.py"))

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
        for fn in func_nodes:
            if ("enrich" in fn.name.lower() or "adapter" in fn.name.lower() or "enricher" in rel) and _is_stub_ignored_db_fn(fn):
                issues.append(
                    f"[STUB_ENRICHER_OR_ADAPTER] {rel}:L{fn.lineno} `{fn.name}` accepts `db`/`session` but never uses it or awaits, returning a constant dict"
                )
            issues.extend(_find_unused_filter_params(fn, rel))
            if isinstance(fn, ast.AsyncFunctionDef):
                issues.extend(_find_sync_io_in_async(fn, rel))
            issues.extend(_find_unbounded_upload_reads(fn, rel))

    if is_module_api:
        for fn in func_nodes:
            issues.extend(_find_unused_filter_params(fn, rel))
            if isinstance(fn, ast.AsyncFunctionDef):
                issues.extend(_find_sync_io_in_async(fn, rel))

    if is_router:
        protected_routers = _router_has_module_permission(tree)
        for node in func_nodes:
            decos = [ast.unparse(d) for d in node.decorator_list]
            route_decos = [d for d in decos if any(v in d for v in (".post(", ".put(", ".patch(", ".delete(", ".get("))]
            if not route_decos:
                continue
            args_str = ast.unparse(node.args)
            pos_args = list(node.args.args)
            pos_defaults = [None] * (len(pos_args) - len(node.args.defaults)) + list(node.args.defaults)
            param_defaults = list(zip(pos_args, pos_defaults)) + list(zip(node.args.kwonlyargs, node.args.kw_defaults))
            for arg, default_node in param_defaults:
                ann = ast.unparse(arg.annotation) if arg.annotation else ""
                if ann in ("dict", "dict[str, Any]", "Dict[str, Any]"):
                    issues.append(
                        f"[RAW_DICT_BODY] {rel}:L{node.lineno} `{node.name}` accepts untyped `{arg.arg}: {ann}`; use a strict Pydantic schema"
                    )
                if any(k in arg.arg.lower() for k in GATE_QUERY_KEYWORDS) and _is_query_default_true(default_node):
                    issues.append(
                        f"[DEFAULT_TRUE_GATE_QUERY] {rel}:L{node.lineno} route `{node.name}` gate param `{arg.arg}` defaults to `Query(default=True)` (caller can omit to auto-pass)"
                    )
            is_token_or_cb = any(k in node.name.lower() for k in ("callback", "bundle_stream", "bootstrap", "ping", "poll", "result", "heartbeat", "ws"))
            deco_text = " ".join(route_decos)
            router_protected = any(d.startswith(f"{rn}.") for rn in protected_routers for d in route_decos)
            endpoint_protected = router_protected or ("require_permission" in args_str) or ("require_permission" in deco_text)
            if not is_token_or_cb and "get_current_user" in args_str and not endpoint_protected:
                if fp.name not in EXEMPT_PUBLIC_ROUTER_NAMES and not fp.name.startswith("public_"):
                    missing_perm.append([
                        node.lineno,
                        f"[MISSING_REQUIRE_PERMISSION] {rel}:L{node.lineno} route `{node.name}` uses `get_current_user` without `require_permission(...)`",
                    ])
            issues.extend(_find_unbounded_upload_reads(node, rel))
            if isinstance(node, ast.AsyncFunctionDef):
                issues.extend(_find_sync_io_in_async(node, rel))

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
            if (fn_s == "require_permission" or fn_s.endswith(".require_permission")) and len(node.args) == 1 and not node.keywords:
                if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str) and ":" in node.args[0].value:
                    issues.append(
                        f"[REQUIRE_PERMISSION_SINGLE_ARG] {rel}:L{node.lineno} `require_permission({node.args[0].value!r})` passes single colon string instead of `(module, action)` (403 for non-superusers)"
                    )
            if is_backend and (fn_s.endswith(".publish") or fn_s.rsplit(".", 1)[-1].startswith("emit_")):
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str) and "." in node.args[0].value:
                    published_events.append([node.lineno, node.args[0].value])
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

    return {
        "issues": issues,
        "missing_perm": missing_perm,
        "published_events": published_events,
        "evaluate_only_gates": evaluate_only_gates,
        "template_scenes": template_scenes,
        "is_orphan_candidate": is_orphan_candidate,
    }


def scan_python_ast_and_security(
    repo: pathlib.Path,
    touched: list[str],
    added: set[str] | None = None,
    diff_added_lines: dict[str, set[int]] | None = None,
    use_cache: bool = True,
) -> list[str]:
    issues: list[str] = []
    added_set = added or set()
    published_events: list[tuple[str, int, str]] = []
    evaluate_only_gates: list[tuple[str, int, str, list[str]]] = []
    template_scenes: list[tuple[str, int, str]] = []
    orphan_candidates: list[str] = []

    cache = None
    probe_ver = ""
    if use_cache:
        try:
            sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
            from _cache_store import DevkitCache, script_version_hash
            cache = DevkitCache(repo, disabled=False)
            probe_ver = script_version_hash(pathlib.Path(__file__))
        except Exception:
            cache = None

    new_cache_entries: list[tuple[pathlib.Path, str, object]] = []
    try:
        for rel in touched:
            if not rel.endswith(".py"):
                continue
            is_test = "/tests/" in f"/{rel}" or pathlib.Path(rel).name.startswith("test_") or rel.startswith("backend/scripts/eval_")
            if is_test:
                continue
            fp = repo / rel
            if not fp.is_file():
                continue

            rec = cache.get_file("ast_probe_file", fp, rel, probe_ver) if cache is not None else None
            if rec is None:
                rec = _scan_single_python_file(fp, rel)
                if cache is not None:
                    new_cache_entries.append((fp, rel, rec))

            issues.extend(rec.get("issues", []))
            # Full-file RBAC check on any touched router file (no diff-line bypass for bare get_current_user routes)
            for _lineno, msg in rec.get("missing_perm", []):
                issues.append(str(msg))
            for lineno, ev_name in rec.get("published_events", []):
                published_events.append((rel, int(lineno), str(ev_name)))
            for lineno, fn_name, delegated in rec.get("evaluate_only_gates", []):
                evaluate_only_gates.append((rel, int(lineno), str(fn_name), [str(d) for d in delegated]))
            for lineno, scene_key in rec.get("template_scenes", []):
                template_scenes.append((rel, int(lineno), str(scene_key)))
            if rec.get("is_orphan_candidate") and (rel in added_set or not diff_added_lines):
                orphan_candidates.append(rel)

        if cache is not None and new_cache_entries:
            cache.set_files("ast_probe_file", probe_ver, new_cache_entries)
    finally:
        if cache is not None:
            cache.close()

    for rel, lineno, ev_name in published_events:
        hits = _fast_grep_backend(repo, ev_name)
        has_listener = any(
            not re.search(r"\b(publish|emit_[a-zA-Z0-9_]+)\s*\(", bln)
            for _, bln in hits
        )
        if not has_listener:
            issues.append(
                f"[DEAD_EVENT_PUBLISH] {rel}:L{lineno} publishes `{ev_name}` with 0 non-test subscribers/handlers in `backend/app/`"
            )

    for rel, lineno, fn_name, delegated in evaluate_only_gates:
        symbols = [fn_name] + delegated
        has_external_caller = False
        for sym in symbols:
            hits = _fast_grep_backend(repo, sym)
            if any(brel != rel and not brel.endswith("_gates.py") for brel, _ in hits):
                has_external_caller = True
                break
        if not has_external_caller:
            issues.append(
                f"[EVALUATE_ONLY_GATE] {rel}:L{lineno} gate check `{fn_name}` is only evaluated in `*_gates.py` with 0 external enforcement callers in `backend/app/`; wire into write-side assert/transition"
            )

    for rel, lineno, scene_key in template_scenes:
        hits = _fast_grep_backend(repo, scene_key)
        is_registered = any(
            brel.startswith(("backend/app/seeds/", "backend/app/services/template/"))
            for brel, _ in hits
        )
        if not is_registered:
            issues.append(
                f"[UNREGISTERED_TEMPLATE_SCENE] {rel}:L{lineno} calls `render_by_scene({scene_key!r})` but `{scene_key}` is not registered in `backend/app/seeds/` or `backend/app/services/template/`"
            )

    for orel in orphan_candidates:
        stem = pathlib.Path(orel).stem
        hits = _fast_grep_backend(repo, stem)
        ref_cnt = sum(1 for brel, _ in hits if brel != orel)
        if ref_cnt == 0:
            issues.append(f"[ORPHAN_BACKEND_MODULE] {orel} (`{stem}`) has 0 non-test runtime imports in `backend/app/`")

    issues.extend(_probe_readonly_tool_1hop_db_write(repo, touched))
    issues.extend(_probe_seed_orphan_modules(repo, touched, added_set))
    issues.extend(_probe_dead_agent_helpers(repo, touched, added_set, diff_added_lines))
    issues.extend(check_alembic_single_head(repo, touched))
    return issues



def _probe_readonly_tool_1hop_db_write(repo: pathlib.Path, touched: list[str]) -> list[str]:
    """Detect writes_db=False tools whose 1-hop imported service callee performs DB writes."""
    findings: list[str] = []
    write_methods = {"commit", "flush"}
    write_sql_calls = {"update", "insert", "delete"}
    for rel in touched:
        if not rel.endswith(".py") or "/tests/" in f"/{rel}" or pathlib.Path(rel).name.startswith("test_"):
            continue
        fp = repo / rel
        if not fp.is_file():
            continue
        src = fp.read_text("utf-8", errors="replace")
        if "writes_db" not in src:
            continue
        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError:
            continue

        # Collect imported symbols -> candidate repo .py paths
        sym_to_mod: dict[str, tuple[str, str]] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                mod = node.module
                for alias in node.names:
                    local_name = alias.asname or alias.name
                    sym_to_mod[local_name] = (mod, alias.name)

        # Find functions/classes/calls explicitly marked writes_db=False
        readonly_funcs: list[tuple[str, int, ast.AST]] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call):
                        for kw in dec.keywords:
                            if kw.arg == "writes_db" and isinstance(kw.value, ast.Constant) and kw.value.value is False:
                                readonly_funcs.append((node.name, node.lineno, node))
            elif isinstance(node, ast.Call):
                has_ro = any(
                    kw.arg == "writes_db" and isinstance(kw.value, ast.Constant) and kw.value.value is False
                    for kw in node.keywords
                )
                if has_ro:
                    for kw in node.keywords:
                        if kw.arg in {"handler", "func", "fn"} and isinstance(kw.value, ast.Name):
                            target_fn_name = kw.value.id
                            for fn_node in tree.body:
                                if isinstance(fn_node, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn_node.name == target_fn_name:
                                    readonly_funcs.append((fn_node.name, fn_node.lineno, fn_node))

        if not readonly_funcs:
            continue

        for fn_name, fn_line, fn_node in readonly_funcs:
            called_syms: set[str] = set()
            for sub in ast.walk(fn_node):
                if isinstance(sub, ast.Call):
                    if isinstance(sub.func, ast.Name):
                        called_syms.add(sub.func.id)
                    elif isinstance(sub.func, ast.Attribute) and isinstance(sub.func.value, ast.Name):
                        called_syms.add(sub.func.value.id)
            for sym in sorted(called_syms):
                if sym not in sym_to_mod:
                    continue
                mod, orig_name = sym_to_mod[sym]
                if "service" not in mod and "repo" not in mod:
                    continue
                mod_rel = mod.replace(".", "/")
                cand_paths = [
                    repo / f"{mod_rel}.py",
                    repo / f"backend/{mod_rel}.py",
                    repo / f"{mod_rel}/__init__.py",
                    repo / f"backend/{mod_rel}/__init__.py",
                ]
                target_fp = next((c for c in cand_paths if c.is_file()), None)
                if target_fp is None:
                    continue
                try:
                    t_tree = ast.parse(target_fp.read_text("utf-8", errors="replace"), filename=str(target_fp))
                except SyntaxError:
                    continue
                for tnode in ast.walk(t_tree):
                    if isinstance(tnode, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and tnode.name == orig_name:
                        for inner in ast.walk(tnode):
                            if isinstance(inner, ast.Call) and isinstance(inner.func, ast.Attribute):
                                attr = inner.func.attr
                                if attr in write_methods:
                                    findings.append(
                                        f"[TOOL_READONLY_1HOP_DB_WRITE] {rel}:L{fn_line} (`{fn_name}`, writes_db=False) calls `{mod}.{orig_name}` which executes `.{attr}()` at {target_fp.relative_to(repo)}:L{inner.lineno}"
                                    )
                                    break
                                if attr == "execute" and inner.args:
                                    a0 = inner.args[0]
                                    if isinstance(a0, ast.Call) and isinstance(a0.func, ast.Name) and a0.func.id in write_sql_calls:
                                        findings.append(
                                            f"[TOOL_READONLY_1HOP_DB_WRITE] {rel}:L{fn_line} (`{fn_name}`, writes_db=False) calls `{mod}.{orig_name}` which executes `{a0.func.id}(...)` at {target_fp.relative_to(repo)}:L{inner.lineno}"
                                        )
                                        break
    return findings


def _probe_seed_orphan_modules(repo: pathlib.Path, touched: list[str], added_set: set[str]) -> list[str]:
    """Detect newly added seeds/**/seed_*.py files with 0 non-test callers."""
    findings: list[str] = []
    for rel in touched:
        norm = rel.replace("\\", "/")
        p = pathlib.Path(norm)
        if not (p.name.startswith("seed_") and p.suffix == ".py" and "/seeds/" in f"/{norm}"):
            continue
        if added_set and rel not in added_set:
            continue
        fp = repo / rel
        if not fp.is_file():
            continue
        stem = p.stem
        # Collect top-level seed_* functions in this file
        syms = [stem]
        try:
            tree = ast.parse(fp.read_text("utf-8", errors="replace"), filename=rel)
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("seed_"):
                    syms.append(node.name)
        except SyntaxError:
            pass
        # Search parent app tree (e.g. backend/app or parent of seeds/)
        parts = p.parts
        seed_idx = parts.index("seeds")
        search_root = repo.joinpath(*parts[:seed_idx]) if seed_idx > 0 else repo
        has_caller = False
        for pyf in search_root.rglob("*.py"):
            if pyf.resolve() == fp.resolve():
                continue
            rstr = str(pyf.relative_to(repo))
            if "/tests/" in f"/{rstr}" or pyf.name.startswith("test_") or "/__pycache__/" in f"/{rstr}":
                continue
            txt = pyf.read_text("utf-8", errors="replace")
            if any(re.search(rf"\b{re.escape(sym)}\b", txt) for sym in syms):
                has_caller = True
                break
        if not has_caller:
            findings.append(
                f"[SEED_ORPHAN_NO_CALLER] {rel} (`{stem}`) has 0 non-test callers under `{search_root.relative_to(repo)}`; wire into init_db/seed_data"
            )
    return findings


def _probe_dead_agent_helpers(
    repo: pathlib.Path,
    touched: list[str],
    added_set: set[str],
    diff_added_lines: dict[str, set[int]] | None,
) -> list[str]:
    """Detect newly added top-level public functions in `*_agent/` packages that have 0 non-test runtime callers."""
    findings: list[str] = []
    skip_names = {"cli.py", "__main__.py", "__init__.py", "main.py", "app.py", "server.py"}
    for rel in touched:
        norm = rel.replace("\\", "/")
        parts = pathlib.Path(norm).parts
        if not parts or not parts[0].endswith("_agent") or not norm.endswith(".py"):
            continue
        if "/tests/" in f"/{norm}" or pathlib.Path(norm).name.startswith("test_") or pathlib.Path(norm).name in skip_names:
            continue
        fp = repo / rel
        if not fp.is_file():
            continue
        src = fp.read_text("utf-8", errors="replace")
        try:
            tree = ast.parse(src, filename=rel)
        except SyntaxError:
            continue
        file_added_lines = (diff_added_lines or {}).get(rel)
        is_new_file = (rel in added_set) or (file_added_lines is None)
        candidates: list[tuple[int, str]] = []
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.name.startswith("_") or node.decorator_list:
                continue
            if is_new_file or (file_added_lines and node.lineno in file_added_lines):
                candidates.append((node.lineno, node.name))
        if not candidates:
            continue
        agent_root = repo / parts[0]
        other_texts: list[str] = []
        for pyf in agent_root.rglob("*.py"):
            if pyf.resolve() == fp.resolve():
                continue
            rstr = str(pyf.relative_to(repo))
            if "/tests/" in f"/{rstr}" or pyf.name.startswith("test_") or "/__pycache__/" in f"/{rstr}":
                continue
            other_texts.append(pyf.read_text("utf-8", errors="replace"))
        for lineno, fn_name in candidates:
            pat = re.compile(rf"\b{re.escape(fn_name)}\b")
            same_file_refs = len(pat.findall(src))
            called_elsewhere = any(pat.search(t) for t in other_texts)
            if same_file_refs <= 1 and not called_elsewhere:
                backend_hits = _fast_grep_backend(repo, fn_name)
                if not backend_hits:
                    findings.append(
                        f"[DEAD_HELPER_NO_CALLER] {rel}:L{lineno} function `{fn_name}` in `{parts[0]}/` has 0 non-test runtime callers; wire into entrypoint or remove"
                    )
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description="Standalone pure-stdlib AST & anti-fake-closure probe runner (Local Mac + Cloud VM).")
    ap.add_argument("--repo", default=".", help="Path to repo or unpacked snapshot root")
    ap.add_argument("--files", nargs="*", default=[], help="Optional relative Python files (defaults to all backend/app/*.py)")
    ap.add_argument("--no-cache", action="store_true", help="Disable out-of-repo L1 AST probe cache")
    ap.add_argument("--json", action="store_true", help="Output JSON")
    ns = ap.parse_args()
    repo = pathlib.Path(ns.repo).resolve()
    files = ns.files or [str(p.relative_to(repo)) for p in sorted((repo / "backend/app").rglob("*.py"))] if (repo / "backend/app").is_dir() else []
    issues = sort_violations_by_severity(scan_python_ast_and_security(repo, files, use_cache=not ns.no_cache))
    if ns.json:
        print(json.dumps({"passed": not issues, "count": len(issues), "violations": issues}, ensure_ascii=False, indent=2))
    else:
        print(f"=== AST PROBES: {'PASS' if not issues else 'FAIL'} ({len(issues)} findings across {len(files)} files) ===")
        for idx, it in enumerate(issues, 1):
            print(f"  {idx:02d}. {it}")
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
