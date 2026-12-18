# Risco Cloud Proxy — Add-on Documentation

## How It Works

Single-socket Risco IP modules only allow **one active TCP connection** at a time. This add-on acts as an always-on TCP proxy:

1. **Panel Listener (`33000/tcp`)**: Your Risco panel connects to `<HOME_ASSISTANT_IP>:33000` instead of `www.riscocloud.com:33000` (either configured on the panel or redirected via router NAT).
2. **Upstream Risco Cloud (`www.riscocloud.com:33000`)**: All raw bytes between the panel and Risco Cloud are forwarded untouched, keeping Risco Cloud, push notifications, the iRisco app, and **Risco Configuration Software (CS) over Cloud** working.
3. **Local Home Assistant Bridge (`1000/tcp`)**: Home Assistant's **Risco** integration connects in **Local** mode to `127.0.0.1` port `1000`. Because the add-on keeps running when Home Assistant restarts, there is **no 2-minute panel reconnect wait** on HA restarts.

## Configuration Options

| Option | Default | Description |
| --- | --- | --- |
| `panel_port` | `33000` | Incoming TCP port where your Risco alarm panel connects. |
| `bridge_port` | `1000` | Local TCP bridge port for Home Assistant's Risco integration. |
| `cloud_host` | `www.riscocloud.com` | Upstream Risco Cloud server hostname. |
| `cloud_port` | `33000` | Upstream Risco Cloud TCP port. |
| `idle_timeout` | `180` | Self-healing inactivity timeout in seconds (resets stalled cloud/panel sockets if 0 bytes arrive for 3 minutes; `0` disables). |
| `log_level` | `info` | Log verbosity (`debug`, `info`, `warn`, `error`). Sensitive values (`RMT=******`, `RID=****`) are always masked. |

## Network Ports

| Port | Default Host Port | Purpose |
| --- | --- | --- |
| `33000/tcp` | `33000` | Incoming connection port for the Risco alarm panel. |
| `1000/tcp` | `1000` | Local bridge port for Home Assistant's Risco integration (**Local Risco Panel** mode). |

## Connecting Home Assistant

> **Important:** If you previously configured a **Risco Cloud Proxy (`33000`)** entry inside the custom integration, delete or disable that entry first so port `33000` is not already in use.

1. Start this add-on and check the **Log** tab until you see:
   `[Panel => Proxy] Risco panel connected from ...` (initial connection after starting the add-on can take up to 2 minutes).
2. Go to **Settings → Devices & Services → Add Integration** and choose **Risco** (official built-in Home Assistant core integration) or **Risco Cloud Proxy** (`risco_proxy` HACS custom integration).
3. Choose **Local Risco Panel**.
4. Enter:
   - **Host**: `127.0.0.1`
   - **Port**: `1000` *(the add-on's local bridge port for Home Assistant, separate from port `33000` where the physical panel connects in; `1000` matches Risco's standard local TCP port and Home Assistant's pre-filled default)*
   - **PIN**: Your Risco panel PIN
