"""Розбір запиту користувача в структурований вигляд.

Приклади:
    "Б 204"     → number 204, корпус Б
    "№ 9"       → computer_lab 9
    "лаб 9"     → lab 9 (у пошуку: комп. лаб. №9, якщо така є, інакше спецлаб 9)
    "л.405"     → lab 405
    "к.313"     → number 313
    "405 a"     → number 405а
    "ак1"       → code АК-1
    "деканат"   → text
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

QueryMode = Literal["number", "lab", "computer_lab", "special_lab", "code", "text", "empty"]

DRAHOMANOVA = "drahomanova"
TARNAVSKOHO = "tarnavskoho"

_APOSTROPHES = "’ʼ`´‘"
_LETTER_TOKENS = {"б": DRAHOMANOVA, "b": DRAHOMANOVA, "т": TARNAVSKOHO, "t": TARNAVSKOHO}
_NAME_TOKENS = {"драгоманова": DRAHOMANOVA, "тарнавського": TARNAVSKOHO}
_BUILDING_HOUSE_NUMBERS = {DRAHOMANOVA: "50", TARNAVSKOHO: "107"}

_FILLER = {
    "ауд", "аудит", "аудиторія", "аудиторії", "аудиторію", "аудиторiя",
    "каб", "кабінет", "кабінеті", "к", "кім", "кімн", "кімната",
    "корпус", "корп", "вул", "вулиця", "ген", "генерала", "приміщення",
}
_LAB_WORDS = {"л", "лаб", "лабораторія", "лабораторії", "лабораторію", "лабка"}
_COMP_WORDS = {"№", "комп", "компютерна", "комп'ютерна", "комп'ютерний", "компютерний"}
_SPECIAL_WORDS = {"спецлаб", "спецлабораторія", "спецлабораторії"}
_SUFFIX_LETTERS = {"а", "a"}

_CODE_AK = re.compile(r"(б|т|b|t)?(?:ак|ak)(\d{1,3})(б|т|b|t)?")
_CODE_P = re.compile(r"(б|т|b|t)?(?:п|p)(\d{1,3})(б|т|b|t)?")


@dataclass(frozen=True)
class ParsedQuery:
    raw: str
    mode: QueryMode
    value: str  # номер («405а»), код («АК-1») або нормалізований текст
    building: str | None = None


def normalize_text(text: str) -> str:
    """Регістр, апострофи, розділові знаки, зайві пробіли."""
    s = text.strip().lower()
    for ch in _APOSTROPHES:
        s = s.replace(ch, "'")
    s = s.replace("№", " № ")
    s = re.sub(r"[.,;:!?()\[\]{}\"«»/\\_+*=]", " ", s)
    s = re.sub(r"\s*-\s*", "-", s)
    return " ".join(s.split())


def _split_letters_digits(s: str) -> str:
    s = re.sub(r"(?<=[^\W\d_])(?=\d)", " ", s)
    s = re.sub(r"(?<=\d)(?=[^\W\d_])", " ", s)
    return s


def _building_of(*letters: str | None) -> str | None:
    found = {_LETTER_TOKENS[x] for x in letters if x}
    return found.pop() if len(found) == 1 else None


def parse_query(raw: str) -> ParsedQuery:
    text = normalize_text(raw)
    if not text:
        return ParsedQuery(raw=raw, mode="empty", value="")

    compact = re.sub(r"[\s\-']", "", text)
    if m := _CODE_AK.fullmatch(compact):
        return ParsedQuery(raw, "code", f"АК-{int(m.group(2))}", _building_of(m.group(1), m.group(3)))
    if m := _CODE_P.fullmatch(compact):
        return ParsedQuery(raw, "code", f"П-{int(m.group(2)):03d}", _building_of(m.group(1), m.group(3)))

    tokens = _split_letters_digits(text.replace("-", " ")).split()
    buildings: set[str] = set()
    building_by_name = False
    comp = lab = special = False
    numbers: list[str] = []
    rest: list[str] = []

    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isdigit():
            number = str(int(tok))
            if i + 1 < len(tokens) and tokens[i + 1] in _SUFFIX_LETTERS:
                number += "а"
                i += 1
            numbers.append(number)
        elif tok in _LETTER_TOKENS:
            buildings.add(_LETTER_TOKENS[tok])
        elif tok in _NAME_TOKENS:
            buildings.add(_NAME_TOKENS[tok])
            building_by_name = True
        elif tok in _COMP_WORDS:
            comp = True
        elif tok in _LAB_WORDS:
            lab = True
        elif tok in _SPECIAL_WORDS:
            special = True
        elif tok in _FILLER:
            pass
        else:
            rest.append(tok)
        i += 1

    building = buildings.pop() if len(buildings) == 1 else None

    # «Драгоманова 50 214» → номер будинку не є номером приміщення
    if building_by_name and building and len(numbers) == 2:
        house = _BUILDING_HOUSE_NUMBERS[building]
        if house in numbers:
            numbers.remove(house)

    if not rest and len(numbers) == 1:
        number = numbers[0]
        if comp:
            if not number.isdigit():
                return ParsedQuery(raw, "text", text, building)
            return ParsedQuery(raw, "computer_lab", number, building)
        if special:
            return ParsedQuery(raw, "special_lab", number, building)
        if lab:
            return ParsedQuery(raw, "lab", number, building)
        return ParsedQuery(raw, "number", number, building)

    return ParsedQuery(raw, "text", text, building)
