#!/usr/bin/env python3
"""_cache_store.py — Zero-Dependency, Out-of-Repo SQLite WAL Cache for gemini-desktop-devkit.

Pure Python 3.9+ stdlib (`sqlite3`, `hashlib`, `json`, `os`, `pathlib`).
Design invariants:
  1. NEVER writes inside the target git repository (zero `git status` pollution, zero snapshot/zip leakage).
     Resolves to `$DEVKIT_CACHE_DIR` -> `$GEMINI_WORKSPACE_DIR/.devkit_cache/<repo_sha1>/cache.sqlite3`
     -> `/tmp/gemini-devkit-cache/<repo_sha1>/cache.sqlite3`.
  2. Fail-open compute, fail-closed gates: any SQLite/OS error degrades silently to cache miss.
  3. Exact invalidation:
     - L1 (`file_cache`): fast `(mtime_ns, size)` check -> `sha256` fallback -> script version hash in key.
     - L2/L3 (`kv_cache`): composite content/worktree fingerprint keys.
  4. Concurrency-safe: SQLite WAL mode + `busy_timeout=2000` + 50 MB soft LRU eviction.
  5. Instant bypass: `disabled=True` or `DEVKIT_DISABLE_CACHE=1`.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import time
from typing import Any

CACHE_SCHEMA_VERSION = "v1"
MAX_DB_BYTES = 50 * 1024 * 1024  # 50 MB soft cap


def is_cache_disabled(no_cache_flag: bool = False) -> bool:
    if no_cache_flag:
        return True
    env = os.environ.get("DEVKIT_DISABLE_CACHE", "").strip().lower()
    return env in {"1", "true", "yes", "on"}


def file_sha256(fp: pathlib.Path) -> str:
    h = hashlib.sha256()
    try:
        with fp.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def script_version_hash(*paths: pathlib.Path) -> str:
    h = hashlib.sha256()
    h.update(CACHE_SCHEMA_VERSION.encode("utf-8"))
    for p in sorted(paths, key=lambda x: str(x)):
        h.update(str(p.name).encode("utf-8"))
        h.update(file_sha256(p).encode("utf-8"))
    return h.hexdigest()[:12]


def resolve_cache_db_path(repo: pathlib.Path) -> pathlib.Path:
    repo_key = hashlib.sha1(str(repo.resolve()).encode("utf-8", "surrogateescape")).hexdigest()[:12]
    custom = os.environ.get("DEVKIT_CACHE_DIR", "").strip()
    if custom:
        base = pathlib.Path(custom).expanduser().resolve()
    else:
        ws = os.environ.get("GEMINI_WORKSPACE_DIR", "").strip()
        if ws:
            base = pathlib.Path(ws).expanduser().resolve() / ".devkit_cache"
        else:
            base = pathlib.Path("/tmp/gemini-devkit-cache")
    return base / repo_key / "cache.sqlite3"


def compute_worktree_fingerprint(
    repo: pathlib.Path,
    touched: list[str],
    extra_paths: list[pathlib.Path] | None = None,
    base_ref: str = "",
) -> str:
    """Compute exact content fingerprint covering git HEAD, index stat, touched files, and script hashes."""
    h = hashlib.sha256()
    h.update(CACHE_SCHEMA_VERSION.encode("utf-8"))
    h.update(b"|base:")
    h.update(base_ref.encode("utf-8"))

    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    h.update(b"|head:")
    h.update((head.stdout or "").strip().encode("utf-8"))

    idx_fp = repo / ".git/index"
    if idx_fp.is_file():
        try:
            st = idx_fp.stat()
            h.update(f"|idx:{st.st_mtime_ns}:{st.st_size}".encode("utf-8"))
        except OSError:
            pass

    for rel in sorted(dict.fromkeys(touched)):
        fp = repo / rel
        h.update(b"|f:")
        h.update(rel.encode("utf-8", "surrogateescape"))
        h.update(b":")
        h.update(file_sha256(fp).encode("utf-8"))

    if extra_paths:
        for ep in sorted(dict.fromkeys(extra_paths), key=lambda x: str(x)):
            h.update(b"|x:")
            h.update(str(ep.name).encode("utf-8"))
            h.update(b":")
            h.update(file_sha256(ep).encode("utf-8"))

    return h.hexdigest()[:24]


class DevkitCache:
    """Lightweight SQLite WAL cache with L1 file-level and L2/L3 KV namespaces."""

    def __init__(self, repo: pathlib.Path, disabled: bool = False) -> None:
        self.repo = repo.resolve()
        self.disabled = is_cache_disabled(disabled)
        self.db_path = resolve_cache_db_path(self.repo)
        self._conn: sqlite3.Connection | None = None
        if not self.disabled:
            self._init_db()

    def _init_db(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(4):
            conn: sqlite3.Connection | None = None
            try:
                conn = sqlite3.connect(str(self.db_path), timeout=5.0, isolation_level=None)
                conn.execute("PRAGMA busy_timeout=5000")
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS file_cache (
                        namespace TEXT NOT NULL,
                        rel_path TEXT NOT NULL,
                        script_ver TEXT NOT NULL,
                        mtime_ns INTEGER NOT NULL,
                        size INTEGER NOT NULL,
                        sha256 TEXT NOT NULL,
                        payload TEXT NOT NULL,
                        updated_at REAL NOT NULL,
                        PRIMARY KEY (namespace, rel_path, script_ver)
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS kv_cache (
                        namespace TEXT NOT NULL,
                        cache_key TEXT NOT NULL,
                        payload TEXT NOT NULL,
                        updated_at REAL NOT NULL,
                        PRIMARY KEY (namespace, cache_key)
                    )
                    """
                )
                self._conn = conn
                self._maybe_prune()
                return
            except sqlite3.OperationalError:
                if conn is not None:
                    try:
                        conn.close()
                    except sqlite3.Error:
                        pass
                if attempt < 3:
                    time.sleep(0.05 * (attempt + 1))
                else:
                    self._conn = None
            except (sqlite3.Error, OSError):
                if conn is not None:
                    try:
                        conn.close()
                    except sqlite3.Error:
                        pass
                self._conn = None
                return

    def _maybe_prune(self) -> None:
        if self._conn is None:
            return
        try:
            if self.db_path.is_file() and self.db_path.stat().st_size > MAX_DB_BYTES:
                cutoff = time.time() - 7 * 86400
                self._conn.execute("DELETE FROM file_cache WHERE updated_at < ?", (cutoff,))
                self._conn.execute("DELETE FROM kv_cache WHERE updated_at < ?", (cutoff,))
        except (sqlite3.Error, OSError):
            pass

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass
            self._conn = None

    def __enter__(self) -> "DevkitCache":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    # ---------------- L1: File-level cache ----------------

    def get_file(
        self,
        namespace: str,
        fp: pathlib.Path,
        rel_path: str,
        script_ver: str,
    ) -> Any | None:
        if self._conn is None or self.disabled:
            return None
        try:
            st = fp.stat()
            row = self._conn.execute(
                "SELECT mtime_ns, size, sha256, payload FROM file_cache "
                "WHERE namespace=? AND rel_path=? AND script_ver=?",
                (namespace, rel_path, script_ver),
            ).fetchone()
            if row is None:
                return None
            c_mtime, c_size, c_sha, payload = row
            if st.st_mtime_ns == c_mtime and st.st_size == c_size:
                return json.loads(payload)
            cur_sha = file_sha256(fp)
            if cur_sha and cur_sha == c_sha:
                self._conn.execute(
                    "UPDATE file_cache SET mtime_ns=?, size=?, updated_at=? "
                    "WHERE namespace=? AND rel_path=? AND script_ver=?",
                    (st.st_mtime_ns, st.st_size, time.time(), namespace, rel_path, script_ver),
                )
                return json.loads(payload)
            return None
        except (sqlite3.Error, OSError, ValueError):
            return None

    def set_file(
        self,
        namespace: str,
        fp: pathlib.Path,
        rel_path: str,
        script_ver: str,
        payload: Any,
    ) -> None:
        self.set_files(namespace, script_ver, [(fp, rel_path, payload)])

    def set_files(
        self,
        namespace: str,
        script_ver: str,
        entries: list[tuple[pathlib.Path, str, Any]],
    ) -> None:
        if self._conn is None or self.disabled or not entries:
            return
        now = time.time()
        rows: list[tuple[str, str, str, int, int, str, str, float]] = []
        for fp, rel_path, payload in entries:
            try:
                st = fp.stat()
                sha = file_sha256(fp)
                if not sha:
                    continue
                rows.append((
                    namespace,
                    rel_path,
                    script_ver,
                    st.st_mtime_ns,
                    st.st_size,
                    sha,
                    json.dumps(payload, ensure_ascii=False),
                    now,
                ))
            except (OSError, TypeError, ValueError):
                continue
        if not rows:
            return
        try:
            self._conn.execute("BEGIN")
            self._conn.executemany(
                """
                INSERT OR REPLACE INTO file_cache
                    (namespace, rel_path, script_ver, mtime_ns, size, sha256, payload, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            self._conn.execute("COMMIT")
        except sqlite3.Error:
            try:
                self._conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass

    # ---------------- L2/L3: Composite KV cache ----------------

    def get_kv(self, namespace: str, cache_key: str) -> Any | None:
        if self._conn is None or self.disabled:
            return None
        try:
            row = self._conn.execute(
                "SELECT payload FROM kv_cache WHERE namespace=? AND cache_key=?",
                (namespace, cache_key),
            ).fetchone()
            return json.loads(row[0]) if row is not None else None
        except (sqlite3.Error, ValueError):
            return None

    def set_kv(self, namespace: str, cache_key: str, payload: Any) -> None:
        if self._conn is None or self.disabled:
            return
        try:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO kv_cache (namespace, cache_key, payload, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (namespace, cache_key, json.dumps(payload, ensure_ascii=False), time.time()),
            )
        except (sqlite3.Error, TypeError, ValueError):
            pass


# ---------------- Shared Guardrail & Permission-Map Helpers ----------------

_GUARDRAIL_FILE_REF_RE = re.compile(
    r"(?<![A-Za-z0-9_./-])((?:backend|frontend|packages|scripts|src|app)/[A-Za-z0-9_./-]+\.(?:tsx|jsx|json|py|ts|js|sql))"
)


def read_guardrails(repo: pathlib.Path) -> dict[str, Any]:
    """Read optional `guardrails` section from `<repo>/.gemini-devkit.json`."""
    cfg_p = repo / ".gemini-devkit.json"
    if not cfg_p.is_file():
        return {}
    try:
        raw = json.loads(cfg_p.read_text("utf-8", errors="replace"))
        return raw.get("guardrails", {}) if isinstance(raw, dict) else {}
    except Exception:
        return {}


def parse_permission_map(
    repo: pathlib.Path, cache: DevkitCache | None = None
) -> dict[str, list[tuple[str, str, str]]]:
    """Parse optional RBAC permission map configured in `guardrails.permission_map_path`."""
    out: dict[str, list[tuple[str, str, str]]] = {"enforce": [], "sensitive_read": [], "exempt": []}
    pm_rel = str(read_guardrails(repo).get("permission_map_path") or "").strip()
    if not pm_rel:
        return out
    pm_path = repo / pm_rel
    if not pm_path.is_file():
        return out
    ckey = f"perm_map:{file_sha256(pm_path)[:16]}" if cache is not None else ""
    if cache is not None and ckey:
        cached = cache.get_kv("l2_perm_map", ckey)
        if isinstance(cached, dict):
            return {k: [tuple(x) for x in v] for k, v in cached.items()}
    src = pm_path.read_text("utf-8", errors="replace")
    for kind, fn in (("enforce", "enforce"), ("sensitive_read", "sensitive_read"), ("exempt", "exempt")):
        pat = re.compile(rf"\b{fn}\(\s*[\"']([^\"']+)[\"']\s*,\s*[\"']([^\"']*)[\"']([^)]*)\)", re.S)
        for m in pat.finditer(src):
            tier_m = re.search(r'tier\s*=\s*["\']([^"\']+)["\']', m.group(3))
            out[kind].append((m.group(1), m.group(2), f"tier={tier_m.group(1)}" if tier_m else ""))
    if cache is not None and ckey:
        cache.set_kv("l2_perm_map", ckey, out)
    return out


def match_perm_rules(prefixes: set[str], perm_map: dict[str, list[tuple[str, str, str]]]) -> list[str]:
    hits: list[str] = []
    for raw_p in sorted(prefixes):
        p = raw_p.removeprefix("/api/v1")
        for kind in ("sensitive_read", "enforce", "exempt"):
            best: tuple[str, str, str] | None = None
            for pref, mod, extra in perm_map.get(kind, []):
                if p == pref or p.startswith(pref.rstrip("/") + "/") or (pref.endswith("/") and p.startswith(pref)):
                    if best is None or len(pref) > len(best[0]):
                        best = (pref, mod, extra)
            if best:
                tag = f"{kind.upper()} `{best[0]}` -> `{best[1]}`" + (f" ({best[2]})" if best[2] else "")
                if tag not in hits:
                    hits.append(tag)
    return hits


def load_boundary_baseline(repo: pathlib.Path, cache: DevkitCache | None = None) -> set[str]:
    bp_rel = str(read_guardrails(repo).get("boundary_baseline") or "").strip()
    if not bp_rel:
        return set()
    bp = repo / bp_rel
    if not bp.is_file():
        return set()
    ckey = f"boundary:{file_sha256(bp)[:16]}" if cache is not None else ""
    if cache is not None and ckey:
        cached = cache.get_kv("l2_boundary_baseline", ckey)
        if isinstance(cached, list):
            return set(cached)
    try:
        txt = json.dumps(json.loads(bp.read_text("utf-8", errors="replace")))
    except Exception:
        return set()
    hits = {m.group(1) for m in _GUARDRAIL_FILE_REF_RE.finditer(txt)}
    if cache is not None and ckey:
        cache.set_kv("l2_boundary_baseline", ckey, sorted(hits))
    return hits


def load_file_growth_baseline(repo: pathlib.Path, cache: DevkitCache | None = None) -> dict[str, int]:
    gp_rel = str(read_guardrails(repo).get("monolith_baseline") or "").strip()
    if not gp_rel:
        return {}
    gp = repo / gp_rel
    if not gp.is_file():
        return {}
    ckey = f"file_growth:{file_sha256(gp)[:16]}" if cache is not None else ""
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
