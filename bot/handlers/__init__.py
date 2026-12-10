"""Збирає всі роутери. Порядок важливий: FSM-звіт перехоплює текст раніше за пошук."""

from aiogram import Router

from bot.handlers import commands, errors, inline, report, search


def build_router() -> Router:
    root = Router(name="root")
    root.include_router(errors.router)
    root.include_router(commands.router)
    root.include_router(report.router)
    root.include_router(inline.router)
    root.include_router(search.router)
    return root
