# Star Citizen 2 MQTT (SC2M) — Configuration and First-Run Setup Guide

Follow this sequence to configure telemetry, verify your connection, and import a dashboard.

---

## 1. Enable Star Citizen Telemetry

### Option A: LIVE 4.x (Read-Only Telemetry)

1. Open **Windows Telemetry Bridge** from the Start Menu or System Tray.
2. Select **Server & gRPC** in the left navigation pane.
3. Turn on **Enable gRPC Client Server (LIVE 4.x Env Var)**.
4. Check the status box below the toggle to confirm `GRPC_CLIENT_SERVER_ENABLED=true`.
5. Close both Star Citizen and the RSI Launcher completely if either is open.
6. Reopen the RSI Launcher and launch Star Citizen so the game reads the new environment variable.

### Option B: 5.0 PTU (Telemetry and Safe Controls)

**NOTE:** The bridge backs up your existing `USER.cfg` as `USER.cfg.bak` before making atomic edits.

1. Open **Server & gRPC** in **Windows Telemetry Bridge**.
2. Expand **5.0 PTU Telemetry & Actions (USER.cfg)**.
3. Select your PTU folder (for example `<STAR_CITIZEN_INSTALL_DIR>\PTU`), or click **Browse...** to locate it.
4. Enable `server.game.telemetry.enabled = 1`.
5. Enable `server.game.telemetry.trigger.actions.enabled = 1`.
6. Click **Write USER.cfg Safely**.
7. Restart Star Citizen to apply the `USER.cfg` changes.

---

## 2. Connect to Home Assistant

1. Open **Server & gRPC** in **Windows Telemetry Bridge**.
2. Select `wss` for TLS-encrypted WebSocket connections, or `ws` on a trusted private home LAN.

**WARNING:** Plain `ws://` sends your **Bearer Token** and telemetry unencrypted over the LAN. Use `wss://` with TLS certificates if your network is shared or untrusted.

3. Enter your Home Assistant hostname or IP (for example `<HA_HOST>`) in **Home Assistant Host & Port**.
4. Keep port `8765` (or match the `ws_port` value configured in **Home Assistant App**).
5. Select a PEM file in **Custom CA Certificate** if you use `wss` with a local or self-signed certificate.
6. Click **Generate** in the **Bearer Token** row to create a cryptographically random 256-bit secret.
7. Click **Copy** to copy the **Bearer Token** to your clipboard.
8. Open **Home Assistant App** (**Star Citizen 2 MQTT**) > **Configuration**, paste the token into `ws_token`, click **Save**, and restart the App.
9. Return to **Windows Telemetry Bridge** and click **Test Connection**.
10. Click **Save & Apply** in the bottom bar when the connection test passes.

**NOTE:** Your **Bearer Token** is encrypted on disk with Windows DPAPI (`CurrentUser`) and sent to the worker over private standard input, never on command lines.

---

## 3. Configure Sensors, Controls, and Polling Rate

1. Select **Sensors** in the left navigation pane.
2. Turn off any sensors you do not track in Home Assistant, and click **Save & Apply**.
3. Select **5.0 Controls** in the left navigation pane.
4. Review and enable or disable individual 5.0 switches and buttons.

**CAUTION:** High telemetry rates above `5 Hz` increase Mosquitto traffic and Home Assistant Recorder database writes. On a Raspberry Pi, keep **Numeric Telemetry Max Publish Rate (Hz)** at `5 Hz` or lower.

5. Select **Performance & Rate** in the left navigation pane.
6. Click **5 Hz (Recommended)** or **1 Hz (Eco)**, or move the slider to your target limit.

**NOTE:** Binary state changes (landing gear, lights, VTOL, power, doors, and pilot vitals alerts) always publish immediately.

7. Click **Save & Apply** to push your filters and rate limits to **Home Assistant App**.

---

## 4. Test Without Star Citizen (Mock Mode)

Use Mock Mode to verify your entire Home Assistant setup while offline or out of game.

1. Select **Tools & Logs** in the left navigation pane.
2. Select `5x_cycle` in **Mock Telemetry Mode** and turn the toggle on.
3. Click **Save & Apply**.
4. Select **Home** and click **Start** on the **PC Telemetry Bridge** card.
5. Verify that **Home Assistant App WebSocket** shows a connected status and active `Hz` frame rate.
6. Open Home Assistant and navigate to **Settings** > **Devices & services** > **MQTT**.
7. Verify that **Star Citizen Active Ship** and **Star Citizen Pilot** appear with live sensor updates.
8. Turn **Mock Telemetry Mode** off in **Tools & Logs** and click **Save & Apply** before flying live.

**NOTE:** You can also start synthetic telemetry directly from the **SC2M** Ingress UI in Home Assistant when testing without a Windows PC.

---

## 5. Import the Lovelace Dashboard

Choose either the Material Symbols dashboard ([sc_telemetry_dashboard.yaml](../dashboards/sc_telemetry_dashboard.yaml)) or the pure native dashboard ([sc_telemetry_dashboard_native.yaml](../dashboards/sc_telemetry_dashboard_native.yaml)).

**NOTE:** The Material dashboard requires free Material Symbols (`m3r:` / `m3rf:`) cards installed via HACS. Choose the native dashboard if you want zero custom frontend cards.

1. Open [sc_telemetry_dashboard.yaml](../dashboards/sc_telemetry_dashboard.yaml) or [sc_telemetry_dashboard_native.yaml](../dashboards/sc_telemetry_dashboard_native.yaml) and copy all YAML contents.
2. Open Home Assistant in your browser and select **Settings** > **Dashboards**.
3. Click **Add Dashboard** > **New dashboard from scratch**.
4. Enter `Star Citizen 2 MQTT` as the title, set the **URL** path to `star-citizen`, and click **Create**.
5. Open the new dashboard.
6. Click the top-right pencil icon to enter edit mode.
7. Click the top-right three-dot menu and select **Raw configuration editor**.
8. Replace all editor contents with your copied YAML.
9. Click **Save**, close the editor, and verify all three dashboard tabs (**Flight & Ship**, **Pilot & Vitals**, **Controls & Diagnostics**).

---

## 6. Privacy Controls and Redacted Diagnostics

**Windows Telemetry Bridge** automatically redacts **Bearer Token** secrets, **MQTT Broker** passwords, Windows usernames, and public IP addresses in all live logs.

1. Select **Tools & Logs** in the left navigation pane.
2. Under **Privacy**, review **Expose aUEC Wallet Balance** and **Strip Numeric Entity IDs from Ship & Weapon Names**.
3. Turn on **Scrub LAN IPs in Live Logs** if you want private LAN IP addresses masked as `<LAN_IP_1>` in the live viewer.

**NOTE:** Local loopback `127.0.0.1:2942` always stays visible so you can verify Star Citizen gRPC connectivity.

4. Click **Copy Diagnostics** above **Scrubbed Bridge Logs** when preparing a bug report or GitHub issue.
5. Verify that tokens, usernames, public IPs (`<PUBLIC_IP_REDACTED>`), and private LAN IPs (`<LAN_IP_1>`) are masked before sharing.
