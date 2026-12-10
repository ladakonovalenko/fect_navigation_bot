"""Pydantic-моделі даних: корпуси, поверхи, кафедри, приміщення."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

RoomKind = Literal["auditorium", "computer_lab", "special_lab", "service", "unknown"]

# Спеціальні значення поля department у приміщення.
DEPT_INHERIT = "inherit"  # кафедра береться з поверху
DEPT_NONE = "none"  # кафедри немає (загальна аудиторія, службове)
DEPT_UNKNOWN = "unknown"  # кафедра невідома — не показуємо
DEPT_SPECIAL = {DEPT_INHERIT, DEPT_NONE, DEPT_UNKNOWN}

ID_PATTERN = r"^[a-z0-9][a-z0-9-]*$"
_NUMBER_RE = re.compile(r"^(\d+)\s*([аa])?$", re.IGNORECASE)


def normalize_room_number(value: str) -> str:
    """'405a' / '405 А' → '405а'; коди (АК-1, П-002) → верхній регістр."""
    value = value.strip()
    m = _NUMBER_RE.match(value)
    if m:
        return str(int(m.group(1))) + ("а" if m.group(2) else "")
    return value.upper()


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Building(_Strict):
    id: str = Field(pattern=ID_PATTERN)
    letter: str = Field(min_length=1, max_length=2)
    short_name: str
    address: str
    plans: dict[int, str] = Field(default_factory=dict)
    entrance: str | None = None
    # Заповнюються з data/plan_coords.yaml (ключ "<id>_entrance"), точка на плані 1 поверху.
    entrance_x: int | None = None
    entrance_y: int | None = None


class Floor(_Strict):
    building: str
    number: int
    department: str | None = None
    note: str | None = None


class Department(_Strict):
    id: str = Field(pattern=ID_PATTERN)
    name: str
    short: str | None = None
    head: str | None = None
    head_office: str | None = None  # id приміщення
    synonyms: list[str] = Field(default_factory=list)


class TemporaryLocation(_Strict):
    room: str  # id приміщення, де зараз тимчасово знаходиться
    note: str


class Room(_Strict):
    id: str = Field(pattern=ID_PATTERN)
    building: str
    kind: RoomKind
    number: str | None = None
    lab_number: int | None = None
    name: str | None = None
    aliases: list[str] = Field(default_factory=list)
    floor: int | None = None
    floor_confirmed: bool = True
    verified: bool = True
    location: str | None = None
    temporary_location: TemporaryLocation | None = None
    on_plan: bool = False
    plan_x: int | None = Field(default=None, ge=0)
    plan_y: int | None = Field(default=None, ge=0)
    department: str = DEPT_INHERIT
    zone: str | None = None  # id зони на плані (data/plan_zones.yaml)
    route: str | None = None
    note: str | None = None

    @field_validator("number", mode="before")
    @classmethod
    def _norm_number(cls, v: object) -> object:
        if v is None:
            return None
        return normalize_room_number(str(v))

    @model_validator(mode="after")
    def _check(self) -> "Room":
        if self.kind == "computer_lab" and self.lab_number is None:
            raise ValueError("комп'ютерна лабораторія повинна мати lab_number")
        if self.kind != "computer_lab" and self.lab_number is not None:
            raise ValueError("lab_number дозволений лише для kind: computer_lab")
        if self.number is None and self.name is None and self.lab_number is None:
            raise ValueError("потрібне хоча б одне з полів: number, name, lab_number")
        if (self.plan_x is None) != (self.plan_y is None):
            raise ValueError("plan_x і plan_y задаються лише разом")
        if self.plan_x is not None and not self.on_plan:
            raise ValueError("координати задані, але on_plan: false")
        if self.zone is not None and not self.on_plan:
            raise ValueError("zone задана, але on_plan: false")
        if not self.floor_confirmed and self.floor is None:
            raise ValueError("floor_confirmed: false має сенс лише з вказаним floor")
        return self


Box = tuple[int, int, int, int]


class BuildingZones(_Strict):
    names: dict[str, str]  # id зони → назва для людей
    routes: dict[str, str] = Field(default_factory=dict)  # id зони → маршрут від головного входу ({start})
    routes_verified: bool = False
    floors: dict[int, dict[str, Box]]  # поверх → id зони → [x1, y1, x2, y2]

    @model_validator(mode="after")
    def _check(self) -> "BuildingZones":
        for zone_id in self.routes:
            if zone_id not in self.names:
                raise ValueError(f"routes: зона {zone_id!r} не описана в names")
        for floor, boxes in self.floors.items():
            for zone_id, (x1, y1, x2, y2) in boxes.items():
                if zone_id not in self.names:
                    raise ValueError(f"поверх {floor}: зона {zone_id!r} не описана в names")
                if not (0 <= x1 < x2 and 0 <= y1 < y2):
                    raise ValueError(f"поверх {floor}, зона {zone_id}: має бути 0 ≤ x1 < x2 і 0 ≤ y1 < y2")
        return self


class ZonesFile(_Strict):
    buildings: dict[str, BuildingZones] = Field(default_factory=dict)


class RawData(_Strict):
    buildings: list[Building]
    floors: list[Floor]
    departments: list[Department]
    rooms: list[Room]
