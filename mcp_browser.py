"""
utils/mcp_browser.py
────────────────────
Async context manager that spins up a Playwright MCP subprocess and
hands back a live ClientSession ready to accept tool calls.

Usage:
    async with browser_session() as session:
        result = await session.call_tool("browser_navigate", {"url": "https://..."})
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from config import MCP_COMMAND, MCP_ARGS

logger = logging.getLogger(__name__)


@asynccontextmanager
async def browser_session():
    """Async context manager yielding an initialised MCP ClientSession."""
    server_params = StdioServerParameters(
        command=MCP_COMMAND,
        args=MCP_ARGS,
        env=None,
    )
    logger.info("Starting Playwright MCP: %s %s", MCP_COMMAND, " ".join(MCP_ARGS))
    async with stdio_client(server_params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            logger.info("Playwright MCP session ready.")
            yield session
