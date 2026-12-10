"""Завантаження й валідація data/rooms.yaml + data/plan_coords.yaml.

Запуск як скрипт перевіряє дані й друкує підсумок:
    python -m bot.data_loader
"""

from __future__ import annotations

import logging
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from PIL import Image
from pydantic import ValidationError

from bot.models import (
    DEPT_INHERIT,
    DEPT_NONE,
    DEPT_SPECIAL,
    DEPT_UNKNOWN,
    Building,
    Department,
    Floor,
    BuildingZones,
    RawData,
    Room,
    ZonesFile,
)

log = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ROOMS = PROJECT_ROOT / "data" / "rooms.yaml"
DEFAULT_COORDS = PROJECT_ROOT / "data" / "plan_coords.yaml"
DEFAULT_ZONES = PROJECT_ROOT / "data" / "plan_zones.yaml"
ENTRANCE_SUFFIX = "_entrance"


class DataError(Exception):
    """Помилка в даних. Повідомлення вже зрозуміле людині."""


@dataclass
class Dataset:
    buildings: dict[str, Building]
    floors: dict[tuple[str, int], Floor]
    departments: dict[str, Department]
    rooms: dict[str, Room]
    project_root: Path = PROJECT_ROOT
    # id приміщення → приміщення, які тимчасово в ньому розміщені
    hosted: dict[str, list[Room]] = field(default_factory=dict)
    # id корпусу → зони на планах
    zones: dict[str, BuildingZones] = field(default_factory=dict)

    def zone_box(self, room: Room) -> tuple[int, int, int, int] | None:
        if room.zone is None or room.floor is None:
            return None
        bz = self.zones.get(room.building)
        if bz is None:
            return None
        return bz.floors.get(room.floor, {}).get(room.zone)

    def route_for(self, room: Room) -> tuple[str, bool] | None:
        """(маршрут від головного входу, чи перевірений) з урахуванням тимчасового місця."""
        target = self.rooms[room.temporary_location.room] if room.temporary_location else room
        if target.route:
            return " ".join(target.route.split()), True
        bz = self.zones.get(target.building)
        if bz is None or target.zone is None or target.floor is None:
            return None
        template = bz.routes.get(target.zone)
        if not template:
            return None
        if target.floor == 1:
            start = "Зайди в головний вхід — ти біля нижніх центральних сходів, на 1 поверсі"
        else:
            start = f"Від головного входу піднімись нижніми центральними сходами на {target.floor} поверх"
        return " ".join(template.replace("{start}", start).split()), bz.routes_verified

    def zone_name(self, room: Room) -> str | None:
        bz = self.zones.get(room.building)
        if room.zone is None or bz is None:
            return None
        return bz.names.get(room.zone)

    def department_for(self, room: Room) -> Department | None:
        """Кафедра приміщення з урахуванням override і правила поверху."""
        if room.department in (DEPT_NONE, DEPT_UNKNOWN):
            return None
        if room.department != DEPT_INHERIT:
            return self.departments[room.department]
        # За правилом поверху — лише якщо поверх підтверджений.
        if room.floor is None or not room.floor_confirmed:
            return None
        floor = self.floors.get((room.building, room.floor))
        if floor is None or floor.department is None:
            return None
        return self.departments[floor.department]

    def duplicate_numbers(self) -> set[str]:
        """Номери, які існують в обох корпусах."""
        by_number: dict[str, set[str]] = defaultdict(set)
        for room in self.rooms.values():
            if room.number:
                by_number[room.number].add(room.building)
        return {n for n, b in by_number.items() if len(b) > 1}

    def plan_path(self, building_id: str, floor: int) -> Path | None:
        rel = self.buildings[building_id].plans.get(floor)
        if rel is None:
            return None
        path = self.project_root / rel
        return path if path.exists() else None

    def department_floors(self, dept_id: str) -> list[Floor]:
        return [f for f in self.floors.values() if f.department == dept_id]

    def department_labs(self, dept_id: str) -> list[Room]:
        """Комп'ютерні лабораторії, явно закріплені за кафедрою."""
        return sorted(
            (r for r in self.rooms.values() if r.kind == "computer_lab" and r.department == dept_id),
            key=lambda r: r.lab_number or 0,
        )


def _describe_loc(raw: dict[str, Any], loc: tuple[Any, ...]) -> str:
    """('rooms', 12, 'floor') → 'rooms[12] (id: b-214) → поле floor'."""
    parts: list[str] = []
    node: Any = raw
    i = 0
    while i < len(loc):
        key = loc[i]
        if isinstance(key, int) and isinstance(node, list):
            item = node[key] if key < len(node) else None
            label = f"[{key}]"
            if isinstance(item, dict) and "id" in item:
                label += f" (id: {item['id']})"
            parts[-1] = parts[-1] + label if parts else label
            node = item
        else:
            parts.append(str(key))
            node = node.get(key) if isinstance(node, dict) else None
        i += 1
    if len(parts) <= 1:
        return " → ".join(parts)
    return parts[0] + " → поле " + ".".join(parts[1:])


def _read_yaml(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as fh:
            return yaml.safe_load(fh)
    except FileNotFoundError as exc:
        raise DataError(f"Файл не знайдено: {path}") from exc
    except yaml.YAMLError as exc:
        raise DataError(f"Помилка синтаксису YAML у {path.name}:\n{exc}") from exc


def _parse_raw(raw: Any, source: str) -> RawData:
    if not isinstance(raw, dict):
        raise DataError(f"{source}: очікувався словник з ключами buildings, floors, departments, rooms")
    try:
        return RawData.model_validate(raw)
    except ValidationError as exc:
        lines = [f"Помилка в даних ({source}):"]
        for err in exc.errors():
            where = _describe_loc(raw, tuple(err["loc"]))
            msg = err["msg"].removeprefix("Value error, ")
            lines.append(f"  • {where}: {msg}")
        raise DataError("\n".join(lines)) from exc


def _merge_coords(data: RawData, coords_raw: Any, source: str) -> None:
    if coords_raw is None:
        return
    if not isinstance(coords_raw, dict) or "coords" not in coords_raw:
        raise DataError(f"{source}: очікувався ключ 'coords' (може бути порожнім: coords: {{}})")
    coords = coords_raw["coords"] or {}
    if not isinstance(coords, dict):
        raise DataError(f"{source}: 'coords' має бути словником id → {{x: .., y: ..}}")

    rooms = {r.id: r for r in data.rooms}
    buildings = {b.id: b for b in data.buildings}
    problems: list[str] = []
    for key, point in coords.items():
        key = str(key)
        if not (isinstance(point, dict) and set(point) == {"x", "y"}
                and all(isinstance(point[k], int) and point[k] >= 0 for k in ("x", "y"))):
            problems.append(f"  • {key}: очікується {{x: <ціле ≥0>, y: <ціле ≥0>}}, отримано {point!r}")
            continue
        if key.endswith(ENTRANCE_SUFFIX) and key.removesuffix(ENTRANCE_SUFFIX) in buildings:
            b = buildings[key.removesuffix(ENTRANCE_SUFFIX)]
            b.entrance_x, b.entrance_y = point["x"], point["y"]
            continue
        room = rooms.get(key)
        if room is None:
            problems.append(f"  • {key}: такого id немає в rooms.yaml")
            continue
        if room.plan_x is not None:
            problems.append(
                f"  • {key}: координати задані і в rooms.yaml (plan_x/plan_y), і в {source} — "
                "залиш лише одне місце"
            )
            continue
        if not room.on_plan:
            problems.append(f"  • {key}: приміщення має on_plan: false, координати для нього не потрібні")
            continue
        room.plan_x, room.plan_y = point["x"], point["y"]
    if problems:
        raise DataError(f"Помилка в {source}:\n" + "\n".join(problems))


def _parse_zones(raw: Any, source: str) -> ZonesFile:
    if raw is None:
        return ZonesFile()
    try:
        return ZonesFile.model_validate(raw)
    except ValidationError as exc:
        lines = [f"Помилка в даних ({source}):"]
        for err in exc.errors():
            where = " → ".join(str(x) for x in err["loc"])
            lines.append(f"  • {where}: {err['msg'].removeprefix('Value error, ')}")
        raise DataError("\n".join(lines)) from exc


def _cross_validate(data: RawData, project_root: Path, zones: ZonesFile | None = None) -> Dataset:
    zones = zones or ZonesFile()
    problems: list[str] = []

    def unique(items: list[Any], key: Any, what: str) -> dict[Any, Any]:
        out: dict[Any, Any] = {}
        for item in items:
            k = key(item)
            if k in out:
                problems.append(f"  • {what}: дублікат {k!r}")
            out[k] = item
        return out

    buildings = unique(data.buildings, lambda b: b.id, "buildings")
    departments = unique(data.departments, lambda d: d.id, "departments")
    floors = unique(data.floors, lambda f: (f.building, f.number), "floors")
    rooms = unique(data.rooms, lambda r: r.id, "rooms")

    for b in buildings.values():
        for floor_no, rel in b.plans.items():
            if not (project_root / rel).exists():
                log.warning("План %s (корпус %s, поверх %s) не знайдено — план не надсилатиметься",
                            rel, b.id, floor_no)

    for f in floors.values():
        if f.building not in buildings:
            problems.append(f"  • floors ({f.building}, {f.number}): невідомий корпус {f.building!r}")
        if f.department is not None and f.department not in departments:
            problems.append(f"  • floors ({f.building}, {f.number}): невідома кафедра {f.department!r}")

    for d in departments.values():
        if d.head_office is not None and d.head_office not in rooms:
            problems.append(f"  • departments (id: {d.id}): head_office {d.head_office!r} — немає такого приміщення")

    numbers: dict[tuple[str, str], str] = {}
    labs: dict[int, str] = {}
    for r in rooms.values():
        prefix = f"  • rooms (id: {r.id})"
        if r.building not in buildings:
            problems.append(f"{prefix}: невідомий корпус {r.building!r}")
            continue
        building = buildings[r.building]
        if r.department not in DEPT_SPECIAL and r.department not in departments:
            problems.append(f"{prefix}: невідома кафедра {r.department!r}")
        if r.floor is not None and (r.building, r.floor) not in floors:
            problems.append(f"{prefix}: поверх {r.floor} не описаний у floors для корпусу {r.building}")
        if r.number is not None:
            key = (r.building, r.number)
            if key in numbers:
                problems.append(f"{prefix}: номер {r.number} у корпусі {r.building} уже має {numbers[key]}")
            numbers[key] = r.id
        if r.lab_number is not None:
            if r.lab_number in labs:
                problems.append(f"{prefix}: комп. лабораторія №{r.lab_number} уже є ({labs[r.lab_number]})")
            labs[r.lab_number] = r.id
        if r.on_plan:
            if r.floor is None or r.floor not in building.plans:
                problems.append(f"{prefix}: on_plan: true, але для корпусу {r.building}, поверх {r.floor} плану немає")
        if r.temporary_location is not None:
            target = r.temporary_location.room
            if target not in rooms:
                problems.append(f"{prefix}: temporary_location.room {target!r} — немає такого приміщення")
            elif target == r.id:
                problems.append(f"{prefix}: temporary_location не може вказувати саме на себе")
        if r.plan_x is not None and r.floor is not None:
            plan = project_root / building.plans.get(r.floor, "")
            if plan.is_file():
                with Image.open(plan) as im:
                    w, h = im.size
                if r.plan_x >= w or r.plan_y >= h:  # type: ignore[operator]
                    problems.append(f"{prefix}: координати ({r.plan_x}, {r.plan_y}) за межами плану {w}×{h}")

    for bid, bz in zones.buildings.items():
        if bid not in buildings:
            problems.append(f"  • plan_zones.yaml: невідомий корпус {bid!r}")
            continue
        for floor_no, boxes in bz.floors.items():
            plan = project_root / buildings[bid].plans.get(floor_no, "")
            if not plan.is_file():
                problems.append(f"  • plan_zones.yaml ({bid}, поверх {floor_no}): плану для цього поверху немає")
                continue
            with Image.open(plan) as im:
                w, h = im.size
            for zone_id, (x1, y1, x2, y2) in boxes.items():
                if x2 > w or y2 > h:
                    problems.append(f"  • plan_zones.yaml ({bid}, поверх {floor_no}, {zone_id}): "
                                    f"рамка за межами плану {w}×{h}")

    for r in rooms.values():
        if r.zone is None or r.building not in buildings:
            continue
        bz = zones.buildings.get(r.building)
        if bz is None or r.zone not in bz.floors.get(r.floor or -1, {}):
            problems.append(f"  • rooms (id: {r.id}): зони {r.zone!r} немає на плані {r.building}, поверх {r.floor} "
                            "(див. data/plan_zones.yaml)")

    for b in buildings.values():
        if b.entrance_x is not None:
            plan = project_root / b.plans.get(1, "")
            if not plan.is_file():
                problems.append(f"  • {b.id}{ENTRANCE_SUFFIX}: немає плану 1 поверху для позначки входу")

    if problems:
        raise DataError("Помилка в даних:\n" + "\n".join(problems))

    hosted: dict[str, list[Room]] = defaultdict(list)
    for r in rooms.values():
        if r.temporary_location is not None:
            hosted[r.temporary_location.room].append(r)

    return Dataset(
        buildings=buildings,
        floors=floors,
        departments=departments,
        rooms=rooms,
        project_root=project_root,
        hosted=dict(hosted),
        zones=dict(zones.buildings),
    )


def load_dataset(
    rooms_path: Path = DEFAULT_ROOMS,
    coords_path: Path | None = DEFAULT_COORDS,
    project_root: Path = PROJECT_ROOT,
    zones_path: Path | None = DEFAULT_ZONES,
) -> Dataset:
    """Завантажує й валідує дані. Кидає DataError з людським описом помилки."""
    data = _parse_raw(_read_yaml(rooms_path), rooms_path.name)
    if coords_path is not None and coords_path.exists():
        _merge_coords(data, _read_yaml(coords_path), coords_path.name)
    zones = None
    if zones_path is not None and zones_path.exists():
        zones = _parse_zones(_read_yaml(zones_path), zones_path.name)
    return _cross_validate(data, project_root, zones)


def main() -> int:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    try:
        ds = load_dataset()
    except DataError as exc:
        print(exc, file=sys.stderr)
        return 1
    kinds: dict[str, int] = defaultdict(int)
    for r in ds.rooms.values():
        kinds[r.kind] += 1
    unverified = [r.id for r in ds.rooms.values() if not r.verified]
    with_coords = [r.id for r in ds.rooms.values() if r.plan_x is not None]
    on_plan = [r.id for r in ds.rooms.values() if r.on_plan]
    print("Дані валідні ✔")
    print(f"Корпуси: {len(ds.buildings)}, поверхи: {len(ds.floors)}, кафедри: {len(ds.departments)}")
    print(f"Приміщення: {len(ds.rooms)} — " + ", ".join(f"{k}: {v}" for k, v in sorted(kinds.items())))
    print(f"Номери в обох корпусах: {', '.join(sorted(ds.duplicate_numbers(), key=lambda n: (len(n), n)))}")
    with_zone = [r.id for r in ds.rooms.values() if ds.zone_box(r) is not None]
    print(f"Координати на плані: {len(with_coords)} з {len(on_plan)}; зони: {len(with_zone)} з {len(on_plan)}")
    print(f"verified: false — {len(unverified)}: {', '.join(unverified)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
