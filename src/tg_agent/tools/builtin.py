from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from bs4 import BeautifulSoup

from tg_agent.tools.base import Tool, ToolContext, tool

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
HTTP_TIMEOUT = 20.0
MAX_FILE_BYTES = 1_000_000


def _http() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=HTTP_TIMEOUT, follow_redirects=True, headers={"User-Agent": USER_AGENT})


def html_to_text(html: str) -> str:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.title.get_text(strip=True) if soup.title else ""
    for el in soup(["head", "script", "style", "noscript", "svg", "header", "footer", "nav", "form"]):
        el.decompose()
    lines = [ln.strip() for ln in soup.get_text("\n").splitlines()]
    body = "\n".join(ln for ln in lines if ln)
    return f"# {title}\n\n{body}" if title else body


@tool("get_current_time", "Get the current date and time in the user's timezone.")
async def get_current_time(ctx: ToolContext, args: dict) -> str:
    now = datetime.now(ctx.tz)
    return now.strftime(f"%Y-%m-%d %H:%M:%S %A ({ctx.tz.key})")


@tool(
    "fetch_url",
    "Download a web page and return its readable text.",
    {
        "type": "object",
        "properties": {
            "url": {"type": "string", "description": "http(s) URL"},
            "max_chars": {"type": "integer", "description": "Max characters to return", "default": 8000},
        },
        "required": ["url"],
    },
)
async def fetch_url(ctx: ToolContext, args: dict) -> str:
    url = str(args["url"])
    if urlparse(url).scheme not in ("http", "https"):
        return "Error: only http(s) URLs are supported"
    max_chars = int(args.get("max_chars") or 8000)
    async with _http() as client:
        resp = await client.get(url)
    resp.raise_for_status()
    ctype = resp.headers.get("content-type", "")
    text = html_to_text(resp.text) if "html" in ctype else resp.text
    return text[:max_chars]


def parse_ddg_results(html: str, limit: int) -> list[dict[str, str]]:
    soup = BeautifulSoup(html, "html.parser")
    results = []
    for res in soup.select(".result"):
        link = res.select_one("a.result__a")
        if link is None:
            continue
        href = link.get("href", "")
        if "uddg=" in href:
            href = unquote(parse_qs(urlparse(href).query).get("uddg", [href])[0])
        snippet = res.select_one(".result__snippet")
        results.append(
            {
                "title": link.get_text(strip=True),
                "url": href,
                "snippet": snippet.get_text(" ", strip=True) if snippet else "",
            }
        )
        if len(results) >= limit:
            break
    return results


class SearchError(RuntimeError):
    pass


async def search_searxng(base_url: str, query: str, limit: int) -> list[dict[str, str]]:
    async with _http() as client:
        resp = await client.get(f"{base_url.rstrip('/')}/search", params={"q": query, "format": "json"})
    resp.raise_for_status()
    return [
        {"title": r.get("title", ""), "url": r.get("url", ""), "snippet": r.get("content", "")}
        for r in resp.json().get("results", [])[:limit]
    ]


async def search_duckduckgo(query: str, limit: int) -> list[dict[str, str]]:
    async with _http() as client:
        resp = await client.post("https://html.duckduckgo.com/html/", data={"q": query})
    if resp.status_code == 202 or "anomaly" in resp.text[:20000].lower():
        raise SearchError("DuckDuckGo blocked the request (captcha). Set SEARXNG_URL for reliable search.")
    resp.raise_for_status()
    return parse_ddg_results(resp.text, limit)


def make_web_search(searxng_url: str | None = None) -> Tool:
    backend = "SearXNG" if searxng_url else "DuckDuckGo"

    @tool(
        "web_search",
        f"Search the web ({backend}). Returns titles, URLs and snippets.",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "max_results": {"type": "integer", "default": 5},
            },
            "required": ["query"],
        },
    )
    async def web_search(ctx: ToolContext, args: dict) -> str:
        query, limit = str(args["query"]), min(int(args.get("max_results") or 5), 10)
        if searxng_url:
            results = await search_searxng(searxng_url, query, limit)
        else:
            results = await search_duckduckgo(query, limit)
        if not results:
            return "No results."
        return "\n\n".join(f"{i}. {r['title']}\n{r['url']}\n{r['snippet']}" for i, r in enumerate(results, 1))

    return web_search


@tool(
    "remember",
    "Save a long-term fact about the user or their tasks. Facts are shown to you in every conversation.",
    {"type": "object", "properties": {"fact": {"type": "string"}}, "required": ["fact"]},
)
async def remember(ctx: ToolContext, args: dict) -> str:
    fact_id = await ctx.memory.add_fact(ctx.chat_id, str(args["fact"]))
    return f"Saved fact #{fact_id}."


@tool(
    "forget",
    "Delete a saved fact by its id.",
    {"type": "object", "properties": {"fact_id": {"type": "integer"}}, "required": ["fact_id"]},
)
async def forget(ctx: ToolContext, args: dict) -> str:
    ok = await ctx.memory.delete_fact(ctx.chat_id, int(args["fact_id"]))
    return "Deleted." if ok else "No such fact."


def resolve_in_workspace(workspace: Path, rel: str) -> Path:
    root = workspace.resolve()
    path = (root / rel.lstrip("/")).resolve()
    if path != root and root not in path.parents:
        raise ValueError("path escapes the workspace")
    return path


def chat_workspace(ctx: ToolContext) -> Path:
    ws = ctx.workspace / str(ctx.chat_id)
    ws.mkdir(parents=True, exist_ok=True)
    return ws


@tool(
    "list_files",
    "List files in the chat workspace (files the user uploaded or you created).",
    {"type": "object", "properties": {"path": {"type": "string", "default": "."}}},
)
async def list_files(ctx: ToolContext, args: dict) -> str:
    ws = chat_workspace(ctx)
    base = resolve_in_workspace(ws, str(args.get("path") or "."))
    if not base.exists():
        return "Not found."
    entries = sorted(base.rglob("*")) if base.is_dir() else [base]
    lines = [f"{p.relative_to(ws)}{'/' if p.is_dir() else f'  ({p.stat().st_size} bytes)'}" for p in entries[:200]]
    return "\n".join(lines) or "Workspace is empty."


@tool(
    "read_file",
    "Read a text file from the chat workspace.",
    {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]},
)
async def read_file(ctx: ToolContext, args: dict) -> str:
    path = resolve_in_workspace(chat_workspace(ctx), str(args["path"]))
    if not path.is_file():
        return "Not found."
    data = path.read_bytes()[:MAX_FILE_BYTES]
    return data.decode("utf-8", errors="replace")


@tool(
    "write_file",
    "Create or overwrite a text file in the chat workspace. The user can request it with /files.",
    {
        "type": "object",
        "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
        "required": ["path", "content"],
    },
)
async def write_file(ctx: ToolContext, args: dict) -> str:
    path = resolve_in_workspace(chat_workspace(ctx), str(args["path"]))
    content = str(args["content"])
    if len(content.encode()) > MAX_FILE_BYTES:
        return "Error: file is too large"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return f"Wrote {path.relative_to(chat_workspace(ctx))}."


def parse_due(ctx: ToolContext, args: dict) -> datetime:
    if args.get("in_minutes") is not None:
        return datetime.now(ctx.tz) + timedelta(minutes=float(args["in_minutes"]))
    if args.get("at"):
        due = datetime.fromisoformat(str(args["at"]))
        return due if due.tzinfo else due.replace(tzinfo=ctx.tz)
    raise ValueError("either `at` or `in_minutes` is required")


@tool(
    "set_reminder",
    "Schedule a reminder message to the user. Use `in_minutes` for relative time or `at` for exact time.",
    {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "What to remind about"},
            "in_minutes": {"type": "number", "description": "Minutes from now"},
            "at": {"type": "string", "description": "ISO datetime, e.g. 2025-01-31T09:00 (user's timezone)"},
        },
        "required": ["text"],
    },
)
async def set_reminder(ctx: ToolContext, args: dict) -> str:
    due = parse_due(ctx, args)
    rid = await ctx.memory.add_reminder(ctx.chat_id, str(args["text"]), due)
    return f"Reminder #{rid} set for {due.astimezone(ctx.tz):%Y-%m-%d %H:%M} ({ctx.tz.key})."


@tool("list_reminders", "List pending reminders.")
async def list_reminders(ctx: ToolContext, args: dict) -> str:
    items = await ctx.memory.reminders(ctx.chat_id)
    if not items:
        return "No pending reminders."
    return "\n".join(f"#{r.id} {r.due_at.astimezone(ctx.tz):%Y-%m-%d %H:%M} — {r.text}" for r in items)


@tool(
    "cancel_reminder",
    "Cancel a pending reminder by id.",
    {"type": "object", "properties": {"reminder_id": {"type": "integer"}}, "required": ["reminder_id"]},
)
async def cancel_reminder(ctx: ToolContext, args: dict) -> str:
    ok = await ctx.memory.cancel_reminder(ctx.chat_id, int(args["reminder_id"]))
    return "Cancelled." if ok else "No such pending reminder."


def builtin_tools(searxng_url: str | None = None) -> list[Tool]:
    return [get_current_time, make_web_search(searxng_url), *_STATIC_TOOLS]


_STATIC_TOOLS: list[Tool] = [
    fetch_url,
    remember,
    forget,
    list_files,
    read_file,
    write_file,
    set_reminder,
    list_reminders,
    cancel_reminder,
]
