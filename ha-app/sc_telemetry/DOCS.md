# Star Citizen 2 MQTT (SC2M) — Documentation

This **Home Assistant App** receives Star Citizen 5.0 LIVE telemetry (official CIG SDK `sc-5.0.4`) from **Windows Telemetry Bridge** over WebSocket (`ws://` or `wss://`).
It publishes `158` MQTT Discovery entities (`132` sensors and `26` allowlisted controls) under **Star Citizen Active Ship** and **Star Citizen Pilot**.

---

## 1. Install and Set Up the App

1. Open Home Assistant and select **Settings** > **Apps**.
2. Click **Install app**.
3. Open the top-right three-dot menu and click **Repositories**.
4. Paste `https://github.com/PupFidget/Star-Citizen-2-MQTT` and click **Add**.
5. Open **Star Citizen 2 MQTT** in the App Store and click **Install**.
6. Wait for Home Assistant Supervisor to build the container image.
7. Open the **Configuration** tab and set `ws_token` (see Section 2).
8. Click **Save**.
9. Open the **Info** tab, enable **Show in sidebar**, and click **Start**.
10. Click **Open Web UI** (or **SC2M** in the sidebar) to confirm the Ingress status page loads.

---

## 2. Configuration Options and Examples

Configure all App settings on the **Configuration** tab, then restart the App if running.

**WARNING:** Always set a strong 256-bit `ws_token` before exposing port `8765` on your local network.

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

### Example 1: Standard HAOS Setup (Mosquitto Auto-Discovery)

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

### Example 2: TLS-Encrypted WebSocket (`wss://`)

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

---

## 3. Required Setup Outside This App

1. **Install Mosquitto Broker:** Install and start the **Mosquitto broker** App in **Settings** > **Apps** (unless using an external **MQTT Broker**).
2. **Set Up the MQTT Integration:** Open **Settings** > **Devices & services** and confirm the built-in **MQTT** [integration](https://contributors.home-assistant.io/glossary/integration/) connects to Mosquitto.
3. **Install Windows Telemetry Bridge:** Download and install the `.msi` from `https://github.com/PupFidget/Star-Citizen-2-MQTT/releases` on Windows 11.
4. **Enable Star Citizen 5.0 LIVE Telemetry:** In Star Citizen, open **Options** > **Comms, FOIP, VR & Head Tracking**, set **Game Telemetry** to **Yes**, and copy the **Game Telemetry Passphrase**.
5. **Paste the Passphrase:** Paste the **Game Telemetry Passphrase** in **Windows Telemetry Bridge** (**Server & gRPC**). It stays strictly on Windows.
6. **Generate and Sync the Bearer Token:** Click **Generate** and **Copy** in **Windows Telemetry Bridge**, paste into `ws_token` here, restart this App, and click **Test Connection** on Windows.
7. **Check LAN Firewall:** Allow TCP port `8765` (or your `ws_port`) from your gaming PC to Home Assistant.
8. **Import a Lovelace Dashboard:** Copy YAML from `dashboards/` into a dashboard with **URL** path `star-citizen`.

---

## 4. Troubleshooting Quick Checks

- **`401 Unauthorized` in App logs:** Match the exact **Bearer Token** between **Windows Telemetry Bridge** and `ws_token`, save, and restart the App.
- **`429 Too Many Requests` in App logs:** Wait a few seconds for failed-auth backoff to reset.
- **Auth Failed banner in Ingress UI:** Star Citizen rejected the **Game Telemetry Passphrase**. Copy the current passphrase from Star Citizen and paste it into **Windows Telemetry Bridge**.
- **Entities show `Unavailable`:** Confirm **Mosquitto broker** is running and **SC2M** Ingress UI shows `MQTT Broker: Connected`.
- **Game Connected, ship/pilot entities `Unavailable`:** Star Citizen sends actor and vehicle data while spawned in-world; game session and debug sensors remain visible in menus.
- **Controls show `Unavailable`:** Enable **Game Telemetry Actions** in Star Citizen and sit in a ship seat.
- **Test without a PC:** Click **Start Mock Simulator** in the **SC2M** Ingress UI.

---

## 5. Known Limitations

- **Star Citizen 5.0 LIVE Only:** Targets official CIG Telemetry SDK `sc-5.0.4` (`sc.game.telemetry.v1`).
- **Mandatory Passphrase:** Star Citizen requires the in-game **Game Telemetry Passphrase** on `127.0.0.1:2942`. Regenerating the passphrase requires pasting the new value into **Windows Telemetry Bridge**.
- **Deliberate Player Input Only:** Per Cloud Imperium Games Developer Terms Section 4, actions must only be triggered by deliberate player input (manual taps or physical controls) rather than unattended automations.
- **Blocked Destructive & Combat Actions:** Destructive and combat actions (`self_destruct`, `eject`, `attack`, `fire_weapon`) are blocked by the `26`-action allowlist.
- **Unencrypted `ws://` LAN Caveat:** Enable `ws_ssl: true` (`wss://`) on shared or untrusted networks.
- **Home Assistant Recorder Load:** Keep polling rates at `5 Hz` or lower on compact Home Assistant hosts.
- **Unsigned Windows Installer:** Verify the `.msi` SHA-256 checksum against `SHA256SUMS.txt`.

---

## 6. Help and Bug Reports

Report bugs or ask setup questions on GitHub Issues:
https://github.com/PupFidget/Star-Citizen-2-MQTT/issues

**NOTE:** Logs automatically redact **Bearer Token** secrets, **MQTT Broker** passwords, **Game Telemetry Passphrase** values, Windows usernames, and public IP addresses (`<PUBLIC_IP_REDACTED>`), while preserving `127.0.0.1:2942`.

**WARNING:** Review pasted logs to confirm no private LAN IP addresses or secrets remain before posting publicly.

Include:
- Home Assistant OS version and hardware.
- Star Citizen 5.0 LIVE build or Mock Mode status.
- Redacted App logs and **Windows Telemetry Bridge** diagnostics (**Copy Diagnostics**).

---

## 7. Legal and License

This project is unofficial and independent. It is neither endorsed nor supported by Roberts Space Industries or Cloud Imperium Games.

- **SC2M Code:** MIT License (`LICENSE`).
- **Official CIG SDK (`sc-5.0.4`):** Star Citizen Developer Terms and Licence (`LICENSES/LicenseRef-StarCitizen-Developer-Terms.txt`, `NOTICE`, `THIRD_PARTY_LICENSES.md`).

## AI-Assisted Development

Star Citizen 2 MQTT (SC2M) was developed with the assistance of large language models (LLMs) to help write, refactor, and document the Windows Bridge, Home Assistant App, and installer.

- **Human-in-the-loop:** Architecture decisions, security boundaries, and live testing against Star Citizen and Home Assistant are handled manually.
- **No AI at runtime:** The installed software runs completely locally with zero AI services, cloud telemetry, or external API calls.
- **Contributions welcome:** If you spot a bug, edge case, or cleaner way to implement something, feel free to open an issue or pull request.
