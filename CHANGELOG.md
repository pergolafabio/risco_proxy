# Changelog

All notable changes to **Risco Cloud Proxy** (both the Home Assistant Integration and the Standalone Add-on) are documented in this file.

## [v0.3.1] (2026-12-18)

### Improved
- **Consistent Device & Entity ID Naming (`entity.py`, `alarm_control_panel.py`, `binary_sensor.py`, `switch.py`, `sensor.py`, `__init__.py`)**:
  - When a custom **Name** (e.g. `Risco Alarm`) is set during setup or via **⋮ → Reconfigure**, it now prefixes **all** partition, zone, and system devices and automatically updates all `entity_id`s to match (for example: `alarm_control_panel.risco_alarm`, `binary_sensor.risco_alarm_boven`, `binary_sensor.risco_alarm_boven_alarmed`, `binary_sensor.risco_alarm_boven_armed`, `switch.risco_alarm_boven_bypassed`).

---

## [v0.3.0] — Add-on v1.1.0 (2026-12-18)

### Added & Hardened
- **Live Panel-Wait Status Heartbeat (`proxy_addon.py`)**: Logs periodic status updates every 30s while waiting for an incoming panel connection so the Add-on Log tab always shows live progress.
- **Self-Healing Application Inactivity Watchdog (`idle_timeout: 180`s)**: Automatically resets silently stalled panel or Risco Cloud sockets if 0 bytes arrive for 3 minutes, preventing overnight cloud socket hangs.
- **Internet / Cloud-Outage Local Resilience (`proxy_addon.py` & `proxy.py`)**: If Risco Cloud or DNS is unreachable during an ISP outage, keeps the panel session alive in local-only mode so Home Assistant continues monitoring and controlling the alarm on the LAN.
- **Cloud/CS Command-ID Isolation (`proxy_addon.py`)**: Tracks Home Assistant's pending command IDs (`1..49`) so concurrent iRisco Cloud or Configuration Software (CS) sessions do not collide with `pyrisco` slots while keeping all real-time `>=50` zone/partition push updates flowing to Home Assistant.
- **Local PIN Re-Authentication & `⋮ → Reconfigure` (`config_flow.py`, `__init__.py`)**:
  - If an entry added while offline has an invalid PIN once the Add-on/panel connects, Home Assistant now raises `ConfigEntryAuthFailed` and offers a 1-click **Reauthenticate** prompt to fix the PIN.
  - Added full **`⋮ → Reconfigure`** UI support across all entry modes (`with Add-on`, `without Add-on`, `Local only`, and `Risco Cloud`) to update Name, Host, Ports, or PIN anytime without deleting entities or automations.
  - Automatically backfills `unique_id` once an offline-added entry connects for the first time, and validates loaded state in `risco_proxy.set_time`.

---

## [v0.2.8] — Add-on v1.0.6 (2026-12-18)

### Improved
- **Live Port-Retry Logging (`proxy_addon.py`)**: Emit a timestamped log line on each 5-second retry while waiting for port `33000` or `1000` to be released.

---

## [v0.2.7] (2026-12-18)

### Added & Improved
- **Offline Add-on Setup Support (`config_flow.py`, `__init__.py`)**: **Built-in Proxy Server (with Add-on)** can now be added even while the Add-on is stopped or offline. Home Assistant creates the entry immediately, shows *"Waiting for Risco panel / Proxy Add-on at 127.0.0.1:1000"*, and automatically connects in the background as soon as the Add-on comes online (while still validating the PIN immediately when the Add-on and panel are already online).
- **Optional Custom Name Field (`config_flow.py`, `binary_sensor.py`, `translations/en.json`)**: Added an optional **Name** field to the `Built-in Proxy Server (with Add-on)`, `Built-in Proxy Server (without Add-on)`, and `Local only` setup forms to customize the integration entry title and main system device name (falling back to the panel's own ID / `SYSLBL` if left blank).

---

## [v0.2.6] — Add-on v1.0.5 (2026-12-17)

### Fixed & Hardened
- **Bridge Disconnect Isolation (`proxy_addon.py` & `proxy.py`)**: Wrapped `bridge.write()` / `bridge.drain()` in `OSError` handling inside the `panel → cloud` forwarding loop so a Home Assistant restart or bridge disconnect can never interrupt the active `panel ↔ cloud` TCP session.
- **Stale Panel Session Cleanup (`proxy_addon.py`)**: Only close the active Home Assistant bridge socket when the currently active panel session closes (preventing late cleanup of a replaced half-open panel socket from dropping an active bridge).
- **Clean Task Cancellation (`proxy_addon.py` & `proxy.py`)**: Await cancelled pipe tasks via `asyncio.gather(..., return_exceptions=True)` and guard `task.cancelled()` before reading `task.exception()`.
- **Built-in Proxy Port Cleanup (`custom_components/risco_proxy/__init__.py` & `proxy.py`)**:
  - Cleanly close the ephemeral bridge socket and raise a descriptive `ConfigEntryNotReady` message if port `33000` is already in use.
  - Ensure `proxy_server.stop()` is called on `async_remove_entry` and Home Assistant shutdown even if the config entry was still waiting in `ConfigEntryNotReady`.
  - Replaced `(host: unknown)` in warning logs with the actual `<listen_host>:<listen_port>` label.
- **Entity Unload Cleanup (`alarm_control_panel.py`)**: Unregister partition update callbacks via `async_on_remove`.
- **Home Assistant Compatibility (`config_flow.py` & `services.py`)**: Added automatic `probatio` / `voluptuous` compatibility fallback so the custom integration runs on both Home Assistant 2024/2025 and 2026+.
- **CI Builder Workflow (`build-addon.yaml`)**: Added `concurrency` group deduplication and opted into Node 24 actions runtime.
- **Changelogs**: Added root `CHANGELOG.md` and add-on `addons/risco_cloud_proxy/CHANGELOG.md` (rendered directly in the Home Assistant Add-on UI).

---

## [v0.2.5] — Add-on v1.0.4 (2026-12-17)

### Fixed
- **Graceful Port-In-Use Handling (`proxy_addon.py`)**: Catch `EADDRINUSE` (`[Errno 98] address in use`) when binding `panel_port` (`33000`) or `bridge_port` (`1000`), log a clear human-readable `[error]` message without crashing with a traceback, and automatically retry every 5 seconds until the conflicting add-on/service releases the port.

---

## [v0.2.4] — Add-on v1.0.3 (2026-12-17)

### Changed
- **Host Networking (`addons/risco_cloud_proxy/config.yaml`)**: Switched the add-on to `host_network: true` with `panel_port` (`33000`) and `bridge_port` (`1000`) options so stopped add-ons reserving port `33000` in Supervisor's Docker port table do not block binding, and logs display real LAN client IPs.

---

## [v0.2.3] (2026-12-17)

### Changed
- **4-Option Integration Setup Menu (`config_flow.py`, `translations/en.json`)**:
  - `Risco Cloud (recommended)`
  - `Local only`
  - `Built-in Proxy Server (with Add-on)` *(pre-filled with `127.0.0.1` and port `1000`)*
  - `Built-in Proxy Server (without Add-on)` *(standalone listener on `0.0.0.0:33000`)*
- Replaced all raw `[%key:...%]` placeholders in `translations/en.json` and `strings.json` with clean English strings.

---

## [v0.2.2] — Add-on v1.0.2 (2026-12-17)

### Added
- **Pre-built Multi-Arch Container Images (`ghcr.io`)**: Added `.github/workflows/build-addon.yaml` publishing pre-built `amd64`, `aarch64`, and `armv7` images to GitHub Container Registry (`ghcr.io/pergolafabio/{arch}-addon-risco_cloud_proxy`) so Home Assistant pulls the image in seconds instead of running `docker build` locally.
- **Direct Add-on Store Repository Support**: Added `repository.yaml` at the repository root so `https://github.com/pergolafabio/risco_proxy` can be added directly to the Home Assistant Add-on Store (in addition to manual `/addons/` installation).

---

## [v0.2.1] — Add-on v1.0.1 (2026-12-17)

### Fixed
- Added `addons/risco_cloud_proxy/build.yaml` and default `BUILD_FROM` in `Dockerfile` for local Supervisor builds.

---

## [v0.2.0] — Add-on v1.0.0 (2026-12-17)

### Added
- **Standalone Risco Cloud Proxy Add-on (`addons/risco_cloud_proxy/`)**:
  - Runs independently of Home Assistant Core so restarting Home Assistant has **0-second wait** (the `panel ↔ Risco Cloud` connection stays alive).
  - Structured directional logging (`[Panel => Proxy]`, `[HA => Panel]`, `[Cloud => Panel]`) with automatic redaction of PINs (`RMT=******`), Panel IDs (`RID=****`), and credentials.
  - DLE-aware (`0x10`) frame extraction and passive CRC validation.
- **Custom Integration Domain Rename (`risco_proxy`)**: Renamed `custom_components/risco` to `custom_components/risco_proxy` so it never conflicts with or overrides Home Assistant's official core `risco` integration.

---

## [v0.1.0 – v0.1.8] (2026-12-16)

- Initial `RiscoProxyServer` implementation bridging single-socket Risco panels to `www.riscocloud.com:33000` (including Risco Configuration Software over Cloud) and `pyrisco` (`RiscoLocal`).
- Added HACS metadata (`hacs.json`), branding icon, English translations, persistent proxy listener across `ConfigEntryNotReady` retries, and `0x02 0x13` Risco Cloud frame filtering.
