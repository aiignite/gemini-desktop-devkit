#!/usr/bin/env python3
"""Append-only JSONL audit logger with advisory file locking, redaction, and size rotation."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import pathlib
from typing import Any

from redactor import redact_obj, redact_text

try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None  # type: ignore[assignment]

MAX_LOG_BYTES = 5 * 1024 * 1024  # 5 MiB


class AuditLogger:
    """Writes redacted structured execution records to a local JSONL audit file."""

    def __init__(self, log_path: str | pathlib.Path) -> None:
        self.path = pathlib.Path(log_path).expanduser()

    def _rotate_if_needed(self) -> None:
        try:
            if self.path.is_file() and self.path.stat().st_size >= MAX_LOG_BYTES:
                rotated = self.path.with_suffix(self.path.suffix + ".1")
                if rotated.exists():
                    rotated.unlink()
                self.path.rename(rotated)
        except OSError:
            pass

    def record(
        self,
        *,
        tool: str,
        profile: str,
        status: str,
        summary: str,
        elapsed_ms: float,
        action_input: str = "",
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds"),
            "tool": tool,
            "profile": profile,
            "status": status,
            "elapsed_ms": round(float(elapsed_ms), 2),
            "action_hash": hashlib.sha256(action_input.encode("utf-8", errors="ignore")).hexdigest()[:12],
            "summary": redact_text(summary)[:300],
        }
        if extra:
            entry["extra"] = redact_obj(extra)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            lock_path = self.path.with_suffix(self.path.suffix + ".lock")
            with lock_path.open("a+", encoding="utf-8") as lock_fh:
                if fcntl is not None:
                    fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
                try:
                    self._rotate_if_needed()
                    with self.path.open("a", encoding="utf-8") as fh:
                        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
                finally:
                    if fcntl is not None:
                        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        except OSError as exc:
            entry["audit_write_warning"] = str(exc)
        return entry

    def tail(self, limit: int = 10) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            lines = self.path.read_text("utf-8", errors="ignore").splitlines()
            out: list[dict[str, Any]] = []
            for ln in lines[-max(1, min(limit, 50)) :]:
                try:
                    out.append(json.loads(ln))
                except json.JSONDecodeError:
                    continue
            return out
        except OSError:
            return []
