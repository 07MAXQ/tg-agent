from datetime import timedelta

from tg_agent.memory import utcnow


async def test_history_order_and_limit(memory):
    for i in range(5):
        await memory.add_message(1, "user", f"q{i}")
        await memory.add_message(1, "assistant", f"a{i}")
    hist = await memory.history(1, limit=4)
    assert [m["content"] for m in hist] == ["q3", "a3", "q4", "a4"]
    assert await memory.history(2, limit=10) == []


async def test_history_starts_with_user(memory):
    await memory.add_message(1, "user", "q0")
    await memory.add_message(1, "assistant", "a0")
    await memory.add_message(1, "user", "q1")
    hist = await memory.history(1, limit=2)
    assert hist[0]["role"] == "user" and hist[0]["content"] == "q1"


async def test_facts_and_reset(memory):
    fid = await memory.add_fact(1, "Name is Max")
    assert [f.text for f in await memory.facts(1)] == ["Name is Max"]
    await memory.clear_history(1)
    assert await memory.facts(1)
    assert await memory.delete_fact(1, fid)
    assert not await memory.facts(1)


async def test_reminders(memory):
    past = await memory.add_reminder(1, "past", utcnow() - timedelta(minutes=1))
    await memory.add_reminder(1, "future", utcnow() + timedelta(hours=1))
    due = await memory.due_reminders()
    assert [r.id for r in due] == [past]
    await memory.complete_reminder(past)
    assert await memory.due_reminders() == []
    assert len(await memory.reminders(1)) == 1
