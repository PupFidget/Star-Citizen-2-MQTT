# Star Citizen 2 MQTT (SC2M) — Documentation

This **Home Assistant App** receives telemetry from **Windows Telemetry Bridge** over WebSocket (`ws://` or `wss://`).
It publishes `125` MQTT Discovery entities (`102` sensors and `23` safe controls) under **Star Citizen Active Ship** and **Star Citizen Pilot**.

---

## 1. Install and Set Up the App

1. Open Home Assistant and select **Settings** > **Apps**.
2. Click **Install app**.
3. Open the top-right three-dot menu and click **Repositories**.
4. Paste `https://github.com/PupFidget/Star-Citizen-2-MQTT` and click **Add**.
5. Open **Star Citizen 2 MQTT** in the App Store and click **Install**.
6. Wait for Home Assistant Supervisor to build the container image.
7. Open the **Configuration** tab and set `ws_token` (see Section 2 and Section 3).
8. Click **Save**.
9. Open the **Info** tab, enable **Show in sidebar**, and click **Start**.
10. Click **Open Web UI** (or **SC2M** in the sidebar) to verify the Ingress status page loads.

---

## 2. Configuration Options and Examples

Configure all App settings on the **Configuration** tab, then restart the App if running.

**WARNING:** Never leave `ws_token` empty when Home Assistant is reachable on a local network.

### Option Reference

| Option | Required | Description | Default | Example |
| --- | --- | --- | --- | --- |
| `ws_port` | Yes | TCP port listening for **Windows Telemetry Bridge** WebSocket connections. | `8765` | `8765` |
| `ws_token` | Yes | Shared 256-bit **Bearer Token** matching **Windows Telemetry Bridge**. | `""` | `"<YOUR_256_BIT_BEARER_TOKEN>"` |
| `ws_ssl` | No | Enable TLS (`wss://`) encryption on the WebSocket server. | `false` | `true` |
| `ws_certfile` | If `ws_ssl` | Certificate filename inside `/ssl` used when `ws_ssl` is `true`. | `""` | `"fullchain.pem"` |
| `ws_keyfile` | If `ws_ssl` | Private key filename inside `/ssl` used when `ws_ssl` is `true`. | `""` | `"privkey.pem"` |
| `mqtt_host` | No | Manual **MQTT Broker** hostname or IP. Leave blank to auto-discover Mosquitto. | `""` | `"<MQTT_BROKER_HOST>"` |
| `mqtt_port` | No | Manual **MQTT Broker** TCP port when `mqtt_host` is set. | `1883` | `1883` |
| `mqtt_username` | No | Manual **MQTT Broker** username when `mqtt_host` is set. | `""` | `"<MQTT_USERNAME>"` |
| `mqtt_password` | No | Manual **MQTT Broker** password when `mqtt_host` is set. | `""` | `"<MQTT_PASSWORD>"` |
| `mqtt_ssl` | No | Enable TLS for manual **MQTT Broker** connections. | `false` | `false` |
| `log_level` | Yes | Application log verbosity (`debug`, `info`, `warning`, or `error`). | `"info"` | `"info"` |

### Example 1: Standard HAOS Setup (Mosquitto Auto-Discovery over LAN)

```yaml
ws_port: 8765
ws_token: "<YOUR_256_BIT_BEARER_TOKEN>"
ws_ssl: false
ws_certfile: ""
ws_keyfile: ""
mqtt_host: ""
mqtt_port: 1883
mqtt_username: ""
mqtt_password: ""
mqtt_ssl: false
log_level: info
```

### Example 2: TLS-Encrypted WebSocket (`wss://`) Using `/ssl` Certificates

```yaml
ws_port: 8765
ws_token: "<YOUR_256_BIT_BEARER_TOKEN>"
ws_ssl: true
ws_certfile: "fullchain.pem"
ws_keyfile: "privkey.pem"
mqtt_host: ""
mqtt_port: 1883
mqtt_username: ""
mqtt_password: ""
mqtt_ssl: false
log_level: info
```

### Example 3: External MQTT Broker Override

```yaml
ws_port: 8765
ws_token: "<YOUR_256_BIT_BEARER_TOKEN>"
ws_ssl: false
ws_certfile: ""
ws_keyfile: ""
mqtt_host: "<MQTT_BROKER_HOST>"
mqtt_port: 8883
mqtt_username: "<MQTT_USERNAME>"
mqtt_password: "<MQTT_PASSWORD>"
mqtt_ssl: true
log_level: info
```

---

## 3. Required Setup Outside This App

This App only receives and translates telemetry inside Home Assistant OS. Complete these external steps too:

1. **Install Mosquitto Broker:** Install and start the **Mosquitto broker** App in **Settings** > **Apps** (unless using an external **MQTT Broker**).
2. **Set Up the MQTT Integration:** Open **Settings** > **Devices & services**, verify the built-in **MQTT** [integration](https://contributors.home-assistant.io/glossary/integration/) is configured, and confirm it connects to Mosquitto.
3. **Install Windows Telemetry Bridge:** On your Windows 11 gaming PC, download and install the `.msi` from `https://github.com/PupFidget/Star-Citizen-2-MQTT/releases`.
4. **Enable Star Citizen Telemetry:** Turn on `GRPC_CLIENT_SERVER_ENABLED` (LIVE 4.x) or `USER.cfg` flags (5.0 PTU) in **Server & gRPC**, then restart RSI Launcher and Star Citizen.
5. **Generate and Sync the Bearer Token:** Click **Generate** and **Copy** in **Windows Telemetry Bridge**, paste into `ws_token` here, restart this App, and click **Test Connection** on Windows.
6. **Check LAN Firewall:** Ensure TCP port `8765` (or your `ws_port`) accepts LAN connections from your gaming PC.
7. **Import a Lovelace Dashboard:** Copy YAML from `dashboards/` on GitHub into a dashboard whose **URL** path is `star-citizen`.

---

## 4. Troubleshooting Quick Checks

- **`401 Unauthorized` in App logs:** Copy the exact **Bearer Token** from **Windows Telemetry Bridge** into `ws_token`, save, and restart the App.
- **`429 Too Many Requests` in App logs:** Wait a few seconds for failed-auth backoff to reset before testing again.
- **Entities show `Unavailable`:** Confirm the **Mosquitto broker** App is running and **SC2M** Ingress UI shows `MQTT Broker: Connected`.
- **Bridge connected, ship/pilot entities `Unavailable`:** Star Citizen sends telemetry only while spawned in-world, not in menus or loading screens.
- **Test without a PC:** Click **Start Mock Simulator** in the **SC2M** Ingress UI to verify MQTT Discovery and dashboards immediately.

---

## 5. Known Limitations

- **Game Spawn Requirement:** Star Citizen exposes `127.0.0.1:2942` only while your character is spawned in the universe.
- **LIVE 4.x Read-Only:** LIVE `4.x` supports telemetry sensors only. All `23` switch and button controls remain `Unavailable` during `4.x` sessions.
- **5.0 PTU Endpoint Availability:** Cloud Imperium Games can toggle the PTU gRPC server or `TriggerGameAction` RPCs across builds. Use Mock Mode for offline testing.
- **Blocked Destructive Actions:** Destructive controls (`self_destruct`, `eject`, and weapon fire) are permanently disabled by the safety allowlist.
- **Unencrypted `ws://` LAN Caveat:** Using `ws://` transmits telemetry and `ws_token` unencrypted on your LAN. Enable `ws_ssl: true` (`wss://`) on shared or untrusted networks.
- **Home Assistant Recorder Load:** Setting polling rates above `5 Hz` increases Mosquitto and SD-card/SSD database writes on Raspberry Pi hosts.
- **Unsigned Windows Installer:** The `.msi` binary is unsigned; verify its SHA-256 checksum against `SHA256SUMS.txt` before bypassing SmartScreen.

---

## 6. Help and Bug Reports

Report bugs, share logs, or ask setup questions on GitHub Issues:
https://github.com/PupFidget/Star-Citizen-2-MQTT/issues

**NOTE:** **Home Assistant App** and **Windows Telemetry Bridge** automatically redact **Bearer Token** secrets, **MQTT Broker** passwords, Windows usernames, and public IP addresses (`<PUBLIC_IP_REDACTED>`) in logs, while preserving `127.0.0.1:2942`.

**NOTE:** Use **Copy Diagnostics** in **Windows Telemetry Bridge** (**Tools & Logs**) to mask private LAN IP addresses as `<LAN_IP_1>` automatically, or set `SC_SCRUB_LAN_IPS=true` for container logs.

**WARNING:** Review pasted logs to confirm no private LAN IP addresses, custom URLs, or secrets remain before posting a public issue.

When reporting a bug, please include:

- Your Home Assistant OS version and hardware (for example Raspberry Pi 5).
- Your Star Citizen version (`LIVE 4.x` vs. `5.0 PTU`) or Mock Mode status.
- Redacted App logs from **Settings** > **Apps** > **Star Citizen 2 MQTT** > **Log** and **Windows Telemetry Bridge** (**Tools & Logs**).

---

## 7. License

This Home Assistant App and companion repository are licensed under the **MIT License**.
See `LICENSE` in the repository root (`https://github.com/PupFidget/Star-Citizen-2-MQTT`).

---

## 8. Disclaimer

This is an unofficial community project with no affiliation with Cloud Imperium Games or Home Assistant.

---

## 9. Acknowledgements

Thank you to the community contributors whose open documentation and reference projects helped make **Star Citizen 2 MQTT (SC2M)** possible:

- **[SpartanWolf723/sc-telemetry-api](https://github.com/SpartanWolf723/sc-telemetry-api)** — Star Citizen Local Telemetry API protocol documentation and schema reference.
- **[citizenspooner/SpoonerSystems-Beta](https://github.com/citizenspooner/SpoonerSystems-Beta/)** — Community Star Citizen telemetry consumer reference and inspiration.

## AI-Assisted Development

Star Citizen 2 MQTT (SC2M) was developed with the assistance of large language models (LLMs) to help write, refactor, and document the Windows Bridge, Home Assistant App, and installer.

- **Human-in-the-loop:** Architecture decisions, security boundaries, and live testing against Star Citizen and Home Assistant are handled manually.
- **No AI at runtime:** The installed software runs completely locally with zero AI services, cloud telemetry, or external API calls.
- **Contributions welcome:** If you spot a bug, edge case, or cleaner way to implement something, feel free to open an issue or pull request.
