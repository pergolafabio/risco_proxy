# Risco Cloud Proxy

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

Home Assistant custom component based on the official `risco` integration (`pyrisco`), adding **Cloud Proxy Mode** for Risco alarm panels connected to Risco Cloud.

## Why Cloud Proxy Mode?

Older Risco panels / single-socket IP modules only support **one active TCP connection** at a time. If Home Assistant connects locally, the panel cannot stay connected to Risco Cloud (and vice versa).

**Risco Cloud Proxy** solves this by running a transparent, byte-level TCP proxy inside Home Assistant:

- **Panel → Home Assistant (`0.0.0.0:33000`) → Risco Cloud (`www.riscocloud.com:33000`)**: Every byte is forwarded untouched, so Risco Cloud, the mobile app, and **Risco Configuration Software (CS) over Cloud** continue to work normally.
- **Local Bridge (`127.0.0.1:<bridge_port>`)**: Home Assistant's `RiscoLocal` client shares the same panel connection for instant local status updates and control.
- **Auto-reconnect**: If the panel goes offline and comes back online, the proxy listener stays active and automatically accepts the new connection.

## Installation (HACS)

1. Open **HACS** in Home Assistant.
2. Go to **Integrations** → **⋮ (top right)** → **Custom repositories**.
3. Add `https://github.com/pergolafabio/risco_proxy` with category **Integration**.
4. Search for **Risco Cloud Proxy**, install it, and **restart Home Assistant**.

## Configuration

1. Go to **Settings → Devices & Services → Add Integration → Risco**.
2. Choose **Cloud Proxy** (`proxy`).
3. Configure:
   - **Listen Host**: `0.0.0.0` (default)
   - **Listen Port**: `33000` (default)
   - **Cloud Host**: `www.riscocloud.com` (default)
   - **Cloud Port**: `33000` (default)
   - **Panel PIN / Access Code**: Your Risco panel code
4. In your Risco panel's IP communicator settings, point the Cloud IP/Host to your **Home Assistant IP** and port **`33000`**.

> **Note:** After configuring or restarting, it can take up to **2 minutes** for the panel to establish its connection to the proxy. During this time, Home Assistant will show *"Waiting for Risco panel to connect on port 33000 (this can take up to 2 minutes)"* and automatically retry until the panel connects.
