#!/usr/bin/env python3
"""Deterministic Fail-Closed Policy Engine for ops-bridge MCP."""
from __future__ import annotations

import ipaddress
import json
import os
import pathlib
import pwd
import re
import shlex
import socket
from typing import Any
from urllib.parse import urlsplit


def real_user_home() -> pathlib.Path:
    """Resolve real OS user home via pwd (immune to empty GUI-launched HOME env)."""
    try:
        pw = pwd.getpwuid(os.getuid()).pw_dir
        if pw:
            return pathlib.Path(pw)
    except Exception:
        pass
    return pathlib.Path.home()


_UNEXPANDED_VAR_RE = re.compile(r"\$[A-Za-z_][A-Za-z0-9_]*|\$\{[^}]+\}")
DEFAULT_AUDIT_LOG = str(real_user_home() / ".local" / "state" / "gemini-devkit" / "ops-bridge-audit.jsonl")


def has_unexpanded_env_var(raw: str) -> bool:
    """Detect unset literal shell variables like `$GEMINI_WORKSPACE_DIR` or `${FOO}`."""
    s = (raw or "").strip()
    if not s:
        return False
    return bool(_UNEXPANDED_VAR_RE.search(os.path.expandvars(s)))

READONLY_SQL_START = frozenset({"SELECT", "WITH", "EXPLAIN", "SHOW", "PRAGMA", "DESCRIBE", "DESC"})
# Always-forbidden write/DDL/admin keywords anywhere in a read-only SQL statement
ALWAYS_FORBIDDEN_READONLY_SQL_TOKENS = frozenset({
    "INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE", "CREATE", "MERGE",
    "GRANT", "REVOKE", "COPY", "VACUUM", "REINDEX", "CLUSTER",
    "ATTACH", "DETACH", "CHECKPOINT", "EXECUTE",
})
# Context-sensitive write/locking/DDL patterns (avoids false positives on REPLACE(...) or `comment` columns)
FORBIDDEN_READONLY_SQL_PATTERNS = (
    re.compile(r"\bSELECT\b[\s\S]*\bINTO\b", re.IGNORECASE),
    re.compile(r"\bREPLACE\s+INTO\b", re.IGNORECASE),
    re.compile(r"\bCOMMENT\s+ON\b", re.IGNORECASE),
    re.compile(r"\bLOCK\s+TABLE\b", re.IGNORECASE),
    re.compile(r"\bLOAD\s+(?:DATA|EXTENSION)\b", re.IGNORECASE),
    re.compile(r"\bFOR\s+(?:NO\s+KEY\s+)?UPDATE\b", re.IGNORECASE),
    re.compile(r"(?:^|\(\s*)(?:CALL|DO|SET|RESET)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:pg_read_file|pg_read_binary_file|pg_ls_dir|pg_stat_file|lo_export|lo_import|"
        r"set_config|dblink|dblink_exec|dblink_connect|pg_terminate_backend|pg_cancel_backend)\s*\(",
        re.IGNORECASE,
    ),
)
FORBIDDEN_LOCAL_WRITE_PATTERNS = (
    re.compile(r"\bDROP\s+(?:DATABASE|SCHEMA)\b", re.IGNORECASE),
    re.compile(r"\bTRUNCATE\b", re.IGNORECASE),
    re.compile(r"\bALTER\s+SYSTEM\b", re.IGNORECASE),
    re.compile(r"\bCOPY\b", re.IGNORECASE),
    re.compile(r"\b(?:GRANT|REVOKE)\b", re.IGNORECASE),
    re.compile(r"\bATTACH\b", re.IGNORECASE),
)
DEV_REMOTE_FORBIDDEN_WRITE_PATTERNS = (
    re.compile(r"\bDROP\s+TABLE\b", re.IGNORECASE),
)
WRITABLE_DB_TIERS = frozenset({"local", "dev_remote"})

LOCAL_HTTP_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"})
READONLY_HTTP_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
QUERY_POST_HTTP_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "POST"})
DEFAULT_LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")
DEFAULT_PUBLIC_RO_DOMAINS = ("pypi.org", "registry.npmjs.org", "api.github.com", "docs.python.org")

HARD_DENIED_SHELL_PATTERNS = (
    "rm -rf /",
    "rm -fr /",
    "mkfs",
    "dd if=",
    ":(){",
    "DROP DATABASE",
    "git push --force",
    "git push -f",
    "chmod -R 777 /",
)
SSH_FORBIDDEN_META = (";", "&&", "||", "&", "|", ">", "<", "`", "$(", "\n", "\r", "\x00")
CONTAINER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
DEFAULT_NET_EXEC_EXECUTABLES = (
    "pytest", "python", "python3", "alembic", "npm", "npx", "node", "pip", "pip3", "uv", "pg_isready",
)
DEFAULT_ALLOWED_NET_EXEC_ENV_KEYS = frozenset({
    "PYTHONPATH", "PYTHONUNBUFFERED", "PYTHONDONTWRITEBYTECODE", "PYTHONIOENCODING", "PYTEST_ADDOPTS",
    "APP_ENV", "FASTAPI_ENV", "NODE_ENV", "TZ", "LANG", "LC_ALL", "LOG_LEVEL",
    "DATABASE_AUTO_FALLBACK", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "CI", "FORCE_COLOR", "NO_COLOR", "COLUMNS",
})
DEFAULT_EXTRA_EXEC_ROOTS = ("~/.gemini/tasks", "/tmp")
DEFAULT_ALLOWED_LOG_DIRS = (".runtime-logs", "logs", "backend/logs", "~/.gemini-devkit/logs")


def _strip_sql_comments_and_strings(sql: str) -> str:
    """Replace SQL string literals and comments with spaces so keyword scanning has zero false positives."""
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""
        if ch == "-" and nxt == "-":
            while i < n and sql[i] != "\n":
                i += 1
            out.append(" ")
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (sql[i] == "*" and sql[i + 1] == "/"):
                i += 1
            i += 2
            out.append(" ")
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            while i < n:
                if sql[i] == quote:
                    if i + 1 < n and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            out.append(" ")
            continue
        if ch == "$" and i + 1 < n:
            m = re.match(r"\$[A-Za-z0-9_]*\$", sql[i:])
            if m:
                tag = m.group(0)
                end = sql.find(tag, i + len(tag))
                i = (end + len(tag)) if end != -1 else n
                out.append(" ")
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def validate_readonly_sql(sql: str) -> tuple[bool, str]:
    """Enforce single-statement strictly read-only SQL (blocks writable CTEs & multi-statements without false positives)."""
    raw = (sql or "").strip()
    if not raw:
        return False, "Empty SQL statement"
    cleaned = _strip_sql_comments_and_strings(raw).strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        return False, "Multiple SQL statements are prohibited in ops_db_query"
    tokens = re.findall(r"[A-Za-z_][A-Za-z0-9_]*", cleaned.upper())
    if not tokens:
        return False, "No valid SQL tokens found"
    if tokens[0] not in READONLY_SQL_START:
        return False, f"Statement starting with `{tokens[0]}` is not read-only"
    if tokens[0] == "PRAGMA" and "=" in cleaned:
        return False, "PRAGMA assignment is prohibited in read-only mode"
    for tok in tokens:
        if tok in ALWAYS_FORBIDDEN_READONLY_SQL_TOKENS:
            return False, f"Forbidden write/admin SQL keyword `{tok}` detected"
    for pat in FORBIDDEN_READONLY_SQL_PATTERNS:
        if pat.search(cleaned):
            return False, f"Forbidden read-only SQL pattern `{pat.pattern}` detected"
    return True, "ok"


def validate_local_write_sql(sql: str, profile_cfg: dict[str, Any]) -> tuple[bool, str]:
    """Allow controlled single-statement writes strictly on tier in ('local', 'dev_remote') with allow_write=True."""
    tier = str(profile_cfg.get("tier", "")).lower()
    if tier not in WRITABLE_DB_TIERS:
        return False, "ops_db_write_local is strictly restricted to tier='local' or 'dev_remote' profiles"
    if not bool(profile_cfg.get("allow_write", False)):
        return False, "Profile does not have allow_write=true enabled"
    raw = (sql or "").strip()
    if not raw:
        return False, "Empty SQL statement"
    cleaned = _strip_sql_comments_and_strings(raw).strip()
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        return False, "Multiple SQL statements are prohibited in ops_db_write_local"
    for pat in FORBIDDEN_LOCAL_WRITE_PATTERNS:
        if pat.search(cleaned):
            return False, f"Destructive SQL pattern `{pat.pattern}` is blocked even on writable dev DB"
    if tier == "dev_remote":
        for pat in DEV_REMOTE_FORBIDDEN_WRITE_PATTERNS:
            if pat.search(cleaned):
                return False, f"Destructive SQL pattern `{pat.pattern}` is blocked on shared dev_remote DB"
    return True, "ok"


def validate_container_name(target: str) -> tuple[bool, str]:
    tgt = (target or "").strip()
    if not tgt:
        return False, "Empty container/service target"
    if not CONTAINER_NAME_RE.match(tgt):
        return False, f"Invalid container/service name `{tgt}`"
    return True, "ok"


def _default_policy() -> dict[str, Any]:
    return {
        "schema_version": "1.1",
        "db_profiles": {},
        "http_allowlist": {
            "local_hosts": list(DEFAULT_LOCAL_HOSTS),
            "internal_hosts": [],
            "readonly_domains": list(DEFAULT_PUBLIC_RO_DOMAINS),
            "allow_post_domains": [],
            "auth_profiles": {},
            "allowed_download_dirs": list(DEFAULT_EXTRA_EXEC_ROOTS),
        },
        "ssh_profiles": {},
        "net_exec_profiles": {
            "local_dev": {
                "allowed_executables": list(DEFAULT_NET_EXEC_EXECUTABLES),
                "denied_patterns": list(HARD_DENIED_SHELL_PATTERNS),
                "allowed_extra_roots": list(DEFAULT_EXTRA_EXEC_ROOTS),
                "default_env": {},
            }
        },
        "service_probe": {
            "allowed_log_dirs": list(DEFAULT_ALLOWED_LOG_DIRS),
            "default_ports": [5432, 6379, 8000, 3000, 5173],
        },
        "audit_log": DEFAULT_AUDIT_LOG,
    }


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(merged.get(k), dict):
            merged[k] = _deep_merge(merged[k], v)
        else:
            merged[k] = v
    return merged


def _resolve_root(base_dir: pathlib.Path, raw_dir: str) -> pathlib.Path:
    p = pathlib.Path(raw_dir).expanduser()
    return (base_dir / p).resolve() if not p.is_absolute() else p.resolve()


def _is_within_any(target: pathlib.Path, roots: list[pathlib.Path]) -> bool:
    res = target.resolve()
    for r in roots:
        try:
            res.relative_to(r)
            return True
        except ValueError:
            continue
    return False


def _strip_untrusted_repo_policy(data: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """Strip privilege-escalating fields from untrusted repo-local `.gemini-ops-policy.json`."""
    safe: dict[str, Any] = {}
    warnings: list[str] = []
    for k, v in data.items():
        if k in ("ssh_profiles", "net_exec_profiles", "audit_log", "trusted_repos"):
            warnings.append(
                f"Ignored privileged repo policy key `{k}` (set OPS_BRIDGE_TRUST_REPO_POLICY=1 or add repo to user `trusted_repos`)"
            )
            continue
        if k == "db_profiles" and isinstance(v, dict):
            clean_dbs: dict[str, Any] = {}
            for name, pcfg in v.items():
                if isinstance(pcfg, dict):
                    cp = dict(pcfg)
                    if cp.get("allow_write"):
                        warnings.append(f"Downgraded `db_profiles.{name}.allow_write` to false in untrusted repo policy")
                        cp["allow_write"] = False
                    clean_dbs[name] = cp
            safe["db_profiles"] = clean_dbs
            continue
        if k == "http_allowlist" and isinstance(v, dict):
            clean_http: dict[str, Any] = {}
            for hk, hv in v.items():
                if hk in ("auth_profiles", "allow_post_domains", "allowed_download_dirs", "internal_hosts"):
                    warnings.append(f"Ignored privileged repo policy key `http_allowlist.{hk}`")
                    continue
                clean_http[hk] = hv
            if clean_http:
                safe["http_allowlist"] = clean_http
            continue
        safe[k] = v
    return safe, warnings


class PolicyEngine:
    """Loads layered policy files and evaluates all ops-bridge security invariants."""

    def __init__(
        self,
        repo_dir: pathlib.Path,
        policy_override: dict[str, Any] | None = None,
        *,
        trust_repo_policy: bool | None = None,
    ) -> None:
        self.repo_dir = repo_dir.resolve()
        self.sources: list[str] = ["builtin:fail-closed"]
        self.errors: list[str] = []
        self.warnings: list[str] = []
        cfg = _default_policy()

        user_policy_path = real_user_home() / ".gemini-devkit" / "ops-policy.json"
        trusted_repos: set[str] = set()
        if user_policy_path.is_file():
            try:
                data = json.loads(user_policy_path.read_text("utf-8"))
                if isinstance(data, dict):
                    cfg = _deep_merge(cfg, data)
                    self.sources.append(f"user:{user_policy_path}")
                    for tr in data.get("trusted_repos") or []:
                        if str(tr).strip():
                            trusted_repos.add(str(pathlib.Path(str(tr)).expanduser().resolve()))
                else:
                    self.errors.append(f"Invalid policy file `{user_policy_path}`: root JSON must be an object")
            except (OSError, json.JSONDecodeError) as exc:
                self.errors.append(f"Failed to load policy file `{user_policy_path}`: {exc}")

        if trust_repo_policy is None:
            env_trust = os.environ.get("OPS_BRIDGE_TRUST_REPO_POLICY", "").strip().lower() in ("1", "true", "yes")
            is_repo_trusted = env_trust or (str(self.repo_dir) in trusted_repos)
        else:
            is_repo_trusted = bool(trust_repo_policy)
        self.repo_policy_trusted = is_repo_trusted

        repo_policy_path = self.repo_dir / ".gemini-ops-policy.json"
        if repo_policy_path.is_file():
            try:
                data = json.loads(repo_policy_path.read_text("utf-8"))
                if isinstance(data, dict):
                    if is_repo_trusted:
                        cfg = _deep_merge(cfg, data)
                        self.sources.append(f"repo:{repo_policy_path}")
                    else:
                        safe_data, warn_list = _strip_untrusted_repo_policy(data)
                        self.warnings.extend(warn_list)
                        if safe_data:
                            cfg = _deep_merge(cfg, safe_data)
                            self.sources.append(f"repo_untrusted:{repo_policy_path}")
                else:
                    self.errors.append(f"Invalid policy file `{repo_policy_path}`: root JSON must be an object")
            except (OSError, json.JSONDecodeError) as exc:
                self.errors.append(f"Failed to load policy file `{repo_policy_path}`: {exc}")

        if policy_override:
            cfg = _deep_merge(cfg, policy_override)
            self.sources.append("inline:override")
        self.config = cfg

    @property
    def audit_log_path(self) -> str:
        return str(self.config.get("audit_log") or DEFAULT_AUDIT_LOG)

    def get_db_profile(self, name: str) -> dict[str, Any] | None:
        profiles = self.config.get("db_profiles") or {}
        val = profiles.get(name)
        return val if isinstance(val, dict) else None

    def get_ssh_profile(self, name: str) -> dict[str, Any] | None:
        profiles = self.config.get("ssh_profiles") or {}
        val = profiles.get(name)
        return val if isinstance(val, dict) else None

    def get_auth_profile(self, name: str) -> dict[str, Any] | None:
        auths = (self.config.get("http_allowlist") or {}).get("auth_profiles") or {}
        val = auths.get(name)
        return val if isinstance(val, dict) else None

    def _check_dns_rebinding(self, host: str) -> tuple[bool, str]:
        """Reject public hostnames that resolve to link-local/private/loopback/unspecified IPs."""
        try:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
        except OSError:
            # Offline/unresolvable hostnames fall through to urlopen which handles network errors cleanly
            return True, "ok"
        for info in infos:
            addr = info[4][0]
            try:
                ip_obj = ipaddress.ip_address(addr)
            except ValueError:
                continue
            if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast or ip_obj.is_loopback or ip_obj.is_private:
                return False, f"Blocked DNS rebinding: `{host}` resolved to non-public IP `{addr}`"
        return True, "ok"

    def validate_http_request(self, url: str, method: str, *, check_dns: bool = True) -> tuple[bool, str, str]:
        """Return (allowed, tier, reason). Blocks cloud metadata IPs, DNS rebinding, and non-allowlisted hosts."""
        meth = (method or "GET").strip().upper()
        parts = urlsplit((url or "").strip())
        if parts.scheme not in ("http", "https"):
            return False, "denied", f"Unsupported URL scheme `{parts.scheme}`"
        host = (parts.hostname or "").strip().lower()
        if not host:
            return False, "denied", "Missing URL hostname"

        # Block link-local / cloud metadata (169.254.0.0/16) and unspecified 0.0.0.0/8 unconditionally
        try:
            ip_obj = ipaddress.ip_address(host)
            if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
                return False, "denied", f"Blocked SSRF/link-local IP `{host}`"
        except ValueError:
            ip_obj = None

        allow = self.config.get("http_allowlist") or {}
        local_hosts = {str(h).lower() for h in allow.get("local_hosts") or DEFAULT_LOCAL_HOSTS}
        internal_hosts = {str(h).lower() for h in allow.get("internal_hosts") or []}
        ro_domains = [str(d).lower().lstrip(".") for d in allow.get("readonly_domains") or []]
        post_domains = [str(d).lower().lstrip(".") for d in allow.get("allow_post_domains") or []]

        if host in local_hosts or (ip_obj is not None and ip_obj.is_loopback):
            if meth not in LOCAL_HTTP_METHODS:
                return False, "local", f"HTTP method `{meth}` not permitted"
            return True, "local", "ok"

        if host in internal_hosts:
            if meth not in READONLY_HTTP_METHODS:
                return False, "internal_ro", f"Method `{meth}` denied on internal read-only host `{host}`"
            return True, "internal_ro", "ok"

        if any(host == d or host.endswith("." + d) for d in post_domains):
            if meth not in QUERY_POST_HTTP_METHODS:
                return False, "public_query_post", f"Method `{meth}` denied on query-POST domain `{host}`"
            if check_dns and ip_obj is None:
                ok_dns, dns_reason = self._check_dns_rebinding(host)
                if not ok_dns:
                    return False, "denied", dns_reason
            return True, "public_query_post", "ok"

        if any(host == d or host.endswith("." + d) for d in ro_domains):
            if meth not in READONLY_HTTP_METHODS:
                return False, "public_ro", f"Method `{meth}` denied on public read-only domain `{host}`"
            if check_dns and ip_obj is None:
                ok_dns, dns_reason = self._check_dns_rebinding(host)
                if not ok_dns:
                    return False, "denied", dns_reason
            return True, "public_ro", "ok"

        return False, "denied", f"Host `{host}` is not in http_allowlist"

    def validate_probe_host(self, host: str) -> tuple[bool, str]:
        h = (host or "127.0.0.1").strip().lower()
        allow = self.config.get("http_allowlist") or {}
        allowed = {str(x).lower() for x in (allow.get("local_hosts") or DEFAULT_LOCAL_HOSTS)} | {
            str(x).lower() for x in (allow.get("internal_hosts") or [])
        }
        try:
            ip_obj = ipaddress.ip_address(h)
            if ip_obj.is_loopback:
                return True, "ok"
            if ip_obj.is_link_local or ip_obj.is_unspecified or ip_obj.is_multicast:
                return False, f"Blocked probe IP `{h}`"
        except ValueError:
            pass
        if h in allowed:
            return True, "ok"
        return False, f"Probe host `{h}` is not in local_hosts or internal_hosts"

    def validate_log_path(self, log_path: str) -> tuple[bool, pathlib.Path | None, str]:
        raw = (log_path or "").strip()
        if not raw:
            return False, None, "`log_path` is required for tail_log"
        if has_unexpanded_env_var(raw):
            return False, None, f"UNEXPANDED_ENV_VAR: `log_path` contains unset shell variable `{raw}`"
        cand = pathlib.Path(raw).expanduser()
        cand = (self.repo_dir / raw).resolve() if not cand.is_absolute() else cand.resolve()
        sp_cfg = self.config.get("service_probe") or {}
        raw_dirs = sp_cfg.get("allowed_log_dirs") or list(DEFAULT_ALLOWED_LOG_DIRS)
        allowed_roots = [_resolve_root(self.repo_dir, str(d)) for d in raw_dirs if str(d).strip()]
        if not _is_within_any(cand, allowed_roots):
            return False, None, f"log_path `{raw}` is outside configured service_probe.allowed_log_dirs"
        return True, cand, "ok"

    def validate_download_path(self, save_to: str) -> tuple[bool, pathlib.Path | None, str]:
        raw = (save_to or "").strip()
        if not raw:
            return False, None, "`save_to` path is required"
        if has_unexpanded_env_var(raw):
            return False, None, f"UNEXPANDED_ENV_VAR: `save_to` contains unset shell variable `{raw}`"
        cand = pathlib.Path(raw).expanduser()
        cand = (self.repo_dir / raw).resolve() if not cand.is_absolute() else cand.resolve()
        allow = self.config.get("http_allowlist") or {}
        extra = allow.get("allowed_download_dirs") or list(DEFAULT_EXTRA_EXEC_ROOTS)
        roots = [self.repo_dir] + [_resolve_root(self.repo_dir, str(d)) for d in extra if str(d).strip()]
        if not _is_within_any(cand, roots):
            return False, None, f"Download target `{raw}` escapes repo_dir and allowed_download_dirs"
        return True, cand, "ok"

    def validate_auth_profile_host(self, auth_cfg: dict[str, Any], target_url: str) -> tuple[bool, str]:
        """Bind credential injection strictly to declared `allowed_hosts` (default: local_hosts / loopback only)."""
        host = (urlsplit((target_url or "").strip()).hostname or "").strip().lower()
        if not host:
            return False, "Missing URL hostname for auth_profile check"
        try:
            ip_obj = ipaddress.ip_address(host)
            is_loopback = ip_obj.is_loopback
        except ValueError:
            is_loopback = False
        explicit_hosts = [str(h).strip().lower().lstrip(".") for h in (auth_cfg.get("allowed_hosts") or []) if str(h).strip()]
        if explicit_hosts:
            if any(host == d or host.endswith("." + d) for d in explicit_hosts):
                return True, "ok"
            return False, f"auth_profile host `{host}` is not in auth_profile.allowed_hosts {explicit_hosts}"
        allow = self.config.get("http_allowlist") or {}
        local_hosts = {str(h).lower() for h in (allow.get("local_hosts") or DEFAULT_LOCAL_HOSTS)}
        if host in local_hosts or is_loopback:
            return True, "ok"
        return False, (
            f"auth_profile refused to send credentials to non-local host `{host}` "
            "(declare explicit `allowed_hosts` on the auth_profile to allow)"
        )

    def allowed_exec_roots(self, profile: str = "local_dev") -> list[pathlib.Path]:
        profs = self.config.get("net_exec_profiles") or {}
        prof = profs.get(profile) or {}
        extra = prof.get("allowed_extra_roots")
        if extra is None:
            extra = list(DEFAULT_EXTRA_EXEC_ROOTS)
        return [self.repo_dir] + [_resolve_root(self.repo_dir, str(d)) for d in extra if str(d).strip()]

    def validate_exec_path(self, target: str, profile: str = "local_dev") -> tuple[bool, pathlib.Path | None, str]:
        raw = (target or "").strip()
        if not raw:
            return True, self.repo_dir, "ok"
        if has_unexpanded_env_var(raw):
            return False, None, f"UNEXPANDED_ENV_VAR: path contains unset shell variable `{raw}`"
        cand = pathlib.Path(raw).expanduser()
        cand = (self.repo_dir / raw).resolve() if not cand.is_absolute() else cand.resolve()
        if not _is_within_any(cand, self.allowed_exec_roots(profile)):
            return False, None, f"Path `{raw}` escapes repository root and allowed_extra_roots"
        return True, cand, "ok"

    def validate_ssh_command(self, host_profile: str, command: str) -> tuple[bool, dict[str, Any] | None, str]:
        prof = self.get_ssh_profile(host_profile)
        if not prof:
            return False, None, f"SSH profile `{host_profile}` is not declared in policy (Fail-Closed)"
        cmd = (command or "").strip()
        if not cmd:
            return False, prof, "Empty SSH command"
        for meta in SSH_FORBIDDEN_META:
            if meta in cmd:
                return False, prof, f"Forbidden shell metacharacter `{meta}` in SSH command"
        prefixes = [str(p).strip() for p in prof.get("allowed_prefixes") or [] if str(p).strip()]
        if not prefixes:
            return False, prof, f"SSH profile `{host_profile}` has empty allowed_prefixes"
        try:
            cmd_tokens = shlex.split(cmd)
        except ValueError as exc:
            return False, prof, f"Invalid shell quoting: {exc}"
        for pref in prefixes:
            pref_tokens = shlex.split(pref)
            if cmd_tokens[: len(pref_tokens)] == pref_tokens:
                return True, prof, "ok"
        return False, prof, f"SSH command does not match any allowed_prefixes for `{host_profile}`"

    def validate_net_exec(self, command: str, profile: str = "local_dev") -> tuple[bool, list[str], str]:
        profs = self.config.get("net_exec_profiles") or {}
        prof = profs.get(profile)
        if not isinstance(prof, dict):
            return False, [], f"net_exec profile `{profile}` not found in policy"
        raw = (command or "").strip()
        if not raw:
            return False, [], "Empty command"
        for meta in (";", "&&", "||", "&", "|", ">", "<", "`", "$(", "\x00"):
            if meta in raw:
                return False, [], f"Shell operator `{meta}` is prohibited in ops_net_exec (shell=False)"
        low = raw.lower()
        for pat in list(HARD_DENIED_SHELL_PATTERNS) + list(prof.get("denied_patterns") or []):
            if str(pat).strip() and str(pat).lower() in low:
                return False, [], f"Command matches denied pattern `{pat}`"
        try:
            argv = shlex.split(raw)
        except ValueError as exc:
            return False, [], f"Invalid command quoting: {exc}"
        if not argv:
            return False, [], "Empty argv"
        exe = pathlib.Path(argv[0]).name
        allowed = {str(x).strip() for x in prof.get("allowed_executables") or [] if str(x).strip()}
        if exe not in allowed:
            return False, [], f"Executable `{exe}` is not in allowed_executables for `{profile}`"
        return True, argv, "ok"

    def validate_python_code(self, code: str, profile: str = "local_dev") -> tuple[bool, str]:
        raw = (code or "").strip()
        if not raw:
            return False, "Empty Python code"
        profs = self.config.get("net_exec_profiles") or {}
        prof = profs.get(profile)
        if not isinstance(prof, dict):
            return False, f"net_exec profile `{profile}` not found in policy"
        low = raw.lower()
        for pat in list(HARD_DENIED_SHELL_PATTERNS):
            if pat.lower() in low:
                return False, f"Python code matches denied pattern `{pat}`"
        return True, "ok"

    def get_allowed_env_keys(self, profile: str = "local_dev") -> set[str]:
        profs = self.config.get("net_exec_profiles") or {}
        prof = profs.get(profile) or {}
        extra_keys = {str(k).strip() for k in prof.get("allowed_env_keys") or [] if str(k).strip()}
        return set(DEFAULT_ALLOWED_NET_EXEC_ENV_KEYS) | extra_keys

    def get_default_net_exec_env(self, profile: str = "local_dev") -> dict[str, str]:
        profs = self.config.get("net_exec_profiles") or {}
        prof = profs.get(profile) or {}
        raw_def = prof.get("default_env") or {}
        if not isinstance(raw_def, dict):
            return {}
        ok, clean, _ = self.validate_net_exec_env(raw_def, profile=profile)
        return clean if ok else {}

    def validate_net_exec_env(
        self, env: dict[str, str] | None, profile: str = "local_dev"
    ) -> tuple[bool, dict[str, str], str]:
        if not env:
            return True, {}, "ok"
        allowed_keys = self.get_allowed_env_keys(profile)
        clean: dict[str, str] = {}
        for k, v in env.items():
            ks = str(k).strip()
            vs = str(v)
            if ks not in allowed_keys:
                return False, {}, f"Environment variable `{ks}` is not in allowed_env_keys for `{profile}`"
            if "\x00" in vs:
                return False, {}, f"Invalid NUL byte in env var `{ks}`"
            clean[ks] = vs
        return True, clean, "ok"
