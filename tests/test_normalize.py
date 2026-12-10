"""Нормалізація запитів — усі приклади з «Правил пошуку»."""

import pytest

from bot.normalize import DRAHOMANOVA as B
from bot.normalize import TARNAVSKOHO as T
from bot.normalize import parse_query


def p(text: str) -> tuple[str, str, str | None]:
    q = parse_query(text)
    return q.mode, q.value, q.building


@pytest.mark.parametrize("text, building", [
    ("Б 204", B), ("204 Б", B), ("б204", B), ("204б", B), ("B 204", B),
    ("т122", T), ("Т 122", T), ("122 т", T), ("t122", T),
])
def test_building_letters(text, building):
    mode, value, b = p(text)
    assert mode == "number"
    assert b == building
    assert value in ("204", "122")


@pytest.mark.parametrize("text", ["3", "3 ауд", "ауд 3", "аудиторія 3", "3 АУД", "  ауд.  3 ", "Аудиторія 3", "каб 3", "кабінет 3"])
def test_auditorium_3(text):
    assert p(text) == ("number", "3", None)


def test_5_and_no5_are_different():
    assert p("5") == ("number", "5", None)
    assert p("№5") == ("computer_lab", "5", None)


@pytest.mark.parametrize("text", ["№9", "№ 9", "комп 9", "лаб №9", "комп'ютерна лабораторія 9", "КОМП 9"])
def test_computer_lab_9(text):
    assert p(text) == ("computer_lab", "9", None)


@pytest.mark.parametrize("text", ["лаб 9", "лабораторія 9", "л 9", "л.9", "Л.9", "лаб9"])
def test_lab_word_9(text):
    assert p(text) == ("lab", "9", None)


@pytest.mark.parametrize("text", ["л.405", "л 405", "лаб 405", "л405"])
def test_lab_405(text):
    assert p(text) == ("lab", "405", None)


@pytest.mark.parametrize("text", ["к.313", "к 313", "К.313", "к313"])
def test_k_prefix(text):
    assert p(text) == ("number", "313", None)


@pytest.mark.parametrize("text", ["405a", "405а", "405 а", "405 A", "405А", "ауд 405а"])
def test_latin_cyrillic_a(text):
    assert p(text) == ("number", "405а", None)


@pytest.mark.parametrize("text", ["АК-1", "ак1", "ак 1", "АК 1", "ak-1", "ак-01"])
def test_code_ak1(text):
    mode, value, _ = p(text)
    assert (mode, value) == ("code", "АК-1")


@pytest.mark.parametrize("text", ["П-002", "п002", "п-02", "п 002", "П2", "п-2"])
def test_code_p002(text):
    mode, value, _ = p(text)
    assert (mode, value) == ("code", "П-002")


def test_code_with_building():
    assert p("т ак-1") == ("code", "АК-1", T)


def test_special_lab_word():
    assert p("спецлаб 214") == ("special_lab", "214", None)


def test_full_building_name_with_house_number():
    assert p("Драгоманова 50 214") == ("number", "214", B)
    assert p("Тарнавського 107, 122") == ("number", "122", T)


@pytest.mark.parametrize("text", ["деканат", "Буфет", "туалет", "WC", "кафедра оптоелектроніки", "З.К. РКС"])
def test_text_mode(text):
    assert parse_query(text).mode == "text"


def test_text_is_normalized():
    q = parse_query("  Кафедра   Комп’ютерних  ")
    assert q.value == "кафедра комп'ютерних"


@pytest.mark.parametrize("text", ["", "   ", "..."])
def test_empty(text):
    assert parse_query(text).mode == "empty"


def test_two_numbers_is_text():
    assert parse_query("214 215").mode == "text"
