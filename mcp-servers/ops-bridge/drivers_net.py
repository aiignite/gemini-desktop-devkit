#!/usr/bin/env python3
"""Policy-gated HTTP/REST/GraphQL, safe file download, and SSH read-only drivers for ops-bridge."""
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import tempfile
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from policy import PolicyEngine
from redactor import redact_headers, redact_text
from vault import ProfileVault

_MAX_REDIRECTS = 5
_SENSITIVE_FORWARD_HEADERS = frozenset({"authorization", "proxy-authorization", "cookie"})


class _PolicyRedirectDenied(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _SafeRedirectHandler(HTTPRedirectHandler):
    """Re-validates every HTTP redirect hop against PolicyEngine and strips auth headers cross-host."""

    def __init__(self, policy: PolicyEngine, follow_redirects: bool) -> None:
        super().__init__()
        self._policy = policy
        self._follow = follow_redirects
        self._hops = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self._follow:
            return None
        self._hops += 1
        if self._hops > _MAX_REDIRECTS:
            raise _PolicyRedirectDenied(f"Too many HTTP redirects (>{_MAX_REDIRECTS})")
        resolved = urljoin(req.full_url, newurl)
        meth = "GET" if code in (301, 302, 303) else req.get_method()
        allowed, _, reason = self._policy.validate_http_request(resolved, meth)
        if not allowed:
            raise _PolicyRedirectDenied(f"Redirect blocked by policy: {reason}")
        new_req = super().redirect_request(req, fp, code, msg, headers, resolved)
        if new_req is not None:
            old_host = (urlsplit(req.full_url).hostname or "").lower()
            new_host = (urlsplit(resolved).hostname or "").lower()
            if old_host != new_host:
                for hdr in list(new_req.headers.keys()):
                    if hdr.lower() in _SENSITIVE_FORWARD_HEADERS:
                        new_req.remove_header(hdr)
        return new_req


def _open_with_policy(policy: PolicyEngine, req: Request, timeout: int, follow_redirects: bool):
    opener = build_opener(_SafeRedirectHandler(policy, follow_redirects))
    return opener.open(req, timeout=timeout)


def _merge_query(url: str, query: dict[str, Any] | None) -> str:
    if not query:
        return url
    parts = urlsplit(url)
    encoded = urlencode([(str(k), "" if v is None else str(v)) for k, v in query.items()])
    merged_q = f"{parts.query}&{encoded}" if parts.query else encoded
    return urlunsplit((parts.scheme, parts.netloc, parts.path, merged_q, parts.fragment))


def _inject_auth_headers(
    policy: PolicyEngine,
    vault: ProfileVault,
    auth_profile: str,
    req_headers: dict[str, str],
    *,
    target_url: str = "",
) -> dict[str, Any] | None:
    if not auth_profile.strip():
        return None
    acfg = policy.get_auth_profile(auth_profile.strip())
    if not acfg:
        return {
            "ok": False,
            "code": "PROFILE_NOT_FOUND",
            "error": f"HTTP auth_profile `{auth_profile}` not declared in policy",
        }
    ok_host, host_reason = policy.validate_auth_profile_host(acfg, target_url)
    if not ok_host:
        return {"ok": False, "code": "POLICY_DENIED", "error": host_reason}
    if str(acfg.get("type", "")).strip().lower() == "form_login":
        login_url = str(acfg.get("login_url", "")).strip()
        ok_login, _, reason = policy.validate_http_request(login_url, "POST")
        if not ok_login:
            return {"ok": False, "code": "POLICY_DENIED", "error": f"auth_profile login_url blocked: {reason}"}
    injected = vault.resolve_auth_headers(acfg)
    if not injected:
        return {
            "ok": False,
            "code": "UNCONFIGURED",
            "error": f"HTTP auth_profile `{auth_profile}` resolved to empty credential",
        }
    req_headers.update(injected)
    return None


def execute_http_request(
    policy: PolicyEngine,
    vault: ProfileVault,
    *,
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
) -> dict[str, Any]:
    meth = (method or "GET").strip().upper()
    allowed, tier, reason = policy.validate_http_request(url, meth)
    if not allowed:
        return {"ok": False, "code": "POLICY_DENIED", "tier": tier, "error": reason}

    req_headers: dict[str, str] = {"User-Agent": "ops-bridge-mcp/1.1"}
    if headers:
        for k, v in headers.items():
            req_headers[str(k)] = str(v)

    auth_err = _inject_auth_headers(policy, vault, auth_profile, req_headers, target_url=url)
    if auth_err:
        return auth_err

    final_url = _merge_query(url.strip(), query)
    body_bytes: bytes | None = None
    if json_body is not None:
        body_bytes = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/json")
    elif form_body is not None:
        body_bytes = urlencode([(str(k), "" if v is None else str(v)) for k, v in form_body.items()]).encode("utf-8")
        req_headers.setdefault("Content-Type", "application/x-www-form-urlencoded")
    elif raw_body is not None:
        body_bytes = raw_body.encode("utf-8")

    cap = max(256, min(int(max_bytes), 131072))
    to = max(1, min(int(timeout_sec), 60))
    t0 = time.monotonic()

    req = Request(final_url, data=body_bytes, headers=req_headers, method=meth)
    try:
        with _open_with_policy(policy, req, timeout=to, follow_redirects=follow_redirects) as resp:
            raw = resp.read(cap + 1)
            truncated = len(raw) > cap
            text = redact_text(raw[:cap].decode("utf-8", errors="replace"))
            resp_hdrs = dict(resp.headers.items())
            return {
                "ok": True,
                "tier": tier,
                "status_code": resp.status,
                "url": redact_text(resp.geturl()),
                "content_type": resp_hdrs.get("Content-Type", resp_hdrs.get("content-type", "")),
                "content_length": resp_hdrs.get("Content-Length", resp_hdrs.get("content-length", "")),
                "headers": redact_headers(resp_hdrs),
                "body": text,
                "truncated": truncated,
                "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
            }
    except _PolicyRedirectDenied as exc:
        return {
            "ok": False,
            "code": "POLICY_DENIED",
            "tier": "denied",
            "error": exc.reason,
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except HTTPError as exc:
        err_body = b""
        try:
            err_body = exc.read(min(cap, 16384))
        except Exception:
            pass
        resp_hdrs = dict(exc.headers.items()) if exc.headers else {}
        return {
            "ok": False,
            "code": "HTTP_ERROR",
            "tier": tier,
            "status_code": exc.code,
            "content_type": resp_hdrs.get("Content-Type", resp_hdrs.get("content-type", "")),
            "headers": redact_headers(resp_hdrs),
            "body": redact_text(err_body.decode("utf-8", errors="replace")),
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except (URLError, TimeoutError, OSError) as exc:
        return {
            "ok": False,
            "code": "NETWORK_ERROR",
            "tier": tier,
            "error": redact_text(str(exc)),
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }


def execute_http_download(
    policy: PolicyEngine,
    vault: ProfileVault,
    *,
    url: str,
    save_to: str,
    headers: dict[str, str] | None = None,
    auth_profile: str = "",
    timeout_sec: int = 30,
    max_bytes: int = 20 * 1024 * 1024,
) -> dict[str, Any]:
    """Stream-download an allowlisted binary/document asset with SSRF/redirect guards and SHA-256 verification."""
    allowed, tier, reason = policy.validate_http_request(url, "GET")
    if not allowed:
        return {"ok": False, "code": "POLICY_DENIED", "tier": tier, "error": reason}
    ok_path, target_path, path_reason = policy.validate_download_path(save_to)
    if not ok_path or target_path is None:
        return {"ok": False, "code": "POLICY_DENIED", "tier": tier, "error": path_reason}

    req_headers: dict[str, str] = {"User-Agent": "ops-bridge-mcp/1.1"}
    if headers:
        for k, v in headers.items():
            req_headers[str(k)] = str(v)
    auth_err = _inject_auth_headers(policy, vault, auth_profile, req_headers, target_url=url)
    if auth_err:
        return auth_err

    cap = max(1024, min(int(max_bytes), 50 * 1024 * 1024))
    to = max(3, min(int(timeout_sec), 120))
    t0 = time.monotonic()

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path: pathlib.Path | None = None
    req = Request(url.strip(), headers=req_headers, method="GET")
    try:
        with _open_with_policy(policy, req, timeout=to, follow_redirects=True) as resp:
            hasher = hashlib.sha256()
            written = 0
            with tempfile.NamedTemporaryFile(
                dir=target_path.parent,
                prefix=f".{target_path.name}.",
                suffix=".part",
                delete=False,
            ) as fh:
                tmp_path = pathlib.Path(fh.name)
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > cap:
                        fh.close()
                        tmp_path.unlink(missing_ok=True)
                        return {
                            "ok": False,
                            "code": "SIZE_LIMIT_EXCEEDED",
                            "tier": tier,
                            "error": f"Download exceeded max_bytes limit ({cap} bytes)",
                        }
                    fh.write(chunk)
                    hasher.update(chunk)
            tmp_path.replace(target_path)
            resp_hdrs = dict(resp.headers.items())
            return {
                "ok": True,
                "tier": tier,
                "status_code": resp.status,
                "url": redact_text(resp.geturl()),
                "content_type": resp_hdrs.get("Content-Type", resp_hdrs.get("content-type", "")),
                "bytes_written": written,
                "sha256": hasher.hexdigest(),
                "saved_path": str(target_path),
                "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
            }
    except _PolicyRedirectDenied as exc:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        return {"ok": False, "code": "POLICY_DENIED", "tier": "denied", "error": exc.reason}
    except HTTPError as exc:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        return {
            "ok": False,
            "code": "HTTP_ERROR",
            "tier": tier,
            "status_code": exc.code,
            "error": redact_text(str(exc)),
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except (URLError, TimeoutError, OSError) as exc:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        return {
            "ok": False,
            "code": "NETWORK_ERROR",
            "tier": tier,
            "error": redact_text(str(exc)),
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }


def execute_ssh_readonly(
    policy: PolicyEngine,
    *,
    host_profile: str,
    command: str,
    timeout_sec: int = 20,
    max_chars: int = 24000,
) -> dict[str, Any]:
    allowed, prof, reason = policy.validate_ssh_command(host_profile, command)
    if not allowed or prof is None:
        return {"ok": False, "code": "POLICY_DENIED", "host_profile": host_profile, "error": reason}

    ssh_target = str(prof.get("ssh_target", "")).strip()
    if not ssh_target:
        return {"ok": False, "code": "UNCONFIGURED", "error": f"SSH profile `{host_profile}` missing ssh_target"}

    argv = [
        "ssh",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=10",
        "-o", "StrictHostKeyChecking=accept-new",
    ]
    port = prof.get("port")
    if port:
        argv.extend(["-p", str(int(port))])
    identity = str(prof.get("identity_file", "")).strip()
    if identity:
        argv.extend(["-i", identity])
    argv.extend([ssh_target, command.strip()])

    to = max(3, min(int(timeout_sec), 60))
    cap = max(512, min(int(max_chars), 48000))
    t0 = time.monotonic()
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=to, shell=False)
        out = redact_text((proc.stdout + ("\n" + proc.stderr if proc.stderr else "")).strip())
        truncated = len(out) > cap
        if truncated:
            out = out[:cap] + f"\n... [TRUNCATED at {cap}/{len(out)} chars]"
        return {
            "ok": proc.returncode == 0,
            "host_profile": host_profile,
            "returncode": proc.returncode,
            "output": out,
            "truncated": truncated,
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "code": "TIMEOUT",
            "host_profile": host_profile,
            "error": f"SSH command timed out after {to}s",
            "elapsed_ms": round((time.monotonic() - t0) * 1000, 2),
        }
    except OSError as exc:
        return {"ok": False, "code": "SSH_ERROR", "host_profile": host_profile, "error": redact_text(str(exc))}
