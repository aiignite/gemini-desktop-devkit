#!/usr/bin/env python3
"""Secret redaction utilities for ops-bridge MCP responses and audit logs."""
from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

REDACTED = "***REDACTED***"

_DSN_CRED_RE = re.compile(
    r"([a-zA-Z][a-zA-Z0-9+.-]*://[^/\s:@]+:)([^/\s@]+)(@)",
)
_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-~+/]+=*", re.IGNORECASE)
_BASIC_RE = re.compile(r"(Basic\s+)[A-Za-z0-9+/=]+", re.IGNORECASE)
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")
_KV_SECRET_RE = re.compile(
    r"([A-Za-z0-9_.-]*(?:PASSWORD|PASSWD|SECRET|API_KEY|APIKEY|TOKEN|PRIVATE_KEY|ACCESS_KEY)"
    r"[A-Za-z0-9_.-]*\s*[:=]\s*)(['\"]?)([^\s'\",;}\]]+)(\2)",
    re.IGNORECASE,
)
_URL_QUERY_SECRET_RE = re.compile(
    r"([?&](?:key|sig|signature|auth|credential)=)([^&\s'\"#]+)",
    re.IGNORECASE,
)
_PEM_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
    re.MULTILINE,
)
_SENSITIVE_HEADER_KEYS = frozenset({
    "authorization",
    "proxy-authorization",
    "cookie",
    "set-cookie",
    "x-api-key",
    "x-auth-token",
    "x-access-token",
})


def redact_text(text: str) -> str:
    """Scrub credentials, tokens, DSN passwords, JWTs, and private keys from text."""
    if not text:
        return text
    out = _PEM_RE.sub(f"-----BEGIN PRIVATE KEY-----{REDACTED}-----END PRIVATE KEY-----", text)
    out = _DSN_CRED_RE.sub(rf"\1{REDACTED}\3", out)
    out = _BEARER_RE.sub(rf"\1{REDACTED}", out)
    out = _BASIC_RE.sub(rf"\1{REDACTED}", out)
    out = _JWT_RE.sub(REDACTED, out)
    out = _URL_QUERY_SECRET_RE.sub(rf"\1{REDACTED}", out)
    out = _KV_SECRET_RE.sub(rf"\1\2{REDACTED}\4", out)
    return out


def mask_dsn(dsn: str) -> str:
    """Return a safe display form of a database DSN with password stripped."""
    if not dsn:
        return ""
    if dsn.startswith("sqlite"):
        return dsn
    try:
        parts = urlsplit(dsn)
        if not parts.scheme or not parts.netloc:
            return redact_text(dsn)
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
        user = f"{parts.username}:{REDACTED}@" if parts.username else ""
        return urlunsplit((parts.scheme, f"{user}{host}{port}", parts.path, "", ""))
    except Exception:
        return redact_text(dsn)


def redact_headers(headers: dict[str, Any]) -> dict[str, str]:
    """Redact sensitive HTTP header values while preserving non-sensitive metadata."""
    clean: dict[str, str] = {}
    for k, v in headers.items():
        ks = str(k)
        if ks.lower() in _SENSITIVE_HEADER_KEYS:
            clean[ks] = REDACTED
        else:
            clean[ks] = redact_text(str(v))
    return clean


def redact_obj(obj: Any) -> Any:
    """Recursively redact strings inside nested dicts/lists."""
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, dict):
        out: dict[Any, Any] = {}
        for k, v in obj.items():
            ks = str(k).lower()
            if any(tok in ks for tok in ("password", "passwd", "secret", "token", "api_key", "private_key")):
                out[k] = REDACTED
            else:
                out[k] = redact_obj(v)
        return out
    if isinstance(obj, list):
        return [redact_obj(x) for x in obj]
    if isinstance(obj, tuple):
        return [redact_obj(x) for x in obj]
    return obj
