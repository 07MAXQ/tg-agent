from datetime import datetime
from zoneinfo import ZoneInfo

from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import SendChatAction, SendMessage, TelegramMethod
from aiogram.types import Chat, Message, Update, User

from tg_agent.agent import Agent, AgentConfig
from tg_agent.bot import build_dispatcher
from tg_agent.tools.base import ToolRegistry
from tg_agent.tools.builtin import builtin_tools

from .test_agent import FakeLLM, text


class FakeSession(BaseSession):
    def __init__(self):
        super().__init__()
        self.sent: list[TelegramMethod] = []

    async def make_request(self, bot, method, timeout=None):
        self.sent.append(method)
        if isinstance(method, SendChatAction):
            return True
        chat = Chat(id=method.chat_id, type="private")
        return Message(message_id=len(self.sent), date=datetime.now(), chat=chat, text=getattr(method, "text", ""))

    async def stream_content(self, *args, **kwargs):  # pragma: no cover
        yield b""

    async def close(self):
        pass


def update(user_id: int, msg_text: str, uid: int = 1) -> Update:
    user = User(id=user_id, is_bot=False, first_name="U")
    msg = Message(
        message_id=uid, date=datetime.now(), chat=Chat(id=user_id, type="private"), from_user=user, text=msg_text
    )
    return Update(update_id=uid, message=msg)


def replies(session: FakeSession) -> list[str]:
    return [m.text for m in session.sent if isinstance(m, SendMessage)]


async def make(memory, tmp_path, llm, allowed=frozenset({42})):
    reg = ToolRegistry()
    reg.register(*builtin_tools())
    agent = Agent(llm, reg, memory, AgentConfig("m", "SYS", tmp_path, ZoneInfo("UTC")))
    session = FakeSession()
    bot = Bot("123:abc", session=session)
    return build_dispatcher(agent, memory, reg, set(allowed)), bot, session


async def test_allowlist_blocks_strangers(memory, tmp_path):
    dp, bot, session = await make(memory, tmp_path, FakeLLM([]))
    await dp.feed_update(bot, update(7, "hi"))
    assert replies(session) == ["Access denied. Your Telegram id is 7 — add it to ALLOWED_USERS."]


async def test_text_goes_to_agent_and_markdown_rendered(memory, tmp_path):
    llm = FakeLLM([text("**Hello** there")])
    dp, bot, session = await make(memory, tmp_path, llm)
    await dp.feed_update(bot, update(42, "hi"))
    assert replies(session) == ["<b>Hello</b> there"]
    assert llm.calls[0]["messages"][-1]["content"] == "hi"


async def test_commands(memory, tmp_path):
    dp, bot, session = await make(memory, tmp_path, FakeLLM([]))
    await memory.add_fact(42, "likes tea")
    await dp.feed_update(bot, update(42, "/memory", 1))
    await dp.feed_update(bot, update(42, "/tools", 2))
    await dp.feed_update(bot, update(42, "/reset", 3))
    out = replies(session)
    assert out[0] == "#1: likes tea"
    assert "web_search" in out[1] and "set_reminder" in out[1]
    assert out[2].startswith("History cleared")
