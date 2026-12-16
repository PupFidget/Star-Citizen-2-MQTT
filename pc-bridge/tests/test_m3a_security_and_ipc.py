"""Unit tests for Milestone 3A security hardening, entity filtering, and IPC."""

from __future__ import annotations

import asyncio
import io
import json
import logging
import ssl
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from sc_bridge.allowlist import ActionAllowlist, ActionRateLimiter, validate_mqtt_segment, validate_topic_prefix
from sc_bridge.cli import BridgeConfig, BridgeRunner
from sc_bridge.discovery import build_discovery_configs
from sc_bridge.ipc import IpcWorkerController
from sc_bridge.mock_source import MockTelemetrySource
from sc_bridge.normalizer import TelemetryNormalizer
from sc_bridge.privacy import RedactingLogFilter, scrub_sensitive_text
from sc_bridge.ws_transport import WebSocketTransport, build_envelope, is_non_loopback_ws_url


def test_entity_catalog_parity_and_mqtt_segment_regex() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    catalog = json.loads((repo_root / "shared" / "contract" / "entity_catalog.json").read_text(encoding="utf-8"))
    entities = catalog["entities"]
    assert len(entities) == 125

    discovery_topics = build_discovery_configs()
    discovery_eids = {cfg["default_entity_id"].split(".", 1)[1] for cfg in discovery_topics.values()}
    catalog_eids = {item["entity_id"] for item in entities}
    assert catalog_eids == discovery_eids

    for eid in catalog_eids:
        assert validate_mqtt_segment(eid) == eid

    for bad in ("Upper", "bad-dash", "has space", "a/b", "wild+card", "hash#tag", ""):
        with pytest.raises(ValueError):
            validate_mqtt_segment(bad)

    assert validate_topic_prefix("starcitizen/telemetry") == "starcitizen/telemetry"
    with pytest.raises(ValueError):
        validate_topic_prefix("starcitizen/BadPrefix")


def test_contract_v1_1_schema_supports_config_update_and_filters() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    schema = json.loads(
        (repo_root / "shared" / "contract" / "sc_telemetry_contract.schema.json").read_text(encoding="utf-8")
    )
    validator = jsonschema.Draft202012Validator(
        schema,
        format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
    )

    runner = BridgeRunner(
        BridgeConfig(
            mock=True,
            disabled_sensors=["sc_ship_ffb_gunfire"],
            disabled_controls=["sc_cmd_ship_lights"],
        )
    )
    hello_env = build_envelope("hello", runner.build_hello_payload(), 1)
    validator.validate(hello_env)

    cfg_env = build_envelope(
        "config_update",
        {
            "entity_filters": {
                "disabled_sensors": ["sc_ship_ffb_gunfire"],
                "disabled_controls": ["sc_cmd_ship_lights"],
            },
            "max_hz": 5.0,
            "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
        },
        2,
    )
    validator.validate(cfg_env)

    bad_cfg_env = build_envelope(
        "config_update",
        {
            "entity_filters": {
                "disabled_sensors": ["INVALID-ENTITY"],
                "disabled_controls": [],
            }
        },
        3,
    )
    with pytest.raises(jsonschema.ValidationError):
        validator.validate(bad_cfg_env)

    ack_env = build_envelope(
        "command_ack",
        {
            "request_id": "req-disabled",
            "kind": "game_action",
            "action_name": "v_lights",
            "accepted": False,
            "status": "REJECTED_DISABLED_BY_USER",
            "message": "Disabled by user",
        },
        4,
    )
    validator.validate(ack_env)


def test_allowlist_disabled_controls_and_denylist_precedence() -> None:
    allowlist = ActionAllowlist()

    # Denylist always takes precedence even if someone puts it in disabled_controls
    blocked = allowlist.validate_action(
        "v_self_destruct",
        disabled_controls=["v_self_destruct", "sc_cmd_ship_lights"],
    )
    assert blocked.accepted is False
    assert blocked.status == "REJECTED_BLOCKED"

    # Disabled by entity_id or action_name -> REJECTED_DISABLED_BY_USER
    by_eid = allowlist.validate_action("v_lights", disabled_controls=["sc_cmd_ship_lights"])
    assert by_eid.accepted is False
    assert by_eid.status == "REJECTED_DISABLED_BY_USER"

    by_action = allowlist.validate_action("v_lights", disabled_controls=["v_lights"])
    assert by_action.accepted is False
    assert by_action.status == "REJECTED_DISABLED_BY_USER"


def test_action_rate_limiter_per_entity() -> None:
    now = 100.0
    limiter = ActionRateLimiter(max_calls=5, window_seconds=1.0, time_fn=lambda: now)

    for _ in range(5):
        assert limiter.allow("v_lights") is True
    assert limiter.allow("v_lights") is False
    # Independent action still permitted
    assert limiter.allow("v_invoke_ping") is True

    now += 1.01
    assert limiter.allow("v_lights") is True


@pytest.mark.asyncio
async def test_bridge_runner_group_omission_and_rate_limit() -> None:
    runner = BridgeRunner(
        BridgeConfig(
            mock=True,
            disabled_sensors=["sc_ship_ffb_gunfire", "sc_ship_ffb_stick_shaker"],
            disabled_controls=["sc_cmd_ship_lights"],
            command_rate_limit_per_sec=2,
        )
    )
    await runner.source.start(runner.capability)

    src = MockTelemetrySource("5x_cycle")
    raw = next(
        frame
        for frame in (src.next_frame() for _ in range(40))
        if frame.get("force_feedback") is not None
    )
    norm = TelemetryNormalizer().normalize(
        raw,
        source_mode="mock",
        patch_mode="5.x",
        frame_seq=1,
        game_spawned=True,
    )
    assert norm["force_feedback"] is not None
    filtered = runner._apply_group_filters(norm)
    assert filtered["force_feedback"] is None
    assert "force_feedback" not in filtered["changed_groups"]

    # Disabled control rejected
    ack_disabled = await runner.handle_command(
        {"request_id": "r1", "kind": "game_action", "action_name": "v_lights"}
    )
    assert ack_disabled["accepted"] is False
    assert ack_disabled["status"] == "REJECTED_DISABLED_BY_USER"

    # Rate limit enforced after 2 calls/sec
    for idx in range(2):
        ack_ok = await runner.handle_command(
            {"request_id": f"p{idx}", "kind": "game_action", "action_name": "v_invoke_ping", "hold_ms": 200}
        )
        assert ack_ok["accepted"] is True
    ack_rl = await runner.handle_command(
        {"request_id": "p_rl", "kind": "game_action", "action_name": "v_invoke_ping", "hold_ms": 200}
    )
    assert ack_rl["accepted"] is False
    assert ack_rl["status"] == "RATE_LIMITED"


def test_ws_transport_tls_warning_and_limits(tmp_path: Path) -> None:
    assert is_non_loopback_ws_url("ws://192.0.2.50:8765/ws") is True
    assert is_non_loopback_ws_url("ws://homeassistant.local:8765/ws") is True
    assert is_non_loopback_ws_url("ws://127.0.0.1:8765/ws") is False
    assert is_non_loopback_ws_url("ws://localhost:8765/ws") is False
    assert is_non_loopback_ws_url("wss://192.0.2.50:8765/ws") is False

    ws_plain = WebSocketTransport("ws://127.0.0.1:8765/ws", hello_provider=dict)
    kwargs_plain = ws_plain._connect_kwargs()
    assert kwargs_plain["max_size"] == 65536
    assert "ssl" not in kwargs_plain

    ws_tls = WebSocketTransport("wss://ha.local:8765/ws", hello_provider=dict)
    kwargs_tls = ws_tls._connect_kwargs()
    assert isinstance(kwargs_tls["ssl"], ssl.SSLContext)
    assert kwargs_tls["ssl"].minimum_version == ssl.TLSVersion.TLSv1_2


def test_privacy_scrub_and_log_filter() -> None:
    text = (
        r'Authorization: Bearer super-secret-tok path=C:\Users\TestUser\AppData\Local\x '
        r'json="C:\\Users\\SecondUser\\cfg.json" fwd=c:/Users/ThirdUser/log '
        r'--ws-token cli-tok-99 ?token=qry-tok-77 user=DESKTOP\CustomPilot '
        'mqtt_password=my-mqtt-pass /home/alice/file'
    )
    scrubbed = scrub_sensitive_text(
        text,
        secrets=["super-secret-tok", "my-mqtt-pass"],
        usernames=["CustomPilot"],
    )
    for leaked in (
        "super-secret-tok",
        "my-mqtt-pass",
        "cli-tok-99",
        "qry-tok-77",
        "TestUser",
        "SecondUser",
        "ThirdUser",
        "CustomPilot",
        "alice",
    ):
        assert leaked not in scrubbed
    assert "[REDACTED]" in scrubbed
    assert "<REDACTED>" in scrubbed

    # Handler-level redaction must sanitize child logger records and exception tracebacks
    from sc_bridge.privacy import attach_redacting_logging

    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    test_root = logging.getLogger("test_redaction_root")
    test_root.handlers.clear()
    test_root.propagate = False
    test_root.setLevel(logging.INFO)
    test_root.addHandler(handler)
    redactor = RedactingLogFilter(["top-secret-token"], usernames=["CustomPilot"])
    attach_redacting_logging(test_root, redactor)

    child_logger = logging.getLogger("test_redaction_root.child")
    try:
        raise RuntimeError(r"Bearer top-secret-token C:\Users\PilotUser\config.json user=CustomPilot")
    except RuntimeError:
        child_logger.exception("Child failure for CustomPilot with ws_token=top-secret-token")

    logged_output = buf.getvalue()
    assert "top-secret-token" not in logged_output
    assert "PilotUser" not in logged_output
    assert "CustomPilot" not in logged_output
    assert "[REDACTED]" in logged_output
    assert "<REDACTED>" in logged_output
    test_root.handlers.clear()


@pytest.mark.asyncio
async def test_ipc_worker_controller_lifecycle_and_redaction() -> None:
    out_buf = io.StringIO()
    in_buf = io.StringIO("")
    controller = IpcWorkerController(in_buf, out_buf, status_interval=0.2)

    await controller.handle_command_dict(
        {
            "cmd": "start",
            "config": {
                "mock": True,
                "mock_scenario": "5x_cycle",
                "transport": "ws",
                "ws_url": "ws://127.0.0.1:19999/ws",
                "ws_token": "ipc-secret-token-value",
                "max_hz": 5.0,
                "disabled_sensors": ["sc_ship_ffb_gunfire"],
                "disabled_controls": ["sc_cmd_ship_lights"],
            },
        }
    )
    await asyncio.sleep(0.1)

    await controller.handle_command_dict(
        {
            "cmd": "update_config",
            "config": {
                "mock": True,
                "mock_scenario": "5x_cycle",
                "transport": "ws",
                "ws_url": "ws://127.0.0.1:19999/ws",
                "ws_token": "ipc-secret-token-value",
                "max_hz": 3.0,
                "expose_uec_balance": False,
                "strip_entity_ids": True,
                "disabled_sensors": ["sc_ship_ffb_gunfire", "sc_ship_ffb_stick_shaker"],
                "disabled_controls": [],
            },
        }
    )
    assert controller._runner is not None
    assert controller._runner.throttler.max_hz == 3.0
    assert controller._runner.normalizer.expose_uec_balance is False
    assert controller._runner._disabled_sensors == ["sc_ship_ffb_gunfire", "sc_ship_ffb_stick_shaker"]
    assert controller._runner._disabled_controls == []

    cont = await controller.handle_command_dict({"cmd": "stop"})
    assert cont is False

    raw_output = out_buf.getvalue()
    assert "ipc-secret-token-value" not in raw_output
    lines = [json.loads(line) for line in raw_output.strip().splitlines() if line.strip()]
    assert any(item["event"] == "status" for item in lines)


@pytest.mark.asyncio
async def test_tiered_smart_ip_sanitization_and_ipc_live_toggle() -> None:
    lan_pi = "192." + "168.1.50"
    lan_docker = "172." + "30.32.2"
    lan_pc = "10." + "0.0.9"
    tailscale_ip = "100." + "64.12.34"
    sample = (
        f"grpc=127.0.0.1:2942 v6loop=[::1]:8765 bind=0.0.0.0:8765 :: "
        f"pub4=8.8.8.8:8765 pub4b=93.184.216.34 pub6=[2001:4860:4860::8888]:8765 bare6=2001:4860:4860::8844 "
        f"pi={lan_pi}:8765 docker={lan_docker} pc={lan_pc} pi2={lan_pi}:8123 ts={tailscale_ip} ll6=fe80::1%eth0 "
        f"ver=v1.0.6 ver4=v1.2.3.4 time=12:34:56 mac=aa:bb:cc:dd:ee:ff"
    )

    # Live default (scrub_lan_ips=False): loopback & LAN preserved; public ALWAYS redacted
    live_default = scrub_sensitive_text(sample, scrub_lan_ips=False)
    assert "127.0.0.1:2942" in live_default
    assert "[::1]:8765" in live_default
    assert "0.0.0.0:8765" in live_default
    assert f"{lan_pi}:8765" in live_default
    assert lan_docker in live_default
    assert lan_pc in live_default
    assert tailscale_ip in live_default
    assert "fe80::1%eth0" in live_default
    assert "8.8.8.8" not in live_default
    assert "93.184.216.34" not in live_default
    assert "2001:4860:4860::8888" not in live_default
    assert "2001:4860:4860::8844" not in live_default
    assert "<PUBLIC_IP_REDACTED>:8765" in live_default
    assert "[<PUBLIC_IP_REDACTED>]:8765" in live_default
    assert "v1.0.6" in live_default
    assert "v1.2.3.4" in live_default
    assert "12:34:56" in live_default
    assert "aa:bb:cc:dd:ee:ff" in live_default

    # Scrubbed LAN mode (scrub_lan_ips=True): consistent <LAN_IP_N> tokens, loopback still preserved
    # Note: IPv6 passes run before IPv4 pass, so fe80::1 receives <LAN_IP_1>, then IPv4 LAN IPs receive <LAN_IP_2>..5
    lan_map: dict[str, str] = {}
    masked = scrub_sensitive_text(sample, scrub_lan_ips=True, lan_ip_map=lan_map)
    assert "127.0.0.1:2942" in masked
    assert "[::1]:8765" in masked
    assert "0.0.0.0:8765" in masked
    assert lan_pi not in masked
    assert lan_docker not in masked
    assert lan_pc not in masked
    assert tailscale_ip not in masked
    assert "fe80::1" not in masked
    assert "<LAN_IP_1>" in masked
    assert "%eth0" not in masked
    assert "<LAN_IP_2>:8765" in masked
    assert "<LAN_IP_2>:8123" in masked  # Same host reuses <LAN_IP_2>
    assert "<LAN_IP_3>" in masked
    assert "<LAN_IP_4>" in masked
    assert "<LAN_IP_5>" in masked
    assert "v1.2.3.4" in masked

    # IPC live update_config toggles RedactingLogFilter.scrub_lan_ips without restarting runner
    out_buf = io.StringIO()
    in_buf = io.StringIO("")
    controller = IpcWorkerController(in_buf, out_buf, status_interval=0.5)
    await controller.handle_command_dict(
        {
            "cmd": "start",
            "config": {
                "mock": True,
                "ws_url": "ws://127.0.0.1:19999/ws",
                "ws_token": "tok",
                "scrub_lan_ips": False,
            },
        }
    )
    assert lan_pi in controller._redactor.scrub(f"ws={lan_pi}:8765")
    assert "<PUBLIC_IP_REDACTED>:8765" in controller._redactor.scrub("pub=8.8.8.8:8765")

    await controller.handle_command_dict(
        {
            "cmd": "update_config",
            "config": {
                "mock": True,
                "ws_url": "ws://127.0.0.1:19999/ws",
                "ws_token": "tok",
                "scrub_lan_ips": True,
            },
        }
    )
    scrubbed_after = controller._redactor.scrub(f"ws={lan_pi}:8765")
    assert lan_pi not in scrubbed_after
    assert "<LAN_IP_1>:8765" in scrubbed_after
    await controller.handle_command_dict({"cmd": "stop"})
