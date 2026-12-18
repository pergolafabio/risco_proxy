"""TCP Proxy server for Risco Cloud-connected panels."""

from __future__ import annotations

import asyncio
import logging

_LOGGER = logging.getLogger(__name__)

START = 0x02
END = 0x03
DLE = 0x10
CLOUD_FLAG = 0x13


def _extract_dle_frames(buf: bytearray) -> list[bytes]:
    """Extract complete 0x02..0x03 frames while honoring 0x10 (DLE) byte escaping."""
    frames: list[bytes] = []
    while buf:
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


class RiscoProxyServer:
    """Bridges a Risco panel to Risco Cloud while allowing local RiscoLocal access."""

    def __init__(
        self,
        listen_host: str,
        listen_port: int,
        cloud_host: str,
        cloud_port: int,
    ) -> None:
        self.listen_host = listen_host
        self.listen_port = listen_port
        self.cloud_host = cloud_host
        self.cloud_port = cloud_port

        self._panel_server: asyncio.AbstractServer | None = None
        self._bridge_server: asyncio.AbstractServer | None = None
        self._panel_writer: asyncio.StreamWriter | None = None
        self._bridge_writer: asyncio.StreamWriter | None = None
        self.bridge_port: int = 0
        self._stopped = False

    async def start(self) -> None:
        """Start both the panel-facing proxy server and local RiscoLocal bridge."""
        self._stopped = False
        self._bridge_server = await asyncio.start_server(
            self._handle_bridge_connection, "127.0.0.1", 0
        )
        self.bridge_port = self._bridge_server.sockets[0].getsockname()[1]

        try:
            self._panel_server = await asyncio.start_server(
                self._handle_panel_connection, self.listen_host, self.listen_port
            )
        except OSError:
            self._bridge_server.close()
            await self._bridge_server.wait_closed()
            self._bridge_server = None
            self.bridge_port = 0
            raise
        _LOGGER.info(
            "Risco proxy listening on %s:%s -> %s:%s (local bridge port %s)",
            self.listen_host,
            self.listen_port,
            self.cloud_host,
            self.cloud_port,
            self.bridge_port,
        )

    async def stop(self) -> None:
        """Stop all proxy servers and close active connections."""
        self._stopped = True
        for writer in (self._panel_writer, self._bridge_writer):
            if writer is not None and not writer.is_closing():
                writer.close()
        self._panel_writer = None
        self._bridge_writer = None

        for server in (self._panel_server, self._bridge_server):
            if server is not None:
                server.close()
                await server.wait_closed()
        self._panel_server = None
        self._bridge_server = None

    async def _handle_bridge_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        """Forward bytes from local RiscoLocal client to the connected panel."""
        old_bridge = self._bridge_writer
        self._bridge_writer = writer
        if old_bridge is not None and old_bridge is not writer and not old_bridge.is_closing():
            old_bridge.close()
        try:
            while not self._stopped:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                if self._panel_writer is not None and not self._panel_writer.is_closing():
                    _LOGGER.debug("bridge->panel (%d bytes)", len(chunk))
                    self._panel_writer.write(chunk)
                    await self._panel_writer.drain()
        except asyncio.CancelledError:
            raise
        except OSError as err:
            _LOGGER.debug("Bridge connection error: %s", err)
        finally:
            if self._bridge_writer is writer:
                self._bridge_writer = None
            if not writer.is_closing():
                writer.close()

    async def _handle_panel_connection(
        self,
        panel_reader: asyncio.StreamReader,
        panel_writer: asyncio.StreamWriter,
    ) -> None:
        """Forward traffic between the Risco panel, Risco Cloud, and local bridge."""
        peer = panel_writer.get_extra_info("peername")
        _LOGGER.info("Risco panel connected from %s", peer)
        old_panel = self._panel_writer
        self._panel_writer = panel_writer
        if old_panel is not None and old_panel is not panel_writer and not old_panel.is_closing():
            old_panel.close()

        cloud_reader: asyncio.StreamReader | None = None
        cloud_writer: asyncio.StreamWriter | None = None
        try:
            try:
                async with asyncio.timeout(15):
                    cloud_reader, cloud_writer = await asyncio.open_connection(
                        self.cloud_host, self.cloud_port
                    )
            except (TimeoutError, OSError) as err:
                _LOGGER.warning(
                    "Risco Cloud unreachable (%s:%s: %s) — continuing in local-only mode",
                    self.cloud_host,
                    self.cloud_port,
                    err,
                )

            tasks = [
                asyncio.create_task(
                    self._pipe(panel_reader, cloud_writer, mirror_to_bridge=True)
                )
            ]
            if cloud_reader is not None:
                tasks.append(
                    asyncio.create_task(
                        self._pipe(cloud_reader, panel_writer, mirror_to_bridge=False)
                    )
                )
            _, pending = await asyncio.wait(
                tasks, return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
        except OSError as err:
            _LOGGER.warning("Risco Cloud connection error: %s", err)
        finally:
            if self._panel_writer is panel_writer:
                self._panel_writer = None
            if cloud_writer is not None and not cloud_writer.is_closing():
                cloud_writer.close()
            if not panel_writer.is_closing():
                panel_writer.close()

    async def _pipe(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter | None,
        *,
        mirror_to_bridge: bool,
    ) -> None:
        bridge_buf = bytearray()
        while not self._stopped:
            chunk = await reader.read(4096)
            if not chunk:
                break
            if writer is not None and not writer.is_closing():
                writer.write(chunk)
                await writer.drain()
            if mirror_to_bridge:
                bridge_buf.extend(chunk)
                frames = _extract_dle_frames(bridge_buf)
                bridge = self._bridge_writer
                if bridge is not None and not bridge.is_closing():
                    try:
                        for frame in frames:
                            if len(frame) >= 2 and frame[1] == CLOUD_FLAG:
                                continue
                            _LOGGER.debug("panel->bridge (%d bytes)", len(frame))
                            bridge.write(frame)
                        await bridge.drain()
                    except OSError as err:
                        _LOGGER.debug("Bridge write error: %s", err)
