"""Тексти відповідей і плани поверхів."""

from pathlib import Path

from PIL import Image

from bot.formatting import UNVERIFIED, format_department, format_room
from bot.plans import PlanService
from bot.responses import plan_note


def test_room_text_basic(dataset):
    text = format_room(dataset.rooms["b-214"], dataset)
    assert "Спецлабораторія 214" in text
    assert "Драгоманова, 50 (Б)" in text
    assert "google.com/maps/search" in text
    assert "Поверх: 2" in text
    assert "Кафедра" not in text  # 2 поверх — адміністративний
    assert UNVERIFIED not in text


def test_unknown_type_hidden(dataset):
    text = format_room(dataset.rooms["b-102"], dataset)
    assert "Тип:" not in text
    assert "радіоелектронних" in text


def test_unverified_warning(dataset):
    assert UNVERIFIED in format_room(dataset.rooms["b-lab10"], dataset)


def test_lab10_hides_department(dataset):
    assert "Кафедра" not in format_room(dataset.rooms["b-lab10"], dataset)


def test_t_special_lab_probable_floor_no_department(dataset):
    text = format_room(dataset.rooms["t-210"], dataset)
    assert "ймовірно 2" in text
    assert "Кафедра" not in text
    assert UNVERIFIED in text


def test_codes_no_floor(dataset):
    text = format_room(dataset.rooms["t-ak1"], dataset)
    assert "Поверх" not in text and "Тип" not in text and UNVERIFIED in text


def test_lab5_temporary_text(dataset):
    text = format_room(dataset.rooms["b-lab5"], dataset)
    assert "Тимчасово" in text and "203" in text and "постійне" in text.lower()
    assert "системного проєктування" in text


def test_room_203_mentions_guest(dataset):
    assert "лабораторія №5" in format_room(dataset.rooms["b-203"], dataset)


def test_not_on_plan_text(dataset):
    assert "не позначене" in format_room(dataset.rooms["b-115"], dataset)


def test_department_text(dataset):
    text = format_department(dataset.departments["sp"], dataset)
    assert "Шувар" in text and "3 поверх" in text and "№5, №8, №9, №11" in text
    assert "Кабінет завідувача: Кабінет завідувача кафедри СП" in text
    assert "не вказано" in format_department(dataset.departments["opto"], dataset)


# ── Плани ──

def test_zone_plan_when_no_point(dataset, tmp_path: Path):
    ps = PlanService(dataset, tmp_path)
    plan = ps.plan_for(dataset.rooms["b-214"])
    assert plan.mark == "zone" and plan.zone_name == "верхній блок" and plan.floor == 2
    x1, y1, x2, y2 = dataset.zone_box(dataset.rooms["b-214"])
    with Image.open(plan.path) as im:
        r, g, b = im.getpixel((x1 + 2, (y1 + y2) // 2))  # на рамці — червоний
        assert r > 180 and g < 120
    assert plan_note(plan) == "🗺 На плані підсвічено зону: верхній блок."
    assert "підсвічено зону" in format_room(dataset.rooms["b-214"], dataset, plan_note=plan_note(plan))


def test_plain_plan_without_zone_or_point(dataset, tmp_path: Path):
    room = dataset.rooms["b-214"]
    old_zone = room.zone
    room.zone = None
    try:
        plan = PlanService(dataset, tmp_path).plan_for(room)
        assert plan.mark is None and plan.path.name == "drahomanova_2.jpg"
        assert plan_note(plan) == "🗺 Показано план 2 поверху."
    finally:
        room.zone = old_zone


def test_floor1_has_entrance_marker(dataset, tmp_path: Path):
    plan = PlanService(dataset, tmp_path).plan_for(dataset.rooms["b-102"])
    with Image.open(plan.path) as im:
        r, g, b = im.getpixel((372, 945))
        assert g > r and g > b  # зелена точка входу


def test_no_plan_for_rooms_not_on_plan(dataset, tmp_path: Path):
    ps = PlanService(dataset, tmp_path)
    for rid in ["b-115", "b-lab14", "b-313", "t-122", "t-lab4", "t-ak1"]:
        assert ps.plan_for(dataset.rooms[rid]) is None, rid


def test_marked_plan_is_rendered_and_cached(dataset, tmp_path: Path):
    room = dataset.rooms["b-214"]
    old = room.plan_x, room.plan_y
    room.plan_x, room.plan_y = 575, 270
    try:
        ps = PlanService(dataset, tmp_path)
        plan = ps.plan_for(room)
        assert plan.mark == "point" and plan.path.exists() and plan.path.parent == tmp_path
        assert plan_note(plan) is None
        with Image.open(plan.path) as im:
            assert im.getpixel((575, 270))[0] > 150  # червона точка в центрі мітки
        mtime = plan.path.stat().st_mtime_ns
        again = ps.plan_for(room)
        assert again.path == plan.path and again.path.stat().st_mtime_ns == mtime
        ps.remember_file_id(plan, "FILE123")
        assert ps.cached_file_id(again) == "FILE123"
    finally:
        room.plan_x, room.plan_y = old


def test_lab5_plan_points_to_203(dataset, tmp_path: Path):
    target = dataset.rooms["b-203"]
    target.plan_x, target.plan_y = 235, 860
    try:
        plan = PlanService(dataset, tmp_path).plan_for(dataset.rooms["b-lab5"])
        assert plan.floor == 2 and plan.mark == "point"
    finally:
        target.plan_x = target.plan_y = None


def test_lab5_zone_is_203_zone(dataset, tmp_path: Path):
    plan = PlanService(dataset, tmp_path).plan_for(dataset.rooms["b-lab5"])
    assert plan.floor == 2 and plan.mark == "zone" and plan.zone_name == "нижнє ліве крило"


def test_every_reply_fits_photo_caption(dataset):
    from bot.responses import CAPTION_LIMIT, visible_len
    note = "🗺 На плані підсвічено зону: праве крило, над правими сходами."
    worst = max(visible_len(format_room(r, dataset, plan_note=note)) for r in dataset.rooms.values())
    assert worst <= CAPTION_LIMIT


def test_visible_len_ignores_tags():
    from bot.responses import visible_len
    assert visible_len('<b>a</b> <a href="https://x.y/very/long">b</a> &amp; 🧭') == len("a b & ") + 2
