"""Unit tests for sc_bridge.discovery and sc_bridge.mqtt_transport."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from types import SimpleNamespace

import pytest
from jinja2 import Environment, StrictUndefined
from jinja2.nativetypes import NativeEnvironment

from sc_bridge.allowlist import ActionAllowlist
from sc_bridge.capability import CapabilityDetector
from sc_bridge.cli import BridgeConfig, BridgeRunner
from sc_bridge.discovery import TOPIC_PREFIX, build_discovery_configs
from sc_bridge.mock_source import MockTelemetrySource
from sc_bridge.mqtt_transport import MqttTransport, _switch_current_state
from sc_bridge.normalizer import TelemetryNormalizer


@dataclass
class _PublishedMsg:
    topic: str
    payload: str
    qos: int
    retain: bool


class _FakePublishInfo:
    def __init__(self, client: "_FakeMqttClient") -> None:
        self._client = client
        self.wait_timeouts: list[float | None] = []

    def wait_for_publish(self, timeout: float | None = None) -> None:
        assert self._client.disconnected is False
        self.wait_timeouts.append(timeout)
        self._client.wait_for_publish_calls += 1


class _FakeMqttClient:
    def __init__(self, *_args, **_kwargs) -> None:
        self.will: dict | None = None
        self.auth: tuple | None = None
        self.connect_args: tuple | None = None
        self.subscriptions: list[tuple[str, int]] = []
        self.published: list[_PublishedMsg] = []
        self.loop_started = False
        self.loop_stopped = False
        self.disconnected = False
        self.wait_for_publish_calls = 0
        self.on_connect = None
        self.on_disconnect = None
        self.on_message = None

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        self.auth = (username, password)

    def tls_set(self, **_kwargs) -> None:
        pass

    def will_set(self, topic: str, payload: str, qos: int = 0, retain: bool = False) -> None:
        self.will = {"topic": topic, "payload": payload, "qos": qos, "retain": retain}

    def connect_async(self, host: str, port: int, keepalive: int = 60) -> None:
        self.connect_args = (host, port, keepalive)

    def loop_start(self) -> None:
        self.loop_started = True
        if self.on_connect is not None:
            self.on_connect(self, None, None, SimpleNamespace(is_failure=False), None)

    def loop_stop(self) -> None:
        self.loop_stopped = True

    def disconnect(self) -> None:
        self.disconnected = True

    def subscribe(self, topic: str, qos: int = 0) -> None:
        self.subscriptions.append((topic, qos))

    def publish(
        self, topic: str, payload: str = "", qos: int = 0, retain: bool = False
    ) -> _FakePublishInfo:
        self.published.append(_PublishedMsg(topic=topic, payload=payload, qos=qos, retain=retain))
        return _FakePublishInfo(self)


def test_discovery_builds_two_devices_and_command_entities() -> None:
    configs = build_discovery_configs(app_version="1.0.0")
    devices = {cfg["device"]["name"] for cfg in configs.values()}
    assert devices == {"Star Citizen Active Ship", "Star Citizen Pilot"}

    assert "sensor/sc_telemetry/sc_ship_name/config" in "\n".join(configs.keys())
    lights_cfg = configs["homeassistant/switch/sc_telemetry/sc_cmd_ship_lights/config"]
    assert lights_cfg["unique_id"] == "telemetry_sc_cmd_ship_lights"
    assert lights_cfg["default_entity_id"] == "switch.sc_cmd_ship_lights"
    assert lights_cfg["availability_mode"] == "all"
    assert any(
        a["topic"] == f"{TOPIC_PREFIX}/actions/availability" for a in lights_cfg["availability"]
    )
    assert "homeassistant/button/sc_telemetry/sc_cmd_pilot_exit_seat/config" in configs


@pytest.mark.asyncio
async def test_mqtt_transport_lwt_discovery_telemetry_and_idempotency() -> None:
    fake_holder: list[_FakeMqttClient] = []

    def factory(*args, **kwargs):
        c = _FakeMqttClient(*args, **kwargs)
        fake_holder.append(c)
        return c

    executed_commands: list[dict] = []
    allowlist = ActionAllowlist()

    async def on_command(cmd: dict) -> dict:
        executed_commands.append(cmd)
        dec = allowlist.validate_action(cmd.get("action_name"), cmd.get("hold_ms"))
        return {
            "request_id": cmd["request_id"],
            "kind": cmd["kind"],
            "action_name": cmd.get("action_name"),
            "accepted": dec.accepted,
            "status": dec.status,
            "message": dec.message,
        }

    transport = MqttTransport(
        "broker.local",
        port=1883,
        username="u",
        password="p",
        on_command=on_command,
        client_factory=factory,
    )
    transport.start()
    client = fake_holder[0]

    assert client.will == {
        "topic": f"{TOPIC_PREFIX}/status",
        "payload": "offline",
        "qos": 1,
        "retain": True,
    }
    assert client.connect_args == ("broker.local", 1883, 10)
    assert (f"{TOPIC_PREFIX}/command/+", 1) in client.subscriptions

    discovery_msgs = [m for m in client.published if m.topic.startswith("homeassistant/")]
    assert len(discovery_msgs) >= 70
    assert all(m.retain is True and m.qos == 1 for m in discovery_msgs)

    # Publish a seated 5.x telemetry frame with lights_enabled=True
    src = MockTelemetrySource("5x_cycle")
    src.trigger_action("v_lights")
    for _ in range(3):
        raw = src.next_frame()
    norm = TelemetryNormalizer()
    payload = norm.normalize(raw, source_mode="mock", patch_mode="5.x", frame_seq=3)

    transport.publish_telemetry(payload, actions_supported=True, game_connected=True)

    by_topic = {m.topic: m for m in client.published}
    assert by_topic[f"{TOPIC_PREFIX}/ship/availability"].payload == "online"
    assert by_topic[f"{TOPIC_PREFIX}/pilot/availability"].payload == "online"
    assert by_topic[f"{TOPIC_PREFIX}/actions/availability"].payload == "online"

    ship_state = json.loads(by_topic[f"{TOPIC_PREFIX}/ship/state"].payload)
    assert ship_state["lights_enabled"] is True
    assert "instruments" not in (ship_state.get("flight") or {})

    pilot_vitals = json.loads(by_topic[f"{TOPIC_PREFIX}/pilot/vitals"].payload)
    assert pilot_vitals["health_pct"] == 100.0
    assert pilot_vitals["oxygen_pct"] == 100.0

    # 1. Switch idempotency: lights_enabled is already True, "ON" should no-op without calling on_command
    ack_noop = await transport.process_command_message("v_lights", "ON")
    assert ack_noop["accepted"] is True
    assert "No-op" in ack_noop["message"]
    assert len(executed_commands) == 0

    # 2. Switch toggle to "OFF" calls on_command
    ack_off = await transport.process_command_message("v_lights", "OFF")
    assert ack_off["accepted"] is True
    assert ack_off["status"] == "OK"
    assert len(executed_commands) == 1

    # 3. JSON command payload with hold_ms on holdable v_invoke_ping
    ack_ping = await transport.process_command_message(
        "v_invoke_ping", json.dumps({"payload": "PRESS", "hold_ms": 750})
    )
    assert ack_ping["accepted"] is True
    assert executed_commands[-1]["hold_ms"] == 750

    # 4. JSON command payload with hold_ms on non-holdable v_lights -> HOLD_NOT_ALLOWED
    ack_bad_hold = await transport.process_command_message(
        "v_lights", json.dumps({"payload": "TOGGLE", "hold_ms": 500})
    )
    assert ack_bad_hold["accepted"] is False
    assert ack_bad_hold["status"] == "HOLD_NOT_ALLOWED"

    # 5. Denylisted self_destruct -> REJECTED_BLOCKED
    ack_deny = await transport.process_command_message("v_self_destruct", "PRESS")
    assert ack_deny["accepted"] is False
    assert ack_deny["status"] == "REJECTED_BLOCKED"

    transport.stop()
    assert client.disconnected is True
    assert client.loop_stopped is True
    assert client.wait_for_publish_calls == 5


def test_discovery_templates_strict_undefined_and_null_parents() -> None:
    native_env = NativeEnvironment(undefined=StrictUndefined)
    str_env = Environment(undefined=StrictUndefined)
    configs = build_discovery_configs(app_version="1.0.0")

    # 1. Completely empty partial JSON {} must never raise StrictUndefined on sensors/binary_sensors
    for topic, cfg in configs.items():
        domain = topic.split("/")[1]
        if domain in ("sensor", "binary_sensor"):
            if "value_template" in cfg:
                val = native_env.from_string(cfg["value_template"]).render(value_json={})
                assert val is None, f"{topic} returned {val!r} instead of None on empty payload"
            if "json_attributes_template" in cfg:
                attrs_raw = str_env.from_string(cfg["json_attributes_template"]).render(
                    value_json={}
                )
                assert json.loads(attrs_raw) == {}

    # 2. Sparse 4.x / null-parent payloads: optional parent objects null -> binary_sensors return None
    sparse_topics = {
        f"{TOPIC_PREFIX}/ship/state": {
            "name": "AEGS_Avenger_Titan",
            "class_name": "AEGS_Avenger_Titan",
            "manufacturer": "Aegis",
            "type": "SPACESHIP",
            "lights_enabled": False,
            "doors": None,
            "annunciators": None,
            "flight": None,
            "power": None,
            "shields": None,
            "health": None,
            "master_mode": None,
        },
        f"{TOPIC_PREFIX}/ship/instruments": {
            "speed": 12.0,
            "hydrogen_fuel": 0.9,
            "quantum_fuel": 0.8,
            "g_meter": None,
            "boost": None,
            "altitude": None,
            "radar_altitude": None,
            "vertical_speed_indicator": 0.0,
            "atmospheric_density": 0.1,
            "heading": 45.0,
        },
        f"{TOPIC_PREFIX}/ship/weapons": {
            "settings": None,
            "preset_index": 0,
            "preset_name": "",
            "weapons": None,
            "countermeasures": None,
            "turret": None,
        },
        f"{TOPIC_PREFIX}/ship/force_feedback": {
            "gunfire": 0.0,
            "stick_shaker": 0.0,
        },
        f"{TOPIC_PREFIX}/pilot/vitals": {
            "health_pct": None,
            "oxygen_pct": None,
            "hunger_pct": None,
            "thirst_pct": None,
            "body_temperature": None,
            "heart_rate": 72.0,
            "gravity": 1.0,
            "pressure": 1.0,
            "intoxication_level": 0,
            "external_temperature": None,
            "ambient_radiation_rate": 0.0,
            "breathable_atmosphere": None,
        },
        f"{TOPIC_PREFIX}/pilot/state": {
            "locomotion": "ON_FOOT",
            "crew_role": "UNSPECIFIED",
            "seat_name": "",
            "uec_balance": None,
        },
        f"{TOPIC_PREFIX}/events": {"last_event": "ACTOR_SPAWN"},
        f"{TOPIC_PREFIX}/bridge/state": {
            "connected": True,
            "game_connected": True,
            "patch_mode": "4.x",
            "source_mode": "mock",
            "game_spawned": True,
        },
    }

    rendered: dict[str, object] = {}
    for topic, cfg in configs.items():
        domain = topic.split("/")[1]
        entity_id = topic.split("/")[3]
        if "value_template" in cfg:
            sample = sparse_topics[cfg["state_topic"]]
            rendered[entity_id] = native_env.from_string(cfg["value_template"]).render(
                value_json=sample
            )
        if "json_attributes_template" in cfg and domain in ("sensor", "binary_sensor"):
            sample = sparse_topics[cfg["json_attributes_topic"]]
            attrs_raw = str_env.from_string(cfg["json_attributes_template"]).render(
                value_json=sample
            )
            assert isinstance(json.loads(attrs_raw), dict)

    assert rendered["sc_ship_master_mode_spooled"] is None
    assert rendered["sc_ship_power_engines"] is None
    assert rendered["sc_ship_landed"] is None
    assert rendered["sc_ship_turret_light_amp"] is None
    assert rendered["sc_ship_weapons_gimbals_locked"] is None
    assert rendered["sc_pilot_breathable_atmosphere"] is None
    assert rendered["sc_ship_weapons_summary"] is None
    assert rendered["sc_ship_countermeasure_decoy"] is None
    assert rendered["sc_bridge_game_connected"] == "ON"

    # 3. Verify sc_bridge_game_connected prefers game_connected and falls back to connected
    conn_tpl = configs["homeassistant/binary_sensor/sc_telemetry/sc_bridge_game_connected/config"][
        "value_template"
    ]
    assert (
        native_env.from_string(conn_tpl).render(
            value_json={"game_connected": False, "connected": True}
        )
        == "OFF"
    )
    assert native_env.from_string(conn_tpl).render(value_json={"connected": True}) == "ON"


@pytest.mark.asyncio
async def test_mqtt_command_validation_order_and_null_switch_state() -> None:
    fake_holder: list[_FakeMqttClient] = []

    def factory(*args, **kwargs):
        c = _FakeMqttClient(*args, **kwargs)
        fake_holder.append(c)
        return c

    executed: list[dict] = []

    async def on_command(cmd: dict) -> dict:
        executed.append(cmd)
        return {
            "request_id": cmd["request_id"],
            "kind": cmd["kind"],
            "action_name": cmd["action_name"],
            "accepted": True,
            "status": "OK",
            "message": "Executed",
        }

    reset_calls = 0

    def on_reset() -> None:
        nonlocal reset_calls
        reset_calls += 1

    transport = MqttTransport(
        "broker.local",
        on_command=on_command,
        on_connect_reset=on_reset,
        client_factory=factory,
    )
    transport.start()
    client = fake_holder[0]
    await asyncio.sleep(0)  # allow call_soon_threadsafe(on_reset) to execute
    assert reset_calls == 1

    # Missing/null optional parents in _switch_current_state must return None, never False
    sparse_ship_state = {"lights_enabled": None, "flight": None, "power": None}
    assert _switch_current_state("v_lights", sparse_ship_state) is None
    assert _switch_current_state("v_ifcs_toggle_coupled", sparse_ship_state) is None
    assert _switch_current_state("v_power_toggle_engines", sparse_ship_state) is None
    assert _switch_current_state("v_toggle_landing_system", sparse_ship_state) is None

    # Publish 5.x frame with lights_enabled=True, then test validation BEFORE idempotency
    src = MockTelemetrySource("5x_cycle")
    src.trigger_action("v_lights")
    for _ in range(3):
        raw = src.next_frame()
    payload = TelemetryNormalizer().normalize(
        raw, source_mode="mock", patch_mode="5.x", frame_seq=1
    )

    transport.publish_telemetry(payload, actions_supported=True, game_connected=True)
    bridge_state = json.loads(
        [m for m in client.published if m.topic == f"{TOPIC_PREFIX}/bridge/state"][-1].payload
    )
    assert bridge_state["game_connected"] is True
    assert bridge_state["connected"] is True

    # Holdable validation runs BEFORE idempotency even when lights_enabled is already True
    ack_hold = await transport.process_command_message(
        "v_lights", json.dumps({"payload": "ON", "hold_ms": 500})
    )
    assert ack_hold["accepted"] is False
    assert ack_hold["status"] == "HOLD_NOT_ALLOWED"
    assert len(executed) == 0

    # Disconnected state check runs BEFORE idempotency and forces actions/availability offline
    transport.publish_status(
        {
            "game_connected": False,
            "game_spawned": False,
            "patch_mode": "5.x",
            "actions_supported": True,
            "source_mode": "live",
        }
    )
    actions_avail = [
        m for m in client.published if m.topic == f"{TOPIC_PREFIX}/actions/availability"
    ][-1].payload
    assert actions_avail == "offline"

    ack_disc = await transport.process_command_message("v_lights", "ON")
    assert ack_disc["accepted"] is False
    assert ack_disc["status"] == "GAME_DISCONNECTED"

    # 4.x patch mode check runs BEFORE idempotency
    transport.publish_status(
        {
            "game_connected": True,
            "game_spawned": True,
            "patch_mode": "4.x",
            "actions_supported": False,
            "source_mode": "live",
        }
    )
    ack_4x = await transport.process_command_message("v_lights", "ON")
    assert ack_4x["accepted"] is False
    assert ack_4x["status"] == "UNSUPPORTED_PATCH_MODE"

    # Back to 5.x connected with null switch parent -> "OFF" must NOT falsely no-op
    payload["vehicle"]["state"]["power"] = None
    transport.publish_telemetry(payload, actions_supported=True, game_connected=True)
    ack_null_power = await transport.process_command_message("v_power_toggle_thrusters", "OFF")
    assert ack_null_power["status"] == "OK"
    assert len(executed) == 1

    transport.stop()


@pytest.mark.asyncio
async def test_cli_throttler_not_consumed_before_transport_connected() -> None:
    src_gen = MockTelemetrySource("5x_cycle")
    sent_frames: list[dict] = []

    class _DelayedSource:
        source_mode = "mock"
        game_connected = True
        game_spawned = True

        async def start(self, capability: CapabilityDetector) -> None:
            capability.set_mock_capabilities(
                patch_mode="5.x",
                actions_supported=True,
                raw_actions=src_gen.list_triggerable_actions(),
            )

        async def stop(self) -> None:
            pass

        async def frames(self):
            # Yield frames 0 & 1 while transport disconnected, then connect for frame 2
            for idx in range(4):
                yield (idx, src_gen.next_frame())
                await asyncio.sleep(0)

        async def trigger_action(self, action_name: str, hold_ms: int | None = None):
            return "OK", action_name

    class _GateSource(_DelayedSource):
        def __init__(self, runner_ref: list[BridgeRunner]) -> None:
            self._runner_ref = runner_ref

        async def frames(self):
            for idx in range(3):
                raw = src_gen.next_frame()
                if idx == 2:
                    fake_ws.is_connected = True
                    # Also verify throttler has NOT consumed any frame yet
                    assert self._runner_ref[0].throttler._last_emitted is None
                yield raw
                await asyncio.sleep(0)

    class _FakeWs:
        is_connected = False

        async def start(self) -> None:
            pass

        async def wait_connected(self, timeout: float | None = None) -> bool:
            return False

        async def stop(self) -> None:
            pass

        async def send_hello(self) -> bool:
            return True

        async def send_telemetry(self, payload: dict) -> bool:
            sent_frames.append(payload)
            return True

    fake_ws = _FakeWs()
    runner_ref: list[BridgeRunner] = []
    runner = BridgeRunner(
        BridgeConfig(mock=True, transport="ws"),
        source=_GateSource(runner_ref),
    )
    runner_ref.append(runner)
    runner._ws = fake_ws  # type: ignore[assignment]

    await runner.run()
    assert len(sent_frames) == 1
    assert sent_frames[0]["frame_seq"] == 1
