#!/usr/bin/env python3
"""pack_inline_review_shards.py — 1-Second Deterministic <=26KB Inline Shard Packer for Review, Audit & Wave-1 Workers.

Pure Python 3.9+ stdlib. Eliminates ad-hoc Python trial-and-error against the 28 KB inline
prompt cap AND removes the `materialize_contrib` / `stage_for_device` bottleneck for Cloud
subagents across both Wave-3 Review/Audit and Wave-1 Parallel Coding.

Modes (`mode`):
  - `auto` (default): uses `git diff --unified=3` against `base` first (including directory targets);
    if `base == "HEAD"` and the working tree is clean (post-commit) with no explicit `files`,
    automatically falls back to `HEAD~1..HEAD`. If explicit `files`/directories have no uncommitted
    diff, auto-switches to `audit` source-sampling mode.
  - `diff`: strict git diff sharding (`HEAD` -> auto `HEAD~1..HEAD` fallback when clean).
  - `audit`: walks directories/files (or repo source tree) and packs bounded source snapshots for
    3 orthogonal read-only red-team tracks (`@rev-seams`, `@rev-security`, `@rev-tests`).
  - `worker`: Wave-1 Parallel Coding Inline Micro-Shards (`@worker-1..k`) with strictly disjoint
    `Owned Files` (existing verbatim source + new-to-create file placeholders), explicit
    `overflow_files` (for Wave 1b) & `oversized_files` (for local sliced `dev_ast_patch`), and a
    zero-bridge JSON `dev_ast_patch` return protocol (zero `materialize_contrib` required).

Safety Guarantees:
  1. Hard mathematical byte cap: every shard `prompt_bundle` is strictly `<= max_kb * 1024` UTF-8 bytes.
  2. Strict repo-root containment: blocks path traversal (`..`), outside symlinks, secret `.env`/key files,
     and git option injection on `base` (`INVALID_GIT_BASE`), while preserving dotfile paths (`.github/...`).
  3. Collision-safe dynamic Markdown backtick fences + accurate `truncated` / `omitted_files` metadata.
  4. Fail-Closed Empty Guard: NEVER returns `ok: True` with 0-file empty shards (`EMPTY_REVIEW_BUNDLE`).
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import pathlib
import re
import shlex
import subprocess
from typing import Any

_UNEXPANDED_VAR_RE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*|\$\{[^}]+\}")
_GIT_BASE_RE = re.compile(
    r"^[A-Za-z0-9_./~^@][A-Za-z0-9_./~^@-]*(?:\.\.\.?[A-Za-z0-9_./~^@][A-Za-z0-9_./~^@-]*)?$"
)
_SKIP_EXTS = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".ico", ".pdf", ".zip", ".tar", ".gz",
    ".glb", ".gltf", ".stl", ".step", ".stp", ".woff", ".woff2", ".ttf", ".pyc", ".pyo",
    ".sqlite", ".sqlite3", ".db", ".lock", ".tsbuildinfo", ".svg", ".map", ".min.js",
    ".pem", ".key", ".p12", ".pfx",
})
_SKIP_DIRS = frozenset({
    "__pycache__", "node_modules", ".git", ".venv", "venv", "dist", "build",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", ".next", "coverage",
})
_ALLOWED_ENV_FILES = frozenset({".env.example", ".env.sample", ".env.template"})
_SECRET_GLOBS = ("id_rsa*", "id_ed25519*", "id_ecdsa*", "id_dsa*", ".netrc", ".npmrc", "*credentials*.json", "*cookies*.json")
_CODE_EXTS = frozenset({
    ".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".go", ".rs", ".java",
    ".kt", ".cs", ".cpp", ".c", ".h", ".sql", ".sh", ".yaml", ".yml", ".json", ".toml", ".md",
})
_VALID_MODES = frozenset({"auto", "diff", "audit", "worker"})
_MAX_PREVIEW_LINES = 220

_TRACKS: tuple[dict[str, str], ...] = (
    {
        "track": "seams",
        "agent": "@rev-seams",
        "mission": (
            "Hunt Broken Seams, Undefined Names (F821), Cross-Layer DTO/API/Enum Parity, "
            "Route Shadowing, and Unwired Entrypoints. Return <= 4 KB ranked findings (file:line + "
            "What/Problem/Fix/If skipped) + Verdict: Ship|Hold."
        ),
    },
    {
        "track": "security",
        "agent": "@rev-security",
        "mission": (
            "Hunt Security Holes, RBAC/IDOR Gaps, Fail-Open Gates, Path/Shell Injection, "
            "DB Migration/Savepoint/Multi-Worker State Races, and Production Fakery/Stubs. "
            "Return <= 4 KB ranked findings (file:line + 4-part) + Verdict: Ship|Hold."
        ),
    },
    {
        "track": "tests",
        "agent": "@rev-tests",
        "mission": (
            "Hunt Tautological/Fake-Green Tests, Missing Negative/Boundary Cases, "
            "N+1/Event-Loop Scale Stalls, Doc-vs-Code Drift, and Dead/Lean Waste. "
            "Return <= 4 KB ranked findings (file:line + 4-part) + Verdict: Ship|Hold."
        ),
    },
)


def _utf8_truncate(text: str, max_bytes: int, marker: str = "\n... [TRUNCATED]\n") -> tuple[str, bool]:
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text, False
    m_bytes = marker.encode("utf-8")
    if max_bytes <= len(m_bytes):
        return m_bytes[: max(0, max_bytes)].decode("utf-8", errors="ignore"), True
    keep = max(0, max_bytes - len(m_bytes))
    clipped = raw[:keep].decode("utf-8", errors="ignore").rstrip()
    return clipped + marker, True


def _dynamic_fence(text: str) -> str:
    """Return a Markdown backtick fence strictly longer than any backtick run inside `text`."""
    max_run = max((len(m.group(0)) for m in re.finditer(r"`+", text)), default=2)
    return "`" * max(3, max_run + 1)


def _clean_rel_str(raw: str) -> str:
    """Normalize relative path separators without mangling leading dots on dotfiles (e.g. `.github/...`)."""
    s = (raw or "").strip().replace("\\", "/")
    while s.startswith("./"):
        s = s[2:]
    return s.rstrip("/")


def _validate_git_base_ref(base: str) -> tuple[str, str]:
    s = (base or "").strip()
    if not s or s.startswith("-") or "...." in s or any(ch.isspace() for ch in s) or not _GIT_BASE_RE.fullmatch(s):
        return "", f"INVALID_GIT_BASE: unsafe git revision `{base}`."
    return s, ""


def _check_abs_path(raw: str, label: str) -> tuple[pathlib.Path | None, str]:
    s = (raw or "").strip()
    if not s:
        return None, ""
    exp = os.path.expandvars(s)
    if _UNEXPANDED_VAR_RE.search(exp):
        return None, (
            f"UNEXPANDED_ENV_VAR: `{label}` contains unset shell variable `{s}`. "
            "Pass a resolved absolute path."
        )
    p = pathlib.Path(exp).expanduser()
    if not p.is_absolute():
        return None, f"NON_ABSOLUTE_PATH: `{label}` must be an absolute path, got `{raw}`."
    return p.resolve(), ""


def _resolve_in_repo(repo_root: pathlib.Path, raw: str, *, must_exist: bool = True) -> pathlib.Path | None:
    """Resolve `raw` strictly inside `repo_root`, rejecting `..` traversal, absolute paths, and escaping symlinks."""
    s = _clean_rel_str(raw)
    if not s or s.startswith("/") or ".." in pathlib.PurePosixPath(s).parts:
        return None
    cand = repo_root / s
    try:
        resolved = cand.resolve()
    except OSError:
        return None
    if not (resolved == repo_root or repo_root in resolved.parents):
        return None
    if must_exist and not cand.exists():
        return None
    return resolved


def _should_skip_rel(rel: str) -> bool:
    norm = _clean_rel_str(rel)
    if not norm:
        return True
    parts = norm.split("/")
    if any(p in _SKIP_DIRS for p in parts):
        return True
    suffix = pathlib.PurePosixPath(norm).suffix.lower()
    if suffix in _SKIP_EXTS:
        return True
    base = parts[-1].lower()
    if base in {"package-lock.json", "pnpm-lock.yaml", "yarn.lock", "uv.lock"}:
        return True
    if (base == ".env" or base.startswith(".env.")) and base not in _ALLOWED_ENV_FILES:
        return True
    if any(fnmatch.fnmatch(base, pat) for pat in _SECRET_GLOBS):
        return True
    return False


def _clean_stale_shards(directory: pathlib.Path, pattern: str) -> None:
    if not directory.is_dir():
        return
    for fp in directory.glob(pattern):
        if fp.is_file():
            try:
                fp.unlink()
            except OSError:
                pass


def _lang_hint(rel: str) -> str:
    ext = pathlib.PurePosixPath(_clean_rel_str(rel)).suffix.lower()
    return {
        ".py": "python", ".ts": "ts", ".tsx": "tsx", ".js": "js", ".jsx": "jsx",
        ".json": "json", ".sql": "sql", ".sh": "bash", ".md": "markdown",
        ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".go": "go", ".rs": "rust",
    }.get(ext, "")


def _git_out(repo: pathlib.Path, args: list[str]) -> tuple[int, str]:
    r = subprocess.run(
        ["git", "--no-pager", "-c", "core.quotepath=false", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    return r.returncode, r.stdout or ""


def _has_parent_commit(repo: pathlib.Path) -> bool:
    rc, out = _git_out(repo, ["rev-parse", "--verify", "--quiet", "HEAD~1"])
    return rc == 0 and bool(out.strip())


def _walk_source_files(repo: pathlib.Path, roots: list[str] | None, max_files: int = 240) -> list[str]:
    """Walk target files/directories (or repo root) returning deterministic sorted relative code paths."""
    repo_root = repo.resolve()
    targets: list[pathlib.Path] = []
    if roots is not None:
        for r in roots:
            if not str(r).strip():
                continue
            rp = _resolve_in_repo(repo_root, str(r), must_exist=True)
            if rp is not None:
                targets.append(rp)
    else:
        targets.append(repo_root)

    found: list[str] = []
    seen: set[str] = set()
    for t in targets:
        if t.is_file():
            rel = t.relative_to(repo_root).as_posix()
            if rel not in seen and not _should_skip_rel(rel):
                seen.add(rel)
                found.append(rel)
                if len(found) >= max_files:
                    return sorted(found)
            continue
        for dirpath, dirnames, filenames in os.walk(t, followlinks=False):
            dirnames[:] = sorted(
                d for d in dirnames
                if d not in _SKIP_DIRS and d != ".git" and not (pathlib.Path(dirpath) / d).is_symlink()
            )
            for fn in sorted(filenames):
                fp = pathlib.Path(dirpath) / fn
                try:
                    rp = fp.resolve()
                except OSError:
                    continue
                if not (rp == repo_root or repo_root in rp.parents) or not rp.is_file():
                    continue
                rel = rp.relative_to(repo_root).as_posix()
                if rel in seen or _should_skip_rel(rel):
                    continue
                if pathlib.PurePosixPath(rel).suffix.lower() not in _CODE_EXTS:
                    continue
                seen.add(rel)
                found.append(rel)
                if len(found) >= max_files:
                    return sorted(found)
    return sorted(found)


def _read_source_file(repo: pathlib.Path, rel: str, *, numbered: bool = False, max_lines: int = 0) -> tuple[str, bool]:
    rp = _resolve_in_repo(repo.resolve(), rel, must_exist=True)
    if rp is None or not rp.is_file():
        return "", False
    try:
        raw = rp.read_text("utf-8", errors="replace")
    except OSError:
        return "", False
    if not numbered and max_lines <= 0:
        return raw, False
    lines = raw.splitlines()
    was_cut = max_lines > 0 and len(lines) > max_lines
    if was_cut:
        shown = lines[:max_lines]
        if numbered:
            out = [f"L{idx}: {ln}" for idx, ln in enumerate(shown, start=1)]
            out.append(f"... [TRUNCATED AFTER {max_lines} LINES]")
            return "\n".join(out), True
        return "\n".join(shown + [f"... [TRUNCATED AFTER {max_lines} LINES]"]), True
    if numbered:
        return "\n".join(f"L{idx}: {ln}" for idx, ln in enumerate(lines, start=1)), False
    return "\n".join(lines), False


def _classify_track(rel: str, num_shards: int) -> int:
    if num_shards <= 1:
        return 0
    low = rel.lower()
    if num_shards >= 3 and (
        "test" in low or low.endswith((".md", ".rst")) or "/scripts/" in low or low.startswith("scripts/")
    ):
        return 2
    if any(
        k in low
        for k in ("auth", "perm", "rbac", "sec", "token", "migrat", "alembic", "model", "db", "lock", "gateway", "agent", "cache", "board")
    ):
        return 1
    return 0


def _classify_worker_tier(rel: str, num_shards: int) -> int:
    if num_shards <= 1:
        return 0
    low = rel.lower()
    top = low.split("/", 1)[0]
    if num_shards >= 3 and ("test" in low or top in {"tests", "scripts", "docs"}):
        return 2
    if top in {"frontend", "web", "ui", "client"} or low.endswith((".tsx", ".ts", ".jsx", ".css", ".html")):
        return 1
    return 0


def _load_contracts_excerpt(cf_path: pathlib.Path | None, budget_bytes: int) -> str:
    if cf_path is None or not cf_path.is_file():
        return ""
    raw_c = cf_path.read_text("utf-8", errors="replace")
    txt, _ = _utf8_truncate(raw_c, max(1024, budget_bytes), "\n... [CONTRACTS TRUNCATED]\n")
    return txt


def _unquote_git_path(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        inner = s[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        s = inner
    if s.startswith(("a/", "b/")):
        s = s[2:]
    return s


def _parse_diff_git_header(ln: str) -> str:
    """Parse `diff --git` headers safely for spaces, quoted paths, and paths containing ` b/`."""
    rest = ln[len("diff --git ") :].strip()
    if not rest:
        return ""
    if rest.startswith('"'):
        try:
            toks = shlex.split(rest)
            if len(toks) >= 2:
                return _unquote_git_path(toks[-1])
        except ValueError:
            pass
    # Unquoted identical rename/edit: split on exact midpoint when `a/<X> b/<X>`
    if rest.startswith("a/") and " b/" in rest:
        mid = len(rest) // 2
        if rest[mid : mid + 3] == " b/" and rest[2:mid] == rest[mid + 3 :]:
            return rest[mid + 3 :]
        idx = rest.rfind(" b/")
        if idx != -1:
            return rest[idx + 3 :]
    return ""


def _split_git_diff_by_file(diff_stdout: str) -> dict[str, str]:
    """Split a single global `git diff --unified=3` output into `{rel_path: diff_block}` in memory (<5ms)."""
    blocks: dict[str, str] = {}
    cur_rel = ""
    cur_lines: list[str] = []

    def _flush() -> None:
        if cur_rel and cur_lines:
            blocks[cur_rel] = "\n".join(cur_lines).strip()

    for ln in diff_stdout.splitlines():
        if ln.startswith("diff --git "):
            _flush()
            cur_rel = _parse_diff_git_header(ln)
            cur_lines = [ln]
        elif cur_rel or cur_lines:
            cur_lines.append(ln)
            if ln.startswith("+++ ") and not ln.startswith("+++ /dev/null"):
                plus_rel = _unquote_git_path(ln[4:].split("\t", 1)[0])
                if plus_rel:
                    cur_rel = plus_rel
            elif ln.startswith("--- ") and not cur_rel and not ln.startswith("--- /dev/null"):
                minus_rel = _unquote_git_path(ln[4:].split("\t", 1)[0])
                if minus_rel:
                    cur_rel = minus_rel
    _flush()
    return blocks


def _collect_batch_diffs(
    repo_root: pathlib.Path,
    base: str,
    explicit_files: list[str] | None,
) -> list[tuple[str, str, bool]]:
    """Collect diffs with 1-2 global git calls instead of N*3 serial subprocess forks (72x faster)."""
    allowed_set: set[str] | None = None
    git_pathspec: list[str] = []
    if explicit_files:
        expanded = _walk_source_files(repo_root, explicit_files)
        cand = set(expanded)
        for f in explicit_files:
            if not str(f).strip():
                continue
            rp = _resolve_in_repo(repo_root, str(f), must_exist=False)
            if rp is not None and not rp.exists():
                rel = rp.relative_to(repo_root).as_posix()
                if not _should_skip_rel(rel):
                    cand.add(rel)
        allowed_set = cand
        if 0 < len(cand) <= 40:
            git_pathspec = sorted(cand)

    diff_cmd = ["diff", "--no-ext-diff", "--no-textconv", "--unified=3", base, "--", *git_pathspec]
    _, global_diff = _git_out(repo_root, diff_cmd)
    if not global_diff.strip() and ".." not in base:
        _, global_diff = _git_out(repo_root, ["diff", "--no-ext-diff", "--no-textconv", "--unified=3", "--", *git_pathspec])
    diff_map = _split_git_diff_by_file(global_diff)

    items: dict[str, tuple[str, bool]] = {}
    for raw_rel, dtxt in diff_map.items():
        rp = _resolve_in_repo(repo_root, raw_rel, must_exist=False)
        if rp is None:
            continue
        rel = rp.relative_to(repo_root).as_posix()
        if _should_skip_rel(rel):
            continue
        if allowed_set is not None and rel not in allowed_set:
            continue
        if dtxt:
            items[rel] = (dtxt, False)

    if ".." not in base:
        _, untracked_out = _git_out(repo_root, ["ls-files", "--others", "--exclude-standard", "--", *git_pathspec])
        for ln in untracked_out.splitlines():
            rp = _resolve_in_repo(repo_root, ln, must_exist=True)
            if rp is None or not rp.is_file():
                continue
            rel = rp.relative_to(repo_root).as_posix()
            if rel in items or _should_skip_rel(rel):
                continue
            if allowed_set is not None and rel not in allowed_set:
                continue
            try:
                body = rp.read_text("utf-8", errors="replace")
            except OSError:
                continue
            all_lines = body.splitlines()
            was_cut = len(all_lines) > _MAX_PREVIEW_LINES
            head_lines = all_lines[:_MAX_PREVIEW_LINES]
            added = "\n".join(f"+{x}" for x in head_lines)
            if was_cut:
                added += f"\n+... [TRUNCATED AFTER {_MAX_PREVIEW_LINES} LINES]"
            items[rel] = (f"--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1,{len(head_lines)} @@\n{added}", was_cut)

    return [(rel, items[rel][0], items[rel][1]) for rel in sorted(items)]


def _extract_sliced_worker_source(src: str, rel: str, focus_symbols: list[str] | None, max_bytes: int) -> str | None:
    eng_dir = str(pathlib.Path(__file__).resolve().parents[3] / "engine")
    import sys as _sys
    if eng_dir not in _sys.path:
        _sys.path.insert(0, eng_dir)
    import inline_shards as _ish

    return _ish.extract_sliced_worker_source(src, rel, focus_symbols, max_bytes)


def _pack_worker_micro_shards(
    repo_root: pathlib.Path,
    *,
    files: list[str] | None,
    contracts_file: pathlib.Path | None,
    task_summary: str,
    focus_symbols: list[str] | None,
    max_kb: int,
    shards: int,
    ws_path: pathlib.Path | None,
) -> dict[str, Any]:
    """Pack Wave-1 disjoint Owned-Files micro-shards (<=max_kb each) with zero-bridge JSON edit return protocol."""
    if not files or not any(str(f).strip() for f in files):
        return {
            "ok": False,
            "mode": "worker",
            "error": (
                "EMPTY_WORKER_BUNDLE: WORKER_FILES_REQUIRED — mode='worker' requires explicit non-empty `files`. "
                "Pass explicit relative file paths or directories."
            ),
            "total_changed_files": 0,
            "shards": [],
        }

    existing_files = _walk_source_files(repo_root, files)
    seen_targets: set[str] = set(existing_files)
    new_files: list[str] = []
    for raw in files:
        if not str(raw).strip():
            continue
        rp = _resolve_in_repo(repo_root, str(raw), must_exist=False)
        if rp is None or rp.exists():
            continue
        rel = rp.relative_to(repo_root).as_posix()
        if rel not in seen_targets and not _should_skip_rel(rel) and pathlib.PurePosixPath(rel).suffix.lower() in _CODE_EXTS:
            seen_targets.add(rel)
            new_files.append(rel)

    if not existing_files and not new_files:
        return {
            "ok": False,
            "mode": "worker",
            "error": (
                "EMPTY_WORKER_BUNDLE: No matching readable or creatable in-repo source files found for `files`."
            ),
            "total_changed_files": 0,
            "shards": [],
        }

    eff_kb = max(8, min(int(max_kb), 28))
    max_bytes = eff_kb * 1024
    num_shards = max(1, min(int(shards), 3))

    contracts_txt = _load_contracts_excerpt(contracts_file, min(4096, max_bytes // 5))
    prefix_lines = [
        "[SHARED_WORKER_BUNDLE — INLINE MICRO-SHARD | ZERO materialize_contrib / ZERO stage_for_device | HARD STEP CAP <= 10]",
        "Rules: Read ONLY the verbatim files below. Do NOT call client:*, execute_bash installs, network, or nested subagents.",
        "Return Contract (<= 4 KB): `STATUS: DONE | BLOCKED`, `CONTRACT_GAP:` (for unowned files), and ONE ```json``` block matching `dev_ast_patch`:",
        '- Existing files: `{"path": "<owned_file>", "hunks": [{"old": "<exact_verbatim_snippet>", "new": "<replacement>"}]}`',
        '- New files (`NEW OWNED FILE`): `{"path": "<new_owned_file>", "content": "<full_new_file_text>"}`',
        "Every `old` snippet MUST match the provided file text verbatim. Edit ONLY your Owned Files (`allowed_files` enforced).",
    ]
    if task_summary.strip():
        prefix_lines.extend(["", f"Shared Task Objective: {task_summary.strip()[:800]}"])
    if contracts_txt:
        prefix_lines.extend(["", "## Locked Contracts Excerpt", contracts_txt])
    shared_prefix = "\n".join(prefix_lines).rstrip() + "\n"
    shared_prefix, _ = _utf8_truncate(shared_prefix, max(1536, max_bytes // 3))
    prefix_bytes = len(shared_prefix.encode("utf-8"))
    usable_per_shard = max(2048, max_bytes - prefix_bytes - 768)

    file_blocks: list[tuple[str, str, int]] = []
    file_hashes: dict[str, str] = {}
    oversized_files: list[dict[str, Any]] = []
    for rel in existing_files:
        src, _ = _read_source_file(repo_root, rel, numbered=False)
        file_hashes[rel] = hashlib.sha256(src.encode("utf-8")).hexdigest()[:12]
        body = src.rstrip()
        fence = _dynamic_fence(body)
        lang = _lang_hint(rel)
        block = f"### OWNED FILE: {rel}\n{fence}{lang}\n{body}\n{fence}\n"
        b_len = len(block.encode("utf-8"))
        if b_len > usable_per_shard:
            sliced_body = _extract_sliced_worker_source(src, rel, focus_symbols, usable_per_shard - 256)
            if sliced_body is not None:
                sfence = _dynamic_fence(sliced_body)
                sblock = f"### OWNED FILE (SLICED): {rel}\n{sfence}{lang}\n{sliced_body}\n{sfence}\n"
                file_blocks.append((rel, sblock, len(sblock.encode("utf-8"))))
            else:
                oversized_files.append({
                    "path": rel,
                    "bytes": b_len,
                    "reason": (
                        f"Exceeds single inline shard payload ({b_len} B > {usable_per_shard} B). "
                        "Pass `focus_symbols=[...]` to slice target symbols, or use local `dev_pack_slices` + `dev_ast_patch`."
                    ),
                })
        else:
            file_blocks.append((rel, block, b_len))

    for rel in sorted(new_files):
        block = (
            f"### NEW OWNED FILE (CREATE FROM SCRATCH): {rel}\n"
            f'(Does not exist on disk yet — return `{{"path": "{rel}", "content": "<full_new_file_source>"}}` '
            f"in your JSON edit array.)\n"
        )
        file_blocks.append((rel, block, len(block.encode("utf-8"))))

    if not file_blocks:
        return {
            "ok": False,
            "mode": "worker",
            "error": (
                "ALL_FILES_OVERSIZED_FOR_INLINE_WORKER: Every target file exceeds the inline worker "
                f"payload budget ({usable_per_shard} B). Use local `dev_pack_slices` + `dev_ast_patch`."
            ),
            "total_changed_files": len(existing_files) + len(new_files),
            "oversized_files": oversized_files,
            "overflow_files": [],
            "shards": [],
        }

    buckets: list[list[tuple[str, str, int]]] = [[] for _ in range(num_shards)]
    bucket_bytes = [0] * num_shards
    overflow_files: list[str] = []

    for rel, block, b_len in sorted(file_blocks, key=lambda x: (-x[2], x[0])):
        pref = _classify_worker_tier(rel, num_shards)
        candidates = [pref] + sorted((i for i in range(num_shards) if i != pref), key=lambda i: bucket_bytes[i])
        placed = False
        for idx in candidates:
            if bucket_bytes[idx] + b_len + 16 <= usable_per_shard:
                buckets[idx].append((rel, block, b_len))
                bucket_bytes[idx] += b_len + 16
                placed = True
                break
        if not placed:
            overflow_files.append(rel)

    out_dir = (ws_path / "artifacts" / "swarm" / "worker_shards") if ws_path is not None else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        _clean_stale_shards(out_dir, "worker_*.md")

    shard_results: list[dict[str, Any]] = []
    worker_idx = 0
    for items in buckets:
        if not items:
            continue
        worker_idx += 1
        agent = f"@worker-{worker_idx}"
        owned = [rel for rel, _, _ in items]
        owned_bullet = "\n".join(f"- {rel}" for rel in owned)
        tail = (
            f"\n[WORKER_ASSIGNMENT]\n"
            f"Worker: {agent}\n"
            f"Owned Files (edit ONLY these):\n{owned_bullet}\n"
            f"Output: STATUS + CONTRACT_GAP (if any) + ONE ```json``` edit array for `dev_ast_patch`.\n"
        )
        tail_bytes = len(tail.encode("utf-8"))
        files_blob = "\n".join(block for _, block, _ in items)
        body_txt = f"{shared_prefix}\n{files_blob}\n"
        body_txt, was_cut = _utf8_truncate(body_txt, max_bytes - tail_bytes)
        prompt_bundle = body_txt + tail
        if len(prompt_bundle.encode("utf-8")) > max_bytes:
            prompt_bundle, _ = _utf8_truncate(prompt_bundle, max_bytes)
            was_cut = True

        shard_path = ""
        if out_dir is not None:
            sp = out_dir / f"worker_{worker_idx}.md"
            sp.write_text(prompt_bundle, encoding="utf-8")
            shard_path = str(sp.resolve())

        shard_results.append({
            "index": worker_idx,
            "track": f"worker-{worker_idx}",
            "agent": agent,
            "bytes": len(prompt_bundle.encode("utf-8")),
            "file_count": len(owned),
            "files": owned,
            "owned_files": owned,
            "file_hashes": {f: file_hashes[f] for f in owned if f in file_hashes},
            "omitted_files": [],
            "truncated": bool(was_cut),
            "shared_all_mode": False,
            "path": shard_path,
            "prompt_bundle": prompt_bundle,
        })

    task_rows = "\n".join(
        f"- [/] W1 {s['agent']} running ({s['file_count']} owned files, {s['bytes']} B)"
        for s in shard_results
    )
    return {
        "ok": True,
        "mode": "worker",
        "effective_mode": "worker",
        "repo": str(repo_root),
        "max_kb": eff_kb,
        "max_bytes": max_bytes,
        "total_changed_files": sum(s["file_count"] for s in shard_results),
        "packed_file_count": sum(s["file_count"] for s in shard_results),
        "overflow_files": sorted(overflow_files),
        "oversized_files": oversized_files,
        "shared_all_mode": False,
        "shards": shard_results,
        "overview_task_rows": task_rows,
        "overview_sync_hint": (
            "Dispatch all Wave-1 @worker-* shards in parallel via `invoke_subagent` (zero `materialize_contrib` needed), "
            "update Mac-local `artifacts/planner/task.md` via `client:write_to_file`, then apply returned JSON edits "
            "in 1 turn via `dev_ast_patch(edits=..., allowed_files=[...], best_effort=True, run_verify=True, verify_seams=True)`."
        ),
    }


def pack_inline_review_shards(
    repo: pathlib.Path | str,
    *,
    base: str = "HEAD",
    files: list[str] | None = None,
    contracts_file: str = "",
    max_kb: int = 26,
    shards: int = 3,
    workspace_dir: str = "",
    mode: str = "auto",
    task_summary: str = "",
    focus_symbols: list[str] | None = None,
) -> dict[str, Any]:
    """Build 1..3 strictly bounded `<= max_kb` UTF-8 inline shards for Review, Audit, or Wave-1 Workers."""
    repo_root = pathlib.Path(repo).expanduser().resolve()
    ws_path, ws_err = _check_abs_path(workspace_dir, "workspace_dir")
    if ws_err:
        return {"ok": False, "error": ws_err, "shards": []}
    cf_path, cf_err = _check_abs_path(contracts_file, "contracts_file")
    if cf_err:
        return {"ok": False, "error": cf_err, "shards": []}

    norm_mode = (mode or "auto").strip().lower()
    if norm_mode not in _VALID_MODES:
        return {"ok": False, "error": f"INVALID_MODE: `{mode}` must be one of {sorted(_VALID_MODES)}.", "shards": []}

    if norm_mode == "worker":
        return _pack_worker_micro_shards(
            repo_root,
            files=files,
            contracts_file=cf_path,
            task_summary=task_summary,
            focus_symbols=focus_symbols,
            max_kb=max_kb,
            shards=shards,
            ws_path=ws_path,
        )

    eff_kb = max(4, min(int(max_kb), 28))
    max_bytes = eff_kb * 1024
    num_shards = max(1, min(int(shards), len(_TRACKS)))
    active_tracks = list(_TRACKS[:num_shards])

    effective_mode = norm_mode
    effective_base = (base or "HEAD").strip()
    if norm_mode != "audit":
        effective_base, base_err = _validate_git_base_ref(effective_base)
        if base_err:
            return {"ok": False, "mode": norm_mode, "error": base_err, "total_changed_files": 0, "shards": []}

    fallback_reason = ""
    has_dir_target = bool(
        files and any(
            (rp := _resolve_in_repo(repo_root, f, must_exist=True)) is not None and rp.is_dir()
            for f in files if str(f).strip()
        )
    )

    items_data: list[tuple[str, str, str, bool]] = []  # (rel, content_text, kind, was_line_cut)

    if effective_mode in ("auto", "diff"):
        for rel, dtxt, dcut in _collect_batch_diffs(repo_root, effective_base, files):
            items_data.append((rel, dtxt, "diff", dcut))

        if not items_data and not files and effective_base == "HEAD" and _has_parent_commit(repo_root):
            effective_base = "HEAD~1..HEAD"
            fallback_reason = "clean_worktree_used_last_commit"
            for rel, dtxt, dcut in _collect_batch_diffs(repo_root, effective_base, None):
                items_data.append((rel, dtxt, "diff", dcut))

        if not items_data and files and effective_mode == "auto":
            effective_mode = "audit"
            fallback_reason = (
                "directory_target_used_audit_source_mode" if has_dir_target else "committed_files_used_audit_source_mode"
            )

    if effective_mode == "audit":
        audit_files = _walk_source_files(repo_root, files)
        for rel in audit_files:
            src, scut = _read_source_file(repo_root, rel, numbered=True, max_lines=_MAX_PREVIEW_LINES)
            if src.strip():
                items_data.append((rel, src, "source", scut))

    if not items_data:
        return {
            "ok": False,
            "mode": norm_mode,
            "effective_mode": effective_mode,
            "base": base,
            "effective_base": effective_base,
            "fallback_reason": fallback_reason,
            "error": (
                "EMPTY_REVIEW_BUNDLE: No uncommitted diff, recent commit diff (HEAD~1..HEAD), or matching "
                "in-repo source files found. Do NOT dispatch empty Cloud subagents; pass `base='<rev1>..<rev2>'` "
                "or `mode='audit', files=['<dir_or_file>']`."
            ),
            "total_changed_files": 0,
            "shards": [],
        }

    contracts_txt = _load_contracts_excerpt(cf_path, max_bytes // 4)
    file_idx = "\n".join(f"- {rel}" for rel, _, _, _ in items_data[:60])
    if len(items_data) > 60:
        file_idx += f"\n- ... (+{len(items_data) - 60} more)"
    mode_tag = f"Mode: {effective_mode} | Base: {effective_base}"
    if fallback_reason:
        mode_tag += f" ({fallback_reason})"
    prefix_parts = [
        "[SHARED_REVIEW_BUNDLE — BYTE-IDENTICAL PREFIX | HARD STEP CAP <= 8 | READ-ONLY | NO client:* / NO NETWORK]",
        f"{mode_tag} | Files ({len(items_data)}):",
        file_idx,
    ]
    if task_summary.strip():
        prefix_parts.extend(["", f"Review Focus: {task_summary.strip()[:600]}"])
    if contracts_txt:
        prefix_parts.extend(["", "## Locked Contracts Excerpt", contracts_txt])
    shared_prefix = "\n".join(prefix_parts).rstrip() + "\n"
    shared_prefix, _ = _utf8_truncate(shared_prefix, max(1024, max_bytes // 3))

    def _format_block(rel: str, text: str, kind: str) -> str:
        fence = _dynamic_fence(text)
        if kind == "diff":
            return f"### DIFF: {rel}\n{fence}diff\n{text}\n{fence}"
        lang = _lang_hint(rel)
        return f"### FILE: {rel}\n{fence}{lang}\n{text}\n{fence}"

    full_blob = "\n\n".join(_format_block(rel, txt, kind) for rel, txt, kind, _ in items_data)
    max_mission_bytes = max(len(t["mission"].encode("utf-8")) for t in active_tracks) + 180

    full_candidate = f"{shared_prefix}\n{full_blob}\n"
    shared_all_mode = len(full_candidate.encode("utf-8")) + max_mission_bytes <= max_bytes

    est_diff_budget = max(1024, max_bytes - len(shared_prefix.encode("utf-8")) - max_mission_bytes - 64)
    buckets: list[list[tuple[str, str, str, bool]]] = [[] for _ in range(num_shards)]
    if not shared_all_mode:
        bucket_sizes = [0] * num_shards
        for rel, txt, kind, lcut in items_data:
            idx = _classify_track(rel, num_shards)
            blk_bytes = len(_format_block(rel, txt, kind).encode("utf-8"))
            min_idx = min(range(num_shards), key=lambda i: bucket_sizes[i])
            if bucket_sizes[idx] + blk_bytes > est_diff_budget and bucket_sizes[min_idx] < bucket_sizes[idx]:
                idx = min_idx
            buckets[idx].append((rel, txt, kind, lcut))
            bucket_sizes[idx] += blk_bytes

    out_dir = (ws_path / "artifacts" / "review") if ws_path is not None else None
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        _clean_stale_shards(out_dir, "shard_*.md")

    shard_results: list[dict[str, Any]] = []
    for i, trk in enumerate(active_tracks):
        tail = (
            f"\n[TRACK_ASSIGNMENT]\n"
            f"Agent: {trk['agent']} ({trk['track']})\n"
            f"Mission: {trk['mission']}\n"
        )
        tail_bytes = len(tail.encode("utf-8"))
        prefix_bytes = len(shared_prefix.encode("utf-8"))
        diff_budget = max(512, max_bytes - prefix_bytes - tail_bytes - 32)

        if shared_all_mode:
            trk_files = [rel for rel, _, _, _ in items_data]
            omitted_files: list[str] = []
            diff_section = full_blob
            truncated = any(lc for _, _, _, lc in items_data)
        else:
            items = buckets[i]
            trk_files = []
            omitted_files = []
            parts: list[str] = []
            used = 0
            truncated = False
            per_file_cap = max(1024, diff_budget // max(1, len(items)))
            for pos, (rel, txt, kind, lcut) in enumerate(items):
                rem = diff_budget - used
                if rem < 256:
                    omitted_files.extend(r for r, _, _, _ in items[pos:])
                    truncated = True
                    break
                lang = "diff" if kind == "diff" else _lang_hint(rel)
                hdr_tag = "DIFF" if kind == "diff" else "FILE"
                fence = _dynamic_fence(txt)
                block_hdr = f"### {hdr_tag}: {rel}\n{fence}{lang}\n"
                block_ftr = f"\n{fence}\n"
                avail = max(
                    128,
                    min(rem, max(per_file_cap, rem // 2)) - len(block_hdr.encode("utf-8")) - len(block_ftr.encode("utf-8")),
                )
                clipped_d, was_cut = _utf8_truncate(txt, avail, "\n... [FILE TRUNCATED]\n")
                if was_cut or lcut:
                    truncated = True
                block = f"{block_hdr}{clipped_d}{block_ftr}"
                if used + len(block.encode("utf-8")) > diff_budget:
                    if trk_files:
                        omitted_files.extend(r for r, _, _, _ in items[pos:])
                        truncated = True
                        break
                    inner_cap = max(64, diff_budget - used - len(block_hdr.encode("utf-8")) - len(block_ftr.encode("utf-8")))
                    clipped_d, _ = _utf8_truncate(clipped_d, inner_cap, "\n... [FILE TRUNCATED]\n")
                    block = f"{block_hdr}{clipped_d}{block_ftr}"
                    truncated = True
                parts.append(block)
                trk_files.append(rel)
                used += len(block.encode("utf-8"))
            diff_section = "\n".join(parts) if parts else "(No assigned files in this shard; audit shared contracts & global invariants.)"

        bundle_body = f"{shared_prefix}\n{diff_section}\n"
        bundle_body, body_cut = _utf8_truncate(bundle_body, max_bytes - tail_bytes)
        prompt_bundle = bundle_body + tail
        if len(prompt_bundle.encode("utf-8")) > max_bytes:
            prompt_bundle, _ = _utf8_truncate(prompt_bundle, max_bytes)
            body_cut = True

        shard_path = ""
        if out_dir is not None:
            sp = out_dir / f"shard_{i + 1}_{trk['track']}.md"
            sp.write_text(prompt_bundle, encoding="utf-8")
            shard_path = str(sp.resolve())

        shard_results.append({
            "index": i + 1,
            "track": trk["track"],
            "agent": trk["agent"],
            "bytes": len(prompt_bundle.encode("utf-8")),
            "file_count": len(trk_files),
            "files": trk_files,
            "omitted_files": omitted_files,
            "truncated": bool(truncated or body_cut or omitted_files),
            "shared_all_mode": shared_all_mode,
            "path": shard_path,
            "prompt_bundle": prompt_bundle,
        })

    task_rows = "\n".join(f"- [/] W3 {s['agent']} running ({s['file_count']} files, {s['bytes']} B)" for s in shard_results)
    return {
        "ok": True,
        "mode": norm_mode,
        "effective_mode": effective_mode,
        "repo": str(repo_root),
        "base": base,
        "effective_base": effective_base,
        "fallback_reason": fallback_reason,
        "max_kb": eff_kb,
        "max_bytes": max_bytes,
        "total_changed_files": len(items_data),
        "shared_all_mode": shared_all_mode,
        "shards": shard_results,
        "overview_task_rows": task_rows,
        "overview_sync_hint": (
            "Dispatch all shards via `invoke_subagent` FIRST, update Mac-local `artifacts/planner/task.md` via "
            "`client:write_to_file` (NEVER unprefixed Cloud `write_to_file`), and run local `dev_fast_verify` "
            "during the ~20s Cloud review window."
        ),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Pack 1..3 deterministic <=26KB inline shards for Review, Audit, or Wave-1 Workers.")
    ap.add_argument("--repo", default=".")
    ap.add_argument("--base", default="HEAD")
    ap.add_argument("--mode", default="auto", choices=sorted(_VALID_MODES))
    ap.add_argument("--files", nargs="*", default=None)
    ap.add_argument("--contracts", default="")
    ap.add_argument("--task-summary", default="")
    ap.add_argument("--focus-symbols", nargs="*", default=None)
    ap.add_argument("--max-kb", type=int, default=26)
    ap.add_argument("--shards", type=int, default=3)
    ap.add_argument("--workspace-dir", default="")
    ap.add_argument("--json", action="store_true")
    ns = ap.parse_args(argv)

    res = pack_inline_review_shards(
        pathlib.Path(ns.repo),
        base=ns.base,
        files=ns.files,
        contracts_file=ns.contracts,
        max_kb=ns.max_kb,
        shards=ns.shards,
        workspace_dir=ns.workspace_dir,
        mode=ns.mode,
        task_summary=ns.task_summary,
        focus_symbols=ns.focus_symbols,
    )
    if ns.json or not res.get("ok"):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        for s in res["shards"]:
            print(f"=== Shard {s['index']}: {s['agent']} ({s['bytes']} B, {s['file_count']} files) ===")
            if s["path"]:
                print(f"Saved: {s['path']}")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
