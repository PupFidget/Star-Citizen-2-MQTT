"""Unit tests for dynamic availability state machines (4.x<->5.x, spawn guard, on-foot, MQTT reconnect)."""

from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

HA_APP_ROOT = Path(__file__).resolve().parents[1]
SC_TELEMETRY_DIR = HA_APP_ROOT / "sc_telemetry"
if str(SC_TELEMETRY_DIR) not in sys.path:
    sys.path.insert(0, str(SC_TELEMETRY_DIR))

from app.config import AppConfig  # noqa: E402
from app.main import TelemetryAppRunner  # noqa: E402
from app.mock_simulator import LocalMockSimulator  # noqa: E402
from app.mqtt_publisher import MqttPublisher  # noqa: E402


@dataclass
class PublishedMsg:
    topic: str
    payload: str
    qos: int
    retain: bool


class FakeMqttClient:
    """In-memory paho-mqtt stub tracking publishes, LWT, and reconnects."""

    def __init__(self) -> None:
        self.will: tuple[str, str, int, bool] | None = None
        self.subscriptions: list[tuple[str, int]] = []
        self.published: list[PublishedMsg] = []
        self.on_connect: Any = None
        self.on_disconnect: Any = None
        self.on_message: Any = None

    def will_set(self, topic: str, payload: str = "", qos: int = 0, retain: bool = False) -> None:
        self.will = (topic, payload, qos, retain)

    def username_pw_set(self, username: str, password: str | None = None) -> None:
        pass

    def reconnect_delay_set(self, min_delay: int = 1, max_delay: int = 120) -> None:
        pass

    def connect_async(self, host: str, port: int = 1883, keepalive: int = 60) -> None:
        pass

    def loop_start(self) -> None:
        if self.on_connect:
            self.on_connect(self, None, None, 0, None)

    def loop_stop(self) -> None:
        pass

    def disconnect(self) -> None:
        pass

    def subscribe(self, topic: str, qos: int = 0) -> None:
        self.subscriptions.append((topic, qos))

    def publish(self, topic: str, payload: str = "", qos: int = 0, retain: bool = False) -> None:
        self.published.append(PublishedMsg(topic=topic, payload=str(payload), qos=qos, retain=retain))

    def last_by_topic(self, topic: str) -> PublishedMsg | None:
        for msg in reversed(self.published):
            if msg.topic == topic:
                return msg
        return None


def _make_pub(dispatched: list[dict] | None = None) -> tuple[MqttPublisher, FakeMqttClient]:
    fake = FakeMqttClient()
    cfg = AppConfig(mqtt_host="mosquitto", mqtt_port=1883, mqtt_keepalive=10)
    pub = MqttPublisher(
        cfg,
        on_command_dispatch=(lambda cmd: dispatched.append(cmd) or True) if dispatched is not None else None,
        mqtt_client=fake,
    )
    pub.start()
    return pub, fake


def _hello(patch_mode: str, *, actions_supported: bool, game_connected: bool = True, game_spawned: bool = True) -> dict[str, Any]:
    return {
        "bridge_version": "1.0.0",
        "source_mode": "live",
        "patch_mode": patch_mode,
        "game_connected": game_connected,
        "game_spawned": game_spawned,
        "actions_supported": actions_supported,
        "triggerable_actions": [],
        "privacy": {"expose_uec_balance": True, "strip_entity_ids": True},
    }


def test_dynamic_patch_mode_4x_5x_transitions() -> None:
    dispatched: list[dict] = []
    pub, fake = _make_pub(dispatched)

    # Start in LIVE 4.x -> actions/availability offline
    pub.handle_hello(_hello("4.x", actions_supported=False))
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "offline"
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").retain is True

    # Dynamic upgrade to 5.x via status -> actions/availability immediately online
    pub.handle_status(
        {
            "game_connected": True,
            "game_spawned": True,
            "patch_mode": "5.x",
            "actions_supported": True,
            "reconnect_attempt": 0,
            "next_retry_seconds": None,
            "error_code": None,
            "message": None,
        }
    )
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "online"

    # Switch back to 4.x via status -> actions/availability immediately offline
    pub.handle_status(
        {
            "game_connected": True,
            "game_spawned": True,
            "patch_mode": "4.x",
            "actions_supported": False,
            "reconnect_attempt": 0,
            "next_retry_seconds": None,
            "error_code": None,
            "message": None,
        }
    )
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "offline"

    # Switch to 5.x via hello -> online
    pub.handle_hello(_hello("5.x", actions_supported=True))
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "online"

    # Telemetry frame asserting 4.x immediately disables actions and rejects commands
    frame_4x = LocalMockSimulator(patch_mode="4.x").build_frame()
    pub.handle_telemetry(frame_4x)
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "offline"
    pub.process_command_sync("v_lights", "TOGGLE")
    ack = json.loads(fake.last_by_topic("starcitizen/telemetry/command/ack").payload)
    assert ack["accepted"] is False
    assert ack["status"] == "UNSUPPORTED_PATCH_MODE"
    assert dispatched == []

    # Secondary fallback 5.x without actions_supported keeps actions/availability offline
    pub.handle_hello(_hello("5.x", actions_supported=False))
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "offline"


def test_spawn_guard_and_menu_transitions() -> None:
    pub, fake = _make_pub()
    sim = LocalMockSimulator(patch_mode="5.x")

    pub.handle_hello(_hello("5.x", actions_supported=True))
    pub.handle_telemetry(sim.build_frame())
    assert fake.last_by_topic("starcitizen/telemetry/status").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/bridge/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "online"
    assert pub._latest_ship_state is not None

    # >15s no-frame spawn guard / menu status: game_connected=True, game_spawned=False
    pub.handle_status(
        {
            "game_connected": True,
            "game_spawned": False,
            "patch_mode": "5.x",
            "actions_supported": True,
            "reconnect_attempt": 0,
            "next_retry_seconds": None,
            "error_code": "NO_FRAMES_SPAWN_GUARD",
            "message": "In menu or loading screen",
        }
    )
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "offline"
    assert fake.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "offline"
    assert fake.last_by_topic("starcitizen/telemetry/status").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/bridge/availability").payload == "online"
    assert pub._latest_ship_state is None
    bridge_state = json.loads(fake.last_by_topic("starcitizen/telemetry/bridge/state").payload)
    assert bridge_state["game_spawned"] is False

    # Respawn with partial changed_groups -> both online and re-seeded
    fake.published.clear()
    respawn_frame = sim.build_frame()
    respawn_frame["changed_groups"] = ["vehicle.instruments"]
    pub.handle_telemetry(respawn_frame)
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/ship/state") is not None
    assert fake.last_by_topic("starcitizen/telemetry/pilot/vitals") is not None

    # Telemetry frame with game_spawned=False also marks ship & pilot offline
    menu_frame = sim.build_frame()
    menu_frame["game_spawned"] = False
    pub.handle_telemetry(menu_frame)
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "offline"
    assert fake.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "offline"


def test_seated_to_on_foot_and_back_transitions() -> None:
    pub, fake = _make_pub()
    sim = LocalMockSimulator(patch_mode="5.x")

    pub.handle_hello(_hello("5.x", actions_supported=True))
    pub.handle_telemetry(sim.build_frame(events=[{"type": "ACTOR_ENTER_SEAT"}]))
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "online"

    # Leave seat -> ON_FOOT (vehicle == null)
    on_foot = sim.build_frame(events=[{"type": "ACTOR_LEAVE_SEAT"}])
    on_foot["vehicle"] = None
    on_foot["actor"]["state"]["locomotion"] = "ON_FOOT"
    on_foot["actor"]["state"]["crew_role"] = "UNSPECIFIED"
    on_foot["actor"]["state"]["seat_name"] = ""
    pub.handle_telemetry(on_foot)

    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "offline"
    assert fake.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "online"

    # Re-enter seat with partial changed_groups -> ship/availability online and all ship groups re-seeded
    fake.published.clear()
    reenter = sim.build_frame(events=[{"type": "ACTOR_ENTER_SEAT"}])
    reenter["changed_groups"] = ["vehicle.instruments"]
    pub.handle_telemetry(reenter)
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "online"
    assert fake.last_by_topic("starcitizen/telemetry/ship/state") is not None
    assert fake.last_by_topic("starcitizen/telemetry/ship/instruments") is not None
    assert fake.last_by_topic("starcitizen/telemetry/ship/weapons") is not None
    assert fake.last_by_topic("starcitizen/telemetry/ship/force_feedback") is not None


def test_mqtt_reconnect_retains_and_republishes_availability_and_bridge_state() -> None:
    pub, fake = _make_pub()
    sim = LocalMockSimulator(patch_mode="5.x")

    pub.handle_hello(_hello("5.x", actions_supported=True))
    pub.handle_telemetry(sim.build_frame())
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "online"

    # Simulate MQTT broker disconnect & reconnect while bridge is still online
    fake.on_disconnect(fake, None, None, 1, None)
    assert pub.is_connected is False
    fake.published.clear()
    fake.subscriptions.clear()

    fake.on_connect(fake, None, None, 0, None)
    assert pub.is_connected is True
    assert ("starcitizen/telemetry/command/+", 1) in fake.subscriptions

    for topic, expected in (
        ("starcitizen/telemetry/status", "online"),
        ("starcitizen/telemetry/bridge/availability", "online"),
        ("starcitizen/telemetry/ship/availability", "online"),
        ("starcitizen/telemetry/pilot/availability", "online"),
        ("starcitizen/telemetry/actions/availability", "online"),
    ):
        msg = fake.last_by_topic(topic)
        assert msg is not None, f"Missing republished topic {topic}"
        assert msg.payload == expected
        assert msg.retain is True
        assert msg.qos == 1

    bridge_state = fake.last_by_topic("starcitizen/telemetry/bridge/state")
    assert bridge_state is not None and bridge_state.retain is True and bridge_state.qos == 1
    assert json.loads(bridge_state.payload)["patch_mode"] == "5.x"

    # Discovery configs also republished as retained
    disc = [m for m in fake.published if m.topic.startswith("homeassistant/")]
    assert len(disc) > 80
    assert all(m.retain is True for m in disc)

    # Now bridge disconnects while MQTT is offline, then MQTT reconnects -> must publish offline
    fake.on_disconnect(fake, None, None, 1, None)
    pub.handle_bridge_disconnect("closed")
    fake.published.clear()
    fake.on_connect(fake, None, None, 0, None)

    for topic in (
        "starcitizen/telemetry/bridge/availability",
        "starcitizen/telemetry/ship/availability",
        "starcitizen/telemetry/pilot/availability",
        "starcitizen/telemetry/actions/availability",
    ):
        msg = fake.last_by_topic(topic)
        assert msg is not None
        assert msg.payload == "offline"
        assert msg.retain is True


def test_unspawned_telemetry_does_not_publish_ship_state_or_cache() -> None:
    pub, fake = _make_pub()
    sim = LocalMockSimulator(patch_mode="5.x")

    pub.handle_hello(_hello("5.x", actions_supported=True))
    pub.handle_telemetry(sim.build_frame())
    assert pub._latest_ship_state is not None

    fake.published.clear()
    unspawned = sim.build_frame()
    unspawned["game_spawned"] = False
    # Even if vehicle/actor dicts are present on an unspawned frame, state topics must not be emitted
    assert unspawned["vehicle"] is not None
    pub.handle_telemetry(unspawned)

    assert pub._latest_ship_state is None
    assert fake.last_by_topic("starcitizen/telemetry/ship/availability").payload == "offline"
    assert fake.last_by_topic("starcitizen/telemetry/pilot/availability").payload == "offline"

    published_topics = {m.topic for m in fake.published}
    assert "starcitizen/telemetry/ship/state" not in published_topics
    assert "starcitizen/telemetry/ship/instruments" not in published_topics
    assert "starcitizen/telemetry/ship/weapons" not in published_topics
    assert "starcitizen/telemetry/ship/force_feedback" not in published_topics
    assert "starcitizen/telemetry/pilot/vitals" not in published_topics
    assert "starcitizen/telemetry/pilot/state" not in published_topics


@pytest.mark.asyncio
async def test_local_mock_to_bridge_handoff_no_availability_flap() -> None:
    fake = FakeMqttClient()
    cfg = AppConfig(mqtt_host="mosquitto", mqtt_port=1883, mqtt_keepalive=10)
    runner = TelemetryAppRunner(cfg, mqtt_client=fake)
    runner.mock_simulator = LocalMockSimulator(
        on_frame=runner._on_mock_frame,
        on_state_change=runner._on_mock_state_change,
        interval_seconds=0.05,
        patch_mode="5.x",
    )
    runner.ingress_server._mock = runner.mock_simulator
    runner.mqtt_publisher.start()

    try:
        await runner.mock_simulator.start()
        await asyncio.sleep(0.12)
        assert runner.mock_simulator.is_running is True
        assert fake.last_by_topic("starcitizen/telemetry/bridge/availability").payload == "online"
        assert fake.last_by_topic("starcitizen/telemetry/actions/availability").payload == "online"

        fake.published.clear()
        await runner._on_bridge_hello(_hello("5.x", actions_supported=True))

        assert runner.mock_simulator.is_running is False
        bridge_avails = [
            m.payload for m in fake.published if m.topic == "starcitizen/telemetry/bridge/availability"
        ]
        action_avails = [
            m.payload for m in fake.published if m.topic == "starcitizen/telemetry/actions/availability"
        ]
        assert "offline" not in bridge_avails
        assert "offline" not in action_avails
    finally:
        await runner.mock_simulator.stop()
        runner.mqtt_publisher.stop()
