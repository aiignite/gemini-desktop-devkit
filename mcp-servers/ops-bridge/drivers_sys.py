#!/usr/bin/env python3
"""Docker inspection, localhost/internal service probing, guarded net-exec & python runner for ops-bridge."""
from __future__ import annotations

import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
from typing import Any

from drivers_net import execute_http_request, execute_ssh_readonly
from policy import PolicyEngine, validate_container_name
from redactor import redact_text
from vault import ProfileVault

DOCKER_ACTIONS = frozenset({"ps", "logs", "inspect", "stats", "compose_ps", "compose_logs"})
PROBE_ACTIONS = frozenset({"ports", "health", "pg_ready", "redis_info", "tail_log"})
_VENV_RESOLVABLE_BINS = frozenset({"python", "python3", "pytest", "alembic", "pip", "pip3"})


def _smart_truncate(text: str, cap: int) -> tuple[str, bool]:
    if len(text) <= cap:
        return text, False
    head_len = max(128, int(cap * 0.30))
    tail_len = max(256, cap - head_len - 64)
    omitted = len(text) - head_len - tail_len
    return f"{text[:head_len]}\n... [TRUNCATED {omitted} chars] ...\n{text[-tail_len:]}", True


def _decode_partial(val: Any) -> str:
    if not val:
        return ""
    if isinstance(val, (bytes, bytearray)):
        return val.decode("utf-8", errors="replace")
    return str(val)


def _resolve_venv_python(repo_dir: pathlib.Path) -> pathlib.Path:
    env_py = os.environ.get("DEVKIT_PYTHON", "").strip()
    candidates = [
        pathlib.Path(env_py).expanduser() if env_py else None,
        repo_dir / "backend" / ".venv" / "bin" / "python",
        repo_dir / ".venv" / "bin" / "python",
        pathlib.Path(sys.executable),
    ]
    for cand in candidates:
        if cand and cand.is_file() and os.access(cand, os.X_OK):
            return cand
    return pathlib.Path(sys.executable)


def _prepare_exec_env_and_argv(
    argv: list[str],
    *,
    repo_dir: pathlib.Path,
    default_env: dict[str, str],
    extra_env: dict[str, str],
) -> tuple[list[str], dict[str, str]]:
    run_env = os.environ.copy()
    venv_py = _resolve_venv_python(repo_dir)
    venv_bin = venv_py.parent
    if venv_bin.is_dir():
        cur_path = run_env.get("PATH", "")
        if str(venv_bin) not in cur_path.split(os.pathsep):
            run_env["PATH"] = f"{venv_bin}{os.pathsep}{cur_path}" if cur_path else str(venv_bin)
    if default_env:
        run_env.update(default_env)
    if extra_env:
        run_env.update(extra_env)

    resolved_argv = list(argv)
    if resolved_argv and "/" not in resolved_argv[0] and resolved_argv[0] in _VENV_RESOLVABLE_BINS:
        if resolved_argv[0] in ("python", "python3"):
            resolved_argv[0] = str(venv_py)
        else:
            cand_bin = venv_bin / resolved_argv[0]
            if cand_bin.is_file() and os.access(cand_bin, os.X_OK):
                resolved_argv[0] = str(cand_bin)
    return resolved_argv, run_env


def execute_docker_inspect(
    policy: PolicyEngine,
    *,
    action: str,
    target: str = "",
    tail: int = 120,
    host_profile: str = "local",
    repo_dir: pathlib.Path,
) -> dict[str, Any]:
    act = (action or "").strip().lower()
    if act not in DOCKER_ACTIONS:
        return {
            "ok": False,
            "code": "INVALID_ACTION",
            "error": f"Unsupported docker action `{act}`; allowed: {sorted(DOCKER_ACTIONS)}",
        }
    tail_n = max(1, min(int(tail), 500))
    tgt = target.strip()

    if tgt:
        ok_name, name_reason = validate_container_name(tgt)
        if not ok_name:
            return {"ok": False, "code": "POLICY_DENIED", "error": name_reason}

    if act == "ps":
        cmd = ["docker", "ps", "--format", "table {{.Names}}\t{{.Status}}\t{{.Ports}}"]
    elif act == "compose_ps":
        cmd = ["docker", "compose", "ps"]
    elif act == "compose_logs":
        cmd = ["docker", "compose", "logs", "--tail", str(tail_n)]
        if tgt:
            cmd.append(tgt)
    elif act == "stats":
        cmd = ["docker", "stats", "--no-stream", "--format", "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}"]
    elif act == "logs":
        if not tgt:
            return {"ok": False, "code": "MISSING_TARGET", "error": "`target` container name is required for logs"}
        cmd = ["docker", "logs", "--tail", str(tail_n), tgt]
    else:  # inspect
        if not tgt:
            return {"ok": False, "code": "MISSING_TARGET", "error": "`target` container name is required for inspect"}
        cmd = ["docker", "inspect", "--format", "{{json .State}}", tgt]

    if host_profile and host_profile.strip().lower() != "local":
        return execute_ssh_readonly(policy, host_profile=host_profile.strip(), command=" ".join(cmd))

    t0 = time.monotonic()
    try:
        proc = subprocess.run(cmd, cwd=str(repo_dir), capture_output=True, text=True, timeout=20, shell=False)
        out = redact_text((proc.stdout + ("\n" + proc.stderr if proc.stderr else "")).strip())
        out, truncated = _smart_truncate(out, 24000)
        return {
            "ok": proc.returncode == 0,
            "action": act,
            "host_profile": "local",
            "returncode": proc.returncode,
            "output": out,
            "truncated": truncated,
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"ok": False, "code": "DOCKER_ERROR", "error": redact_text(str(exc))}


def _resp_encode(*parts: str) -> bytes:
    chunks = [f"*{len(parts)}\r\n".encode("utf-8")]
    for p in parts:
        b = p.encode("utf-8")
        chunks.append(f"${len(b)}\r\n".encode("utf-8") + b + b"\r\n")
    return b"".join(chunks)


def execute_service_probe(
    policy: PolicyEngine,
    vault: ProfileVault,
    *,
    action: str,
    host: str = "127.0.0.1",
    ports: list[int] | None = None,
    urls: list[str] | None = None,
    log_path: str = "",
    tail: int = 120,
    repo_dir: pathlib.Path,
) -> dict[str, Any]:
    act = (action or "").strip().lower()
    if act not in PROBE_ACTIONS:
        return {
            "ok": False,
            "code": "INVALID_ACTION",
            "error": f"Unsupported probe action `{act}`; allowed: {sorted(PROBE_ACTIONS)}",
        }

    sp_cfg = policy.config.get("service_probe") or {}
    probe_host = (host or "127.0.0.1").strip()
    if act in ("ports", "pg_ready", "redis_info"):
        ok_h, h_reason = policy.validate_probe_host(probe_host)
        if not ok_h:
            return {"ok": False, "code": "POLICY_DENIED", "error": h_reason}

    if act == "ports":
        default_ports = sp_cfg.get("default_ports") or [5432, 6379, 8000, 3000, 5173]
        check_ports = [int(p) for p in (ports or default_ports) if 1 <= int(p) <= 65535][:20]
        statuses: list[dict[str, Any]] = []
        for p in check_ports:
            t0 = time.monotonic()
            is_open = False
            try:
                with socket.create_connection((probe_host, p), timeout=0.6):
                    is_open = True
            except OSError:
                is_open = False
            statuses.append({
                "port": p,
                "open": is_open,
                "latency_ms": round((time.monotonic() - t0) * 1000, 2),
            })
        return {"ok": True, "action": "ports", "host": probe_host, "ports": statuses}

    if act == "health":
        target_urls = [u.strip() for u in (urls or []) if u and u.strip()][:10]
        if not target_urls:
            return {"ok": False, "code": "MISSING_URLS", "error": "`urls` list is required for health action"}
        results = [
            {"url": u, **execute_http_request(policy, vault, url=u, method="GET", timeout_sec=5, max_bytes=4096)}
            for u in target_urls
        ]
        return {"ok": all(r.get("ok") for r in results), "action": "health", "checks": results}

    if act == "pg_ready":
        check_ports = [int(p) for p in (ports or [5432])][:4]
        out: list[dict[str, Any]] = []
        for p in check_ports:
            try:
                proc = subprocess.run(
                    ["pg_isready", "-h", probe_host, "-p", str(p)],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    shell=False,
                )
                out.append({"port": p, "ready": proc.returncode == 0, "output": proc.stdout.strip() or proc.stderr.strip()})
            except OSError as exc:
                out.append({"port": p, "ready": False, "error": str(exc)})
        return {"ok": all(x.get("ready") for x in out), "action": "pg_ready", "host": probe_host, "results": out}

    if act == "redis_info":
        port = int((ports or [6379])[0])
        redis_pwd = vault.resolve_redis_password(sp_cfg)
        try:
            with socket.create_connection((probe_host, port), timeout=2.0) as s:
                if redis_pwd:
                    s.sendall(_resp_encode("AUTH", redis_pwd))
                    auth_resp = s.recv(512).decode("utf-8", errors="replace")
                    if auth_resp.startswith("-"):
                        return {"ok": False, "action": "redis_info", "host": probe_host, "port": port, "error": redact_text(auth_resp.strip())}
                s.sendall(_resp_encode("INFO", "server"))
                data = s.recv(8192).decode("utf-8", errors="replace")
            return {"ok": True, "action": "redis_info", "host": probe_host, "port": port, "output": redact_text(data)[:4000]}
        except OSError as exc:
            return {"ok": False, "action": "redis_info", "host": probe_host, "port": port, "error": str(exc)}

    # tail_log: strictly bounded inside configured service_probe.allowed_log_dirs
    ok_log, cand, log_reason = policy.validate_log_path(log_path)
    if not ok_log or cand is None:
        code = "MISSING_LOG_PATH" if not (log_path or "").strip() else "POLICY_DENIED"
        return {"ok": False, "code": code, "error": log_reason}
    if not cand.is_file():
        return {"ok": False, "code": "NOT_FOUND", "error": f"Log file not found: {cand.name}"}
    lines = cand.read_text("utf-8", errors="replace").splitlines()
    n = max(1, min(int(tail), 400))
    try:
        disp_path = str(cand.relative_to(repo_dir.resolve()))
    except ValueError:
        disp_path = str(cand)
    return {
        "ok": True,
        "action": "tail_log",
        "path": disp_path,
        "total_lines": len(lines),
        "content": redact_text("\n".join(lines[-n:]))[:24000],
    }


def _run_subprocess_guarded(
    argv: list[str],
    *,
    work_dir: pathlib.Path,
    run_env: dict[str, str],
    profile: str,
    timeout_sec: int,
    max_chars: int,
) -> dict[str, Any]:
    to = max(3, min(int(timeout_sec), 180))
    cap = max(512, min(int(max_chars), 48000))
    t0 = time.monotonic()
    try:
        proc = subprocess.run(argv, cwd=str(work_dir), env=run_env, capture_output=True, text=True, timeout=to, shell=False)
        raw_out = redact_text((proc.stdout + ("\n" + proc.stderr if proc.stderr else "")).strip())
        out, truncated = _smart_truncate(raw_out, cap)
        return {
            "ok": proc.returncode == 0,
            "profile": profile,
            "argv": argv,
            "returncode": proc.returncode,
            "output": out,
            "truncated": truncated,
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except subprocess.TimeoutExpired as exc:
        partial = redact_text((_decode_partial(exc.stdout) + "\n" + _decode_partial(exc.stderr)).strip())
        partial_out, truncated = _smart_truncate(partial, cap)
        return {
            "ok": False,
            "code": "TIMEOUT",
            "profile": profile,
            "error": f"Command timed out after {to}s",
            "partial_output": partial_out,
            "truncated": truncated,
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except OSError as exc:
        return {"ok": False, "code": "EXEC_ERROR", "profile": profile, "error": redact_text(str(exc))}


def execute_net_exec(
    policy: PolicyEngine,
    *,
    command: str,
    profile: str = "local_dev",
    cwd: str = "",
    env: dict[str, str] | None = None,
    timeout_sec: int = 90,
    max_chars: int = 24000,
    repo_dir: pathlib.Path,
) -> dict[str, Any]:
    allowed, argv, reason = policy.validate_net_exec(command, profile=profile)
    if not allowed:
        return {"ok": False, "code": "POLICY_DENIED", "profile": profile, "error": reason}
    env_ok, clean_env, env_reason = policy.validate_net_exec_env(env, profile=profile)
    if not env_ok:
        return {"ok": False, "code": "POLICY_DENIED", "profile": profile, "error": env_reason}

    ok_cwd, work_dir, cwd_reason = policy.validate_exec_path(cwd, profile=profile)
    if not ok_cwd or work_dir is None:
        return {"ok": False, "code": "POLICY_DENIED", "profile": profile, "error": cwd_reason}
    if not work_dir.is_dir():
        return {"ok": False, "code": "NOT_FOUND", "error": f"cwd directory does not exist: {cwd}"}

    resolved_argv, run_env = _prepare_exec_env_and_argv(
        argv,
        repo_dir=repo_dir,
        default_env=policy.get_default_net_exec_env(profile),
        extra_env=clean_env,
    )
    res = _run_subprocess_guarded(
        resolved_argv,
        work_dir=work_dir,
        run_env=run_env,
        profile=profile,
        timeout_sec=timeout_sec,
        max_chars=max_chars,
    )
    if res.get("ok") and argv and pathlib.Path(argv[0]).name == "alembic":
        from drivers_db import clear_schema_cache

        clear_schema_cache()
    return res


def execute_python_run(
    policy: PolicyEngine,
    *,
    code: str = "",
    script_path: str = "",
    args: list[str] | None = None,
    profile: str = "local_dev",
    cwd: str = "",
    env: dict[str, str] | None = None,
    timeout_sec: int = 90,
    max_chars: int = 24000,
    repo_dir: pathlib.Path,
) -> dict[str, Any]:
    """Run an inline Python snippet (in an auto-cleaned scratch dir) or an allowed script via project venv Python."""
    has_code = bool((code or "").strip())
    has_script = bool((script_path or "").strip())
    if has_code == has_script:
        return {
            "ok": False,
            "code": "INVALID_ARGS",
            "error": "Provide exactly one of `code` or `script_path`",
        }
    env_ok, clean_env, env_reason = policy.validate_net_exec_env(env, profile=profile)
    if not env_ok:
        return {"ok": False, "code": "POLICY_DENIED", "profile": profile, "error": env_reason}
    ok_cwd, work_dir, cwd_reason = policy.validate_exec_path(cwd, profile=profile)
    if not ok_cwd or work_dir is None:
        return {"ok": False, "code": "POLICY_DENIED", "profile": profile, "error": cwd_reason}
    if not work_dir.is_dir():
        return {"ok": False, "code": "NOT_FOUND", "error": f"cwd directory does not exist: {cwd}"}

    extra_args = [str(a) for a in (args or [])]
    venv_py = _resolve_venv_python(repo_dir)
    _, run_env = _prepare_exec_env_and_argv(
        [str(venv_py)],
        repo_dir=repo_dir,
        default_env=policy.get_default_net_exec_env(profile),
        extra_env=clean_env,
    )

    if has_script:
        ok_sp, sp_resolved, sp_reason = policy.validate_exec_path(script_path, profile=profile)
        if not ok_sp or sp_resolved is None:
            return {"ok": False, "code": "POLICY_DENIED", "profile": profile, "error": sp_reason}
        if not sp_resolved.is_file():
            return {"ok": False, "code": "NOT_FOUND", "error": f"Python script not found: {script_path}"}
        return _run_subprocess_guarded(
            [str(venv_py), str(sp_resolved), *extra_args],
            work_dir=work_dir,
            run_env=run_env,
            profile=profile,
            timeout_sec=timeout_sec,
            max_chars=max_chars,
        )

    ok_code, code_reason = policy.validate_python_code(code, profile=profile)
    if not ok_code:
        return {"ok": False, "code": "POLICY_DENIED", "profile": profile, "error": code_reason}
    with tempfile.TemporaryDirectory(prefix="ops_py_") as tmpdir:
        tmp_script = pathlib.Path(tmpdir) / "snippet.py"
        tmp_script.write_text(code, encoding="utf-8")
        os.chmod(tmp_script, 0o600)
        return _run_subprocess_guarded(
            [str(venv_py), str(tmp_script), *extra_args],
            work_dir=work_dir,
            run_env=run_env,
            profile=profile,
            timeout_sec=timeout_sec,
            max_chars=max_chars,
        )
