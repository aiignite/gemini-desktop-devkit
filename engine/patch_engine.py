#!/usr/bin/env python3
"""
patch_engine.py — Zero-line-number atomic multi-file patcher & AST symbol editor.

Supports 3 edit modes per file specification:
  1) Full write: {"path": "rel/path.py", "content": "..."}
  2) Anchor / literal hunks:
     {"path": "...", "hunks": [
       {"start_anchor": "...", "end_anchor": "...", "new": "..."},
       {"insert_after": "...", "new": "..."},
       {"old": "...", "new": "...", "replace_all": false}
     ]}
  3) Symbol-level AST ops:
     {"path": "...", "ast_ops": [
       {"op": "replace_py_symbol", "symbol": "Class.method" | "func_name", "new": "..."},
       {"op": "append_py_class_member", "symbol": "ClassName", "new": "..."},
       {"op": "replace_ts_symbol", "symbol": "exportName", "new": "..."},
       {"op": "add_import", "new": "import ..."}
     ]}

All edits are staged in memory first (atomic pre-validation), syntax-checked for `.py`
files, and only written to disk when every edit passes (unless dry_run=True).
"""
from __future__ import annotations

import ast
import codecs
import hashlib
import json
import os
import pathlib
import re
import subprocess
import time
from typing import Any

try:
    import tomllib as _tomllib
except ImportError:  # pragma: no cover — Python < 3.11
    _tomllib = None  # type: ignore[assignment]


def normalize_rel_path(rel_path: str) -> str:
    """Normalize a repo-relative path by stripping leading `./` and `/` segments safely."""
    raw = str(rel_path).strip().replace("\\", "/")
    while raw.startswith("./"):
        raw = raw[2:]
    return raw.lstrip("/")


def _safe_resolve(repo: pathlib.Path, rel_path: str) -> pathlib.Path:
    raw = rel_path.strip().replace("\\", "/")
    if not raw or raw.startswith("/"):
        raise ValueError(f"Unsafe relative path: {rel_path!r}")
    while raw.startswith("./"):
        raw = raw[2:]
    if not raw or raw.startswith("/") or ".." in pathlib.PurePosixPath(raw).parts:
        raise ValueError(f"Unsafe relative path: {rel_path!r}")
    target = (repo / raw).resolve()
    repo_res = repo.resolve()
    if target != repo_res and repo_res not in target.parents:
        raise ValueError(f"Path escapes repository root: {rel_path!r}")
    return target


def _replace_unique_stripped_block(text: str, old: str, new: str) -> str | None:
    """Recover from minor indentation/trailing-space drift when a multi-line target is unique after stripping."""
    old_lines = [ln.strip() for ln in old.splitlines()]
    if not any(old_lines):
        return None
    src_lines = text.splitlines(keepends=True)
    n = len(old_lines)
    matches: list[int] = []
    for i in range(0, len(src_lines) - n + 1):
        if all(src_lines[i + j].strip() == old_lines[j] for j in range(n)):
            matches.append(i)
            if len(matches) > 1:
                return None
    if len(matches) != 1:
        return None
    pos = matches[0]
    trailing_nl = "\n" if (src_lines[pos + n - 1].endswith("\n") and not new.endswith("\n")) else ""
    return "".join(src_lines[:pos]) + new + trailing_nl + "".join(src_lines[pos + n :])


def _apply_hunk(text: str, hunk: dict[str, Any]) -> str:
    # Preserve original CRLF line endings while letting Cloud Linux LF hunks match cleanly
    uses_crlf = "\r\n" in text
    work = text.replace("\r\n", "\n") if uses_crlf else text

    def _finish(out: str) -> str:
        return out.replace("\n", "\r\n") if uses_crlf else out

    if "old" in hunk:
        old = str(hunk["old"]).replace("\r\n", "\n") if uses_crlf else str(hunk["old"])
        new = str(hunk.get("new", "")).replace("\r\n", "\n") if uses_crlf else str(hunk.get("new", ""))
        if not old:
            raise ValueError("Hunk 'old' must be non-empty")
        count = work.count(old)
        if count == 0:
            if not hunk.get("replace_all", False):
                recovered = _replace_unique_stripped_block(work, old, new)
                if recovered is not None:
                    return _finish(recovered)
            raise ValueError(f"Target literal not found: {old[:80]!r}")
        if count > 1 and not hunk.get("replace_all", False):
            raise ValueError(
                f"Target literal matched {count} times (set replace_all=true or add context): {old[:80]!r}"
            )
        return _finish(work.replace(old, new) if hunk.get("replace_all") else work.replace(old, new, 1))

    if "insert_after" in hunk:
        anchor = str(hunk["insert_after"]).replace("\r\n", "\n") if uses_crlf else str(hunk["insert_after"])
        new = str(hunk.get("new", "")).replace("\r\n", "\n") if uses_crlf else str(hunk.get("new", ""))
        idx = work.find(anchor)
        if idx == -1:
            raise ValueError(f"insert_after anchor not found: {anchor[:80]!r}")
        if work.count(anchor) > 1:
            raise ValueError(f"insert_after anchor is ambiguous: {anchor[:80]!r}")
        pos = idx + len(anchor)
        sep = "" if (not new or anchor.endswith("\n") or new.startswith("\n")) else "\n"
        return _finish(work[:pos] + sep + new + work[pos:])

    if "start_anchor" in hunk and "end_anchor" in hunk:
        sa = str(hunk["start_anchor"]).replace("\r\n", "\n") if uses_crlf else str(hunk["start_anchor"])
        ea = str(hunk["end_anchor"]).replace("\r\n", "\n") if uses_crlf else str(hunk["end_anchor"])
        new = str(hunk.get("new", "")).replace("\r\n", "\n") if uses_crlf else str(hunk.get("new", ""))
        s_idx = work.find(sa)
        if s_idx == -1:
            raise ValueError(f"start_anchor not found: {sa[:80]!r}")
        e_idx = work.find(ea, s_idx + len(sa))
        if e_idx == -1:
            raise ValueError(f"end_anchor not found after start_anchor: {ea[:80]!r}")
        end_pos = e_idx + len(ea)
        return _finish(work[:s_idx] + new + work[end_pos:])

    raise ValueError(f"Unsupported hunk keys: {sorted(hunk.keys())}")


def _find_py_node(tree: ast.Module, symbol: str) -> ast.AST | None:
    parts = [p for p in symbol.split(".") if p]
    if not parts:
        return None
    if len(parts) == 1:
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == parts[0]:
                return node
        return None
    cls_name, member_name = parts[0], parts[1]
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls_name:
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == member_name:
                    return item
    return None


def _node_start_line(node: ast.AST) -> int:
    decos = getattr(node, "decorator_list", None) or []
    if decos:
        return min(getattr(d, "lineno", node.lineno) for d in decos)  # type: ignore[attr-defined]
    return int(getattr(node, "lineno", 1))


def _find_ts_block(text: str, symbol: str) -> tuple[int, int] | None:
    pat = re.compile(
        rf"^(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function|class|interface|type|const|let)\s+{re.escape(symbol)}\b",
        re.MULTILINE,
    )
    m = pat.search(text)
    if not m:
        return None
    start = m.start()
    brace_pos = text.find("{", m.end())
    semi_pos = text.find(";", m.end())
    if brace_pos == -1 or (semi_pos != -1 and semi_pos < brace_pos):
        end = semi_pos + 1 if semi_pos != -1 else text.find("\n", m.end())
        return (start, len(text) if end == -1 else end)
    depth = 0
    in_str: str | None = None
    escaped = False
    for idx in range(brace_pos, len(text)):
        ch = text[idx]
        if in_str:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == in_str:
                in_str = None
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = idx + 1
                if end < len(text) and text[end] == ";":
                    end += 1
                return (start, end)
    return None


def resolve_symbol_line_range(text: str, suffix: str, symbol: str) -> tuple[int, int] | None:
    """Resolve 1-indexed `(start_line, end_line)` of a function/method/class by name (`fn` or `Cls.method`)."""
    sym = symbol.strip().lstrip("@")
    if not sym:
        return None
    if suffix == ".py":
        try:
            tree = ast.parse(text)
        except SyntaxError:
            tree = None
        if tree is not None:
            node = _find_py_node(tree, sym)
            if node is None and "." not in sym:
                for cls_node in tree.body:
                    if isinstance(cls_node, ast.ClassDef):
                        for item in cls_node.body:
                            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name == sym:
                                node = item
                                break
                    if node is not None:
                        break
            if node is None and "." not in sym:
                for sub in ast.walk(tree):
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and sub.name == sym:
                        node = sub
                        break
            if node is not None:
                s_ln = _node_start_line(node)
                e_ln = int(getattr(node, "end_lineno", getattr(node, "lineno", s_ln)))
                return (max(1, s_ln), max(s_ln, e_ln))

    span = _find_ts_block(text, sym)
    if span is None:
        short_sym = sym.rsplit(".", 1)[-1]
        pats = [
            rf"^[ \t]*(?:export\s+)?(?:public\s+|private\s+|internal\s+|fileprivate\s+)?(?:static\s+)?(?:async\s+)?(?:function|func|fn|class|struct|enum|interface|type|def)\s+{re.escape(short_sym)}\b",
            rf"^[ \t]*(?:async\s+)?{re.escape(short_sym)}\s*\([^;\n]*\)\s*(?::[^{{\n]+)?\{{",
        ]
        for p_str in pats:
            m = re.search(p_str, text, re.MULTILINE)
            if not m:
                continue
            b_pos = text.find("{", m.start())
            if b_pos == -1:
                s_ln = text.count("\n", 0, m.start()) + 1
                return (s_ln, min(len(text.splitlines()), s_ln + 40))
            depth = 0
            in_s: str | None = None
            esc = False
            for idx in range(b_pos, len(text)):
                ch = text[idx]
                if in_s:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == in_s:
                        in_s = None
                    continue
                if ch in ("'", '"', "`"):
                    in_s = ch
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        span = (m.start(), idx + 1)
                        break
            if span is not None:
                break
    if span is not None:
        s_ln = text.count("\n", 0, span[0]) + 1
        e_ln = text.count("\n", 0, span[1]) + 1
        return (max(1, s_ln), max(s_ln, e_ln))
    return None


def format_file_slice_specs(rel: str, raw_txt: str, suffix: str, rng_str: str) -> list[str]:
    """Format numeric line ranges ('10-90') or symbol selectors ('func_name' / 'Cls.method') for pack_slices."""
    lines = raw_txt.splitlines()
    blocks: list[str] = []
    for part in (x.strip() for x in rng_str.split(",") if x.strip()):
        if re.fullmatch(r"\d+(?:-\d+)?", part):
            if "-" in part:
                s_s, e_s = part.split("-", 1)
                s_i, e_i = max(1, int(s_s)), min(len(lines), int(e_s))
            else:
                s_i = e_i = max(1, min(len(lines), int(part)))
            body = "\n".join(f"{i}: {lines[i - 1]}" for i in range(s_i, e_i + 1))
            blocks.append(f"### {rel}:{s_i}-{e_i} (total {len(lines)})\n```\n{body}\n```")
            continue
        sym_span = resolve_symbol_line_range(raw_txt, suffix, part)
        if sym_span is not None:
            s_i, full_e = max(1, sym_span[0]), min(len(lines), sym_span[1])
            e_i = min(full_e, s_i + 219)
            cont = f", symbol `{part}` continues to L{full_e}" if full_e > e_i else f", symbol `{part}`"
            body = "\n".join(f"{i}: {lines[i - 1]}" for i in range(s_i, e_i + 1))
            blocks.append(f"### {rel}:{s_i}-{e_i} (total {len(lines)}{cont})\n```\n{body}\n```")
        else:
            needle = part.lstrip("@")
            hits = [f"{idx}: {ln}" for idx, ln in enumerate(lines, 1) if needle in ln][:12]
            blocks.append(f"### {rel}:{part} (symbol fallback, total {len(lines)})\n```\n" + ("\n".join(hits) if hits else "(symbol not found)") + "\n```")
    return blocks


def _apply_ast_op(text: str, op_spec: dict[str, Any], suffix: str) -> str:
    op = str(op_spec.get("op", "")).strip()
    new_code = str(op_spec.get("new", ""))

    if op == "add_import":
        imp_line = new_code.strip()
        if not imp_line:
            raise ValueError("add_import requires non-empty 'new'")
        if imp_line in text:
            return text
        lines = text.splitlines(keepends=True)
        insert_at = 0
        for i, ln in enumerate(lines):
            stripped = ln.strip()
            if stripped.startswith(("import ", "from ")):
                insert_at = i + 1
            elif insert_at == 0 and stripped.startswith(("#", '"""', "'''")):
                insert_at = i + 1
        lines.insert(insert_at, imp_line + "\n")
        return "".join(lines)

    if op in ("replace_py_symbol", "append_py_class_member"):
        if suffix != ".py":
            raise ValueError(f"{op} is only valid on .py files")
        symbol = str(op_spec.get("symbol", "")).strip()
        tree = ast.parse(text)
        node = _find_py_node(tree, symbol)
        if node is None:
            raise ValueError(f"Python symbol not found: {symbol!r}")
        lines = text.splitlines(keepends=True)
        start_ln = _node_start_line(node)
        end_ln = int(getattr(node, "end_lineno", start_ln))
        if op == "replace_py_symbol":
            replacement = new_code if new_code.endswith("\n") else new_code + "\n"
            return "".join(lines[: start_ln - 1]) + replacement + "".join(lines[end_ln:])
        if not isinstance(node, ast.ClassDef):
            raise ValueError(f"append_py_class_member target is not a class: {symbol!r}")
        snippet = new_code if new_code.endswith("\n") else new_code + "\n"
        if not snippet.startswith("\n"):
            snippet = "\n" + snippet
        return "".join(lines[:end_ln]) + snippet + "".join(lines[end_ln:])

    if op == "replace_ts_symbol":
        symbol = str(op_spec.get("symbol", "")).strip()
        span = _find_ts_block(text, symbol)
        if span is None:
            raise ValueError(f"TS/JS symbol not found: {symbol!r}")
        return text[: span[0]] + new_code + text[span[1] :]

    raise ValueError(f"Unsupported ast_op: {op!r}")


def _validate_file_syntax(rel: str, text: str) -> None:
    suf = pathlib.PurePosixPath(rel).suffix.lower()
    if suf == ".py":
        ast.parse(text, filename=rel)
    elif suf == ".json":
        json.loads(text)
    elif suf == ".toml" and _tomllib is not None:
        _tomllib.loads(text)


def apply_ast_or_hunk_specs(
    repo: pathlib.Path,
    edits: list[dict[str, Any]],
    *,
    dry_run: bool = False,
    best_effort: bool = False,
    allowed_files: list[str] | None = None,
    expected_sha256: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Validate and apply a batch of file edits inside `repo` (supports content/hunks/ast_ops/delete + SHA guard)."""
    staged: list[tuple[pathlib.Path, str, str | None, int, int]] = []
    errors: list[dict[str, str]] = []
    repo_res = repo.resolve()
    allowed_norm: list[str] | None = None
    if allowed_files is not None:
        allowed_norm = []
        for a in allowed_files:
            s = normalize_rel_path(a)
            if not s or ".." in pathlib.PurePosixPath(s).parts:
                continue
            ap = (repo_res / s).resolve()
            if ap == repo_res or repo_res in ap.parents:
                allowed_norm.append(ap.relative_to(repo_res).as_posix())
    norm_expected: dict[str, str] = {
        normalize_rel_path(k): str(v).strip().lower()
        for k, v in (expected_sha256 or {}).items()
        if str(k).strip() and str(v).strip()
    }

    for idx, spec in enumerate(edits):
        rel = str(spec.get("path", "")).strip()
        try:
            target = _safe_resolve(repo, rel)
            rel_norm = target.relative_to(repo_res).as_posix()
            if allowed_norm is not None and not any(
                rel_norm == e or (e == ".") or rel_norm.startswith(e.rstrip("/") + "/") for e in allowed_norm
            ):
                raise ValueError(f"[OUT_OF_OWNED_SCOPE] Edit touches `{rel}` (`{rel_norm}`) outside allowed_files {allowed_norm}")
            existed = target.is_file()
            before = target.read_bytes().decode("utf-8") if existed else ""

            if spec.get("delete") is True:
                if not existed:
                    raise FileNotFoundError(f"Cannot delete missing file: {rel}")
                staged.append((target, rel_norm, None, len(before.splitlines()), 0))
                continue

            after = before
            if "content" in spec:
                # Guard ONLY whole-file `content` overwrites against concurrent Mac edits (never block surgical hunks!)
                exp_hash = norm_expected.get(rel_norm)
                if existed and exp_hash:
                    cur_hash = hashlib.sha256(before.encode("utf-8")).hexdigest().lower()
                    if not cur_hash.startswith(exp_hash):
                        raise ValueError(
                            f"[STALE_BASE_CONFLICT] `{rel_norm}` changed locally (expected sha256 prefix `{exp_hash}`, "
                            f"current `{cur_hash[:12]}`). Use surgical `hunks` or re-slice before overwriting."
                        )
                after = str(spec["content"])
            else:
                if not existed:
                    raise FileNotFoundError(f"Cannot patch missing file without 'content': {rel}")
                for op_spec in spec.get("ast_ops") or []:
                    after = _apply_ast_op(after, op_spec, target.suffix.lower())
                for hunk in spec.get("hunks") or []:
                    after = _apply_hunk(after, hunk)

            _validate_file_syntax(rel_norm, after)
            old_lines = len(before.splitlines())
            new_lines = len(after.splitlines())
            staged.append((target, rel_norm, after, old_lines, new_lines))
        except Exception as exc:
            errors.append({"index": str(idx), "path": rel, "error": str(exc)})

    if errors and not best_effort:
        return {"ok": False, "dry_run": dry_run, "best_effort": False, "files": [], "errors": errors}

    summary: list[dict[str, Any]] = []
    for target, rel, after, old_lines, new_lines in staged:
        if not dry_run:
            if after is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(after.encode("utf-8"))
        summary.append(
            {
                "path": rel,
                "deleted": after is None,
                "old_lines": old_lines,
                "new_lines": new_lines,
                "delta": new_lines - old_lines,
            }
        )

    return {
        "ok": len(errors) == 0,
        "partial_ok": bool(summary and errors),
        "dry_run": dry_run,
        "best_effort": best_effort,
        "files": summary,
        "errors": errors,
    }


def unquote_git_path(raw: str) -> str:
    """Decode Git C-escaped quoted paths and strip `a/`/`b/` prefix."""
    s = raw.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        inner = s[1:-1]
        try:
            decoded_bytes, _ = codecs.escape_decode(inner.encode("ascii"))  # type: ignore[arg-type]
            s = decoded_bytes.decode("utf-8", errors="replace")
        except Exception:
            s = inner
    if s.startswith(("a/", "b/")):
        s = s[2:]
    return s


def extract_patch_paths(patch_text: str) -> tuple[list[str], list[str], list[str]]:
    """Extract (touched, created, deleted) file paths from a unified diff (including quoted UTF-8 paths)."""
    touched: list[str] = []
    created: list[str] = []
    deleted: list[str] = []
    seen_touched: set[str] = set()
    prev_minus_raw = ""
    for line in patch_text.splitlines():
        if line.startswith("--- "):
            prev_minus_raw = line[4:].split("\t", 1)[0].strip()
        elif line.startswith("+++ "):
            plus_raw = line[4:].split("\t", 1)[0].strip()
            if plus_raw == "/dev/null":
                if prev_minus_raw and prev_minus_raw != "/dev/null":
                    del_clean = unquote_git_path(prev_minus_raw)
                    if del_clean not in deleted:
                        deleted.append(del_clean)
                continue
            clean = unquote_git_path(plus_raw)
            if clean not in seen_touched:
                seen_touched.add(clean)
                touched.append(clean)
            if prev_minus_raw == "/dev/null" and clean not in created:
                created.append(clean)
            elif prev_minus_raw and prev_minus_raw != "/dev/null":
                minus_clean = unquote_git_path(prev_minus_raw)
                if minus_clean != clean and minus_clean not in deleted:
                    deleted.append(minus_clean)
    return touched, created, deleted


def path_in_allowed(rel: str, allowed_norm: list[str]) -> bool:
    rel_clean = normalize_rel_path(rel)
    for entry in allowed_norm:
        e = normalize_rel_path(entry)
        if not e:
            continue
        if rel_clean == e or e == "." or rel_clean.startswith(e.rstrip("/") + "/"):
            return True
    return False


def apply_unified_patch_batch(
    repo: pathlib.Path,
    patch_paths: list[str],
    *,
    resolve_path_fn: Any,
    dry_run: bool = False,
    validate_syntax: bool = True,
    allowed_files: list[str] | None = None,
    partial_ok: bool = False,
) -> dict[str, Any]:
    """Atomically apply unified `.patch` files; when `partial_ok=True`, isolate conflicts per patch for Partial Quorum."""
    t0 = time.monotonic()
    if partial_ok and len(patch_paths) > 1:
        applied_patches: list[str] = []
        failed_patches: list[dict[str, Any]] = []
        all_t: list[str] = []
        all_c: list[str] = []
        all_d: list[str] = []
        all_errs: list[str] = []
        for single in patch_paths:
            sub = apply_unified_patch_batch(
                repo,
                [single],
                resolve_path_fn=resolve_path_fn,
                dry_run=dry_run,
                validate_syntax=validate_syntax,
                allowed_files=allowed_files,
                partial_ok=False,
            )
            if sub["ok"]:
                applied_patches.append(single)
                all_t.extend(x for x in sub["touched_files"] if x not in all_t)
                all_c.extend(x for x in sub["created_files"] if x not in all_c)
                all_d.extend(x for x in sub["deleted_files"] if x not in all_d)
            else:
                failed_patches.append({"patch": single, "errors": sub["errors"]})
                all_errs.extend(sub["errors"])
        return {
            "ok": len(failed_patches) == 0,
            "partial_ok": bool(applied_patches and failed_patches),
            "dry_run": dry_run,
            "rolled_back": bool(failed_patches and not applied_patches),
            "applied_patches": applied_patches,
            "failed_patches": failed_patches,
            "touched_files": all_t,
            "created_files": all_c,
            "deleted_files": all_d,
            "errors": all_errs,
            "elapsed_sec": round(time.monotonic() - t0, 3),
        }

    repo_root = repo.resolve()
    resolved_patches: list[pathlib.Path] = []
    all_touched: list[str] = []
    all_created: list[str] = []
    all_deleted: list[str] = []
    errors: list[str] = []
    allowed_norm = [normalize_rel_path(a) for a in (allowed_files or []) if normalize_rel_path(a)]

    for raw_p in patch_paths:
        expanded_p, p_err = resolve_path_fn(raw_p, "patch_path")
        if p_err:
            errors.append(p_err)
            continue
        p = pathlib.Path(os.path.expandvars(raw_p)).expanduser()
        p = (repo_root / p).resolve() if not p.is_absolute() else (expanded_p or p.resolve())
        if not p.is_file():
            errors.append(f"Patch file not found: {raw_p}")
            continue
        txt = p.read_text("utf-8", errors="replace")
        touched, created, deleted = extract_patch_paths(txt)
        for rel in touched + deleted:
            if rel.startswith("/") or ".." in pathlib.PurePosixPath(rel).parts:
                errors.append(f"Unsafe path in patch `{p.name}`: {rel}")
            elif allowed_norm and not path_in_allowed(rel, allowed_norm):
                errors.append(f"[OUT_OF_OWNED_SCOPE] Patch `{p.name}` touches `{rel}` outside allowed_files {allowed_norm}")
        all_touched.extend(t for t in touched if t not in all_touched)
        all_created.extend(c for c in created if c not in all_created)
        all_deleted.extend(d for d in deleted if d not in all_deleted)
        resolved_patches.append(p)

    if errors or not resolved_patches:
        return {
            "ok": False,
            "dry_run": dry_run,
            "rolled_back": False,
            "touched_files": all_touched,
            "created_files": all_created,
            "deleted_files": all_deleted,
            "errors": errors or ["No patch files provided"],
            "elapsed_sec": round(time.monotonic() - t0, 3),
        }

    chk = subprocess.run(
        ["git", "apply", "--check", "--whitespace=nowarn", *[str(p) for p in resolved_patches]],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if chk.returncode != 0:
        return {
            "ok": False,
            "dry_run": dry_run,
            "rolled_back": False,
            "touched_files": all_touched,
            "created_files": all_created,
            "deleted_files": all_deleted,
            "errors": [f"git apply --check failed: {(chk.stderr or chk.stdout).strip()}"],
            "elapsed_sec": round(time.monotonic() - t0, 3),
        }

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "rolled_back": False,
            "touched_files": all_touched,
            "created_files": all_created,
            "deleted_files": all_deleted,
            "errors": [],
            "elapsed_sec": round(time.monotonic() - t0, 3),
        }

    backups: dict[str, bytes | None] = {
        rel: (repo_root / rel).read_bytes() if (repo_root / rel).is_file() else None
        for rel in dict.fromkeys(all_touched + all_deleted)
    }

    def _rollback() -> None:
        for rel, orig in backups.items():
            fp = repo_root / rel
            if orig is None:
                if fp.exists():
                    fp.unlink()
                parent = fp.parent
                while parent != repo_root and parent.is_dir():
                    try:
                        parent.rmdir()
                    except OSError:
                        break
                    parent = parent.parent
            else:
                fp.parent.mkdir(parents=True, exist_ok=True)
                fp.write_bytes(orig)

    app = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", *[str(p) for p in resolved_patches]],
        cwd=str(repo_root),
        capture_output=True,
        text=True,
        check=False,
    )
    if app.returncode != 0:
        _rollback()
        return {
            "ok": False,
            "dry_run": False,
            "rolled_back": True,
            "touched_files": all_touched,
            "created_files": all_created,
            "deleted_files": all_deleted,
            "errors": [f"git apply failed: {(app.stderr or app.stdout).strip()}"],
            "elapsed_sec": round(time.monotonic() - t0, 3),
        }

    if validate_syntax:
        for rel in all_touched:
            fp = repo_root / rel
            if not fp.is_file():
                continue
            try:
                _validate_file_syntax(rel, fp.read_text("utf-8"))
            except Exception as exc:
                errors.append(f"{type(exc).__name__} in `{rel}`: {exc}")

    if errors:
        _rollback()
        return {
            "ok": False,
            "dry_run": False,
            "rolled_back": True,
            "touched_files": all_touched,
            "created_files": all_created,
            "deleted_files": all_deleted,
            "errors": errors,
            "elapsed_sec": round(time.monotonic() - t0, 3),
        }

    return {
        "ok": True,
        "dry_run": False,
        "rolled_back": False,
        "touched_files": all_touched,
        "created_files": all_created,
        "deleted_files": all_deleted,
        "errors": [],
        "elapsed_sec": round(time.monotonic() - t0, 3),
    }
