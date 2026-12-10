"""Webhook-режим: секрет перевіряється, /healthz відповідає, вебхук встановлюється на старті."""

import asyncio
from pathlib import Path

from aiogram import Bot
from aiogram.methods import SetWebhook
from aiohttp.test_utils import TestClient, TestServer

from bot.config import Settings
from tests.test_bot_flow import FakeSession

ROOT = Path(__file__).resolve().parent.parent
SECRET = "test_secret-123"


def test_webhook_app(tmp_path):
    settings = Settings(
        bot_token="4200042:" + "T" * 35, run_mode="webhook",
        webhook_url="https://example.com/tg/hook", webhook_secret=SECRET,
        rooms_path=ROOT / "data" / "rooms.yaml", coords_path=ROOT / "data" / "plan_coords.yaml",
        cache_dir=tmp_path / "cache", log_dir=tmp_path / "logs",
    )
    # окремий набір роутерів: перезавантажуємо модулі хендлерів, щоб не конфліктувати з іншими тестами
    import importlib
    import bot.handlers as h
    for mod in (h.commands, h.errors, h.report, h.inline, h.search):
        importlib.reload(mod)
    importlib.reload(h)
    import bot.__main__ as main_mod
    importlib.reload(main_mod)

    dp = main_mod.build_dispatcher(settings)
    session = FakeSession()
    bot = Bot(token=settings.bot_token, session=session)
    app = main_mod.build_webhook_app(settings, dp, bot)

    async def run():
        async with TestClient(TestServer(app)) as client:
            assert (await client.get("/healthz")).status == 200
            update = {"update_id": 1, "message": {"message_id": 1, "date": 0,
                      "chat": {"id": 5, "type": "private"}, "text": "/help"}}
            bad = await client.post("/tg/hook", json=update, headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"})
            assert bad.status == 401
            ok = await client.post("/tg/hook", json=update, headers={"X-Telegram-Bot-Api-Secret-Token": SECRET})
            assert ok.status == 200
            await asyncio.sleep(0.2)  # обробка у фоні

    asyncio.run(run())
    webhook = [c for c in session.calls if isinstance(c, SetWebhook)]
    assert webhook and webhook[0].url == "https://example.com/tg/hook" and webhook[0].secret_token == SECRET
    assert any(getattr(c, "text", "") and "Як шукати" in c.text for c in session.calls)


def test_settings_webhook_path():
    s = Settings(bot_token="12345:" + "x" * 35, run_mode="webhook", webhook_url="https://a.b/x/y", webhook_secret="abc")
    assert s.webhook_path == "/x/y"
