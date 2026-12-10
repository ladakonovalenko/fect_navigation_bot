"""Inline-клавіатури та callback-фабрики."""

from __future__ import annotations

from urllib.parse import quote

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.data_loader import Dataset
from bot.formatting import room_short
from bot.models import Department, Room
from bot.search import Suggestion


class RoomCb(CallbackData, prefix="room"):
    id: str


class DeptCb(CallbackData, prefix="dept"):
    id: str


class ReportCb(CallbackData, prefix="rep"):
    id: str


def room_link(bot_username: str, room: Room) -> str:
    return f"https://t.me/{bot_username}?start=room_{room.id}"


def share_url(bot_username: str, room: Room, title: str) -> str:
    """Стандартне вікно Telegram «Поділитися» з посиланням, що одразу відкриває приміщення."""
    return ("https://t.me/share/url?url=" + quote(room_link(bot_username, room), safe="")
            + "&text=" + quote(f"📍 {title}", safe=""))


def room_actions(room: Room, bot_username: str | None = None, title: str | None = None) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    if bot_username:
        kb.button(text="📤 Поділитися", url=share_url(bot_username, room, title or room.id))
    kb.button(text="✏️ Повідомити про помилку", callback_data=ReportCb(id=room.id))
    kb.adjust(1)
    return kb.as_markup()


def department_actions(dept: Department) -> InlineKeyboardMarkup | None:
    if not dept.head_office:
        return None
    kb = InlineKeyboardBuilder()
    kb.button(text="🚪 Кабінет завідувача", callback_data=RoomCb(id=dept.head_office))
    return kb.as_markup()


def building_choice(rooms: list[Room], ds: Dataset) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for room in rooms:
        kb.button(text=ds.buildings[room.building].short_name, callback_data=RoomCb(id=room.id))
    kb.adjust(2)
    return kb.as_markup()


def room_list(rooms: list[Room], departments: list[Department], ds: Dataset) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for room in rooms:
        kb.button(text=room_short(room, ds), callback_data=RoomCb(id=room.id))
    for dept in departments:
        kb.button(text=dept.short or dept.name, callback_data=DeptCb(id=dept.id))
    kb.adjust(1)
    return kb.as_markup()


def suggestions(items: list[Suggestion], ds: Dataset) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for s in items:
        if s.room is not None:
            kb.button(text=room_short(s.room, ds), callback_data=RoomCb(id=s.room.id))
        elif s.department is not None:
            kb.button(text=s.department.short or s.department.name, callback_data=DeptCb(id=s.department.id))
    kb.adjust(1)
    return kb.as_markup()


def open_in_bot(bot_username: str, payload: str, with_plan: bool) -> InlineKeyboardMarkup:
    text = "🗺 Відкрити план у боті" if with_plan else "Відкрити в боті"
    url = f"https://t.me/{bot_username}?start={payload}"
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text, url=url)]])
