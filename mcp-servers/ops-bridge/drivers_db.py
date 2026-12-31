#!/usr/bin/env python3
"""Database query (single/batch), rich schema inspection, and controlled dev write drivers for ops-bridge."""
from __future__ import annotations

import concurrent.futures
import datetime as dt
import decimal
import hashlib
import json
import pathlib
import sqlite3
import threading
import time
import uuid
from typing import Any
from urllib.parse import unquote, urlsplit

from policy import PolicyEngine, validate_local_write_sql, validate_readonly_sql
from redactor import redact_obj, redact_text
from vault import ProfileVault

_SCHEMA_CACHE_TTL_SEC = 45.0
_SCHEMA_CACHE_MAX = 32
_SCHEMA_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_SCHEMA_CACHE_LOCK = threading.Lock()
_PG_RO_POOL: dict[str, list[Any]] = {}
_PG_POOL_LOCK = threading.Lock()


def clear_schema_cache() -> None:
    """Clear cached DB schema snapshots (called after DDL/migrations or force_refresh)."""
    with _SCHEMA_CACHE_LOCK:
        _SCHEMA_CACHE.clear()


def _acquire_pg_ro(dsn: str, timeout_sec: int) -> tuple[str, Any, bool]:
    key = hashlib.sha256(dsn.encode("utf-8")).hexdigest()[:16]
    with _PG_POOL_LOCK:
        bucket = _PG_RO_POOL.get(key) or []
        while bucket:
            conn = bucket.pop()
            if getattr(conn, "closed", 1) == 0:
                return key, conn, True
            try:
                conn.close()
            except Exception:
                pass
    _, conn = _connect_pg(dsn, timeout_sec)
    return key, conn, False


def _release_pg_ro(key: str, conn: Any, *, broken: bool = False) -> None:
    if broken or getattr(conn, "closed", 1) != 0:
        try:
            conn.close()
        except Exception:
            pass
        return
    try:
        conn.rollback()
    except Exception:
        try:
            conn.close()
        except Exception:
            pass
        return
    with _PG_POOL_LOCK:
        bucket = _PG_RO_POOL.setdefault(key, [])
        if len(bucket) < 2:
            bucket.append(conn)
            return
    try:
        conn.close()
    except Exception:
        pass


def _json_safe(val: Any) -> Any:
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, (dt.datetime, dt.date, dt.time)):
        return val.isoformat()
    if isinstance(val, (decimal.Decimal, uuid.UUID)):
        return str(val)
    if isinstance(val, (bytes, bytearray, memoryview)):
        b = bytes(val)
        return f"<bytes len={len(b)}>"
    if isinstance(val, (list, tuple)):
        return [_json_safe(x) for x in val]
    if isinstance(val, dict):
        return {str(k): _json_safe(v) for k, v in val.items()}
    return str(val)


def _parse_url_conn(dsn: str, default_port: int) -> dict[str, Any]:
    parts = urlsplit(dsn)
    return {
        "host": parts.hostname or "127.0.0.1",
        "port": parts.port or default_port,
        "user": unquote(parts.username or ""),
        "password": unquote(parts.password or ""),
        "database": unquote(parts.path.lstrip("/")),
    }


def _connect_pg(dsn: str, timeout_sec: int):
    try:
        import psycopg2  # type: ignore

        return "psycopg2", psycopg2.connect(dsn, connect_timeout=max(2, min(timeout_sec, 30)))
    except ImportError:
        try:
            import psycopg  # type: ignore

            return "psycopg", psycopg.connect(dsn, connect_timeout=max(2, min(timeout_sec, 30)))
        except ImportError as exc:
            raise RuntimeError(
                "Neither `psycopg2` nor `psycopg` is installed in the MCP Python environment. "
                "Install `psycopg2-binary` or point DEVKIT_PYTHON to a venv containing it."
            ) from exc


def _connect_mssql(dsn: str, conn_params: dict[str, Any] | None, timeout_sec: int):
    try:
        import pymssql  # type: ignore
    except ImportError as exc:
        raise RuntimeError("`pymssql` is not installed in the MCP Python environment.") from exc
    p = conn_params or _parse_url_conn(dsn, 1433)
    to = max(2, min(timeout_sec, 30))
    return pymssql.connect(
        server=p["host"],
        port=int(p["port"]),
        user=p["user"],
        password=p["password"],
        database=p["database"],
        login_timeout=to,
        timeout=to,
    )


def _connect_mysql(dsn: str, conn_params: dict[str, Any] | None, timeout_sec: int):
    try:
        import pymysql  # type: ignore
    except ImportError as exc:
        raise RuntimeError("`pymysql` is not installed in the MCP Python environment.") from exc
    p = conn_params or _parse_url_conn(dsn, 3306)
    to = max(2, min(timeout_sec, 30))
    return pymysql.connect(
        host=p["host"],
        port=int(p["port"]),
        user=p["user"],
        password=p["password"],
        database=p["database"],
        connect_timeout=to,
        read_timeout=to,
    )


def _fetch_cursor_result(cur: Any, max_rows: int) -> dict[str, Any]:
    cols = [d[0] for d in (cur.description or [])]
    if cols:
        fetched = cur.fetchmany(max_rows + 1)
        truncated = len(fetched) > max_rows
        rows = [[_json_safe(c) for c in r] for r in fetched[:max_rows]]
    else:
        rows = []
        truncated = False
    return {
        "columns": cols,
        "rows": rows,
        "row_count": len(rows),
        "truncated": truncated,
        "affected_rows": cur.rowcount if not cols else len(rows),
    }


def _open_sqlite(dsn: str, *, readonly: bool) -> sqlite3.Connection:
    path_str = dsn[len("sqlite:///") :] if dsn.startswith("sqlite:///") else dsn
    fp = pathlib.Path(path_str).expanduser()
    if readonly:
        if not fp.is_file():
            raise FileNotFoundError(f"SQLite file does not exist: {fp}")
        return sqlite3.connect(f"file:{fp.resolve()}?mode=ro", uri=True, timeout=10.0)
    return sqlite3.connect(str(fp), timeout=10.0)


def _run_pg_query(
    dsn: str,
    sql: str,
    params: list[Any],
    max_rows: int,
    timeout_sec: int,
    *,
    readonly: bool,
    dry_run: bool = False,
) -> dict[str, Any]:
    _, conn = _connect_pg(dsn, timeout_sec)
    try:
        conn.autocommit = False
        if readonly:
            conn.set_session(readonly=True, autocommit=False)
        cur = conn.cursor()
        cur.execute(f"SET LOCAL statement_timeout = {int(max(1, timeout_sec) * 1000)}")
        cur.execute(sql, params or None)
        res = _fetch_cursor_result(cur, max_rows)
        res["affected_rows"] = cur.rowcount
        if readonly or dry_run:
            conn.rollback()
        else:
            conn.commit()
        return res
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise
    finally:
        conn.close()


def _run_readonly_batch_on_profile(
    engine: str,
    dsn: str,
    conn_params: dict[str, Any] | None,
    named_sqls: list[tuple[str, str, list[Any]]],
    max_rows: int,
    timeout_sec: int,
) -> dict[str, dict[str, Any]]:
    """Execute 1..N read-only SQL queries reusing a single DB connection."""
    out: dict[str, dict[str, Any]] = {}
    if engine == "sqlite" or dsn.startswith("sqlite"):
        conn = _open_sqlite(dsn, readonly=True)
        try:
            cur = conn.cursor()
            for name, q, p in named_sqls:
                cur.execute(q, p or ())
                out[name] = _fetch_cursor_result(cur, max_rows)
            return out
        finally:
            conn.close()

    if engine == "mssql" or dsn.startswith("mssql://"):
        conn = _connect_mssql(dsn, conn_params, timeout_sec)
        try:
            cur = conn.cursor()
            for name, q, p in named_sqls:
                cur.execute(q, tuple(p) if p else None)
                out[name] = _fetch_cursor_result(cur, max_rows)
            conn.rollback()
            return out
        finally:
            conn.close()

    if engine == "mysql" or dsn.startswith("mysql://"):
        conn = _connect_mysql(dsn, conn_params, timeout_sec)
        try:
            cur = conn.cursor()
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            for name, q, p in named_sqls:
                cur.execute(q, tuple(p) if p else None)
                out[name] = _fetch_cursor_result(cur, max_rows)
            conn.rollback()
            return out
        finally:
            conn.close()

    for attempt in range(2):
        pool_key, conn, from_pool = _acquire_pg_ro(dsn, timeout_sec)
        broken = False
        try:
            conn.autocommit = False
            conn.set_session(readonly=True, autocommit=False)
            cur = conn.cursor()
            cur.execute(f"SET LOCAL statement_timeout = {int(max(1, timeout_sec) * 1000)}")
            for name, q, p in named_sqls:
                cur.execute(q, p or None)
                out[name] = _fetch_cursor_result(cur, max_rows)
            conn.rollback()
            return out
        except Exception:
            broken = True
            if from_pool and attempt == 0:
                out.clear()
                continue
            raise
        finally:
            _release_pg_ro(pool_key, conn, broken=broken)
    return out


def execute_readonly_query(
    policy: PolicyEngine,
    vault: ProfileVault,
    *,
    sql: str = "",
    queries: dict[str, str] | None = None,
    profiles: list[str] | None = None,
    params: list[Any] | None = None,
    max_rows: int = 200,
    timeout_sec: int = 15,
) -> dict[str, Any]:
    batch_mode = bool(queries)
    named_sqls: list[tuple[str, str, list[Any]]] = []
    if batch_mode:
        assert queries is not None
        if params:
            return {
                "ok": False,
                "code": "INVALID_ARGS",
                "error": "`params` is not supported with batch `queries`; use single `sql` mode",
            }
        if len(queries) > 10:
            return {"ok": False, "code": "POLICY_DENIED", "error": "Maximum 10 queries per batch call"}
        for qname, qsql in queries.items():
            ok_sql, reason = validate_readonly_sql(qsql)
            if not ok_sql:
                return {"ok": False, "code": "POLICY_DENIED", "error": f"Query `{qname}`: {reason}"}
            named_sqls.append((str(qname), qsql, []))
    else:
        ok_sql, reason = validate_readonly_sql(sql)
        if not ok_sql:
            return {"ok": False, "code": "POLICY_DENIED", "error": reason}
        named_sqls.append(("__single__", sql, params or []))

    target_profiles = [p.strip() for p in (profiles or ["local"]) if p and p.strip()]
    if not target_profiles:
        target_profiles = ["local"]
    capped_profiles = target_profiles[:4]
    row_cap = max(1, min(int(max_rows), 1000))
    to_cap = max(1, min(int(timeout_sec), 60))

    def _query_one(pname: str) -> tuple[str, dict[str, Any]]:
        t0 = time.monotonic()
        pcfg = policy.get_db_profile(pname)
        if not pcfg:
            return pname, {"ok": False, "code": "PROFILE_NOT_FOUND", "error": f"DB profile `{pname}` not declared"}
        dsn = vault.resolve_db_dsn(pcfg)
        if not dsn:
            return pname, {"ok": False, "code": "UNCONFIGURED", "error": f"DB profile `{pname}` has no resolved DSN"}
        conn_params = vault.resolve_db_conn_params(pcfg)
        engine = str(pcfg.get("engine", "postgresql")).strip().lower()
        stmt_to = min(to_cap, max(1, int(pcfg.get("statement_timeout_ms", to_cap * 1000)) // 1000))
        try:
            batch_res = _run_readonly_batch_on_profile(engine, dsn, conn_params, named_sqls, row_cap, stmt_to)
            elapsed = round((time.monotonic() - t0) * 1000, 2)
            if batch_mode:
                payload: dict[str, Any] = {
                    "ok": True,
                    "tier": str(pcfg.get("tier", "local")),
                    "engine": engine,
                    "elapsed_ms": elapsed,
                    "queries": batch_res,
                }
            else:
                payload = batch_res["__single__"]
                payload["ok"] = True
                payload["tier"] = str(pcfg.get("tier", "local"))
                payload["elapsed_ms"] = elapsed
            return pname, redact_obj(payload)
        except Exception as exc:
            return pname, {
                "ok": False,
                "code": "QUERY_ERROR",
                "tier": str(pcfg.get("tier", "local")),
                "error": redact_text(str(exc)),
                "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
            }

    if len(capped_profiles) == 1:
        results = dict([_query_one(capped_profiles[0])])
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(capped_profiles)) as ex:
            futs = [ex.submit(_query_one, p) for p in capped_profiles]
            results = dict(f.result() for f in futs)

    return {
        "ok": all(r.get("ok") for r in results.values()),
        "profiles": capped_profiles,
        "results": results,
    }


def inspect_db_schema(
    policy: PolicyEngine,
    vault: ProfileVault,
    *,
    profile: str = "local",
    table_pattern: str = "",
    schema: str = "",
    include_row_counts: bool = False,
    include_alembic: bool = True,
    include_indexes: bool = True,
    include_foreign_keys: bool = True,
    force_refresh: bool = False,
) -> dict[str, Any]:
    pcfg = policy.get_db_profile(profile)
    if not pcfg:
        return {"ok": False, "code": "PROFILE_NOT_FOUND", "error": f"DB profile `{profile}` not declared"}
    dsn = vault.resolve_db_dsn(pcfg)
    if not dsn:
        return {"ok": False, "code": "UNCONFIGURED", "error": f"DB profile `{profile}` has no resolved DSN"}
    conn_params = vault.resolve_db_conn_params(pcfg)
    engine = str(pcfg.get("engine", "postgresql")).strip().lower()

    pat = (table_pattern or "%").strip()
    if "%" not in pat and "*" in pat:
        pat = pat.replace("*", "%")
    elif "%" not in pat:
        pat = f"%{pat}%"

    cache_raw = json.dumps(
        [profile, dsn, schema, pat, include_row_counts, include_alembic, include_indexes, include_foreign_keys],
        sort_keys=True,
    )
    cache_key = hashlib.sha256(cache_raw.encode("utf-8")).hexdigest()
    now = time.monotonic()
    if not force_refresh:
        with _SCHEMA_CACHE_LOCK:
            hit = _SCHEMA_CACHE.get(cache_key)
            if hit and hit[0] > now:
                return dict(hit[1])

    def _store_schema_cache(payload: dict[str, Any]) -> dict[str, Any]:
        if payload.get("ok"):
            with _SCHEMA_CACHE_LOCK:
                if len(_SCHEMA_CACHE) >= _SCHEMA_CACHE_MAX:
                    expired = [k for k, (exp, _) in _SCHEMA_CACHE.items() if exp <= now]
                    for k in expired:
                        _SCHEMA_CACHE.pop(k, None)
                    if len(_SCHEMA_CACHE) >= _SCHEMA_CACHE_MAX:
                        oldest = min(_SCHEMA_CACHE.items(), key=lambda kv: kv[1][0])[0]
                        _SCHEMA_CACHE.pop(oldest, None)
                _SCHEMA_CACHE[cache_key] = (now + _SCHEMA_CACHE_TTL_SEC, dict(payload))
        return payload

    try:
        if engine == "sqlite" or dsn.startswith("sqlite"):
            conn = _open_sqlite(dsn, readonly=True)
            try:
                cur = conn.cursor()
                cur.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name LIKE ? ORDER BY name LIMIT 100",
                    (pat,),
                )
                table_names = [r[0] for r in cur.fetchall()]
                alembic_ver: list[str] = []
                indexes: list[dict[str, Any]] = []
                fks: list[dict[str, Any]] = []
                idx_truncated = False
                fk_truncated = False
                if include_alembic and "alembic_version" in table_names:
                    alembic_ver = [str(r[0]) for r in cur.execute("SELECT version_num FROM alembic_version").fetchall()]
                if len(table_names) <= 20:
                    for tbl in table_names:
                        safe_t = tbl.replace('"', '""')
                        if include_indexes:
                            for idx in cur.execute(f'PRAGMA index_list("{safe_t}")').fetchall():
                                indexes.append({"table": tbl, "index": idx[1], "unique": bool(idx[2])})
                        if include_foreign_keys:
                            for fk in cur.execute(f'PRAGMA foreign_key_list("{safe_t}")').fetchall():
                                fks.append({"table": tbl, "column": fk[3], "ref_table": fk[2], "ref_column": fk[4]})
                else:
                    idx_truncated = include_indexes
                    fk_truncated = include_foreign_keys
            finally:
                conn.close()
            out_sq: dict[str, Any] = {
                "ok": True,
                "profile": profile,
                "engine": "sqlite",
                "tables": table_names,
                "table_count": len(table_names),
                "alembic_versions": alembic_ver,
            }
            if include_indexes:
                out_sq["indexes"] = indexes
                out_sq["indexes_truncated"] = idx_truncated
            if include_foreign_keys:
                out_sq["foreign_keys"] = fks
                out_sq["foreign_keys_truncated"] = fk_truncated
            return out_sq

        if engine == "mssql" or dsn.startswith("mssql://"):
            sch = (schema or "dbo").strip()
            res = _run_readonly_batch_on_profile(
                "mssql",
                dsn,
                conn_params,
                [
                    (
                        "tables",
                        "SELECT TOP 100 TABLE_NAME FROM INFORMATION_SCHEMA.TABLES "
                        "WHERE TABLE_SCHEMA = %s AND TABLE_TYPE = 'BASE TABLE' AND TABLE_NAME LIKE %s ORDER BY TABLE_NAME",
                        [sch, pat],
                    ),
                    (
                        "columns",
                        "SELECT TOP 400 TABLE_NAME, COLUMN_NAME, DATA_TYPE, IS_NULLABLE FROM INFORMATION_SCHEMA.COLUMNS "
                        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME LIKE %s ORDER BY TABLE_NAME, ORDINAL_POSITION",
                        [sch, pat],
                    ),
                ],
                400,
                15,
            )
            return {
                "ok": True,
                "profile": profile,
                "engine": "mssql",
                "schema": sch,
                "tables": [{"table": r[0]} for r in res["tables"]["rows"]],
                "columns_sample": [
                    {"table": r[0], "column": r[1], "type": r[2], "nullable": r[3]} for r in res["columns"]["rows"]
                ],
                "columns_truncated": res["columns"]["truncated"],
            }

        if engine == "mysql" or dsn.startswith("mysql://"):
            sch = (schema or (conn_params["database"] if conn_params else _parse_url_conn(dsn, 3306)["database"])).strip()
            res = _run_readonly_batch_on_profile(
                "mysql",
                dsn,
                conn_params,
                [
                    (
                        "tables",
                        "SELECT table_name, table_rows FROM information_schema.tables "
                        "WHERE table_schema = %s AND table_name LIKE %s ORDER BY table_name LIMIT 100",
                        [sch, pat],
                    ),
                    (
                        "columns",
                        "SELECT table_name, column_name, data_type, is_nullable FROM information_schema.columns "
                        "WHERE table_schema = %s AND table_name LIKE %s ORDER BY table_name, ordinal_position LIMIT 400",
                        [sch, pat],
                    ),
                ],
                400,
                15,
            )
            return {
                "ok": True,
                "profile": profile,
                "engine": "mysql",
                "schema": sch,
                "tables": [
                    {"table": r[0], **({"est_rows": r[1]} if include_row_counts else {})} for r in res["tables"]["rows"]
                ],
                "columns_sample": [
                    {"table": r[0], "column": r[1], "type": r[2], "nullable": r[3]} for r in res["columns"]["rows"]
                ],
                "columns_truncated": res["columns"]["truncated"],
            }

        # PostgreSQL (single connection batch)
        sch = (schema or "public").strip()
        pg_queries: list[tuple[str, str, list[Any]]] = [
            (
                "tables",
                "SELECT c.relname AS table_name, "
                + ("c.reltuples::bigint AS est_rows " if include_row_counts else "NULL::bigint AS est_rows ")
                + "FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = %s AND c.relkind = 'r' AND c.relname LIKE %s "
                "ORDER BY c.relname LIMIT 100",
                [sch, pat],
            ),
            (
                "columns",
                "SELECT table_name, column_name, data_type, is_nullable "
                "FROM information_schema.columns "
                "WHERE table_schema = %s AND table_name LIKE %s "
                "ORDER BY table_name, ordinal_position LIMIT 400",
                [sch, pat],
            ),
        ]
        if include_indexes:
            pg_queries.append((
                "indexes",
                "SELECT tablename, indexname, indexdef FROM pg_indexes "
                "WHERE schemaname = %s AND tablename LIKE %s ORDER BY tablename, indexname LIMIT 200",
                [sch, pat],
            ))
        if include_foreign_keys:
            pg_queries.append((
                "fks",
                "SELECT conrelid::regclass::text AS tbl, a.attname AS col, "
                "confrelid::regclass::text AS ref_tbl, af.attname AS ref_col, con.conname "
                "FROM pg_constraint con "
                "JOIN pg_namespace n ON n.oid = con.connamespace "
                "JOIN pg_class c ON c.oid = con.conrelid "
                "JOIN pg_attribute a ON a.attrelid = con.conrelid AND a.attnum = ANY(con.conkey) "
                "JOIN pg_attribute af ON af.attrelid = con.confrelid AND af.attnum = ANY(con.confkey) "
                "WHERE con.contype = 'f' AND n.nspname = %s AND c.relname LIKE %s "
                "ORDER BY c.relname, con.conname LIMIT 200",
                [sch, pat],
            ))

        if include_alembic:
            safe_sch = sch.replace('"', '""')
            pg_queries.append((
                "alembic_check",
                "SELECT to_regclass(%s) IS NOT NULL AS exists",
                [f'"{safe_sch}".alembic_version'],
            ))

        res: dict[str, dict[str, Any]] = {}
        alembic_ver = []
        for attempt in range(2):
            pool_key, conn, from_pool = _acquire_pg_ro(dsn, 15)
            broken = False
            try:
                conn.autocommit = False
                conn.set_session(readonly=True, autocommit=False)
                cur = conn.cursor()
                cur.execute("SET LOCAL statement_timeout = 15000")
                for name, q, p in pg_queries:
                    cur.execute(q, p or None)
                    res[name] = _fetch_cursor_result(cur, 400)
                if include_alembic and res.get("alembic_check", {}).get("rows") == [[True]]:
                    safe_sch = sch.replace('"', '""')
                    cur.execute("SAVEPOINT sp_alembic")
                    try:
                        cur.execute(f'SELECT version_num FROM "{safe_sch}".alembic_version LIMIT 10')
                        alembic_ver = [str(r[0]) for r in cur.fetchall()]
                        cur.execute("RELEASE SAVEPOINT sp_alembic")
                    except Exception:
                        cur.execute("ROLLBACK TO SAVEPOINT sp_alembic")
                        alembic_ver = []
                conn.rollback()
                break
            except Exception:
                broken = True
                if from_pool and attempt == 0:
                    res.clear()
                    alembic_ver = []
                    continue
                raise
            finally:
                _release_pg_ro(pool_key, conn, broken=broken)

        out_pg: dict[str, Any] = {
            "ok": True,
            "profile": profile,
            "engine": "postgresql",
            "schema": sch,
            "tables": [
                {"table": r[0], **({"est_rows": r[1]} if include_row_counts else {})} for r in res["tables"]["rows"]
            ],
            "columns_sample": [
                {"table": r[0], "column": r[1], "type": r[2], "nullable": r[3]} for r in res["columns"]["rows"]
            ],
            "columns_truncated": res["columns"]["truncated"],
            "alembic_versions": alembic_ver,
        }
        if include_indexes and "indexes" in res:
            out_pg["indexes"] = [
                {"table": r[0], "index": r[1], "definition": r[2]} for r in res["indexes"]["rows"]
            ]
        if include_foreign_keys and "fks" in res:
            out_pg["foreign_keys"] = [
                {"table": r[0], "column": r[1], "ref_table": r[2], "ref_column": r[3], "constraint": r[4]}
                for r in res["fks"]["rows"]
            ]
        return _store_schema_cache(out_pg)
    except Exception as exc:
        return {"ok": False, "code": "SCHEMA_ERROR", "profile": profile, "error": redact_text(str(exc))}


def execute_local_write(
    policy: PolicyEngine,
    vault: ProfileVault,
    *,
    sql: str,
    profile: str = "local",
    params: list[Any] | None = None,
    dry_run: bool = True,
) -> dict[str, Any]:
    pcfg = policy.get_db_profile(profile)
    if not pcfg:
        return {"ok": False, "code": "PROFILE_NOT_FOUND", "error": f"DB profile `{profile}` not declared"}
    ok_sql, reason = validate_local_write_sql(sql, pcfg)
    if not ok_sql:
        return {"ok": False, "code": "POLICY_DENIED", "error": reason}
    dsn = vault.resolve_db_dsn(pcfg)
    if not dsn:
        return {"ok": False, "code": "UNCONFIGURED", "error": f"DB profile `{profile}` has no resolved DSN"}

    engine = str(pcfg.get("engine", "postgresql")).strip().lower()
    if engine not in ("sqlite", "postgresql", "postgres") and not dsn.startswith(("sqlite", "postgresql://", "postgres://")):
        return {
            "ok": False,
            "code": "UNSUPPORTED_ENGINE",
            "profile": profile,
            "error": f"ops_db_write_local supports sqlite/postgresql only (got engine `{engine}`)",
        }

    t0 = time.monotonic()
    try:
        if dsn.startswith("sqlite"):
            conn = _open_sqlite(dsn, readonly=False)
            try:
                cur = conn.cursor()
                cur.execute(sql, params or ())
                affected = cur.rowcount
                if dry_run:
                    conn.rollback()
                else:
                    conn.commit()
                    clear_schema_cache()
                return {
                    "ok": True,
                    "profile": profile,
                    "tier": str(pcfg.get("tier", "local")),
                    "dry_run": bool(dry_run),
                    "affected_rows": affected,
                    "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
                }
            finally:
                conn.close()

        res = _run_pg_query(dsn, sql, params or [], 50, 20, readonly=False, dry_run=bool(dry_run))
        if not dry_run:
            clear_schema_cache()
        return {
            "ok": True,
            "profile": profile,
            "tier": str(pcfg.get("tier", "local")),
            "dry_run": bool(dry_run),
            "affected_rows": res["affected_rows"],
            "returning_rows": res["rows"],
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except Exception as exc:
        return {
            "ok": False,
            "code": "WRITE_ERROR",
            "profile": profile,
            "dry_run": bool(dry_run),
            "error": redact_text(str(exc)),
        }
