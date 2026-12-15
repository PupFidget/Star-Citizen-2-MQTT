from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiohttp
import jsonschema
import pytest
import yaml

REPO_ROOT = Path("/workspace") if Path("/workspace/shared/contract").is_dir() else Path(__file__).resolve().parents[2]
for _extra_path in (str(REPO_ROOT / "pc-bridge"), str(REPO_ROOT / "ha-app" / "sc_telemetry")):
    if _extra_path not in sys.path:
        sys.path.insert(0, _extra_path)

from app.discovery import build_discovery_configs  # noqa: E402
from test_e2e_smoke import MqttCollector  # noqa: E402

M2_MQTT_HOST = os.environ.get("SC_M2_MQTT_HOST", "mosquitto-m2")
M2_MQTT_PORT = int(os.environ.get("SC_M2_MQTT_PORT", "1883"))
M2_HA_WS_URL = os.environ.get("SC_M2_HA_WS_URL", "ws://ha-app-m2:8765/ws")
M2_HA_INGRESS_URL = os.environ.get("SC_M2_HA_INGRESS_URL", "http://ha-app-m2:8099").rstrip("/")
WS_TOKEN = os.environ.get("SC_WS_TOKEN", "ci-ephemeral-ws-token")

FORBIDDEN_PRO_CARDS = {
    "custom:material-options-card",
    "custom:material-template-card",
    "custom:material-graph-card",
    "custom:material-circle-progress-card",
}
ALLOWED_PRIMARY_CARDS = {
    "heading",
    "tile",
    "gauge",
    "history-graph",
    "custom:material-button-card",
    "custom:material-control-card",
    "custom:material-menu-card",
}
ALLOWED_NATIVE_CARDS = {
    "heading",
    "tile",
    "shortcut",
    "gauge",
    "history-graph",
}
M3_ICON_RE = re.compile(r"^m3rf?:[a-z0-9_]+$")
MDI_ICON_RE = re.compile(r"^mdi:[a-z0-9-]+$")
LAN_IP_RE = re.compile(r"\b(?:192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3})\b")


def _load_contract_schema() -> dict[str, Any]:
    return json.loads((REPO_ROOT / "shared" / "contract" / "sc_telemetry_contract.schema.json").read_text(encoding="utf-8"))


def _load_allowlist() -> dict[str, Any]:
    return json.loads((REPO_ROOT / "shared" / "contract" / "actions_allowlist.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def m2_mqtt_collector() -> MqttCollector:
    collector = MqttCollector(
        M2_MQTT_HOST,
        M2_MQTT_PORT,
        client_id=f"sc_m2_observer_{int(time.time() * 1000)}",
    )
    collector.start(timeout=15.0)
    collector.wait_for(
        lambda: collector.latest_payload("starcitizen/telemetry/status") == "online",
        timeout=20.0,
        description="ha-app-m2 initial MQTT status online",
    )
    try:
        yield collector
    finally:
        collector.stop()


def _stop_process(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8.0)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5.0)


def _sample_telemetry_payload(*, patch_mode: str, seated: bool, frame_seq: int) -> dict[str, Any]:
    is_5x = patch_mode == "5.x"
    vehicle: dict[str, Any] | None = None
    changed_groups = ["actor.vitals", "actor.state", "actor.environment"]
    events_list: list[dict[str, str]] = []
    if seated:
        changed_groups = ["vehicle.state", "vehicle.instruments", "weapons", *changed_groups]
        vehicle = {
            "state": {
                "name": "AEGS_Avenger_Titan",
                "raw_name": None,
                "class_name": "AEGS_Avenger_Titan",
                "manufacturer": "Aegis Dynamics",
                "type": "SPACESHIP",
                "lights_enabled": True,
                "doors": {"open_state": "CLOSED", "lock_state": "LOCKED"},
                "annunciators": {
                    "pwr": "NOMINAL",
                    "wpn": "NOMINAL",
                    "thr": "NOMINAL",
                    "shld": "NOMINAL" if is_5x else "OFF",
                    "cool": "NOMINAL",
                    "qdrv": "NOMINAL",
                    "radr": "NOMINAL",
                    "prox": "OFF",
                    "hit": "OFF",
                    "misl": "OFF",
                },
                "flight": {
                    "state": {
                        "is_landed": False,
                        "gear": "RETRACTED",
                        "vtol": "RETRACTED",
                        "transformation": "RETRACTED",
                    },
                    "settings": {
                        "ifcs_coupled": {"enabled": True, "active": True},
                        "ifcs_esp": {"enabled": True, "active": True},
                        "ifcs_gravity_compensation": {"enabled": True, "active": True},
                        "ifcs_g_safe": {"enabled": True, "active": True},
                        "ifcs_cruise_mode": {"enabled": False, "active": False},
                        "ifcs_spacebreak_enables_boost": False,
                        "ifcs_speed_limiter": {"enabled": True, "active": True},
                        "ifcs_proximity_assist": {"enabled": False, "active": False},
                        "ifcs_proximity_assist_landing": {"enabled": True, "active": False},
                        "ifcs_stability": {"enabled": True, "active": True},
                        "ifcs_core": {"enabled": True, "active": True},
                        "advanced_hud_enabled_scm": is_5x,
                        "advanced_hud_enabled_nav": False,
                        "advanced_hud_labels": True,
                        "course_prediction": True,
                        "ifcs_wind_compensation": {"enabled": True, "active": False},
                        "ifcs_g_safe_disabled_by_boost": False,
                        "ifcs_command_behaviour": {"enabled": False, "active": False},
                        "flight_light_amplification": False,
                    },
                    "instruments": {
                        "speed": 145.0,
                        "hydrogen_fuel": 0.91,
                        "quantum_fuel": 0.88,
                        "g_meter": {"current": 1.1, "max": 8.5},
                        "boost": {"engaged": False, "output": 0.0, "reserves": 1.0, "critical": False},
                        "altitude": 1200.0,
                        "radar_altitude": 450.0,
                        "vertical_speed_indicator": 3.5,
                        "atmospheric_density": 0.4,
                        "heading": 180.0,
                    },
                },
                "power": {
                    "powerplants": True,
                    "engines": True,
                    "weapons": True,
                    "coolers": True,
                    "life_support": True,
                    "gravity_generators": True,
                    "sensors": True,
                    "shield_generators": True,
                    "shield_emitters": True,
                },
                "shields": {"level": 0.95, "faces": [0.95, 0.95, 0.95, 0.95]} if is_5x else None,
                "health": 0.99 if is_5x else None,
                "master_mode": {"mode": "SCM", "spooled": False} if is_5x else None,
            }
        }
    else:
        events_list = [{"type": "ACTOR_LEAVE_SEAT"}]
        changed_groups.append("events")

    return {
        "source_mode": "live",
        "patch_mode": patch_mode,
        "frame_seq": frame_seq,
        "game_spawned": True,
        "changed_groups": changed_groups,
        "vehicle": vehicle,
        "weapons": None,
        "events": {"events": events_list} if events_list else None,
        "actor": {
            "vitals": {
                "health": {"current": 100.0, "max": 100.0},
                "oxygen": {"current": 99.0, "max": 100.0},
                "hunger": {"current": 92.0, "max": 100.0},
                "thirst": {"current": 90.0, "max": 100.0},
                "body_temperature": {"current": 37.0, "max": 42.0},
                "heart_rate": 70.0,
                "gravity": 1.0,
                "pressure": 1.0,
                "intoxication_level": 0,
            },
            "state": {
                "locomotion": "SEATED" if seated else "ON_FOOT",
                "crew_role": "PILOT" if seated else "UNSPECIFIED",
                "seat_name": "SeatDriver" if seated else "",
                "uec_balance": 125000,
            },
            "environment": {
                "external_temperature": 21.5,
                "ambient_radiation_rate": 0.0,
                "breathable_atmosphere": True,
            },
        },
        "force_feedback": None,
        "turret": None,
        "raw": None,
    }


def _wrap_envelope(msg_type: str, seq: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "type": msg_type,
        "seq": seq,
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "payload": payload,
    }


def test_m2_record_and_replay_e2e(m2_mqtt_collector: MqttCollector, tmp_path: Path) -> None:
    """Verify --record, --redact-pii, and --replay end-to-end against ha-app-m2 and mosquitto-m2."""
    record_file = tmp_path / "session_raw.jsonl"
    redacted_file = tmp_path / "session_redacted.jsonl"

    env = os.environ.copy()
    env["PYTHONPATH"] = f"{REPO_ROOT / 'pc-bridge'}{os.pathsep}{env.get('PYTHONPATH', '')}"
    env["SC_CONTRACT_DIR"] = str(REPO_ROOT / "shared" / "contract")

    # 1. Record a mock 5x_cycle session while streaming over WS to ha-app-m2
    rec_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "sc_bridge.cli",
            "--mock",
            "--mock-scenario",
            "5x_cycle",
            "--mock-hz",
            "20",
            "--max-hz",
            "10",
            "--record",
            str(record_file),
            "--ws-url",
            M2_HA_WS_URL,
            "--ws-token",
            WS_TOKEN,
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        m2_mqtt_collector.wait_for(
            lambda: (
                m2_mqtt_collector.latest_payload("starcitizen/telemetry/bridge/availability") == "online"
                and m2_mqtt_collector.latest_payload("starcitizen/telemetry/ship/instruments") is not None
                and m2_mqtt_collector.latest_payload("starcitizen/telemetry/pilot/vitals") is not None
            ),
            timeout=15.0,
            description="recorded mock session streaming to mosquitto-m2",
        )
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if record_file.is_file() and len([ln for ln in record_file.read_text(encoding="utf-8").splitlines() if ln.strip()]) >= 6:
                break
            time.sleep(0.1)
        assert record_file.is_file(), "Expected --record JSONL file to be created"
    finally:
        _stop_process(rec_proc)

    m2_mqtt_collector.wait_for(
        lambda: m2_mqtt_collector.latest_payload("starcitizen/telemetry/bridge/availability") == "offline",
        timeout=10.0,
        description="bridge/availability offline after stopping --record process",
    )

    recorded_lines = [ln for ln in record_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(recorded_lines) >= 6, f"Expected >= 6 recorded JSONL lines, got {len(recorded_lines)}"
    for ln in recorded_lines:
        parsed = json.loads(ln)
        assert isinstance(parsed, dict)

    # 2. Record with --redact-pii and verify uec_balance and numeric entity IDs are redacted
    red_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "sc_bridge.cli",
            "--mock",
            "--mock-scenario",
            "5x_cycle",
            "--mock-hz",
            "20",
            "--record",
            str(redacted_file),
            "--redact-pii",
            "--ws-url",
            M2_HA_WS_URL,
            "--ws-token",
            WS_TOKEN,
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            if redacted_file.is_file() and len([ln for ln in redacted_file.read_text(encoding="utf-8").splitlines() if ln.strip()]) >= 5:
                break
            time.sleep(0.1)
        assert redacted_file.is_file(), "Expected --redact-pii JSONL file to be created"
    finally:
        _stop_process(red_proc)

    m2_mqtt_collector.wait_for(
        lambda: m2_mqtt_collector.latest_payload("starcitizen/telemetry/bridge/availability") == "offline",
        timeout=10.0,
        description="bridge/availability offline after stopping --redact-pii record",
    )

    redacted_text = redacted_file.read_text(encoding="utf-8")
    assert "9876543210123" not in redacted_text, "Ship numeric entity ID was not redacted"
    assert "1122334455667" not in redacted_text, "Weapon numeric entity ID was not redacted"
    assert "7654321098765" not in redacted_text, "Weapon numeric entity ID was not redacted"
    for ln in [x for x in redacted_text.splitlines() if x.strip()]:
        row = json.loads(ln)
        row_str = json.dumps(row)
        if "uec_balance" in row_str:
            # Traverse to ensure uec_balance is not leaked as 125000
            assert '"uec_balance": 125000' not in row_str

    # 3. Replay recorded JSONL at accelerated speed into ha-app-m2 and verify MQTT output
    before_bridge_state = len(m2_mqtt_collector.snapshot_topic("starcitizen/telemetry/bridge/state"))
    before_vitals = len(m2_mqtt_collector.snapshot_topic("starcitizen/telemetry/pilot/vitals"))
    rep_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "sc_bridge.cli",
            "--replay",
            str(record_file),
            "--replay-speed",
            "5.0",
            "--ws-url",
            M2_HA_WS_URL,
            "--ws-token",
            WS_TOKEN,
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        m2_mqtt_collector.wait_for(
            lambda: (
                any(
                    json.loads(p).get("source_mode") == "replay"
                    for p, _r, _q, _t in m2_mqtt_collector.snapshot_topic("starcitizen/telemetry/bridge/state")[before_bridge_state:]
                )
                and len(m2_mqtt_collector.snapshot_topic("starcitizen/telemetry/pilot/vitals")) > before_vitals
            ),
            timeout=15.0,
            description="replay telemetry observed with source_mode=replay on mosquitto-m2",
        )
    finally:
        _stop_process(rep_proc)

    m2_mqtt_collector.wait_for(
        lambda: m2_mqtt_collector.latest_payload("starcitizen/telemetry/bridge/availability") == "offline",
        timeout=10.0,
        description="bridge/availability offline after replay teardown",
    )


def test_m2_dynamic_availability_transitions(m2_mqtt_collector: MqttCollector) -> None:
    """Verify 4.x -> 5.x -> on_foot -> menu/no-frame availability transitions on mosquitto-m2."""
    schema = _load_contract_schema()

    async def _drive_transitions() -> None:
        timeout = aiohttp.ClientTimeout(total=20.0)
        seq = 0
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.ws_connect(
                M2_HA_WS_URL,
                headers={"Authorization": f"Bearer {WS_TOKEN}"},
            ) as ws:
                # Phase 1: LIVE 4.x seated
                seq += 1
                hello_4x = _wrap_envelope(
                    "hello",
                    seq,
                    {
                        "bridge_version": "1.0.0",
                        "source_mode": "live",
                        "patch_mode": "4.x",
                        "game_connected": True,
                        "game_spawned": True,
                        "actions_supported": False,
                        "triggerable_actions": [],
                        "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
                    },
                )
                jsonschema.validate(hello_4x, schema)
                await ws.send_json(hello_4x)

                seq += 1
                frame_4x = _wrap_envelope("telemetry", seq, _sample_telemetry_payload(patch_mode="4.x", seated=True, frame_seq=1))
                jsonschema.validate(frame_4x, schema)
                await ws.send_json(frame_4x)

                await asyncio.to_thread(
                    m2_mqtt_collector.wait_for,
                    lambda: (
                        m2_mqtt_collector.latest_payload("starcitizen/telemetry/bridge/availability") == "online"
                        and m2_mqtt_collector.latest_payload("starcitizen/telemetry/ship/availability") == "online"
                        and m2_mqtt_collector.latest_payload("starcitizen/telemetry/pilot/availability") == "online"
                        and m2_mqtt_collector.latest_payload("starcitizen/telemetry/actions/availability") == "offline"
                    ),
                    10.0,
                    "4.x seated availability (actions offline)",
                )

                # Phase 2: 5.x seated
                seq += 1
                hello_5x = _wrap_envelope(
                    "hello",
                    seq,
                    {
                        "bridge_version": "1.0.0",
                        "source_mode": "live",
                        "patch_mode": "5.x",
                        "game_connected": True,
                        "game_spawned": True,
                        "actions_supported": True,
                        "triggerable_actions": [
                            {
                                "action_name": "v_lights",
                                "category": "lights_controller",
                                "holdable": False,
                                "allowlisted": True,
                                "blocked_reason": None,
                            }
                        ],
                        "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
                    },
                )
                jsonschema.validate(hello_5x, schema)
                await ws.send_json(hello_5x)

                seq += 1
                frame_5x = _wrap_envelope("telemetry", seq, _sample_telemetry_payload(patch_mode="5.x", seated=True, frame_seq=2))
                jsonschema.validate(frame_5x, schema)
                await ws.send_json(frame_5x)

                await asyncio.to_thread(
                    m2_mqtt_collector.wait_for,
                    lambda: (
                        m2_mqtt_collector.latest_payload("starcitizen/telemetry/actions/availability") == "online"
                        and m2_mqtt_collector.latest_payload("starcitizen/telemetry/ship/availability") == "online"
                        and m2_mqtt_collector.latest_payload("starcitizen/telemetry/pilot/availability") == "online"
                    ),
                    10.0,
                    "5.x seated availability (actions online)",
                )

                # Phase 3: On foot (ship offline, pilot online)
                seq += 1
                frame_on_foot = _wrap_envelope("telemetry", seq, _sample_telemetry_payload(patch_mode="5.x", seated=False, frame_seq=3))
                jsonschema.validate(frame_on_foot, schema)
                await ws.send_json(frame_on_foot)

                await asyncio.to_thread(
                    m2_mqtt_collector.wait_for,
                    lambda: (
                        m2_mqtt_collector.latest_payload("starcitizen/telemetry/ship/availability") == "offline"
                        and m2_mqtt_collector.latest_payload("starcitizen/telemetry/pilot/availability") == "online"
                    ),
                    10.0,
                    "on_foot availability (ship offline, pilot online)",
                )

                # Phase 4: Menu / no-frame spawn guard (ship & pilot offline, status online)
                seq += 1
                status_menu = _wrap_envelope(
                    "status",
                    seq,
                    {
                        "game_connected": True,
                        "game_spawned": False,
                        "patch_mode": "5.x",
                        "actions_supported": True,
                        "reconnect_attempt": 0,
                        "next_retry_seconds": None,
                        "error_code": None,
                        "message": "No frames for >15s (menu or loading)",
                    },
                )
                jsonschema.validate(status_menu, schema)
                await ws.send_json(status_menu)

                await asyncio.to_thread(
                    m2_mqtt_collector.wait_for,
                    lambda: (
                        m2_mqtt_collector.latest_payload("starcitizen/telemetry/ship/availability") == "offline"
                        and m2_mqtt_collector.latest_payload("starcitizen/telemetry/pilot/availability") == "offline"
                        and m2_mqtt_collector.latest_payload("starcitizen/telemetry/status") == "online"
                    ),
                    10.0,
                    "menu/no-frame availability (ship & pilot offline)",
                )

    asyncio.run(_drive_transitions())

    m2_mqtt_collector.wait_for(
        lambda: (
            m2_mqtt_collector.latest_payload("starcitizen/telemetry/bridge/availability") == "offline"
            and m2_mqtt_collector.latest_payload("starcitizen/telemetry/actions/availability") == "offline"
        ),
        timeout=10.0,
        description="bridge and actions offline after WS close",
    )


def test_m2_ingress_ui_and_mock_toggle(m2_mqtt_collector: MqttCollector) -> None:
    """Verify Ingress HTML, relative paths, static assets, APIs, /ws-ui, and local mock toggle."""

    async def _run_ingress_checks() -> None:
        timeout = aiohttp.ClientTimeout(total=15.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            # 1. GET /
            async with session.get(f"{M2_HA_INGRESS_URL}/") as resp:
                assert resp.status == 200
                assert "text/html" in resp.headers.get("Content-Type", "")
                html = await resp.text()
                assert "Star Citizen" in html
                # Relative-path assertions for HA Ingress proxy compatibility
                assert '"/api/' not in html and "'/api/" not in html
                assert '"/static/' not in html and "'/static/" not in html
                assert '"/ws-ui' not in html and "'/ws-ui" not in html

                # Verify any referenced ./static/* assets return HTTP 200 and use relative paths
                static_refs = re.findall(r"""(?:src|href)=["'](\./static/[^"']+)["']""", html)
                for ref in static_refs:
                    rel_path = ref.lstrip("./")
                    async with session.get(f"{M2_HA_INGRESS_URL}/{rel_path}") as asset_resp:
                        assert asset_resp.status == 200, f"Static asset {ref} returned {asset_resp.status}"
                        asset_body = await asset_resp.text()
                        assert '"/api/' not in asset_body and "'/api/" not in asset_body
                        assert '"/static/' not in asset_body and "'/static/" not in asset_body

            # 2. GET /api/status
            async with session.get(f"{M2_HA_INGRESS_URL}/api/status") as resp:
                assert resp.status == 200
                st = await resp.json()
                assert st["mqtt_connected"] is True
                assert "patch_mode" in st
                assert "source_mode" in st
                assert "mock_running" in st

            # 3. POST /api/mock/toggle -> enable local mock
            async with session.post(f"{M2_HA_INGRESS_URL}/api/mock/toggle", json={"enabled": True}) as resp:
                assert resp.status == 200
                toggle_on = await resp.json()
                assert toggle_on["mock_running"] is True
                assert toggle_on["target"] == "local"

            await asyncio.to_thread(
                m2_mqtt_collector.wait_for,
                lambda: (
                    m2_mqtt_collector.latest_payload("starcitizen/telemetry/bridge/availability") == "online"
                    and m2_mqtt_collector.latest_payload("starcitizen/telemetry/ship/availability") == "online"
                    and m2_mqtt_collector.latest_payload("starcitizen/telemetry/pilot/availability") == "online"
                    and m2_mqtt_collector.latest_payload("starcitizen/telemetry/actions/availability") == "online"
                    and m2_mqtt_collector.latest_payload("starcitizen/telemetry/ship/instruments") is not None
                    and m2_mqtt_collector.latest_payload("starcitizen/telemetry/pilot/vitals") is not None
                ),
                10.0,
                "local mock simulator publishes telemetry to mosquitto-m2",
            )

            # 4. GET /api/telemetry
            async with session.get(f"{M2_HA_INGRESS_URL}/api/telemetry") as resp:
                assert resp.status == 200
                telemetry = await resp.json()
                assert telemetry.get("source_mode") == "mock"
                assert isinstance(telemetry.get("vehicle"), dict)
                assert isinstance(telemetry.get("actor"), dict)

            # 5. WebSocket /ws-ui
            async with session.ws_connect(f"{M2_HA_INGRESS_URL.replace('http://', 'ws://')}/ws-ui") as ws_ui:
                msg = await ws_ui.receive_json(timeout=5.0)
                assert "status" in msg
                assert "telemetry" in msg
                assert msg["status"]["mock_running"] is True

            # 6. POST /api/mock/toggle -> disable local mock
            async with session.post(f"{M2_HA_INGRESS_URL}/api/mock/toggle", json={"enabled": False}) as resp:
                assert resp.status == 200
                toggle_off = await resp.json()
                assert toggle_off["mock_running"] is False
                assert toggle_off["target"] == "local"

            await asyncio.to_thread(
                m2_mqtt_collector.wait_for,
                lambda: (
                    m2_mqtt_collector.latest_payload("starcitizen/telemetry/bridge/availability") == "offline"
                    and m2_mqtt_collector.latest_payload("starcitizen/telemetry/ship/availability") == "offline"
                    and m2_mqtt_collector.latest_payload("starcitizen/telemetry/pilot/availability") == "offline"
                    and m2_mqtt_collector.latest_payload("starcitizen/telemetry/actions/availability") == "offline"
                ),
                10.0,
                "local mock simulator stops cleanly",
            )

    asyncio.run(_run_ingress_checks())


def test_m2_ha_app_manifests_lint() -> None:
    """Validate ha-app/sc_telemetry/config.yaml and build.yaml against HA Supervisor rules."""
    config_path = REPO_ROOT / "ha-app" / "sc_telemetry" / "config.yaml"
    build_path = REPO_ROOT / "ha-app" / "sc_telemetry" / "build.yaml"

    config_raw = config_path.read_text(encoding="utf-8")
    build_raw = build_path.read_text(encoding="utf-8")
    assert not LAN_IP_RE.search(config_raw), "Hardcoded LAN IP found in config.yaml"
    assert not LAN_IP_RE.search(build_raw), "Hardcoded LAN IP found in build.yaml"

    cfg = yaml.safe_load(config_raw)
    bld = yaml.safe_load(build_raw)

    required_keys = {
        "name",
        "description",
        "version",
        "slug",
        "init",
        "arch",
        "startup",
        "boot",
        "ingress",
        "ingress_port",
        "ports",
        "services",
        "options",
        "schema",
    }
    missing = required_keys - set(cfg.keys())
    assert not missing, f"config.yaml missing required keys: {missing}"
    assert "image" not in cfg, "config.yaml must omit image: for local /addons Samba builds"
    assert cfg["slug"] == "sc_telemetry"
    assert cfg["init"] is False, "init must be false for S6-Overlay base images"
    assert set(cfg["arch"]) >= {"amd64", "aarch64"}
    assert cfg["services"] == ["mqtt:need"]
    assert cfg["ingress"] is True
    assert cfg["ingress_port"] == 8099
    assert "8099/tcp" not in cfg["ports"]
    assert cfg["ports"].get("8765/tcp") == 8765

    opts = cfg["options"]
    assert opts["ws_token"] == ""
    assert opts["mqtt_host"] == ""
    assert opts["mqtt_username"] == ""
    assert opts["mqtt_password"] == ""

    build_from = bld.get("build_from", {})
    assert "amd64" in build_from and "aarch64" in build_from
    for arch_name, img in build_from.items():
        assert not img.endswith(":latest"), f"build.yaml {arch_name} must pin explicit tag"
        assert "3.12-alpine3.20" in img


def _walk_yaml(obj: Any, *, path: str = "root") -> list[tuple[str, Any]]:
    nodes: list[tuple[str, Any]] = [(path, obj)]
    if isinstance(obj, dict):
        for k, v in obj.items():
            nodes.extend(_walk_yaml(v, path=f"{path}.{k}"))
    elif isinstance(obj, list):
        for idx, v in enumerate(obj):
            nodes.extend(_walk_yaml(v, path=f"{path}[{idx}]"))
    return nodes


@pytest.mark.parametrize(
    ("filename", "is_primary"),
    [
        ("sc_telemetry_dashboard.yaml", True),
        ("sc_telemetry_dashboard_native.yaml", False),
    ],
)
def test_m2_dashboards_schema_lint_and_entity_coverage(filename: str, is_primary: bool) -> None:
    """Validate dashboard YAML, HA best practices, Pro-card exclusion, icons, and discovery entity coverage."""
    dash_path = REPO_ROOT / "dashboards" / filename
    raw_text = dash_path.read_text(encoding="utf-8")
    assert not LAN_IP_RE.search(raw_text), f"Hardcoded LAN IP found in {filename}"
    assert "Bearer " not in raw_text, f"Token reference found in {filename}"

    doc = yaml.safe_load(raw_text)
    assert isinstance(doc, dict)
    views = doc.get("views")
    assert isinstance(views, list) and len(views) == 3

    expected_paths = ["flight-ship", "pilot-vitals", "controls-diagnostics"]
    assert [v.get("path") for v in views] == expected_paths

    authoritative_entities = {f"{e.domain}.{e.entity_id}" for e in build_discovery_configs()}
    allowlist = _load_allowlist()
    expected_commands = {spec["ha_entity"]["default_entity_id"] for spec in allowlist["actions"].values()}
    assert len(expected_commands) == 23

    referenced_entities: set[str] = set()

    for view in views:
        assert view.get("type") == "sections", f"View {view.get('path')} must use type: sections"
        assert view.get("max_columns") == 4, f"View {view.get('path')} must set max_columns: 4"
        view_icon = view.get("icon", "")
        if is_primary:
            assert M3_ICON_RE.match(view_icon), f"Primary view icon must be m3r:/m3rf: snake_case: {view_icon}"
        else:
            assert MDI_ICON_RE.match(view_icon), f"Native view icon must be mdi:: {view_icon}"

        sections = view.get("sections")
        assert isinstance(sections, list) and len(sections) >= 1
        for s_idx, section in enumerate(sections):
            assert isinstance(section, dict)
            assert section.get("type") == "grid", f"{view['path']} section[{s_idx}] must be type: grid"
            assert "title" not in section, f"Deprecated section title in {view['path']} section[{s_idx}]"
            cards = section.get("cards")
            assert isinstance(cards, list) and len(cards) >= 1
            assert cards[0].get("type") == "heading", f"{view['path']} section[{s_idx}] must start with type: heading"

            for card in cards:
                ctype = card.get("type", "")
                assert ctype not in FORBIDDEN_PRO_CARDS, f"Forbidden Pro/Ultimate card {ctype} in {filename}"
                if is_primary:
                    assert ctype in ALLOWED_PRIMARY_CARDS, f"Unexpected card type {ctype} in {filename}"
                else:
                    assert not ctype.startswith("custom:"), f"Custom card {ctype} forbidden in native {filename}"
                    assert ctype in ALLOWED_NATIVE_CARDS, f"Unexpected native card {ctype} in {filename}"

                if ctype == "history-graph":
                    gopts = card.get("grid_options", {})
                    assert gopts.get("columns") == "full", "history-graph must set grid_options.columns: full"
                    assert isinstance(gopts.get("rows"), int), "history-graph must set fixed grid_options.rows"

                if ctype == "custom:material-button-card":
                    assert card.get("control_type") == "generic"
                    assert card.get("use_default_icon") is False
                    assert isinstance(card.get("entity"), str)
                    assert M3_ICON_RE.match(card.get("icon", ""))
                elif ctype == "custom:material-control-card":
                    assert isinstance(card.get("use_card_entity"), bool)
                    assert card.get("use_default_icon") is False
                    assert M3_ICON_RE.match(card.get("icon", ""))
                    assert isinstance(card.get("tap_action"), dict)
                elif ctype == "custom:material-menu-card":
                    assert isinstance(card.get("name"), str)
                    assert isinstance(card.get("label"), str)
                    assert M3_ICON_RE.match(card.get("icon", ""))
                    assert isinstance(card.get("tap_action"), dict)

    # Recursive best-practices & entity verification across entire dashboard tree
    for node_path, node in _walk_yaml(doc):
        if isinstance(node, dict):
            assert "device_id" not in node, f"Forbidden device_id at {node_path}"
            assert "layout_options" not in node, f"Deprecated layout_options at {node_path}"
            if node.get("action") == "call-service":
                pytest.fail(f"Deprecated action: call-service at {node_path}; use perform-action")
            if node.get("action") == "perform-action":
                assert node.get("perform_action"), f"Missing perform_action key at {node_path}"
                target = node.get("target")
                assert isinstance(target, dict) and target.get("entity_id"), (
                    f"perform-action at {node_path} must use target.entity_id"
                )
                ent = target["entity_id"]
                if isinstance(ent, str):
                    referenced_entities.add(ent)
                elif isinstance(ent, list):
                    referenced_entities.update(ent)

            for icon_key in ("icon", "icon_on", "icon_off"):
                if icon_key in node and isinstance(node[icon_key], str):
                    if is_primary:
                        assert M3_ICON_RE.match(node[icon_key]), (
                            f"Invalid Material Symbols icon {node[icon_key]!r} at {node_path}.{icon_key}"
                        )
                    else:
                        assert MDI_ICON_RE.match(node[icon_key]), (
                            f"Invalid MDI icon {node[icon_key]!r} at {node_path}.{icon_key}"
                        )

            if "entity" in node and isinstance(node["entity"], str):
                referenced_entities.add(node["entity"])

            if "entities" in node and isinstance(node["entities"], list):
                for item in node["entities"]:
                    if isinstance(item, str):
                        referenced_entities.add(item)
                    elif isinstance(item, dict) and isinstance(item.get("entity"), str):
                        referenced_entities.add(item["entity"])

    unknown_entities = referenced_entities - authoritative_entities
    assert not unknown_entities, f"{filename} references unknown entities: {sorted(unknown_entities)}"

    missing_commands = expected_commands - referenced_entities
    assert not missing_commands, f"{filename} is missing 5.0/5.1 allowlisted commands: {sorted(missing_commands)}"
