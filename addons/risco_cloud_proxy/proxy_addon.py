"""Standalone Risco Cloud TCP Proxy Add-on for Home Assistant.

Maintains a persistent, transparent TCP tunnel between a Risco alarm panel and
Risco Cloud (preserving iRisco app and Risco Configuration Software over Cloud),
while exposing a local TCP bridge port so Home Assistant's Risco integration
can connect and restart instantly without waiting for the panel to reconnect.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import datetime
import errno
import json
import os
from pathlib import Path
import re
import signal
import socket
import time

VERSION = "1.1.0"
OPTIONS_PATH = Path("/data/options.json")

START = 0x02
END = 0x03
DLE = 0x10
ENCRYPTED_FLAG = 0x11
CLOUD_FLAG = 0x13

CRC_ARRAY_BASE64 = (
    "WzAsNDkzNDUsNDk1MzcsMzIwLDQ5OTIxLDk2MCw2NDAsNDk3MjksNTA2ODksMTcyOCwxOTIwLDUx"
    "MDA5LDEyODAsNTA2MjUsNTAzMDUsMTA4OCw1MjIyNSwzMjY0LDM0NTYsNTI1NDUsMzg0MCw1MzE4"
    "NSw1Mjg2NSwzNjQ4LDI1NjAsNTE5MDUsNTIwOTcsMjg4MCw1MTQ1NywyNDk2LDIxNzYsNTEyNjUs"
    "NTUyOTcsNjMzNiw2NTI4LDU1NjE3LDY5MTIsNTYyNTcsNTU5MzcsNjcyMCw3NjgwLDU3MDI1LDU3"
    "MjE3LDgwMDAsNTY1NzcsNzYxNiw3Mjk2LDU2Mzg1LDUxMjAsNTQ0NjUsNTQ2NTcsNTQ0MCw1NTA0"
    "MSw2MDgwLDU3NjAsNTQ4NDksNTM3NjEsNDgwMCw0OTkyLDU0MDgxLDQzNTIsNTM2OTcsNTMzNzcs"
    "NDE2MCw2MTQ0MSwxMjQ4MCwxMjY3Miw2MTc2MSwxMzA1Niw2MjQwMSw2MjA4MSwxMjg2NCwxMzgy"
    "NCw2MzE2OSw2MzM2MSwxNDE0NCw2MjcyMSwxMzc2MCwxMzQ0MCw2MjUyOSwxNTM2MCw2NDcwNSw2"
    "NDg5NywxNTY4MCw2NTI4MSwxNjMyMCwxNjAwMCw2NTA4OSw2NDAwMSwxNTA0MCwxNTIzMiw2NDMy"
    "MSwxNDU5Miw2MzkzNyw2MzYxNywxNDQwMCwxMDI0MCw1OTU4NSw1OTc3NywxMDU2MCw2MDE2MSwx"
    "MTIwMCwxMDg4MCw1OTk2OSw2MDkyOSwxMTk2OCwxMjE2MCw2MTI0OSwxMTUyMCw2MDg2NSw2MDU0"
    "NSwxMTMyOCw1ODM2OSw5NDA4LDk2MDAsNTg2ODksOTk4NCw1OTMyOSw1OTAwOSw5NzkyLDg3MDQs"
    "NTgwNDksNTgyNDEsOTAyNCw1NzYwMSw4NjQwLDgzMjAsNTc0MDksNDA5NjEsMjQ3NjgsMjQ5NjAs"
    "NDEyODEsMjUzNDQsNDE5MjEsNDE2MDEsMjUxNTIsMjYxMTIsNDI2ODksNDI4ODEsMjY0MzIsNDIy"
    "NDEsMjYwNDgsMjU3MjgsNDIwNDksMjc2NDgsNDQyMjUsNDQ0MTcsMjc5NjgsNDQ4MDEsMjg2MDgs"
    "MjgyODgsNDQ2MDksNDM1MjEsMjczMjgsMjc1MjAsNDM4NDEsMjY4ODAsNDM0NTcsNDMxMzcsMjY2"
    "ODgsMzA3MjAsNDcyOTcsNDc0ODksMzEwNDAsNDc4NzMsMzE2ODAsMzEzNjAsNDc2ODEsNDg2NDEs"
    "MzI0NDgsMzI2NDAsNDg5NjEsMzIwMDAsNDg1NzcsNDgyNTcsMzE4MDgsNDYwODEsMjk4ODgsMzAw"
    "ODAsNDY0MDEsMzA0NjQsNDcwNDEsNDY3MjEsMzAyNzIsMjkxODQsNDU3NjEsNDU5NTMsMjk1MDQs"
    "NDUzMTMsMjkxMjAsMjg4MDAsNDUxMjEsMjA0ODAsMzcwNTcsMzcyNDksMjA4MDAsMzc2MzMsMjE0"
    "NDAsMjExMjAsMzc0NDEsMzg0MDEsMjIyMDgsMjI0MDAsMzg3MjEsMjE3NjAsMzgzMzcsMzgwMTcs"
    "MjE1NjgsMzk5MzcsMjM3NDQsMjM5MzYsNDAyNTcsMjQzMjAsNDA4OTcsNDA1NzcsMjQxMjgsMjMw"
    "NDAsMzk2MTcsMzk4MDksMjMzNjAsMzkxNjksMjI5NzYsMjI2NTYsMzg5NzcsMzQ4MTcsMTg2MjQs"
    "MTg4MTYsMzUxMzcsMTkyMDAsMzU3NzcsMzU0NTcsMTkwMDgsMTk5NjgsMzY1NDUsMzY3MzcsMjAy"
    "ODgsMzYwOTcsMTk5MDQsMTk1ODQsMzU5MDUsMTc0MDgsMzM5ODUsMzQxNzcsMTc3MjgsMzQ1NjEs"
    "MTgzNjgsMTgwNDgsMzQzNjksMzMyODEsMTcwODgsMTcyODAsMzM2MDEsMTY2NDAsMzMyMTcsMzI4"
    "OTcsMTY0NDhd"
)

LEVEL_ORDER = {"debug": 10, "info": 20, "warn": 30, "warning": 30, "error": 40}

SENSITIVE_KEY_RE = re.compile(
    r"^(RMT|RID|.*(?:PIN|PASS|PSW|CODE|KEY|TEL|PHN|SMS|MAIL|USR|APN|CS).*)$",
    re.IGNORECASE,
)


class ProxyLogger:
    """Timestamped logger matching Risco add-on style with sensitive data masking."""

    def __init__(self, level: str = "info") -> None:
        self.threshold = LEVEL_ORDER.get(level.lower(), 20)

    def _emit(self, level: str, tag: str, message: str) -> None:
        if LEVEL_ORDER.get(level, 20) < self.threshold:
            return
        now = datetime.now()
        hour12 = now.hour % 12 or 12
        ampm = "AM" if now.hour < 12 else "PM"
        ts = (
            f"{now.month}/{now.day}/{now.year}, "
            f"{hour12}:{now.minute:02d}:{now.second:02d} {ampm}"
        )
        print(f"{ts} [{level}] [{tag}] {message}", flush=True)

    def debug(self, tag: str, message: str) -> None:
        self._emit("debug", tag, message)

    def info(self, tag: str, message: str) -> None:
        self._emit("info", tag, message)

    def warn(self, tag: str, message: str) -> None:
        self._emit("warn", tag, message)

    def error(self, tag: str, message: str) -> None:
        self._emit("error", tag, message)


def sanitize_command(command: str) -> str:
    """Mask PINs, panel IDs, passwords, phone numbers, and credentials."""
    if "=" not in command:
        return command
    key, _, value = command.partition("=")
    clean_key = key.strip()
    if clean_key.upper() == "RID":
        return f"{key}=****"
    if SENSITIVE_KEY_RE.match(clean_key):
        return f"{key}=******"
    return f"{key}={value}"


def is_sensitive_command(command: str) -> bool:
    """Return True if raw frame bytes must not be printed in debug logs."""
    if "=" not in command:
        return False
    key, _, _ = command.partition("=")
    return bool(SENSITIVE_KEY_RE.match(key.strip()))


class PassiveRiscoDecoder:
    """Read-only Risco local protocol decoder for frame validation and safe logging."""

    def __init__(self, encoding: str = "utf-8") -> None:
        self._encoding = encoding
        self._pseudo_buffer: bytearray | None = None
        self._crc_table = [
            int(x)
            for x in base64.b64decode(CRC_ARRAY_BASE64).decode("utf-8")[1:-1].split(",")
        ]

    @property
    def has_panel_id(self) -> bool:
        return self._pseudo_buffer is not None

    def set_panel_id(self, panel_id: int) -> None:
        buf = bytearray(255)
        if panel_id != 0:
            pid = panel_id
            taps = (2, 4, 16, 32768)
            for i in range(255):
                bit = 0
                for tap in taps:
                    if (pid & tap) > 0:
                        bit ^= 1
                pid = (pid << 1) | bit
                buf[i] = pid & 0xFF
        self._pseudo_buffer = buf

    def decode(self, frame: bytes) -> tuple[int | None, str, bool]:
        """Decode a complete 0x02..0x03 local frame -> (cmd_id, command_str, crc_ok)."""
        if len(frame) < 8 or frame[0] != START or frame[-1] != END:
            return None, "", False
        encrypted = frame[1] == ENCRYPTED_FLAG
        if encrypted and self._pseudo_buffer is None:
            return None, "", False

        initial = 2 if encrypted else 1
        escaped = (
            frame[initial:-1]
            .replace(b"\x10\x10", b"\x10")
            .replace(b"\x10\x02", b"\x02")
            .replace(b"\x10\x03", b"\x03")
        )
        if encrypted and self._pseudo_buffer is not None:
            limit = len(self._pseudo_buffer)
            if len(escaped) > limit:
                return None, "", False
            raw = bytes(b ^ self._pseudo_buffer[idx] for idx, b in enumerate(escaped))
        else:
            raw = escaped

        if b"\x17" not in raw:
            return None, "", False
        parts = raw.split(b"\x17")
        if len(parts) != 2:
            return None, "", False
        body, crc = parts
        valid = len(crc) == 4 and self._crc_of(body + b"\x17").encode("ascii") == crc
        if not valid:
            return None, "", False

        text = body.decode(self._encoding, errors="replace")
        if not text:
            return None, "", False
        if text[0] in ("N", "B"):
            return None, text, True
        if len(text) < 2 or not text[:2].isdigit():
            return None, "", False
        return int(text[:2]), text[2:], True

    def _crc_of(self, data: bytes) -> str:
        crc = 0xFFFF
        for b in data:
            crc = (crc >> 8) ^ self._crc_table[(crc & 0xFF) ^ b]
        return f"{crc:04X}"


def extract_dle_frames(buf: bytearray) -> list[bytes]:
    """Extract complete 0x02..0x03 frames while honoring 0x10 (DLE) byte escaping."""
    frames: list[bytes] = []
    while buf:
        # 1. Locate an unescaped START (0x02)
        i = 0
        n = len(buf)
        start_idx = -1
        while i < n:
            b = buf[i]
            if b == DLE:
                if i + 1 >= n:
                    if i > 0:
                        del buf[:i]
                    return frames
                i += 2
                continue
            if b == START:
                start_idx = i
                break
            i += 1

        if start_idx == -1:
            buf.clear()
            return frames
        if start_idx > 0:
            del buf[:start_idx]

        # 2. Scan from byte 1 for unescaped END (0x03) or resync on unescaped START (0x02)
        j = 1
        n = len(buf)
        completed = False
        while j < n:
            b = buf[j]
            if b == DLE:
                if j + 1 >= n:
                    return frames
                j += 2
                continue
            if b == START:
                del buf[:j]
                j = 1
                n = len(buf)
                continue
            if b == END:
                frames.append(bytes(buf[: j + 1]))
                del buf[: j + 1]
                completed = True
                break
            j += 1

        if not completed:
            if len(buf) > 16384:
                buf.clear()
            return frames

    return frames


def enable_tcp_keepalive(writer: asyncio.StreamWriter) -> None:
    """Enable OS TCP keepalive to detect dead half-open sockets promptly."""
    sock: socket.socket | None = writer.get_extra_info("socket")
    if sock is None:
        return
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        if hasattr(socket, "TCP_KEEPIDLE"):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPIDLE, 30)
        if hasattr(socket, "TCP_KEEPINTVL"):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPINTVL, 10)
        if hasattr(socket, "TCP_KEEPCNT"):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_KEEPCNT, 3)
    except OSError:
        pass


def format_peer(writer: asyncio.StreamWriter) -> str:
    peer = writer.get_extra_info("peername")
    if isinstance(peer, tuple) and len(peer) >= 2:
        return f"{peer[0]}:{peer[1]}"
    return str(peer or "unknown")


class StandaloneRiscoProxy:
    """Persistent TCP proxy between Risco Panel, Risco Cloud, and Home Assistant."""

    def __init__(
        self,
        *,
        panel_host: str,
        panel_port: int,
        bridge_host: str,
        bridge_port: int,
        cloud_host: str,
        cloud_port: int,
        logger: ProxyLogger,
        idle_timeout: float = 180.0,
        wait_log_interval: float = 30.0,
    ) -> None:
        self.panel_host = panel_host
        self.panel_port = panel_port
        self.bridge_host = bridge_host
        self.bridge_port = bridge_port
        self.cloud_host = cloud_host
        self.cloud_port = cloud_port
        self.log = logger
        self.idle_timeout = idle_timeout
        self.wait_log_interval = wait_log_interval

        self._decoder = PassiveRiscoDecoder()
        self._panel_server: asyncio.AbstractServer | None = None
        self._bridge_server: asyncio.AbstractServer | None = None
        self._panel_writer: asyncio.StreamWriter | None = None
        self._cloud_writer: asyncio.StreamWriter | None = None
        self._bridge_writer: asyncio.StreamWriter | None = None
        self._wait_monitor_task: asyncio.Task[None] | None = None
        self._waiting_since: float = 0.0
        self._stopped = False

        # Session milestone & command ownership tracking
        self._logged_zones_discovery = False
        self._logged_partitions_discovery = False
        self._logged_outputs_discovery = False
        self._logged_ready = False
        self._waiting_RMT_ack_id: int | None = None
        self._cloud_rmt_active = False
        self._ha_pending_ids: set[int] = set()

    def _reset_ha_milestones(self) -> None:
        self._logged_zones_discovery = False
        self._logged_partitions_discovery = False
        self._logged_outputs_discovery = False
        self._logged_ready = False
        self._waiting_RMT_ack_id = None
        self._ha_pending_ids.clear()

    async def start(self, stop_event: asyncio.Event | None = None) -> bool:
        """Bind both listeners, retrying cleanly every 5s if a port is temporarily in use."""
        self._stopped = False
        while not self._stopped and (stop_event is None or not stop_event.is_set()):
            try:
                self._panel_server = await asyncio.start_server(
                    self._handle_panel,
                    self.panel_host,
                    self.panel_port,
                )
            except OSError as err:
                if err.errno in (errno.EADDRINUSE, 10048):
                    self.log.error(
                        "Proxy",
                        f"Port {self.panel_port} is already in use by another add-on or integration "
                        f"(for example Risco MQTT Local). Stop the other service — retrying in 5s...",
                    )
                    if await self._wait_or_stop(stop_event, 5.0):
                        return False
                    continue
                self.log.error(
                    "Proxy",
                    f"Failed to bind panel listener on {self.panel_host}:{self.panel_port}: {err}",
                )
                return False

            try:
                self._bridge_server = await asyncio.start_server(
                    self._handle_bridge,
                    self.bridge_host,
                    self.bridge_port,
                )
            except OSError as err:
                self._panel_server.close()
                await self._panel_server.wait_closed()
                self._panel_server = None
                if err.errno in (errno.EADDRINUSE, 10048):
                    self.log.error(
                        "Proxy",
                        f"Local bridge port {self.bridge_port} is already in use on this host. "
                        f"Free port {self.bridge_port} or change bridge_port — retrying in 5s...",
                    )
                    if await self._wait_or_stop(stop_event, 5.0):
                        return False
                    continue
                self.log.error(
                    "Proxy",
                    f"Failed to bind bridge listener on {self.bridge_host}:{self.bridge_port}: {err}",
                )
                return False

            break

        if self._panel_server is None or self._bridge_server is None:
            return False

        bound_panel_port = self._panel_server.sockets[0].getsockname()[1]
        bound_bridge_port = self._bridge_server.sockets[0].getsockname()[1]
        self.log.info(
            "Proxy",
            f"Panel listener ready on {self.panel_host}:{bound_panel_port} "
            f"=> {self.cloud_host}:{self.cloud_port}",
        )
        self.log.info(
            "Proxy",
            f"Local Home Assistant bridge ready on {self.bridge_host}:{bound_bridge_port}",
        )
        self.log.info(
            "Proxy",
            "Waiting for incoming Risco panel connection (can take up to 2 minutes)...",
        )
        self._waiting_since = time.monotonic()
        if self.wait_log_interval > 0:
            self._wait_monitor_task = asyncio.create_task(
                self._panel_wait_heartbeat(bound_panel_port)
            )
        return True

    async def _panel_wait_heartbeat(self, bound_panel_port: int) -> None:
        """Emit periodic status lines while waiting for the panel so logs never look frozen."""
        try:
            while not self._stopped:
                await asyncio.sleep(self.wait_log_interval)
                if self._stopped:
                    break
                if self._panel_writer is None or self._panel_writer.is_closing():
                    elapsed = round(time.monotonic() - self._waiting_since)
                    self.log.info(
                        "Proxy",
                        f"Still waiting for incoming Risco panel connection on port "
                        f"{bound_panel_port} ({elapsed}s elapsed)...",
                    )
        except asyncio.CancelledError:
            return

    @staticmethod
    async def _wait_or_stop(stop_event: asyncio.Event | None, delay: float) -> bool:
        """Sleep up to delay seconds; return True if stop_event fired."""
        if stop_event is None:
            await asyncio.sleep(delay)
            return False
        try:
            async with asyncio.timeout(delay):
                await stop_event.wait()
            return True
        except TimeoutError:
            return False

    async def stop(self) -> None:
        self._stopped = True
        self.log.info("Proxy", "Shutting down Risco Cloud Proxy...")
        if self._wait_monitor_task is not None:
            self._wait_monitor_task.cancel()
            await asyncio.gather(self._wait_monitor_task, return_exceptions=True)
            self._wait_monitor_task = None

        writers = [
            w
            for w in (self._bridge_writer, self._cloud_writer, self._panel_writer)
            if w is not None and not w.is_closing()
        ]
        self._bridge_writer = None
        self._cloud_writer = None
        self._panel_writer = None
        for writer in writers:
            writer.close()
        for writer in writers:
            try:
                async with asyncio.timeout(1.0):
                    await writer.wait_closed()
            except Exception:
                pass

        for srv in (self._bridge_server, self._panel_server):
            if srv is not None:
                srv.close()
                await srv.wait_closed()
        self._bridge_server = None
        self._panel_server = None

    async def _handle_panel(
        self,
        panel_reader: asyncio.StreamReader,
        panel_writer: asyncio.StreamWriter,
    ) -> None:
        enable_tcp_keepalive(panel_writer)
        peer = format_peer(panel_writer)
        self.log.info("Panel => Proxy", f"Risco panel connected from {peer}")

        # Close any stale half-open previous panel/cloud session cleanly
        old_panel = self._panel_writer
        old_cloud = self._cloud_writer
        self._panel_writer = panel_writer
        self._cloud_writer = None
        self._cloud_rmt_active = False
        for old in (old_panel, old_cloud):
            if old is not None and not old.is_closing():
                old.close()

        cloud_reader: asyncio.StreamReader | None = None
        cloud_writer: asyncio.StreamWriter | None = None
        try:
            try:
                async with asyncio.timeout(15):
                    cloud_reader, cloud_writer = await asyncio.open_connection(
                        self.cloud_host, self.cloud_port
                    )
                enable_tcp_keepalive(cloud_writer)
                self._cloud_writer = cloud_writer
                self.log.info(
                    "Proxy => Cloud",
                    f"Connected to Risco Cloud ({self.cloud_host}:{self.cloud_port})",
                )
            except (TimeoutError, OSError) as err:
                # Offline / ISP outage resilience: keep local HA bridge working even if Cloud is unreachable!
                self.log.warn(
                    "Proxy => Cloud",
                    f"Risco Cloud unreachable ({self.cloud_host}:{self.cloud_port}: {err}) — "
                    f"continuing in local-only mode so Home Assistant stays operational",
                )

            tasks = [
                asyncio.create_task(
                    self._pipe_panel_to_cloud(panel_reader, cloud_writer)
                )
            ]
            if cloud_reader is not None and cloud_writer is not None:
                tasks.append(
                    asyncio.create_task(
                        self._pipe_cloud_to_panel(cloud_reader, panel_writer)
                    )
                )

            done, pending = await asyncio.wait(
                tasks, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            for task in done:
                if not task.cancelled() and (exc := task.exception()) is not None:
                    raise exc
        except OSError as err:
            self.log.warn("Panel <=> Cloud", f"Socket connection closed due to error: {err}")
        except Exception as err:
            self.log.error("Panel <=> Cloud", f"Unexpected session error: {err}")
        finally:
            if self._panel_writer is panel_writer:
                self._panel_writer = None
                self._waiting_since = time.monotonic()
                self.log.warn(
                    "Panel <=> Cloud",
                    f"Panel session ({peer}) ended — waiting for panel to reconnect...",
                )
                # Close active HA bridge socket only if this was the active panel session
                if self._bridge_writer is not None and not self._bridge_writer.is_closing():
                    self._bridge_writer.close()
            if self._cloud_writer is cloud_writer:
                self._cloud_writer = None
            if cloud_writer is not None and not cloud_writer.is_closing():
                cloud_writer.close()
            if not panel_writer.is_closing():
                panel_writer.close()

    async def _handle_bridge(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        peer = format_peer(writer)
        if self._panel_writer is None or self._panel_writer.is_closing():
            self.log.warn(
                "HA => Proxy",
                f"Home Assistant connected from {peer}, but panel is not connected yet — closing so HA retries",
            )
            writer.close()
            return

        enable_tcp_keepalive(writer)
        old_bridge = self._bridge_writer
        self._bridge_writer = writer
        self._reset_ha_milestones()
        if old_bridge is not None and old_bridge is not writer and not old_bridge.is_closing():
            old_bridge.close()

        self.log.info("HA => Proxy", f"Home Assistant connected to local bridge from {peer}")
        inspect_buf = bytearray()
        try:
            while not self._stopped:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                panel = self._panel_writer
                if panel is None or panel.is_closing():
                    self.log.warn("HA => Panel", "Panel disconnected while forwarding HA command")
                    break
                # 1. Raw byte passthrough to panel (never altered)
                panel.write(chunk)
                await panel.drain()

                # 2. Passive inspection for clean redacted logging & cmd_id tracking
                inspect_buf.extend(chunk)
                for frame in extract_dle_frames(inspect_buf):
                    self._log_ha_to_panel_frame(frame)
        except asyncio.CancelledError:
            raise
        except OSError as err:
            self.log.warn("HA => Proxy", f"Local bridge socket error: {err}")
        finally:
            if self._bridge_writer is writer:
                self._bridge_writer = None
                self._ha_pending_ids.clear()
                tunnel_note = (
                    "panel <=> cloud tunnel stays open"
                    if self._panel_writer is not None and not self._panel_writer.is_closing()
                    else "waiting for panel connection"
                )
                self.log.info(
                    "HA => Proxy",
                    f"Home Assistant disconnected from local bridge ({tunnel_note})",
                )
            if not writer.is_closing():
                writer.close()

    async def _pipe_panel_to_cloud(
        self,
        panel_reader: asyncio.StreamReader,
        cloud_writer: asyncio.StreamWriter | None,
    ) -> None:
        bridge_buf = bytearray()
        logged_cloud_active = False
        while not self._stopped:
            try:
                if self.idle_timeout > 0:
                    async with asyncio.timeout(self.idle_timeout):
                        chunk = await panel_reader.read(4096)
                else:
                    chunk = await panel_reader.read(4096)
            except TimeoutError:
                self.log.warn(
                    "Panel => Proxy",
                    f"No data received from panel for {self.idle_timeout:g}s — "
                    f"resetting connection so panel reconnects fresh",
                )
                break

            if not chunk:
                self.log.warn("Panel => Proxy", "Panel closed the TCP connection (EOF)")
                break

            # 1. Raw byte passthrough to Risco Cloud when connected (100% untouched)
            if cloud_writer is not None and not cloud_writer.is_closing():
                cloud_writer.write(chunk)
                await cloud_writer.drain()

            # 2. Extract DLE-escaped frames for passive logging & local HA bridge filtering
            bridge_buf.extend(chunk)
            frames = extract_dle_frames(bridge_buf)

            for frame in frames:
                if len(frame) >= 2 and frame[1] == CLOUD_FLAG:
                    if cloud_writer is not None and not logged_cloud_active:
                        logged_cloud_active = True
                        self.log.info(
                            "Panel <=> Cloud",
                            "Risco Cloud link active and exchanging cloud frames",
                        )
                    self.log.debug(
                        "Panel => Cloud",
                        f"Forwarded cloud frame ({len(frame)} bytes)",
                    )
                    continue

                # Non-0x13 frame (local / RMT protocol)
                forward_to_bridge = self._inspect_panel_local_frame(frame)
                bridge = self._bridge_writer
                if (
                    forward_to_bridge
                    and bridge is not None
                    and not bridge.is_closing()
                ):
                    try:
                        bridge.write(frame)
                        await bridge.drain()
                    except OSError as err:
                        self.log.debug(
                            "Panel => HA",
                            f"Bridge disconnected while mirroring frame: {err}",
                        )

    async def _pipe_cloud_to_panel(
        self,
        cloud_reader: asyncio.StreamReader,
        panel_writer: asyncio.StreamWriter,
    ) -> None:
        inspect_buf = bytearray()
        while not self._stopped:
            try:
                if self.idle_timeout > 0:
                    async with asyncio.timeout(self.idle_timeout):
                        chunk = await cloud_reader.read(4096)
                else:
                    chunk = await cloud_reader.read(4096)
            except TimeoutError:
                self.log.warn(
                    "Cloud => Proxy",
                    f"No data received from Risco Cloud for {self.idle_timeout:g}s — "
                    f"resetting connection so panel & cloud reconnect fresh",
                )
                break

            if not chunk:
                self.log.warn("Cloud => Proxy", "Risco Cloud closed the TCP connection (EOF)")
                break

            # 1. Raw byte passthrough to Risco Panel (100% untouched)
            panel_writer.write(chunk)
            await panel_writer.drain()

            # 2. Passive inspection to log Cloud / Configuration Software (CS) sessions
            inspect_buf.extend(chunk)
            for frame in extract_dle_frames(inspect_buf):
                if len(frame) >= 2 and frame[1] == CLOUD_FLAG:
                    self.log.debug(
                        "Cloud => Panel",
                        f"Forwarded cloud frame ({len(frame)} bytes)",
                    )
                else:
                    self._log_cloud_rmt_frame(frame)

    def _inspect_panel_local_frame(self, frame: bytes) -> bool:
        """Passively decode a non-0x13 panel frame, log safely, and decide if HA should receive it."""
        try:
            cmd_id, cmd_str, crc_ok = self._decoder.decode(frame)
            if not crc_ok:
                if not self._decoder.has_panel_id:
                    return True
                self.log.debug(
                    "Panel => Cloud",
                    f"Skipped non-local/CS frame ({len(frame)} bytes) for HA bridge",
                )
                return False

            if cmd_str.startswith("RID="):
                raw_id = cmd_str.partition("=")[2].strip()
                try:
                    self._decoder.set_panel_id(int(raw_id, 16))
                    self.log.info(
                        "Panel => HA",
                        "Panel ID received (RID=****) — encryption cipher initialized",
                    )
                except ValueError:
                    pass
                if cmd_id is not None:
                    self._ha_pending_ids.discard(cmd_id)
                return True

            safe_cmd = sanitize_command(cmd_str)
            if self._waiting_RMT_ack_id is not None and cmd_id == self._waiting_RMT_ack_id:
                self._waiting_RMT_ack_id = None
                self._ha_pending_ids.discard(cmd_id)
                if cmd_str == "ACK":
                    self.log.info(
                        "Panel => HA",
                        "Authentication accepted — encrypted local session established",
                    )
                    return True

            # Error codes returned by panel (e.g. N06, N19)
            if cmd_str[:1] in ("N", "B") and cmd_str[1:3].isdigit():
                if cmd_id is not None:
                    self._ha_pending_ids.discard(cmd_id)
                if cmd_str.startswith("N19"):
                    self.log.debug(
                        "Panel => HA",
                        f"Command[{cmd_id}] Discovery boundary reached ({safe_cmd})",
                    )
                else:
                    self.log.warn(
                        "Panel => HA",
                        f"Command[{cmd_id}] Panel returned error code: {safe_cmd}",
                    )
                return True

            # Unsolicited push updates from panel (cmd_id >= 50): always deliver to HA
            if cmd_id is not None and cmd_id >= 50:
                if cmd_str.startswith("PSTT"):
                    self.log.info("Panel => HA", f"Partition status update [{cmd_id}]: {safe_cmd}")
                elif cmd_str.startswith("ZSTT"):
                    self.log.info("Panel => HA", f"Zone status update [{cmd_id}]: {safe_cmd}")
                elif cmd_str.startswith("OSTT"):
                    self.log.info("Panel => HA", f"Output status update [{cmd_id}]: {safe_cmd}")
                elif cmd_str.startswith("SSTT"):
                    self.log.info("Panel => HA", f"System status update [{cmd_id}]: {safe_cmd}")
                else:
                    self.log.debug("Panel => HA", f"Push[{cmd_id}]: {safe_cmd}")
                return True

            # Command replies (1..49): if a remote Cloud/CS session is active, avoid
            # feeding Cloud/CS-owned command replies into pyrisco's slot table
            if cmd_id is not None and 1 <= cmd_id <= 49:
                if cmd_id in self._ha_pending_ids:
                    self._ha_pending_ids.discard(cmd_id)
                elif self._cloud_rmt_active:
                    self.log.debug(
                        "Panel => Cloud",
                        f"RemoteReply[{cmd_id}] kept on Cloud/CS channel ({safe_cmd})",
                    )
                    return False

            self.log.debug("Panel => HA", f"Reply[{cmd_id}]: {safe_cmd}")
            return True
        except Exception:
            return True

    def _log_ha_to_panel_frame(self, frame: bytes) -> None:
        """Passively decode and log commands sent by Home Assistant (with masking)."""
        try:
            cmd_id, cmd_str, crc_ok = self._decoder.decode(frame)
            if not crc_ok:
                self.log.debug("HA => Panel", f"Forwarded raw command ({len(frame)} bytes)")
                return

            if cmd_id is not None and 1 <= cmd_id <= 49:
                self._ha_pending_ids.add(cmd_id)

            safe_cmd = sanitize_command(cmd_str)
            if cmd_str == "RID":
                self.log.info("HA => Panel", "Handshake started (RID requested)")
            elif cmd_str == "LCL":
                self.log.info("HA => Panel", "Requesting local session mode (LCL)")
            elif cmd_str.startswith("RMT="):
                self._waiting_RMT_ack_id = cmd_id
                self.log.info("HA => Panel", f"Sending panel authentication ({safe_cmd})")
            elif cmd_str == "DCN":
                self.log.info("HA => Panel", "Home Assistant requested session disconnect (DCN)")
            elif cmd_str.startswith(("ARM", "STAY", "DISARM", "PART", "ZBYPAS", "OUT")):
                self.log.info("HA => Panel", f"Command[{cmd_id}]: {safe_cmd}")
            elif cmd_str.startswith("ZTYPE") and not self._logged_zones_discovery:
                self._logged_zones_discovery = True
                self.log.info("HA <=> Panel", "Retrieving zones configuration")
            elif cmd_str.startswith("PSTT") and not self._logged_partitions_discovery:
                self._logged_partitions_discovery = True
                self.log.info("HA <=> Panel", "Retrieving partitions configuration")
            elif cmd_str.startswith(("OTYPE", "OLBL", "OSTT")) and not self._logged_outputs_discovery:
                self._logged_outputs_discovery = True
                self.log.info("HA <=> Panel", "Retrieving outputs configuration")
            elif cmd_str.startswith("SSTT") and not self._logged_ready:
                self._logged_ready = True
                self.log.info(
                    "HA <=> Panel",
                    "Panel initialization completed — Home Assistant communications are ready",
                )
            else:
                self.log.debug("HA => Panel", f"Command[{cmd_id}]: {safe_cmd}")
        except Exception:
            pass

    def _log_cloud_rmt_frame(self, frame: bytes) -> None:
        """Passively log remote Risco Cloud / Configuration Software (CS) sessions."""
        try:
            cmd_id, cmd_str, crc_ok = self._decoder.decode(frame)
            if not crc_ok:
                if not self._cloud_rmt_active:
                    self._cloud_rmt_active = True
                    self.log.info(
                        "Cloud => Panel",
                        "Remote Configuration Software (CS) / Cloud session activity started",
                    )
                self.log.debug("Cloud => Panel", f"Forwarded CS/remote frame ({len(frame)} bytes)")
                return

            safe_cmd = sanitize_command(cmd_str)
            if cmd_str.startswith("RMT="):
                self._cloud_rmt_active = True
                self.log.info(
                    "Cloud => Panel",
                    f"Incoming remote Cloud / Configuration Software login ({safe_cmd})",
                )
            elif cmd_str == "DCN":
                self._cloud_rmt_active = False
                self.log.info(
                    "Cloud => Panel",
                    "Remote Cloud / Configuration Software session ended (DCN)",
                )
            else:
                if not self._cloud_rmt_active:
                    self._cloud_rmt_active = True
                    self.log.info(
                        "Cloud => Panel",
                        "Remote Cloud / Configuration Software session active",
                    )
                self.log.debug("Cloud => Panel", f"RemoteCommand[{cmd_id}]: {safe_cmd}")
        except Exception:
            pass


def load_config() -> dict[str, object]:
    config: dict[str, object] = {
        "cloud_host": os.environ.get("CLOUD_HOST", "www.riscocloud.com"),
        "cloud_port": int(os.environ.get("CLOUD_PORT", "33000")),
        "panel_port": int(os.environ.get("PANEL_PORT", "33000")),
        "bridge_port": int(os.environ.get("BRIDGE_PORT", "1000")),
        "idle_timeout": int(os.environ.get("IDLE_TIMEOUT", "180")),
        "log_level": os.environ.get("LOG_LEVEL", "info"),
    }
    if OPTIONS_PATH.is_file():
        try:
            raw = json.loads(OPTIONS_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                if raw.get("panel_port"):
                    config["panel_port"] = int(raw["panel_port"])
                if raw.get("bridge_port"):
                    config["bridge_port"] = int(raw["bridge_port"])
                if raw.get("cloud_host"):
                    config["cloud_host"] = str(raw["cloud_host"]).strip()
                if raw.get("cloud_port"):
                    config["cloud_port"] = int(raw["cloud_port"])
                if raw.get("idle_timeout") is not None:
                    config["idle_timeout"] = int(raw["idle_timeout"])
                if raw.get("log_level"):
                    config["log_level"] = str(raw["log_level"]).strip().lower()
        except Exception as err:
            print(f"Failed to parse {OPTIONS_PATH}: {err}", flush=True)
    return config


async def main() -> None:
    cfg = load_config()
    log_level = str(cfg["log_level"])
    idle_timeout = float(int(cfg["idle_timeout"]))
    logger = ProxyLogger(log_level)

    logger.info(
        "Proxy",
        f"Starting Risco Cloud Proxy Add-on v{VERSION} "
        f"(log_level={log_level}, idle_timeout={int(idle_timeout)}s)",
    )

    proxy = StandaloneRiscoProxy(
        panel_host="0.0.0.0",
        panel_port=int(cfg["panel_port"]),
        bridge_host="0.0.0.0",
        bridge_port=int(cfg["bridge_port"]),
        cloud_host=str(cfg["cloud_host"]),
        cloud_port=int(cfg["cloud_port"]),
        logger=logger,
        idle_timeout=idle_timeout,
    )

    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    try:
        if await proxy.start(stop_event):
            await stop_event.wait()
    finally:
        await proxy.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
