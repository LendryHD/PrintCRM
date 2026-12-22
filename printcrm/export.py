"""Selectable, sortable, print-friendly sheets. No embeds, external links or attachments."""

import json
import math
from datetime import date, datetime, timezone
from io import BytesIO

import xlsxwriter
from flask import Blueprint, abort, g, send_file

from .access import descendants, project_list, project_roles
from .auth import require
from .db import body, boolean, db, one, rows, transaction
from .excel_layout import (
    ACCENTS,
    COLUMNS,
    FULL,
    NAMES,
    SHORT,
    current_layout,
    validate_layout,
)

api = Blueprint("export", __name__, url_prefix="/api")


def timestamp(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).replace(tzinfo=None)


def excel_day(value):
    return date.fromisoformat(value) if value else None


@api.get("/excel")
def layout_settings():
    if "admin" not in g.user["permissions"].split(","):
        return {"layout": current_layout()["layout"]}
    return dict(
        current_layout(),
        short=SHORT,
        full=FULL,
        fields={key: {field: desc[0] for field, desc in fields.items()} for key, fields in COLUMNS.items()},
    )


@api.put("/excel")
def save_layout():
    require("admin")
    data = body()
    layout = validate_layout(data.get("layout"))
    with transaction() as conn:
        if data.get("version") != current_layout()["version"]:
            abort(409, "Настройки уже изменились. Откройте настройки Excel заново.")
        conn.execute(
            "UPDATE settings SET excel_layout=?, excel_version=excel_version+1 WHERE id=1",
            (json.dumps(layout),),
        )
        return current_layout()


def sheet(book, key, fields, data, subtitle):
    title = NAMES[key]
    accent = ACCENTS[key]
    columns = [COLUMNS[key][field] for field in fields]
    ws = book.add_worksheet(title)
    ws.hide_gridlines(2)
    ws.set_tab_color(accent)
    ws.set_landscape()
    ws.set_paper(9)
    ws.fit_to_pages(1, 0)
    ws.set_margins(0.25, 0.25, 0.5, 0.5)
    crm = one("SELECT crm_name FROM settings")[0]
    ws.set_footer("&L" + crm.replace("&", "&&") + "&R&P / &N")
    start = 3 if subtitle else 0
    ws.repeat_rows(0, start)
    ws.freeze_panes(start + 1, min(2, len(fields) - 1))
    ws.set_zoom(85)
    if subtitle:
        for i, text in enumerate((crm + "    /    " + title, subtitle)):
            fmt = book.add_format(
                {
                    "bg_color": "#E8EFFC" if i else "#13284A",
                    "font_color": "#244274" if i else "white",
                    "bold": not i,
                    "font_size": 11 if i else 16,
                    "valign": "vcenter",
                    "indent": 1,
                    "text_wrap": True,
                }
            )
            if len(fields) == 1:
                ws.write_string(i, 0, text, fmt)
            else:
                ws.merge_range(i, 0, i, len(fields) - 1, text, fmt)
            width = sum(col[1] for col in columns)
            ws.set_row(i, max(23 if i else 32, math.ceil(len(text) / (width * 0.75)) * (17 if i else 25)))
        ws.set_row(2, 7)
    ws.set_row(start, 34)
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
        ws.write_string(start, col, label, header)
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
    last = start
    for last, record in enumerate(data, start + 1):
        lines = 1
        for col, (_, width, kind) in enumerate(columns):
            value = record[fields[col]]
            fmt = formats[kind, last % 2]
            if isinstance(value, str):
                # Write arbitrary user text literally, even if it starts with '=' or a URL.
                ws.write_string(last, col, value, fmt)
                lines = max(
                    lines,
                    sum(max(1, math.ceil(len(line) / (width * 0.85))) for line in value.splitlines()),
                )
            else:
                ws.write(last, col, value, fmt)
        ws.set_row(last, min(300, lines * 16 + 10))
    ws.autofilter(start, 0, max(start + 1, last), len(columns) - 1)


def metrics(items):
    return {
        "count": len(items),
        "planned_count": sum(not j["printed"] for j in items),
        "printed_count": sum(bool(j["printed"]) for j in items),
        "planned_area": round(sum(j["area"] for j in items if not j["printed"]), 6),
        "printed_area": round(sum(j["area"] for j in items if j["printed"]), 6),
        "area": round(sum(j["area"] for j in items), 6),
    }


def job_line(j, path):
    plan = json.loads(j["plan"])
    labels = [s["text"] for s in plan if s["kind"] == "label"]
    pin = next((s["p"][0] for s in plan if s["kind"] == "pin"), None)
    return dict(
        j,
        path=path,
        status={
            "printed": "Напечатано",
            "planned": "В плане",
            "reprint": "Перепечатка",
            "progress": "В работе",
            "approval": "Согласование",
        }[j["stage"]],
        planned=excel_day(j["planned"]),
        printed=excel_day(j["printed"]),
        method="Вручную" if j["manual"] else "По размерам",
        updated=timestamp(j["updated"]),
        scheme="Да" if plan else "Нет",
        labels=" · ".join(labels),
        pin=f"{pin[0]}, {pin[1]}" if pin else "",
    )


def markers(ids):
    return ",".join("?" for _ in ids) or "NULL"


def selection(kind, selected, roles, subtree):
    """Resolve all submitted IDs before reading file counts or calculating totals."""
    denied = "Часть записей недоступна. Обновите страницу и повторите выбор."
    if kind == "projects":
        ids = selected.copy()
        if not ids.issubset(roles):
            abort(403, denied)
        if subtree and ids != roles.keys():
            for pid in selected:
                ids.update(descendants(pid))
        sites = rows(
            f"SELECT * FROM sites WHERE project_id IN ({markers(ids)}) ORDER BY name,id",
            *ids,
        )
    else:
        site_ids = selected
        if kind == "jobs":
            links = rows(f"SELECT site_id FROM jobs WHERE id IN ({markers(selected)})", *selected)
            if len(links) != len(selected):
                abort(403, denied)
            site_ids = {row["site_id"] for row in links}
        sites = rows(
            f"SELECT * FROM sites WHERE id IN ({markers(site_ids)}) ORDER BY name,id",
            *site_ids,
        )
        if len(sites) != len(site_ids):
            abort(403, denied)
        ids = {site["project_id"] for site in sites}
    if not (ids - {None}).issubset(roles):
        abort(403, denied)
    # Site exports include every drawing at those sites. Drawing exports must never
    # pull in other work at the same address, even for the project owner.
    column, keys = ("j.id", selected) if kind == "jobs" else ("s.id", [s["id"] for s in sites])
    jobs = rows(
        f"""SELECT j.*,s.name AS site,s.description AS site_desc,s.address,s.project_id,
        u.name AS author_name,(SELECT count(*) FROM files WHERE job_id=j.id) AS file_count
        FROM jobs j JOIN sites s ON j.site_id=s.id JOIN users u ON u.id=j.author
        WHERE {column} IN ({markers(keys)}) ORDER BY s.name,COALESCE(j.printed,j.planned),j.id""",
        *keys,
    )
    return ids, sites, jobs


@api.post("/projects/export", defaults={"kind": "projects"})
@api.post("/sites/export", defaults={"kind": "sites"})
@api.post("/jobs/export", defaults={"kind": "jobs"})
def export(kind):
    req = body()
    selected = req.get("ids")
    if (
        not isinstance(selected, list)
        or not selected
        or any(type(i) is not int or not 0 < i < 2**63 for i in selected)
    ):
        abort(400, "Отметьте записи для экспорта")
    # Keep one read snapshot for permissions, the tree and all rows.
    db().execute("BEGIN")
    if "layout" in req:
        require("admin")
        layout = validate_layout(req["layout"])
    else:
        layout = current_layout()["layout"]
    roles = project_roles()
    ids, sites, jobs = selection(kind, set(selected), roles, boolean(req, "subtree", True))
    projects = {p["id"]: p for p in project_list(roles)}
    db().commit()
    if None in ids:
        projects[None] = {
            "id": None,
            "name": "Общий журнал",
            "description": "",
            "author": "",
            "created": None,
            "updated": None,
        }

    def path(pid):
        chunks = []
        while pid is not None:
            chunks.append(projects[pid]["name"])
            pid = projects[pid]["parent_id"]
        return " / ".join(reversed(chunks)) or "Общий журнал"

    paths = {pid: path(pid) for pid in ids}
    by_project = {pid: [] for pid in ids}
    by_site = {s["id"]: [] for s in sites}
    site_counts = dict.fromkeys(ids, 0)
    for s in sites:
        site_counts[s["project_id"]] += 1
    for j in jobs:
        by_project[j["project_id"]].append(j)
        by_site[j["site_id"]].append(j)
    project_stats = {pid: metrics(items) for pid, items in by_project.items()}
    aggregate = {pid: stats["area"] for pid, stats in project_stats.items()}
    for pid, total in list(aggregate.items()):
        branch = projects[pid]["parent_id"] if pid is not None else None
        while branch is not None:
            if branch in ids:
                aggregate[branch] += total
            branch = projects[branch]["parent_id"]

    def project_line(pid):
        p = projects[pid]
        return dict(
            p,
            path=paths[pid],
            sites=site_counts[pid],
            **project_stats[pid],
            subtree_area=round(aggregate[pid], 6),
            created=timestamp(p["created"]) if pid is not None else None,
            updated=timestamp(p["updated"]) if pid is not None else None,
        )

    records = {
        "projects": (project_line(pid) for pid in sorted(ids, key=paths.get)),
        "sites": (
            dict(s, path=paths[s["project_id"]], **metrics(by_site[s["id"]]))
            for s in sorted(sites, key=lambda a: paths[a["project_id"]])
        ),
        "jobs": (
            job_line(j, paths[j["project_id"]]) for j in sorted(jobs, key=lambda a: paths[a["project_id"]])
        ),
    }
    subtitle = ""
    if layout["summary"]:
        summary = metrics(jobs)
        subtitle = (
            f"Проектов — {len(ids - {None})}{' + общий журнал' if None in ids else ''}"
            f"     Объектов — {len(sites)}     Рисунков — {len(jobs)}"
            f"     В плане — {summary['planned_area']} м²     Напечатано — {summary['printed_area']} м²"
            f"     Всего — {summary['area']} м²"
        )
    output = BytesIO()
    with xlsxwriter.Workbook(output, {"strings_to_formulas": False, "strings_to_urls": False}) as book:
        for key in NAMES:
            if key in layout["sheets"]:
                sheet(book, key, layout["sheets"][key], records[key], subtitle)
        if kind in layout["sheets"]:
            book.get_worksheet_by_name(NAMES[kind]).activate()
    output.seek(0)
    return send_file(
        output,
        as_attachment=True,
        download_name=f"PrintCRM-{date.today().isoformat()}.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
