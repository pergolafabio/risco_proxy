"""TCP Proxy server for Risco Cloud-connected panels."""

from __future__ import annotations

import asyncio
import logging

_LOGGER = logging.getLogger(__name__)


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

        self._panel_server = await asyncio.start_server(
            self._handle_panel_connection, self.listen_host, self.listen_port
        )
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
        self._bridge_writer = writer
        try:
            while not self._stopped:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                if self._panel_writer is not None and not self._panel_writer.is_closing():
                    _LOGGER.debug("bridge->panel (%d bytes): %r", len(chunk), chunk)
                    self._panel_writer.write(chunk)
                    await self._panel_writer.drain()
        except asyncio.CancelledError:
            raise
        except OSError as err:
            _LOGGER.debug("Bridge connection error: %s", err)
        finally:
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
        self._panel_writer = panel_writer

        cloud_writer: asyncio.StreamWriter | None = None
        try:
            cloud_reader, cloud_writer = await asyncio.open_connection(
                self.cloud_host, self.cloud_port
            )
            p2c = asyncio.create_task(
                self._pipe(panel_reader, cloud_writer, mirror_to_bridge=True)
            )
            c2p = asyncio.create_task(
                self._pipe(cloud_reader, panel_writer, mirror_to_bridge=False)
            )
            _, pending = await asyncio.wait(
                [p2c, c2p], return_when=asyncio.FIRST_COMPLETED
            )
            for task in pending:
                task.cancel()
        except OSError as err:
            _LOGGER.warning("Risco Cloud connection error: %s", err)
        finally:
            self._panel_writer = None
            if cloud_writer is not None and not cloud_writer.is_closing():
                cloud_writer.close()
            if not panel_writer.is_closing():
                panel_writer.close()

    async def _pipe(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
        *,
        mirror_to_bridge: bool,
    ) -> None:
        bridge_buf = bytearray()
        while not self._stopped:
            chunk = await reader.read(4096)
            if not chunk:
                break
            writer.write(chunk)
            await writer.drain()
            if (
                mirror_to_bridge
                and self._bridge_writer is not None
                and not self._bridge_writer.is_closing()
            ):
                bridge_buf.extend(chunk)
                while True:
                    start = bridge_buf.find(b"\x02")
                    if start == -1:
                        bridge_buf.clear()
                        break
                    if start > 0:
                        del bridge_buf[:start]
                    end = bridge_buf.find(b"\x03", 1)
                    if end == -1:
                        if len(bridge_buf) > 8192:
                            bridge_buf.clear()
                        break
                    frame = bytes(bridge_buf[: end + 1])
                    del bridge_buf[: end + 1]
                    if not frame.startswith(b"\x02\x13"):
                        _LOGGER.debug("panel->bridge (%d bytes): %r", len(frame), frame)
                        self._bridge_writer.write(frame)
                        await self._bridge_writer.drain()
