from __future__ import annotations

import json
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from tg_agent.memory import Memory

log = logging.getLogger(__name__)

MAX_RESULT_CHARS = 12_000


@dataclass
class ToolContext:
    chat_id: int
    user_id: int
    memory: Memory
    workspace: Path
    tz: ZoneInfo


Handler = Callable[[ToolContext, dict[str, Any]], Awaitable[str]]


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Handler

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {"name": self.name, "description": self.description, "parameters": self.parameters},
        }


def tool(name: str, description: str, parameters: dict[str, Any] | None = None):
    """Decorator turning an async `(ctx, args) -> str` function into a Tool."""

    def wrap(fn: Handler) -> Tool:
        return Tool(name, description, parameters or {"type": "object", "properties": {}}, fn)

    return wrap


_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]")


def safe_tool_name(name: str) -> str:
    return _NAME_RE.sub("_", name)[:64]


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, *tools: Tool) -> None:
        for t in tools:
            if t.name in self._tools:
                raise ValueError(f"Tool {t.name!r} is already registered")
            self._tools[t.name] = t

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def __len__(self) -> int:
        return len(self._tools)

    @property
    def tools(self) -> list[Tool]:
        return list(self._tools.values())

    def schemas(self) -> list[dict[str, Any]]:
        return [t.schema() for t in self._tools.values()]

    async def call(self, name: str, raw_args: str | dict[str, Any] | None, ctx: ToolContext) -> str:
        t = self._tools.get(name)
        if t is None:
            return f"Error: unknown tool {name!r}"
        try:
            args = json.loads(raw_args or "{}") if isinstance(raw_args, str) else dict(raw_args or {})
        except json.JSONDecodeError as e:
            return f"Error: invalid JSON arguments: {e}"
        try:
            result = await t.handler(ctx, args)
        except Exception as e:
            log.exception("Tool %s failed", name)
            return f"Error: {type(e).__name__}: {e}"
        if len(result) > MAX_RESULT_CHARS:
            result = result[:MAX_RESULT_CHARS] + "\n...[truncated]"
        return result
