"""Наскрізні тести хендлерів: справжній Dispatcher, фейкова сесія замість Telegram API."""

from __future__ import annotations

import asyncio
import datetime as dt
import itertools
from pathlib import Path
from typing import Any

import pytest
from aiogram import Bot
from aiogram.client.session.base import BaseSession
from aiogram.methods import (
    AnswerCallbackQuery,
    AnswerInlineQuery,
    GetMe,
    SendMessage,
    SendPhoto,
    TelegramMethod,
)
from aiogram.types import Chat, Message, PhotoSize, Update, User

from bot.__main__ import build_dispatcher
from bot.config import Settings
from bot.keyboards import ReportCb, RoomCb

ROOT = Path(__file__).resolve().parent.parent
USER = User(id=1001, is_bot=False, first_name="Студентка")
CHAT = Chat(id=1001, type="private")
ADMIN = 777
TEST_TOKEN = "4200042:" + "T" * 35


class FakeSession(BaseSession):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[TelegramMethod[Any]] = []
        self._ids = itertools.count(1)

    async def make_request(self, bot: Bot, method: TelegramMethod[Any], timeout: int | None = None) -> Any:
        self.calls.append(method)
        if isinstance(method, GetMe):
            return User(id=42, is_bot=True, first_name="Nav", username="test_nav_bot")
        if isinstance(method, (SendMessage, SendPhoto)):
            photo = None
            if isinstance(method, SendPhoto):
                photo = [PhotoSize(file_id=f"photo-{next(self._ids)}", file_unique_id="u", width=10, height=10)]
            return Message(
                message_id=next(self._ids), date=dt.datetime.now(), chat=Chat(id=method.chat_id, type="private"),
                text=getattr(method, "text", None), photo=photo,
            )
        return True

    async def close(self) -> None:  # pragma: no cover
        pass

    async def stream_content(self, *args: Any, **kwargs: Any):  # pragma: no cover
        yield b""

    def sent(self, kind: type) -> list[Any]:
        return [c for c in self.calls if isinstance(c, kind)]


@pytest.fixture(scope="session")
def dispatcher(tmp_path_factory):
    # aiogram не дозволяє підключити ті самі роутери до двох диспетчерів — один на сесію тестів.
    tmp = tmp_path_factory.mktemp("bot")
    settings = Settings(
        bot_token=TEST_TOKEN, admin_chat_id=ADMIN,
        rooms_path=ROOT / "data" / "rooms.yaml", coords_path=ROOT / "data" / "plan_coords.yaml",
        zones_path=ROOT / "data" / "plan_zones.yaml", cache_dir=tmp / "cache", log_dir=tmp / "logs",
    )
    return build_dispatcher(settings)


@pytest.fixture
def env(dispatcher):
    dispatcher["plans"]._file_ids.clear()
    dispatcher.fsm.storage.storage.clear()
    session = FakeSession()
    bot = Bot(token=TEST_TOKEN, session=session)
    return dispatcher, bot, session


_update_ids = itertools.count(1)


def text_update(text: str) -> Update:
    return Update(update_id=next(_update_ids), message=Message(
        message_id=next(_update_ids), date=dt.datetime.now(), chat=CHAT, from_user=USER, text=text,
    ))


def callback_update(data: str) -> Update:
    from aiogram.types import CallbackQuery
    msg = Message(message_id=1, date=dt.datetime.now(), chat=CHAT, text="x")
    return Update(update_id=next(_update_ids), callback_query=CallbackQuery(
        id=str(next(_update_ids)), from_user=USER, chat_instance="ci", data=data, message=msg,
    ))


def feed(dp, bot, *updates: Update) -> None:
    async def run() -> None:
        for u in updates:
            await dp.feed_update(bot, u)
    asyncio.run(run())


def test_start(env):
    dp, bot, s = env
    feed(dp, bot, text_update("/start"))
    text = s.sent(SendMessage)[-1].text
    assert "неофіційний" in text and "214" in text


def test_help_and_lists(env):
    dp, bot, s = env
    feed(dp, bot, text_update("/help"), text_update("/kafedry"), text_update("/korpusy"))
    texts = [m.text for m in s.sent(SendMessage)]
    assert "«5» і «№5»" in texts[0]
    assert "Корчак" in texts[1] and "Лучечко" in texts[1]
    assert "79005" in texts[2] and "79017" in texts[2] and "google.com/maps" in texts[2]


def test_room_with_plan_sends_photo(env):
    dp, bot, s = env
    feed(dp, bot, text_update("214"))
    photo = s.sent(SendPhoto)[-1]
    assert "Спецлабораторія 214" in photo.caption
    assert "підсвічено зону: верхній блок" in photo.caption
    assert photo.reply_markup.inline_keyboard[1][0].callback_data == ReportCb(id="b-214").pack()


def test_file_id_reused(env):
    dp, bot, s = env
    feed(dp, bot, text_update("214"), text_update("214"))
    first, second = s.sent(SendPhoto)[-2:]
    assert not isinstance(first.photo, str)
    assert isinstance(second.photo, str) and second.photo.startswith("photo-")


def test_room_without_plan_sends_text(env):
    dp, bot, s = env
    feed(dp, bot, text_update("т122"))
    assert not s.sent(SendPhoto)
    assert "Аудиторія 122" in s.sent(SendMessage)[-1].text


def test_choose_building_buttons(env):
    dp, bot, s = env
    feed(dp, bot, text_update("313"))
    msg = s.sent(SendMessage)[-1]
    buttons = [b.text for row in msg.reply_markup.inline_keyboard for b in row]
    assert buttons == ["Драгоманова, 50", "Тарнавського, 107"]
    feed(dp, bot, callback_update(RoomCb(id="t-313").pack()))
    assert "Спецлабораторія 313" in s.sent(SendMessage)[-1].text
    assert s.sent(AnswerCallbackQuery)


def test_not_found_logs_and_suggests(env, tmp_path):
    dp, bot, s = env
    from bot.not_found_log import setup_not_found_logger
    import logging
    logger = setup_not_found_logger(tmp_path / "logs")
    feed(dp, bot, text_update("т4"))
    msg = s.sent(SendMessage)[-1]
    assert "Можливо, ви мали на увазі" in msg.text
    assert msg.reply_markup.inline_keyboard[0][0].text == "№4 (Т)"
    for h in logger.handlers:
        h.flush()
    log_files = list((tmp_path / "logs").glob("not_found.log"))
    content = "".join(p.read_text(encoding="utf-8") for p in log_files)
    if not content:  # логер міг бути налаштований раніше іншим тестом — перевіряємо будь-який його файл
        content = "".join(Path(h.baseFilename).read_text(encoding="utf-8")
                          for h in logging.getLogger("not_found").handlers)
    assert "т4" in content and "1001" not in content


def test_department_search(env):
    dp, bot, s = env
    feed(dp, bot, text_update("оптоелектроніка"))
    assert "Корчак" in s.sent(SendMessage)[-1].text


def test_report_flow(env):
    dp, bot, s = env
    feed(dp, bot, callback_update(ReportCb(id="b-214").pack()))
    assert "Опишіть" in s.sent(SendMessage)[-1].text
    feed(dp, bot, text_update("Тут тепер інша кафедра"))
    to_admin = [m for m in s.sent(SendMessage) if m.chat_id == ADMIN]
    assert to_admin and "b-214" in to_admin[-1].text and "інша кафедра" in to_admin[-1].text
    assert "Дякую" in s.sent(SendMessage)[-1].text
    # після звіту бот знову шукає
    feed(dp, bot, text_update("деканат"))
    assert "Деканат" in (s.sent(SendPhoto)[-1].caption or "")


def test_report_cancel(env):
    dp, bot, s = env
    feed(dp, bot, callback_update(ReportCb(id="b-214").pack()), text_update("/cancel"), text_update("214"))
    assert not [m for m in s.sent(SendMessage) if m.chat_id == ADMIN]
    assert s.sent(SendPhoto)


def test_deep_link_from_inline(env):
    dp, bot, s = env
    feed(dp, bot, text_update("/start room_b-lab9"))
    assert "лабораторія №9" in s.sent(SendPhoto)[-1].caption


def test_inline_query(env):
    from aiogram.types import InlineQuery
    dp, bot, s = env
    upd = Update(update_id=next(_update_ids), inline_query=InlineQuery(
        id="iq1", from_user=USER, query="214", offset=""))
    feed(dp, bot, upd)
    answer = s.sent(AnswerInlineQuery)[-1]
    art = answer.results[0]
    assert art.title.startswith("Спецлабораторія 214")
    btn = art.reply_markup.inline_keyboard[0][0]
    assert btn.text == "🗺 Відкрити план у боті"
    assert btn.url == "https://t.me/test_nav_bot?start=room_b-214"


def test_inline_not_found_gives_suggestions(env):
    from aiogram.types import InlineQuery
    dp, bot, s = env
    upd = Update(update_id=next(_update_ids), inline_query=InlineQuery(
        id="iq2", from_user=USER, query="т4", offset=""))
    feed(dp, bot, upd)
    titles = [r.title for r in s.sent(AnswerInlineQuery)[-1].results]
    assert titles and titles[0].startswith("Можливо:")


def test_not_found_digest_sent_to_admin_on_shutdown(env):
    from bot.not_found_log import DIGEST
    dp, bot, s = env
    DIGEST._reset()
    feed(dp, bot, text_update("т 999"), text_update("т 999"), text_update("214"))
    assert DIGEST.pending == 2

    async def shutdown():
        await dp.emit_shutdown(bot=bot)
    asyncio.run(shutdown())
    to_admin = [m for m in s.sent(SendMessage) if m.chat_id == ADMIN]
    assert to_admin and "т 999" in to_admin[-1].text and "×2" in to_admin[-1].text
    assert "1001" not in to_admin[-1].text  # без даних користувача
    assert DIGEST.pending == 0


def test_room_reply_has_route(env):
    dp, bot, s = env
    feed(dp, bot, text_update("деканат"))
    assert "Як дійти" in s.sent(SendPhoto)[-1].caption


# ── help, помилки, ліміт звітів, «Поділитися», «Поруч» ──

def test_help_has_real_username(env):
    dp, bot, s = env
    feed(dp, bot, text_update("/help"))
    text = s.sent(SendMessage)[-1].text
    assert "@test_nav_bot 214" in text and "ім'я_бота" not in text


def test_error_handler_answers_user(env, monkeypatch):
    dp, bot, s = env

    def boom(_):
        raise RuntimeError("test crash")
    monkeypatch.setattr(dp["engine"], "search", boom)
    feed(dp, bot, text_update("214"))
    assert "Щось пішло не так" in s.sent(SendMessage)[-1].text


def test_report_cooldown(env):
    from bot.handlers import report
    dp, bot, s = env
    report._last_report.clear()
    feed(dp, bot, callback_update(ReportCb(id="b-214").pack()), text_update("перший звіт"))
    feed(dp, bot, callback_update(ReportCb(id="b-214").pack()))
    alert = [c for c in s.sent(AnswerCallbackQuery) if c.show_alert][-1]
    assert "щойно надсилали" in alert.text
    to_admin = [m for m in s.sent(SendMessage) if m.chat_id == ADMIN]
    assert len(to_admin) == 1
    report._last_report.clear()


def test_share_button(env):
    from urllib.parse import parse_qs, urlparse
    dp, bot, s = env
    feed(dp, bot, text_update("214"))
    rows = s.sent(SendPhoto)[-1].reply_markup.inline_keyboard
    share = rows[0][0]
    assert share.text == "📤 Поділитися"
    q = parse_qs(urlparse(share.url).query)
    assert q["url"] == ["https://t.me/test_nav_bot?start=room_b-214"]
    assert "Спецлабораторія 214" in q["text"][0]
    assert rows[1][0].callback_data == ReportCb(id="b-214").pack()


def test_long_reply_is_single_photo_message(env):
    dp, bot, s = env
    before = len(s.sent(SendMessage))
    feed(dp, bot, text_update("№5"))  # найдовша відповідь
    assert len(s.sent(SendMessage)) == before  # без окремого текстового повідомлення
    assert "Тимчасово" in s.sent(SendPhoto)[-1].caption
