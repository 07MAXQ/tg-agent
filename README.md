# tg-agent

Personal AI agent in Telegram that runs on your own server. You write to it like in a normal chat and it searches the web, reads pages, remembers facts about you, works with files and sets reminders. Works with any model that has an OpenAI-compatible API: OpenAI, OpenRouter, Ollama, LM Studio.

[Русская версия](README.ru.md)

<img src="docs/images/chat.png" width="420" alt="Chat example">

## What it can do

- Works with any model that has an OpenAI-compatible API and tool calling.
- Remembers facts about you between chats. History and facts are stored in SQLite.
- Searches the web through its own SearXNG (started next to it by compose) and opens pages by link.
- Reads documents you send and creates files itself. Download a file with `/get`.
- Sets reminders: "remind me in 2 hours to call mom".
- Connects MCP servers through `mcp.json`, same format as Claude Desktop.
- Answers only to people whose Telegram id is in `ALLOWED_USERS`.

## Install

You need a server or a computer with Docker.

**1. Create a bot.** Send `/newbot` to [@BotFather](https://t.me/BotFather), pick a name and copy the token.

**2. Get a model key.** For example from [OpenRouter](https://openrouter.ai/keys) or OpenAI. With Ollama you don't need a key.

**3. Download the project and fill in `.env`.**

```bash
git clone https://github.com/07MAXQ/tg-agent
cd tg-agent
cp .env.example .env
```

Open `.env` and set at least these three lines:

```
TELEGRAM_BOT_TOKEN=123456:ABC...
LLM_API_KEY=sk-...
LLM_MODEL=gpt-4o-mini
```

**4. Start it.**

```bash
docker compose up -d --build
```

**5. Find your id and close the bot for strangers.** Send `/id` to the bot, it replies with a number. Put it into `.env`:

```
ALLOWED_USERS=123456789
```

and restart: `docker compose up -d`. While `ALLOWED_USERS` is empty anyone can write to the bot and spend your model money.

Logs: `docker compose logs -f tg-agent`.

### Which model to set

| Where | `LLM_BASE_URL` | `LLM_MODEL` |
|---|---|---|
| OpenAI | empty | `gpt-4o-mini` |
| OpenRouter | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini` |
| Ollama on the same machine | `http://host.docker.internal:11434/v1` | `qwen2.5:7b` |
| LM Studio | `http://host.docker.internal:1234/v1` | name of the loaded model |

For Ollama put anything into `LLM_API_KEY`, for example `ollama`. Small local models (3b and less) are not great with tools, 7b and up is better.

### Without Docker

You need Python 3.10 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
cp .env.example .env
.venv/bin/tg-agent
```

Without `SEARXNG_URL` search goes through DuckDuckGo. From datacenter servers it often returns a captcha, so it is better to run SearXNG.

## Commands

<img src="docs/images/files.png" width="420" alt="Commands and files">

| Command | What it does |
|---|---|
| `/start`, `/help` | Help |
| `/reset` | Clear chat history. Facts stay |
| `/memory` | What the bot remembers about you |
| `/forget_all` | Delete all facts |
| `/reminders` | List of reminders |
| `/files` | Your files |
| `/get <path>` | Download a file |
| `/tools` | List of tools |
| `/id` | Your Telegram id |

## MCP servers

```bash
cp mcp.json.example mcp.json
```

Then:

1. Put your servers into `mcp.json`.
2. In `docker-compose.yml` uncomment the line `- ./mcp.json:/app/mcp.json:ro`.
3. Add `MCP_CONFIG=/app/mcp.json` to `.env`.
4. Restart: `docker compose up -d`.

The image already has Node.js (`npx`) and `uv` (`uvx`), so most servers start right away. The agent sees the tools as `<server>__<tool>`, check with `/tools`. If a server fails to start, the bot writes it to the log and keeps working without it.

## All settings

| Variable | Default | What for |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | none, required | Token from @BotFather |
| `ALLOWED_USERS` | empty, lets everyone in | Telegram ids separated by commas |
| `LLM_BASE_URL` | OpenAI | Model API address |
| `LLM_API_KEY` | none | API key |
| `LLM_MODEL` | none, required | Model name |
| `LLM_TEMPERATURE` | provider default | Temperature |
| `TIMEZONE` | `UTC` | Timezone for time and reminders |
| `SYSTEM_PROMPT` | built-in | Your own rules for the agent |
| `HISTORY_LIMIT` | `30` | How many last messages go to the model |
| `MAX_TOOL_ROUNDS` | `8` | How many tool rounds the agent can do per message |
| `MCP_CONFIG` | none | Path to `mcp.json` |
| `SEARXNG_URL` | set in compose | SearXNG address. If empty, search goes through DuckDuckGo |
| `DATA_DIR` | `data` | Where the database and files are stored |
| `TELEGRAM_API_URL` | none | Address of your own Bot API server, if you have one |

## Your own tool

```python
from tg_agent.tools import tool


@tool(
    "weather",
    "Get weather for a city",
    {
        "type": "object",
        "properties": {"city": {"type": "string"}},
        "required": ["city"],
    },
)
async def weather(ctx, args):
    return f"It's sunny in {args['city']}"
```

Register it in `src/tg_agent/__main__.py` with `registry.register(weather)`. Or make an MCP server, then you don't have to touch the bot code.

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

In tests Telegram is replaced with a local stub (`tests/fake_telegram.py`), so no token is needed.

## What's next

- voice messages
- images
- scheduled tasks ("send me news every morning")
- group chats

## License

MIT
