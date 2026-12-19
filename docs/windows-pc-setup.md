# Star Citizen 2 MQTT (SC2M) — PC Bridge CLI & Developer Setup

**NOTE:** Standard Windows 11 users should install the pre-built **Star Citizen 2 MQTT** `.msi` app, which bundles .NET 9 and the worker executable. See [Installation Guide](INSTALL.md).

Use this guide to run `pc-bridge` from Python source on Windows 11 for development, CLI automation, record/replay testing, or standalone direct-to-MQTT mode.

**WARNING:** Never commit or hardcode real LAN IP addresses, **Bearer Token** values, **Game Telemetry Passphrase** values, or **MQTT Broker** passwords.

---

## 1. Prerequisites

- **OS:** Windows 11 (x64)
- **Python:** Python 3.12+ with the Windows `py` launcher (`py -3.12 --version`)
- **Star Citizen:** **5.0 LIVE** installed via the RSI Launcher
- **Home Assistant App:** **Star Citizen 2 MQTT** running on Home Assistant OS with `ws_token` configured

---

## 2. Enable Star Citizen 5.0 LIVE Telemetry

Star Citizen's local gRPC server listens on `127.0.0.1:2942` using the official `sc.game.telemetry.v1` schema (`sc-5.0.4`).

1. Open **Options** > **Comms, FOIP, VR & Head Tracking** in Star Citizen.
2. Set **Game Telemetry** to **Yes**.
3. *(Optional)* Set **Game Telemetry Actions** to **Yes** for the `26` allowlisted controls.
4. *(Optional)* Set **Game Telemetry Debug Info** to **Yes** for FPS, frame time, VRAM, ping, and server metrics.
5. Copy the **Game Telemetry Passphrase**.

Optionally, set these keys in `<STAR_CITIZEN_INSTALL_DIR>\LIVE\USER.cfg`:

```ini
server.game.telemetry.enabled = 1
server.game.telemetry.trigger.actions.enabled = 1
server.game.telemetry.debug.displayinfo = 1
```

---

## 3. Install `pc-bridge` and Generate Protobuf Stubs

Open PowerShell inside `<REPO_ROOT>\pc-bridge`:

```powershell
cd "<REPO_ROOT>\pc-bridge"

# 1. Create and activate a Python 3.12 virtual environment
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install runtime dependencies and editable package
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -e .

# 3. Generate protobuf/gRPC stubs from proto/sc/game/telemetry/v1/{types,api}.proto
.\scripts\generate_proto.ps1
```

**NOTE:** `generate_proto.ps1` uses `.venv\Scripts\python.exe` automatically when present.

---

## 4. Configure Environment Variables and Flags

Pass the **Game Telemetry Passphrase** via the `SC_TELEMETRY_PASSPHRASE` environment variable (preferred over command-line flags).

| Environment Variable | CLI Flag | Default | Description |
| --- | --- | --- | --- |
| `SC_WS_URL` | `--ws-url` | `ws://127.0.0.1:8765/ws` | HA App WebSocket URL (`ws://` or `wss://<HA_HOST>:8765/ws`) |
| `SC_WS_TOKEN` | `--ws-token` | `""` | Shared **Bearer Token** matching `ws_token` |
| `SC_WS_CA_CERT` | `--ws-ca-cert` | `None` | Optional PEM CA certificate path for `wss://` |
| `SC_TELEMETRY_PASSPHRASE` | `--telemetry-passphrase` | `""` | Star Citizen **Game Telemetry Passphrase** (local only; never sent to HA) |
| `SC_TRANSPORT` | `--transport` | `ws` | Output transport mode: `ws`, `mqtt`, or `both` |
| `SC_GRPC_TARGET` | `--grpc-target` | `127.0.0.1:2942` | Local Star Citizen gRPC endpoint |
| `SC_MAX_HZ` | `--max-hz` | `5.0` | Max publish rate (Hz) for numeric telemetry groups |
| `SC_EXPOSE_UEC` | `--expose-uec` / `--no-expose-uec` | `true` | Expose `actor.state.uec_balance` (when non-zero) |
| `SC_EXPOSE_PLAYER_NAME` | `--expose-player-name` | `false` | Expose `actor.state.player_name` (disabled by default) |
| `SC_STRIP_ENTITY_IDS` | `--strip-entity-ids` / `--no-strip-entity-ids` | `true` | Strip numeric entity ID suffixes from ship and weapon names |
| `SC_DISABLED_SENSORS` | `--disabled-sensors` | `""` | Comma-separated sensor IDs to exclude |
| `SC_DISABLED_CONTROLS` | `--disabled-controls` | `""` | Comma-separated control IDs to exclude |
| `SC_SCRUB_LAN_IPS` | `--scrub-lan-ips` / `--no-scrub-lan-ips` | `false` | Mask private LAN IPs as `<LAN_IP_1>` in live logs |
| — | `--ipc-stdio` | `false` | Managed stdin/stdout JSON-lines IPC mode (used by the Windows GUI) |

---

## 5. Run the Bridge

### Live Star Citizen 5.0 LIVE Connection

```powershell
$env:SC_TELEMETRY_PASSPHRASE = "<YOUR_GAME_TELEMETRY_PASSPHRASE>"
.\scripts\Start-PCBridge.ps1 `
  -WsUrl "wss://<HA_HOST>:8765/ws" `
  -WsToken "<BEARER_TOKEN>"
```

### Mock Mode (Offline Testing)

```powershell
.\scripts\Start-PCBridge.ps1 `
  -Mock `
  -MockScenario "flight_cycle" `
  -WsUrl "ws://<HA_HOST>:8765/ws" `
  -WsToken "<BEARER_TOKEN>"
```

Available mock scenarios: `flight_cycle`, `on_foot`, `vitals_alert`, `high_rate`.

### Record and Replay Telemetry Sessions

```powershell
# Record a live session with PII redaction enabled
$env:SC_TELEMETRY_PASSPHRASE = "<YOUR_GAME_TELEMETRY_PASSPHRASE>"
python -m sc_bridge.cli `
  --ws-url "wss://<HA_HOST>:8765/ws" `
  --ws-token "<BEARER_TOKEN>" `
  --record ".\captures\flight_session.jsonl" `
  --redact-pii

# Replay a recorded session at 2x speed
python -m sc_bridge.cli `
  --replay ".\captures\flight_session.jsonl" `
  --replay-speed 2.0 `
  --ws-url "wss://<HA_HOST>:8765/ws" `
  --ws-token "<BEARER_TOKEN>"
```

### Standalone Direct-to-MQTT Mode (`--transport mqtt|both`)

```powershell
$env:SC_TELEMETRY_PASSPHRASE = "<YOUR_GAME_TELEMETRY_PASSPHRASE>"
python -m sc_bridge.cli `
  --transport mqtt `
  --mqtt-host "<MQTT_BROKER_HOST>" `
  --mqtt-port 1883 `
  --mqtt-user "<MQTT_USERNAME>" `
  --mqtt-password "<MQTT_PASSWORD>"
```

---

## 6. Auth, Reconnect, and Safety Behavior

- **`UNAUTHENTICATED` Handling:** Pauses blind reconnect loops until a new passphrase is provided, avoiding rate limits after clicking **Regenerate** in Star Citizen.
- **`RESOURCE_EXHAUSTED` Handling:** Waits before retrying when Star Citizen rate-limits authentication attempts.
- **Automatic Reconnect:** Reconnects on `UNAVAILABLE` with jittered exponential backoff (`1s` to `30s`, `±20%`).
- **Contract Latch:** Caches `ContractDetails` per `ActorContract.revision` and resets on reconnect or absent actor frames.
- **Automatic Log Sanitization:** Scrubs **Bearer Token** values, **MQTT Broker** passwords, **Game Telemetry Passphrase** values, Windows usernames, local paths, and public IPs (`<PUBLIC_IP_REDACTED>`).
- **Action Safety Allowlist:** Only the `26` allowlisted actions in [actions_allowlist.json](../shared/contract/actions_allowlist.json) are permitted. Destructive and combat commands (`self_destruct`, `eject`, `attack`, `fire_weapon`) are blocked.
