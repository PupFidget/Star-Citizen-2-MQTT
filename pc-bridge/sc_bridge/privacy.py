"""Privacy scrubbing and log-redaction helpers for pc-bridge."""

from __future__ import annotations

import logging
import re
from typing import Iterable

_BEARER_RE = re.compile(r"(Bearer\s+)[^\s\"',;]+", re.IGNORECASE)
_SECRET_KV_RE = re.compile(
    r'((?:ws_token|mqtt_password|password|token)\s*[:=]\s*["\']?)([^"\'\s,}]+)(["\']?)',
    re.IGNORECASE,
)
_WIN_USER_PATH_RE = re.compile(r"[A-Za-z]:\\Users\\[^\\\s\"']+")
_POSIX_USER_PATH_RE = re.compile(r"/home/[^/\s\"']+")


def scrub_sensitive_text(text: str, *, secrets: Iterable[str] = ()) -> str:
    """Scrub tokens, passwords, and local user profile paths from log/diagnostic text."""
    if not text:
        return text
    out = str(text)
    for secret in secrets:
        if secret and len(secret) >= 2:
            out = out.replace(secret, "[REDACTED]")
    out = _BEARER_RE.sub(r"\1[REDACTED]", out)
    out = _SECRET_KV_RE.sub(r"\1[REDACTED]\3", out)
    out = _WIN_USER_PATH_RE.sub(r"C:\\Users\\<REDACTED>", out)
    out = _POSIX_USER_PATH_RE.sub("/home/<REDACTED>", out)
    return out


class RedactingLogFilter(logging.Filter):
    """Logging filter that scrubs known secrets and local profile paths from log records."""

    def __init__(self, secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._secrets: tuple[str, ...] = tuple(s for s in secrets if s)

    def update_secrets(self, secrets: Iterable[str]) -> None:
        self._secrets = tuple(s for s in secrets if s)

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        scrubbed = scrub_sensitive_text(rendered, secrets=self._secrets)
        record.msg = scrubbed
        record.args = ()
        if record.exc_text:
            record.exc_text = scrub_sensitive_text(record.exc_text, secrets=self._secrets)
        return True
