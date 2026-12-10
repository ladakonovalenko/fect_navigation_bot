"""Пошук приміщень і кафедр."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Literal

from rapidfuzz import fuzz, process

from bot.data_loader import Dataset
from bot.models import Department, Room
from bot.normalize import ParsedQuery, normalize_text, parse_query

SearchStatus = Literal["found", "choose_building", "multiple", "departments", "not_found", "empty"]

MAX_SUGGESTIONS = 3
FUZZY_CUTOFF = 70


@dataclass(frozen=True)
class Suggestion:
    room: Room | None = None
    department: Department | None = None

    @property
    def key(self) -> str:
        return f"room:{self.room.id}" if self.room else f"dept:{self.department.id}"  # type: ignore[union-attr]


@dataclass
class SearchResult:
    status: SearchStatus
    query: ParsedQuery
    rooms: list[Room] = field(default_factory=list)
    departments: list[Department] = field(default_factory=list)
    suggestions: list[Suggestion] = field(default_factory=list)


class SearchEngine:
    def __init__(self, dataset: Dataset) -> None:
        self.ds = dataset
        self.by_number: dict[str, list[Room]] = defaultdict(list)
        self.by_lab: dict[int, list[Room]] = defaultdict(list)
        self.room_names: list[tuple[str, Room]] = []  # (нормалізована назва/аліас, приміщення)
        fuzzy_choices: list[str] = []
        self._fuzzy_targets: list[Suggestion] = []

        for room in dataset.rooms.values():
            if room.number:
                self.by_number[room.number].append(room)
            if room.lab_number is not None:
                self.by_lab[room.lab_number].append(room)
            names = [n for n in [room.name, *room.aliases] if n]
            for name in names:
                self.room_names.append((normalize_text(name), room))
            labels = list(names)
            if room.number:
                labels.append(room.number)
            if room.lab_number is not None:
                labels.append(f"№{room.lab_number}")
            for label in labels:
                fuzzy_choices.append(normalize_text(label).replace(" ", ""))
                self._fuzzy_targets.append(Suggestion(room=room))

        for dept in dataset.departments.values():
            for label in [dept.name, *dept.synonyms, *( [dept.short] if dept.short else [] )]:
                fuzzy_choices.append(normalize_text(label).replace(" ", ""))
                self._fuzzy_targets.append(Suggestion(department=dept))
        self._fuzzy_choices = fuzzy_choices

    # ───────────────────────────── публічне API ─────────────────────────────

    def search(self, raw: str) -> SearchResult:
        q = parse_query(raw)
        if q.mode == "empty":
            return SearchResult("empty", q)
        if q.mode == "text":
            return self._search_text(q)

        candidates = self._candidates(q)
        if q.building:
            candidates = [r for r in candidates if r.building == q.building]
        return self._result_from_candidates(q, candidates)

    def room(self, room_id: str) -> Room | None:
        return self.ds.rooms.get(room_id)

    def department(self, dept_id: str) -> Department | None:
        return self.ds.departments.get(dept_id)

    # ───────────────────────────── номери ─────────────────────────────

    def _candidates(self, q: ParsedQuery) -> list[Room]:
        if q.mode == "number":
            return list(self.by_number.get(q.value, []))
        if q.mode == "code":
            return list(self.by_number.get(q.value, []))
        if q.mode == "computer_lab":
            return list(self.by_lab.get(int(q.value), []))
        if q.mode == "special_lab":
            return self._numbered_labs(q.value)
        if q.mode == "lab":
            # «лаб 9» → комп. лаб. №9, якщо така існує (з урахуванням корпусу); інакше спецлаб «9».
            if q.value.isdigit():
                labs = self.by_lab.get(int(q.value), [])
                if q.building:
                    labs = [r for r in labs if r.building == q.building]
                if labs:
                    return list(labs)
            return self._numbered_labs(q.value)
        return []

    def _numbered_labs(self, number: str) -> list[Room]:
        return [r for r in self.by_number.get(number, []) if r.kind in ("special_lab", "unknown")]

    def _result_from_candidates(self, q: ParsedQuery, candidates: list[Room]) -> SearchResult:
        if len(candidates) == 1:
            return SearchResult("found", q, rooms=candidates)
        if len(candidates) > 1:
            buildings = {r.building for r in candidates}
            status: SearchStatus = "choose_building" if len(buildings) == len(candidates) else "multiple"
            order = list(self.ds.buildings)
            candidates.sort(key=lambda r: order.index(r.building))
            return SearchResult(status, q, rooms=candidates)
        return SearchResult("not_found", q, suggestions=self._number_suggestions(q))

    def _number_suggestions(self, q: ParsedQuery) -> list[Suggestion]:
        out: list[Suggestion] = []
        value = q.value

        def add_rooms(rooms: list[Room]) -> None:
            preferred = sorted(rooms, key=lambda r: r.building != q.building)
            out.extend(Suggestion(room=r) for r in preferred)

        if q.mode in ("number", "lab", "special_lab"):
            if value.isdigit():
                add_rooms(self.by_lab.get(int(value), []))  # «т4» → №4 (Т)
            add_rooms(self.by_number.get(value, []))  # той самий номер в іншому корпусі
        elif q.mode == "computer_lab":
            add_rooms(self.by_number.get(value, []))  # «№214» → 214
        elif q.mode == "code":
            add_rooms(self.by_number.get(value, []))

        probe = f"№{value}" if q.mode == "computer_lab" else value.lower()
        out.extend(self._fuzzy(probe, scorer=fuzz.ratio))
        return self._dedupe(out)

    # ───────────────────────────── текст ─────────────────────────────

    def _search_text(self, q: ParsedQuery) -> SearchResult:
        text = q.value
        tokens = set(text.split())

        # Точний збіг з назвою/аліасом («З.К. СП», «деканат») — одразу це приміщення,
        # якщо запит не збігається ще й з назвою/синонімом кафедри (збіг лише за абревіатурою не рахується).
        exact = [room for name, room in self.room_names
                 if name == text and (not q.building or room.building == q.building)]
        if len({r.id for r in exact}) == 1 and not any(
            self._dept_matches(d, text, set(), use_short=False) for d in self.ds.departments.values()
        ):
            return SearchResult("found", q, rooms=[exact[0]])

        rooms: list[Room] = []
        for name, room in self.room_names:
            if q.building and room.building != q.building:
                continue
            if name in text or (len(text) >= 4 and text in name):
                if room not in rooms:
                    rooms.append(room)

        departments: list[Department] = []
        for dept in self.ds.departments.values():
            if self._dept_matches(dept, text, tokens):
                departments.append(dept)

        if len(rooms) == 1 and not departments:
            return SearchResult("found", q, rooms=rooms)
        if departments and not rooms:
            return SearchResult("departments", q, departments=departments)
        if rooms or departments:
            return SearchResult("multiple", q, rooms=rooms, departments=departments)
        return SearchResult("not_found", q, suggestions=self._dedupe(self._fuzzy(text.replace(" ", ""))))

    @staticmethod
    def _dept_matches(dept: Department, text: str, tokens: set[str], use_short: bool = True) -> bool:
        if use_short and dept.short and normalize_text(dept.short) in tokens:
            return True
        name = normalize_text(dept.name)
        if len(text) >= 4 and text in name:
            return True
        for syn in dept.synonyms:
            syn_n = normalize_text(syn)
            if syn_n in text or (len(text) >= 4 and text in syn_n):
                return True
        return False

    # ───────────────────────────── нечіткий пошук ─────────────────────────────

    def _fuzzy(self, probe: str, scorer=fuzz.WRatio) -> list[Suggestion]:
        if not probe:
            return []
        matches = process.extract(
            probe, self._fuzzy_choices, scorer=scorer, limit=15, score_cutoff=FUZZY_CUTOFF
        )
        return [self._fuzzy_targets[idx] for _, _, idx in matches]

    @staticmethod
    def _dedupe(items: list[Suggestion]) -> list[Suggestion]:
        seen: set[str] = set()
        out: list[Suggestion] = []
        for s in items:
            if s.key not in seen:
                seen.add(s.key)
                out.append(s)
            if len(out) == MAX_SUGGESTIONS:
                break
        return out
