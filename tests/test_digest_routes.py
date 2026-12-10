"""Зведення невдалих запитів і маршрути за зонами."""

import asyncio

import pytest
from aiogram import Bot
from aiogram.methods import SendMessage

from bot.formatting import format_room
from bot.not_found_log import NotFoundDigest
from tests.test_bot_flow import TEST_TOKEN, FakeSession


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def _bot():
    session = FakeSession()
    return Bot(token=TEST_TOKEN, session=session), session


def test_digest_groups_and_counts():
    d = NotFoundDigest(clock=Clock())
    for q in ["т 215", "Т  215", "т 215", "лаб 16", "  "]:
        d.add(q)
    assert d.pending == 4
    text = d.render()
    assert "×3" in text and "лаб 16" in text and text.index("215") < text.index("лаб 16")


def test_digest_is_due_after_interval():
    clock = Clock()
    d = NotFoundDigest(clock=clock)
    assert not d.is_due(600)
    d.add("xyz")
    clock.t = 599
    assert not d.is_due(600)
    clock.t = 600
    assert d.is_due(600)


def test_flush_sends_once_and_resets():
    bot, session = _bot()
    d = NotFoundDigest(clock=Clock())
    d.add("т 215")
    assert asyncio.run(d.flush(bot, 777)) is True
    msgs = [c for c in session.calls if isinstance(c, SendMessage)]
    assert len(msgs) == 1 and msgs[0].chat_id == 777 and "т 215" in msgs[0].text
    assert d.pending == 0
    assert asyncio.run(d.flush(bot, 777)) is False  # нічого нового — нічого не шлемо


def test_flush_without_admin_only_resets():
    bot, session = _bot()
    d = NotFoundDigest(clock=Clock())
    d.add("т 215")
    assert asyncio.run(d.flush(bot, 0)) is False
    assert d.pending == 0 and not session.calls


def test_background_loop_and_stop():
    bot, session = _bot()
    clock = Clock()
    d = NotFoundDigest(clock=clock)

    async def run():
        d.start(bot, 777, interval_s=10, tick_s=0.01)
        d.add("перший")
        clock.t = 11
        await asyncio.sleep(0.05)  # цикл має відправити
        d.add("другий")
        await d.stop(bot, 777)  # зупинка відправляє решту

    asyncio.run(run())
    texts = [c.text for c in session.calls if isinstance(c, SendMessage)]
    assert len(texts) == 2 and "перший" in texts[0] and "другий" in texts[1]


def test_digest_escapes_html():
    d = NotFoundDigest(clock=Clock())
    d.add("<b>злам</b>")
    assert "&lt;b&gt;" in d.render()


# ── Маршрути ──

@pytest.mark.parametrize("rid, floor_phrase, must", [
    ("b-102", "на 1 поверсі", "ліворуч у коридор лівого крила"),
    ("b-204", "на 2 поверх", "лівого крила"),
    ("b-306", "на 3 поверх", "праворуч у довгий коридор"),
    ("b-deanery", "на 2 поверх", "верхнього лівого блоку"),
    ("b-417", "на 4 поверх", "до правих сходів"),
    ("b-214", "на 2 поверх", "верхнього блоку"),
    ("b-wc-3", "на 3 поверх", "WC ліворуч"),
    ("b-aud1", "на 2 поверх", "центрального блоку"),
])
def test_routes_by_zone(dataset, rid, floor_phrase, must):
    text, verified = dataset.route_for(dataset.rooms[rid])
    assert floor_phrase in text and must in text and not verified
    assert "{start}" not in text


def test_route_uses_temporary_location(dataset):
    text, _ = dataset.route_for(dataset.rooms["b-lab5"])
    assert "на 2 поверх" in text and "лівого крила" in text


def test_no_route_without_zone(dataset):
    for rid in ["t-122", "t-lab4", "b-115", "b-lab14", "t-ak1"]:
        assert dataset.route_for(dataset.rooms[rid]) is None


def test_manual_route_overrides(dataset):
    room = dataset.rooms["b-214"]
    room.route = "Тестовий маршрут."
    try:
        assert dataset.route_for(room) == ("Тестовий маршрут.", True)
        assert "Тестовий маршрут." in format_room(room, dataset)
        assert "не перевірений" not in format_room(room, dataset)
    finally:
        room.route = None


def test_route_in_reply_with_unverified_note(dataset):
    text = format_room(dataset.rooms["b-214"], dataset)
    assert "🧭 <b>Як дійти:</b>" in text and "ще не перевірений на місці" in text


def test_all_zone_rooms_have_routes(dataset):
    missing = [r.id for r in dataset.rooms.values() if r.zone and dataset.route_for(r) is None]
    assert missing == []


# ── «Поруч» і найближчий WC ──
from bot.formatting import nearby_rooms, nearest_wc  # noqa: E402


def test_nearby_same_zone_and_floor(dataset):
    ids = [r.id for r in nearby_rooms(dataset.rooms["b-302"], dataset)]
    assert ids == ["b-lab8", "b-303", "b-304"]


def test_nearby_excludes_unverified_and_wc(dataset):
    ids = [r.id for r in nearby_rooms(dataset.rooms["b-203"], dataset)]
    assert "b-200" not in ids and "b-wc-2" not in ids and "b-201" in ids


def test_nearby_text(dataset):
    text = format_room(dataset.rooms["b-102"], dataset)
    assert "🧩 Поруч: лаб. №10, 103, З.К. РКС" in text


def test_lab5_nearby_starts_with_temp_room(dataset):
    assert "🧩 Поруч: 203," in format_room(dataset.rooms["b-lab5"], dataset)


@pytest.mark.parametrize("rid, wc", [("b-302", "b-wc-3"), ("b-405", "b-wc-4"), ("b-102", "b-wc-2"), ("b-115", "b-wc-2")])
def test_nearest_wc(dataset, rid, wc):
    assert nearest_wc(dataset.rooms[rid], dataset).id == wc


def test_wc_line_text(dataset):
    assert "🚻 Найближчий WC: на цьому ж поверсі, ліворуч від центрального коридору, жіночий" in \
        format_room(dataset.rooms["b-302"], dataset)
    assert "🚻 Найближчий WC: 2 поверх" in format_room(dataset.rooms["b-102"], dataset)


def test_no_nearby_for_tarnavskoho(dataset):
    text = format_room(dataset.rooms["t-122"], dataset)
    assert "Поруч" not in text and "WC" not in text


def test_wc_has_no_wc_line(dataset):
    assert "Найближчий WC" not in format_room(dataset.rooms["b-wc-2"], dataset)
