"""Local stdio bridge to a remote seonaut-mcp server.

For MCP clients or registries that can only start a command: the bridge speaks MCP over stdio to the client and
forwards tool listing and tool calls to the remote server over Streamable HTTP with the bearer token. It holds no
data and keeps no state; the remote server does all the work and all the access checks.

    seonaut-mcp bridge https://mcp.example.com/mcp --token <token>
    SEONAUT_MCP_TOKEN=<token> seonaut-mcp bridge https://mcp.example.com/mcp
"""

from __future__ import annotations

import os
import sys
from typing import Any

import httpx2
from mcp import types
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from . import __version__

TOKEN_ENV = "SEONAUT_MCP_TOKEN"  # noqa: S105 - the variable name, not a secret


def resolve_token(token: str | None) -> str:
    """The token from the argument, else from SEONAUT_MCP_TOKEN; never empty."""
    value = (token or os.environ.get(TOKEN_ENV) or "").strip()
    if value.lower().startswith("bearer "):
        value = value[7:].strip()
    if not value:
        raise ValueError(f"No token: pass --token or set {TOKEN_ENV}.")
    return value


def build_server(remote: ClientSession, instructions: str | None) -> Server[Any]:
    async def list_tools(_ctx: Any, params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        return await remote.list_tools(params=params)

    async def call_tool(_ctx: Any, params: types.CallToolRequestParams) -> Any:
        return await remote.call_tool(params.name, params.arguments)

    return Server(
        "seonaut",
        version=__version__,
        title="SEOnaut",
        instructions=instructions,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


class BridgeError(Exception):
    """A problem a person can fix (address, token, network), reported as one line."""


async def check_access(http: httpx2.AsyncClient, url: str) -> None:
    """Fail fast with the server's own message when the address or the token is wrong."""
    probe = {
        "jsonrpc": "2.0",
        "id": 0,
        "method": "initialize",
        "params": {
            "protocolVersion": types.LATEST_PROTOCOL_VERSION,
            "capabilities": {},
            "clientInfo": {"name": "seonaut-mcp-bridge", "version": __version__},
        },
    }
    try:
        response = await http.post(url, json=probe, headers={"Accept": "application/json, text/event-stream"})
    except httpx2.HTTPError as exc:
        raise BridgeError(f"Cannot reach {url}: {exc}") from exc
    if response.status_code in (401, 403):
        try:
            message = response.json().get("message") or response.text
        except ValueError:
            message = response.text
        raise BridgeError(
            f"The server refused the token (HTTP {response.status_code}): {message.strip()[:200]}"
        )
    if response.status_code == 404:
        raise BridgeError(f"No MCP endpoint at {url} (HTTP 404). Check the address; it usually ends in /mcp.")
    if response.status_code >= 500:
        raise BridgeError(f"The server at {url} failed (HTTP {response.status_code}). Try again later.")
    session = response.headers.get("mcp-session-id")
    if session:  # close the probe's session so it doesn't linger on the server
        try:
            await http.delete(url, headers={"mcp-session-id": session})
        except httpx2.HTTPError:
            pass


async def run_bridge(url: str, token: str, timeout: float = 120.0) -> None:
    headers = {"Authorization": f"Bearer {token}", "User-Agent": f"seonaut-mcp-bridge/{__version__}"}
    async with create_mcp_http_client(headers=headers, timeout=httpx2.Timeout(timeout)) as http:
        await check_access(http, url)
        async with streamable_http_client(url, http_client=http) as (read, write):
            async with ClientSession(read, write) as remote:
                init = await remote.initialize()
                server = build_server(remote, init.instructions)
                async with stdio_server() as (stdin, stdout):
                    await server.run(stdin, stdout, server.create_initialization_options())


def main(url: str, token: str | None, timeout: float) -> None:
    import anyio

    try:
        value = resolve_token(token)
    except ValueError as exc:
        sys.exit(str(exc))
    try:
        anyio.run(run_bridge, url, value, timeout)
    except BridgeError as exc:
        sys.exit(f"seonaut-mcp bridge: {exc}")
