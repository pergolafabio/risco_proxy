# Risco Cloud Proxy Add-on

Standalone, lightweight TCP proxy between your **Risco alarm panel**, **Risco Cloud**, and **Home Assistant**.

## Key Benefits

- **Zero Wait on Home Assistant Restarts**: Because this proxy runs as a separate Home Assistant Add-on container, restarting Home Assistant Core **does not drop** the panel-to-cloud TCP connection. Home Assistant reconnects locally in under a second.
- **Full Risco Cloud & CS Software Support**: Every byte between your panel and `www.riscocloud.com:33000` is forwarded untouched—so the iRisco mobile app and **Risco Configuration Software (CS) over Cloud** continue to work normally.
- **Clean, Privacy-Safe Logging**: Structured directional logs (`[Panel => Proxy]`, `[HA => Panel]`, `[Cloud => Panel]`) automatically mask sensitive fields (`RMT=******`, `RID=****`).
