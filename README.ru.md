# tg-agent

**Персональный ИИ-агент в Telegram, который работает на вашем сервере.** У него есть память, поиск в интернете, работа с файлами, напоминания и инструменты [MCP](https://modelcontextprotocol.io). Подходит любая LLM с OpenAI-совместимым API: OpenAI, OpenRouter, Ollama, LM Studio, vLLM и т. д. Запускается одной командой `docker compose up`.

[English version](README.md)

## Возможности

- **Любая LLM**: OpenAI, OpenRouter, Ollama, локальные модели. Подойдёт любая, которая поддерживает OpenAI Chat Completions API и вызов инструментов.
- **Долгосрочная память**: агент сохраняет факты о вас (инструмент `remember`) и учитывает их в каждом диалоге. История хранится в SQLite.
- **Интернет**: поиск через встроенный приватный [SearXNG](https://github.com/searxng/searxng) и чтение веб-страниц.
- **Файлы**: отправьте боту документ, и агент сможет его прочитать. Он также умеет создавать файлы, а скачать их можно командой `/get`.
- **Напоминания**: напишите «напомни позвонить маме через 2 часа», и агент пришлёт сообщение в нужное время.
- **MCP**: можно подключить любой MCP-сервер (GitHub, файловая система, базы данных, браузер...) через `mcp.json` в формате Claude Desktop.
- **Приватность**: писать боту могут только пользователи, чьи Telegram id указаны в `ALLOWED_USERS`. Все данные остаются на вашем сервере.

## Быстрый старт

```bash
git clone https://github.com/07MAXQ/tg-agent && cd tg-agent
cp .env.example .env    # укажите TELEGRAM_BOT_TOKEN, LLM_API_KEY, LLM_MODEL, ALLOWED_USERS
docker compose up -d --build
```

1. Создайте бота через [@BotFather](https://t.me/BotFather) и скопируйте токен.
2. Запустите бота и отправьте ему `/id`, чтобы узнать свой Telegram id. Впишите его в `ALLOWED_USERS` и выполните `docker compose up -d`.
3. Общайтесь.

### Провайдеры LLM

| Провайдер | `LLM_BASE_URL` | Пример `LLM_MODEL` |
|---|---|---|
| OpenAI | *(пусто)* | `gpt-4o-mini` |
| OpenRouter | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini` |
| Ollama (на хосте) | `http://host.docker.internal:11434/v1` | `qwen2.5:7b` |
| LM Studio | `http://host.docker.internal:1234/v1` | загруженная модель |

Модель должна поддерживать вызов инструментов (function calling).

## Команды

| Команда | Описание |
|---|---|
| `/reset` | Очистить историю диалога (факты сохраняются) |
| `/memory`, `/forget_all` | Показать / удалить сохранённые факты |
| `/reminders` | Активные напоминания |
| `/files`, `/get <путь>` | Показать список файлов / скачать файл |
| `/tools` | Доступные инструменты |
| `/id` | Ваш Telegram id |

## MCP-серверы

Выполните `cp mcp.json.example mcp.json`. Затем раскомментируйте строку с volume для `mcp.json` в `docker-compose.yml`, добавьте `MCP_CONFIG=/app/mcp.json` в `.env` и перезапустите бота. В образе уже есть Node.js (`npx`) и `uv` (`uvx`). Каждый инструмент MCP-сервера будет доступен агенту под именем `<сервер>__<инструмент>`.

Все настройки описаны в [README.md](README.md#configuration).

## Лицензия

MIT
