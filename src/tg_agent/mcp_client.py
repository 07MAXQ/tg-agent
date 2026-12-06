from __future__ import annotations

import json
import logging
import os
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

from mcp import Client, StdioServerParameters

from tg_agent.tools.base import Tool, ToolContext, safe_tool_name

log = logging.getLogger(__name__)


def load_mcp_config(path: Path) -> dict[str, dict[str, Any]]:
    """Read a Claude-Desktop-style config: {"mcpServers": {"name": {"command": ..., "args": [...]}}}."""
    data = json.loads(path.read_text(encoding="utf-8"))
    servers = data.get("mcpServers", data)
    if not isinstance(servers, dict):
        raise ValueError("mcpServers must be an object")
    return servers


def _expand_env(env: dict[str, str] | None) -> dict[str, str] | None:
    if not env:
        return None
    return {k: os.path.expandvars(str(v)) for k, v in env.items()}


def _server_target(spec: dict[str, Any]) -> StdioServerParameters | str:
    if spec.get("url"):
        return str(spec["url"])
    if not spec.get("command"):
        raise ValueError("server needs either `command` or `url`")
    return StdioServerParameters(
        command=spec["command"],
        args=[str(a) for a in spec.get("args", [])],
        env=_expand_env(spec.get("env")),
        cwd=spec.get("cwd"),
    )


def format_call_result(result: Any) -> str:
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        parts.append(text if text is not None else f"[{getattr(block, 'type', 'content')}]")
    structured = getattr(result, "structured_content", None)
    if not parts and structured is not None:
        parts.append(json.dumps(structured, ensure_ascii=False))
    out = "\n".join(parts) or "(empty result)"
    return f"Error: {out}" if getattr(result, "is_error", False) else out


class MCPManager:
    """Connects to MCP servers and exposes their tools as agent tools named `<server>__<tool>`."""

    def __init__(self) -> None:
        self._stack = AsyncExitStack()
        self.clients: dict[str, Client] = {}

    async def connect(self, name: str, spec: dict[str, Any]) -> list[Tool]:
        client = Client(_server_target(spec))
        await self._stack.enter_async_context(client)
        self.clients[name] = client
        listing = await client.list_tools()
        tools = [self._wrap(name, client, t) for t in listing.tools]
        log.info("MCP server %r: %d tools", name, len(tools))
        return tools

    async def load(self, path: Path) -> list[Tool]:
        tools: list[Tool] = []
        for name, spec in load_mcp_config(path).items():
            if spec.get("disabled"):
                continue
            try:
                tools.extend(await self.connect(name, spec))
            except Exception:
                log.exception("Failed to start MCP server %r, skipping", name)
        return tools

    @staticmethod
    def _wrap(server: str, client: Client, mcp_tool: Any) -> Tool:
        remote_name = mcp_tool.name

        async def handler(ctx: ToolContext, args: dict[str, Any]) -> str:
            return format_call_result(await client.call_tool(remote_name, args))

        schema = mcp_tool.input_schema or {"type": "object", "properties": {}}
        return Tool(
            name=safe_tool_name(f"{server}__{remote_name}"),
            description=(mcp_tool.description or remote_name)[:1024],
            parameters=schema,
            handler=handler,
        )

    async def close(self) -> None:
        await self._stack.aclose()
        self.clients.clear()
