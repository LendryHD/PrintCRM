"""Three sortable, print-friendly sheets. No embeds, external links or attachments."""

import json
import math
from datetime import date, datetime, timezone
from io import BytesIO

import xlsxwriter
from flask import Blueprint, abort, send_file

from .access import descendants, project_list, project_roles
from .db import body, boolean, db, rows

api = Blueprint("export", __name__, url_prefix="/api")


def timestamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).replace(tzinfo=None)


def excel_day(value):
    return date.fromisoformat(value) if value else None


def sheet(book, title, columns, data, subtitle, accent):
    ws = book.add_worksheet(title)
    ws.hide_gridlines(2)
    ws.set_tab_color(accent)
    ws.set_landscape()
    ws.set_paper(9)
    ws.fit_to_pages(1, 0)
    ws.set_margins(0.25, 0.25, 0.5, 0.5)
    ws.set_footer("&LPrintCRM&R&P / &N")
    ws.repeat_rows(0, 3)
    ws.freeze_panes(4, 2)
    ws.set_zoom(85)
    ws.set_row(0, 32)
    ws.set_row(1, 23)
    ws.set_row(2, 7)
    ws.set_row(3, 34)
    ws.merge_range(
        0,
        0,
        0,
        len(columns) - 1,
        "PrintCRM    /    " + title,
        book.add_format(
            {
                "bg_color": "#13284A",
                "font_color": "white",
                "bold": True,
                "font_size": 16,
                "valign": "vcenter",
                "indent": 1,
            }
        ),
    )
    ws.merge_range(
        1,
        0,
        1,
        len(columns) - 1,
        subtitle,
        book.add_format({"bg_color": "#E8EFFC", "font_color": "#244274", "valign": "vcenter", "indent": 1}),
    )
    header = book.add_format(
        {
            "bg_color": accent,
            "font_color": "white",
            "bold": True,
            "valign": "vcenter",
            "text_wrap": True,
            "indent": 1,
        }
    )
    formats = {}
    for col, (label, width, kind) in enumerate(columns):
        ws.set_column(col, col, width)
        ws.write_string(3, col, label, header)
        for even in (0, 1):
            if (kind, even) in formats:
                continue
            opts = {
                "valign": "vcenter",
                "text_wrap": True,
                "font_color": "#193352",
                "bg_color": "#F1F5FC" if even else "#FFFFFF",
                "bottom": 1,
                "bottom_color": "#DFE7F5",
            }
            if kind:
                opts.update(num_format=kind, align="right")
            formats[kind, even] = book.add_format(opts)
    last = 3
    for last, values in enumerate(data, 4):
        lines = 1
        for col, (value, (_, width, kind)) in enumerate(zip(values, columns)):
            fmt = formats[kind, last % 2]
            if isinstance(value, str):
                # Write arbitrary user text literally, even if it starts with '=' or a URL.
                ws.write_string(last, col, value, fmt)
                lines = max(
                    lines, sum(max(1, math.ceil(len(line) / (width * 0.85))) for line in value.splitlines())
                )
            else:
                ws.write(last, col, value, fmt)
        ws.set_row(last, min(300, lines * 16 + 10))
    ws.autofilter(3, 0, max(4, last), len(columns) - 1)


def metrics(items):
    return [
        len(items),
        sum(not j["printed"] for j in items),
        sum(bool(j["printed"]) for j in items),
        round(sum(j["area"] for j in items if not j["printed"]), 6),
        round(sum(j["area"] for j in items if j["printed"]), 6),
        round(sum(j["area"] for j in items), 6),
    ]


def job_line(j, path):
    plan = json.loads(j["plan"])
    labels = [s["text"] for s in plan if s["kind"] == "label"]
    pin = next((s["p"][0] for s in plan if s["kind"] == "pin"), None)
    return [
        path,
        j["site"],
        j["title"],
        j["description"],
        j["address"],
        j["location"],
        "Напечатано" if j["printed"] else "В плане",
        excel_day(j["planned"]),
        excel_day(j["printed"]),
        j["width_mm"],
        j["height_mm"],
        j["area"],
        "Вручную" if j["manual"] else "По размерам",
        j["author_name"],
        timestamp(j["updated"]),
        j["site_desc"],
        "Да" if plan else "Нет",
        " · ".join(labels),
        f"{pin[0]}, {pin[1]}" if pin else "",
        j["file_count"],
        j["site_id"],
        j["id"],
    ]


@api.post("/projects/export")
def export():
    req = body()
    selected = req.get("ids")
    if not isinstance(selected, list) or not selected or any(type(i) is not int for i in selected):
        abort(400, "Отметьте проекты для экспорта")
    # Keep one read snapshot for permissions, the tree and all rows.
    db().execute("BEGIN")
    roles = project_roles()
    ids = set(selected)
    if not ids.issubset(roles):
        abort(403, "Один из проектов недоступен")
    if boolean(req, "subtree", True):
        for pid in set(selected):
            ids.update(descendants(pid))
    if not ids.issubset(roles):
        abort(403)
    projects = {p["id"]: p for p in project_list(roles)}

    def path(pid):
        chunks = []
        while pid is not None:
            chunks.append(projects[pid]["name"])
            pid = projects[pid]["parent_id"]
        return " / ".join(reversed(chunks))

    paths = {pid: path(pid) for pid in ids}
    marks = ",".join("?" for _ in ids)
    sites = rows(f"SELECT * FROM sites WHERE project_id IN ({marks}) ORDER BY name,id", *ids)
    jobs = rows(
        f"""SELECT j.*,s.name AS site,s.description AS site_desc,s.address,s.project_id,
        u.name AS author_name,(SELECT count(*) FROM files WHERE job_id=j.id) AS file_count
        FROM jobs j JOIN sites s ON j.site_id=s.id JOIN users u ON u.id=j.author
        WHERE s.project_id IN ({marks}) ORDER BY s.name,COALESCE(j.printed,j.planned),j.id""",
        *ids,
    )
    db().commit()
    by_project = {pid: [] for pid in ids}
    by_site = {s["id"]: [] for s in sites}
    site_counts = dict.fromkeys(ids, 0)
    for s in sites:
        site_counts[s["project_id"]] += 1
    for j in jobs:
        by_project[j["project_id"]].append(j)
        by_site[j["site_id"]].append(j)
    aggregate = dict.fromkeys(ids, 0)
    for project_id, items in by_project.items():
        total = metrics(items)[-1]
        branch = project_id
        while branch is not None:
            if branch in ids:
                aggregate[branch] += total
            branch = projects[branch]["parent_id"]
    summary = metrics(jobs)
    subtitle = (
        f"Проектов — {len(ids)}     Объектов — {len(sites)}     Рисунков — {len(jobs)}"
        f"     В плане — {summary[3]} м²     Напечатано — {summary[4]} м²     Всего — {summary[5]} м²"
    )
    output = BytesIO()
    number = "0.00####"
    day = "dd.mm.yyyy"
    stamp = "dd.mm.yyyy hh:mm"
    totals = [
        ("Рисунков", 15, "0"),
        ("В плане", 14, "0"),
        ("Готово", 14, "0"),
        ("В плане, м²", 17, number),
        ("Готово, м²", 17, number),
        ("Всего, м²", 17, number),
    ]
    with xlsxwriter.Workbook(output, {"strings_to_formulas": False, "strings_to_urls": False}) as book:
        sheet(
            book,
            "Проекты",
            [
                ("Проект", 34, ""),
                ("Полный путь", 46, ""),
                ("Описание", 48, ""),
                ("Объектов", 14, "0"),
                *totals,
                ("С вложенными, м²", 22, number),
                ("Владелец", 24, ""),
                ("Создан, UTC", 23, stamp),
                ("Изменён, UTC", 23, stamp),
                ("ID проекта", 16, "0"),
            ],
            (
                [
                    p["name"],
                    paths[p["id"]],
                    p["description"],
                    site_counts[p["id"]],
                    *metrics(by_project[p["id"]]),
                    round(aggregate[p["id"]], 6),
                    p["author"],
                    timestamp(p["created"]),
                    timestamp(p["updated"]),
                    p["id"],
                ]
                for p in (projects[pid] for pid in sorted(ids, key=paths.get))
            ),
            subtitle,
            "#3356BE",
        )
        sheet(
            book,
            "Объекты",
            [
                ("Проект", 42, ""),
                ("Объект", 32, ""),
                ("Описание", 50, ""),
                ("Адрес", 42, ""),
                *totals,
                ("ID объекта", 15, "0"),
            ],
            (
                [
                    paths[s["project_id"]],
                    s["name"],
                    s["description"],
                    s["address"],
                    *metrics(by_site[s["id"]]),
                    s["id"],
                ]
                for s in sorted(sites, key=lambda a: paths[a["project_id"]])
            ),
            subtitle,
            "#147978",
        )
        sheet(
            book,
            "Рисунки",
            [
                ("Проект", 42, ""),
                ("Объект", 30, ""),
                ("Рисунок", 36, ""),
                ("Описание рисунка", 50, ""),
                ("Адрес", 40, ""),
                ("Расположение", 36, ""),
                ("Статус", 20, ""),
                ("Плановая дата", 18, day),
                ("Дата печати", 18, day),
                ("Ширина, мм", 17, "0"),
                ("Высота, мм", 17, "0"),
                ("Площадь, м²", 18, number),
                ("Расчёт", 19, ""),
                ("Автор", 24, ""),
                ("Изменён, UTC", 23, stamp),
                ("Описание объекта", 44, ""),
                ("Схема", 13, ""),
                ("Подписи схемы", 38, ""),
                ("Метка X, Y (800 × 480)", 24, ""),
                ("Вложений", 14, "0"),
                ("ID объекта", 16, "0"),
                ("ID рисунка", 16, "0"),
            ],
            (
                job_line(j, paths[j["project_id"]])
                for j in sorted(jobs, key=lambda a: paths[a["project_id"]])
            ),
            subtitle,
            "#5346AC",
        )
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name=f"PrintCRM-{date.today().isoformat()}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
