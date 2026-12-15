"""Contract validation tests against shared/contract/sc_telemetry_contract.schema.json."""

from __future__ import annotations

import json

import jsonschema

from sc_bridge.allowlist import resolve_contract_dir
from sc_bridge.capability import CapabilityDetector
from sc_bridge.cli import BridgeConfig, BridgeRunner
from sc_bridge.mock_source import MockTelemetrySource
from sc_bridge.normalizer import TelemetryNormalizer
from sc_bridge.throttler import TelemetryThrottler
from sc_bridge.ws_transport import build_envelope


def _validator() -> jsonschema.Draft202012Validator:
    schema_path = resolve_contract_dir() / "sc_telemetry_contract.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(
        schema,
        format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
    )


def test_all_ws_envelope_types_match_contract_schema() -> None:
    validator = _validator()
    runner = BridgeRunner(BridgeConfig(mock=True, transport="ws"))
    cap = CapabilityDetector()
    mock = MockTelemetrySource("5x_cycle")
    cap.set_mock_capabilities(
        patch_mode=mock.patch_mode,
        actions_supported=mock.actions_supported,
        raw_actions=mock.list_triggerable_actions(),
    )
    runner.capability = cap

    envelopes = [
        build_envelope("hello", runner.build_hello_payload(), 1),
        build_envelope(
            "hello_ack",
            {
                "accepted": True,
                "app_version": "1.0.0",
                "mqtt_connected": True,
                "mock_mode_requested": False,
                "server_time": "2026-12-13T03:30:00.000000Z",
            },
            2,
        ),
        build_envelope("status", runner.build_status_payload(), 3),
        build_envelope(
            "command",
            {
                "request_id": "req-1",
                "kind": "game_action",
                "action_name": "v_invoke_ping",
                "hold_ms": 500,
                "control": None,
                "source_entity": "button.sc_cmd_ship_radar_ping",
            },
            4,
        ),
        build_envelope(
            "command_ack",
            {
                "request_id": "req-1",
                "kind": "game_action",
                "action_name": "v_invoke_ping",
                "accepted": True,
                "status": "OK",
                "message": "Action triggered",
            },
            5,
        ),
        build_envelope("ping", {"nonce": "abc123"}, 6),
        build_envelope("pong", {"nonce": "abc123"}, 7),
    ]

    for env in envelopes:
        validator.validate(env)


def test_mock_scenarios_and_throttled_telemetry_match_contract_schema() -> None:
    validator = _validator()

    for scenario in ("5x_cycle", "4x_cycle", "on_foot", "vitals_alert", "high_rate"):
        src = MockTelemetrySource(scenario)
        norm = TelemetryNormalizer()
        throttler = TelemetryThrottler(max_hz=5.0)

        for idx in range(25):
            raw = src.next_frame()
            normalized = norm.normalize(
                raw,
                source_mode="mock",
                patch_mode=src.patch_mode,
                frame_seq=idx + 1,
                game_spawned=True,
            )
            validator.validate(build_envelope("telemetry", normalized, idx + 1))

            filtered = throttler.filter(normalized, now=idx * 0.25)
            if filtered is not None:
                validator.validate(build_envelope("telemetry", filtered, idx + 1))
