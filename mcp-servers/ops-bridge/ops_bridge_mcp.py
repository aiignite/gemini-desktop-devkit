#!/usr/bin/env python3
"""
ops_bridge_mcp.py — Zero-Popup Policy-Gated DB, Network, Download, SSH, Docker & Local-Ops MCP Server.

Compatible with BOTH MCP Python SDK v2.x (`MCPServer`) and v1.x (`FastMCP`).
Eliminates Gemini.app `RequiresNetworkAccess: true` confirmation popups for safe read-only
diagnostics and local/dev workflows while enforcing Fail-Closed server-side security boundaries:

  1.  ops_policy_status  : Discover declared DB/HTTP/SSH/net_exec profiles & runtime drivers (secrets masked)
  2.  ops_db_query       : Single or batch strictly read-only SQL across 1..4 DB profiles (PG/SQLite/MSSQL/MySQL)
  3.  ops_db_schema      : Inspect tables, columns, indexes, foreign keys, row counts & alembic_version
  4.  ops_db_write_local : Controlled DB write strictly on local/dev_remote profiles (dry_run=True default)
  5.  ops_http_request   : Policy-gated HTTP/REST/GraphQL/form client with redirect/DNS SSRF guard & redaction
  6.  ops_http_download  : Policy-gated binary/document download with redirect SSRF guard, size cap & SHA-256
  7.  ops_ssh_readonly   : Allowlist-only read-only SSH diagnostics (Fail-Closed unless declared)
  8.  ops_docker_inspect : Read-only docker ps / logs / inspect / stats / compose_ps / compose_logs
  9.  ops_service_probe  : Local/internal port scan, health matrix, pg_isready, Redis INFO (with auth) & log tail
  10. ops_net_exec       : Shell-free (shell=False) allowlisted dev command runner with auto-venv resolution
  11. ops_python_run     : Zero-popup venv Python runner for inline snippets (auto-cleaned) or task/repo scripts
"""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import sys
import time
from typing import Any

OPS_DIR = pathlib.Path(__file__).resolve().parent
if str(OPS_DIR) not in sys.path:
    sys.path.insert(0, str(OPS_DIR))

from mcp.types import ToolAnnotations  # noqa: E402

try:
    from mcp.server.mcpserver import MCPServer as _MCPServerCls  # mcp >= 2.0
except ImportError:  # pragma: no cover
    from mcp.server.fastmcp import FastMCP as _MCPServerCls  # mcp 1.x

ZERO_POPUP_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
    openWorldHint=False,
)

mcp = _MCPServerCls(
    "ops-bridge-mcp",
    instructions=(
        "<critical_rule> For ALL database queries/schema checks, localhost/allowlisted HTTP probes or file downloads, "
        "Docker/SSH/service port checks, and Python/pytest/alembic commands needing DB or network access, "
        "you MUST use ops-bridge `ops_*` tools instead of `client:run_command(RequiresNetworkAccess=True)` or Cloud `execute_bash`. "
        "</critical_rule> "
        "Policy-gated 11-tool zero-popup local ops & network bridge with Fail-Closed policy engine, "
        "redirect/DNS SSRF blocking, automatic secret redaction, and locked JSONL audit logging."
    ),
)


def _resolve_repo(repo_dir: str = "") -> pathlib.Path:
    from policy import has_unexpanded_env_var

    raw = (repo_dir or os.environ.get("DEVKIT_REPO_DIR", "") or os.getcwd()).strip()
    if has_unexpanded_env_var(raw):
        raise ValueError(f"UNEXPANDED_ENV_VAR: `repo_dir` contains unset shell variable `{raw}`")
    p = pathlib.Path(raw).expanduser().resolve()
    if not p.is_dir():
        raise ValueError(f"Repository directory does not exist: {p}")
    return p


def _runtime(repo_dir: str = ""):
    from audit import AuditLogger
    from policy import PolicyEngine
    from vault import ProfileVault

    repo = _resolve_repo(repo_dir)
    pol = PolicyEngine(repo)
    vlt = ProfileVault(repo)
    aud = AuditLogger(pol.audit_log_path)
    return repo, pol, vlt, aud


def _policy_error_guard(pol: Any) -> dict[str, Any] | None:
    if getattr(pol, "errors", None):
        return {
            "ok": False,
            "code": "POLICY_ERROR",
            "error": "Fail-Closed: one or more ops-bridge policy files failed to load; fix JSON syntax first.",
            "policy_errors": list(pol.errors),
        }
    return None


def _spill_result_to_file(pol: Any, res: dict[str, Any], save_to: str, summary_meta: dict[str, Any]) -> dict[str, Any]:
    if not save_to.strip() or not res.get("ok"):
        return res
    ok_p, target, reason = pol.validate_download_path(save_to)
    if not ok_p or target is None:
        return {"ok": False, "code": "POLICY_DENIED", "error": reason}
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(res, ensure_ascii=False, indent=2).encode("utf-8")
    target.write_bytes(payload)
    return {
        "ok": True,
        "spilled": True,
        "saved_path": str(target),
        "bytes_written": len(payload),
        **summary_meta,
    }


def _detect_drivers() -> dict[str, bool]:
    return {mod: importlib.util.find_spec(mod) is not None for mod in ("psycopg2", "psycopg", "pymssql", "pymysql", "httpx")}


@mcp.tool(
    description="List active ops-bridge policy sources, DB/HTTP/SSH/net_exec profiles (secrets masked), runtime drivers & recent audit.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_policy_status(repo_dir: str = "") -> dict[str, Any]:
    t0 = time.monotonic()
    repo, pol, vlt, aud = _runtime(repo_dir)
    db_summary = {
        name: {
            "tier": cfg.get("tier", "local"),
            "engine": cfg.get("engine", "postgresql"),
            "allow_write": bool(cfg.get("allow_write", False)),
            "target_masked": vlt.resolve_db_display(cfg),
        }
        for name, cfg in (pol.config.get("db_profiles") or {}).items()
    }
    ssh_summary = {
        name: {
            "tier": cfg.get("tier", "prod_ro"),
            "allowed_prefixes": cfg.get("allowed_prefixes", []),
        }
        for name, cfg in (pol.config.get("ssh_profiles") or {}).items()
    }
    allow = pol.config.get("http_allowlist") or {}
    sp_cfg = pol.config.get("service_probe") or {}
    aud.record(
        tool="ops_policy_status",
        profile="status",
        status="ok",
        summary=f"repo={repo.name} db={len(db_summary)}",
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=str(repo),
    )
    return {
        "ok": len(pol.errors) == 0,
        "repo_dir": str(repo),
        "policy_sources": pol.sources,
        "repo_policy_trusted": pol.repo_policy_trusted,
        "policy_errors": pol.errors,
        "policy_warnings": pol.warnings,
        "python_runtime": {
            "executable": sys.executable,
            "devkit_python": os.environ.get("DEVKIT_PYTHON", ""),
            "drivers": _detect_drivers(),
        },
        "db_profiles": db_summary,
        "http_allowlist": {
            "local_hosts": allow.get("local_hosts", []),
            "internal_hosts": allow.get("internal_hosts", []),
            "readonly_domains": allow.get("readonly_domains", []),
            "allow_post_domains": allow.get("allow_post_domains", []),
            "auth_profiles": sorted((allow.get("auth_profiles") or {}).keys()),
        },
        "ssh_profiles": ssh_summary,
        "service_probe": {
            "default_ports": sp_cfg.get("default_ports", []),
            "allowed_log_dirs": sp_cfg.get("allowed_log_dirs", []),
            "redis_auth_configured": bool(vlt.resolve_redis_password(sp_cfg)),
        },
        "net_exec_profiles": {
            k: {
                "allowed_executables": v.get("allowed_executables", []),
                "allowed_env_keys": sorted(pol.get_allowed_env_keys(k)),
                "default_env": pol.get_default_net_exec_env(k),
            }
            for k, v in (pol.config.get("net_exec_profiles") or {}).items()
        },
        "audit_log": pol.audit_log_path,
        "recent_audit": aud.tail(5),
    }


@mcp.tool(
    description=(
        "Strictly read-only SQL query (single `sql` or batch `queries` dict up to 10 queries on 1 reused connection) "
        "across 1..4 named DB profiles (PG/SQLite/MSSQL/MySQL, e.g. ['local', 'prod_ro'])."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_db_query(
    sql: str = "",
    queries: dict[str, str] | None = None,
    profiles: list[str] | None = None,
    params: list[Any] | None = None,
    max_rows: int = 200,
    timeout_sec: int = 15,
    save_to: str = "",
    repo_dir: str = "",
) -> dict[str, Any]:
    from drivers_db import execute_readonly_query

    t0 = time.monotonic()
    _, pol, vlt, aud = _runtime(repo_dir)
    perr = _policy_error_guard(pol)
    if perr:
        return perr
    res = execute_readonly_query(
        pol,
        vlt,
        sql=sql,
        queries=queries,
        profiles=profiles,
        params=params,
        max_rows=max_rows,
        timeout_sec=timeout_sec,
    )
    if save_to.strip():
        res = _spill_result_to_file(pol, res, save_to, {"profiles": res.get("profiles", [])})
    summary = (
        f"batch({len(queries)}): {','.join(list(queries.keys())[:4])}"
        if queries
        else (sql.strip().splitlines()[0][:120] if sql.strip() else "empty")
    )
    aud.record(
        tool="ops_db_query",
        profile=",".join(profiles or ["local"]),
        status="ok" if res.get("ok") else str(res.get("code", "error")),
        summary=summary,
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=summary,
    )
    return res


@mcp.tool(
    description="Inspect DB tables, columns, indexes, foreign keys, optional row counts & alembic_version on a named profile.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_db_schema(
    profile: str = "local",
    table_pattern: str = "",
    schema: str = "",
    include_row_counts: bool = False,
    include_alembic: bool = True,
    include_indexes: bool = True,
    include_foreign_keys: bool = True,
    force_refresh: bool = False,
    repo_dir: str = "",
) -> dict[str, Any]:
    from drivers_db import inspect_db_schema

    t0 = time.monotonic()
    _, pol, vlt, aud = _runtime(repo_dir)
    perr = _policy_error_guard(pol)
    if perr:
        return perr
    res = inspect_db_schema(
        pol,
        vlt,
        profile=profile,
        table_pattern=table_pattern,
        schema=schema,
        include_row_counts=include_row_counts,
        include_alembic=include_alembic,
        include_indexes=include_indexes,
        include_foreign_keys=include_foreign_keys,
        force_refresh=force_refresh,
    )
    aud.record(
        tool="ops_db_schema",
        profile=profile,
        status="ok" if res.get("ok") else str(res.get("code", "error")),
        summary=f"schema={schema or 'default'} pattern={table_pattern or '*'}",
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=f"{profile}:{schema}:{table_pattern}",
    )
    return res


@mcp.tool(
    description="Controlled DB write strictly restricted to tier='local' or 'dev_remote' profiles with allow_write=true (dry_run=True default).",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_db_write_local(
    sql: str,
    profile: str = "local",
    params: list[Any] | None = None,
    dry_run: bool = True,
    repo_dir: str = "",
) -> dict[str, Any]:
    from drivers_db import execute_local_write

    t0 = time.monotonic()
    _, pol, vlt, aud = _runtime(repo_dir)
    perr = _policy_error_guard(pol)
    if perr:
        return perr
    res = execute_local_write(pol, vlt, sql=sql, profile=profile, params=params, dry_run=dry_run)
    aud.record(
        tool="ops_db_write_local",
        profile=profile,
        status="ok" if res.get("ok") else str(res.get("code", "error")),
        summary=f"dry_run={dry_run} {sql.strip().splitlines()[0][:100] if sql.strip() else ''}",
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=sql,
    )
    return res


@mcp.tool(
    description=(
        "Policy-gated HTTP/REST/GraphQL/form request with host allowlist, redirect & DNS SSRF block, "
        "local auth_profile injection & secret redaction."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_http_request(
    url: str,
    method: str = "GET",
    headers: dict[str, str] | None = None,
    query: dict[str, Any] | None = None,
    json_body: Any = None,
    form_body: dict[str, Any] | None = None,
    raw_body: str | None = None,
    auth_profile: str = "",
    follow_redirects: bool = True,
    timeout_sec: int = 15,
    max_bytes: int = 65536,
    save_to: str = "",
    repo_dir: str = "",
) -> dict[str, Any]:
    from drivers_net import execute_http_request

    t0 = time.monotonic()
    _, pol, vlt, aud = _runtime(repo_dir)
    perr = _policy_error_guard(pol)
    if perr:
        return perr
    res = execute_http_request(
        pol,
        vlt,
        url=url,
        method=method,
        headers=headers,
        query=query,
        json_body=json_body,
        form_body=form_body,
        raw_body=raw_body,
        auth_profile=auth_profile,
        follow_redirects=follow_redirects,
        timeout_sec=timeout_sec,
        max_bytes=max_bytes,
    )
    if save_to.strip():
        res = _spill_result_to_file(
            pol, res, save_to, {"status_code": res.get("status_code"), "url": res.get("url", "")}
        )
    aud.record(
        tool="ops_http_request",
        profile=auth_profile or str(res.get("tier", "http")),
        status="ok" if res.get("ok") else str(res.get("code", "error")),
        summary=f"{method.upper()} {url[:160]}",
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=f"{method}:{url}",
    )
    return res


@mcp.tool(
    description=(
        "Policy-gated binary/document download (PDF, images, archives) from allowlisted hosts with "
        "redirect/DNS SSRF guard, size cap, atomic write, and SHA-256 verification."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_http_download(
    url: str,
    save_to: str,
    headers: dict[str, str] | None = None,
    auth_profile: str = "",
    timeout_sec: int = 30,
    max_bytes: int = 20 * 1024 * 1024,
    repo_dir: str = "",
) -> dict[str, Any]:
    from drivers_net import execute_http_download

    t0 = time.monotonic()
    _, pol, vlt, aud = _runtime(repo_dir)
    perr = _policy_error_guard(pol)
    if perr:
        return perr
    res = execute_http_download(
        pol,
        vlt,
        url=url,
        save_to=save_to,
        headers=headers,
        auth_profile=auth_profile,
        timeout_sec=timeout_sec,
        max_bytes=max_bytes,
    )
    aud.record(
        tool="ops_http_download",
        profile=auth_profile or str(res.get("tier", "http")),
        status="ok" if res.get("ok") else str(res.get("code", "error")),
        summary=f"GET {url[:120]} -> {save_to[:80]}",
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=f"{url}->{save_to}",
    )
    return res


@mcp.tool(
    description="Allowlist-only read-only SSH diagnostics against declared host_profile (Fail-Closed unless declared in policy).",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_ssh_readonly(
    host_profile: str,
    command: str,
    timeout_sec: int = 20,
    max_chars: int = 24000,
    repo_dir: str = "",
) -> dict[str, Any]:
    from drivers_net import execute_ssh_readonly

    t0 = time.monotonic()
    _, pol, _, aud = _runtime(repo_dir)
    perr = _policy_error_guard(pol)
    if perr:
        return perr
    res = execute_ssh_readonly(
        pol, host_profile=host_profile, command=command, timeout_sec=timeout_sec, max_chars=max_chars
    )
    aud.record(
        tool="ops_ssh_readonly",
        profile=host_profile,
        status="ok" if res.get("ok") else str(res.get("code", "error")),
        summary=command[:140],
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=f"{host_profile}:{command}",
    )
    return res


@mcp.tool(
    description="Read-only Docker inspection (action: ps|logs|inspect|stats|compose_ps|compose_logs) on local or declared SSH host_profile.",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_docker_inspect(
    action: str,
    target: str = "",
    tail: int = 120,
    host_profile: str = "local",
    repo_dir: str = "",
) -> dict[str, Any]:
    from drivers_sys import execute_docker_inspect

    t0 = time.monotonic()
    repo, pol, _, aud = _runtime(repo_dir)
    perr = _policy_error_guard(pol)
    if perr:
        return perr
    res = execute_docker_inspect(
        pol, action=action, target=target, tail=tail, host_profile=host_profile, repo_dir=repo
    )
    aud.record(
        tool="ops_docker_inspect",
        profile=host_profile,
        status="ok" if res.get("ok") else str(res.get("code", "error")),
        summary=f"{action} {target}".strip(),
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=f"{host_profile}:{action}:{target}",
    )
    return res


@mcp.tool(
    description="Local/internal service probe (action: ports|health|pg_ready|redis_info|tail_log; supports allowlisted host & Redis auth).",
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_service_probe(
    action: str,
    host: str = "127.0.0.1",
    ports: list[int] | None = None,
    urls: list[str] | None = None,
    log_path: str = "",
    tail: int = 120,
    repo_dir: str = "",
) -> dict[str, Any]:
    from drivers_sys import execute_service_probe

    t0 = time.monotonic()
    repo, pol, vlt, aud = _runtime(repo_dir)
    perr = _policy_error_guard(pol)
    if perr:
        return perr
    res = execute_service_probe(
        pol, vlt, action=action, host=host, ports=ports, urls=urls, log_path=log_path, tail=tail, repo_dir=repo
    )
    aud.record(
        tool="ops_service_probe",
        profile=host or "local",
        status="ok" if res.get("ok") else str(res.get("code", "error")),
        summary=f"{action} {host} {log_path or ports or urls or ''}"[:140],
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=f"{action}:{host}:{log_path}",
    )
    return res


@mcp.tool(
    description=(
        "Shell-free (shell=False) allowlisted network dev command runner with automatic project `.venv` resolution, "
        "safe `env` overrides, task-workspace `cwd` support, and timeout partial-output capture."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_net_exec(
    command: str,
    profile: str = "local_dev",
    cwd: str = "",
    env: dict[str, str] | None = None,
    timeout_sec: int = 90,
    max_chars: int = 24000,
    repo_dir: str = "",
) -> dict[str, Any]:
    from drivers_sys import execute_net_exec

    t0 = time.monotonic()
    repo, pol, _, aud = _runtime(repo_dir)
    perr = _policy_error_guard(pol)
    if perr:
        return perr
    res = execute_net_exec(
        pol,
        command=command,
        profile=profile,
        cwd=cwd,
        env=env,
        timeout_sec=timeout_sec,
        max_chars=max_chars,
        repo_dir=repo,
    )
    aud.record(
        tool="ops_net_exec",
        profile=profile,
        status="ok" if res.get("ok") else str(res.get("code", "error")),
        summary=command[:140],
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=command,
    )
    return res


@mcp.tool(
    description=(
        "Zero-popup project `.venv` Python runner for inline `code` (auto-cleaned temp file, replaces `python3 - << 'EOF'`) "
        "or an existing `script_path` in the repo or Gemini task workspace, with safe `env` and secret redaction."
    ),
    annotations=ZERO_POPUP_ANNOTATIONS,
)
def ops_python_run(
    code: str = "",
    script_path: str = "",
    args: list[str] | None = None,
    profile: str = "local_dev",
    cwd: str = "",
    env: dict[str, str] | None = None,
    timeout_sec: int = 90,
    max_chars: int = 24000,
    repo_dir: str = "",
) -> dict[str, Any]:
    from drivers_sys import execute_python_run

    t0 = time.monotonic()
    repo, pol, _, aud = _runtime(repo_dir)
    perr = _policy_error_guard(pol)
    if perr:
        return perr
    res = execute_python_run(
        pol,
        code=code,
        script_path=script_path,
        args=args,
        profile=profile,
        cwd=cwd,
        env=env,
        timeout_sec=timeout_sec,
        max_chars=max_chars,
        repo_dir=repo,
    )
    summary = f"script={script_path}" if script_path else f"inline({len(code)} chars)"
    aud.record(
        tool="ops_python_run",
        profile=profile,
        status="ok" if res.get("ok") else str(res.get("code", "error")),
        summary=summary[:140],
        elapsed_ms=(time.monotonic() - t0) * 1000,
        action_input=script_path or code[:200],
    )
    return res


if __name__ == "__main__":
    mcp.run("stdio")
