# Star Citizen 2 MQTT (SC2M) Shared Contract (`v1.1.0`)

Machine-readable contract files shared between `pc-bridge/`, `ha-app/`, and `windows-app/`:

- `sc_telemetry_contract.schema.json` — JSON Schema Draft 2020-12 validating every WebSocket envelope (`hello`, `hello_ack`, `telemetry`, `command`, `command_ack`, `status`, `config_update`, `ping`, `pong`) and all normalized telemetry fields derived from `proto/sc_telemetry_v1.proto`. Supports `schema_version` `"1.0.0"` and `"1.1.0"`.
- `actions_allowlist.json` — Authoritative 5.0/5.1 safety allowlist (23 actions), hard denylist regex (`self_destruct`, `eject`), `hold_ms` bounds (`50..5000`, default `500`), and Home Assistant MQTT Discovery entity bindings (`switch` / `button`).
- `entity_catalog.json` — Authoritative catalog of all 125 Home Assistant entities (102 sensors/diagnostics + 23 5.0/5.1 controls) with categories, telemetry groups, presets, and tooltips.

> **Packaging Parity Rule**: Because Home Assistant Supervisor builds `ha-app/sc_telemetry/` with itself as the Docker build context, `ha-app/sc_telemetry/app/contract/` holds a synced copy of `sc_telemetry_contract.schema.json`, `actions_allowlist.json`, and `entity_catalog.json`. Unit tests (`ha-app/tests/test_contract_parity.py`) enforce exact JSON equality with `shared/contract/`.

---

## 1. WebSocket Transport & Envelope

- **Endpoint**: `ws://<ha-app-host>:<ws_port>/ws` or `wss://<ha-app-host>:<ws_port>/ws` (default port `8765`, optional TLS 1.2+ with custom CA support).
- **Authentication**: HTTP Upgrade header `Authorization: Bearer <token>` compared in constant time (`hmac.compare_digest`). Unauthenticated or mismatched upgrades are rejected with HTTP `401 Unauthorized` (and per-IP exponential backoff returning `429 Too Many Requests` after repeated failures).
- **Frame & Connection Limits**: Maximum WebSocket message payload `65536` bytes (`64 KiB`); bounded concurrent connections.
- **Envelope**:
  ```json
  {
    "schema_version": "1.1.0",
    "type": "hello | hello_ack | telemetry | command | command_ack | status | config_update | ping | pong",
    "seq": 1,
    "timestamp": "2026-12-13T03:30:00.000000Z",
    "payload": {}
  }
  ```
- **Live Filter Sync (`hello.entity_filters` & `config_update`)**:
  - `entity_filters`: `{ "disabled_sensors": [<entity_id>...], "disabled_controls": [<entity_id>...] }` (every ID validated against `^[a-z0-9_]+$`).
  - `ha-app` removes disabled entities from Home Assistant MQTT Discovery (empty retained payload) and re-publishes them when re-enabled; disabled controls are rejected with `REJECTED_DISABLED_BY_USER`.
- **Heartbeat**: `ping` / `pong` every `10s`; `30s` dead-peer timeout marks `starcitizen/telemetry/bridge/availability` (and downstream entity availability) `"offline"`.

---

## 2. MQTT Topic Map

| Topic | Retained | QoS | Payload |
|---|---|---|---|
| `starcitizen/telemetry/status` | `true` | `1` | `"online"` / `"offline"` (MQTT client LWT, `keepalive=10s`) |
| `starcitizen/telemetry/bridge/availability` | `true` | `1` | `"online"` (PC bridge WS active `<30s` or HA local mock active) / `"offline"` |
| `starcitizen/telemetry/bridge/state` | `true` | `1` | `{ connected, patch_mode, actions_supported, source_mode, game_spawned, frame_rate_hz, last_frame_ts }` |
| `starcitizen/telemetry/ship/availability` | `true` | `1` | `"online"` (spawned & `vehicle != null`) / `"offline"` |
| `starcitizen/telemetry/pilot/availability` | `true` | `1` | `"online"` (spawned & `actor != null`) / `"offline"` |
| `starcitizen/telemetry/actions/availability` | `true` | `1` | `"online"` (`patch_mode == "5.x"` & `actions_supported == true`) / `"offline"` |
| `starcitizen/telemetry/ship/state` | `true` | `0` | Normalized `vehicle.state` non-instrument fields |
| `starcitizen/telemetry/ship/instruments` | `false` | `0` | Normalized `vehicle.state.flight.instruments` |
| `starcitizen/telemetry/ship/weapons` | `true` | `0` | Normalized `weapons` + `turret` |
| `starcitizen/telemetry/ship/force_feedback` | `false` | `0` | Normalized `force_feedback` |
| `starcitizen/telemetry/pilot/vitals` | `true` | `0` | Normalized `actor.vitals` + derived `*_pct` (`health_pct`, `oxygen_pct`, `hunger_pct`, `thirst_pct`) + `actor.environment` |
| `starcitizen/telemetry/pilot/state` | `true` | `0` | Normalized `actor.state` |
| `starcitizen/telemetry/events` | `false` | `1` | `{ "last_event": str, "events": [...], "timestamp": iso8601 }` |
| `starcitizen/telemetry/command/<action_id>` | `false` | `1` | `"ON"` / `"OFF"` / `"TOGGLE"` / `"PRESS"` / JSON |
| `starcitizen/telemetry/command/ack` | `false` | `1` | `command_ack` JSON |

Home Assistant MQTT Discovery topics follow `homeassistant/<domain>/sc_telemetry/<entity>/config` (retained) grouped under two devices: **Star Citizen Active Ship** (`sc_telemetry_active_ship`) and **Star Citizen Pilot** (`sc_telemetry_pilot`).

---

## 3. Availability Lifecycle (`availability_mode: "all"`)

| Topic | Owner / Trigger | `"online"` Condition | `"offline"` Condition |
|---|---|---|---|
| `starcitizen/telemetry/status` | MQTT broker LWT (`ha-app` or direct `pc-bridge`) | MQTT client connected | Clean disconnect or unexpected drop (`keepalive=10s`) |
| `starcitizen/telemetry/bridge/availability` | `ha-app` WS manager / mock simulator | `pc-bridge` WS connected (`<30s` heartbeat) or local mock enabled | WS disconnected, `30s` ping timeout, or mock stopped |
| `starcitizen/telemetry/ship/availability` | Publisher on `telemetry` / `status` | `game_spawned == true` and `vehicle != null` | On foot (`vehicle == null`), in menus (`>15s` no-frame guard), or disconnected |
| `starcitizen/telemetry/pilot/availability` | Publisher on `telemetry` / `status` | `game_spawned == true` and `actor != null` | In menus/loading (`>15s` no-frame guard) or disconnected |
| `starcitizen/telemetry/actions/availability` | Publisher on `hello` / `status` | `patch_mode == "5.x"` and `actions_supported == true` | LIVE `4.x`, `unknown`, `actions_supported == false`, or disconnected |

Entity availability bindings (`availability_mode: "all"`):
- **Diagnostics (`sc_bridge_*`, `sc_pilot_last_event`)**: `status` only (visible even in menus).
- **Pilot Telemetry**: `status` + `bridge/availability` + `pilot/availability`.
- **Ship Telemetry**: `status` + `bridge/availability` + `ship/availability`.
- **5.0/5.1 Ship Commands**: `status` + `bridge/availability` + `ship/availability` + `actions/availability`.
- **5.0/5.1 Pilot Commands (`sc_cmd_pilot_exit_seat`)**: `status` + `bridge/availability` + `pilot/availability` + `actions/availability`.

---

## 4. Canonical Numeric Scales & Action Safety

- **Ship Ratio Fields (`0.0..1.0` in JSON)**: `hydrogen_fuel`, `quantum_fuel`, `boost.output`, `boost.reserves`, `shields.level`, `shields.faces[]`, and `vehicle.state.health` are normalized `0.0..1.0` floats in WebSocket `telemetry` and MQTT payloads. HA Discovery `value_template` converts them to `0..100` `%`.
- **Pilot Vitals**: WebSocket `telemetry` preserves `{ "current": float, "max": float }`. MQTT `pilot/vitals` adds `health_pct`, `oxygen_pct`, `hunger_pct`, and `thirst_pct` (`0.0..100.0`, or `null` if `max <= 0`). `body_temperature` uses `current` in `°C`.
- **Allowlist & Denylist (`actions_allowlist.json`)**:
  - Actions matching `(?:^|_)(self_destruct|eject)(?:_|$)` (case-insensitive) are unconditionally rejected with `REJECTED_BLOCKED`.
  - Unknown or non-allowlisted actions (e.g. `v_fire_weapon_group_*`) are rejected with `REJECTED_NOT_ALLOWLISTED`.
  - User-disabled controls are rejected on both `ha-app` and `pc-bridge` with `REJECTED_DISABLED_BY_USER`.
  - Per-entity command rate limiting (default `5` commands/sec) rejects bursts with `RATE_LIMITED`.
  - All dynamic MQTT Discovery entity IDs and topic segments are strictly validated against `^[a-z0-9_]+$`.
  - `hold_ms` is rejected with `HOLD_NOT_ALLOWED` if passed for non-holdable actions or outside `50..5000` ms on holdable actions (`v_invoke_ping`, default `500`).
  - `v_power_toggle_all` (`sc_cmd_ship_power_all`) is exposed as a `button` rather than a `switch` because `VehiclePowerState` has 9 independent booleans.
  - `switch` commands compare requested `"ON"`/`"OFF"` against cached state and emit an idempotent `OK` ack without invoking `TriggerGameAction` when already in the target state.

---

## 5. Throttling Defaults & Immediate Bypass

- **Default Rate Limit**: `max_hz = 5.0` (`min_interval_ms = 200`) per numeric group (`ship.instruments`, `ship.force_feedback`, `pilot.vitals`, `ship.shields_health`).
- **Default Delta Thresholds**:
  - `speed`: `1.0` m/s, `vertical_speed_indicator`: `0.5` m/s, `altitude`: `5.0` m, `radar_altitude`: `1.0` m, `heading`: `1.0` °, `atmospheric_density`: `0.01`
  - Ship `0.0..1.0` ratios (`hydrogen_fuel`, `quantum_fuel`, `shields.level`, `shields.faces[]`, `vehicle.state.health`, `boost.output`, `boost.reserves`): `0.005` (`0.5%`)
  - `g_meter.current`: `0.1` G
  - Pilot `*_pct` (`health_pct`, `oxygen_pct`, `hunger_pct`, `thirst_pct`): `0.5` percentage points
  - `heart_rate`: `1.0` bpm, `body_temperature` / `external_temperature`: `0.2` °C, `gravity`: `0.0005` G (deadband), `pressure`: `0.01`, `ambient_radiation_rate`: `0.01`, `force_feedback.*`: `0.02`
- **Zero-Throttle Immediate Bypass**:
  - First frame after connect or spawn.
  - Any binary flag, enum, string, weapon state, countermeasure, `actor.state.*`, `breathable_atmosphere`, `boost.engaged`, `boost.critical`, or `vehicle` presence change (`ENTER_SEAT` / `LEAVE_SEAT`).
  - Any non-empty `events.events[]` frame.
  - Pilot vitals alerts: `health < 30%`, `oxygen < 25%`, `hunger < 20%`, `thirst < 20%`, `heart_rate > 140`, `body_temperature < 35.0` or `> 38.5`, `intoxication_level > 0`, `ambient_radiation_rate > 0`.

---

## 6. Sentinel Normalization & PII Rules

- **Proto3 Presence & `optional`**: Missing `optional` subfields (`doors`, `annunciators`, `flight`, `gear`, `vtol`, `transformation`, `g_meter`, `power`, `shields`, `master_mode`) and absent top-level frames normalize to `null`.
- **`VehicleState.health` in 4.x**: Non-`optional` float `health` defaults to `0.0` in 4.x wire frames; normalizer MUST emit `null` whenever `patch_mode == "4.x"` and `0.0..1.0` only when `patch_mode == "5.x"`.
- **Range Sentinels**:
  - `altitude` / `radar_altitude >= 3.4e38` (`3.4028235e38`) → `null`.
  - `external_temperature <= -273.14` (`-273.15` °C) → `null`.
- **Gravity Deadband**: Ignore `abs(new_gravity - last_gravity) < 0.0005` g.
- **No-Frame Spawn Guard**: `> 15s` with 0 gRPC frames emits `status` (`game_connected: true, game_spawned: false`) and sets `ship/availability` and `pilot/availability` to `"offline"`.
- **PII Protection**:
  - `actor.state.uec_balance`: Emitted as `null` when `privacy.expose_uec_balance` is `false`; never logged at INFO/WARNING/ERROR; redacted in `--record --redact-pii`.
  - `vehicle.state.name` and `weapons.weapons[].name`: Trailing numeric entity IDs (`[_-]\d{6,}$`) are stripped by default (`privacy.strip_entity_ids: true`); `raw_name` stays `null` unless `strip_entity_ids` is `false`.
