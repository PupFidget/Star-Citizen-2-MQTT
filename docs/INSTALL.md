# Installation and Removal Guide

This guide explains how to install and remove **Home Assistant App** and **Windows Telemetry Bridge**.

---

## 1. Install the Home Assistant App

**NOTE:** Make sure the **Mosquitto broker** App is installed and running in Home Assistant first.

1. Open Home Assistant in your web browser.
2. Select **Settings** > **Apps** > **Add-on Store** (or **Apps** menu on newer HAOS releases).
3. Select the top-right three-dot menu and click **Repositories**.
4. Enter this repository URL and click **Add**, or copy `ha-app/sc_telemetry` into `/addons/sc_telemetry` over Samba.
5. Refresh the store list and open **Star Citizen Telemetry**.
6. Click **Install** and wait for the container image build to finish.
7. Open the **Configuration** tab of **Star Citizen Telemetry**.

**WARNING:** Never leave `ws_token` empty when your Home Assistant host is reachable on a local network.

8. Enter a strong random secret in `ws_token` (or generate one in **Windows Telemetry Bridge** later).
9. Leave `ws_port` at `8765`, or change it if port `8765` is already in use.
10. Set `ws_ssl` to `true` and set `ws_certfile` and `ws_keyfile` if you want `wss://` TLS encryption.
11. Click **Save**.
12. Open the **Info** tab and click **Start**.
13. Enable **Show in sidebar** if you want quick access to **SC Telemetry**.
14. Click **Open Web UI** to verify that the Ingress status page loads without errors.

---

## 2. Install the Windows 11 App

The `.msi` package installs **Windows Telemetry Bridge** and the bundled worker `sc-bridge-worker.exe`.
It installs per user under `%LocalAppData%\Programs\StarCitizenTelemetryBridge\` and needs no administrator prompt.

1. Open the GitHub Releases page for this project.
2. Download `StarCitizenTelemetryBridge-<version>-win-x64.msi` and `SHA256SUMS.txt`.
3. Open Windows PowerShell in your Downloads folder.
4. Run this command to verify the installer checksum:

```powershell
Get-FileHash .\StarCitizenTelemetryBridge-*-win-x64.msi -Algorithm SHA256
Get-Content .\SHA256SUMS.txt
```

**WARNING:** Stop and delete the `.msi` file if the two SHA-256 hashes do not match.

5. Compare the hash output from `Get-FileHash` with the hash inside `SHA256SUMS.txt`.
6. Double-click the `.msi` file to launch the installation wizard.

**NOTE:** Windows SmartScreen can show an unrecognized app warning if the `.msi` is unsigned. Click **More info** and then click **Run anyway** after verifying the SHA-256 hash.

7. Follow the wizard steps and accept the default per-user install folder.
8. Keep **Launch Star Citizen Telemetry Bridge** selected on the final screen and click **Finish**.
9. Verify that the **Star Citizen Telemetry Bridge** window opens and its icon appears in the Windows System Tray.

---

## 3. Uninstall Cleanly

### Remove Windows Telemetry Bridge

1. Right-click the **Star Citizen Telemetry Bridge** icon in the System Tray and click **Exit**.
2. Open Windows **Settings** > **Apps** > **Installed apps**.
3. Search for `Star Citizen Telemetry Bridge`.
4. Click the three-dot menu and select **Uninstall**.
5. Confirm removal when prompted.

**NOTE:** The uninstaller preserves your saved configuration folder and game flags so upgrades keep your **Bearer Token**.

6. Delete `%APPDATA%\StarCitizenTelemetryBridge\` in File Explorer if you want to erase local settings and tokens.
7. Remove `GRPC_CLIENT_SERVER_ENABLED` under Windows User Environment Variables if you want to disable game telemetry.

### Remove Home Assistant App

1. Open Home Assistant and go to **Settings** > **Apps** > **Star Citizen Telemetry**.
2. Click **Stop**.
3. Click **Uninstall**.
4. Open **Settings** > **Devices & services** > **MQTT** and delete **Star Citizen Active Ship** and **Star Citizen Pilot** if desired.
