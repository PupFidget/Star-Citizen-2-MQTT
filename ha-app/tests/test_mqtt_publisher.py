"""Unit tests for MqttPublisher (LWT, availability, topics, allowlist, idempotency)."""

from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import jsonschema
import pytest

HA_APP_ROOT = Path(__file__).resolve().parents[1]
SC_TELEMETRY_DIR = HA_APP_ROOT / "sc_telemetry"
if str(SC_TELEMETRY_DIR) not in sys.path:
    sys.path.insert(0, str(SC_TELEMETRY_DIR))

from app.config import AppConfig  # noqa: E402
from app.mock_simulator import LocalMockSimulator  # noqa: E402
from app.mqtt_publisher import MqttPublisher  # noqa: E402

SCHEMA_PATH = SC_TELEMETRY_DIR / "app" / "contract" / "sc_telemetry_contract.schema.json"
CONTRACT_SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@dataclass
class PublishedMsg:
    topic: str
    payload: str
    qos: int
    retain: bool


class _FakePublishInfo:
    def __init__(self, msg: PublishedMsg, tracker: list[tuple[str, str, float | None]]) -> None:
        self._msg = msg
        self._tracker = tracker

    def wait_for_publish(self, timeout: float | None = None) -> None:
        self._tracker.append((self._msg.topic, self._msg.payload, timeout))


class FakeMqttClient:
    """In-memory paho-mqtt stub capturing LWT, publishes, and subscriptions."""

    def __init__(self) -> None:
        self.will: tuple[str, str, int, bool] | None = None
        self.username: str | None = None
        self.password: str | None = None
        self.connected_args: tuple[str, int, int] | None = None
        self.loop_started = False
        self.loop_stopped = False
        self.disconnected = False
        self.subscriptions: list[tuple[str, int]] = []
        self.published: list[PublishedMsg] = []
        self.waited_publishes: list[tuple[str, str, float | None]] = []
        self.on_connect: Any = None
        self.on_disconnect: Any = None
        self.on_message: Any = None

    def will_set(self, topic: str, payload: str = "", qos: int = 0, retain: bool = False) -> None:
        self.will = (topic, payload, qos, retain)

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        self.username = username
        self.password = password

    def reconnect_delay_set(self, min_delay: int = 1, max_delay: int = 120) -> None:
        pass

    def connect_async(self, host: str, port: int = 1883, keepalive: int = 60) -> None:
        self.connected_args = (host, port, keepalive)

    def loop_start(self) -> None:
        self.loop_started = True
        if self.on_connect:
            self.on_connect(self, None, None, 0, None)

    def loop_stop(self) -> None:
        self.loop_stopped = True

    def disconnect(self) -> None:
        self.disconnected = True

    def subscribe(self, topic: str, qos: int = 0) -> None:
        self.subscriptions.append((topic, qos))

    def publish(self, topic: str, payload: str = "", qos: int = 0, retain: bool = False) -> Any:
        msg = PublishedMsg(topic=topic, payload=str(payload), qos=qos, retain=retain)
        self.published.append(msg)
        return _FakePublishInfo(msg, self.waited_publishes)

    def last_by_topic(self, topic: str) -> PublishedMsg | None:
        for msg in reversed(self.published):
            if msg.topic == topic:
                return msg
        return None

    def all_by_topic(self, topic: str) -> list[PublishedMsg]:
        return [m for m in self.published if m.topic == topic]


def _make_publisher(dispatched: list[dict] | None = None) -> tuple[MqttPublisher, FakeMqttClient]:
    fake = FakeMqttClient()
    cfg = AppConfig(mqtt_host="mosquitto", mqtt_port=1883, mqtt_keepalive=10)
    pub = MqttPublisher(
        cfg,
        on_command_dispatch=(lambda cmd: dispatched.append(cmd) or True) if dispatched is not None else None,
        mqtt_client=fake,
    )
    pub.start()
    return pub, fake


def test_lwt_discovery_and_availability_lifecycle() -> None:
    pub, fake = _make_publisher()

    assert fake.will == ("starcitizen/telemetry/status", "offline", 1, True)
    assert fake.connected_args == ("mosquitto", 1883, 10)
    assert ("starcitizen/telemetry/command/+", 1) in fake.subscriptions

    status_msg = fake.last_by_topic("starcitizen/telemetry/status")
    assert status_msg is not None and status_msg.payload == "online" and status_msg.retain is True

    # Discovery configs retained under both devices
    disc_msgs = [m for m in fake.published if m.topic.startswith("homeassistant/")]
    assert len(disc_msgs) > 80
    assert all(m.retain is True for m in disc_msgs)

    # 5.x telemetry frame with vehicle -> all availabilities online
    sim_5x = LocalMockSimulator(patch_mode="5.x")
    frame_5x = sim_5x.build_frame(events=[{"type": "ACTOR_ENTER_SEAT"}])
    pub.handle_hello(
        {
            "bridge_version": "1.0.0",
            "source_mode": "mock",
            "patch_mode": "5.x",
            "game_connected": True,
            "game_spawned": True,
            "actions_supported": True,
            "triggerable_actions": [],
            "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
        }
    )
    pub.handle_telemetry(frame_5x)

    assert fake.last_by_topic("starcitizen/telemetry/bridge/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "online"

    # ship/state must NOT include instruments
    ship_state = json.loads(fake.last_by_topic("starcitizen/telemetry/ship/state").payload)
    assert "instruments" not in ship_state["flight"]
    ship_instr = json.loads(fake.last_by_topic("starcitizen/telemetry/ship/instruments").payload)
    assert "speed" in ship_instr

    # pilot/vitals includes derived *_pct + environment fields
    pilot_vitals = json.loads(fake.last_by_topic("starcitizen/telemetry/pilot/vitals").payload)
    assert pilot_vitals["health_pct"] == 99.0
    assert pilot_vitals["oxygen_pct"] == 98.5
    assert pilot_vitals["breathable_atmosphere"] is True

    # On-foot frame (vehicle = null) -> ship/availability offline, pilot online
    on_foot = sim_5x.build_frame()
    on_foot["vehicle"] = None
    pub.handle_telemetry(on_foot)
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "offline"
    assert fake.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "online"

    # 4.x frame -> actions/availability offline
    sim_4x = LocalMockSimulator(patch_mode="4.x")
    pub.handle_hello(
        {
            "bridge_version": "1.0.0",
            "source_mode": "live",
            "patch_mode": "4.x",
            "game_connected": True,
            "game_spawned": True,
            "actions_supported": False,
            "triggerable_actions": [],
            "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
        }
    )
    pub.handle_telemetry(sim_4x.build_frame())
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "offline"

    # Disconnect -> bridge/ship/pilot/actions all offline
    pub.handle_bridge_disconnect("dead_timeout")
    assert fake.last_by_topic("starcitizen/telemetry/bridge/availability").payload == "offline"
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "offline"
    assert fake.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "offline"
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "offline"

    pub.stop()
    assert fake.last_by_topic("starcitizen/telemetry/status").payload == "offline"


def test_command_allowlist_denylist_hold_and_idempotency() -> None:
    dispatched: list[dict] = []
    pub, fake = _make_publisher(dispatched)

    sim_5x = LocalMockSimulator(patch_mode="5.x")
    pub.handle_hello(
        {
            "bridge_version": "1.0.0",
            "source_mode": "mock",
            "patch_mode": "5.x",
            "game_connected": True,
            "game_spawned": True,
            "actions_supported": True,
            "triggerable_actions": [],
            "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
        }
    )
    frame = sim_5x.build_frame()
    frame["vehicle"]["state"]["lights_enabled"] = True
    pub.handle_telemetry(frame)

    # 1. Hard denylist rejections
    for blocked in ("self_destruct", "v_self_destruct", "eject", "v_eject", "seat_eject"):
        pub.process_command_sync(blocked, "PRESS")
        ack = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
        assert ack["accepted"] is False
        assert ack["status"] == "REJECTED_BLOCKED"
        jsonschema.validate(ack, CONTRACT_SCHEMA["$defs"]["CommandAckPayload"])
    assert dispatched == []

    # 2. Unknown / non-allowlisted action rejection
    pub.process_command_sync("v_fire_weapon_group_1", "PRESS")
    ack_unknown = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
    assert ack_unknown["accepted"] is False
    assert ack_unknown["status"] == "REJECTED_NOT_ALLOWLISTED"
    assert dispatched == []

    # 3. hold_ms validation
    pub.process_command_sync("v_lights", json.dumps({"payload": "TOGGLE", "hold_ms": 500}))
    ack_hold_bad = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
    assert ack_hold_bad["accepted"] is False
    assert ack_hold_bad["status"] == "HOLD_NOT_ALLOWED"
    assert dispatched == []

    pub.process_command_sync("v_invoke_ping", json.dumps({"hold_ms": 10}))
    ack_hold_range = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
    assert ack_hold_range["accepted"] is False
    assert ack_hold_range["status"] == "HOLD_NOT_ALLOWED"
    assert dispatched == []

    # Valid holdable ping defaults hold_ms=500 when omitted
    pub.process_command_sync("v_invoke_ping", "PRESS")
    assert len(dispatched) == 1
    assert dispatched[-1]["action_name"] == "v_invoke_ping"
    assert dispatched[-1]["hold_ms"] == 500
    jsonschema.validate(dispatched[-1], CONTRACT_SCHEMA["$defs"]["CommandPayload"])

    # 4. Switch idempotency: lights_enabled is True, so "ON" is a no-op
    pub.process_command_sync("v_lights", "ON")
    assert len(dispatched) == 1
    ack_noop = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
    assert ack_noop["accepted"] is True
    assert ack_noop["status"] == "OK"
    assert "No-op" in ack_noop["message"]

    # Sending "OFF" when lights_enabled is True MUST dispatch
    pub.process_command_sync("v_lights", "OFF")
    assert len(dispatched) == 2
    assert dispatched[-1]["action_name"] == "v_lights"

    # 5. Ignore command/ack echo via _on_message
    class _Msg:
        def __init__(self, topic: str, payload: bytes) -> None:
            self.topic = topic
            self.payload = payload

    pub._on_message(fake, None, _Msg("starcitizen/telemetry/command/ack", b'{"status":"OK"}'))
    assert len(dispatched) == 2


def test_local_mock_simulator_validates_against_contract_schema() -> None:
    for mode in ("5.x", "4.x"):
        sim = LocalMockSimulator(patch_mode=mode)
        envelope = {
            "schema_version": "1.0.0",
            "type": "telemetry",
            "seq": 1,
            "timestamp": "2026-12-13T03:30:00.000000Z",
            "payload": sim.build_frame(events=[{"type": "ACTOR_ENTER_SEAT"}]),
        }
        jsonschema.validate(envelope, CONTRACT_SCHEMA)


def test_gate2_command_edge_cases_and_stop_flush() -> None:
    dispatched: list[dict] = []
    pub, fake = _make_publisher(dispatched)

    # 1. Disconnected command returns GAME_DISCONNECTED before UNSUPPORTED_PATCH_MODE
    pub.process_command_sync("v_lights", "TOGGLE")
    ack_disc = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
    assert ack_disc["accepted"] is False
    assert ack_disc["status"] == "GAME_DISCONNECTED"
    jsonschema.validate(ack_disc, CONTRACT_SCHEMA["$defs"]["CommandAckPayload"])
    assert dispatched == []

    # Connect in 5.x mode so subsequent validation reaches payload/denylist checks
    pub.handle_hello(
        {
            "bridge_version": "1.0.0",
            "source_mode": "mock",
            "patch_mode": "5.x",
            "game_connected": True,
            "game_spawned": True,
            "actions_supported": True,
            "triggerable_actions": [],
            "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
        }
    )

    # 2. Malformed JSON or non-dict JSON returns FAILED without dispatching
    for bad_payload in ('{"bad', "[1, 2, 3]"):
        pub.process_command_sync("v_lights", bad_payload)
        ack_bad = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
        assert ack_bad["accepted"] is False
        assert ack_bad["status"] == "FAILED"
        jsonschema.validate(ack_bad, CONTRACT_SCHEMA["$defs"]["CommandAckPayload"])
    assert dispatched == []

    # 3. Whitespace-padded denylist action returns REJECTED_BLOCKED (not REJECTED_NOT_ALLOWLISTED)
    pub.process_command_sync("v_eject ", "PRESS")
    ack_eject = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
    assert ack_eject["accepted"] is False
    assert ack_eject["status"] == "REJECTED_BLOCKED"
    assert ack_eject["action_name"] == "v_eject"
    jsonschema.validate(ack_eject, CONTRACT_SCHEMA["$defs"]["CommandAckPayload"])
    assert dispatched == []

    # After explicit disconnect, valid action again yields GAME_DISCONNECTED
    pub.handle_bridge_disconnect("closed")
    pub.process_command_sync("v_lights", "TOGGLE")
    ack_after_disc = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
    assert ack_after_disc["accepted"] is False
    assert ack_after_disc["status"] == "GAME_DISCONNECTED"

    # 4. stop() waits for QoS-1 offline publish futures before disconnect()
    pub.stop()
    waited_topics = {t: (p, to) for t, p, to in fake.waited_publishes}
    assert waited_topics["starcitizen/telemetry/status"] == ("offline", 2.0)
    assert waited_topics["starcitizen/telemetry/bridge/availability"] == ("offline", 2.0)
    assert fake.disconnected is True


@pytest.mark.asyncio
async def test_mock_simulator_gate2_action_transitions() -> None:
    emitted: list[dict] = []
    sim = LocalMockSimulator(on_frame=lambda f: emitted.append(f), interval_seconds=0.1, patch_mode="5.x")
    sim._running = True
    sim._power["weapons"] = False
    sim._power["engines"] = False

    # v_flightready powers on all subsystems
    ack_fr = await sim.apply_action({"request_id": "r1", "action_name": "v_flightready"})
    assert ack_fr["status"] == "OK"
    assert all(sim._power.values())

    # v_toggle_qdrive_engagement toggles master_mode.spooled
    assert emitted[-1]["vehicle"]["state"]["master_mode"]["spooled"] is False
    ack_qd = await sim.apply_action({"request_id": "r2", "action_name": "v_toggle_qdrive_engagement"})
    assert ack_qd["status"] == "OK"
    assert emitted[-1]["vehicle"]["state"]["master_mode"]["spooled"] is True

    # v_invoke_ping updates ping counter and timestamp
    assert sim.ping_count == 0
    assert sim.last_ping_ts is None
    ack_ping = await sim.apply_action({"request_id": "r3", "action_name": "v_invoke_ping", "hold_ms": 500})
    assert ack_ping["status"] == "OK"
    assert sim.ping_count == 1
    assert sim.last_ping_ts is not None

    # v_exit_seat clears vehicle, sets locomotion ON_FOOT, emits ACTOR_LEAVE_SEAT
    ack_exit = await sim.apply_action({"request_id": "r4", "action_name": "v_exit_seat"})
    assert ack_exit["status"] == "OK"
    exit_frame = emitted[-1]
    assert exit_frame["vehicle"] is None
    assert exit_frame["actor"]["state"]["locomotion"] == "ON_FOOT"
    assert exit_frame["events"]["events"] == [{"type": "ACTOR_LEAVE_SEAT"}]
    jsonschema.validate(
        {
            "schema_version": "1.0.0",
            "type": "telemetry",
            "seq": 99,
            "timestamp": "2026-12-13T03:30:00.000000Z",
            "payload": exit_frame,
        },
        CONTRACT_SCHEMA,
    )
