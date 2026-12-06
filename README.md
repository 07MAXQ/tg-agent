# tg-agent

**Self-hosted AI agent in Telegram.** Memory, web search, files, reminders and [MCP](https://modelcontextprotocol.io) tools, powered by any OpenAI-compatible LLM (OpenAI, OpenRouter, Ollama, LM Studio, vLLM...). Starts with one `docker compose up`.

[Русская версия](README.ru.md)

## Features

- **Any LLM**: OpenAI, OpenRouter, Ollama, local models. Anything that speaks the OpenAI Chat Completions API with tool calling.
- **Long-term memory**: the agent saves facts about you (`remember`) and sees them in every conversation. Chat history is stored in SQLite.
- **Web**: search via a bundled private [SearXNG](https://github.com/searxng/searxng) instance, plus reading web pages.
- **Files**: send a document to the bot and the agent can read it. It can also create files, and you download them with `/get`.
- **Reminders**: "remind me to call mom in 2 hours" sends you a Telegram message on time.
- **MCP**: plug in any MCP server (GitHub, filesystem, databases, browsers...) with a Claude-Desktop-style `mcp.json`.
- **Private by default**: only the Telegram ids in `ALLOWED_USERS` can talk to it. Your data stays on your server.

## Quick start

```bash
git clone https://github.com/07MAXQ/tg-agent && cd tg-agent
cp .env.example .env    # set TELEGRAM_BOT_TOKEN, LLM_API_KEY, LLM_MODEL, ALLOWED_USERS
docker compose up -d --build
```

1. Create a bot with [@BotFather](https://t.me/BotFather) and copy the token.
2. Start the bot and send `/id` to learn your Telegram id. Put it into `ALLOWED_USERS`, then run `docker compose up -d`.
3. Chat.

### LLM providers

| Provider | `LLM_BASE_URL` | `LLM_MODEL` example |
|---|---|---|
| OpenAI | *(empty)* | `gpt-4o-mini` |
| OpenRouter | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini`, `anthropic/claude-3.5-sonnet` |
| Ollama (on host) | `http://host.docker.internal:11434/v1` | `qwen2.5:7b`, `llama3.1` |
| LM Studio | `http://host.docker.internal:1234/v1` | your loaded model |

The model must support tool or function calling.

### Without Docker

```bash
pip install -e .
cp .env.example .env   # also set SEARXNG_URL, or web_search falls back to DuckDuckGo
tg-agent
```

## Commands

| Command | Description |
|---|---|
| `/reset` | Clear conversation history (facts are kept) |
| `/memory`, `/forget_all` | Show / delete saved facts |
| `/reminders` | Pending reminders |
| `/files`, `/get <path>` | List / download workspace files |
| `/tools` | Available tools (built-in + MCP) |
| `/id` | Your Telegram id |

## MCP servers

```bash
cp mcp.json.example mcp.json
```

Then uncomment the `mcp.json` volume in `docker-compose.yml`, set `MCP_CONFIG=/app/mcp.json` in `.env` and restart. The Docker image ships with Node.js (`npx`) and `uv` (`uvx`), so most servers work out of the box. Each MCP tool shows up as `<server>__<tool>`. `${VAR}` placeholders in `env` are expanded from the container environment. Remote servers are supported via `"url"`.

## Configuration

| Variable | Default | Description |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | — | Bot token from @BotFather (required) |
| `ALLOWED_USERS` | *(empty = everyone)* | Comma-separated Telegram user ids |
| `LLM_BASE_URL` | OpenAI | OpenAI-compatible endpoint |
| `LLM_API_KEY` | — | API key |
| `LLM_MODEL` | — | Model name (required) |
| `LLM_TEMPERATURE` | provider default | Sampling temperature |
| `TIMEZONE` | `UTC` | Used for time and reminders |
| `SYSTEM_PROMPT` | built-in | Custom personality / instructions |
| `HISTORY_LIMIT` | `30` | Messages of history sent to the LLM |
| `MAX_TOOL_ROUNDS` | `8` | Max tool-call rounds per message |
| `MCP_CONFIG` | — | Path to `mcp.json` |
| `SEARXNG_URL` | set in compose | SearXNG base URL; DuckDuckGo fallback if empty |
| `DATA_DIR` | `data` | SQLite DB and workspace location |

## Writing your own tool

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

Register it in `tg_agent/__main__.py` with `registry.register(weather)`, or expose it from an MCP server so no fork is needed.

## Development

```bash
pip install -e ".[dev]"
pytest && ruff check .
```

## Roadmap

- [ ] Voice messages (Whisper transcription)
- [ ] Images / vision
- [ ] Scheduled agent tasks ("every morning send me a news digest")
- [ ] Streaming responses
- [ ] Group chats

PRs welcome.

## License

MIT
