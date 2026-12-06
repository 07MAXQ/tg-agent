# tg-agent

Личный ИИ-агент в Telegram, который крутится на твоем сервере. Пишешь ему как в обычный чат, а он ищет в интернете, читает страницы, запоминает факты о тебе, работает с файлами и ставит напоминания. Модель любая с OpenAI-совместимым API: OpenAI, OpenRouter, Ollama, LM Studio.

[English version](README.md)

<img src="docs/images/chat.png" width="420" alt="Пример диалога">

## Что умеет

- Работает с любой моделью, у которой есть OpenAI-совместимый API и вызов инструментов (function calling).
- Помнит факты о тебе между диалогами. История и факты лежат в SQLite.
- Ищет в интернете через свой SearXNG (поднимается рядом в compose) и открывает страницы по ссылке.
- Читает документы, которые ты прислал, и сам создает файлы. Забрать файл можно командой `/get`.
- Ставит напоминания: "напомни через 2 часа позвонить маме".
- Подключает MCP-серверы через `mcp.json`, формат такой же, как в Claude Desktop.
- Отвечает только тем, чей Telegram id есть в `ALLOWED_USERS`.

## Установка

Нужен сервер или компьютер с Docker.

**1. Создай бота.** Напиши [@BotFather](https://t.me/BotFather) команду `/newbot`, придумай имя и скопируй токен.

**2. Возьми ключ модели.** Например на [OpenRouter](https://openrouter.ai/keys) или в OpenAI. Если есть Ollama, ключ не нужен.

**3. Скачай проект и заполни `.env`.**

```bash
git clone https://github.com/07MAXQ/tg-agent
cd tg-agent
cp .env.example .env
```

Открой `.env` и впиши минимум три строки:

```
TELEGRAM_BOT_TOKEN=123456:ABC...
LLM_API_KEY=sk-...
LLM_MODEL=gpt-4o-mini
```

**4. Запусти.**

```bash
docker compose up -d --build
```

**5. Узнай свой id и закрой бота от чужих.** Отправь боту `/id`, он ответит числом. Впиши его в `.env`:

```
ALLOWED_USERS=123456789
```

и перезапусти: `docker compose up -d`. Пока `ALLOWED_USERS` пустой, боту может писать кто угодно и тратить твои деньги на модель.

Логи смотреть так: `docker compose logs -f tg-agent`.

### Какую модель указать

| Где | `LLM_BASE_URL` | `LLM_MODEL` |
|---|---|---|
| OpenAI | пусто | `gpt-4o-mini` |
| OpenRouter | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini` |
| Ollama на этом же компьютере | `http://host.docker.internal:11434/v1` | `qwen2.5:7b` |
| LM Studio | `http://host.docker.internal:1234/v1` | имя загруженной модели |

Для Ollama в `LLM_API_KEY` можно написать что угодно, например `ollama`. Маленькие локальные модели (3b и меньше) с инструментами работают так себе, лучше брать от 7b.

### Без Docker

Нужен Python 3.10 или новее.

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
cp .env.example .env
.venv/bin/tg-agent
```

Без `SEARXNG_URL` поиск пойдет через DuckDuckGo. С серверов в дата-центрах он часто отдает капчу, так что лучше поднять SearXNG.

## Команды

<img src="docs/images/files.png" width="420" alt="Команды и файлы">

| Команда | Что делает |
|---|---|
| `/start`, `/help` | Справка |
| `/reset` | Очистить историю диалога. Факты остаются |
| `/memory` | Что бот про тебя помнит |
| `/forget_all` | Удалить все факты |
| `/reminders` | Список напоминаний |
| `/files` | Твои файлы |
| `/get <путь>` | Скачать файл |
| `/tools` | Список инструментов |
| `/id` | Твой Telegram id |

## MCP-серверы

```bash
cp mcp.json.example mcp.json
```

Потом:

1. Впиши свои серверы в `mcp.json`.
2. В `docker-compose.yml` раскомментируй строку `- ./mcp.json:/app/mcp.json:ro`.
3. В `.env` добавь `MCP_CONFIG=/app/mcp.json`.
4. Перезапусти: `docker compose up -d`.

В образе уже стоят Node.js (`npx`) и `uv` (`uvx`), так что большинство серверов заводится сразу. Инструменты видны агенту под именем `<сервер>__<инструмент>`, проверить можно командой `/tools`. Если какой-то сервер не запустился, бот напишет об этом в лог и продолжит работать без него.

## Все настройки

| Переменная | По умолчанию | Зачем |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | нет, обязательно | Токен от @BotFather |
| `ALLOWED_USERS` | пусто, пускает всех | Telegram id через запятую |
| `LLM_BASE_URL` | OpenAI | Адрес API модели |
| `LLM_API_KEY` | нет | Ключ API |
| `LLM_MODEL` | нет, обязательно | Имя модели |
| `LLM_TEMPERATURE` | как у провайдера | Температура |
| `TIMEZONE` | `UTC` | Часовой пояс для времени и напоминаний |
| `SYSTEM_PROMPT` | встроенный | Свой характер и правила для агента |
| `HISTORY_LIMIT` | `30` | Сколько последних сообщений уходит в модель |
| `MAX_TOOL_ROUNDS` | `8` | Сколько раз подряд агент может вызвать инструменты на одно сообщение |
| `MCP_CONFIG` | нет | Путь к `mcp.json` |
| `SEARXNG_URL` | задан в compose | Адрес SearXNG. Если пусто, поиск идет через DuckDuckGo |
| `DATA_DIR` | `data` | Где лежат база и файлы |
| `TELEGRAM_API_URL` | нет | Адрес своего Bot API сервера, если он есть |

## Свой инструмент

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

Зарегистрируй его в `src/tg_agent/__main__.py` через `registry.register(weather)`. Либо сделай MCP-сервер, тогда код бота трогать не надо.

## Разработка

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

В тестах Telegram заменен локальной заглушкой (`tests/fake_telegram.py`), так что токен для них не нужен.

## Что дальше

- голосовые сообщения
- картинки
- задачи по расписанию ("каждое утро присылай новости")
- групповые чаты

## Лицензия

MIT
