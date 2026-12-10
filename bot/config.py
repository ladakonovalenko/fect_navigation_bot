"""Налаштування з .env / змінних середовища."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError, field_validator, model_validator

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class ConfigError(Exception):
    pass


class Settings(BaseModel):
    bot_token: str
    admin_chat_id: int = 0
    run_mode: Literal["polling", "webhook"] = "polling"
    webhook_url: str | None = None
    webhook_secret: str | None = None
    port: int = 8080

    rooms_path: Path = PROJECT_ROOT / "data" / "rooms.yaml"
    coords_path: Path = PROJECT_ROOT / "data" / "plan_coords.yaml"
    cache_dir: Path = PROJECT_ROOT / "cache" / "plans"
    log_dir: Path = PROJECT_ROOT / "logs"

    @field_validator("bot_token")
    @classmethod
    def _token(cls, v: str) -> str:
        v = v.strip()
        if not v or "replace-me" in v or ":" not in v:
            raise ValueError("BOT_TOKEN не задано — встав токен від @BotFather у файл .env")
        return v

    @field_validator("run_mode", mode="before")
    @classmethod
    def _mode(cls, v: object) -> object:
        return v.strip().lower() if isinstance(v, str) else v

    @model_validator(mode="after")
    def _webhook(self) -> "Settings":
        if self.run_mode == "webhook":
            if not self.webhook_url or urlparse(self.webhook_url).scheme != "https":
                raise ValueError("для RUN_MODE=webhook потрібна WEBHOOK_URL з https://")
            secret = self.webhook_secret or ""
            if (not secret or "replace-with" in secret or len(secret) > 256
                    or not all(c.isalnum() and c.isascii() or c in "_-" for c in secret)):
                raise ValueError("для RUN_MODE=webhook потрібен WEBHOOK_SECRET: 1–256 символів A-Z, a-z, 0-9, _ і -")
        return self

    @property
    def webhook_path(self) -> str:
        return urlparse(self.webhook_url or "").path or "/"


def load_settings() -> Settings:
    load_dotenv(PROJECT_ROOT / ".env")
    env = {
        "bot_token": os.getenv("BOT_TOKEN", ""),
        "admin_chat_id": os.getenv("ADMIN_CHAT_ID") or 0,
        "run_mode": os.getenv("RUN_MODE") or "polling",
        "webhook_url": os.getenv("WEBHOOK_URL") or None,
        "webhook_secret": os.getenv("WEBHOOK_SECRET") or None,
        "port": os.getenv("PORT") or 8080,
    }
    try:
        return Settings.model_validate(env)
    except ValidationError as exc:
        msgs = [f"  • {'.'.join(map(str, e['loc'])) or 'config'}: {e['msg'].removeprefix('Value error, ')}"
                for e in exc.errors()]
        raise ConfigError("Помилка конфігурації (.env):\n" + "\n".join(msgs)) from exc
