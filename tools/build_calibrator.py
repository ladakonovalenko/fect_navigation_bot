"""Перегенерувати tools/calibrate.html зі свіжим списком кімнат з data/rooms.yaml.

    python tools/build_calibrator.py

Потрібно лише після додавання/перейменування кімнат з on_plan: true.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bot.data_loader import load_dataset  # noqa: E402
from bot.formatting import plan_label, room_title  # noqa: E402

PLACEHOLDER = "/*ROOMS_JSON*/[]"


def main() -> None:
    ds = load_dataset(coords_path=None)
    known = []
    for b in ds.buildings.values():
        if not b.plans:
            continue
        if 1 in b.plans:
            known.append({"id": f"{b.id}_entrance", "building": b.id, "floor": 1,
                          "label": "Головний вхід", "short": "Вхід"})
        for r in ds.rooms.values():
            if r.building == b.id and r.on_plan:
                known.append({"id": r.id, "building": b.id, "floor": r.floor,
                              "label": room_title(r), "short": plan_label(r)})
    template = (ROOT / "tools" / "calibrate_template.html").read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise SystemExit("У шаблоні немає плейсхолдера /*ROOMS_JSON*/[]")
    html = template.replace(PLACEHOLDER, json.dumps(known, ensure_ascii=False, indent=1))
    out = ROOT / "tools" / "calibrate.html"
    out.write_text(html, encoding="utf-8")
    print(f"Готово: {out.relative_to(ROOT)} — {len(known)} точок для калібрування")


if __name__ == "__main__":
    main()
