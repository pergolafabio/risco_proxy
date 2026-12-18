# Changelog

## 1.0.6

- **Live Port-Retry Logging**: Log a fresh timestamped retry line every 5 seconds while waiting for an occupied port (`33000` or `1000`) to become free, so progress is clearly visible in the Add-on Log tab.

## 1.0.5

- **Bridge Disconnect Isolation**: Isolated Home Assistant local bridge socket writes so a Home Assistant restart or local socket reset can never interrupt the active `Panel ↔ Risco Cloud` TCP connection.
- **Session Cleanup Hardening**: Only close the active local bridge socket when the currently active panel session disconnects, and await cancelled background tasks cleanly.
- **Changelog Support**: Added add-on `CHANGELOG.md` for the Home Assistant Add-on UI.

## 1.0.4

- **Graceful Port-In-Use Recovery**: Catch `EADDRINUSE` (`[Errno 98] address in use`) when port `33000` or `1000` is occupied by another running add-on/service, log a clear error message without a Python traceback, and automatically retry every 5 seconds until the port becomes free.

## 1.0.3

- **Host Networking (`host_network: true`)**: Avoid Supervisor port-reservation conflicts with stopped add-ons (such as `risco-mqtt-local`) so you can stop one add-on and start the other without editing network configs. Added `panel_port` (`33000`) and `bridge_port` (`1000`) configuration options.

## 1.0.2

- **Pre-built Multi-Architecture Images on `ghcr.io`**: Published pre-built images for `amd64`, `aarch64`, and `armv7` via GitHub Actions so Home Assistant pulls the image in seconds without building locally.

## 1.0.1

- Added `build.yaml` and default `BUILD_FROM` for Home Assistant Supervisor local Docker builds.

## 1.0.0

- Initial standalone **Risco Cloud Proxy** add-on release:
  - Persistent transparent TCP tunnel (`Panel ↔ 33000 ↔ www.riscocloud.com:33000`) supporting Risco Cloud, iRisco app, and Risco Configuration Software (CS) over Cloud.
  - Local Home Assistant bridge (`1000/tcp`) for instant 0-second Home Assistant restarts.
  - DLE-aware (`0x10`) frame extraction, passive CRC filtering, and directional logs with automatic masking of PINs (`RMT=******`) and Panel IDs (`RID=****`).
