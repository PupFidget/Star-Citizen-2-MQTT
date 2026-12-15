# Windows 11 PC Setup (`pc-bridge`)

This guide walks through installing and running the **Star Citizen PC Telemetry Bridge** (`pc-bridge`) on a Windows 11 LTSC gaming PC to stream local Star Citizen gRPC telemetry (`127.0.0.1:2942`) to your Home Assistant App on a Raspberry Pi 5.

> **Security Note:** Never commit or hardcode real LAN IP addresses, bearer tokens, or MQTT passwords. All examples below use placeholders such as `<HA_PI_HOST>`, `<BEARER_TOKEN>`, and `<MQTT_BROKER_HOST>`.

---

## 1. Prerequisites

- **OS:** Windows 11 LTSC (or Windows 10/11 x64)
- **Python:** Python 3.12+ installed with the Windows `py` launcher (`py -3.12 --version`)
- **Star Citizen:** LIVE (`4.x`) or PTU (`5.0/5.1`) installed via the RSI Launcher
- **Home Assistant App:** `Star Citizen Telemetry` installed and running on your Home Assistant OS host (see [`haos-pi5-deployment.md`](./haos-pi5-deployment.md)) with `ws_token` configured

---

## 2. Enable Star Citizen Local Telemetry

Star Citizen's local gRPC server listens on `127.0.0.1:2942` only while you are spawned in the game (no frames are sent in menus or loading screens).

### Option A: LIVE `4.x` (Read-Only Telemetry)

Set the `GRPC_CLIENT_SERVER_ENABLED` user environment variable in PowerShell, then **completely quit and restart the RSI Launcher** (including its system tray icon) so the game inherits the variable:

```powershell
setx GRPC_CLIENT_SERVER_ENABLED true
```

### Option B: `5.0 / 5.1` PTU (Telemetry + Safe Action Triggering)

Create or edit `USER.cfg` inside your game channel folder (for example `...\StarCitizen\PTU\USER.cfg` — make sure Windows does not save it as `USER.cfg.txt`) and add:

```ini
server.game.telemetry.enabled = 1
server.game.telemetry.trigger.actions.enabled = 1
```

> **Tip:** Check `Game.log` after launching to verify `Service 'sc.game.telemetry.v1.GameTelemetryService' registered` and `Local services server is running on 127.0.0.1:2942`.

---

## 3. Install `pc-bridge` and Generate Protobuf Stubs

Open PowerShell in the `pc-bridge` folder of this repository:

```powershell
cd "path\to\Star Citizen Telemetry MQTT\pc-bridge"

# 1. Create and activate a Python 3.12 virtual environment
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install runtime dependencies and editable package
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .

# 3. Generate protobuf/gRPC stubs from proto/sc_telemetry_v1.proto
.\scripts\generate_proto.ps1
```

If you prefer running the codegen script directly (inside your activated `.venv`):

```powershell
python .\scripts\generate_proto.py
```

> **Note:** On Windows, `py -3.12` bypasses an active virtual environment and invokes the global Python interpreter, whereas `python` uses the active `.venv` where `grpcio-tools` was installed.

---

## 4. Configure Security & Connection Parameters

Generate a strong random bearer token in PowerShell and paste the exact same value into the `ws_token` option of the **Star Citizen Telemetry** Home Assistant App:

```powershell
$token = [Convert]::ToBase64String((1..32 | ForEach-Object { Get-Random -Maximum 256 }))
$token
```

You can supply connection settings either via CLI flags or environment variables:

| Environment Variable | CLI Flag | Default | Description |
|---|---|---|---|
| `SC_WS_URL` | `--ws-url` | `ws://127.0.0.1:8765/ws` | Home Assistant App WebSocket URL, e.g. `ws://<HA_PI_HOST>:8765/ws` |
| `SC_WS_TOKEN` | `--ws-token` | `""` | Shared Bearer token matching the HA App `ws_token` option |
| `SC_TRANSPORT` | `--transport` | `ws` | Transport mode: `ws`, `mqtt`, or `both` |
| `SC_GRPC_TARGET` | `--grpc-target` | `127.0.0.1:2942` | Local Star Citizen gRPC endpoint |
| `SC_MAX_HZ` | `--max-hz` | `5.0` | Max publish rate (Hz) for high-frequency numeric groups |
| `SC_EXPOSE_UEC` | `--expose-uec` / `--no-expose-uec` | `true` | Expose `actor.state.uec_balance` to Home Assistant |
| `SC_STRIP_ENTITY_IDS` | `--strip-entity-ids` / `--no-strip-entity-ids` | `true` | Strip numeric entity IDs from ship and weapon names |

---

## 5. Run the Bridge

### Using the PowerShell Launcher (`Start-PCBridge.ps1`)

The repository includes `pc-bridge/scripts/Start-PCBridge.ps1` (and `run.bat`), which automatically creates `.venv`, runs `generate_proto.py` if needed, and starts `sc_bridge.cli`:

```powershell
# Live Star Citizen -> Home Assistant App over authenticated WebSocket
.\scripts\Start-PCBridge.ps1 `
  -WsUrl "ws://<HA_PI_HOST>:8765/ws" `
  -WsToken "<BEARER_TOKEN>"
```

### Mock Mode (Test Without Launching Star Citizen)

```powershell
.\scripts\Start-PCBridge.ps1 `
  -Mock `
  -MockScenario "5x_cycle" `
  -WsUrl "ws://<HA_PI_HOST>:8765/ws" `
  -WsToken "<BEARER_TOKEN>"
```

Available mock scenarios: `5x_cycle`, `4x_cycle`, `on_foot`, `vitals_alert`, `high_rate`.

### Record & Replay Telemetry Sessions

Capture a live or mock session to a JSONL file for offline debugging or dashboard tuning, optionally redacting PII (`uec_balance` and numeric entity ID suffixes):

```powershell
# Record a live session with PII redaction enabled
python -m sc_bridge.cli `
  --ws-url "ws://<HA_PI_HOST>:8765/ws" `
  --ws-token "<BEARER_TOKEN>" `
  --record ".\captures\flight_session.jsonl" `
  --redact-pii

# Replay a recorded session at 2x speed
python -m sc_bridge.cli `
  --replay ".\captures\flight_session.jsonl" `
  --replay-speed 2.0 `
  --ws-url "ws://<HA_PI_HOST>:8765/ws" `
  --ws-token "<BEARER_TOKEN>"
```

### Standalone Direct-to-MQTT Mode (`--transport mqtt|both`)

If you want `pc-bridge` to publish Home Assistant MQTT Discovery and telemetry directly to Mosquitto without going through the HA App WebSocket:

```powershell
python -m sc_bridge.cli `
  --transport mqtt `
  --mqtt-host "<MQTT_BROKER_HOST>" `
  --mqtt-port 1883 `
  --mqtt-user "<MQTT_USERNAME>" `
  --mqtt-password "<MQTT_PASSWORD>"
```

Use `--transport both` to stream over WebSocket to the HA App and directly to MQTT simultaneously.

---

## 6. Reconnect & Safety Behavior

- **Automatic Reconnect:** If Star Citizen is closed or restarted, `pc-bridge` reconnects to `127.0.0.1:2942` with exponential backoff (`1s` up to `30s` + jitter).
- **Menu / Loading Spawn Guard:** If connected to gRPC with zero frames for more than `15s` (for example while in the main menu), `pc-bridge` emits a `status` frame with `game_spawned: false` so ship and pilot entities mark `unavailable` cleanly without dropping the stream.
- **5.0/5.1 Action Safety Allowlist:** Only the 23 safe digital actions in `shared/contract/actions_allowlist.json` are permitted. Destructive commands (`self_destruct`, `eject`, and weapon fire) are unconditionally blocked (`REJECTED_BLOCKED` / `REJECTED_NOT_ALLOWLISTED`).
