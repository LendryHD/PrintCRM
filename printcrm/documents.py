"""Downloadable project documents. Content is drawn from the viewer's accessible records."""

import base64
import io
import json
import tempfile
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.sax.saxutils import escape

from flask import Blueprint, Response, abort, request
from PIL import Image, ImageDraw, ImageFont
from werkzeug.exceptions import HTTPException

from .access import check_project, descendants
from .assets import render, thumbnail
from .auth import require
from .building import floor_list
from .db import body, boolean, db, existing, field, one, rows, transaction
from .work import day

api = Blueprint("documents", __name__, url_prefix="/api")
TITLES = {
    "offer": "Коммерческое предложение",
    "estimate": "Смета проекта",
    "report": "Отчёт о выполненных работах",
    "act": "Акт выполненных работ",
    "photos": "Фотоотчёт до и после",
    "passport": "Паспорт объекта",
}
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FLAGS = ("address", "description", "sizes", "sign", "location", "dates")


def settings():
    return json.loads(one("SELECT documents FROM settings")[0])


@api.route("/documents/settings", methods=["GET", "PUT"])
def configure():
    require("admin")
    if request.method == "PUT":
        data = body()
        with transaction() as conn:
            config = {k: boolean(data, k, True) for k in FLAGS}
            config.update(
                company=field(data, "company", 200),
                details=field(data, "details", 2500),
                footer=field(data, "footer", 1500),
                logo="" if boolean(data, "remove") else settings().get("logo", ""),
            )
            conn.execute("UPDATE settings SET documents=?", (json.dumps(config, ensure_ascii=False),))
    return settings()


@api.put("/documents/logo")
def logo():
    require("admin")
    request.max_content_length = 8 * 1024**2
    with tempfile.NamedTemporaryFile() as temp:
        temp.write(request.get_data())
        temp.flush()
        data = base64.b64encode(render(temp.name, limit=420)).decode()
    with transaction() as conn:
        config = settings()
        config["logo"] = data
        conn.execute("UPDATE settings SET documents=?", (json.dumps(config, ensure_ascii=False),))
    return {"ok": True}


def diagram(shapes, pins, background=""):
    img = Image.new("RGB", (800, 480), "#f3f6fb")
    if background:
        photo = Image.open(io.BytesIO(base64.b64decode(background)))
        photo.thumbnail(img.size)
        img.paste(photo, ((800 - photo.width) // 2, (480 - photo.height) // 2))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, 17)
    for s in shapes:
        points = list(map(tuple, s["p"]))
        x, y = points[0]
        if s["kind"] in ("room", "column"):
            a, b = points[1]
            draw.rectangle((min(x, a), min(y, b), max(x, a), max(y, b)), outline="#284666", width=4)
        elif s["kind"] == "label":
            draw.text((x, y), s["text"], font=font, fill="#18315d", anchor="ls")
        elif s["kind"] == "pin":
            draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill="#235de4")
        else:
            draw.line(
                points,
                fill={"window": "#209fc9", "door": "#bc6719", "stairs": "#856abd"}.get(s["kind"], "#284666"),
                width=4,
            )
    for p in pins:
        x, y = p["x"], p["y"]
        draw.ellipse((x - 12, y - 12, x + 12, y + 12), fill="#2259da")
        draw.text((x, y), str(p["job_id"]), fill="white", font=font, anchor="mm")
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=90)
    return out.getvalue()


def fmt(n):
    return f"{n:,.2f}".replace(",", " ").replace(".", ",")


def pdf(title, kind, config, sites, client, when, rate):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image as Picture
    from reportlab.platypus import (
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    if "DejaVu" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DejaVu", FONT))
    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out,
        pagesize=A4,
        leftMargin=40,
        rightMargin=40,
        topMargin=42,
        bottomMargin=50,
        title=title,
        author=config.get("company") or one("SELECT crm_name FROM settings")[0],
    )
    story = []

    def text(content, size=10, color="#182e4a"):
        style = ParagraphStyle(
            "body",
            fontName="DejaVu",
            fontSize=size,
            leading=size * 1.35,
            textColor=colors.HexColor(color),
            spaceAfter=5,
        )
        return Paragraph(escape(str(content)).replace("\n", "<br/>"), style)

    def photo(data, w, h):
        pic = Picture(io.BytesIO(data))
        factor = min(w / pic.imageWidth, h / pic.imageHeight)
        pic.drawWidth = pic.imageWidth * factor
        pic.drawHeight = pic.imageHeight * factor
        pic.hAlign = "LEFT"
        story.extend([pic, Spacer(1, 9)])

    def flag(k):
        return config.get(k, True)

    if config.get("logo"):
        photo(base64.b64decode(config["logo"]), 124, 52)
    if config.get("company"):
        story.append(text(config["company"], 14))
    if config.get("details"):
        story.append(text(config["details"], 9))
    story.extend([Spacer(1, 9), text(title, 19, "#244dbe"), text(when.strftime("%d.%m.%Y"), 10)])
    if client:
        story.append(text("Заказчик · " + client))
    money = kind in ("offer", "estimate", "act")
    total = Decimal(0)
    count = 0
    cost = Decimal(0)
    for site in sites:
        jobs = rows("SELECT * FROM jobs WHERE site_id=? ORDER BY title,id", site["id"])
        if kind in ("report", "act"):
            jobs = [j for j in jobs if j["printed"]]
        if not jobs and kind != "passport":
            continue
        story.extend([Spacer(1, 12), text(site["name"], 15)])
        if flag("address") and site["address"]:
            story.append(text(site["address"]))
        if flag("description") and site["description"]:
            story.append(text(site["description"]))
        if kind == "passport":
            for floor in floor_list(site["id"]):
                story.append(text(floor["name"], 12))
                photo(
                    diagram(floor["plan"], floor["pins"], existing("floors", floor["id"])["background"]),
                    490,
                    294,
                )
                for pin in floor["pins"]:
                    story.append(
                        text("№ " + str(pin["job_id"]) + " · " + existing("jobs", pin["job_id"])["title"])
                    )
        header = (
            ["Рисунок"] + (["Размер, мм"] if flag("sizes") else []) + ["м²"] + (["Сумма, ₽"] if money else [])
        )
        widths = [95] * (len(header) - 1)
        data = [[text(h, 9, "#ffffff") for h in header]]
        for j in jobs:
            a = Decimal(str(j["area"]))
            subtotal = (a * rate).quantize(Decimal("0.01"))
            total += a
            count += 1
            cost += subtotal
            name = f"№ {j['id']} · {j['title']}"
            if flag("location") and j["location"]:
                name += "\n" + j["location"]
            if flag("dates"):
                name += "\n" + ("Печать " + j["printed"] if j["printed"] else "План " + j["planned"])
            line = (
                [name]
                + ([f"{j['width_mm']} × {j['height_mm']}"] if flag("sizes") else [])
                + [str(a).replace(".", ",")]
                + ([fmt(subtotal)] if money else [])
            )
            data.append([text(v, 9) for v in line])
        if jobs:
            table = Table(data, colWidths=[500 - sum(widths), *widths], repeatRows=1)
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#254773")),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#eef3fb"), colors.white]),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            story.append(table)
        for j in jobs:
            if flag("description") and j["description"]:
                story.append(text(j["title"] + " · " + j["description"], 9))
            if kind == "passport" and j["plan"] != "[]":
                story.append(text(j["title"], 12))
                photo(diagram(json.loads(j["plan"]), []), 470, 260)
            if kind == "photos":
                story.append(text(j["title"], 12))
                for purpose, label in (("before", "До"), ("after", "После")):
                    images = rows(
                        "SELECT * FROM files WHERE job_id=? AND purpose=? ORDER BY id", j["id"], purpose
                    )
                    story.append(text(label if images else label + " · фото не загружено"))
                    for image in images:
                        try:
                            photo(thumbnail(image, 1100), 425, 245)
                        except (HTTPException, OSError):
                            story.append(text("Нет превью · " + image["name"]))
    if not count and kind != "passport":
        abort(400, "Нет подходящих рисунков. Для акта и отчёта нужна фактическая дата печати.")
    story.extend(
        [Spacer(1, 14), text(f"Рисунков: {count}     Площадь: {str(total).replace('.', ',')} м²", 12)]
    )
    if money:
        story.extend(
            [text("Ставка: " + fmt(rate) + " ₽/м²"), text("Итого: " + fmt(cost) + " ₽", 15, "#244dbe")]
        )
    if config.get("footer"):
        story.append(text(config["footer"]))
    if flag("sign"):
        story.extend(
            [Spacer(1, 28), text("Исполнитель __________________          Заказчик __________________")]
        )

    def number(canvas, doc):
        canvas.setFont("DejaVu", 9)
        canvas.drawRightString(548, 26, f"Стр. {doc.page}")

    doc.build(story, onFirstPage=number, onLaterPages=number)
    return out.getvalue()


@api.post("/documents")
def document():
    data = body()
    kind = field(data, "kind", 20)
    if kind not in TITLES:
        abort(400)
    try:
        rate = Decimal(field(data, "rate", 16) or "0")
    except InvalidOperation:
        abort(400)
    if not rate.is_finite() or not 0 <= rate <= 1000000000 or not -2 <= rate.as_tuple().exponent <= 10:
        abort(400, "Проверьте цену")
    when = date.fromisoformat(day(data, "date") or date.today().isoformat())
    client = field(data, "client", 300)
    db().execute("BEGIN")
    if data.get("site_id") is not None:
        site = dict(existing("sites", data["site_id"]))
        check_project(site["project_id"])
        sites = [site]
    else:
        pid = data.get("project_id")
        check_project(pid)
        if pid is None:
            sites = rows("SELECT * FROM sites WHERE project_id IS NULL ORDER BY name")
        else:
            ids = descendants(pid)
            sites = rows(
                f"SELECT * FROM sites WHERE project_id IN ({','.join('?' for _ in ids)}) ORDER BY name", *ids
            )
    if not sites:
        abort(400, "Добавьте объекты в проект")
    result = pdf(TITLES[kind], kind, settings(), sites, client, when, rate)
    return Response(
        result,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="PrintCRM-{kind}.pdf"'},
    )
