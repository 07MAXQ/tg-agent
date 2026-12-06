from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from dotenv import load_dotenv
from openai import AsyncOpenAI

from tg_agent.agent import Agent, AgentConfig
from tg_agent.bot import BOT_COMMANDS, build_dispatcher, reminder_loop
from tg_agent.config import ConfigError, Settings
from tg_agent.mcp_client import MCPManager
from tg_agent.memory import Memory
from tg_agent.tools.base import ToolRegistry
from tg_agent.tools.builtin import builtin_tools

log = logging.getLogger("tg_agent")


async def run(settings: Settings, handle_signals: bool = True) -> None:
    settings.workspace_dir.mkdir(parents=True, exist_ok=True)
    memory = Memory(settings.db_path)
    await memory.connect()

    registry = ToolRegistry()
    registry.register(*builtin_tools(settings.searxng_url))

    mcp = MCPManager()
    if settings.mcp_config:
        if settings.mcp_config.exists():
            for t in await mcp.load(settings.mcp_config):
                if t.name in registry:
                    log.warning("Skipping duplicate tool %s", t.name)
                    continue
                registry.register(t)
        else:
            log.warning("MCP config %s not found, skipping", settings.mcp_config)

    llm = AsyncOpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)
    agent = Agent(
        llm,
        registry,
        memory,
        AgentConfig(
            model=settings.llm_model,
            system_prompt=settings.system_prompt,
            workspace=settings.workspace_dir,
            tz=ZoneInfo(settings.timezone),
            history_limit=settings.history_limit,
            max_tool_rounds=settings.max_tool_rounds,
            temperature=settings.temperature,
        ),
    )

    session = None
    if settings.telegram_api_url:
        session = AiohttpSession(api=TelegramAPIServer.from_base(settings.telegram_api_url, is_local=False))
    bot = Bot(settings.telegram_token, session=session)
    dp = build_dispatcher(agent, memory, registry, settings.allowed_users)
    reminders = asyncio.create_task(reminder_loop(bot, memory))
    try:
        await bot.set_my_commands(BOT_COMMANDS)
        me = await bot.get_me()
        log.info("Started @%s with model %s and %d tools", me.username, settings.llm_model, len(registry))
        if not settings.allowed_users:
            log.warning("ALLOWED_USERS is empty: anyone can use this bot and spend your LLM credits!")
        await dp.start_polling(bot, handle_signals=handle_signals)
    finally:
        reminders.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await reminders
        await mcp.close()
        await memory.close()
        await bot.session.close()


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        settings = Settings.from_env()
    except ConfigError as e:
        print(f"Config error: {e}. See .env.example", file=sys.stderr)
        sys.exit(2)
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run(settings))


if __name__ == "__main__":
    main()
