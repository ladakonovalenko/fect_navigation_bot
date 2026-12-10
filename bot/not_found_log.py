"""Невдалі запити: файл logs/not_found.log + зведення в ADMIN_CHAT_ID.

Лише час і текст запиту — без даних користувача.

Чому зведення, а не «раз на добу»: безкоштовний Render присипляє сервер після ~15 хв тиші,
і разом із ним зникає все, що в пам'яті та на диску. Тому бот надсилає зведення через
NOT_FOUND_DIGEST_MINUTES (за замовчуванням 10) після першого невдалого запиту — гарантовано
раніше, ніж сервер засне, — а також під час зупинки бота.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter
from html import escape
from pathlib import Path
from typing import Callable

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError

from bot.normalize import normalize_text

_LOGGER_NAME = "not_found"
MAX_ITEMS = 30
MAX_QUERY_LEN = 60

log = logging.getLogger(__name__)


def setup_not_found_logger(log_dir: Path) -> logging.Logger:
    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    if not logger.handlers:
        log_dir.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(log_dir / "not_found.log", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s\t%(message)s", "%Y-%m-%d %H:%M:%S"))
        logger.addHandler(handler)
    return logger


class NotFoundDigest:
    """Накопичує невдалі запити й надсилає їх зведенням адміну."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._counts: Counter[str] = Counter()
        self._shown: dict[str, str] = {}  # нормалізований запит → як його написали
        self._first_at: float | None = None
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    def add(self, query: str) -> None:
        clean = " ".join(query.split())[:MAX_QUERY_LEN]
        key = normalize_text(clean)
        if not key:
            return
        self._counts[key] += 1
        self._shown[key] = clean
        if self._first_at is None:
            self._first_at = self._clock()

    @property
    def pending(self) -> int:
        return sum(self._counts.values())

    def is_due(self, interval_s: float) -> bool:
        return self._first_at is not None and self._clock() - self._first_at >= interval_s

    def render(self) -> str:
        total = self.pending
        lines = [f"🔍 <b>Не знайдено</b> — {total} запит(ів):"]
        for key, count in self._counts.most_common(MAX_ITEMS):
            suffix = f" ×{count}" if count > 1 else ""
            lines.append(f"• <code>{escape(self._shown[key])}</code>{suffix}")
        rest = len(self._counts) - MAX_ITEMS
        if rest > 0:
            lines.append(f"…і ще {rest} різних")
        lines.append("\n<i>Додай потрібне в data/rooms.yaml або в синоніми.</i>")
        return "\n".join(lines)

    def _reset(self) -> None:
        self._counts.clear()
        self._shown.clear()
        self._first_at = None

    async def flush(self, bot: Bot, admin_chat_id: int) -> bool:
        """Надіслати зведення (якщо є що). True — надіслано."""
        async with self._lock:
            if not self._counts:
                return False
            if not admin_chat_id:
                self._reset()  # адміна немає — лишається тільки файл
                return False
            text = self.render()
            try:
                await bot.send_message(admin_chat_id, text)
            except TelegramAPIError:
                log.exception("Не вдалося надіслати зведення невдалих запитів")
                return False  # спробуємо наступного разу
            self._reset()
            return True

    # ── фонова задача ──
    async def _loop(self, bot: Bot, admin_chat_id: int, interval_s: float, tick_s: float) -> None:
        while True:
            await asyncio.sleep(tick_s)
            if self.is_due(interval_s):
                await self.flush(bot, admin_chat_id)

    def start(self, bot: Bot, admin_chat_id: int, interval_s: float, tick_s: float = 30) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._loop(bot, admin_chat_id, interval_s, tick_s))

    async def stop(self, bot: Bot, admin_chat_id: int) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None
        await self.flush(bot, admin_chat_id)


DIGEST = NotFoundDigest()


def log_not_found(query: str) -> None:
    clean = " ".join(query.split())[:200]
    if clean:
        logging.getLogger(_LOGGER_NAME).info(clean)
        DIGEST.add(clean)
