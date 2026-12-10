"""«Повідомити про помилку»: бот просить текст і пересилає його в ADMIN_CHAT_ID."""

from __future__ import annotations

import logging
import time
from html import escape

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.data_loader import Dataset
from bot.formatting import room_short
from bot.keyboards import ReportCb

log = logging.getLogger(__name__)
router = Router(name="report")

MAX_REPORT_LEN = 2000
REPORT_COOLDOWN_S = 60

# user_id → коли надіслав останній звіт (лише в пам'яті; після перезапуску обнуляється)
_last_report: dict[int, float] = {}


def _cooldown_left(user_id: int) -> int:
    """Скільки секунд ще чекати до наступного звіту (0 — можна)."""
    last = _last_report.get(user_id)
    if last is None:
        return 0
    elapsed = time.monotonic() - last
    return 0 if elapsed >= REPORT_COOLDOWN_S else int(REPORT_COOLDOWN_S - elapsed) + 1


class ReportStates(StatesGroup):
    waiting_text = State()


@router.callback_query(ReportCb.filter())
async def start_report(callback: CallbackQuery, callback_data: ReportCb, state: FSMContext,
                       dataset: Dataset, settings: Settings) -> None:
    room = dataset.rooms.get(callback_data.id)
    if room is None or callback.message is None:
        await callback.answer("Приміщення не знайдено.", show_alert=True)
        return
    if not settings.admin_chat_id:
        await callback.answer("Звіти про помилки поки не приймаються.", show_alert=True)
        return
    if left := _cooldown_left(callback.from_user.id):
        await callback.answer(f"Ви щойно надсилали звіт. Спробуйте за {left} с.", show_alert=True)
        return
    await state.set_state(ReportStates.waiting_text)
    await state.update_data(room_id=room.id)
    await callback.answer()
    await callback.message.answer(
        f"Опишіть одним повідомленням, що не так з «{escape(room_short(room, dataset))}».\n"
        "Наприклад: «аудиторія на іншому поверсі» або «зараз там інша кафедра».\n\n"
        "Скасувати — /cancel"
    )


@router.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext) -> None:
    if await state.get_state() is None:
        await message.answer("Немає чого скасовувати 🙂")
        return
    await state.clear()
    await message.answer("Скасовано.")


@router.message(StateFilter(ReportStates.waiting_text), F.text, ~F.text.startswith("/"))
async def receive_report(message: Message, state: FSMContext, bot: Bot,
                         dataset: Dataset, settings: Settings) -> None:
    data = await state.get_data()
    await state.clear()
    user_id = message.from_user.id if message.from_user else 0
    if left := _cooldown_left(user_id):
        await message.answer(f"Ви щойно надсилали звіт. Спробуйте за {left} с.")
        return
    room_id = data.get("room_id", "?")
    room = dataset.rooms.get(room_id)
    label = room_short(room, dataset) if room else room_id
    text = (message.text or "")[:MAX_REPORT_LEN]
    report = (
        "🛠 <b>Повідомлення про помилку</b>\n"
        f"Приміщення: <code>{escape(room_id)}</code> — {escape(label)}\n\n"
        f"{escape(text)}"
    )
    try:
        await bot.send_message(settings.admin_chat_id, report)
    except TelegramAPIError:
        log.exception("Не вдалося переслати звіт у ADMIN_CHAT_ID=%s", settings.admin_chat_id)
        await message.answer("Не вдалося надіслати повідомлення 😔 Спробуйте пізніше.")
        return
    _last_report[user_id] = time.monotonic()
    await message.answer("Дякую! Повідомлення передано — дані перевіримо й виправимо.")


@router.message(StateFilter(ReportStates.waiting_text))
async def report_not_text(message: Message) -> None:
    await message.answer("Надішліть, будь ласка, опис текстом. Скасувати — /cancel")
