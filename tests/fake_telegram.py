"""Tiny in-process stand-in for the Telegram Bot API, enough to drive the bot in tests."""

from __future__ import annotations

import asyncio
import time
from typing import Any

from aiohttp import web

# Newer aiogram versions require these in the getMe answer.
BOT_FLAGS = (
    "can_join_groups",
    "can_read_all_group_messages",
    "supports_guest_queries",
    "supports_inline_queries",
    "needs_inline_query_location",
    "can_connect_to_business",
    "has_main_web_app",
    "has_topics_enabled",
    "allows_users_to_create_topics",
    "has_topic_sidebar",
    "can_manage_bots",
    "supports_join_request_queries",
)


class FakeTelegram:
    def __init__(self) -> None:
        self.updates: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.sent: list[dict[str, Any]] = []
        self.files: dict[str, bytes] = {}
        self._ids = 0
        self._runner: web.AppRunner | None = None
        self.url = ""

    def _next(self) -> int:
        self._ids += 1
        return self._ids

    async def start(self, port: int = 0) -> str:
        app = web.Application(client_max_size=50 * 1024 * 1024)
        app.router.add_post("/bot{token}/{method}", self._method)
        app.router.add_get("/file/bot{token}/{path:.*}", self._file)
        self._runner = web.AppRunner(app)
        await self._runner.setup()
        site = web.TCPSite(self._runner, "127.0.0.1", port)
        await site.start()
        self.url = f"http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}"
        return self.url

    async def stop(self) -> None:
        if self._runner:
            await self._runner.cleanup()

    def _message(self, user_id: int, **extra: Any) -> dict[str, Any]:
        return {
            "update_id": self._next(),
            "message": {
                "message_id": self._next(),
                "date": int(time.time()),
                "chat": {"id": user_id, "type": "private"},
                "from": {"id": user_id, "is_bot": False, "first_name": "Tester"},
                **extra,
            },
        }

    def push_text(self, user_id: int, text: str) -> None:
        extra: dict[str, Any] = {"text": text}
        if text.startswith("/"):
            extra["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        self.updates.put_nowait(self._message(user_id, **extra))

    def push_document(self, user_id: int, name: str, content: bytes, caption: str | None = None) -> None:
        file_id = f"file{self._next()}"
        self.files[file_id] = content
        doc = {"file_id": file_id, "file_unique_id": file_id, "file_name": name, "file_size": len(content)}
        extra: dict[str, Any] = {"document": doc}
        if caption:
            extra["caption"] = caption
        self.updates.put_nowait(self._message(user_id, **extra))

    async def wait_sent(self, count: int, timeout: float = 30, method: str = "sendMessage") -> list[dict[str, Any]]:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            found = [m for m in self.sent if m["method"] in (method, "sendDocument")]
            if len(found) >= count:
                return found
            await asyncio.sleep(0.05)
        raise TimeoutError(f"expected {count} messages, got {self.sent}")

    async def _file(self, request: web.Request) -> web.Response:
        return web.Response(body=self.files[request.match_info["path"]])

    async def _method(self, request: web.Request) -> web.Response:
        method = request.match_info["method"]
        data = dict(await request.post())
        result: Any = True
        if method == "getMe":
            result = {"id": 1, "is_bot": True, "first_name": "Test", "username": "test_bot"}
            result.update(dict.fromkeys(BOT_FLAGS, False))
        elif method == "getUpdates":
            result = []
            try:
                result.append(await asyncio.wait_for(self.updates.get(), timeout=0.3))
                while not self.updates.empty():
                    result.append(self.updates.get_nowait())
            except asyncio.TimeoutError:
                pass
        elif method == "getFile":
            result = {"file_id": data["file_id"], "file_unique_id": data["file_id"], "file_path": data["file_id"]}
        elif method in ("sendMessage", "sendDocument"):
            record: dict[str, Any] = {"method": method, "chat_id": int(data["chat_id"])}
            result = {
                "message_id": self._next(),
                "date": int(time.time()),
                "chat": {"id": int(data["chat_id"]), "type": "private"},
            }
            if method == "sendMessage":
                record.update(text=data["text"], parse_mode=data.get("parse_mode"))
                result["text"] = data["text"]
            else:
                upload = data["document"]
                if isinstance(upload, str) and upload.startswith("attach://"):
                    upload = data[upload.removeprefix("attach://")]
                record.update(file_name=upload.filename, content=upload.file.read())
                result["document"] = {"file_id": "out", "file_unique_id": "out", "file_name": upload.filename}
            self.sent.append(record)
        return web.json_response({"ok": True, "result": result})
