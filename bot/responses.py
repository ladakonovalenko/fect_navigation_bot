"""Надсилання відповідей: приміщення (з планом), кафедри, результати пошуку."""

from __future__ import annotations

import asyncio
import logging
import re
from html import unescape

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import FSInputFile

from bot import keyboards
from bot.data_loader import Dataset
from bot.formatting import (
    format_choose_building,
    format_department,
    format_multiple,
    format_not_found,
    format_room,
    room_title,
)
from bot.models import Department, Room
from bot.not_found_log import log_not_found
from bot.plans import PlanImage, PlanService
from bot.search import SearchResult

log = logging.getLogger(__name__)

CAPTION_LIMIT = 1024


def visible_len(html_text: str) -> int:
    """Довжина так, як її рахує Telegram: без HTML-тегів, у UTF-16 (емодзі = 2)."""
    plain = unescape(re.sub(r"<[^>]+>", "", html_text))
    return len(plain.encode("utf-16-le")) // 2


def plan_note(plan: PlanImage | None) -> str | None:
    """Підпис під відповіддю: що саме позначено на картинці плану."""
    if plan is None or plan.mark == "point":
        return None
    if plan.mark == "zone":
        return f"🗺 На плані підсвічено зону: {plan.zone_name}." if plan.zone_name else "🗺 Зону підсвічено на плані."
    return f"🗺 Показано план {plan.floor} поверху."


async def send_room(bot: Bot, chat_id: int, room: Room, dataset: Dataset, plans: PlanService) -> None:
    try:
        plan = await asyncio.to_thread(plans.plan_for, room)
    except Exception:  # план — бонус; без нього відповідь усе одно має прийти
        log.exception("Не вдалося підготувати план для %s", room.id)
        plan = None

    text = format_room(room, dataset, plan_note=plan_note(plan))
    me = await bot.me()
    building = dataset.buildings[room.building]
    markup = keyboards.room_actions(room, me.username, f"{room_title(room)} — {building.short_name}")

    if plan is None:
        await bot.send_message(chat_id, text, reply_markup=markup)
        return

    caption_fits = visible_len(text) <= CAPTION_LIMIT
    if not caption_fits:
        await bot.send_message(chat_id, text, reply_markup=markup)

    file_id = plans.cached_file_id(plan)
    photo = file_id or FSInputFile(plan.path)
    kwargs = {"caption": text, "reply_markup": markup} if caption_fits else {}
    try:
        msg = await bot.send_photo(chat_id, photo, **kwargs)
    except TelegramBadRequest:
        if file_id is None:
            raise
        # file_id застарів — завантажуємо файл заново
        plans.forget_file_id(plan)
        msg = await bot.send_photo(chat_id, FSInputFile(plan.path), **kwargs)
    if msg.photo:
        plans.remember_file_id(plan, msg.photo[-1].file_id)


async def send_department(bot: Bot, chat_id: int, dept: Department, dataset: Dataset) -> None:
    await bot.send_message(chat_id, format_department(dept, dataset),
                           reply_markup=keyboards.department_actions(dept))


async def send_search_result(
    bot: Bot, chat_id: int, result: SearchResult, dataset: Dataset, plans: PlanService
) -> None:
    status = result.status
    if status == "found":
        await send_room(bot, chat_id, result.rooms[0], dataset, plans)
    elif status == "choose_building":
        await bot.send_message(chat_id, format_choose_building(result.rooms),
                               reply_markup=keyboards.building_choice(result.rooms, dataset))
    elif status == "departments" and len(result.departments) == 1:
        await send_department(bot, chat_id, result.departments[0], dataset)
    elif status in ("multiple", "departments"):
        await bot.send_message(
            chat_id,
            format_multiple(result.rooms, result.departments, dataset),
            reply_markup=keyboards.room_list(result.rooms, result.departments, dataset),
        )
    elif status == "not_found":
        log_not_found(result.query.raw)
        await bot.send_message(
            chat_id,
            format_not_found(result.query.raw, bool(result.suggestions)),
            reply_markup=keyboards.suggestions(result.suggestions, dataset) if result.suggestions else None,
        )
    else:  # empty
        await bot.send_message(chat_id, "Напишіть номер або назву приміщення. Приклади — /help")
