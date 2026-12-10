"""Текстові запити та натискання кнопок результатів пошуку."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.types import CallbackQuery, Message

from bot.data_loader import Dataset
from bot.keyboards import DeptCb, RoomCb
from bot.plans import PlanService
from bot.responses import send_department, send_room, send_search_result
from bot.search import SearchEngine

router = Router(name="search")


@router.message(StateFilter(None), F.text, ~F.text.startswith("/"))
async def on_text(message: Message, bot: Bot, engine: SearchEngine, dataset: Dataset, plans: PlanService) -> None:
    result = engine.search(message.text or "")
    await send_search_result(bot, message.chat.id, result, dataset, plans)


@router.message(StateFilter(None), F.text.startswith("/"))
async def on_unknown_command(message: Message) -> None:
    await message.answer("Невідома команда. Список команд і приклади — /help")


@router.message(StateFilter(None))
async def on_other(message: Message) -> None:
    await message.answer("Я розумію лише текст: номер або назву приміщення. Приклади — /help")


@router.callback_query(RoomCb.filter())
async def on_room(callback: CallbackQuery, callback_data: RoomCb, bot: Bot,
                  dataset: Dataset, plans: PlanService) -> None:
    room = dataset.rooms.get(callback_data.id)
    if room is None or callback.message is None:
        await callback.answer("Приміщення не знайдено — можливо, дані оновилися.", show_alert=True)
        return
    await callback.answer()
    await send_room(bot, callback.message.chat.id, room, dataset, plans)


@router.callback_query(DeptCb.filter())
async def on_dept(callback: CallbackQuery, callback_data: DeptCb, bot: Bot, dataset: Dataset) -> None:
    dept = dataset.departments.get(callback_data.id)
    if dept is None or callback.message is None:
        await callback.answer("Кафедру не знайдено — можливо, дані оновилися.", show_alert=True)
        return
    await callback.answer()
    await send_department(bot, callback.message.chat.id, dept, dataset)
