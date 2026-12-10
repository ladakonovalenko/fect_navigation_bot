"""Плани поверхів: мітка приміщення через Pillow, кеш картинок на диску й file_id у пам'яті."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from bot.data_loader import Dataset
from bot.formatting import plan_label
from bot.models import Room

log = logging.getLogger(__name__)

RENDER_VERSION = "v1"  # зміни, якщо змінюєш вигляд мітки — старий кеш перегенерується
MARK_COLOR = (229, 57, 53)
ENTRANCE_COLOR = (46, 125, 50)

_FONT_CANDIDATES = [
    "DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "arialbd.ttf",
    "arial.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "C:/Windows/Fonts/segoeuib.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


@dataclass(frozen=True)
class PlanImage:
    cache_key: str
    path: Path
    building: str
    floor: int
    marked: bool  # чи є на картинці мітка приміщення


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    log.warning("Не знайдено TTF-шрифт з кирилицею — підписи на плані можуть бути некоректні")
    return ImageFont.load_default(size=size)


def _draw_marker(
    img: Image.Image, x: int, y: int, label: str, color: tuple[int, int, int]
) -> None:
    w, h = img.size
    radius = max(16, int(min(w, h) * 0.03))
    width = max(4, radius // 4)

    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse((x - radius, y - radius, x + radius, y + radius), fill=(*color, 70))
    img.alpha_composite(overlay)

    draw = ImageDraw.Draw(img)
    draw.ellipse((x - radius, y - radius, x + radius, y + radius), outline=(*color, 255), width=width)
    dot = max(3, width // 2 + 1)
    draw.ellipse((x - dot, y - dot, x + dot, y + dot), fill=(*color, 255))

    font = _load_font(max(16, int(radius * 0.95)))
    left, top, right, bottom = draw.textbbox((0, 0), label, font=font)
    tw, th = right - left, bottom - top
    pad = max(5, th // 3)
    box_w, box_h = tw + 2 * pad, th + 2 * pad
    gap = radius // 2 + width

    bx = min(max(x - box_w // 2, 2), w - box_w - 2)
    by = y - radius - gap - box_h
    above = by >= 2
    if not above:
        by = min(y + radius + gap, h - box_h - 2)

    # «Хвостик»-стрілка від підпису до кола
    tip_y = y - radius if above else y + radius
    base_y = by + box_h if above else by
    tx = min(max(x, bx + pad), bx + box_w - pad)
    draw.polygon([(tx - pad, base_y), (tx + pad, base_y), (x, tip_y)], fill=(*color, 255))

    draw.rounded_rectangle((bx, by, bx + box_w, by + box_h), radius=pad, fill=(*color, 255))
    draw.text((bx + pad - left, by + pad - top), label, font=font, fill=(255, 255, 255, 255))


class PlanService:
    def __init__(self, dataset: Dataset, cache_dir: Path) -> None:
        self.ds = dataset
        self.cache_dir = cache_dir
        self._file_ids: dict[str, str] = {}

    # ── file_id ──
    def cached_file_id(self, plan: PlanImage) -> str | None:
        return self._file_ids.get(plan.cache_key)

    def remember_file_id(self, plan: PlanImage, file_id: str) -> None:
        self._file_ids[plan.cache_key] = file_id

    def forget_file_id(self, plan: PlanImage) -> None:
        self._file_ids.pop(plan.cache_key, None)

    # ── картинки ──
    def has_plan(self, room: Room) -> bool:
        target = self._target(room)
        return (
            target.on_plan
            and target.floor is not None
            and self.ds.plan_path(target.building, target.floor) is not None
        )

    def plan_for(self, room: Room) -> PlanImage | None:
        """План для приміщення або None (немає плану / приміщення не позначене на плані)."""
        if not self.has_plan(room):
            return None
        target = self._target(room)
        floor = target.floor
        assert floor is not None
        base = self.ds.plan_path(target.building, floor)
        assert base is not None
        building = self.ds.buildings[target.building]

        mark = (target.plan_x, target.plan_y) if target.plan_x is not None else None
        entrance = None
        if floor == 1 and building.entrance_x is not None:
            entrance = (building.entrance_x, building.entrance_y)
        label = plan_label(room)

        if mark is None and entrance is None:
            key = f"plain|{base}|{base.stat().st_mtime_ns}"
            return PlanImage(key, base, target.building, floor, marked=False)

        raw_key = f"{RENDER_VERSION}|{base}|{base.stat().st_mtime_ns}|{mark}|{label}|{entrance}"
        digest = hashlib.sha1(raw_key.encode("utf-8")).hexdigest()[:16]
        suffix = room.id if mark else f"{target.building}-{floor}"
        out = self.cache_dir / f"{suffix}-{digest}.jpg"
        if not out.exists():
            self._render(base, out, mark, label, entrance)
        return PlanImage(f"marked|{digest}", out, target.building, floor, marked=mark is not None)

    def _target(self, room: Room) -> Room:
        """Для тимчасово перенесених приміщень показуємо тимчасове місце."""
        if room.temporary_location is not None:
            return self.ds.rooms[room.temporary_location.room]
        return room

    def _render(
        self,
        base: Path,
        out: Path,
        mark: tuple[int | None, int | None] | None,
        label: str,
        entrance: tuple[int | None, int | None] | None,
    ) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        with Image.open(base) as src:
            img = src.convert("RGBA")
        if entrance is not None:
            _draw_marker(img, int(entrance[0]), int(entrance[1]), "Вхід", ENTRANCE_COLOR)  # type: ignore[arg-type]
        if mark is not None:
            _draw_marker(img, int(mark[0]), int(mark[1]), label, MARK_COLOR)  # type: ignore[arg-type]
        tmp = out.with_suffix(".tmp")
        img.convert("RGB").save(tmp, format="JPEG", quality=90)
        tmp.replace(out)
