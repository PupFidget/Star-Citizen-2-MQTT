"""Configuration loading and validation for Star Citizen Telemetry HA App."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

from . import __version__

_TRUTHY = {"1", "true", "yes", "on"}
_FALSY = {"0", "false", "no", "off"}
_VALID_LOG_LEVELS = {"debug", "info", "warning", "error"}


def _parse_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in _TRUTHY:
        return True
    if text in _FALSY:
        return False
    return default


def _parse_int(value: Any, default: int, name: str, minimum: int = 1, maximum: int | None = None) -> int:
    if value is None or str(value).strip() == "":
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid integer for {name}: {value!r}") from exc
    if parsed < minimum or (maximum is not None and parsed > maximum):
        raise ValueError(f"{name}={parsed} out of valid range [{minimum}, {maximum}]")
    return parsed


def _parse_float(value: Any, default: float, name: str, minimum: float = 0.01) -> float:
    if value is None or str(value).strip() == "":
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid float for {name}: {value!r}") from exc
    if parsed < minimum:
        raise ValueError(f"{name}={parsed} must be >= {minimum}")
    return parsed


@dataclass(slots=True)
class AppConfig:
    """Runtime configuration for the Home Assistant App."""

    ws_host: str = "0.0.0.0"
    ws_port: int = 8765
    ws_token: str = ""
    allow_insecure_no_token: bool = False
    ws_ping_interval: float = 10.0
    ws_dead_timeout: float = 30.0
    ws_ssl: bool = False
    ws_certfile: str = ""
    ws_keyfile: str = ""
    ws_max_msg_size: int = 65536
    ws_max_connections: int = 4
    command_rate_limit_per_sec: int = 5
    ingress_host: str = "0.0.0.0"
    ingress_port: int = 8099
    mqtt_host: str = ""
    mqtt_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_ssl: bool = False
    mqtt_keepalive: int = 10
    mqtt_client_id: str = "sc_telemetry_ha_app"
    discovery_prefix: str = "homeassistant"
    topic_prefix: str = "starcitizen/telemetry"
    scrub_lan_ips: bool = False
    log_level: str = "info"
    app_version: str = __version__

    def redacted_dict(self) -> dict[str, Any]:
        """Return a dict safe for logging/diagnostics with secrets masked."""
        return {
            "ws_host": self.ws_host,
            "ws_port": self.ws_port,
            "ws_token": "***" if self.ws_token else "",
            "allow_insecure_no_token": self.allow_insecure_no_token,
            "ws_ping_interval": self.ws_ping_interval,
            "ws_dead_timeout": self.ws_dead_timeout,
            "ws_ssl": self.ws_ssl,
            "ws_certfile": self.ws_certfile,
            "ws_keyfile": "***" if self.ws_keyfile else "",
            "ws_max_msg_size": self.ws_max_msg_size,
            "ws_max_connections": self.ws_max_connections,
            "command_rate_limit_per_sec": self.command_rate_limit_per_sec,
            "ingress_host": self.ingress_host,
            "ingress_port": self.ingress_port,
            "mqtt_host": self.mqtt_host,
            "mqtt_port": self.mqtt_port,
            "mqtt_username": self.mqtt_username,
            "mqtt_password": "***" if self.mqtt_password else "",
            "mqtt_ssl": self.mqtt_ssl,
            "mqtt_keepalive": self.mqtt_keepalive,
            "mqtt_client_id": self.mqtt_client_id,
            "discovery_prefix": self.discovery_prefix,
            "topic_prefix": self.topic_prefix,
            "scrub_lan_ips": self.scrub_lan_ips,
            "log_level": self.log_level,
            "app_version": self.app_version,
        }


def load_config(
    environ: Mapping[str, str] | None = None,
    options_path: Path | str | None = Path("/data/options.json"),
) -> AppConfig:
    """Load AppConfig from /data/options.json (if present) and SC_* environment variables."""
    env = os.environ if environ is None else environ
    opts: dict[str, Any] = {}

    if options_path is not None:
        path = Path(options_path)
        try:
            if path.is_file():
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    opts = raw
        except PermissionError:
            # S6 run preamble exports Supervisor options to SC_* env vars before dropping privileges.
            opts = {}

    def _pick(env_key: str, opt_key: str, default: Any) -> Any:
        if env_key in env:
            val = env[env_key]
            if val != "" or opt_key not in opts:
                return val
        if opt_key in opts and opts[opt_key] is not None:
            return opts[opt_key]
        return default

    ws_host = str(env.get("SC_WS_HOST", "0.0.0.0") or "0.0.0.0")
    ws_port = _parse_int(_pick("SC_WS_PORT", "ws_port", 8765), 8765, "ws_port", 1, 65535)
    ws_token = str(_pick("SC_WS_TOKEN", "ws_token", "") or "")
    allow_insecure = _parse_bool(env.get("SC_ALLOW_INSECURE_NO_TOKEN", False), False)
    ws_ping_interval = _parse_float(env.get("SC_WS_PING_INTERVAL", 10.0), 10.0, "SC_WS_PING_INTERVAL", 0.05)
    ws_dead_timeout = _parse_float(env.get("SC_WS_DEAD_TIMEOUT", 30.0), 30.0, "SC_WS_DEAD_TIMEOUT", 0.1)
    ws_ssl = _parse_bool(_pick("SC_WS_SSL", "ws_ssl", False), False)
    ws_certfile = str(_pick("SC_WS_CERTFILE", "ws_certfile", "") or "").strip()
    ws_keyfile = str(_pick("SC_WS_KEYFILE", "ws_keyfile", "") or "").strip()
    ws_max_msg_size = _parse_int(env.get("SC_WS_MAX_MSG_SIZE", 65536), 65536, "SC_WS_MAX_MSG_SIZE", 1024, 1048576)
    ws_max_connections = _parse_int(env.get("SC_WS_MAX_CONNECTIONS", 4), 4, "SC_WS_MAX_CONNECTIONS", 1, 64)
    command_rate_limit_per_sec = _parse_int(
        env.get("SC_COMMAND_RATE_LIMIT", 5), 5, "SC_COMMAND_RATE_LIMIT", 1, 100
    )

    ingress_host = str(env.get("SC_INGRESS_HOST", "0.0.0.0") or "0.0.0.0")
    ingress_port = _parse_int(env.get("SC_INGRESS_PORT", 8099), 8099, "SC_INGRESS_PORT", 1, 65535)

    mqtt_host = str(_pick("SC_MQTT_HOST", "mqtt_host", "") or "")
    mqtt_port = _parse_int(_pick("SC_MQTT_PORT", "mqtt_port", 1883), 1883, "mqtt_port", 1, 65535)
    # Support both SC_MQTT_USER (SKILL.md) and SC_MQTT_USERNAME
    if "SC_MQTT_USER" in env and env["SC_MQTT_USER"] != "":
        mqtt_username = str(env["SC_MQTT_USER"])
    elif "SC_MQTT_USERNAME" in env and env["SC_MQTT_USERNAME"] != "":
        mqtt_username = str(env["SC_MQTT_USERNAME"])
    else:
        mqtt_username = str(opts.get("mqtt_username") or "")
    mqtt_password = str(_pick("SC_MQTT_PASSWORD", "mqtt_password", "") or "")
    mqtt_ssl = _parse_bool(_pick("SC_MQTT_SSL", "mqtt_ssl", False), False)
    mqtt_keepalive = _parse_int(env.get("SC_MQTT_KEEPALIVE", 10), 10, "SC_MQTT_KEEPALIVE", 1, 3600)
    mqtt_client_id = str(env.get("SC_MQTT_CLIENT_ID", "sc_telemetry_ha_app") or "sc_telemetry_ha_app")

    discovery_prefix = str(env.get("SC_DISCOVERY_PREFIX", "homeassistant") or "homeassistant").strip("/")
    topic_prefix = str(env.get("SC_TOPIC_PREFIX", "starcitizen/telemetry") or "starcitizen/telemetry").strip("/")
    scrub_lan_ips = _parse_bool(_pick("SC_SCRUB_LAN_IPS", "scrub_lan_ips", False), False)

    log_level = str(_pick("SC_LOG_LEVEL", "log_level", "info") or "info").strip().lower()
    if log_level not in _VALID_LOG_LEVELS:
        log_level = "info"

    app_version = str(env.get("SC_APP_VERSION", __version__) or __version__)

    return AppConfig(
        ws_host=ws_host,
        ws_port=ws_port,
        ws_token=ws_token,
        allow_insecure_no_token=allow_insecure,
        ws_ping_interval=ws_ping_interval,
        ws_dead_timeout=ws_dead_timeout,
        ws_ssl=ws_ssl,
        ws_certfile=ws_certfile,
        ws_keyfile=ws_keyfile,
        ws_max_msg_size=ws_max_msg_size,
        ws_max_connections=ws_max_connections,
        command_rate_limit_per_sec=command_rate_limit_per_sec,
        ingress_host=ingress_host,
        ingress_port=ingress_port,
        mqtt_host=mqtt_host,
        mqtt_port=mqtt_port,
        mqtt_username=mqtt_username,
        mqtt_password=mqtt_password,
        mqtt_ssl=mqtt_ssl,
        mqtt_keepalive=mqtt_keepalive,
        mqtt_client_id=mqtt_client_id,
        discovery_prefix=discovery_prefix,
        topic_prefix=topic_prefix,
        scrub_lan_ips=scrub_lan_ips,
        log_level=log_level,
        app_version=app_version,
    )
