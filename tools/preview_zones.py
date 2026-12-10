"""Намалювати всі зони з data/plan_zones.yaml на планах — щоб перевірити рамки очима.

    python tools/preview_zones.py

Картинки з'являться в cache/zones_preview/ (по одній на поверх) — відкрий їх у переглядачі.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw  # noqa: E402

from bot.data_loader import load_dataset  # noqa: E402
from bot.plans import _load_font  # noqa: E402

COLORS = [(229, 57, 53), (30, 136, 229), (67, 160, 71), (251, 140, 0),
          (142, 36, 170), (0, 172, 193), (109, 76, 65), (233, 30, 99)]


def main() -> None:
    ds = load_dataset()
    out_dir = ROOT / "cache" / "zones_preview"
    out_dir.mkdir(parents=True, exist_ok=True)
    font = _load_font(16)
    for bid, bz in ds.zones.items():
        for floor, boxes in sorted(bz.floors.items()):
            plan = ds.plan_path(bid, floor)
            if plan is None:
                continue
            with Image.open(plan) as src:
                img = src.convert("RGBA")
            overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
            od = ImageDraw.Draw(overlay)
            for i, (zone_id, box) in enumerate(boxes.items()):
                color = COLORS[i % len(COLORS)]
                od.rectangle(box, fill=(*color, 60), outline=(*color, 255), width=4)
            img = Image.alpha_composite(img, overlay)
            draw = ImageDraw.Draw(img)
            for i, (zone_id, box) in enumerate(boxes.items()):
                rooms = [r for r in ds.rooms.values() if r.building == bid and r.floor == floor and r.zone == zone_id]
                draw.text((box[0] + 6, box[1] + 4), f"{zone_id} ({len(rooms)})", font=font,
                          fill=(*COLORS[i % len(COLORS)], 255))
            path = out_dir / f"{bid}_{floor}.png"
            img.convert("RGB").save(path)
            print(f"✔ {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
