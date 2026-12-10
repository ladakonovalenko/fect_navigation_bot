"""/start, /help, /kafedry, /korpusy."""

from __future__ import annotations

from aiogram import Bot, Router
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.data_loader import Dataset
from bot.formatting import START_TEXT, format_buildings, format_departments_list, help_text
from bot.plans import PlanService
from bot.responses import send_department, send_room

router = Router(name="commands")


@router.message(CommandStart())
async def cmd_start(
    message: Message, command: CommandObject, state: FSMContext,
    bot: Bot, dataset: Dataset, plans: PlanService,
) -> None:
    await state.clear()
    payload = command.args or ""
    # Діплінки з inline-режиму: /start room_<id> або /start dept_<id>
    if payload.startswith("room_") and (room := dataset.rooms.get(payload.removeprefix("room_"))):
        await send_room(bot, message.chat.id, room, dataset, plans)
        return
    if payload.startswith("dept_") and (dept := dataset.departments.get(payload.removeprefix("dept_"))):
        await send_department(bot, message.chat.id, dept, dataset)
        return
    if payload == "help":
        await message.answer(help_text((await bot.me()).username))
        return
    await message.answer(START_TEXT)


@router.message(Command("help"))
async def cmd_help(message: Message, bot: Bot) -> None:
    await message.answer(help_text((await bot.me()).username))


@router.message(Command("kafedry"))
async def cmd_kafedry(message: Message, dataset: Dataset) -> None:
    await message.answer(format_departments_list(dataset))


@router.message(Command("korpusy"))
async def cmd_korpusy(message: Message, dataset: Dataset) -> None:
    await message.answer(format_buildings(dataset))
