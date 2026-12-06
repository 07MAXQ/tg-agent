from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.enums import ChatAction, ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import BotCommand, FSInputFile, Message, TelegramObject

from tg_agent.agent import Agent
from tg_agent.formatting import md_to_html, split_message
from tg_agent.memory import Memory
from tg_agent.tools.base import ToolRegistry
from tg_agent.tools.builtin import resolve_in_workspace

log = logging.getLogger(__name__)

INLINE_FILE_BYTES = 8000

HELP = (
    "Just write to me like in a normal chat.\n\n"
    "I can search the web, read pages, remember things about you, work with files and set reminders.\n\n"
    "/reset - clear chat history\n"
    "/memory - what I remember about you (/forget_all deletes it)\n"
    "/reminders - pending reminders\n"
    "/files - your files, /get <path> to download one\n"
    "/tools - list of tools\n"
    "/id - your Telegram id"
)

BOT_COMMANDS = [
    BotCommand(command="help", description="Help"),
    BotCommand(command="reset", description="Clear chat history"),
    BotCommand(command="memory", description="Saved facts"),
    BotCommand(command="reminders", description="Pending reminders"),
    BotCommand(command="files", description="Workspace files"),
    BotCommand(command="tools", description="Available tools"),
]


class AllowlistMiddleware(BaseMiddleware):
    def __init__(self, allowed: set[int]):
        self.allowed = allowed

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user")
        if self.allowed and (user is None or user.id not in self.allowed):
            if isinstance(event, Message) and user is not None:
                await event.answer(f"Access denied. Your Telegram id is {user.id}, add it to ALLOWED_USERS.")
            return None
        return await handler(event, data)


async def send_long(message: Message, text: str) -> None:
    for chunk in split_message(text):
        try:
            await message.answer(md_to_html(chunk), parse_mode=ParseMode.HTML)
        except TelegramBadRequest:
            await message.answer(chunk, parse_mode=None)


async def _keep_typing(bot: Bot, chat_id: int) -> None:
    while True:
        with contextlib.suppress(Exception):
            await bot.send_chat_action(chat_id, ChatAction.TYPING)
        await asyncio.sleep(4)


def build_router(agent: Agent, memory: Memory, registry: ToolRegistry) -> Router:
    router = Router()
    locks: defaultdict[int, asyncio.Lock] = defaultdict(asyncio.Lock)
    workspace = agent.config.workspace

    @router.message(CommandStart())
    @router.message(Command("help"))
    async def cmd_help(message: Message) -> None:
        await message.answer(HELP, parse_mode=None)

    @router.message(Command("id"))
    async def cmd_id(message: Message) -> None:
        await message.answer(f"Your id: {message.from_user.id}\nChat id: {message.chat.id}", parse_mode=None)

    @router.message(Command("reset"))
    async def cmd_reset(message: Message) -> None:
        await memory.clear_history(message.chat.id)
        await message.answer("History cleared. Saved facts stay, see /memory.", parse_mode=None)

    @router.message(Command("memory"))
    async def cmd_memory(message: Message) -> None:
        facts = await memory.facts(message.chat.id)
        text = "\n".join(f"#{f.id}: {f.text}" for f in facts) if facts else "No saved facts yet."
        await send_long(message, text)

    @router.message(Command("forget_all"))
    async def cmd_forget_all(message: Message) -> None:
        await memory.clear_facts(message.chat.id)
        await message.answer("All facts deleted.", parse_mode=None)

    @router.message(Command("reminders"))
    async def cmd_reminders(message: Message) -> None:
        items = await memory.reminders(message.chat.id)
        tz = agent.config.tz
        text = (
            "\n".join(f"#{r.id} {r.due_at.astimezone(tz):%Y-%m-%d %H:%M}  {r.text}" for r in items)
            if items
            else "No pending reminders."
        )
        await send_long(message, text)

    @router.message(Command("tools"))
    async def cmd_tools(message: Message) -> None:
        lines = [f"{t.name}: {t.description.splitlines()[0][:100]}" for t in registry.tools]
        await send_long(message, "\n".join(lines) or "No tools.")

    @router.message(Command("files"))
    async def cmd_files(message: Message) -> None:
        ws = workspace / str(message.chat.id)
        files = sorted(p for p in ws.rglob("*") if p.is_file()) if ws.exists() else []
        text = "\n".join(str(p.relative_to(ws)) for p in files[:100]) if files else "Workspace is empty."
        await send_long(message, text)

    @router.message(Command("get"))
    async def cmd_get(message: Message, command: CommandObject) -> None:
        if not command.args:
            await message.answer("Usage: /get <path>", parse_mode=None)
            return
        try:
            path = resolve_in_workspace(workspace / str(message.chat.id), command.args.strip())
        except ValueError:
            path = None
        if path is None or not path.is_file():
            await message.answer("File not found.", parse_mode=None)
            return
        await message.answer_document(FSInputFile(path))

    async def ask_agent(message: Message, text: str) -> None:
        bot = message.bot
        async with locks[message.chat.id]:
            typing = asyncio.create_task(_keep_typing(bot, message.chat.id))
            try:
                answer = await agent.run(message.chat.id, message.from_user.id, text)
            except Exception as e:
                log.exception("Agent failed")
                answer = f"Error: {type(e).__name__}: {e}"
            finally:
                typing.cancel()
        await send_long(message, answer)

    @router.message(F.document)
    async def on_document(message: Message) -> None:
        doc = message.document
        ws = workspace / str(message.chat.id) / "uploads"
        ws.mkdir(parents=True, exist_ok=True)
        name = Path(doc.file_name or "").name.strip(".") or doc.file_unique_id
        dest = ws / name
        await message.bot.download(doc, destination=dest)
        note = f"[User uploaded a file: uploads/{name}, {doc.file_size or 0} bytes]"
        content = inline_text(dest)
        if content is not None:
            note += f"\nFile content:\n{content}"
        await ask_agent(message, f"{note}\n\n{message.caption or 'Take a look at this file.'}")

    @router.message(F.text)
    async def on_text(message: Message) -> None:
        await ask_agent(message, message.text)

    return router


def inline_text(path: Path, limit: int = INLINE_FILE_BYTES) -> str | None:
    """Text of a small uploaded file, so the model sees it without a read_file call."""
    if path.stat().st_size > limit:
        return None
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None


async def reminder_loop(bot: Bot, memory: Memory, interval: float = 15.0) -> None:
    while True:
        try:
            for r in await memory.due_reminders():
                try:
                    await bot.send_message(r.chat_id, f"Reminder: {r.text}", parse_mode=None)
                finally:
                    await memory.complete_reminder(r.id)
        except Exception:
            log.exception("Reminder loop error")
        await asyncio.sleep(interval)


def build_dispatcher(agent: Agent, memory: Memory, registry: ToolRegistry, allowed: set[int]) -> Dispatcher:
    dp = Dispatcher()
    dp.message.outer_middleware(AllowlistMiddleware(allowed))
    dp.include_router(build_router(agent, memory, registry))
    return dp
