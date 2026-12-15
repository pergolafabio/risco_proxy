# Risco Cloud Proxy

Home Assistant custom component based on the official `risco` integration (`pyrisco`), adding **Cloud Proxy Mode** for panels connected to Risco Cloud.

## Installation (HACS)

1. Add `https://github.com/pergolafabio/risco_proxy` as a custom repository in HACS (**Integration**).
2. Install **Risco Cloud Proxy** and restart Home Assistant.
3. Go to **Settings → Devices & Services → Add Integration → Risco**, and choose **Cloud Proxy**.
4. Point your Risco panel's IP communicator to your Home Assistant host and listening port (default `33000`).
