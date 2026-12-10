"""Реальні дані валідні; зламані дані дають зрозумілі помилки."""

import shutil
from pathlib import Path

import pytest
import yaml

from bot.data_loader import DataError, load_dataset

ROOT = Path(__file__).resolve().parent.parent


def test_real_data_is_valid(dataset):
    assert len(dataset.buildings) == 2
    assert len(dataset.departments) == 6
    assert len(dataset.rooms) > 90


def test_ids_unique_and_numbers_normalized(dataset):
    assert dataset.rooms["b-405a"].number == "405а"
    assert dataset.rooms["t-129a"].number == "129а"
    assert dataset.rooms["t-ak1"].number == "АК-1"


def test_unverified_rooms(dataset):
    unverified = {r.id for r in dataset.rooms.values() if not r.verified}
    expected = {
        "b-lab10", "b-lab14", "b-115", "b-117", "b-200", "b-313", "b-406", "b-408",
        "t-210", "t-218", "t-223", "t-313", "t-405", "t-412", "t-412a", "t-414", "t-416",
        "t-422", "t-423", "t-424", "t-ak1", "t-p002",
    }
    assert unverified == expected


def test_tarnavskoho_has_no_plans(dataset):
    assert dataset.buildings["tarnavskoho"].plans == {}
    assert not any(r.on_plan for r in dataset.rooms.values() if r.building == "tarnavskoho")


def test_lab5_temporary(dataset):
    lab5 = dataset.rooms["b-lab5"]
    assert lab5.temporary_location.room == "b-203"
    assert dataset.hosted["b-203"] == [lab5]


def test_plan_files_present(dataset):
    for floor in (1, 2, 3, 4):
        assert dataset.plan_path("drahomanova", floor) is not None


def test_coords_file_has_only_entrance():
    raw = yaml.safe_load((ROOT / "data" / "plan_coords.yaml").read_text(encoding="utf-8"))
    assert raw == {"coords": {"drahomanova_entrance": {"x": 372, "y": 945}}}


def test_entrance_loaded(dataset):
    b = dataset.buildings["drahomanova"]
    assert (b.entrance_x, b.entrance_y) == (372, 945)


def test_every_room_on_plan_has_zone(dataset):
    missing = [r.id for r in dataset.rooms.values() if r.on_plan and dataset.zone_box(r) is None]
    assert missing == []


@pytest.mark.parametrize("rid, zone", [
    ("b-lab10", "lower-left"), ("b-204", "lower-left"), ("b-deanery", "upper-left"),
    ("b-214", "upper"), ("b-aud1", "center"), ("b-lab9", "lower-right"),
    ("b-wc-3", "corridor-left"), ("b-417", "right-wing"), ("b-lab-semiconductor", "right-wing"),
])
def test_room_zones(dataset, rid, zone):
    assert dataset.rooms[rid].zone == zone


# ── Зламані дані ──

@pytest.fixture
def sandbox(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "data", tmp_path / "data")
    shutil.copytree(ROOT / "assets", tmp_path / "assets")
    return tmp_path


def _load(sandbox: Path):
    d = sandbox / "data"
    return load_dataset(d / "rooms.yaml", d / "plan_coords.yaml", sandbox, zones_path=d / "plan_zones.yaml")


def _edit_zones(sandbox: Path, fn) -> None:
    path = sandbox / "data" / "plan_zones.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def test_zone_box_out_of_image(sandbox):
    _edit_zones(sandbox, lambda d: d["buildings"]["drahomanova"]["floors"][1].update({"center": [0, 0, 5000, 10]}))
    with pytest.raises(DataError, match="за межами плану"):
        _load(sandbox)


def test_zone_box_inverted(sandbox):
    _edit_zones(sandbox, lambda d: d["buildings"]["drahomanova"]["floors"][1].update({"center": [300, 0, 100, 10]}))
    with pytest.raises(DataError, match="x1 < x2"):
        _load(sandbox)


def test_room_zone_missing_on_floor(sandbox):
    def bad(data):
        next(r for r in data["rooms"] if r["id"] == "b-102")["zone"] = "upper-left"  # на 1 поверсі такої зони немає
    _edit_rooms(sandbox, bad)
    with pytest.raises(DataError, match="b-102.*upper-left"):
        _load(sandbox)


def test_zone_requires_on_plan(sandbox):
    def bad(data):
        next(r for r in data["rooms"] if r["id"] == "b-115")["zone"] = "center"
    _edit_rooms(sandbox, bad)
    with pytest.raises(DataError, match="b-115.*on_plan"):
        _load(sandbox)


def _edit_rooms(sandbox: Path, fn) -> None:
    path = sandbox / "data" / "rooms.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    fn(data)
    path.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _write_coords(sandbox: Path, coords: dict) -> None:
    (sandbox / "data" / "plan_coords.yaml").write_text(
        yaml.safe_dump({"coords": coords}, allow_unicode=True), encoding="utf-8"
    )


def test_error_names_the_record(sandbox):
    def bad(data):
        room = next(r for r in data["rooms"] if r["id"] == "b-214")
        room["floor"] = "другий"
    _edit_rooms(sandbox, bad)
    with pytest.raises(DataError) as exc:
        _load(sandbox)
    assert "b-214" in str(exc.value) and "floor" in str(exc.value)


def test_duplicate_id(sandbox):
    _edit_rooms(sandbox, lambda d: d["rooms"].append(dict(d["rooms"][0])))
    with pytest.raises(DataError, match="дублікат 'b-lab10'"):
        _load(sandbox)


def test_unknown_department(sandbox):
    def bad(data):
        next(r for r in data["rooms"] if r["id"] == "b-102")["department"] = "nope"
    _edit_rooms(sandbox, bad)
    with pytest.raises(DataError, match="b-102.*невідома кафедра"):
        _load(sandbox)


def test_computer_lab_requires_number(sandbox):
    def bad(data):
        del next(r for r in data["rooms"] if r["id"] == "b-lab9")["lab_number"]
    _edit_rooms(sandbox, bad)
    with pytest.raises(DataError, match="b-lab9"):
        _load(sandbox)


def test_yaml_syntax_error(sandbox):
    (sandbox / "data" / "rooms.yaml").write_text("rooms: [\n", encoding="utf-8")
    with pytest.raises(DataError, match="синтаксису YAML"):
        _load(sandbox)


def test_coords_merged(sandbox):
    _write_coords(sandbox, {"b-214": {"x": 575, "y": 270}, "drahomanova_entrance": {"x": 370, "y": 935}})
    ds = _load(sandbox)
    assert (ds.rooms["b-214"].plan_x, ds.rooms["b-214"].plan_y) == (575, 270)
    assert ds.buildings["drahomanova"].entrance_x == 370


def test_coords_conflict_with_rooms_yaml(sandbox):
    def with_xy(data):
        room = next(r for r in data["rooms"] if r["id"] == "b-214")
        room["plan_x"], room["plan_y"] = 10, 10
    _edit_rooms(sandbox, with_xy)
    _write_coords(sandbox, {"b-214": {"x": 575, "y": 270}})
    with pytest.raises(DataError, match="b-214.*і в rooms.yaml"):
        _load(sandbox)


def test_coords_unknown_id(sandbox):
    _write_coords(sandbox, {"b-9999": {"x": 1, "y": 1}})
    with pytest.raises(DataError, match="b-9999"):
        _load(sandbox)


def test_coords_for_room_not_on_plan(sandbox):
    _write_coords(sandbox, {"b-115": {"x": 1, "y": 1}})
    with pytest.raises(DataError, match="b-115.*on_plan: false"):
        _load(sandbox)


def test_coords_out_of_image(sandbox):
    _write_coords(sandbox, {"b-214": {"x": 99999, "y": 10}})
    with pytest.raises(DataError, match="за межами плану"):
        _load(sandbox)


# ── Формат токена ──
import pytest as _pytest  # noqa: E402
from pydantic import ValidationError as _VE  # noqa: E402

from bot.config import Settings as _Settings  # noqa: E402

GOOD = "1234567890:" + "A" * 35


@_pytest.mark.parametrize("token", [GOOD, f" {GOOD} ", f'"{GOOD}"'])
def test_token_ok(token):
    assert _Settings(bot_token=token).bot_token == GOOD


@_pytest.mark.parametrize("token", ["", "123456789:replace-me", "bot" + GOOD, "1234567890:short", GOOD[:-20] + " " + "A" * 20])
def test_token_bad(token):
    with _pytest.raises(_VE):
        _Settings(bot_token=token)
