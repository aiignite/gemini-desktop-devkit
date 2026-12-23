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

GATE_QUERY_KEYWORDS = (
    "linked",
    "passed",
    "approved",
    "verified",
    "signed",
    "valid",
    "compliant",
    "cleared",
    "checked",
    "confirmed",
    "gate",
    "ready",
    "exempt",
    "bypass",
    "skip",
    "baseline",
    "frozen",
)

PYTHON_BUILTINS = frozenset(dir(builtins)) | {
    "__file__",
    "__name__",
    "__doc__",
    "__package__",
    "__spec__",
    "__annotations__",
    "__loader__",
    "__cached__",
    "__builtins__",
    "__qualname__",
    "__class__",
}

FILTER_SCOPE_PARAMS = frozenset({
    "plant",
    "plant_code",
    "warehouse_type",
    "tenant_id",
    "org_id",
    "department_id",
    "factory_code",
})

QUERY_FN_PREFIXES = (
    "get_",
    "list_",
    "query_",
    "search_",
    "fetch_",
    "count_",
    "calc_",
    "compute_",
    "load_",
    "find_",
)

EXEMPT_PUBLIC_ROUTER_NAMES = frozenset({
    "auth.py",
    "health.py",
    "public.py",
    "login.py",
})

P0_BLOCKER_PREFIXES = (
    "[SYNTAX_ERROR]",
    "[UNDEFINED_NAME]",
    "[PROD_MOCK_IMPORT]",
    "[REQUIRE_PERMISSION_SINGLE_ARG]",
    "[DEFAULT_TRUE_GATE_QUERY]",
    "[WORKER_SETTINGS_STATICMETHOD]",
    "[ALEMBIC_MULTI_HEAD]",
    "[FASTAPI_ROUTE_SHADOWED]",
    "[FASTAPI_APP_IMPORT_ERROR]",
    "[ORM_ALEMBIC_DESYNC]",
    "[ORM_MISSING_ATTR]",
    "[RCE_OR_TEST_BACKDOOR_KEY]",
    "[ZIPSLIP_RISK]",
    "[PATH_PREFIX_BYPASS]",
    "[STUB_ENRICHER_OR_ADAPTER]",
    "[UNBOUNDED_UPLOAD_READ]",
    "[BYTES_REGEX_UNICODE_ESCAPE]",
    "[PG_IS_NOT_LITERAL]",
    "[UNSAFE_MODEL_FILE_READ]",
    "[AI_TOOL_SCHEMA_PARAM_DRIFT]",
    "[EVALUATE_ONLY_GATE]",
    "[ALEMBIC_UNTRACKED_PARENT]",
    "[ALEMBIC_REVISION_TOO_LONG]",
)


def sort_violations_by_severity(issues: list[str]) -> list[str]:
    """Place P0 blockers first (tagged `[P0-BLOCKER]`) ahead of standard findings."""
    blockers: list[str] = []
    others: list[str] = []
    for item in issues:
        if any(item.startswith(p) for p in P0_BLOCKER_PREFIXES):
            blockers.append(f"[P0-BLOCKER] {item}" if not item.startswith("[P0-BLOCKER]") else item)
        else:
            others.append(item)
    return blockers + others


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


def _collect_target_names(node: ast.AST | None, out: set[str]) -> None:
    if node is None:
        return
    if isinstance(node, ast.Name):
        out.add(node.id)
    elif isinstance(node, (ast.Tuple, ast.List, ast.Starred)):
        children = node.elts if hasattr(node, "elts") else [node.value]
        for ch in children:
            _collect_target_names(ch, out)
    elif isinstance(node, ast.ExceptHandler) and node.name:
        out.add(node.name)
    elif hasattr(ast, "MatchAs") and isinstance(node, ast.MatchAs) and node.name:
        out.add(node.name)
    elif hasattr(ast, "MatchStar") and isinstance(node, ast.MatchStar) and node.name:
        out.add(node.name)
    elif hasattr(ast, "MatchMapping") and isinstance(node, ast.MatchMapping) and node.rest:
        out.add(node.rest)


def _is_type_checking_if(node: ast.If) -> bool:
    test_s = ast.unparse(node.test)
    return test_s == "TYPE_CHECKING" or test_s.endswith(".TYPE_CHECKING")


def _collect_scope_bindings(stmts: list[ast.stmt]) -> set[str]:
    bound: set[str] = set()

    def _walk(nodes: list[ast.AST]) -> None:
        for n in nodes:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                bound.add(n.name)
                continue
            if isinstance(n, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                continue
            if isinstance(n, ast.Import):
                for a in n.names:
                    bound.add((a.asname or a.name).split(".", 1)[0])
            elif isinstance(n, ast.ImportFrom):
                for a in n.names:
                    if a.name != "*":
                        bound.add(a.asname or a.name)
            elif isinstance(n, ast.Assign):
                for t in n.targets:
                    _collect_target_names(t, bound)
            elif isinstance(n, (ast.AnnAssign, ast.AugAssign)):
                _collect_target_names(n.target, bound)
            elif isinstance(n, (ast.For, ast.AsyncFor)):
                _collect_target_names(n.target, bound)
            elif isinstance(n, (ast.With, ast.AsyncWith)):
                for item in n.items:
                    _collect_target_names(item.optional_vars, bound)
            elif isinstance(n, ast.ExceptHandler):
                if n.name:
                    bound.add(n.name)
            elif isinstance(n, ast.NamedExpr):
                _collect_target_names(n.target, bound)
            elif isinstance(n, (ast.Global, ast.Nonlocal)):
                bound.update(n.names)
            elif hasattr(ast, "MatchAs") and isinstance(n, (ast.MatchAs, ast.MatchStar, ast.MatchMapping)):
                _collect_target_names(n, bound)
            _walk(list(ast.iter_child_nodes(n)))

    _walk(list(stmts))
    return bound


def check_undefined_names(tree: ast.Module, rel: str) -> list[str]:
    """Pure-Python AST undefined-name (F821) detector with lexical scope tracking."""
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(a.name == "*" for a in node.names):
            return []

    future_annotations = any(
        isinstance(n, ast.ImportFrom) and n.module == "__future__" and any(a.name == "annotations" for a in n.names)
        for n in tree.body
    )
    found: set[tuple[int, str]] = set()
    issues: list[str] = []

    def _report(lineno: int, name: str) -> None:
        key = (lineno, name)
        if key not in found:
            found.add(key)
            issues.append(f"[UNDEFINED_NAME] {rel}:L{lineno} name `{name}` is not defined (possible NameError at runtime)")

    def _arg_names(args: ast.arguments) -> set[str]:
        names: set[str] = set()
        for a in list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs):
            names.add(a.arg)
        if args.vararg:
            names.add(args.vararg.arg)
        if args.kwarg:
            names.add(args.kwarg.arg)
        return names

    def _visit(node: ast.AST | None, env: frozenset[str], non_class_env: frozenset[str]) -> None:
        if node is None:
            return
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load) and node.id not in env:
                _report(node.lineno, node.id)
            return
        if isinstance(node, ast.If) and _is_type_checking_if(node):
            for s in node.orelse:
                _visit(s, env, non_class_env)
            return
        if isinstance(node, ast.AnnAssign):
            if not future_annotations:
                _visit(node.annotation, env, non_class_env)
            _visit(node.value, env, non_class_env)
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for d in node.decorator_list:
                _visit(d, env, non_class_env)
            for d in node.args.defaults:
                _visit(d, env, non_class_env)
            for d in node.args.kw_defaults:
                _visit(d, env, non_class_env)
            if not future_annotations:
                for a in list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs):
                    _visit(a.annotation, env, non_class_env)
                if node.args.vararg:
                    _visit(node.args.vararg.annotation, env, non_class_env)
                if node.args.kwarg:
                    _visit(node.args.kwarg.annotation, env, non_class_env)
                _visit(node.returns, env, non_class_env)
            fn_bound = _arg_names(node.args) | _collect_scope_bindings(node.body)
            fn_env = non_class_env | fn_bound
            for s in node.body:
                _visit(s, fn_env, fn_env)
            return
        if isinstance(node, ast.ClassDef):
            for d in node.decorator_list:
                _visit(d, env, non_class_env)
            for b in node.bases:
                _visit(b, env, non_class_env)
            for kw in node.keywords:
                _visit(kw.value, env, non_class_env)
            cls_bound = _collect_scope_bindings(node.body)
            cls_env = env | cls_bound
            for s in node.body:
                _visit(s, cls_env, non_class_env)
            return
        if isinstance(node, ast.Lambda):
            for d in node.args.defaults:
                _visit(d, env, non_class_env)
            for d in node.args.kw_defaults:
                _visit(d, env, non_class_env)
            lam_env = env | _arg_names(node.args)
            _visit(node.body, lam_env, non_class_env | _arg_names(node.args))
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            comp_env = env
            comp_non_cls = non_class_env
            for idx, gen in enumerate(node.generators):
                _visit(gen.iter, env if idx == 0 else comp_env, non_class_env if idx == 0 else comp_non_cls)
                t_names: set[str] = set()
                _collect_target_names(gen.target, t_names)
                comp_env = comp_env | t_names
                comp_non_cls = comp_non_cls | t_names
                for if_clause in gen.ifs:
                    _visit(if_clause, comp_env, comp_non_cls)
            if isinstance(node, ast.DictComp):
                _visit(node.key, comp_env, comp_non_cls)
                _visit(node.value, comp_env, comp_non_cls)
            else:
                _visit(node.elt, comp_env, comp_non_cls)
            return
        for child in ast.iter_child_nodes(node):
            _visit(child, env, non_class_env)

    mod_env = frozenset(PYTHON_BUILTINS | _collect_scope_bindings(tree.body))
    for stmt in tree.body:
        _visit(stmt, mod_env, mod_env)
    return issues


def _is_query_default_true(default_node: ast.AST | None) -> bool:
    if not isinstance(default_node, ast.Call):
        return False
    fn_name = ast.unparse(default_node.func).rsplit(".", 1)[-1]
    if fn_name != "Query":
        return False
    if default_node.args and isinstance(default_node.args[0], ast.Constant) and default_node.args[0].value is True:
        return True
    for kw in default_node.keywords:
        if kw.arg == "default" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
            return True
    return False


def _is_stub_ignored_db_fn(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    arg_names = [a.arg for a in list(fn.args.args) + list(fn.args.kwonlyargs)]
    db_params = [a for a in arg_names if a in ("db", "session")]
    if not db_params:
        return False
    if any(isinstance(n, ast.Await) for n in ast.walk(fn)):
        return False
    if any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in db_params for n in ast.walk(fn)):
        return False
    returns = [n.value for n in ast.walk(fn) if isinstance(n, ast.Return) and n.value is not None]
    return bool(returns) and all(isinstance(r, (ast.Dict, ast.DictComp)) for r in returns)


def _iter_direct_body_nodes(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ast.AST]:
    """Walk AST nodes in `fn.body` without descending into nested def/async def/class scopes."""
    out: list[ast.AST] = []
    stack: list[ast.AST] = list(fn.body)
    while stack:
        cur = stack.pop()
        out.append(cur)
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for ch in ast.iter_child_nodes(cur):
            stack.append(ch)
    return out


def _find_unbounded_upload_reads(fn: ast.FunctionDef | ast.AsyncFunctionDef, rel: str) -> list[str]:
    """Flag `await file.read()` with no byte limit on UploadFile parameters."""
    upload_params: set[str] = set()
    pos_args = list(fn.args.args)
    pos_defaults = [None] * (len(pos_args) - len(fn.args.defaults)) + list(fn.args.defaults)
    for arg, default_node in list(zip(pos_args, pos_defaults)) + list(zip(fn.args.kwonlyargs, fn.args.kw_defaults)):
        ann = ast.unparse(arg.annotation) if arg.annotation else ""
        d_str = ast.unparse(default_node) if default_node is not None else ""
        if "UploadFile" in ann or d_str.startswith("File("):
            upload_params.add(arg.arg)
    if not upload_params:
        return []
    hits: list[str] = []
    for node in _iter_direct_body_nodes(fn):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr != "read" or not isinstance(node.func.value, ast.Name):
            continue
        if node.func.value.id not in upload_params:
            continue
        unbounded = False
        if not node.args and not node.keywords:
            unbounded = True
        elif len(node.args) == 1 and isinstance(node.args[0], ast.Constant) and node.args[0].value in (None, -1):
            unbounded = True
        else:
            for kw in node.keywords:
                if kw.arg == "size" and isinstance(kw.value, ast.Constant) and kw.value.value in (None, -1):
                    unbounded = True
        if unbounded:
            hits.append(
                f"[UNBOUNDED_UPLOAD_READ] {rel}:L{node.lineno} `{node.func.value.id}.read()` reads entire UploadFile into memory without size cap; use chunked bounded read (`_read_bounded_upload`) and return HTTP 413"
            )
    return hits


def _find_sync_io_in_async(fn: ast.AsyncFunctionDef, rel: str) -> list[str]:
    """Flag blocking ZipFile/tarfile/read_bytes/subprocess.run/time.sleep directly inside async def (ignoring nested sync helpers offloaded to asyncio.to_thread)."""
    hits: list[str] = []
    for node in _iter_direct_body_nodes(fn):
        if not isinstance(node, ast.Call):
            continue
        fn_s = ast.unparse(node.func)
        tail = fn_s.rsplit(".", 1)[-1]
        is_blocking = (
            fn_s in ("zipfile.ZipFile", "ZipFile", "tarfile.open", "subprocess.run", "time.sleep")
            or tail in ("read_bytes", "write_bytes")
        )
        if is_blocking:
            hits.append(
                f"[SYNC_IO_IN_ASYNC] {rel}:L{node.lineno} async `{fn.name}` executes blocking `{fn_s}(...)` on event loop; offload via `asyncio.to_thread(...)`"
            )
    return hits


def _expr_uses_any_name(node: ast.AST, names: set[str]) -> bool:
    return any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in names for n in ast.walk(node))


def _find_unused_filter_params(fn: ast.FunctionDef | ast.AsyncFunctionDef, rel: str) -> list[str]:
    """Flag DB query functions that accept filter params (`plant`, `warehouse_type`, `tenant_id`, etc.) yet only echo them in dicts/logs or never use them in query logic."""
    if not fn.name.startswith(QUERY_FN_PREFIXES):
        return []
    all_args = [a.arg for a in fn.args.args + fn.args.kwonlyargs]
    has_db = any(a in ("db", "session") or a.endswith("_db") for a in all_args)
    if not has_db:
        return []
    candidate_params = [a for a in all_args if a in FILTER_SCOPE_PARAMS]
    if not candidate_params:
        return []

    alias_map: dict[str, set[str]] = {p: {p} for p in candidate_params}

    def _collect_aliases(node: ast.AST) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Dict)):
            return
        if isinstance(node, ast.Assign) and not isinstance(node.value, ast.Dict):
            for p in candidate_params:
                if _expr_uses_any_name(node.value, alias_map[p]):
                    for t in node.targets:
                        if isinstance(t, ast.Name):
                            alias_map[p].add(t.id)
            return
        if isinstance(node, ast.AnnAssign) and node.value is not None and not isinstance(node.value, ast.Dict):
            for p in candidate_params:
                if _expr_uses_any_name(node.value, alias_map[p]):
                    if isinstance(node.target, ast.Name):
                        alias_map[p].add(node.target.id)
            return
        for ch in ast.iter_child_nodes(node):
            _collect_aliases(ch)

    for st in fn.body:
        _collect_aliases(st)

    hits: list[str] = []
    for p in candidate_params:
        aliases = alias_map[p]
        used_in_logic = False
        for st in fn.body:
            for n in ast.walk(st):
                if isinstance(n, (ast.If, ast.IfExp)) and _expr_uses_any_name(n.test, aliases):
                    used_in_logic = True
                    break
                if isinstance(n, ast.Compare) and _expr_uses_any_name(n, aliases):
                    used_in_logic = True
                    break
                if isinstance(n, ast.Call):
                    fn_s = ast.unparse(n.func)
                    if fn_s.startswith(("logger.", "logging.", "log.")) or fn_s.endswith((".strip", ".lower", ".upper")):
                        continue
                    if any(_expr_uses_any_name(a, aliases) for a in n.args) or any(_expr_uses_any_name(kw.value, aliases) for kw in n.keywords):
                        used_in_logic = True
                        break
            if used_in_logic:
                break
        if not used_in_logic:
            hits.append(
                f"[UNUSED_FILTER_PARAM] {rel}:L{fn.lineno} `{fn.name}` accepts filter param `{p}` but never applies it in query logic"
            )
    return hits


_RE_BYTES_METHODS = frozenset({"compile", "search", "match", "fullmatch", "findall", "finditer", "sub", "subn", "split"})
_SCENE_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
_GATE_DELEGATE_RE = re.compile(r"^(?:check_|assert_|has_).+|.+(?:_complete|_ok|_blockers|_allowed)$")
_AI_TOOL_IGNORED_PARAMS = frozenset({"self", "cls", "db", "session", "user_id", "current_user", "actor_id", "ctx", "context"})
_EVAL_GATE_WARN_MARKERS = ("warn", "不阻断", "只做提示", "只读提示", "advisory", "informational")


def _find_bytes_regex_errors(tree: ast.Module, rel: str) -> list[str]:
    """Flag bytes regex literals (e.g. `rb'\u4e00'`) that raise `re.error` at runtime on Python 3.12+."""
    hits: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn_s = ast.unparse(node.func)
        if not (fn_s.startswith("re.") and fn_s.split(".", 1)[1] in _RE_BYTES_METHODS):
            continue
        pat_node = node.args[0] if node.args else None
        if pat_node is None:
            for kw in node.keywords:
                if kw.arg == "pattern":
                    pat_node = kw.value
                    break
        if isinstance(pat_node, ast.Constant) and isinstance(pat_node.value, bytes):
            try:
                re.compile(pat_node.value)
            except re.error as exc:
                hits.append(
                    f"[BYTES_REGEX_UNICODE_ESCAPE] {rel}:L{node.lineno} bytes regex in `{fn_s}(...)` fails `re.compile()` ({exc}); decode UTF-16LE/UTF-8 or use valid byte escapes"
                )
    return hits


def _find_pg_is_not_literals(tree: ast.Module, rel: str) -> list[str]:
    """Flag SQLAlchemy `.is_not(<non-None/non-bool literal>)` which compiles to illegal PostgreSQL `IS NOT $1`."""
    hits: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if node.func.attr != "is_not" or len(node.args) != 1 or node.keywords:
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and arg.value is not None and not isinstance(arg.value, bool):
            hits.append(
                f"[PG_IS_NOT_LITERAL] {rel}:L{node.lineno} `.is_not({arg.value!r})` compiles to illegal PostgreSQL `IS NOT $1`; use `.is_distinct_from({arg.value!r})`"
            )
    return hits


def _find_unsafe_model_file_reads(func_nodes: list[ast.AST], rel: str) -> list[str]:
    """Flag non-document backend functions reading `.file_path` directly from disk without `.is_relative_to(...)` root guard."""
    if rel.startswith(("backend/app/services/document/", "backend/app/modules/document/", "backend/app/routers/document/")):
        return []
    hits: list[str] = []
    for fn in func_nodes:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        has_file_path_access = False
        has_direct_disk_read = False
        for n in ast.walk(fn):
            if isinstance(n, ast.Attribute) and n.attr == "file_path":
                has_file_path_access = True
            elif isinstance(n, ast.Call):
                fn_s = ast.unparse(n.func)
                tail = fn_s.rsplit(".", 1)[-1]
                if fn_s == "getattr" and len(n.args) >= 2 and isinstance(n.args[1], ast.Constant) and n.args[1].value == "file_path":
                    has_file_path_access = True
                if tail in ("read_bytes", "read_text") or fn_s in ("open", "builtins.open", "io.open"):
                    has_direct_disk_read = True
        if has_file_path_access and has_direct_disk_read and ".is_relative_to(" not in ast.unparse(fn):
            hits.append(
                f"[UNSAFE_MODEL_FILE_READ] {rel}:L{fn.lineno} `{fn.name}` reads `.file_path` directly from disk without `Path.resolve().is_relative_to(...)` root guard; use `DocumentModuleAPI` or validate `upload_roots` + size cap"
            )
    return hits


def _dict_get_ast(d: ast.Dict, key: str) -> ast.AST | None:
    for k, v in zip(d.keys, d.values):
        if isinstance(k, ast.Constant) and k.value == key:
            return v
    return None


def _find_ai_tool_schema_param_drift(tree: ast.Module, rel: str) -> list[str]:
    """Flag drift between `ToolRegistry.register` JSON schema properties and the handler function parameters."""
    fn_map: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {
        n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    hits: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn_s = ast.unparse(node.func)
        if not (fn_s == "ToolRegistry.register" or fn_s.endswith(".ToolRegistry.register") or fn_s == "registry.register"):
            continue
        schema_node: ast.AST | None = None
        handler_node: ast.AST | None = None
        for kw in node.keywords:
            if kw.arg in ("parameters", "schema", "input_schema"):
                schema_node = kw.value
            elif kw.arg in ("handler", "func", "callback"):
                handler_node = kw.value
        for arg in node.args:
            if schema_node is None and isinstance(arg, ast.Dict):
                schema_node = arg
            elif handler_node is None and isinstance(arg, ast.Name) and arg.id in fn_map:
                handler_node = arg
        if not isinstance(schema_node, ast.Dict) or not isinstance(handler_node, ast.Name):
            continue
        handler_fn = fn_map.get(handler_node.id)
        if handler_fn is None or handler_fn.args.kwarg is not None:
            continue
        props_node = _dict_get_ast(schema_node, "properties")
        if props_node is None:
            params_sub = _dict_get_ast(schema_node, "parameters")
            if isinstance(params_sub, ast.Dict):
                props_node = _dict_get_ast(params_sub, "properties")
        if not isinstance(props_node, ast.Dict):
            continue
        schema_keys = {k.value for k in props_node.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        handler_params = {
            a.arg
            for a in list(handler_fn.args.posonlyargs) + list(handler_fn.args.args) + list(handler_fn.args.kwonlyargs)
        } - _AI_TOOL_IGNORED_PARAMS
        missing_in_schema = sorted(handler_params - schema_keys)
        missing_in_handler = sorted(schema_keys - handler_params)
        if missing_in_schema or missing_in_handler:
            hits.append(
                f"[AI_TOOL_SCHEMA_PARAM_DRIFT] {rel}:L{node.lineno} ToolRegistry handler `{handler_node.id}` drifts from schema properties (missing_in_schema={missing_in_schema}, missing_in_handler={missing_in_handler})"
            )
    return hits


def _extract_evaluate_only_gates(tree: ast.Module) -> list[list[object]]:
    """Extract non-warning `_check_*` helpers from `*_gates.py` files that define `evaluate_gates`."""
    fns = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if not any(f.name == "evaluate_gates" for f in fns):
        return []
    candidates: list[list[object]] = []
    for fn in fns:
        if not fn.name.startswith("_check_"):
            continue
        doc = (ast.get_docstring(fn) or "").lower()
        if any(m in doc for m in _EVAL_GATE_WARN_MARKERS):
            continue
        delegated: set[str] = set()
        for n in ast.walk(fn):
            if isinstance(n, ast.Call):
                tail = ast.unparse(n.func).rsplit(".", 1)[-1]
                if tail != fn.name and _GATE_DELEGATE_RE.match(tail):
                    delegated.add(tail)
        candidates.append([fn.lineno, fn.name, sorted(delegated)])
    return candidates


def _extract_template_scenes(tree: ast.Module) -> list[list[object]]:
    """Extract `(lineno, scene_key)` arguments passed to `render_by_scene(...)`."""
    var_scenes: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            vals: list[str] = []
            for sub in ast.walk(node.value):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and _SCENE_KEY_RE.match(sub.value):
                    vals.append(sub.value)
            if vals:
                var_scenes.setdefault(node.targets[0].id, set()).update(vals)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            vals = [
                sub.value
                for sub in ast.walk(node.value)
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and _SCENE_KEY_RE.match(sub.value)
            ]
            if vals:
                var_scenes.setdefault(node.target.id, set()).update(vals)

    found: list[list[object]] = []
    seen: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn_s = ast.unparse(node.func)
        if not (fn_s == "render_by_scene" or fn_s.endswith(".render_by_scene")):
            continue
        scene_nodes: list[ast.AST] = list(node.args)
        for kw in node.keywords:
            if kw.arg in ("scene_key", "scene", "scene_code"):
                scene_nodes.append(kw.value)
        for sn in scene_nodes:
            if isinstance(sn, ast.Constant) and isinstance(sn.value, str) and _SCENE_KEY_RE.match(sn.value):
                key = (node.lineno, sn.value)
                if key not in seen:
                    seen.add(key)
                    found.append([node.lineno, sn.value])
            elif isinstance(sn, ast.Name) and sn.id in var_scenes:
                for sval in sorted(var_scenes[sn.id]):
                    key = (node.lineno, sval)
                    if key not in seen:
                        seen.add(key)
                        found.append([node.lineno, sval])
    return found


def _find_decimal_non_finite(func_nodes: list[ast.AST], rel: str) -> list[str]:
    """Flag `Decimal(<dynamic>)` inside `import`/`parse` functions lacking `.is_finite()` guard."""
    hits: list[str] = []
    for fn in func_nodes:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        lname = fn.name.lower()
        if "import" not in lname and "parse" not in lname:
            continue
        if ".is_finite(" in ast.unparse(fn):
            continue
        for node in _iter_direct_body_nodes(fn):
            if not isinstance(node, ast.Call):
                continue
            fn_s = ast.unparse(node.func)
            if (fn_s == "Decimal" or fn_s.endswith(".Decimal")) and node.args and not isinstance(node.args[0], ast.Constant):
                hits.append(
                    f"[DECIMAL_NON_FINITE] {rel}:L{node.lineno} `{fn.name}` constructs `Decimal(...)` from dynamic input without `.is_finite()` check (NaN/Infinity risk)"
                )
                break
    return hits


def check_alembic_single_head(repo: pathlib.Path, touched: list[str]) -> list[str]:
    """Pure-Python <30ms Alembic single-head, revision-length, and untracked-parent check."""
    touched_migs = [f for f in touched if f.startswith("backend/alembic/versions/") and f.endswith(".py")]
    if not touched_migs:
        return []
    mig_dir = repo / "backend/alembic/versions"
    if not mig_dir.is_dir():
        return []
    issues: list[str] = []
    revs: set[str] = set()
    parents: set[str] = set()
    rev_to_rel: dict[str, str] = {}
    rel_to_meta: dict[str, tuple[str, list[str]]] = {}
    for mf in mig_dir.glob("*.py"):
        rel = str(mf.relative_to(repo))
        txt = mf.read_text("utf-8", errors="replace")
        rm = re.search(r'^revision(?:\s*:\s*[^=]+)?\s*=\s*["\']([^"\']+)["\']', txt, re.M)
        if not rm:
            continue
        rev = rm.group(1)
        revs.add(rev)
        rev_to_rel[rev] = rel
        down_list: list[str] = []
        try:
            tree = ast.parse(txt)
            for node in tree.body:
                tname, vnode = None, None
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                    tname, vnode = node.targets[0].id, node.value
                elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                    tname, vnode = node.target.id, node.value
                if tname == "down_revision" and vnode is not None:
                    if isinstance(vnode, ast.Constant) and isinstance(vnode.value, str):
                        parents.add(vnode.value); down_list.append(vnode.value)
                    elif isinstance(vnode, (ast.Tuple, ast.List, ast.Set)):
                        for elt in vnode.elts:
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                parents.add(elt.value); down_list.append(elt.value)
        except SyntaxError:
            dm = re.search(r'^down_revision(?:\s*:\s*[^=]+)?\s*=\s*(.+)$', txt, re.M)
            if dm:
                for p in re.findall(r'["\']([^"\']+)["\']', dm.group(1)):
                    parents.add(p); down_list.append(p)
        rel_to_meta[rel] = (rev, down_list)

    untracked_revs: set[str] = set()
    if (repo / ".git").exists():
        r = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard", "backend/alembic/versions/"],
            cwd=repo, capture_output=True, text=True, check=False,
        )
        if r.returncode == 0:
            untracked_paths = {ln.strip() for ln in r.stdout.splitlines() if ln.strip()}
            untracked_revs = {rev for rev, rpath in rev_to_rel.items() if rpath in untracked_paths}

    for trel in touched_migs:
        meta = rel_to_meta.get(trel)
        if not meta:
            continue
        rev, down_list = meta
        if len(rev) > 32:
            issues.append(
                f"[ALEMBIC_REVISION_TOO_LONG] {trel} revision `{rev}` is {len(rev)} chars (>32; overflows PostgreSQL alembic_version.version_num VARCHAR(32))"
            )
        for p in down_list:
            if p in untracked_revs:
                issues.append(
                    f"[ALEMBIC_UNTRACKED_PARENT] {trel} down_revision `{p}` points to untracked migration `{rev_to_rel[p]}` (breaks clean checkout/CI)"
                )

    heads = sorted(revs - parents)
    if len(heads) > 1:
        issues.append(f"[ALEMBIC_MULTI_HEAD] backend/alembic/versions/ has {len(heads)} heads (expected 1): {heads[:5]}")
    return issues


def _fast_grep_backend(repo: pathlib.Path, needle: str) -> list[tuple[str, str]]:
    """Fast literal search across `backend/app/` using `git grep` (<50ms) with pure-Python fallback."""
    if (repo / ".git").exists():
        r = subprocess.run(
            ["git", "grep", "-nF", "--", needle, "backend/app"],
            cwd=repo, capture_output=True, text=True, check=False,
        )
        if r.returncode in (0, 1):
            hits: list[tuple[str, str]] = []
            for ln in r.stdout.splitlines():
                parts = ln.split(":", 2)
                if len(parts) == 3:
                    hits.append((parts[0], parts[2]))
            return hits
    backend_app_dir = repo / "backend/app"
    hits = []
    if backend_app_dir.is_dir():
        for bp in backend_app_dir.rglob("*.py"):
            btxt = bp.read_text("utf-8", errors="replace")
            if needle not in btxt:
                continue
            brel = str(bp.relative_to(repo))
            for bln in btxt.splitlines():
                if needle in bln:
                    hits.append((brel, bln))
    return hits




def _find_sqlite_partial_index_missing_where(tree: ast.AST, rel: str) -> list[str]:
    """Flag SQLAlchemy unique Index(..., postgresql_where=...) lacking sqlite_where=... in ORM models."""
    findings: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn_name = ast.unparse(node.func).rsplit(".", 1)[-1]
        if fn_name != "Index":
            continue
        kw_map = {kw.arg: kw.value for kw in node.keywords if kw.arg}
        is_unique = isinstance(kw_map.get("unique"), ast.Constant) and kw_map["unique"].value is True
        if is_unique and "postgresql_where" in kw_map and "sqlite_where" not in kw_map:
            idx_name = (
                node.args[0].value
                if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)
                else "Index"
            )
            findings.append(
                f"[SQLITE_PARTIAL_INDEX_MISSING_WHERE] {rel}:L{node.lineno} unique `Index({idx_name!r})` defines `postgresql_where` without `sqlite_where`; SQLite test DDL drops WHERE and enforces unconditional UNIQUE"
            )
    return findings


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
    if is_ai_tool:
        issues.extend(_find_ai_tool_schema_param_drift(tree, rel))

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
