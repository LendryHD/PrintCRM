"""Stable field identifiers for the Excel writer and the administrator's editor."""

import json

from flask import abort

from .db import boolean, one

AREA = "0.00####"
DAY = "dd.mm.yyyy"
STAMP = "dd.mm.yyyy hh:mm"
NAMES = {"projects": "Проекты", "sites": "Объекты", "jobs": "Рисунки"}
ACCENTS = {"projects": "#3356BE", "sites": "#147978", "jobs": "#5346AC"}
TOTALS = {
    "count": ("Рисунков", 15, "0"),
    "planned_count": ("В плане", 14, "0"),
    "printed_count": ("Готово", 14, "0"),
    "planned_area": ("В плане, м²", 17, AREA),
    "printed_area": ("Готово, м²", 17, AREA),
    "area": ("Всего, м²", 17, AREA),
}
COLUMNS = {
    "projects": {
        "name": ("Проект", 34, ""),
        "path": ("Полный путь", 46, ""),
        "description": ("Описание", 48, ""),
        "sites": ("Объектов", 14, "0"),
        **TOTALS,
        "subtree_area": ("С вложенными, м²", 22, AREA),
        "author": ("Владелец", 24, ""),
        "created": ("Создан, UTC", 23, STAMP),
        "updated": ("Изменён, UTC", 23, STAMP),
        "id": ("ID проекта", 16, "0"),
    },
    "sites": {
        "path": ("Проект", 42, ""),
        "name": ("Объект", 32, ""),
        "description": ("Описание", 50, ""),
        "address": ("Адрес", 42, ""),
        **TOTALS,
        "id": ("ID объекта", 15, "0"),
    },
    "jobs": {
        "path": ("Проект", 42, ""),
        "site": ("Объект", 30, ""),
        "title": ("Рисунок", 36, ""),
        "description": ("Описание рисунка", 50, ""),
        "address": ("Адрес", 40, ""),
        "location": ("Расположение", 36, ""),
        "status": ("Статус", 20, ""),
        "planned": ("Плановая дата", 18, DAY),
        "printed": ("Дата печати", 18, DAY),
        "width_mm": ("Ширина, мм", 17, "0"),
        "height_mm": ("Высота, мм", 17, "0"),
        "area": ("Площадь, м²", 18, AREA),
        "method": ("Расчёт", 19, ""),
        "author_name": ("Автор", 24, ""),
        "updated": ("Изменён, UTC", 23, STAMP),
        "site_desc": ("Описание объекта", 44, ""),
        "scheme": ("Схема", 13, ""),
        "labels": ("Подписи схемы", 38, ""),
        "pin": ("Метка X, Y (800 × 480)", 24, ""),
        "file_count": ("Вложений", 14, "0"),
        "site_id": ("ID объекта", 16, "0"),
        "id": ("ID рисунка", 16, "0"),
    },
}
FULL = {"sheets": {k: list(fields) for k, fields in COLUMNS.items()}, "summary": True}
SHORT = {
    "sheets": {"jobs": ["site", "title", "description", "width_mm", "height_mm", "area"]},
    "summary": False,
}


def validate_layout(layout):
    if not isinstance(layout, dict) or set(layout) != {"sheets", "summary"}:
        abort(400, "Проверьте настройки Excel")
    sheets = layout["sheets"]
    if not isinstance(sheets, dict) or not sheets or set(sheets) - NAMES.keys():
        abort(400, "Выберите хотя бы один лист Excel")
    for key, fields in sheets.items():
        if (
            not isinstance(fields, list)
            or not fields
            or any(not isinstance(field, str) or field not in COLUMNS[key] for field in fields)
            or len(fields) != len(set(fields))
        ):
            abort(400, f"Проверьте столбцы листа «{NAMES[key]}»")
    return {"summary": boolean(layout, "summary"), "sheets": sheets}


def current_layout():
    row = one("SELECT excel_layout,excel_version FROM settings WHERE id=1")
    layout = validate_layout(json.loads(row["excel_layout"])) if row["excel_layout"] else FULL
    return {"layout": layout, "version": row["excel_version"]}
