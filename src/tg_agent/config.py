from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_SYSTEM_PROMPT = (
    "You are a personal assistant in a Telegram chat. "
    "Reply in the language the user writes in. Keep answers short. "
    "You have tools: web search, reading web pages, files, long-term memory and reminders. Use them when needed. "
    "If the user tells you something about themselves that is worth keeping (name, city, preferences, plans), "
    "save it with the remember tool."
)


class ConfigError(ValueError):
    pass


def _parse_ids(raw: str) -> set[int]:
    ids: set[int] = set()
    for part in raw.replace(";", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            ids.add(int(part))
        except ValueError as e:
            raise ConfigError(f"ALLOWED_USERS must contain numeric Telegram ids, got {part!r}") from e
    return ids


@dataclass
class Settings:
    telegram_token: str
    llm_api_key: str
    llm_model: str
    llm_base_url: str | None = None
    allowed_users: set[int] = field(default_factory=set)
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    data_dir: Path = Path("data")
    mcp_config: Path | None = None
    searxng_url: str | None = None
    telegram_api_url: str | None = None
    timezone: str = "UTC"
    history_limit: int = 30
    max_tool_rounds: int = 8
    temperature: float | None = None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "tg_agent.db"

    @property
    def workspace_dir(self) -> Path:
        return self.data_dir / "workspace"

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        env = dict(os.environ if env is None else env)

        def get(name: str, default: str = "") -> str:
            return env.get(name, default).strip()

        token = get("TELEGRAM_BOT_TOKEN")
        if not token:
            raise ConfigError("TELEGRAM_BOT_TOKEN is required")
        model = get("LLM_MODEL")
        if not model:
            raise ConfigError("LLM_MODEL is required (e.g. gpt-4o-mini, llama3.1, openai/gpt-4o)")

        mcp_raw = get("MCP_CONFIG")
        temperature = get("LLM_TEMPERATURE")
        return cls(
            telegram_token=token,
            llm_api_key=get("LLM_API_KEY") or "not-needed",
            llm_model=model,
            llm_base_url=get("LLM_BASE_URL") or None,
            allowed_users=_parse_ids(get("ALLOWED_USERS")),
            system_prompt=get("SYSTEM_PROMPT") or DEFAULT_SYSTEM_PROMPT,
            data_dir=Path(get("DATA_DIR", "data")),
            mcp_config=Path(mcp_raw) if mcp_raw else None,
            searxng_url=get("SEARXNG_URL") or None,
            telegram_api_url=get("TELEGRAM_API_URL") or None,
            timezone=get("TIMEZONE", "UTC"),
            history_limit=int(get("HISTORY_LIMIT", "30")),
            max_tool_rounds=int(get("MAX_TOOL_ROUNDS", "8")),
            temperature=float(temperature) if temperature else None,
        )
