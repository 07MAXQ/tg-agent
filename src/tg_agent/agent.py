from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from tg_agent.memory import Memory
from tg_agent.tools.base import ToolContext, ToolRegistry

log = logging.getLogger(__name__)

ToolCallback = Callable[[str, str], Awaitable[None]]


@dataclass
class AgentConfig:
    model: str
    system_prompt: str
    workspace: Path
    tz: ZoneInfo
    history_limit: int = 30
    max_tool_rounds: int = 8
    temperature: float | None = None


class Agent:
    """Tool-calling loop over any OpenAI-compatible chat completions API."""

    def __init__(self, llm: Any, registry: ToolRegistry, memory: Memory, config: AgentConfig):
        self.llm = llm
        self.registry = registry
        self.memory = memory
        self.config = config

    async def system_message(self, chat_id: int) -> dict[str, str]:
        now = datetime.now(self.config.tz)
        parts = [self.config.system_prompt, f"Current time: {now:%Y-%m-%d %H:%M %A} ({self.config.tz.key})."]
        facts = await self.memory.facts(chat_id)
        if facts:
            parts.append("Known facts about the user:\n" + "\n".join(f"#{f.id}: {f.text}" for f in facts))
        return {"role": "system", "content": "\n\n".join(parts)}

    async def run(self, chat_id: int, user_id: int, text: str, on_tool: ToolCallback | None = None) -> str:
        history = await self.memory.history(chat_id, self.config.history_limit)
        messages: list[dict[str, Any]] = [await self.system_message(chat_id), *history]
        messages.append({"role": "user", "content": text})
        ctx = ToolContext(
            chat_id=chat_id, user_id=user_id, memory=self.memory, workspace=self.config.workspace, tz=self.config.tz
        )

        answer = ""
        for _ in range(self.config.max_tool_rounds + 1):
            msg = await self._complete(messages)
            tool_calls = getattr(msg, "tool_calls", None) or []
            if not tool_calls:
                answer = (msg.content or "").strip()
                break
            messages.append(
                {
                    "role": "assistant",
                    "content": msg.content or None,
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"},
                        }
                        for tc in tool_calls
                    ],
                }
            )
            for tc in tool_calls:
                if on_tool:
                    await on_tool(tc.function.name, tc.function.arguments or "{}")
                result = await self.registry.call(tc.function.name, tc.function.arguments, ctx)
                log.debug("tool %s -> %s", tc.function.name, result[:200])
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})
        else:
            answer = "I hit the tool-call limit for this request. Try rephrasing or splitting the task."

        answer = answer or "(empty response)"
        await self.memory.add_message(chat_id, "user", text)
        await self.memory.add_message(chat_id, "assistant", answer)
        return answer

    async def _complete(self, messages: list[dict[str, Any]]) -> Any:
        kwargs: dict[str, Any] = {"model": self.config.model, "messages": messages}
        if len(self.registry):
            kwargs["tools"] = self.registry.schemas()
        if self.config.temperature is not None:
            kwargs["temperature"] = self.config.temperature
        resp = await self.llm.chat.completions.create(**kwargs)
        return resp.choices[0].message
