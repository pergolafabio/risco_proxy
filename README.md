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
4. Point your Risco panel to the proxy (see below).

## Connecting Your Risco Panel to the Proxy

In your Risco panel's IP communicator / Cloud settings (via the **Installer Menu** on the keypad or **Risco Configuration Software**):

1. Keep **Risco Cloud** enabled.
2. Change the **Cloud Server IP / Host** from `www.riscocloud.com` to your **Home Assistant IP address** (for example, `192.168.0.17`).
3. Set the **Cloud Port** to **`33000`** (or the **Listen Port** you configured in Home Assistant).
4. Save/exit programming so the IP module reconnects.

> **Note:** After configuring or restarting, it can take up to **2 minutes** for the panel to establish its connection to the proxy. During this time, Home Assistant will show *"Waiting for Risco panel to connect on port 33000 (this can take up to 2 minutes)"* and automatically retry until the panel connects.

### Alternative: Router NAT / `iptables` Redirect (No Panel Changes)

If you don't want to (or can't) change the Cloud IP on the panel itself, you can redirect outbound TCP port `33000` traffic from the panel's IP to your Home Assistant IP on your router (e.g., OpenWrt / Asuswrt-Merlin / EdgeOS / pfSense):

```sh
# Example (iptables): redirect panel's outbound port 33000 to Home Assistant (192.168.0.17:33000)
iptables -t nat -A PREROUTING -s <PANEL_IP> -p tcp --dport 33000 -j DNAT --to-destination 192.168.0.17:33000
iptables -t nat -A POSTROUTING -d 192.168.0.17 -p tcp --dport 33000 -j MASQUERADE
```

> **Important:** Make sure Home Assistant's own outbound connection to `www.riscocloud.com:33000` is **not** matched by the `DNAT` rule (by scoping `-s <PANEL_IP>`), otherwise it will loop back to itself.
