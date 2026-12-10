"""Inline-режим: @бот 214 у будь-якому чаті. Лише текст + кнопка «Відкрити план у боті»."""

from __future__ import annotations

from aiogram import Bot, Router
from aiogram.types import (
    InlineQuery,
    InlineQueryResultArticle,
    InlineQueryResultsButton,
    InputTextMessageContent,
    LinkPreviewOptions,
)

from bot.data_loader import Dataset
from bot.formatting import format_department, format_room, room_title
from bot.keyboards import open_in_bot
from bot.models import Department, Room
from bot.plans import PlanService
from bot.search import SearchEngine

router = Router(name="inline")

MAX_RESULTS = 10
_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


def _room_article(room: Room, ds: Dataset, plans: PlanService, username: str,
                  prefix: str = "") -> InlineQueryResultArticle:
    building = ds.buildings[room.building]
    desc = [building.short_name]
    if room.floor is not None:
        desc.append(f"{'ймовірно ' if not room.floor_confirmed else ''}{room.floor} поверх")
    return InlineQueryResultArticle(
        id=f"{prefix}r-{room.id}"[:64],
        title=prefix_title(prefix) + f"{room_title(room)} ({building.letter})",
        description=", ".join(desc),
        input_message_content=InputTextMessageContent(
            message_text=format_room(room, ds), parse_mode="HTML", link_preview_options=_NO_PREVIEW
        ),
        reply_markup=open_in_bot(username, f"room_{room.id}", with_plan=plans.has_plan(room)),
    )


def _dept_article(dept: Department, ds: Dataset, username: str, prefix: str = "") -> InlineQueryResultArticle:
    return InlineQueryResultArticle(
        id=f"{prefix}d-{dept.id}"[:64],
        title=prefix_title(prefix) + dept.name,
        description=f"Завідувач: {dept.head}" if dept.head else None,
        input_message_content=InputTextMessageContent(
            message_text=format_department(dept, ds), parse_mode="HTML", link_preview_options=_NO_PREVIEW
        ),
        reply_markup=open_in_bot(username, f"dept_{dept.id}", with_plan=False),
    )


def prefix_title(prefix: str) -> str:
    return "Можливо: " if prefix else ""


@router.inline_query()
async def on_inline(query: InlineQuery, bot: Bot, engine: SearchEngine,
                    dataset: Dataset, plans: PlanService) -> None:
    me = await bot.me()
    username = me.username or ""
    text = query.query.strip()
    help_button = InlineQueryResultsButton(text="Як шукати — відкрити бота", start_parameter="help")

    if not text:
        await query.answer([], cache_time=300, button=help_button)
        return

    result = engine.search(text)
    articles: list[InlineQueryResultArticle] = []
    for room in result.rooms:
        articles.append(_room_article(room, dataset, plans, username))
    for dept in result.departments:
        articles.append(_dept_article(dept, dataset, username))
    for s in result.suggestions:
        if s.room is not None:
            articles.append(_room_article(s.room, dataset, plans, username, prefix="s"))
        elif s.department is not None:
            articles.append(_dept_article(s.department, dataset, username, prefix="s"))

    await query.answer(articles[:MAX_RESULTS], cache_time=60, is_personal=False, button=help_button)

