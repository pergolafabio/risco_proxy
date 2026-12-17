# Risco Cloud Proxy

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)

Transparent TCP proxy between a **Risco alarm panel**, **Risco Cloud**, and **Home Assistant**—keeping **Risco Cloud**, the **iRisco mobile app**, **Risco Configuration Software (CS) over Cloud**, and **instant local Home Assistant control** working simultaneously on single-socket Risco IP modules.

---

## Why Risco Cloud Proxy?

Single-socket Risco IP modules (such as LightSYS / Agility / ProSYS single-socket IP communicators) only allow **one active TCP connection** at a time:
- If Home Assistant connects directly to the panel locally, Risco Cloud is disconnected.
- Protocol-level MITM bridges can interfere with **Risco Configuration Software (CS) over Cloud** remote programming sessions.

**Risco Cloud Proxy** runs a **raw byte-level TCP tunnel** (`Panel ↔ Proxy:33000 ↔ www.riscocloud.com:33000`) while exposing a filtered local Risco protocol bridge (`1000/tcp`) for Home Assistant (`pyrisco`).

---

## Choose Your Setup

| Setup | Best For | Home Assistant Restart Delay |
| --- | --- | --- |
| **Option 1: Standalone Add-on + Local Integration (Recommended)** | **Home Assistant OS / Supervised** (pre-built multi-arch image on `ghcr.io` — installs in seconds) | **0 seconds** (Add-on container stays running when HA restarts, so the panel never disconnects) |
| **Option 2: Built-in HACS Custom Integration Proxy** | **Home Assistant Container / Core** (no Add-on Store) | **Up to ~2 minutes** (Proxy restarts with HA, so the panel waits for its watchdog timer to reconnect) |

---

## Option 1 (Recommended): Standalone Add-on — Zero Restart Delay

Running the proxy as an **Add-on** keeps the `Panel ↔ Risco Cloud` TCP connection alive independently of Home Assistant Core restarts. Container images for `amd64`, `aarch64`, and `armv7` are **pre-built on GitHub Actions (`ghcr.io`)**, so Home Assistant downloads the ready-made image in seconds instead of building locally.

### Step 1: Add & Install the Add-on (Store Repository or Local Copy)

**Method 1A — Direct Add-on Store Repository (Easiest, Automatic Updates):**
1. In Home Assistant, go to **Settings → Add-ons (Apps) → Add-on Store**.
2. Click **⋮ (top right) → Repositories** and add:
   ```text
   https://github.com/pergolafabio/risco_proxy
   ```
3. Find **Risco Cloud Proxy** in the Add-on Store and click **Install** *(pulls the pre-built `ghcr.io` image in seconds)*.

**Method 1B — Manual Local Add-on Copy:**
1. Copy the [`addons/risco_cloud_proxy`](./addons/risco_cloud_proxy) folder into `/addons/risco_cloud_proxy` on Home Assistant (via Samba `\\<HA_IP>\addons\risco_cloud_proxy`, SSH/SCP, or Studio Code Server):
   ```text
   /addons/risco_cloud_proxy/
   ├── build.yaml
   ├── config.yaml
   ├── Dockerfile
   ├── proxy_addon.py
   ├── icon.png
   ├── logo.png
   ├── DOCS.md
   ├── README.md
   └── translations/
       └── en.yaml
   ```
2. Go to **Settings → Add-ons (Apps) → Add-on Store → ⋮ (top right) → Check for updates**, then click **Risco Cloud Proxy** under **Local add-ons** → **Install** *(also pulls the pre-built `ghcr.io` image directly without building locally)*.

### Step 2: Start the Add-on

1. *(Important)* If you previously configured a **`Risco Proxy (33000)`** entry inside the custom integration, delete or disable that integration entry first so port `33000` is free.
2. Enable **Start on boot** and **Watchdog**, then click **Start**.
3. Open the add-on **Log** tab—within ~2 minutes (once your panel is pointed to `<HA_IP>:33000`, see [Connecting Your Risco Panel](#connecting-your-risco-panel-to-the-proxy)), you will see the panel and Risco Cloud connect.

### Step 3: Connect Home Assistant Directly (Local Mode)

1. Go to **Settings → Devices & Services → Add Integration** and select either:
   - **Risco** *(the official built-in Home Assistant core integration — recommended when using the Local Add-on)*, or
   - **Risco Cloud Proxy** *(this HACS custom integration, domain `risco_proxy` — safe to install alongside the core integration without conflict)*.
2. Choose **Local Risco Panel**.
3. Enter:
   - **Host**: `127.0.0.1`
   - **Port**: `1000` *(why `1000`? Port `33000` is already bound for the incoming alarm panel connection, while `1000` is the add-on's local bridge port for Home Assistant—matching Risco's standard local port and the pre-filled default in Home Assistant's dialog. You can change this port anytime in the add-on's Network configuration.)*
   - **PIN**: Your Risco panel user PIN
4. Submit—Home Assistant connects **immediately**, and future Home Assistant restarts reconnect in under a second without waiting for the panel.

### Example Add-on Logs (Sensitive Data Automatically Masked)

PINs (`RMT=******`), Panel IDs (`RID=****`), and credentials are automatically redacted in all log levels (`info` and `debug`):

```text
12/17/2026, 12:30:00 PM [info] [Proxy] Starting Risco Cloud Proxy Add-on v1.0.0 (log_level=info)
12/17/2026, 12:30:00 PM [info] [Proxy] Panel listener ready on 0.0.0.0:33000 => www.riscocloud.com:33000
12/17/2026, 12:30:00 PM [info] [Proxy] Local Home Assistant bridge ready on 0.0.0.0:1000
12/17/2026, 12:30:00 PM [info] [Proxy] Waiting for incoming Risco panel connection (can take up to 2 minutes)...
12/17/2026, 12:31:04 PM [info] [Panel => Proxy] Risco panel connected from 192.168.0.1:3021
12/17/2026, 12:31:04 PM [info] [Proxy => Cloud] Connected to Risco Cloud (www.riscocloud.com:33000)
12/17/2026, 12:31:05 PM [info] [Panel <=> Cloud] Risco Cloud link active and exchanging cloud frames
12/17/2026, 12:31:15 PM [info] [HA => Proxy] Home Assistant connected to local bridge from 172.30.32.1:48210
12/17/2026, 12:31:15 PM [info] [HA => Panel] Handshake started (RID requested)
12/17/2026, 12:31:15 PM [info] [Panel => HA] Panel ID received (RID=****) — encryption cipher initialized
12/17/2026, 12:31:15 PM [info] [HA => Panel] Requesting local session mode (LCL)
12/17/2026, 12:31:15 PM [info] [HA => Panel] Sending panel authentication (RMT=******)
12/17/2026, 12:31:15 PM [info] [Panel => HA] Authentication accepted — encrypted local session established
12/17/2026, 12:31:16 PM [info] [HA <=> Panel] Retrieving zones configuration
12/17/2026, 12:31:18 PM [info] [HA <=> Panel] Retrieving partitions configuration
12/17/2026, 12:31:19 PM [info] [HA <=> Panel] Panel initialization completed — Home Assistant communications are ready
12/17/2026, 12:35:10 PM [info] [HA => Panel] Command[26]: DISARM=1
12/17/2026, 12:35:11 PM [info] [Panel => HA] Partition status update [89]: PSTT1=--------R-E-----
```

---

## Option 2: Built-in HACS Custom Integration Proxy (No Add-on Required)

If you run **Home Assistant Container / Core** (without the Home Assistant Add-on Store), you can install this repository via **HACS** as **`risco_proxy`** (which uses its own domain so it **does not conflict with or override** the official Home Assistant `risco` core integration):

1. Open **HACS** → **Integrations** → **⋮ (top right)** → **Custom repositories**.
2. Add `https://github.com/pergolafabio/risco_proxy` with category **Integration**.
3. Install **Risco Cloud Proxy** and **restart Home Assistant**.
4. Go to **Settings → Devices & Services → Add Integration → Risco Cloud Proxy** → choose **Risco Cloud Proxy**:
   - **Listen Host**: `0.0.0.0` (default)
   - **Listen Port**: `33000` (default)
   - **Cloud Host**: `www.riscocloud.com` (default)
   - **Cloud Port**: `33000` (default)
   - **PIN**: Your Risco panel PIN

> **Note:** In Option 2, restarting Home Assistant also restarts the built-in proxy listener, so it can take up to **2 minutes** after an HA restart for the panel to reconnect (*"Waiting for Risco panel to connect on port 33000 (this can take up to 2 minutes)"*). To eliminate this restart delay on HAOS/Supervised, use **Option 1 (Local Add-on)** instead.

---

## Connecting Your Risco Panel to the Proxy

### Method A: Panel IP Communicator / Cloud Settings

In your Risco panel's IP communicator / Cloud settings (via the **Installer Menu** on the keypad or **Risco Configuration Software**):

1. Keep **Risco Cloud** enabled.
2. Change the **Cloud Server IP / Host** from `www.riscocloud.com` to your **Home Assistant IP address** (for example, `192.168.0.17`).
3. Set the **Cloud Port** to **`33000`**.
4. Save/exit programming so the IP module reconnects (takes up to ~2 minutes).

### Method B: Router NAT / `iptables` Redirect (No Panel Changes)

If you prefer not to change the Cloud IP on the panel itself, redirect outbound TCP port `33000` traffic from the panel's IP to your Home Assistant IP on your router (e.g., OpenWrt / Asuswrt-Merlin / EdgeOS / pfSense / UniFi):

```sh
# Example (iptables): redirect panel's outbound port 33000 to Home Assistant (192.168.0.17:33000)
iptables -t nat -A PREROUTING -s <PANEL_IP> -p tcp --dport 33000 -j DNAT --to-destination 192.168.0.17:33000
iptables -t nat -A POSTROUTING -d 192.168.0.17 -p tcp --dport 33000 -j MASQUERADE
```

> **Important:** Always scope the `DNAT` rule with `-s <PANEL_IP>` so Home Assistant's own outbound connection to `www.riscocloud.com:33000` is not redirected back to itself.
