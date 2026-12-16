"""Unit tests for configuration loading and HA App manifest validation."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

HA_APP_ROOT = Path(__file__).resolve().parents[1]
SC_TELEMETRY_DIR = HA_APP_ROOT / "sc_telemetry"
if str(SC_TELEMETRY_DIR) not in sys.path:
    sys.path.insert(0, str(SC_TELEMETRY_DIR))

from app.config import load_config  # noqa: E402


def test_default_config_has_no_hardcoded_secrets() -> None:
    cfg = load_config(environ={}, options_path=None)
    assert cfg.ws_port == 8765
    assert cfg.ws_token == ""
    assert cfg.allow_insecure_no_token is False
    assert cfg.ws_ping_interval == 10.0
    assert cfg.ws_dead_timeout == 30.0
    assert cfg.ingress_port == 8099
    assert cfg.mqtt_host == ""
    assert cfg.mqtt_port == 1883
    assert cfg.mqtt_username == ""
    assert cfg.mqtt_password == ""
    assert cfg.mqtt_ssl is False
    assert cfg.mqtt_keepalive == 10


def test_env_overrides_and_options_precedence(tmp_path: Path) -> None:
    options_file = tmp_path / "options.json"
    options_file.write_text(
        json.dumps(
            {
                "ws_port": 9001,
                "ws_token": "from-options",
                "mqtt_host": "core-mosquitto",
                "mqtt_port": 1884,
                "mqtt_username": "mqtt_user",
                "mqtt_password": "secret-password",
                "mqtt_ssl": True,
                "log_level": "debug",
            }
        ),
        encoding="utf-8",
    )

    cfg_from_opts = load_config(environ={}, options_path=options_file)
    assert cfg_from_opts.ws_port == 9001
    assert cfg_from_opts.ws_token == "from-options"
    assert cfg_from_opts.mqtt_host == "core-mosquitto"
    assert cfg_from_opts.mqtt_port == 1884
    assert cfg_from_opts.mqtt_username == "mqtt_user"
    assert cfg_from_opts.mqtt_password == "secret-password"
    assert cfg_from_opts.mqtt_ssl is True
    assert cfg_from_opts.log_level == "debug"

    cfg_overridden = load_config(
        environ={
            "SC_WS_TOKEN": "from-env",
            "SC_WS_PING_INTERVAL": "5",
            "SC_WS_DEAD_TIMEOUT": "15",
            "SC_MQTT_KEEPALIVE": "12",
            "SC_ALLOW_INSECURE_NO_TOKEN": "true",
        },
        options_path=options_file,
    )
    assert cfg_overridden.ws_token == "from-env"
    assert cfg_overridden.ws_ping_interval == 5.0
    assert cfg_overridden.ws_dead_timeout == 15.0
    assert cfg_overridden.mqtt_keepalive == 12
    assert cfg_overridden.allow_insecure_no_token is True

    redacted = cfg_overridden.redacted_dict()
    assert redacted["ws_token"] == "***"
    assert redacted["mqtt_password"] == "***"
    assert "from-env" not in json.dumps(redacted)
    assert "secret-password" not in json.dumps(redacted)


def test_supervisor_manifests_valid() -> None:
    repo_yaml = yaml.safe_load((HA_APP_ROOT.parent / "repository.yaml").read_text(encoding="utf-8"))
    assert repo_yaml["name"]
    assert repo_yaml["url"]
    assert repo_yaml["maintainer"]

    config_yaml = yaml.safe_load((SC_TELEMETRY_DIR / "config.yaml").read_text(encoding="utf-8"))
    assert config_yaml["slug"] == "sc_telemetry"
    assert config_yaml["init"] is False
    assert set(config_yaml["arch"]) == {"amd64", "aarch64"}
    assert config_yaml["ingress"] is True
    assert config_yaml["ingress_port"] == 8099
    assert config_yaml["panel_icon"] == "mdi:space-station"
    assert config_yaml["ports"] == {"8765/tcp": 8765}
    assert "mqtt:need" in config_yaml["services"]
    assert "image" not in config_yaml

    opts = config_yaml["options"]
    assert opts["ws_token"] == ""
    assert opts["mqtt_host"] == ""
    assert opts["mqtt_username"] == ""
    assert opts["mqtt_password"] == ""

    build_yaml = yaml.safe_load((SC_TELEMETRY_DIR / "build.yaml").read_text(encoding="utf-8"))
    assert "amd64" in build_yaml["build_from"]
    assert "aarch64" in build_yaml["build_from"]
    assert "3.12-alpine3.20" in build_yaml["build_from"]["amd64"]
    assert "3.12-alpine3.20" in build_yaml["build_from"]["aarch64"]
