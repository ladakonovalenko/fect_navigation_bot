"""Пошук: правила факультету, дублікати, підказки, назви, кафедри."""

import pytest

from bot.search import SearchEngine


def ids(rooms):
    return [r.id for r in rooms]


def found(engine: SearchEngine, q: str) -> str:
    r = engine.search(q)
    assert r.status == "found", f"{q!r}: {r.status} {ids(r.rooms)}"
    return r.rooms[0].id


# ── Корпуси ──
@pytest.mark.parametrize("q", ["Б 204", "204 Б", "б204", "204", "B 204"])
def test_b204(engine, q):
    assert found(engine, q) == "b-204"


@pytest.mark.parametrize("q", ["т122", "Т 122", "122 т", "122"])
def test_t122(engine, q):
    assert found(engine, q) == "t-122"


# ── Аудиторії 1–5 ──
@pytest.mark.parametrize("q", ["3", "3 ауд", "ауд 3", "аудиторія 3", "3 АУД"])
def test_auditorium_3(engine, q):
    assert found(engine, q) == "b-aud3"


@pytest.mark.parametrize("n", ["1", "2", "3", "4", "5"])
def test_auditoriums_1_5_only_in_b(engine, n):
    assert found(engine, n) == f"b-aud{n}"


def test_5_vs_no5(engine):
    assert found(engine, "5") == "b-aud5"
    assert found(engine, "№5") == "b-lab5"


# ── Комп. лабораторії ──
@pytest.mark.parametrize("q", ["лаб 9", "лабораторія 9", "№9", "№ 9", "комп 9", "л 9", "л.9"])
def test_computer_lab_9(engine, q):
    assert found(engine, q) == "b-lab9"


def test_computer_lab_room_number(engine):
    assert found(engine, "101") == "b-lab10"
    assert found(engine, "№10") == "b-lab10"
    assert found(engine, "205") == "b-lab9"


@pytest.mark.parametrize("q, rid", [("№4", "t-lab4"), ("лаб 12", "t-lab12"), ("№ 1", "t-lab1")])
def test_tarnavskoho_computer_labs(engine, q, rid):
    assert found(engine, q) == rid


# ── Спецлабораторії ──
@pytest.mark.parametrize("q", ["л.405", "л 405", "лаб 405"])
def test_special_lab_405_asks_building(engine, q):
    r = engine.search(q)
    assert r.status == "choose_building"
    assert ids(r.rooms) == ["b-405", "t-405"]
    assert all(room.kind == "special_lab" for room in r.rooms)


def test_special_lab_with_building(engine):
    assert found(engine, "Б л.405") == "b-405"
    assert found(engine, "лаб 405 т") == "t-405"
    assert found(engine, "л 214") == "b-214"


# ── к.313 і дублікати ──
@pytest.mark.parametrize("q", ["313", "к.313", "к 313"])
def test_313_asks_building(engine, q):
    r = engine.search(q)
    assert r.status == "choose_building"
    assert ids(r.rooms) == ["b-313", "t-313"]


@pytest.mark.parametrize("n", ["312", "313", "405", "406", "407", "412", "413", "414", "416"])
def test_duplicates_ask_building(engine, n):
    r = engine.search(n)
    assert r.status == "choose_building"
    assert {room.building for room in r.rooms} == {"drahomanova", "tarnavskoho"}


def test_duplicates_detected_automatically(dataset):
    assert dataset.duplicate_numbers() == {"312", "313", "405", "406", "407", "412", "413", "414", "416"}


@pytest.mark.parametrize("q, rid", [("Б 313", "b-313"), ("т313", "t-313"), ("к.313 т", "t-313"), ("406 Т", "t-406")])
def test_duplicates_with_building(engine, q, rid):
    assert found(engine, q) == rid


# ── 405а ──
@pytest.mark.parametrize("q", ["405a", "405а", "405 а"])
def test_405a(engine, q):
    assert found(engine, q) == "b-405a"


def test_412a_in_t(engine):
    assert found(engine, "412a") == "t-412a"


# ── Спецкоди Тарнавського ──
@pytest.mark.parametrize("q", ["АК-1", "ак1", "ак 1"])
def test_ak1(engine, q):
    assert found(engine, q) == "t-ak1"


@pytest.mark.parametrize("q", ["П-002", "п002", "п-02", "п 002"])
def test_p002(engine, q):
    assert found(engine, q) == "t-p002"


# ── Не знайдено + підказки ──
def test_t4_suggests_computer_lab(engine):
    r = engine.search("т4")
    assert r.status == "not_found"
    assert r.suggestions[0].room.id == "t-lab4"


def test_t3_suggests_computer_lab(engine):
    r = engine.search("т 3")
    assert r.status == "not_found"
    assert r.suggestions[0].room.id == "t-lab3"


def test_wrong_building_suggests_other(engine):
    r = engine.search("т 204")
    assert r.status == "not_found"
    assert "b-204" in [s.room.id for s in r.suggestions if s.room]


def test_typo_suggestion(engine):
    r = engine.search("2144")
    assert r.status == "not_found"
    assert r.suggestions and r.suggestions[0].room.id == "b-214"


def test_max_3_suggestions(engine):
    for q in ["2144", "т4", "№214", "деканатт", "xyz"]:
        assert len(engine.search(q).suggestions) <= 3


def test_nonsense_not_found(engine):
    r = engine.search("абракадабра")
    assert r.status == "not_found"


# ── За назвою ──
@pytest.mark.parametrize("q, rid", [
    ("деканат", "b-deanery"), ("Деканат", "b-deanery"), ("де деканат?", "b-deanery"),
    ("буфет", "b-buffet"), ("гардероб", "b-wardrobe"), ("самоврядування", "b-self-government"),
    ("лабораторія мікросистем", "b-lab-microsystems"), ("З.К. СП", "b-zk-sp"), ("склад", "b-storage"),
])
def test_by_name(engine, q, rid):
    assert found(engine, q) == rid


@pytest.mark.parametrize("q", ["туалет", "WC", "wc"])
def test_toilets(engine, q):
    r = engine.search(q)
    assert r.status == "multiple"
    assert set(ids(r.rooms)) == {"b-wc-2", "b-wc-3", "b-wc-4"}


@pytest.mark.parametrize("q, dept", [
    ("оптоелектроніка", "opto"), ("оптоелектроніки", "opto"),
    ("радіофізика", "radiophys"), ("радіофізики", "radiophys"),
    ("сенсорна", "sensor"), ("сенсорики", "sensor"), ("напівпровідникова", "sensor"),
    ("системне проєктування", "sp"), ("системне проектування", "sp"),
    ("біомедична", "fbe"), ("радіоелектронних", "rks"),
    ("РКС", "rks"), ("сп", "sp"), ("ФБЕ", "fbe"),
    ("кафедра оптоелектроніки", "opto"),
])
def test_departments(engine, q, dept):
    r = engine.search(q)
    assert dept in [d.id for d in r.departments], f"{q!r}: {r.status}"


def test_semiconductor_lab_and_department(engine):
    r = engine.search("напівпровідникової електроніки")
    assert "b-lab-semiconductor" in ids(r.rooms)
    assert "sensor" in [d.id for d in r.departments]


# ── Кафедри приміщень (правило поверху й винятки) ──
@pytest.mark.parametrize("rid, dept", [
    ("b-102", "rks"), ("b-214", None), ("b-302", "sp"), ("b-405", "fbe"),
    ("b-aud1", None), ("b-aud3", None), ("b-aud4", None), ("b-aud5", None),
    ("b-lab5", "sp"), ("b-lab8", "sp"), ("b-lab9", "sp"), ("b-lab11", "sp"),
    ("b-lab10", None), ("b-lab14", None),
    ("b-lab-microsystems", "rks"), ("b-lab-semiconductor", "rks"),
    ("t-122", None), ("t-213", "opto"), ("t-312", "radiophys"), ("t-406", "sensor"),
    ("t-lab4", None), ("t-lab7", "opto"), ("t-lab1", "radiophys"),
    ("t-210", None), ("t-405", None), ("t-ak1", None),
])
def test_department_rule(dataset, rid, dept):
    d = dataset.department_for(dataset.rooms[rid])
    assert (d.id if d else None) == dept
