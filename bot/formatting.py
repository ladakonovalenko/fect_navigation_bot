"""Тексти відповідей бота (HTML parse mode)."""

from __future__ import annotations

from html import escape
from urllib.parse import quote_plus

from bot.data_loader import Dataset
from bot.models import Building, Department, Room

KIND_LABELS = {
    "auditorium": "аудиторія",
    "computer_lab": "комп'ютерна лабораторія",
    "special_lab": "спеціальна лабораторія",
    "service": "службове приміщення",
}

UNVERIFIED = "⚠️ Дані уточнюються"

START_TEXT = (
    "👋 Привіт! Я допоможу знайти аудиторію чи лабораторію факультету.\n\n"
    "Напиши номер або назву приміщення, наприклад: <code>214</code>, <code>Б 313</code>, "
    "<code>№9</code>, <code>деканат</code>.\n\n"
    "Детальніше — /help\n\n"
    "ℹ️ <i>Це неофіційний студентський проєкт, не від імені факультету. "
    "Дані можуть бути неточними — під відповіддю є кнопка «Повідомити про помилку».</i>"
)

HELP_TEXT = (
    "<b>Як шукати</b>\n\n"
    "<b>Аудиторія або спецлабораторія</b> — просто номер:\n"
    "<code>214</code>, <code>3</code>, <code>3 ауд</code>, <code>аудиторія 3</code>, <code>405а</code>\n\n"
    "<b>Комп'ютерна лабораторія</b> — з «№» або словом «лаб»:\n"
    "<code>№9</code>, <code>№ 9</code>, <code>лаб 9</code>, <code>комп 9</code>\n"
    "⚠️ «5» і «№5» — різні приміщення: аудиторія 5 і комп. лабораторія №5.\n\n"
    "<b>Спецлабораторія</b>: <code>л.405</code>, <code>лаб 405</code>\n\n"
    "<b>Корпус</b> — літерою до або після номера:\n"
    "Б = Драгоманова, 50; Т = Тарнавського, 107\n"
    "<code>Б 204</code>, <code>204 Б</code>, <code>т122</code>\n"
    "Якщо номер є в обох корпусах — я запитаю, який потрібен.\n\n"
    "<b>Спецкоди Тарнавського</b>: <code>АК-1</code>, <code>П-002</code>\n\n"
    "<b>За назвою</b>: <code>деканат</code>, <code>буфет</code>, <code>гардероб</code>, "
    "<code>самоврядування</code>, <code>туалет</code>, назва кафедри або її частина "
    "(<code>оптоелектроніка</code>, <code>СП</code>)\n\n"
    "<b>Команди</b>\n"
    "/kafedry — кафедри, корпуси й поверхи\n"
    "/korpusy — адреси корпусів\n\n"
    "<b>В інших чатах</b>: напиши <code>@ім'я_бота 214</code> — і відправ відповідь у будь-яку розмову."
)


def maps_url(building: Building) -> str:
    return "https://www.google.com/maps/search/?api=1&query=" + quote_plus(building.address)


def building_label(building: Building) -> str:
    return f"{building.short_name} ({building.letter})"


def room_title(room: Room) -> str:
    if room.kind == "computer_lab":
        return f"Комп'ютерна лабораторія №{room.lab_number}"
    if room.kind == "auditorium":
        return f"Аудиторія {room.number}" if room.number else (room.name or "Аудиторія")
    if room.name:
        return room.name
    if room.kind == "special_lab":
        return f"Спецлабораторія {room.number}"
    return f"Приміщення {room.number}"


def room_short(room: Room, ds: Dataset) -> str:
    """Короткий підпис для кнопок і списків: «№9 (Б)», «214 (Т)», «Деканат (Б)»."""
    letter = ds.buildings[room.building].letter
    if room.kind == "computer_lab":
        base = f"№{room.lab_number}"
    elif room.kind == "auditorium" and room.name:
        base = room.name
    elif room.number:
        base = room.number
    else:
        base = room.name or room.id
    return f"{base} ({letter})"


def plan_label(room: Room) -> str:
    """Підпис мітки на плані."""
    if room.kind == "computer_lab":
        return f"№{room.lab_number}"
    if room.kind == "auditorium" and room.name and room.number:
        return f"{room.number} АУД"
    if room.number:
        return room.number
    return room.name or room.id


def _floor_line(room: Room) -> str | None:
    if room.floor is None:
        return None
    if not room.floor_confirmed:
        return f"🪜 Поверх: ймовірно {room.floor} (за першою цифрою номера)"
    if room.temporary_location is not None:
        return f"🪜 Поверх: {room.floor} (постійне місце)"
    return f"🪜 Поверх: {room.floor}"


def format_room(room: Room, ds: Dataset, *, plan_note: str | None = None) -> str:
    building = ds.buildings[room.building]
    title = room_title(room)
    if room.kind == "computer_lab" and room.number:
        title += f" (кімната {room.number})"

    lines = [f"<b>{escape(title)}</b>"]
    lines.append(
        f"🏢 Корпус: {escape(building_label(building))} — "
        f'<a href="{maps_url(building)}">{escape(building.address)}</a>'
    )
    if floor_line := _floor_line(room):
        lines.append(escape(floor_line))
    if room.kind in KIND_LABELS:
        lines.append(f"🏷 Тип: {KIND_LABELS[room.kind]}")
    if dept := ds.department_for(room):
        lines.append(f"🎓 Кафедра: {escape(dept.name)}")

    if room.temporary_location is not None:
        if room.location:
            lines.append(f"📍 Постійне розташування: {escape(room.location)}")
        target = ds.rooms[room.temporary_location.room]
        where = [f"{target.floor} поверх"] if target.floor is not None else []
        if target.location:
            where.append(target.location)
        lines.append(
            f"🚧 <b>Тимчасово</b>: {escape(room.temporary_location.note)}"
            + (f" ({escape(', '.join(where))})" if where else "")
            + ". Це тимчасово — після ремонту лабораторія повернеться на постійне місце."
        )
    elif room.location:
        lines.append(f"📍 Розташування: {escape(room.location)}")
    elif building.plans and not room.on_plan:
        lines.append("📍 На плані поверху це приміщення не позначене.")

    for guest in ds.hosted.get(room.id, []):
        lines.append(f"🚧 Зараз тут тимчасово: {escape(room_title(guest))}.")
    if room.note:
        lines.append(f"ℹ️ {escape(room.note)}")
    if route := ds.route_for(room):
        text, verified = route
        suffix = "" if verified else " <i>(маршрут складено за планом, ще не перевірений на місці)</i>"
        lines.append(f"🧭 <b>Як дійти:</b> {escape(text)}{suffix}")
    if plan_note:
        lines.append(escape(plan_note))
    if not room.verified:
        lines.append(UNVERIFIED)
    return "\n".join(lines)


def format_department(dept: Department, ds: Dataset) -> str:
    lines = [f"<b>{escape(dept.name)}</b>" + (f" ({escape(dept.short)})" if dept.short else "")]
    for floor in sorted(ds.department_floors(dept.id), key=lambda f: (f.building, f.number)):
        b = ds.buildings[floor.building]
        lines.append(f"🏢 {escape(building_label(b))}, {floor.number} поверх")
    if dept.head:
        lines.append(f"👤 Завідувач: {escape(dept.head)}")
    if dept.head_office:
        office = ds.rooms[dept.head_office]
        where = [f"{office.floor} поверх"] if office.floor is not None else []
        if office.location:
            where.append(office.location)
        lines.append(f"🚪 Кабінет завідувача: {escape(room_title(office))}"
                     + (f" — {escape(', '.join(where))}" if where else ""))
    else:
        lines.append("🚪 Кабінет завідувача: не вказано")
    labs = ds.department_labs(dept.id)
    if labs:
        lines.append("💻 Комп. лабораторії кафедри: " + ", ".join(f"№{r.lab_number}" for r in labs))
    return "\n".join(lines)


def format_departments_list(ds: Dataset) -> str:
    lines = ["<b>Кафедри</b>\n"]
    for dept in ds.departments.values():
        floors = sorted(ds.department_floors(dept.id), key=lambda f: (f.building, f.number))
        where = "; ".join(f"{building_label(ds.buildings[f.building])}, {f.number} поверх" for f in floors)
        item = f"• <b>{escape(dept.name)}</b>"
        if dept.short:
            item += f" ({escape(dept.short)})"
        if where:
            item += f"\n   🏢 {escape(where)}"
        if dept.head:
            item += f"\n   👤 {escape(dept.head)}"
        lines.append(item)
    lines.append("\nДетальніше — напиши назву або частину назви кафедри.")
    return "\n".join(lines)


def format_buildings(ds: Dataset) -> str:
    lines = ["<b>Корпуси</b>"]
    for b in ds.buildings.values():
        lines.append(f"\n<b>{escape(building_label(b))}</b>")
        lines.append(f'📍 <a href="{maps_url(b)}">{escape(b.address)}</a>')
        floors = sorted((f for f in ds.floors.values() if f.building == b.id), key=lambda f: f.number)
        for f in floors:
            if f.department:
                what = ds.departments[f.department].short or ds.departments[f.department].name
            else:
                what = f.note or "—"
            lines.append(f"   {f.number} поверх — {escape(what)}")
        if b.entrance:
            lines.append(f"🚪 {escape(b.entrance)}")
    return "\n".join(lines)


def format_not_found(query: str, has_suggestions: bool) -> str:
    text = f"🔍 За запитом «{escape(query.strip())}» нічого не знайдено."
    if has_suggestions:
        text += "\n\nМожливо, ви мали на увазі…"
    else:
        text += "\n\nСпробуйте інакше: /help — приклади запитів."
    return text


def format_choose_building(rooms: list[Room]) -> str:
    number = rooms[0].number or room_title(rooms[0])
    return f"Приміщення <b>{escape(number)}</b> є в обох корпусах. Оберіть корпус:"


def format_multiple(rooms: list[Room], departments: list[Department], ds: Dataset) -> str:
    lines = ["Знайдено кілька варіантів:"]
    for r in rooms:
        floor = f", {r.floor} поверх" if r.floor is not None and r.floor_confirmed else ""
        lines.append(f"• {escape(room_title(r))} — {escape(ds.buildings[r.building].short_name)}{floor}")
    for d in departments:
        lines.append(f"• {escape(d.name)}")
    lines.append("\nОберіть потрібний:")
    return "\n".join(lines)
