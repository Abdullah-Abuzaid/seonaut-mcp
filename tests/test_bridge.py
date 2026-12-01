"""The stdio bridge: a stdio client reaches a token-protected Streamable HTTP server through it."""

import socket
import sys
import threading
import time

import anyio
import pytest
import uvicorn
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.server.mcpserver import Context, MCPServer

from seonaut_mcp.bridge import resolve_token

TOKEN = "bridge-test-token"


def remote_app():
    mcp = MCPServer(name="remote", instructions="Remote test server.")

    @mcp.tool()
    def whoami(ctx: Context) -> str:
        """Echo the bearer token the server received."""
        return (ctx.headers or {}).get("authorization", "none")

    @mcp.tool()
    def add(a: int, b: int) -> int:
        """Add two numbers."""
        return a + b

    return mcp.streamable_http_app()


@pytest.fixture(scope="module")
def remote_url():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(remote_app(), host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(5)


def test_resolve_token(monkeypatch):
    monkeypatch.delenv("SEONAUT_MCP_TOKEN", raising=False)
    assert resolve_token("abc") == "abc"
    assert resolve_token("Bearer  abc ") == "abc"
    monkeypatch.setenv("SEONAUT_MCP_TOKEN", "from-env")
    assert resolve_token(None) == "from-env"
    monkeypatch.delenv("SEONAUT_MCP_TOKEN")
    with pytest.raises(ValueError):
        resolve_token(None)


def test_bridge_forwards_tools_and_token(remote_url):
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "seonaut_mcp.cli", "bridge", remote_url, "--token", TOKEN]
    )

    async def run():
        async with stdio_client(params) as (read, write), ClientSession(read, write) as session:
            init = await session.initialize()
            assert init.server_info.name == "seonaut"
            assert init.instructions == "Remote test server."
            names = {t.name for t in (await session.list_tools()).tools}
            assert names == {"whoami", "add"}
            who = await session.call_tool("whoami", {})
            assert who.content[0].text == f"Bearer {TOKEN}"
            total = await session.call_tool("add", {"a": 2, "b": 3})
            assert total.content[0].text == "5"

    anyio.run(run)
