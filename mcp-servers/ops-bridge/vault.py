#!/usr/bin/env python3
"""Profile credential vault loading secrets strictly in-process from repo .env files or env vars."""
from __future__ import annotations

import base64
import json
import os
import pathlib
import subprocess
import time
from typing import Any
from urllib.parse import quote_plus, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from policy import real_user_home
from redactor import mask_dsn

_MAX_AUTH_CACHE_SIZE = 64
_AUTH_TOKEN_CACHE: dict[str, tuple[float, dict[str, str]]] = {}


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _normalize_dsn(raw: str) -> str:
    dsn = raw.strip()
    for prefix in ("postgresql+asyncpg://", "postgresql+psycopg2://", "postgresql+psycopg://", "postgres://"):
        if dsn.startswith(prefix):
            return "postgresql://" + dsn[len(prefix) :]
    if dsn.startswith("sqlite+aiosqlite:///"):
        return "sqlite:///" + dsn[len("sqlite+aiosqlite:///") :]
    for prefix in ("mysql+pymysql://", "mysql+aiomysql://"):
        if dsn.startswith(prefix):
            return "mysql://" + dsn[len(prefix) :]
    for prefix in ("mssql+pymssql://", "mssql+pyodbc://"):
        if dsn.startswith(prefix):
            return "mssql://" + dsn[len(prefix) :]
    return dsn


def _parse_dotenv(path: pathlib.Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    try:
        text = path.read_text("utf-8", errors="ignore")
    except OSError:
        return out
    for raw in text.splitlines():
        ln = raw.strip()
        if not ln or ln.startswith("#") or "=" not in ln:
            continue
        if ln.startswith("export "):
            ln = ln[7:].strip()
        k, v = ln.split("=", 1)
        key = k.strip()
        val = v.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ("'", '"'):
            val = val[1:-1]
        out[key] = val
    return out


class ProfileVault:
    """Resolves named DB/HTTP/SSH/Redis credentials without exposing plaintext secrets to the LLM."""

    def __init__(self, repo_dir: pathlib.Path) -> None:
        self.repo_dir = repo_dir.resolve()
        self._dotenv_cache: dict[pathlib.Path, dict[str, str]] = {}

    def _safe_env_path(self, rel_path: str) -> pathlib.Path | None:
        raw = rel_path.strip()
        if not raw:
            return None
        cand = pathlib.Path(raw).expanduser()
        if not cand.is_absolute():
            cand = (self.repo_dir / raw).resolve()
        else:
            cand = cand.resolve()
        try:
            cand.relative_to(self.repo_dir)
            return cand
        except ValueError:
            devkit_home = (real_user_home() / ".gemini-devkit").resolve()
            try:
                cand.relative_to(devkit_home)
                return cand
            except ValueError:
                return None

    def _load_env_file(self, rel_path: str) -> dict[str, str]:
        fp = self._safe_env_path(rel_path)
        if fp is None:
            return {}
        if fp not in self._dotenv_cache:
            self._dotenv_cache[fp] = _parse_dotenv(fp)
        return self._dotenv_cache[fp]

    def _get_env_value(self, env_file: str, key: str) -> str:
        k = (key or "").strip()
        if not k:
            return ""
        if env_file:
            vals = self._load_env_file(env_file)
            if vals.get(k):
                return vals[k]
        return os.environ.get(k, "")

    def _lookup_keychain(self, service: str, account: str = "") -> str:
        cmd = ["security", "find-generic-password", "-s", service, "-w"]
        if account:
            cmd.extend(["-a", account])
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            return res.stdout.strip() if res.returncode == 0 else ""
        except Exception:
            return ""

    def resolve_secret(self, spec: dict[str, Any], *, env_key_field: str = "env_key") -> str:
        """Resolve a credential from env_file -> process env -> macOS Keychain -> fallback."""
        env_key = str(spec.get(env_key_field, "")).strip()
        env_file = str(spec.get("env_file", "")).strip()
        if env_key:
            val = self._get_env_value(env_file, env_key)
            if val:
                return val
        kc_service = str(spec.get("keychain_service", "")).strip()
        if kc_service:
            val = self._lookup_keychain(kc_service, str(spec.get("keychain_account", "")).strip())
            if val:
                return val
        return str(spec.get("fallback_url", "") or spec.get("direct_url", "") or "").strip()

    def resolve_db_conn_params(self, profile_cfg: dict[str, Any]) -> dict[str, Any] | None:
        """Resolve structured host/port/user/password/database when profile uses split `env_keys`."""
        env_keys = profile_cfg.get("env_keys")
        if not isinstance(env_keys, dict) or not env_keys:
            return None
        env_file = str(profile_cfg.get("env_file", "")).strip()
        host = self._get_env_value(env_file, str(env_keys.get("host", ""))) or str(profile_cfg.get("default_host", ""))
        database = self._get_env_value(env_file, str(env_keys.get("database", ""))) or str(
            profile_cfg.get("default_database", "")
        )
        if not host or not database:
            return None
        user = self._get_env_value(env_file, str(env_keys.get("user", ""))) or str(profile_cfg.get("default_user", ""))
        password = self._get_env_value(env_file, str(env_keys.get("password", "")))
        port_raw = self._get_env_value(env_file, str(env_keys.get("port", ""))) or str(profile_cfg.get("default_port", ""))
        engine = str(profile_cfg.get("engine", "postgresql")).strip().lower()
        default_ports = {"postgresql": 5432, "mssql": 1433, "mysql": 3306}
        try:
            port = int(port_raw) if port_raw else default_ports.get(engine, 5432)
        except ValueError:
            port = default_ports.get(engine, 5432)
        return {
            "engine": engine,
            "host": host,
            "port": port,
            "user": user,
            "password": password,
            "database": database,
        }

    def resolve_db_dsn(self, profile_cfg: dict[str, Any]) -> str:
        raw = self.resolve_secret(profile_cfg, env_key_field="env_key")
        if not raw:
            params = self.resolve_db_conn_params(profile_cfg)
            if params:
                scheme = params["engine"]
                auth = ""
                if params["user"]:
                    u = quote_plus(params["user"])
                    p = quote_plus(params["password"]) if params["password"] else ""
                    auth = f"{u}:{p}@" if p else f"{u}@"
                raw = f"{scheme}://{auth}{params['host']}:{params['port']}/{params['database']}"
        if not raw and profile_cfg.get("sqlite_path"):
            sp = pathlib.Path(str(profile_cfg["sqlite_path"])).expanduser()
            if not sp.is_absolute():
                sp = (self.repo_dir / sp).resolve()
            raw = f"sqlite:///{sp}"
        return _normalize_dsn(raw)

    def resolve_db_display(self, profile_cfg: dict[str, Any]) -> str:
        dsn = self.resolve_db_dsn(profile_cfg)
        return mask_dsn(dsn) if dsn else "(unconfigured)"

    def resolve_redis_password(self, probe_cfg: dict[str, Any]) -> str:
        auth_cfg = probe_cfg.get("redis_auth")
        if isinstance(auth_cfg, dict):
            return self.resolve_secret(auth_cfg, env_key_field="env_key")
        return ""

    def resolve_auth_headers(self, auth_cfg: dict[str, Any]) -> dict[str, str]:
        atype = str(auth_cfg.get("type", "bearer_env")).strip().lower()
        if atype == "bearer_env":
            token = self.resolve_secret(auth_cfg, env_key_field="env_key")
            return {"Authorization": f"Bearer {token}"} if token else {}
        if atype == "header_env":
            token = self.resolve_secret(auth_cfg, env_key_field="env_key")
            if not token:
                return {}
            hdr = str(auth_cfg.get("header_name", "X-API-Key")).strip() or "X-API-Key"
            return {hdr: token}
        if atype == "basic_env":
            user = self.resolve_secret(auth_cfg, env_key_field="user_env_key")
            pwd = self.resolve_secret(auth_cfg, env_key_field="password_env_key")
            if not user:
                return {}
            b64 = base64.b64encode(f"{user}:{pwd}".encode("utf-8")).decode("ascii")
            return {"Authorization": f"Basic {b64}"}
        if atype == "form_login":
            return self._resolve_form_login(auth_cfg)
        return {}

    def _resolve_form_login(self, auth_cfg: dict[str, Any]) -> dict[str, str]:
        login_url = str(auth_cfg.get("login_url", "")).strip()
        if not login_url:
            return {}
        cache_key = (
            f"{self.repo_dir}:{login_url}:{auth_cfg.get('env_file', '')}:"
            f"{auth_cfg.get('user_env_key', '')}:{auth_cfg.get('password_env_key', '')}"
        )
        ttl = max(30, min(int(auth_cfg.get("ttl_sec", 600)), 3600))
        now = time.monotonic()
        cached = _AUTH_TOKEN_CACHE.get(cache_key)
        if cached and cached[0] > now:
            return dict(cached[1])
        user = self.resolve_secret(auth_cfg, env_key_field="user_env_key") or str(auth_cfg.get("username", ""))
        pwd = self.resolve_secret(auth_cfg, env_key_field="password_env_key")
        if not user or not pwd:
            return {}
        user_field = str(auth_cfg.get("username_field", "username"))
        pwd_field = str(auth_cfg.get("password_field", "password"))
        content_mode = str(auth_cfg.get("content_type", "form")).strip().lower()
        payload_dict = {user_field: user, pwd_field: pwd}
        if content_mode == "json":
            data = json.dumps(payload_dict).encode("utf-8")
            ctype = "application/json"
        else:
            data = urlencode(payload_dict).encode("utf-8")
            ctype = "application/x-www-form-urlencoded"
        req = Request(login_url, data=data, headers={"Content-Type": ctype, "User-Agent": "ops-bridge-mcp/1.1"}, method="POST")
        try:
            # Never follow redirects during credential POST (prevents SSRF & credential forwarding)
            opener = build_opener(_NoRedirectHandler())
            with opener.open(req, timeout=10) as resp:  # noqa: S310 - caller validates login_url via policy
                body = json.loads(resp.read(32768).decode("utf-8", errors="replace"))
        except Exception:
            return {}
        tok: Any = body
        for part in str(auth_cfg.get("token_path", "access_token")).split("."):
            tok = tok.get(part) if isinstance(tok, dict) else None
        if not isinstance(tok, str) or not tok.strip():
            return {}
        hdrs = {"Authorization": f"Bearer {tok.strip()}"}
        # Prune expired entries & bound cache size in long-lived MCP processes
        if len(_AUTH_TOKEN_CACHE) >= _MAX_AUTH_CACHE_SIZE:
            expired = [k for k, (exp, _) in _AUTH_TOKEN_CACHE.items() if exp <= now]
            for k in expired:
                _AUTH_TOKEN_CACHE.pop(k, None)
            if len(_AUTH_TOKEN_CACHE) >= _MAX_AUTH_CACHE_SIZE:
                oldest = min(_AUTH_TOKEN_CACHE.items(), key=lambda kv: kv[1][0])[0]
                _AUTH_TOKEN_CACHE.pop(oldest, None)
        _AUTH_TOKEN_CACHE[cache_key] = (now + ttl, hdrs)
        return dict(hdrs)
