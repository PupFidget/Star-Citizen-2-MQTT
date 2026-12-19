"""Privacy scrubbing and log-redaction helpers for the Home Assistant App."""

from __future__ import annotations

import ipaddress
import logging
import os
import re
import threading
from pathlib import Path
from typing import Iterable

_BEARER_RE = re.compile(r"(Bearer\s+)[^\s\"',;]+", re.IGNORECASE)
_SECRET_KV_RE = re.compile(
    r'((?:ws_token|mqtt_password|telemetry_passphrase|sc_telemetry_passphrase|passphrase|password|token|sc_ws_token|sc_mqtt_password)\s*[:=]\s*["\']?)([^"\'\s,}]+)(["\']?)',
    re.IGNORECASE,
)
_CLI_SECRET_RE = re.compile(
    r'(--(?:ws-token|mqtt-password|telemetry-passphrase)(?:\s+|=)["\']?)([^"\'\s]+)(["\']?)',
    re.IGNORECASE,
)
_QUERY_TOKEN_RE = re.compile(r"([?&](?:token|access_token)=)[^&\s\"']+", re.IGNORECASE)
_WIN_USER_BACKSLASH_RE = re.compile(r"[A-Za-z]:\\{1,2}Users\\{1,2}[^\\\s\"']+", re.IGNORECASE)
_WIN_USER_SLASH_RE = re.compile(r"[A-Za-z]:/Users/[^/\s\"']+", re.IGNORECASE)
_POSIX_USER_PATH_RE = re.compile(r"/home/[^/\s\"']+")

_BRACKETED_IPV6_RE = re.compile(r"\[([0-9A-Fa-f:.]+(?:%[A-Za-z0-9_.-]+)?)\](?::(\d{1,5}))?")
_BARE_IPV6_RE = re.compile(
    r"(?<![A-Za-z0-9_:.])((?:[0-9A-Fa-f]{0,4}:){2,7}(?:[0-9A-Fa-f]{0,4}|(?:\d{1,3}\.){3}\d{1,3})(?:%[A-Za-z0-9_.-]+)?)(?![A-Za-z0-9_:.])"
)
_IPV4_RE = re.compile(
    r"(?<![A-Za-z0-9_.])((?:\d{1,3}\.){3}\d{1,3})(?::(\d{1,5}))?(?![A-Za-z0-9_.])"
)

_LAN_V4_NETWORKS = (
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
    ipaddress.IPv4Network("100.64.0.0/10"),
    ipaddress.IPv4Network("169.254.0.0/16"),
)
_LAN_V6_NETWORKS = (
    ipaddress.IPv6Network("fc00::/7"),
    ipaddress.IPv6Network("fe80::/10"),
)

_GENERIC_SYSTEM_NAMES = frozenset(
    {
        "user",
        "users",
        "root",
        "admin",
        "administrator",
        "system",
        "default",
        "public",
        "runner",
        "runneradmin",
        "app",
        "sc_telemetry",
        "guest",
        "localservice",
        "networkservice",
        "defaultaccount",
    }
)


def _detect_local_usernames() -> list[str]:
    candidates: list[str] = []
    for raw in (
        os.environ.get("USERNAME"),
        os.environ.get("USER"),
        Path.home().name,
    ):
        if raw:
            candidates.append(raw)
    return _filter_usernames(candidates)


def _filter_usernames(usernames: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    filtered: list[str] = []
    for raw in usernames:
        name = str(raw).strip()
        if len(name) < 3 or name.lower() in _GENERIC_SYSTEM_NAMES:
            continue
        key = name.lower()
        if key not in seen:
            seen.add(key)
            filtered.append(name)
    return sorted(filtered, key=len, reverse=True)


def _classify_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str:
    """Classify an IP address as 'preserve' (loopback/unspecified), 'lan', or 'public'."""
    if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None:
        ip_obj = ip_obj.ipv4_mapped
    if ip_obj.is_loopback or ip_obj.is_unspecified:
        return "preserve"
    if isinstance(ip_obj, ipaddress.IPv4Address):
        if any(ip_obj in net for net in _LAN_V4_NETWORKS):
            return "lan"
        return "public"
    if any(ip_obj in net for net in _LAN_V6_NETWORKS):
        return "lan"
    return "public"


def _scrub_ips(
    text: str,
    *,
    scrub_lan_ips: bool = False,
    lan_ip_map: dict[str, str] | None = None,
) -> str:
    """Apply tiered IP sanitization: preserve loopback/0.0.0.0, always redact public, toggle/pseudonymize LAN."""
    ip_map = lan_ip_map if lan_ip_map is not None else {}

    def _valid_port(port_str: str | None) -> bool:
        if port_str is None:
            return True
        try:
            port_val = int(port_str)
            return 1 <= port_val <= 65535
        except ValueError:
            return False

    def _replacement_token(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> str | None:
        tier = _classify_ip(ip_obj)
        if tier == "preserve":
            return None
        if tier == "public":
            return "<PUBLIC_IP_REDACTED>"
        if not scrub_lan_ips:
            return None
        canonical = str(ip_obj.ipv4_mapped if isinstance(ip_obj, ipaddress.IPv6Address) and ip_obj.ipv4_mapped is not None else ip_obj)
        token = ip_map.get(canonical)
        if token is None:
            token = f"<LAN_IP_{len(ip_map) + 1}>"
            ip_map[canonical] = token
        return token

    def _replace_bracketed_v6(match: re.Match[str]) -> str:
        raw_inner = match.group(1)
        port_str = match.group(2)
        if ":" not in raw_inner or not _valid_port(port_str):
            return match.group(0)
        bare = raw_inner.split("%", 1)[0]
        try:
            ip_obj = ipaddress.IPv6Address(bare)
        except ipaddress.AddressValueError:
            return match.group(0)
        token = _replacement_token(ip_obj)
        if token is None:
            return match.group(0)
        return f"[{token}]:{port_str}" if port_str is not None else f"[{token}]"

    def _replace_bare_v6(match: re.Match[str]) -> str:
        raw_ip = match.group(1)
        bare = raw_ip.split("%", 1)[0]
        try:
            ip_obj = ipaddress.IPv6Address(bare)
        except ipaddress.AddressValueError:
            return match.group(0)
        token = _replacement_token(ip_obj)
        return token if token is not None else match.group(0)

    def _replace_v4(match: re.Match[str]) -> str:
        raw_ip = match.group(1)
        port_str = match.group(2)
        if not _valid_port(port_str):
            return match.group(0)
        try:
            ip_obj = ipaddress.IPv4Address(raw_ip)
        except ipaddress.AddressValueError:
            return match.group(0)
        token = _replacement_token(ip_obj)
        if token is None:
            return match.group(0)
        return f"{token}:{port_str}" if port_str is not None else token

    out = _BRACKETED_IPV6_RE.sub(_replace_bracketed_v6, text)
    out = _BARE_IPV6_RE.sub(_replace_bare_v6, out)
    out = _IPV4_RE.sub(_replace_v4, out)
    return out


def scrub_sensitive_text(
    text: str,
    *,
    secrets: Iterable[str] = (),
    usernames: Iterable[str] | None = None,
    scrub_lan_ips: bool = False,
    lan_ip_map: dict[str, str] | None = None,
) -> str:
    """Scrub tokens, passwords, local user profile paths, usernames, and tiered IPs from text."""
    if not text:
        return text
    out = str(text)
    for secret in secrets:
        if secret and len(secret) >= 2:
            out = out.replace(secret, "[REDACTED]")
    out = _BEARER_RE.sub(r"\1[REDACTED]", out)
    out = _SECRET_KV_RE.sub(r"\1[REDACTED]\3", out)
    out = _CLI_SECRET_RE.sub(r"\1[REDACTED]\3", out)
    out = _QUERY_TOKEN_RE.sub(r"\1[REDACTED]", out)
    out = _WIN_USER_BACKSLASH_RE.sub(r"C:\\Users\\<REDACTED>", out)
    out = _WIN_USER_SLASH_RE.sub("C:/Users/<REDACTED>", out)
    out = _POSIX_USER_PATH_RE.sub("/home/<REDACTED>", out)

    active_users = _detect_local_usernames() if usernames is None else _filter_usernames(usernames)
    for uname in active_users:
        escaped = re.escape(uname)
        out = re.sub(rf"([A-Za-z0-9_.-]+\\{{1,2}}){escaped}\b", r"\1<REDACTED>", out, flags=re.IGNORECASE)
        out = re.sub(rf"\b{escaped}\b", "<REDACTED>", out, flags=re.IGNORECASE)
    return _scrub_ips(out, scrub_lan_ips=scrub_lan_ips, lan_ip_map=lan_ip_map)


class RedactingLogFilter(logging.Filter):
    """Logging filter that scrubs secrets, profile paths, usernames, and tiered IPs."""

    def __init__(
        self,
        secrets: Iterable[str] = (),
        usernames: Iterable[str] | None = None,
        *,
        scrub_lan_ips: bool = False,
    ) -> None:
        super().__init__()
        self._secrets: tuple[str, ...] = tuple(s for s in secrets if s)
        self._usernames: tuple[str, ...] | None = (
            None if usernames is None else tuple(usernames)
        )
        self._scrub_lan_ips: bool = bool(scrub_lan_ips)
        self._lan_ip_map: dict[str, str] = {}
        self._lock = threading.Lock()

    def update_scrub_lan_ips(self, enabled: bool) -> None:
        with self._lock:
            self._scrub_lan_ips = bool(enabled)

    def scrub(self, text: str) -> str:
        with self._lock:
            return scrub_sensitive_text(
                text,
                secrets=self._secrets,
                usernames=self._usernames,
                scrub_lan_ips=self._scrub_lan_ips,
                lan_ip_map=self._lan_ip_map,
            )

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = self.scrub(rendered)
        record.args = ()
        if record.exc_text:
            record.exc_text = self.scrub(record.exc_text)
        return True


class RedactingFormatter(logging.Formatter):
    """Formatter wrapper that scrubs formatted log records and tracebacks."""

    def __init__(self, base_formatter: logging.Formatter, redactor: RedactingLogFilter) -> None:
        super().__init__()
        self._base = base_formatter
        self._redactor = redactor

    def format(self, record: logging.LogRecord) -> str:
        return self._redactor.scrub(self._base.format(record))


def attach_redacting_logging(root_logger: logging.Logger, redactor: RedactingLogFilter) -> None:
    """Attach redacting filter and formatter to every handler on root_logger."""
    for handler in root_logger.handlers:
        if not any(isinstance(f, RedactingLogFilter) for f in handler.filters):
            handler.addFilter(redactor)
        base_fmt = handler.formatter or logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        )
        if not isinstance(base_fmt, RedactingFormatter):
            handler.setFormatter(RedactingFormatter(base_fmt, redactor))


def configure_redacting_logging(
    level_name: str,
    *,
    secrets: Iterable[str] = (),
    scrub_lan_ips: bool = False,
) -> RedactingLogFilter:
    """Configure root stdout logging and attach secret/username/IP redaction to all handlers."""
    import sys

    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )
    redactor = RedactingLogFilter(secrets=secrets, scrub_lan_ips=scrub_lan_ips)
    attach_redacting_logging(logging.getLogger(), redactor)
    return redactor
