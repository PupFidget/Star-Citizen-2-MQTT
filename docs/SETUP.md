# Star Citizen 2 MQTT (SC2M) — Configuration and First-Run Setup Guide

Follow these steps to configure Star Citizen 5.0 LIVE telemetry, connect Home Assistant, and import a dashboard.

---

## 1. Enable Star Citizen 5.0 LIVE Telemetry

1. Launch Star Citizen 5.0 LIVE.
2. Open **Options** > **Comms, FOIP, VR & Head Tracking**.
3. Set **Game Telemetry** to **Yes**.
4. *(Optional)* Set **Game Telemetry Actions** to **Yes** to enable the `26` allowlisted ship and pilot controls.
5. *(Optional)* Set **Game Telemetry Debug Info** to **Yes** to publish FPS, frame time, VRAM, ping, server FPS, and shard sensors.
6. Copy the **Game Telemetry Passphrase** shown below the telemetry options.
7. Open **Windows Telemetry Bridge** and select **Server & gRPC**.
8. Click **Paste** next to **Game Telemetry Passphrase** (or paste into the masked input field).
9. Click **Save & Apply**.

**NOTE:** If you click **Regenerate** in Star Citizen later, the bridge pauses authentication retries and shows **Authentication Failed**. Paste the new passphrase in **Server & gRPC** and click **Save & Apply** to reconnect.

**NOTE:** **Game Telemetry Passphrase** is encrypted on your PC with Windows DPAPI (`CurrentUser`) and stays strictly local on Windows.

### Optional: Headless `USER.cfg` Configuration

Use the **Optional USER.cfg Settings (Star Citizen 5.0 LIVE)** expander on **Server & gRPC** to write settings directly to `USER.cfg`. The bridge saves a `USER.cfg.bak` backup before updating the file atomically.

1. Expand **Optional USER.cfg Settings (Star Citizen 5.0 LIVE)**.
2. Select your Star Citizen `LIVE` folder (for example `<STAR_CITIZEN_INSTALL_DIR>\LIVE`), or click **Browse...**.
3. Toggle `server.game.telemetry.enabled = 1`, `server.game.telemetry.trigger.actions.enabled = 1`, and `server.game.telemetry.debug.displayinfo = 1` as needed.
4. Click **Write USER.cfg Safely**.
5. Restart Star Citizen to apply the `USER.cfg` changes.

---

## 2. Connect to Home Assistant

1. Open **Server & gRPC** in **Windows Telemetry Bridge**.
2. Select `wss` for TLS-encrypted WebSocket connections, or `ws` on a trusted private home LAN.

**WARNING:** Plain `ws://` sends your **Bearer Token** and telemetry unencrypted over the LAN. Use `wss://` with TLS certificates on shared or untrusted networks.

3. Enter your Home Assistant hostname or IP (for example `<HA_HOST>`) in **Home Assistant Host & Port**.
4. Keep port `8765`, or match the `ws_port` value in **Home Assistant App**.
5. Select a PEM file in **Custom CA Certificate** if you use `wss` with a local or self-signed certificate.
6. Click **Generate** in the **Bearer Token** row to create a random 256-bit secret.
7. Click **Copy** to copy the **Bearer Token**.
8. Open **Home Assistant App** (**Star Citizen 2 MQTT**) > **Configuration**, paste the token into `ws_token`, click **Save**, and restart the App.
9. Return to **Windows Telemetry Bridge** and click **Test Connection**.
10. Click **Save & Apply** when the connection test passes.

---

## 3. Configure Sensors, Controls, and Polling Rate

1. Select **Sensors** in the left navigation pane.
2. Enable or disable individual sensors, or choose a preset (**Enable All (132)**, **Recommended Essentials**, or **Low Bandwidth / Minimal**).
3. Select **Controls** in the left navigation pane.
4. Enable or disable individual switches and buttons (`26` total).

**NOTE:** Per Cloud Imperium Games Developer Terms Section 4, actions triggered through Home Assistant must come from deliberate player input (manual taps or physical controls) rather than unattended automations.

**CAUTION:** Telemetry rates above `5 Hz` increase **MQTT Broker** traffic and Home Assistant Recorder database writes. On compact Home Assistant hosts, keep **Numeric Telemetry Max Publish Rate (Hz)** at `5 Hz` or lower.

5. Select **Performance & Rate** in the left navigation pane.
6. Click **5 Hz (Recommended)** or **1 Hz (Eco)**, or move the slider to your preferred rate.
7. Click **Save & Apply** to sync changes live to **Home Assistant App**.

---

## 4. Test Without Star Citizen (Mock Mode)

Use Mock Mode to verify your setup before launching Star Citizen.

1. Select **Tools & Logs** in the left navigation pane.
2. Select `flight_cycle` in **Mock Telemetry Mode** and turn the toggle on.
3. Click **Save & Apply**.
4. Select **Home** and click **Start** on the **PC Telemetry Bridge** card.
5. Confirm **Home Assistant App WebSocket** shows a connected status and active `Hz` rate.
6. Open Home Assistant and select **Settings** > **Devices & services** > **MQTT**.
7. Confirm **Star Citizen Active Ship** and **Star Citizen Pilot** appear with live sensor updates.
8. Turn **Mock Telemetry Mode** off in **Tools & Logs** and click **Save & Apply** before playing live.

**NOTE:** You can also click **Start Mock Simulator** in the **SC2M** Ingress UI in Home Assistant to test without a Windows PC.

---

## 5. Import the Lovelace Dashboard

Choose either the Material dashboard ([sc_telemetry_dashboard.yaml](../dashboards/sc_telemetry_dashboard.yaml)) or the pure-native dashboard ([sc_telemetry_dashboard_native.yaml](../dashboards/sc_telemetry_dashboard_native.yaml)).

**NOTE:** The Material dashboard requires Material Symbols (`m3r:` / `m3rf:`) cards from HACS. Choose the native dashboard for zero custom card dependencies.

1. Open [sc_telemetry_dashboard.yaml](../dashboards/sc_telemetry_dashboard.yaml) or [sc_telemetry_dashboard_native.yaml](../dashboards/sc_telemetry_dashboard_native.yaml) and copy all YAML contents.
2. Open Home Assistant and select **Settings** > **Dashboards**.
3. Click **Add Dashboard** > **New dashboard from scratch**.
4. Enter `Star Citizen 2 MQTT` as the title, set **URL** to `star-citizen`, and click **Create**.
5. Open the new dashboard, click the top-right pencil icon, open the three-dot menu, and select **Raw configuration editor**.
6. Replace all contents with your copied YAML and click **Save**.
7. Verify all three views: **Flight & Ship**, **Pilot Vitals & Environment**, and **Controls & Diagnostics**.

---

## 6. Privacy Controls and Redacted Diagnostics

**Windows Telemetry Bridge** automatically redacts **Bearer Token** secrets, **MQTT Broker** passwords, **Game Telemetry Passphrase** values, Windows usernames, and public IP addresses in all logs.

1. Select **Tools & Logs** in the left navigation pane.
2. Under **Privacy**, review **Expose Player Handle** (off by default), **Expose aUEC Wallet Balance**, and **Strip Numeric Entity IDs from Ship & Weapon Names**.
3. Enable **Scrub LAN IPs in Live Logs** to mask private LAN IP addresses as `<LAN_IP_1>` in the live viewer.
4. Click **Copy Diagnostics** when preparing a bug report.
5. Review the copied text to verify secrets, passphrases, usernames, public IPs (`<PUBLIC_IP_REDACTED>`), and LAN IPs (`<LAN_IP_1>`) are masked.
