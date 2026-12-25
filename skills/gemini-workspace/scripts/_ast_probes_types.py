"""_ast_probes_types.py — Coroutine, closed-schema dataclass/Pydantic, and partial-index AST probes."""
from __future__ import annotations

import ast
import pathlib
import re
import subprocess
import sys

if str(pathlib.Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _ast_probes_rules import _iter_direct_body_nodes  # noqa: E402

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


_SAFE_SCHEMA_BASES = frozenset({"object", "BaseModel", "NamedTuple"})
_PYDANTIC_BUILTIN_ATTRS = frozenset({
    "model_dump", "model_dump_json", "model_validate", "model_copy", "model_fields",
    "model_json_schema", "dict", "json", "copy", "schema",
})
_NAMEDTUPLE_BUILTIN_ATTRS = frozenset({"count", "index"})


def _resolve_local_import_file(fp: pathlib.Path, node: ast.ImportFrom) -> pathlib.Path | None:
    """Resolve relative or same-package ImportFrom to a local .py file (pure filesystem, no sys.path)."""
    if node.level > 0:
        base = fp.parent
        for _ in range(node.level - 1):
            base = base.parent
        mod_parts = node.module.split(".") if node.module else []
        cand = base.joinpath(*mod_parts)
        if cand.with_suffix(".py").is_file():
            return cand.with_suffix(".py")
        if (cand / "__init__.py").is_file():
            return cand / "__init__.py"
        return None
    if not node.module:
        return None
    mod_parts = node.module.split(".")
    top_pkg = mod_parts[0]
    cur = fp.parent
    for _ in range(5):
        if (cur / top_pkg).is_dir():
            cand = cur.joinpath(*mod_parts)
            if cand.with_suffix(".py").is_file():
                return cand.with_suffix(".py")
            if (cand / "__init__.py").is_file():
                return cand / "__init__.py"
            break
        if cur.parent == cur:
            break
        cur = cur.parent
    return None


def _find_unawaited_coroutines(tree: ast.Module, rel: str, fp: pathlib.Path) -> list[str]:
    """Flag bare expression calls to known `async def` functions/methods without `await` or `asyncio.run(...)`."""
    mod_async_fns: set[str] = {
        n.name for n in tree.body if isinstance(n, ast.AsyncFunctionDef)
    }
    cls_async_methods: dict[str, set[str]] = {}
    for n in tree.body:
        if isinstance(n, ast.ClassDef):
            am = {m.name for m in n.body if isinstance(m, ast.AsyncFunctionDef)}
            if am:
                cls_async_methods[n.name] = am

    parsed_cache: dict[pathlib.Path, ast.Module | None] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            target_fp = _resolve_local_import_file(fp, n)
            if target_fp is None or target_fp.resolve() == fp.resolve():
                continue
            if target_fp not in parsed_cache:
                try:
                    parsed_cache[target_fp] = ast.parse(target_fp.read_text("utf-8", errors="replace"))
                except (OSError, SyntaxError):
                    parsed_cache[target_fp] = None
            t_tree = parsed_cache[target_fp]
            if t_tree is None:
                continue
            t_async = {tn.name for tn in t_tree.body if isinstance(tn, ast.AsyncFunctionDef)}
            t_cls_async: dict[str, set[str]] = {}
            for tn in t_tree.body:
                if isinstance(tn, ast.ClassDef):
                    am = {m.name for m in tn.body if isinstance(m, ast.AsyncFunctionDef)}
                    if am:
                        t_cls_async[tn.name] = am
            for alias in n.names:
                local_name = alias.asname or alias.name
                if alias.name in t_async:
                    mod_async_fns.add(local_name)
                if alias.name in t_cls_async:
                    cls_async_methods[local_name] = t_cls_async[alias.name]

    if not mod_async_fns and not cls_async_methods:
        return []

    issues: list[str] = []

    def _check_stmts(stmts: list[ast.stmt], enclosing_cls: str | None, var_cls: dict[str, str] | None = None) -> None:
        local_vars = dict(var_cls or {})
        for st in stmts:
            if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
                if isinstance(st.value, ast.Call) and isinstance(st.value.func, ast.Name) and st.value.func.id in cls_async_methods:
                    local_vars[st.targets[0].id] = st.value.func.id
                else:
                    local_vars.pop(st.targets[0].id, None)
            elif isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name):
                if isinstance(st.value, ast.Call) and isinstance(st.value.func, ast.Name) and st.value.func.id in cls_async_methods:
                    local_vars[st.target.id] = st.value.func.id
                else:
                    local_vars.pop(st.target.id, None)
            elif isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
                call = st.value
                if isinstance(call.func, ast.Name) and call.func.id in mod_async_fns:
                    issues.append(
                        f"[UNAWAITED_COROUTINE] {rel}:L{call.lineno} async function `{call.func.id}(...)` called as bare statement without `await` or `asyncio.run(...)`"
                    )
                elif isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
                    recv = call.func.value.id
                    if enclosing_cls and recv == "self" and call.func.attr in cls_async_methods.get(enclosing_cls, set()):
                        issues.append(
                            f"[UNAWAITED_COROUTINE] {rel}:L{call.lineno} async method `self.{call.func.attr}(...)` called as bare statement without `await`"
                        )
                    elif recv in local_vars and call.func.attr in cls_async_methods.get(local_vars[recv], set()):
                        issues.append(
                            f"[UNAWAITED_COROUTINE] {rel}:L{call.lineno} async method `{recv}.{call.func.attr}(...)` on `{local_vars[recv]}` called as bare statement without `await` or `asyncio.run(...)`"
                        )
            if isinstance(st, ast.ClassDef):
                _check_stmts(st.body, st.name, {})
            elif isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                _check_stmts(st.body, enclosing_cls, {})
            else:
                for field in ("body", "orelse", "finalbody"):
                    sub = getattr(st, field, None)
                    if isinstance(sub, list):
                        _check_stmts(sub, enclosing_cls, local_vars)
                handlers = getattr(st, "handlers", None)
                if isinstance(handlers, list):
                    for h in handlers:
                        _check_stmts(h.body, enclosing_cls, local_vars)

    _check_stmts(tree.body, None, {})
    return issues


def _extract_closed_class_schemas(tree: ast.Module) -> tuple[dict[str, set[str]], dict[str, str]]:
    """Extract attribute sets for closed @dataclass/NamedTuple/BaseModel classes and top-level fn return types."""
    schemas: dict[str, set[str]] = {}
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        decos = {ast.unparse(d).split("(", 1)[0].rsplit(".", 1)[-1] for d in node.decorator_list}
        base_names = {ast.unparse(b).rsplit(".", 1)[-1] for b in node.bases}
        is_dataclass = "dataclass" in decos
        is_pydantic = "BaseModel" in base_names
        is_namedtuple = "NamedTuple" in base_names
        if not (is_dataclass or is_pydantic or is_namedtuple):
            continue
        if base_names - _SAFE_SCHEMA_BASES:
            continue
        attrs: set[str] = set()
        has_dynamic = False
        for item in node.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                attrs.add(item.target.id)
            elif isinstance(item, ast.Assign):
                for t in item.targets:
                    if isinstance(t, ast.Name):
                        attrs.add(t.id)
                if "extra" in ast.unparse(item) and "allow" in ast.unparse(item):
                    has_dynamic = True
            elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if item.name in ("__getattr__", "__getattribute__"):
                    has_dynamic = True
                attrs.add(item.name)
            elif isinstance(item, ast.ClassDef) and item.name == "Config":
                if "allow" in ast.unparse(item):
                    has_dynamic = True
        if has_dynamic:
            continue
        if is_pydantic:
            attrs |= _PYDANTIC_BUILTIN_ATTRS
        if is_namedtuple:
            attrs |= _NAMEDTUPLE_BUILTIN_ATTRS
        schemas[node.name] = attrs

    ret_types: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns is not None:
            rname = ast.unparse(node.returns).strip("'\"").rsplit(".", 1)[-1]
            if rname in schemas:
                ret_types[node.name] = rname
    return schemas, ret_types


def _find_dataclass_missing_attrs(tree: ast.Module, rel: str, fp: pathlib.Path) -> list[str]:
    """Flag attribute access on typed @dataclass/NamedTuple/BaseModel variables when attribute is absent."""
    schemas, fn_ret_types = _extract_closed_class_schemas(tree)
    parsed_cache: dict[pathlib.Path, tuple[dict[str, set[str]], dict[str, str]] | None] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        target_fp = _resolve_local_import_file(fp, node)
        if target_fp is None or target_fp.resolve() == fp.resolve():
            continue
        if target_fp not in parsed_cache:
            try:
                t_tree = ast.parse(target_fp.read_text("utf-8", errors="replace"))
                parsed_cache[target_fp] = _extract_closed_class_schemas(t_tree)
            except (OSError, SyntaxError):
                parsed_cache[target_fp] = None
        ext = parsed_cache[target_fp]
        if not ext:
            continue
        ext_schemas, ext_rets = ext
        for alias in node.names:
            local = alias.asname or alias.name
            if alias.name in ext_schemas:
                schemas[local] = ext_schemas[alias.name]
            if alias.name in ext_rets:
                ret_cls = ext_rets[alias.name]
                if ret_cls in ext_schemas:
                    schemas.setdefault(ret_cls, ext_schemas[ret_cls])
                    fn_ret_types[local] = ret_cls

    if not schemas:
        return []

    def _resolve_call_type(val: ast.AST | None) -> str | None:
        if isinstance(val, ast.Await):
            val = val.value
        if not isinstance(val, ast.Call):
            return None
        if isinstance(val.func, ast.Name):
            if val.func.id in schemas:
                return val.func.id
            return fn_ret_types.get(val.func.id)
        if isinstance(val.func, ast.Attribute):
            return fn_ret_types.get(val.func.attr)
        return None

    def _ann_type(ann: ast.AST | None) -> str | None:
        if ann is None:
            return None
        raw = ast.unparse(ann).strip("'\"")
        if "|" in raw or "[" in raw:
            return None
        name = raw.rsplit(".", 1)[-1]
        return name if name in schemas else None

    issues: list[str] = []
    seen_hits: set[tuple[int, str, str]] = set()
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        var_types: dict[str, str] = {}
        for a in list(fn.args.posonlyargs) + list(fn.args.args) + list(fn.args.kwonlyargs):
            t = _ann_type(a.annotation)
            if t:
                var_types[a.arg] = t
        body_nodes = _iter_direct_body_nodes(fn)
        for n in body_nodes:
            if isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                t = _ann_type(n.annotation) or _resolve_call_type(n.value)
                if t:
                    var_types[n.target.id] = t
                else:
                    var_types.pop(n.target.id, None)
            elif isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                t = _resolve_call_type(n.value)
                if t:
                    var_types[n.targets[0].id] = t
                else:
                    var_types.pop(n.targets[0].id, None)
        if not var_types:
            continue
        for n in body_nodes:
            if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load) and isinstance(n.value, ast.Name):
                cls_name = var_types.get(n.value.id)
                if cls_name and not n.attr.startswith("_") and n.attr not in schemas[cls_name]:
                    key = (n.lineno, n.value.id, n.attr)
                    if key not in seen_hits:
                        seen_hits.add(key)
                        issues.append(
                            f"[DATACLASS_MISSING_ATTR] {rel}:L{n.lineno} accesses `{n.value.id}.{n.attr}` not defined on `{cls_name}`"
                        )
    return issues


