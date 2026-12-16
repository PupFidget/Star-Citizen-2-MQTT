# Star Citizen 2 MQTT (SC2M) — HAOS (Raspberry Pi 5) Deployment Guide

This guide covers deploying **Star Citizen 2 MQTT** (**SC2M**) on Home Assistant OS (HAOS), including local `/addons` Samba development on Raspberry Pi 5 (`aarch64`).

**NOTE:** For normal installation, add `https://github.com/PupFidget/Star-Citizen-2-MQTT` in the Home Assistant App Store instead. See [Installation Guide](INSTALL.md).

**WARNING:** Never commit or hardcode real hostnames, LAN IP addresses, **Bearer Token** values, or **MQTT Broker** passwords. Examples below use `<HA_HOST>`, `<BEARER_TOKEN>`, and `<MQTT_BROKER_HOST>`.

---

## 1. Prerequisites on HAOS (Raspberry Pi 5)

1. Install and start the **Mosquitto broker** App in **Settings > Apps**.
2. Enable the built-in **MQTT** integration in **Settings > Devices & services**.
3. Install the **Samba Share** App if you plan to copy local builds into `/addons` during development.

---

## 2. Local `/addons/sc_telemetry` Deployment via Samba

1. Open File Explorer on Windows and navigate to `\\<HA_HOST>\addons\`.
2. Copy the `ha-app/sc_telemetry/` folder from this repository to `\\<HA_HOST>\addons\sc_telemetry\`:

   ```text
   /addons/sc_telemetry/
   ├── config.yaml
   ├── build.yaml
   ├── Dockerfile
   ├── requirements.txt
   ├── DOCS.md
   ├── README.md
   ├── icon.png
   ├── logo.png
   ├── app/
   └── rootfs/
   ```

**NOTE:** Because `image:` is omitted in `config.yaml`, Home Assistant Supervisor builds the image locally on your Pi 5 from `Dockerfile` using `build.yaml` (`ghcr.io/home-assistant/aarch64-base-python:3.12-alpine3.20`).

3. In Home Assistant, open **Settings > Apps > Install app**.
4. Open the top-right three-dot menu and select **Check for updates**.
5. Scroll to **Local Apps**, select **Star Citizen 2 MQTT**, and click **Install**.

---

## 3. Configure the App and Supervisor MQTT Auto-Discovery

The manifest (`config.yaml`) declares `services: ["mqtt:need"]`. At startup, the S6-Overlay entrypoint queries `bashio::services mqtt` to auto-discover **Mosquitto broker** credentials.

1. Open **Settings > Apps > Star Citizen 2 MQTT > Configuration**.
2. Set `ws_token` to the 256-bit **Bearer Token** generated in **Windows Telemetry Bridge** (or another 256-bit secret).
3. Keep `ws_port` at `8765`.
4. *(Optional TLS)* Set `ws_ssl` to `true` and set `ws_certfile` and `ws_keyfile` inside `/ssl` to require `wss://` encryption over the LAN.
5. Leave `mqtt_host` empty on HAOS to use Supervisor auto-discovery, or enter manual **MQTT Broker** settings (`<MQTT_BROKER_HOST>`, port, username, password, `mqtt_ssl`) if using an external broker.
6. Click **Save**, open the **Info** tab, enable **Start on boot**, **Watchdog**, and **Show in sidebar**, and click **Start**.

---

## 4. Verify via the Ingress Web UI and Mock Simulator

1. Click **SC2M** in the Home Assistant sidebar (or click **Open Web UI** on the **Info** tab).
2. Inspect the status tiles (**MQTT Broker**, **PC Bridge**, **Game Link**, and **Patch Mode**).
3. *(Optional)* Click **Start Mock Simulator** in the Ingress UI to publish synthetic frames without connecting a Windows PC.
4. Open **Settings > Devices & services > MQTT** and verify both devices appear: **Star Citizen Active Ship** and **Star Citizen Pilot**.

---

## 5. Switching Back to the GitHub App Store Repository

1. Stop and uninstall the local `/addons/sc_telemetry` App, then remove `\\<HA_HOST>\addons\sc_telemetry\`.
2. Add `https://github.com/PupFidget/Star-Citizen-2-MQTT` under **Settings > Apps > Install app > Repositories > Add**.
3. Refresh the App Store and install **Star Citizen 2 MQTT** from the **Star Citizen 2 MQTT** repository section.

---

## 6. Installing the Lovelace Dashboards

Two `sections` dashboards are provided in `dashboards/`:

| File | Stack | Dependencies |
| --- | --- | --- |
| [sc_telemetry_dashboard.yaml](../dashboards/sc_telemetry_dashboard.yaml) | **Material Home Assistant (Free tier)** + native `sections` cards | Material Home Assistant + `beecho01/material-symbols` |
| [sc_telemetry_dashboard_native.yaml](../dashboards/sc_telemetry_dashboard_native.yaml) | **Pure-Native Home Assistant** (`heading`, `tile`, `shortcut`, `gauge`, `history-graph`) | None (`mdi:` icons only) |

1. Open **Settings > Dashboards > Add Dashboard**, enter title `Star Citizen 2 MQTT`, set **URL** to `star-citizen`, and click **Create**.
2. Open the dashboard, enter edit mode (pencil icon), open the top-right three-dot menu, and select **Raw configuration editor**.
3. Paste the contents of [sc_telemetry_dashboard.yaml](../dashboards/sc_telemetry_dashboard.yaml) (after installing HACS Material cards and reloading browser cache) or [sc_telemetry_dashboard_native.yaml](../dashboards/sc_telemetry_dashboard_native.yaml).
4. Click **Save**.

**NOTE:** Both dashboards expect the `star-citizen` URL path for view-switching shortcuts (`/star-citizen/flight-ship`, `/star-citizen/pilot-vitals`, and `/star-citizen/controls-diagnostics`).
