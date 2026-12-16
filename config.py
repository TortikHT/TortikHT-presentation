from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent


def load_dotenv(path: Path = ROOT / ".env") -> None:
    """Minimal .env reader: enough for simple KEY=VALUE secrets."""
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


def parse_ids(value: str) -> frozenset[int]:
    try:
        return frozenset(int(item.strip()) for item in value.split(",") if item.strip())
    except ValueError as error:
        raise RuntimeError("Telegram IDs in .env must be integers separated by commas") from error


@dataclass(frozen=True, slots=True)
class Config:
    bot_token: str
    gamma_api_key: str
    admin_ids: frozenset[int]
    allowed_user_ids: frozenset[int]
    allowed_group_ids: frozenset[int]
    daily_limit: int
    gamma_quality: str
    gamma_engine: str
    database_path: Path

    @classmethod
    def load(cls) -> "Config":
        load_dotenv()
        bot_token = os.getenv("BOT_TOKEN", "").strip()
        gamma_key = os.getenv("GAMMA_API_KEY", "").strip()
        if not bot_token:
            raise RuntimeError("Fill BOT_TOKEN in .env")
        if not gamma_key:
            raise RuntimeError("Fill GAMMA_API_KEY in .env")
        daily_limit = int(os.getenv("DAILY_LIMIT", "2"))
        if daily_limit < 1:
            raise RuntimeError("DAILY_LIMIT must be at least 1")
        gamma_quality = os.getenv("GAMMA_QUALITY", "lite").strip().lower()
        if gamma_quality not in {"lite", "standard", "max"}:
            raise RuntimeError("GAMMA_QUALITY must be lite, standard or max")
        gamma_engine = os.getenv("GAMMA_ENGINE", "classic").strip().lower()
        if gamma_engine not in {"classic", "agent"}:
            raise RuntimeError("GAMMA_ENGINE must be classic or agent")
        return cls(
            bot_token=bot_token,
            gamma_api_key=gamma_key,
            admin_ids=parse_ids(os.getenv("ADMIN_IDS", "5051296134")),
            allowed_user_ids=parse_ids(os.getenv("ALLOWED_USER_IDS", "")),
            allowed_group_ids=parse_ids(os.getenv("ALLOWED_GROUP_IDS", "")),
            daily_limit=daily_limit,
            gamma_quality=gamma_quality,
            gamma_engine=gamma_engine,
            database_path=ROOT / "bot.db",
        )

