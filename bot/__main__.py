"""Точка входу: python -m bot

RUN_MODE=polling — локальний запуск (long polling).
RUN_MODE=webhook — вбудований aiohttp-сервер aiogram на PORT, вебхук на WEBHOOK_URL.
"""

from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramNetworkError, TelegramNotFound, TelegramUnauthorizedError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from bot.config import ConfigError, Settings, load_settings
from bot.data_loader import DataError, load_dataset
from bot.handlers import build_router
from bot.not_found_log import DIGEST, setup_not_found_logger
from bot.plans import PlanService
from bot.search import SearchEngine

log = logging.getLogger("bot")

COMMANDS = [
    BotCommand(command="start", description="Привітання і приклад запиту"),
    BotCommand(command="help", description="Як шукати приміщення"),
    BotCommand(command="kafedry", description="Кафедри, корпуси й поверхи"),
    BotCommand(command="korpusy", description="Адреси корпусів"),
]


def build_dispatcher(settings: Settings) -> Dispatcher:
    """Завантажує дані і збирає диспетчер. Кидає DataError при помилці в даних."""
    dataset = load_dataset(settings.rooms_path, settings.coords_path, zones_path=settings.zones_path)
    dp = Dispatcher(
        storage=MemoryStorage(),
        dataset=dataset,
        engine=SearchEngine(dataset),
        plans=PlanService(dataset, settings.cache_dir),
        settings=settings,
    )
    dp.include_router(build_router())

    async def on_startup(bot: Bot) -> None:
        await bot.set_my_commands(COMMANDS)
        me = await bot.me()
        log.info("Бот @%s запущено (%s), приміщень у даних: %d",
                 me.username, settings.run_mode, len(dataset.rooms))
        DIGEST.start(bot, settings.admin_chat_id, settings.not_found_digest_minutes * 60)

    async def on_shutdown(bot: Bot) -> None:
        # Render присипляє/перезапускає сервер — надсилаємо накопичене, поки є змога.
        await DIGEST.stop(bot, settings.admin_chat_id)

    dp.startup.register(on_startup)
    dp.shutdown.register(on_shutdown)
    return dp


def create_bot(settings: Settings) -> Bot:
    return Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML, link_preview_is_disabled=True),
    )


TOKEN_HINT = (
    "Telegram не прийняв BOT_TOKEN. Перевір у .env:\n"
    "  • токен скопійований повністю, без пробілів, лапок і зайвих символів;\n"
    "  • токен не перевипущено в @BotFather (/mybots → бот → API Token → Revoke)."
)


async def run_polling(settings: Settings, dp: Dispatcher) -> None:
    async with create_bot(settings) as bot:  # сесія закриється навіть при помилці
        try:
            await bot.get_me()
        except (TelegramUnauthorizedError, TelegramNotFound) as exc:
            raise ConfigError(TOKEN_HINT) from exc
        except TelegramNetworkError as exc:
            raise ConfigError(
                "Немає зв'язку з api.telegram.org. Перевір інтернет, VPN/проксі або фаєрвол і спробуй ще раз."
            ) from exc
        await bot.delete_webhook(drop_pending_updates=False)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


def build_webhook_app(settings: Settings, dp: Dispatcher, bot: Bot):
    """aiohttp-застосунок: POST на шлях з WEBHOOK_URL (з перевіркою секрету) + GET /healthz."""
    from aiohttp import web
    from aiogram.webhook.aiohttp_server import SimpleRequestHandler, setup_application

    async def set_webhook(bot: Bot) -> None:
        await bot.set_webhook(
            url=settings.webhook_url,  # type: ignore[arg-type]
            secret_token=settings.webhook_secret,
            allowed_updates=dp.resolve_used_update_types(),
            drop_pending_updates=False,
        )
        log.info("Вебхук встановлено: %s", settings.webhook_url)

    dp.startup.register(set_webhook)

    async def health(_: web.Request) -> web.Response:
        return web.Response(text="ok")

    app = web.Application()
    app.router.add_get("/healthz", health)
    SimpleRequestHandler(dispatcher=dp, bot=bot, secret_token=settings.webhook_secret).register(
        app, path=settings.webhook_path
    )
    setup_application(app, dp, bot=bot)
    return app


def run_webhook(settings: Settings, dp: Dispatcher) -> None:
    from aiohttp import web

    app = build_webhook_app(settings, dp, create_bot(settings))
    web.run_app(app, host="0.0.0.0", port=settings.port)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        settings = load_settings()
        dp = build_dispatcher(settings)
    except (ConfigError, DataError) as exc:
        print(f"\n❌ {exc}\n", file=sys.stderr)
        return 1

    setup_not_found_logger(settings.log_dir)

    if settings.run_mode == "webhook":
        run_webhook(settings, dp)
    else:
        try:
            asyncio.run(run_polling(settings, dp))
        except KeyboardInterrupt:
            pass
        except ConfigError as exc:
            print(f"\n❌ {exc}\n", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
