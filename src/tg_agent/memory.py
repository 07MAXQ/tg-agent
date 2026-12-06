from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id);
CREATE TABLE IF NOT EXISTS facts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reminders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    due_at TEXT NOT NULL,
    done INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_reminders_due ON reminders(done, due_at);
"""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class Fact:
    id: int
    text: str


@dataclass
class Reminder:
    id: int
    chat_id: int
    text: str
    due_at: datetime


class Memory:
    """SQLite-backed storage for chat history, long-term facts and reminders."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        self._db: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.path)
        await self._db.executescript(SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    @property
    def db(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("Memory is not connected")
        return self._db

    async def add_message(self, chat_id: int, role: str, content: str) -> None:
        await self.db.execute(
            "INSERT INTO messages(chat_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (chat_id, role, json.dumps(content, ensure_ascii=False), utcnow().isoformat()),
        )
        await self.db.commit()

    async def history(self, chat_id: int, limit: int) -> list[dict[str, Any]]:
        cur = await self.db.execute(
            "SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
            (chat_id, limit),
        )
        rows = await cur.fetchall()
        msgs = [{"role": role, "content": json.loads(content)} for role, content in reversed(rows)]
        while msgs and msgs[0]["role"] != "user":
            msgs.pop(0)
        return msgs

    async def clear_history(self, chat_id: int) -> None:
        await self.db.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
        await self.db.commit()

    async def add_fact(self, chat_id: int, text: str) -> int:
        cur = await self.db.execute(
            "INSERT INTO facts(chat_id, text, created_at) VALUES (?, ?, ?)",
            (chat_id, text.strip(), utcnow().isoformat()),
        )
        await self.db.commit()
        return int(cur.lastrowid)

    async def facts(self, chat_id: int) -> list[Fact]:
        cur = await self.db.execute("SELECT id, text FROM facts WHERE chat_id = ? ORDER BY id", (chat_id,))
        return [Fact(id=r[0], text=r[1]) for r in await cur.fetchall()]

    async def delete_fact(self, chat_id: int, fact_id: int) -> bool:
        cur = await self.db.execute("DELETE FROM facts WHERE chat_id = ? AND id = ?", (chat_id, fact_id))
        await self.db.commit()
        return cur.rowcount > 0

    async def clear_facts(self, chat_id: int) -> None:
        await self.db.execute("DELETE FROM facts WHERE chat_id = ?", (chat_id,))
        await self.db.commit()

    async def add_reminder(self, chat_id: int, text: str, due_at: datetime) -> int:
        cur = await self.db.execute(
            "INSERT INTO reminders(chat_id, text, due_at) VALUES (?, ?, ?)",
            (chat_id, text, due_at.astimezone(timezone.utc).isoformat()),
        )
        await self.db.commit()
        return int(cur.lastrowid)

    async def reminders(self, chat_id: int) -> list[Reminder]:
        cur = await self.db.execute(
            "SELECT id, chat_id, text, due_at FROM reminders WHERE chat_id = ? AND done = 0 ORDER BY due_at",
            (chat_id,),
        )
        return [Reminder(r[0], r[1], r[2], datetime.fromisoformat(r[3])) for r in await cur.fetchall()]

    async def due_reminders(self, now: datetime | None = None) -> list[Reminder]:
        now = (now or utcnow()).astimezone(timezone.utc)
        cur = await self.db.execute(
            "SELECT id, chat_id, text, due_at FROM reminders WHERE done = 0 AND due_at <= ? ORDER BY due_at",
            (now.isoformat(),),
        )
        return [Reminder(r[0], r[1], r[2], datetime.fromisoformat(r[3])) for r in await cur.fetchall()]

    async def complete_reminder(self, reminder_id: int) -> None:
        await self.db.execute("UPDATE reminders SET done = 1 WHERE id = ?", (reminder_id,))
        await self.db.commit()

    async def cancel_reminder(self, chat_id: int, reminder_id: int) -> bool:
        cur = await self.db.execute(
            "UPDATE reminders SET done = 1 WHERE chat_id = ? AND id = ? AND done = 0", (chat_id, reminder_id)
        )
        await self.db.commit()
        return cur.rowcount > 0
