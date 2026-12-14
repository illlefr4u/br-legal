"""Exercise both transports with the official SDK. No external service is called."""

import asyncio
import socket
import sys
from pathlib import Path

import pytest
from brlegal.tools import TOOLS
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

SERVER = Path(__file__).resolve().parents[1] / "skills/br-legal/scripts/server.py"


async def probe(streams):
    async with ClientSession(streams[0], streams[1]) as client:
        await client.initialize()
        listing = await client.list_tools()
        assert {t.name for t in listing.tools} == set(TOOLS)
        assert all(t.annotations.read_only_hint for t in listing.tools)
        result = await client.call_tool("procedure", {"topic": "civil_deadlines"})
        assert not result.is_error
        assert "219" in result.content[0].text
        bad = await client.call_tool("read_article", {"document": "invalid.example", "article": "5"})
        assert "unavailable" in bad.content[0].text or bad.is_error


async def run_stdio():
    async with stdio_client(
        StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    ) as streams:
        await probe(streams)


async def run_http():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = await asyncio.create_subprocess_exec(
        sys.executable, str(SERVER), "--transport", "http", "--port", str(port)
    )
    try:
        for _ in range(120):
            if app.returncode is not None:
                pytest.fail("Server exited before initialization")
            try:
                _, stream = await asyncio.open_connection("127.0.0.1", port)
            except OSError:
                await asyncio.sleep(0.1)
            else:
                stream.close()
                await stream.wait_closed()
                break
        async with streamable_http_client(f"http://127.0.0.1:{port}/mcp") as streams:
            await probe(streams)
    finally:
        if app.returncode is None:
            app.terminate()
            await asyncio.wait_for(app.wait(), 8)


def test_stdio():
    asyncio.run(asyncio.wait_for(run_stdio(), 30))


def test_loopback_http():
    asyncio.run(asyncio.wait_for(run_http(), 30))
