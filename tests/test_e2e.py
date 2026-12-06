"""Whole app through real polling: fake Telegram API on one side, fake OpenAI-compatible API on the other."""

import asyncio
import contextlib
import json

from aiohttp import web

from tests.fake_telegram import FakeTelegram
from tg_agent.__main__ import run
from tg_agent.config import Settings

USER = 42


class FakeLLMServer:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []
        self._runner = None

    async def start(self) -> str:
        app = web.Application()
        app.router.add_post("/v1/chat/completions", self._complete)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", 0)
        await site.start()
        return f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}/v1"

    async def stop(self) -> None:
        await self._runner.cleanup()

    async def _complete(self, request: web.Request) -> web.Response:
        self.requests.append(await request.json())
        message = {"role": "assistant", **self.replies.pop(0)}
        body = {
            "id": "x",
            "object": "chat.completion",
            "created": 0,
            "model": "m",
            "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        }
        return web.json_response(body)


def tool_call(name, args):
    call = {"id": "c1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
    return {"content": None, "tool_calls": [call]}


async def test_full_flow(tmp_path):
    tg = FakeTelegram()
    llm = FakeLLMServer(
        [
            tool_call("write_file", {"path": "notes/todo.md", "content": "buy bread"}),
            {"content": "Saved **notes/todo.md**"},
            {"content": "Profit is 85000"},
        ]
    )
    settings = Settings(
        telegram_token="1:test",
        llm_api_key="k",
        llm_model="m",
        llm_base_url=await llm.start(),
        allowed_users={USER},
        data_dir=tmp_path,
        telegram_api_url=await tg.start(),
    )
    app = asyncio.create_task(run(settings, handle_signals=False))
    try:
        tg.push_text(USER, "/start")
        assert "/reset" in (await tg.wait_sent(1))[-1]["text"]

        tg.push_text(7, "hi")
        assert "Access denied" in (await tg.wait_sent(2))[-1]["text"]

        tg.push_text(USER, "make a todo file")
        assert (await tg.wait_sent(3))[-1]["text"] == "Saved <b>notes/todo.md</b>"
        assert (tmp_path / "workspace" / str(USER) / "notes" / "todo.md").read_text() == "buy bread"

        tg.push_text(USER, "/get notes/todo.md")
        doc = (await tg.wait_sent(4))[-1]
        assert doc["file_name"] == "todo.md" and doc["content"] == b"buy bread"

        tg.push_text(USER, "/get ../../tg_agent.db")
        assert (await tg.wait_sent(5))[-1]["text"] == "File not found."

        tg.push_document(USER, "report.txt", b"Revenue 125000, costs 40000", caption="What is the profit?")
        assert (await tg.wait_sent(6))[-1]["text"] == "Profit is 85000"
        prompt = llm.requests[-1]["messages"][-1]["content"]
        assert "uploads/report.txt" in prompt and "Revenue 125000" in prompt and "What is the profit?" in prompt
    finally:
        app.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await app
        await llm.stop()
        await tg.stop()
