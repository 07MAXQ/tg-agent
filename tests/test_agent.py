from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

from tg_agent.agent import Agent, AgentConfig
from tg_agent.tools.base import ToolRegistry
from tg_agent.tools.builtin import builtin_tools


class FakeLLM:
    """Mimics openai.AsyncOpenAI().chat.completions.create with scripted replies."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []
        self.chat = NS(completions=NS(create=self.create))

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        return NS(choices=[NS(message=self.replies.pop(0))])


def text(content):
    return NS(content=content, tool_calls=None)


def call(name, arguments, id="c1"):
    return NS(content=None, tool_calls=[NS(id=id, function=NS(name=name, arguments=arguments))])


def make_agent(llm, memory, tmp_path, **kw):
    reg = ToolRegistry()
    reg.register(*builtin_tools())
    cfg = AgentConfig(model="m", system_prompt="SYS", workspace=tmp_path, tz=ZoneInfo("UTC"), **kw)
    return Agent(llm, reg, memory, cfg)


async def test_plain_answer_saved_to_history(memory, tmp_path):
    llm = FakeLLM([text("Hi!")])
    agent = make_agent(llm, memory, tmp_path)
    assert await agent.run(1, 1, "hello") == "Hi!"
    sent = llm.calls[0]
    assert sent["messages"][0]["role"] == "system" and "SYS" in sent["messages"][0]["content"]
    assert sent["messages"][-1] == {"role": "user", "content": "hello"}
    assert sent["tools"]
    assert [m["content"] for m in await memory.history(1, 10)] == ["hello", "Hi!"]


async def test_tool_loop_and_facts_in_prompt(memory, tmp_path):
    llm = FakeLLM([call("remember", '{"fact": "name is Max"}'), text("Got it, Max.")])
    agent = make_agent(llm, memory, tmp_path)
    seen = []

    async def on_tool(name, args):
        seen.append(name)

    assert await agent.run(1, 1, "I'm Max", on_tool=on_tool) == "Got it, Max."
    assert seen == ["remember"]
    second = llm.calls[1]["messages"]
    assert second[-2]["tool_calls"][0]["function"]["name"] == "remember"
    assert second[-1] == {"role": "tool", "tool_call_id": "c1", "content": "Saved fact #1."}

    llm.replies.append(text("ok"))
    await agent.run(1, 1, "next")
    assert "name is Max" in llm.calls[2]["messages"][0]["content"]
    # tool messages are not persisted, only the final exchange
    assert [m["role"] for m in await memory.history(1, 10)] == ["user", "assistant", "user", "assistant"]


async def test_tool_round_limit(memory, tmp_path):
    llm = FakeLLM([call("get_current_time", "{}", id=f"c{i}") for i in range(3)])
    agent = make_agent(llm, memory, tmp_path, max_tool_rounds=2)
    assert "limit" in await agent.run(1, 1, "loop")
    assert len(llm.calls) == 3
