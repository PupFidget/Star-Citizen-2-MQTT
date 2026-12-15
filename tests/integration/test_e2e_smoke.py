from __future__ import annotations

import asyncio
import json
import os
import re
import socket
import struct
import threading
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import aiohttp
import paho.mqtt.client as mqtt
import pytest

MQTT_HOST = os.environ.get("SC_MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.environ.get("SC_MQTT_PORT", "1883"))
HA_WS_URL = os.environ.get("SC_HA_WS_URL", "ws://ha-app:8765/ws")
WS_TOKEN = os.environ.get("SC_WS_TOKEN", "ci-ephemeral-ws-token")
WS_DEAD_TIMEOUT = float(os.environ.get("SC_WS_DEAD_TIMEOUT", "3"))

DISCOVERY_TOPIC_RE = re.compile(
    r"^homeassistant/([^/]+)/sc_telemetry/([^/]+)/config$"
)


def _find_contract_dir() -> Path:
    candidates = [
        Path("/workspace/shared/contract"),
        Path(__file__).resolve().parents[2] / "shared" / "contract",
    ]
    for path in candidates:
        if path.is_dir():
            return path
    raise FileNotFoundError("Could not locate shared/contract directory")


class MqttCollector:
    """Thread-safe MQTT message collector for black-box integration assertions."""

    def __init__(self, host: str, port: int, client_id: str) -> None:
        self._cond = threading.Condition()
        self._connected = False
        self._subscribed = False
        self.latest: dict[str, tuple[str, bool, int, float]] = {}
        self.history: dict[str, list[tuple[str, bool, int, float]]] = defaultdict(list)

        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
        )
        self._client.on_connect = self._on_connect
        self._client.on_subscribe = self._on_subscribe
        self._client.on_message = self._on_message
        self._host = host
        self._port = port

    def _on_connect(
        self,
        client: mqtt.Client,
        userdata: Any,
        flags: Any,
        reason_code: Any,
        properties: Any,
    ) -> None:
        with self._cond:
            self._connected = True
            self._cond.notify_all()
        client.subscribe("#", qos=1)

    def _on_subscribe(
        self,
        client: mqtt.Client,
        userdata: Any,
        mid: int,
        reason_code_list: Any,
        properties: Any,
    ) -> None:
        with self._cond:
            self._subscribed = True
            self._cond.notify_all()

    def _on_message(
        self,
        client: mqtt.Client,
        userdata: Any,
        msg: mqtt.MQTTMessage,
    ) -> None:
        payload = msg.payload.decode("utf-8", errors="replace")
        now = time.monotonic()
        with self._cond:
            entry = (payload, bool(msg.retain), int(msg.qos), now)
            self.latest[msg.topic] = entry
            self.history[msg.topic].append(entry)
            self._cond.notify_all()

    def start(self, timeout: float = 15.0) -> None:
        self._client.connect(self._host, self._port, keepalive=10)
        self._client.loop_start()
        deadline = time.monotonic() + timeout
        with self._cond:
            while not (self._connected and self._subscribed):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Timed out connecting MQTT collector")
                self._cond.wait(timeout=remaining)

    def stop(self) -> None:
        try:
            self._client.disconnect()
        finally:
            self._client.loop_stop()

    def publish(
        self,
        topic: str,
        payload: str,
        qos: int = 1,
        retain: bool = False,
    ) -> None:
        info = self._client.publish(topic, payload=payload, qos=qos, retain=retain)
        info.wait_for_publish(timeout=5.0)

    def wait_for(
        self,
        predicate: Callable[[], bool],
        timeout: float = 15.0,
        description: str = "condition",
    ) -> None:
        deadline = time.monotonic() + timeout
        with self._cond:
            while not predicate():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError(f"Timed out waiting for {description}")
                self._cond.wait(timeout=remaining)

    def snapshot_topic(self, topic: str) -> list[tuple[str, bool, int, float]]:
        with self._cond:
            return list(self.history.get(topic, []))

    def latest_payload(self, topic: str) -> str | None:
        with self._cond:
            entry = self.latest.get(topic)
            return entry[0] if entry is not None else None


@pytest.fixture(scope="module")
def contract_allowlist() -> dict[str, Any]:
    allowlist_path = _find_contract_dir() / "actions_allowlist.json"
    return json.loads(allowlist_path.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def mqtt_collector() -> MqttCollector:
    collector = MqttCollector(
        MQTT_HOST,
        MQTT_PORT,
        client_id=f"sc_e2e_observer_{int(time.time() * 1000)}",
    )
    collector.start(timeout=15.0)
    collector.wait_for(
        lambda: (
            collector.latest_payload("starcitizen/telemetry/status") == "online"
            and collector.latest_payload("starcitizen/telemetry/bridge/availability")
            == "online"
            and collector.latest_payload("starcitizen/telemetry/actions/availability")
            == "online"
        ),
        timeout=25.0,
        description="ha-app and pc-bridge initial online availability",
    )
    try:
        yield collector
    finally:
        collector.stop()


def _collect_retained_discovery(timeout: float = 3.0) -> dict[str, tuple[dict[str, Any], bool]]:
    """Use a fresh MQTT client so retained flags are preserved on initial subscribe."""
    lock = threading.Lock()
    done_event = threading.Event()
    configs: dict[str, tuple[dict[str, Any], bool]] = {}
    last_rx = [time.monotonic()]

    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"sc_e2e_discovery_{int(time.time() * 1000)}",
    )

    def on_connect(c: mqtt.Client, _u: Any, _f: Any, _rc: Any, _p: Any) -> None:
        c.subscribe("homeassistant/+/sc_telemetry/+/config", qos=1)

    def on_message(_c: mqtt.Client, _u: Any, msg: mqtt.MQTTMessage) -> None:
        if not msg.payload:
            return
        parsed = json.loads(msg.payload.decode("utf-8"))
        with lock:
            configs[msg.topic] = (parsed, bool(msg.retain))
            last_rx[0] = time.monotonic()

    def on_subscribe(_c: mqtt.Client, _u: Any, _mid: int, _rcs: Any, _p: Any) -> None:
        done_event.set()

    client.on_connect = on_connect
    client.on_message = on_message
    client.on_subscribe = on_subscribe
    client.connect(MQTT_HOST, MQTT_PORT, keepalive=10)
    client.loop_start()
    try:
        assert done_event.wait(timeout=10.0), "Timed out subscribing to discovery topics"
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            with lock:
                quiet_for = time.monotonic() - last_rx[0]
                count = len(configs)
            if count > 0 and quiet_for >= 1.5:
                break
            time.sleep(0.1)
    finally:
        client.disconnect()
        client.loop_stop()

    with lock:
        return dict(configs)


def test_retained_mqtt_discovery_payloads(
    mqtt_collector: MqttCollector,
    contract_allowlist: dict[str, Any],
) -> None:
    configs = _collect_retained_discovery(timeout=5.0)
    assert len(configs) > 0, "Expected retained Home Assistant discovery configs"

    devices_seen: dict[str, set[str]] = {}
    discovered_entities: dict[str, dict[str, Any]] = {}

    for topic, (payload, retained) in configs.items():
        match = DISCOVERY_TOPIC_RE.match(topic)
        assert match is not None, f"Unexpected discovery topic format: {topic}"
        domain, entity = match.groups()

        assert retained is True, f"Discovery topic must be retained: {topic}"
        assert payload["unique_id"] == f"telemetry_{entity}"
        assert payload["default_entity_id"] == f"{domain}.{entity}"
        assert payload["availability_mode"] == "all"
        assert isinstance(payload.get("availability"), list)
        assert len(payload["availability"]) >= 1

        device = payload["device"]
        dev_name = device["name"]
        dev_ids = set(device["identifiers"])
        devices_seen.setdefault(dev_name, set()).update(dev_ids)

        if dev_name == "Star Citizen Active Ship":
            assert "sc_telemetry_active_ship" in dev_ids
        elif dev_name == "Star Citizen Pilot":
            assert "sc_telemetry_pilot" in dev_ids
        else:
            pytest.fail(f"Unexpected HA device name: {dev_name}")

        discovered_entities[f"{domain}.{entity}"] = payload

    assert "Star Citizen Active Ship" in devices_seen
    assert "Star Citizen Pilot" in devices_seen

    expected_core_entities = {
        "sensor.sc_ship_name",
        "sensor.sc_ship_speed",
        "sensor.sc_ship_hydrogen_fuel",
        "sensor.sc_ship_shields_level",
        "sensor.sc_ship_health",
        "sensor.sc_pilot_health",
        "sensor.sc_pilot_oxygen",
        "sensor.sc_pilot_last_event",
        "sensor.sc_bridge_patch_mode",
        "binary_sensor.sc_bridge_game_connected",
    }
    missing_core = expected_core_entities - set(discovered_entities.keys())
    assert not missing_core, f"Missing core discovery entities: {missing_core}"

    for action_name, action_cfg in contract_allowlist["actions"].items():
        ha_entity = action_cfg["ha_entity"]
        default_id = ha_entity["default_entity_id"]
        assert default_id in discovered_entities, (
            f"Missing discovery config for allowlisted action {action_name}: {default_id}"
        )
        cfg = discovered_entities[default_id]
        assert cfg["command_topic"] == ha_entity["command_topic"]


def test_live_mock_telemetry_and_rate_throttling(
    mqtt_collector: MqttCollector,
) -> None:
    mqtt_collector.wait_for(
        lambda: (
            mqtt_collector.latest_payload("starcitizen/telemetry/ship/instruments")
            is not None
            and mqtt_collector.latest_payload("starcitizen/telemetry/pilot/vitals")
            is not None
            and mqtt_collector.latest_payload("starcitizen/telemetry/ship/state")
            is not None
        ),
        timeout=15.0,
        description="initial normalized ship and pilot telemetry payloads",
    )

    instruments = json.loads(
        mqtt_collector.latest_payload("starcitizen/telemetry/ship/instruments") or "{}"
    )
    assert 0.0 <= instruments["hydrogen_fuel"] <= 1.0
    assert 0.0 <= instruments["quantum_fuel"] <= 1.0
    assert 0.0 <= instruments["boost"]["output"] <= 1.0
    assert 0.0 <= instruments["boost"]["reserves"] <= 1.0
    if instruments["altitude"] is not None:
        assert instruments["altitude"] < 3.4e38
    if instruments["radar_altitude"] is not None:
        assert instruments["radar_altitude"] < 3.4e38

    vitals = json.loads(
        mqtt_collector.latest_payload("starcitizen/telemetry/pilot/vitals") or "{}"
    )
    for gauge_key, pct_key in (
        ("health", "health_pct"),
        ("oxygen", "oxygen_pct"),
        ("hunger", "hunger_pct"),
        ("thirst", "thirst_pct"),
    ):
        assert "current" in vitals[gauge_key]
        assert "max" in vitals[gauge_key]
        if vitals[pct_key] is not None:
            assert 0.0 <= vitals[pct_key] <= 100.0
    if vitals.get("external_temperature") is not None:
        assert vitals["external_temperature"] > -273.14

    ship_state = json.loads(
        mqtt_collector.latest_payload("starcitizen/telemetry/ship/state") or "{}"
    )
    if ship_state.get("shields") is not None:
        assert 0.0 <= ship_state["shields"]["level"] <= 1.0
        for face in ship_state["shields"]["faces"]:
            assert 0.0 <= face <= 1.0
    if ship_state.get("health") is not None:
        assert 0.0 <= ship_state["health"] <= 1.0

    # Sample ship/instruments over a 2-second window to verify --max-hz 5 throttling (<= 8 Hz)
    start_idx = len(
        mqtt_collector.snapshot_topic("starcitizen/telemetry/ship/instruments")
    )
    start_ts = time.monotonic()
    time.sleep(2.0)
    elapsed = time.monotonic() - start_ts
    samples = mqtt_collector.snapshot_topic("starcitizen/telemetry/ship/instruments")[
        start_idx:
    ]
    sample_hz = len(samples) / elapsed
    assert len(samples) >= 1, "Expected live mock ship/instruments updates during 2s window"
    assert sample_hz <= 8.0, (
        f"Expected throttled rate <= 8 Hz near --max-hz 5, got {sample_hz:.2f} Hz ({len(samples)} msgs)"
    )

    # Verify binary/state/event transitions arrive promptly
    initial_events = len(mqtt_collector.snapshot_topic("starcitizen/telemetry/events"))
    initial_states = len(
        mqtt_collector.snapshot_topic("starcitizen/telemetry/ship/state")
    )
    mqtt_collector.wait_for(
        lambda: (
            len(mqtt_collector.snapshot_topic("starcitizen/telemetry/events"))
            > initial_events
            or len(mqtt_collector.snapshot_topic("starcitizen/telemetry/ship/state"))
            > initial_states
        ),
        timeout=12.0,
        description="prompt game event or ship state transition",
    )


@pytest.mark.parametrize(
    ("action_name", "payload", "expected_accepted", "expected_status"),
    [
        ("self_destruct", "PRESS", False, "REJECTED_BLOCKED"),
        ("eject", "PRESS", False, "REJECTED_BLOCKED"),
        ("v_self_destruct", "PRESS", False, "REJECTED_BLOCKED"),
        ("v_eject", "PRESS", False, "REJECTED_BLOCKED"),
        ("v_fire_weapon_group_1", "PRESS", False, "REJECTED_NOT_ALLOWLISTED"),
        (
            "v_lights",
            json.dumps({"payload": "TOGGLE", "hold_ms": 100}),
            False,
            "HOLD_NOT_ALLOWED",
        ),
        ("v_lights", "TOGGLE", True, "OK"),
        (
            "v_invoke_ping",
            json.dumps({"payload": "PRESS", "hold_ms": 500}),
            True,
            "OK",
        ),
    ],
)
def test_5x_command_allowlist_and_denylist(
    mqtt_collector: MqttCollector,
    action_name: str,
    payload: str,
    expected_accepted: bool,
    expected_status: str,
) -> None:
    mqtt_collector.wait_for(
        lambda: (
            mqtt_collector.latest_payload("starcitizen/telemetry/bridge/availability")
            == "online"
            and mqtt_collector.latest_payload("starcitizen/telemetry/actions/availability")
            == "online"
        ),
        timeout=10.0,
        description="bridge and actions availability online before command",
    )

    ack_topic = "starcitizen/telemetry/command/ack"
    before_count = len(mqtt_collector.snapshot_topic(ack_topic))

    mqtt_collector.publish(
        f"starcitizen/telemetry/command/{action_name}",
        payload=payload,
        qos=1,
        retain=False,
    )

    def _matching_ack() -> dict[str, Any] | None:
        acks = mqtt_collector.snapshot_topic(ack_topic)[before_count:]
        for raw, _ret, _qos, _ts in acks:
            data = json.loads(raw)
            if data.get("action_name") == action_name:
                return data
        return None

    mqtt_collector.wait_for(
        lambda: _matching_ack() is not None,
        timeout=8.0,
        description=f"command ack for {action_name}",
    )
    ack = _matching_ack()
    assert ack is not None
    assert ack["accepted"] is expected_accepted
    assert ack["status"] == expected_status
    assert isinstance(ack["request_id"], str) and len(ack["request_id"]) > 0
    assert isinstance(ack["message"], str)


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer wrong-ephemeral-token"},
    ],
)
def test_websocket_auth_rejects_unauthenticated(headers: dict[str, str]) -> None:
    async def _attempt() -> int:
        timeout = aiohttp.ClientTimeout(total=5.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            try:
                async with session.ws_connect(HA_WS_URL, headers=headers):
                    return 101
            except aiohttp.WSServerHandshakeError as exc:
                return exc.status

    status = asyncio.run(_attempt())
    assert status == 401, f"Expected HTTP 401 for unauthorized WS upgrade, got {status}"


def test_websocket_dead_peer_timeout_availability(
    mqtt_collector: MqttCollector,
) -> None:
    avail_topic = "starcitizen/telemetry/bridge/availability"
    mqtt_collector.wait_for(
        lambda: mqtt_collector.latest_payload(avail_topic) == "online",
        timeout=15.0,
        description="bridge/availability online prior to WS dead-peer test",
    )

    start_idx = len(mqtt_collector.snapshot_topic(avail_topic))

    async def _open_silent_ws_probe() -> None:
        hello_env = {
            "schema_version": "1.0.0",
            "type": "hello",
            "seq": 1,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": {
                "bridge_version": "1.0.0-probe",
                "source_mode": "mock",
                "patch_mode": "5.x",
                "game_connected": True,
                "game_spawned": True,
                "actions_supported": True,
                "triggerable_actions": [],
                "privacy": {
                    "expose_uec_balance": True,
                    "strip_entity_ids": True,
                },
            },
        }
        timeout = aiohttp.ClientTimeout(total=15.0)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.ws_connect(
                HA_WS_URL,
                headers={"Authorization": f"Bearer {WS_TOKEN}"},
                autoping=False,
                heartbeat=None,
            ) as ws:
                await ws.send_json(hello_env)
                # Intentionally ignore incoming ping frames until dead-peer timeout fires
                deadline = time.monotonic() + WS_DEAD_TIMEOUT + 3.0
                while time.monotonic() < deadline:
                    remaining = deadline - time.monotonic()
                    try:
                        msg = await ws.receive(timeout=min(remaining, 0.5))
                        if msg.type in (
                            aiohttp.WSMsgType.CLOSE,
                            aiohttp.WSMsgType.CLOSED,
                            aiohttp.WSMsgType.ERROR,
                        ):
                            break
                    except asyncio.TimeoutError:
                        pass
                    if any(
                        p == "offline"
                        for p, _r, _q, _t in mqtt_collector.snapshot_topic(avail_topic)[
                            start_idx:
                        ]
                    ):
                        break

    asyncio.run(_open_silent_ws_probe())

    mqtt_collector.wait_for(
        lambda: any(
            p == "offline"
            for p, _r, _q, _t in mqtt_collector.snapshot_topic(avail_topic)[start_idx:]
        ),
        timeout=WS_DEAD_TIMEOUT + 5.0,
        description="bridge/availability transition to offline on WS dead-peer timeout",
    )

    # Confirm pc-bridge reconnects cleanly and restores availability to online
    mqtt_collector.wait_for(
        lambda: mqtt_collector.latest_payload(avail_topic) == "online",
        timeout=15.0,
        description="bridge/availability recovery to online after pc-bridge reconnect",
    )


def test_mosquitto_lwt_ungraceful_disconnect(
    mqtt_collector: MqttCollector,
) -> None:
    # Confirm ha-app's own LWT-protected status topic is online
    assert mqtt_collector.latest_payload("starcitizen/telemetry/status") == "online"

    probe_topic = "starcitizen/telemetry/test_lwt_probe/status"
    probe_connected = threading.Event()
    probe_pubacked = threading.Event()

    probe = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"sc_e2e_lwt_probe_{int(time.time() * 1000)}",
    )
    probe.will_set(probe_topic, payload="offline", qos=1, retain=True)

    def _on_connect(_c: mqtt.Client, _u: Any, _f: Any, _rc: Any, _p: Any) -> None:
        probe_connected.set()

    def _on_publish(_c: mqtt.Client, _u: Any, _mid: int, _rc: Any, _p: Any) -> None:
        probe_pubacked.set()

    probe.on_connect = _on_connect
    probe.on_publish = _on_publish
    probe.connect(MQTT_HOST, MQTT_PORT, keepalive=2)

    deadline = time.monotonic() + 5.0
    while not probe_connected.is_set() and time.monotonic() < deadline:
        probe.loop(timeout=0.05)
    assert probe_connected.is_set(), "LWT probe failed to connect to Mosquitto"

    probe.publish(probe_topic, payload="online", qos=1, retain=True)
    deadline = time.monotonic() + 5.0
    while not probe_pubacked.is_set() and time.monotonic() < deadline:
        probe.loop(timeout=0.05)
    assert probe_pubacked.is_set(), "LWT probe failed to receive PUBACK for online"

    mqtt_collector.wait_for(
        lambda: mqtt_collector.latest_payload(probe_topic) == "online",
        timeout=5.0,
        description="LWT probe online state observed",
    )

    before_lwt_idx = len(mqtt_collector.snapshot_topic(probe_topic))

    # Abrupt TCP RST via SO_LINGER (no MQTT DISCONNECT, no reconnect loop)
    sock = probe.socket()
    assert sock is not None, "Expected active socket on LWT probe"
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
    sock.close()

    mqtt_collector.wait_for(
        lambda: any(
            p == "offline"
            for p, _r, _q, _t in mqtt_collector.snapshot_topic(probe_topic)[
                before_lwt_idx:
            ]
        ),
        timeout=8.0,
        description="Mosquitto LWT offline transition after abrupt TCP RST",
    )

    # Confirm the LWT offline message is retained for new subscribers
    retained_seen = threading.Event()
    retained_values: list[tuple[str, bool]] = []
    verifier = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2,
        client_id=f"sc_e2e_lwt_verify_{int(time.time() * 1000)}",
    )

    def _v_connect(c: mqtt.Client, _u: Any, _f: Any, _rc: Any, _p: Any) -> None:
        c.subscribe(probe_topic, qos=1)

    def _v_msg(_c: mqtt.Client, _u: Any, msg: mqtt.MQTTMessage) -> None:
        retained_values.append((msg.payload.decode("utf-8"), bool(msg.retain)))
        retained_seen.set()

    verifier.on_connect = _v_connect
    verifier.on_message = _v_msg
    verifier.connect(MQTT_HOST, MQTT_PORT, keepalive=10)
    verifier.loop_start()
    try:
        assert retained_seen.wait(timeout=5.0), "Expected retained LWT offline payload"
        assert ("offline", True) in retained_values
    finally:
        verifier.disconnect()
        verifier.loop_stop()
