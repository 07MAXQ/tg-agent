from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from tg_agent.memory import Memory
from tg_agent.tools.base import ToolContext


@pytest.fixture
async def memory():
    mem = Memory(":memory:")
    await mem.connect()
    yield mem
    await mem.close()


@pytest.fixture
def ctx(memory: Memory, tmp_path: Path) -> ToolContext:
    return ToolContext(chat_id=1, user_id=1, memory=memory, workspace=tmp_path, tz=ZoneInfo("Europe/Moscow"))
