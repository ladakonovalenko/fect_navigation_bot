"""Загальний обробник помилок: користувач завжди отримує відповідь, а помилка — у лог."""

from __future__ import annotations

import logging

from aiogram import Bot, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import ErrorEvent

log = logging.getLogger(__name__)
router = Router(name="errors")

ERROR_TEXT = (
    "😔 Щось пішло не так. Спробуйте ще раз за хвилину.\n"
    "Якщо повторюється — натисніть «Повідомити про помилку» під будь-якою відповіддю."
)


@router.errors()
async def on_error(event: ErrorEvent, bot: Bot) -> bool:
    log.exception("Помилка під час обробки оновлення %s", event.update.update_id, exc_info=event.exception)
    update = event.update
    try:
        if update.message is not None:
            await bot.send_message(update.message.chat.id, ERROR_TEXT)
        elif update.callback_query is not None:
            await bot.answer_callback_query(update.callback_query.id, "Щось пішло не так, спробуйте ще раз",
                                            show_alert=True)
    except TelegramAPIError:
        log.exception("Не вдалося повідомити користувача про помилку")
    return True  # помилку оброблено — aiogram не логуватиме її вдруге
