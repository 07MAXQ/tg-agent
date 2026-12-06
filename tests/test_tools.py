import pytest

from tg_agent.tools.base import ToolRegistry, safe_tool_name, tool
from tg_agent.tools.builtin import (
    builtin_tools,
    html_to_text,
    parse_ddg_results,
    resolve_in_workspace,
)


def by_name(name):
    return next(t for t in builtin_tools() if t.name == name)


async def test_registry_calls_and_errors(ctx):
    @tool("echo", "Echo", {"type": "object", "properties": {"x": {"type": "string"}}})
    async def echo(ctx, args):
        return args["x"]

    @tool("boom", "Fails")
    async def boom(ctx, args):
        raise RuntimeError("nope")

    reg = ToolRegistry()
    reg.register(echo, boom)
    assert await reg.call("echo", '{"x": "hi"}', ctx) == "hi"
    assert "unknown tool" in await reg.call("missing", "{}", ctx)
    assert "invalid JSON" in await reg.call("echo", "{bad", ctx)
    assert "RuntimeError: nope" in await reg.call("boom", None, ctx)
    assert reg.schemas()[0]["function"]["name"] == "echo"
    with pytest.raises(ValueError):
        reg.register(echo)


def test_builtin_schemas_are_valid():
    reg = ToolRegistry()
    reg.register(*builtin_tools())
    for s in reg.schemas():
        assert s["type"] == "function"
        assert s["function"]["parameters"]["type"] == "object"


def test_safe_tool_name():
    assert safe_tool_name("fs/read file") == "fs_read_file"
    assert len(safe_tool_name("x" * 100)) == 64


def test_workspace_escape(tmp_path):
    assert resolve_in_workspace(tmp_path, "a/b.txt") == (tmp_path / "a/b.txt").resolve()
    assert resolve_in_workspace(tmp_path, "/abs.txt") == (tmp_path / "abs.txt").resolve()
    with pytest.raises(ValueError):
        resolve_in_workspace(tmp_path, "../etc/passwd")


async def test_file_tools_roundtrip(ctx):
    assert "Wrote" in await by_name("write_file").handler(ctx, {"path": "notes/a.md", "content": "hello"})
    assert await by_name("read_file").handler(ctx, {"path": "notes/a.md"}) == "hello"
    assert "notes/a.md" in await by_name("list_files").handler(ctx, {})
    assert await by_name("read_file").handler(ctx, {"path": "nope.txt"}) == "Not found."


async def test_memory_tools(ctx):
    assert "#1" in await by_name("remember").handler(ctx, {"fact": "likes tea"})
    assert [f.text for f in await ctx.memory.facts(1)] == ["likes tea"]
    assert await by_name("forget").handler(ctx, {"fact_id": 1}) == "Deleted."


async def test_reminder_tools(ctx):
    out = await by_name("set_reminder").handler(ctx, {"text": "call mom", "in_minutes": 30})
    assert "Reminder #1" in out and "Europe/Moscow" in out
    await by_name("set_reminder").handler(ctx, {"text": "standup", "at": "2099-01-01T09:00"})
    listed = await by_name("list_reminders").handler(ctx, {})
    assert "call mom" in listed and "2099-01-01 09:00" in listed
    assert await by_name("cancel_reminder").handler(ctx, {"reminder_id": 1}) == "Cancelled."
    with pytest.raises(ValueError):
        await by_name("set_reminder").handler(ctx, {"text": "x"})


async def test_time_tool(ctx):
    assert "Europe/Moscow" in await by_name("get_current_time").handler(ctx, {})


def test_html_to_text():
    html = "<html><head><title>T</title><script>x()</script></head><body><p>Hello</p><p> world </p></body></html>"
    assert html_to_text(html) == "# T\n\nHello\nworld"


def test_parse_ddg_results():
    html = """
    <div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fa&rut=1">Ex</a>
    <a class="result__snippet">Snippet <b>text</b></a></div>
    <div class="result"><a class="result__a" href="https://b.org">B</a></div>
    """
    res = parse_ddg_results(html, 5)
    assert res[0] == {"title": "Ex", "url": "https://example.com/a", "snippet": "Snippet text"}
    assert res[1]["url"] == "https://b.org"
    assert len(parse_ddg_results(html, 1)) == 1


async def test_web_search_searxng(ctx, monkeypatch):
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/search" and request.url.params["format"] == "json"
        return httpx.Response(200, json={"results": [{"title": "A", "url": "https://a", "content": "aa"}]})

    from tg_agent.tools import builtin

    monkeypatch.setattr(builtin, "_http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    search = builtin.make_web_search("http://searx:8080/")
    assert "SearXNG" in search.description
    assert await search.handler(ctx, {"query": "q"}) == "1. A\nhttps://a\naa"


async def test_web_search_ddg_captcha(ctx, monkeypatch):
    import httpx

    from tg_agent.tools import builtin

    monkeypatch.setattr(
        builtin,
        "_http",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(202, text="anomaly"))),
    )
    with pytest.raises(builtin.SearchError):
        await builtin.make_web_search().handler(ctx, {"query": "q"})
