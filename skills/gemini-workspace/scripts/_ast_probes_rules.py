"""_ast_probes_rules.py — Single-file Python AST, security, and Alembic probe helpers for `_ast_probes.py`."""
from __future__ import annotations

import ast
import builtins
import pathlib
import re
import subprocess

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
    "[AI_TOOL_MISSING_METADATA]",
    "[FAKE_SOLVER_BACKEND_CLAIM]",
    "[EVALUATE_ONLY_GATE]",
    "[ALEMBIC_UNTRACKED_PARENT]",
    "[ALEMBIC_REVISION_TOO_LONG]",
    "[UNAWAITED_COROUTINE]",
    "[DATACLASS_MISSING_ATTR]",
    "[WORKSTATION_AGENT_MIRROR_DESYNC]",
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


def _find_ai_tool_missing_metadata(tree: ast.Module, rel: str) -> list[str]:
    """Flag ToolRegistry.register calls that omit `category` or `risk_tier` when sibling registrations in the same file set them."""
    reg_calls: list[tuple[int, str, set[str]]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn_s = ast.unparse(node.func)
        if not (fn_s == "ToolRegistry.register" or fn_s.endswith(".ToolRegistry.register") or fn_s == "registry.register"):
            continue
        kw_names = {kw.arg for kw in node.keywords if kw.arg}
        tool_name = ""
        if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
            tool_name = node.args[0].value
        else:
            for kw in node.keywords:
                if kw.arg == "name" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    tool_name = kw.value.value
                    break
        reg_calls.append((node.lineno, tool_name or "<unnamed>", kw_names))
    if not reg_calls:
        return []
    file_uses_category = any("category" in kws for _, _, kws in reg_calls)
    file_uses_risk_tier = any("risk_tier" in kws for _, _, kws in reg_calls)
    hits: list[str] = []
    for lineno, tname, kws in reg_calls:
        missing: list[str] = []
        if file_uses_category and "category" not in kws:
            missing.append("category")
        if file_uses_risk_tier and "risk_tier" not in kws:
            missing.append("risk_tier")
        if missing:
            hits.append(
                f"[AI_TOOL_MISSING_METADATA] {rel}:L{lineno} tool `{tname}` omits {', '.join(missing)} while sibling registrations in the same file declare them"
            )
    return hits


_EXTERNAL_SOLVER_CLAIMS: dict[str, tuple[str, ...]] = {
    "z3_smt": ("z3",),
    "cvc5_smt": ("cvc5",),
    "cbmc_smt": ("cbmc",),
}


def _find_fake_solver_backend_claim(tree: ast.Module, rel: str) -> list[str]:
    """Flag modules that claim an external solver backend (e.g. `z3_smt`) via `find_spec` without ever importing that solver."""
    imported_roots: set[str] = set()
    has_find_spec = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imported_roots.add(a.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported_roots.add(node.module.split(".", 1)[0])
        elif isinstance(node, ast.Call) and ast.unparse(node.func).endswith("find_spec"):
            has_find_spec = True
    if not has_find_spec:
        return []
    hits: list[str] = []
    seen: set[tuple[int, str]] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in _EXTERNAL_SOLVER_CLAIMS:
            req_mods = _EXTERNAL_SOLVER_CLAIMS[node.value]
            if not any(m in imported_roots for m in req_mods):
                key = (node.lineno, node.value)
                if key not in seen:
                    seen.add(key)
                    hits.append(
                        f"[FAKE_SOLVER_BACKEND_CLAIM] {rel}:L{node.lineno} claims solver backend `{node.value}` via `find_spec` without importing `{req_mods[0]}` to execute it"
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
        untracked_heads = [h for h in heads if h in untracked_revs]
        extra = f" (untracked_local={untracked_heads[:5]})" if untracked_heads else ""
        issues.append(f"[ALEMBIC_MULTI_HEAD] backend/alembic/versions/ has {len(heads)} heads (expected 1): {heads[:5]}{extra}")
    return issues


