# Home Assistant OS (Raspberry Pi 5) Deployment Guide

This guide covers deploying the **Star Citizen Telemetry** Home Assistant App on a Raspberry Pi 5 (`aarch64`) running Home Assistant OS (HAOS), connecting it to Mosquitto via Supervisor auto-discovery, using the Ingress UI, and importing the Lovelace dashboards.

> **Terminology & Security Note:** Home Assistant refers to Supervisor-managed containers as **Apps** (formerly "add-ons"). All hostnames, IP addresses, and tokens below use placeholders (`<HA_PI_HOST>`, `<BEARER_TOKEN>`, `<MQTT_BROKER_HOST>`) — never hardcode real credentials or LAN IPs.

---

## 1. Prerequisites on HAOS (Raspberry Pi 5)

1. **Mosquitto Broker App** installed and running in **Settings → Apps** (with the core **MQTT** integration configured under **Settings → Devices & Services**).
2. **Samba Share App** (or SSH/Terminal App) enabled on HAOS so you can copy files to the Supervisor `/addons` directory during local development.

---

## 2. Local `/addons/sc_telemetry` Deployment via Samba

1. On your Windows PC, open File Explorer and navigate to `\\<HA_PI_HOST>\addons\`.
2. Copy the `ha-app/sc_telemetry/` folder from this repository to `\\<HA_PI_HOST>\addons\sc_telemetry\` so the layout on the Pi 5 is:

   ```text
   /addons/sc_telemetry/
   ├── config.yaml
   ├── build.yaml
   ├── Dockerfile
   ├── requirements.txt
   ├── README.md
   ├── app/
   └── rootfs/
   ```

   > **Why `image:` is omitted in `config.yaml`:** When `image:` is absent, Home Assistant Supervisor builds the container image locally on the Raspberry Pi 5 from `/addons/sc_telemetry/Dockerfile` using `build.yaml`'s `aarch64` base image (`ghcr.io/home-assistant/aarch64-base-python:3.12-alpine3.20`).

3. In Home Assistant, go to **Settings → Apps → App Store**.
4. Open the top-right overflow menu (**⋮**) and click **Check for updates** (or **Reload**).
5. Scroll to **Local Apps**, select **Star Citizen Telemetry**, and click **Install**.
   - The first install builds the lightweight Python 3.12 Alpine image locally on the Pi 5 (usually 1–2 minutes).

---

## 3. Configure the App & Supervisor MQTT Auto-Discovery

The App manifest (`config.yaml`) declares `services: ["mqtt:need"]`. At startup, the S6-Overlay service script automatically queries the Supervisor Services API (`bashio::services mqtt`) to obtain Mosquitto host, port, username, password, and TLS settings.

1. Open **Settings → Apps → Star Citizen Telemetry → Configuration**.
2. Set **`ws_token`** to your generated `<BEARER_TOKEN>` (must match `--ws-token` on your Windows PC).
3. Leave `mqtt_host` blank to use Supervisor auto-discovery from the Mosquitto Broker App.
   - *(Optional Manual Override)* If your MQTT broker runs externally or outside Supervisor, fill in `mqtt_host` (`<MQTT_BROKER_HOST>`), `mqtt_port`, `mqtt_username`, `mqtt_password`, and `mqtt_ssl`.
4. Confirm **`ws_port`** is `8765` (mapped on the host so `pc-bridge` on your gaming PC can connect to `ws://<HA_PI_HOST>:8765/ws`).
5. Click **Save**, then start the App under **Info → Start** (and enable **Start on boot**, **Watchdog**, and **Show in sidebar** if desired).

---

## 4. Verify via the Ingress Web UI & Local Mock Simulator

1. Click **SC Telemetry** in the Home Assistant sidebar (or **Open Web UI** on the App Info tab).
2. The Ingress Web UI uses relative `./` paths so it works cleanly behind `/api/hassio_ingress/<token>/`.
3. Verify the status badges:
   - **MQTT:** `Connected`
   - **PC Bridge:** `Connected` (once `pc-bridge` is running on Windows) or `Offline`
   - **Patch:** `4.x` (read-only) or `5.x` (bidirectional actions enabled)
4. **Testing without a PC connected:** Click **Start Mock Simulator** in the Ingress UI. The App's built-in mock simulator publishes full `Star Citizen Active Ship` and `Star Citizen Pilot` MQTT Discovery payloads and live synthetic frames directly to Mosquitto so you can test the dashboards immediately.
5. Check **Settings → Devices & Services → MQTT** to confirm both devices appear:
   - **Star Citizen Active Ship**
   - **Star Citizen Pilot**

---

## 5. Pivoting to a GitHub App Repository Later

When you are ready to distribute or update the App via a Git repository instead of copying files over Samba:

1. Push the `ha-app/` directory (which includes `ha-app/repository.yaml` at the repo root and `ha-app/sc_telemetry/` underneath) to your GitHub repository.
2. Update `ha-app/repository.yaml` with your repository URL and maintainer details.
3. *(Optional prebuilt images)* If you configure GitHub Actions to publish multi-arch images (`amd64` and `aarch64`) to GHCR, add `image: "ghcr.io/<OWNER>/sc_telemetry-{arch}"` to `ha-app/sc_telemetry/config.yaml`. Leave `image:` omitted if you want users' HAOS hosts to build from source.
4. Remove `/addons/sc_telemetry` if previously installed locally, then add your repository URL under **Settings → Apps → App Store → ⋮ → Repositories** and install **Star Citizen Telemetry**.

---

## 6. Installing the Lovelace Dashboards

Two ready-to-paste `sections` dashboards are provided in `dashboards/`:

| File | Stack | Dependencies |
|---|---|---|
| `dashboards/sc_telemetry_dashboard.yaml` | **Material Home Assistant (Free tier)** + native `sections` cards + Material Symbols | Material Home Assistant + `beecho01/material-symbols` |
| `dashboards/sc_telemetry_dashboard_native.yaml` | **Pure-Native Home Assistant** (`heading`, `tile`, `shortcut`, `gauge`, `history-graph`) | None (`mdi:` icons only) |

### Option A: Primary Dashboard (Material Home Assistant Free Tier)

1. In Home Assistant **HACS** (or **Settings → Marketplace** on HA 2026.11+), install:
   - **Material Home Assistant** (Free tier — provides `custom:material-button-card`, `custom:material-control-card`, and `custom:material-menu-card`; no paid Pro/Ultimate tier is required).
   - **Material Symbols** (`beecho01/material-symbols`, providing `m3r:` and `m3rf:` icons).
2. Reload your browser cache (`Ctrl+Shift+R`).
3. Go to **Settings → Dashboards → Add Dashboard** (title `Star Citizen`, URL path `star-citizen`).
   > **Note:** Both dashboard YAML files route view-switching cards to `/star-citizen/flight-ship`, `/star-citizen/pilot-vitals`, and `/star-citizen/controls-diagnostics`. Use `star-citizen` as the URL path (or update the `/star-citizen/` prefix in `navigation_path` if you choose a different dashboard URL path).
4. Open the new dashboard, click the pencil icon (**Edit Dashboard**) → **⋮** → **Raw configuration editor**.
5. Paste the full contents of `dashboards/sc_telemetry_dashboard.yaml` and click **Save**.

### Option B: Pure-Native Fallback Dashboard (Zero HACS Dependencies)

1. Go to **Settings → Dashboards → Add Dashboard** (title `Star Citizen`, URL path `star-citizen`).
2. Open **Edit Dashboard → ⋮ → Raw configuration editor**.
3. Paste the full contents of `dashboards/sc_telemetry_dashboard_native.yaml` and click **Save**.
