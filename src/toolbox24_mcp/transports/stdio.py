"""Stdio transport runner with stderr-only logging and tools_changed notifications."""

from __future__ import annotations

import logging
import sys
import warnings
from typing import TextIO

import anyio
from mcp.server.lowlevel.server import NotificationOptions
from mcp.server.mcpserver import MCPServer
from mcp.server.stdio import stdio_server

from toolbox24_mcp.server import create_server


def configure_stdio_logging() -> None:
    """Redirect Python logging and warnings strictly to sys.stderr."""
    logging.basicConfig(
        level=logging.WARNING,
        stream=sys.stderr,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        force=True,
    )
    logging.captureWarnings(True)

    def _stderr_showwarning(
        message: Warning | str,
        category: type[Warning],
        filename: str,
        lineno: int,
        file: TextIO | None = None,
        line: str | None = None,
    ) -> None:
        target = sys.stderr if file is None or file is sys.stdout else file
        target.write(warnings.formatwarning(message, category, filename, lineno, line))

    warnings.showwarning = _stderr_showwarning


async def run_stdio_async(server: MCPServer) -> None:
    """Run an MCPServer over stdio with ``tools_changed=True`` capability enabled."""
    async with stdio_server() as (read_stream, write_stream):
        init_options = server._lowlevel_server.create_initialization_options(
            NotificationOptions(tools_changed=True)
        )
        await server._lowlevel_server.run(read_stream, write_stream, init_options)


def run_stdio_server(
    cli_categories: list[str] | None = None,
    all_categories: bool = False,
    server: MCPServer | None = None,
    disable_network_checkers: bool = False,
) -> None:
    """Configure stderr logging and execute the stdio MCP server."""
    configure_stdio_logging()
    srv = (
        server
        if server is not None
        else create_server(
            transport_mode="stdio",
            cli_categories=cli_categories,
            all_categories=all_categories,
            disable_network_checkers=disable_network_checkers,
        )
    )
    anyio.run(run_stdio_async, srv)
