"""System identity. Only display data and the sign-in toggle are public."""

import json
from io import BytesIO
from pathlib import Path

from flask import Blueprint, Response, abort, current_app, render_template, request

from .auth import check_session, require
from .db import field, one, transaction

api = Blueprint("identity", __name__)


def branding():
    return dict(
        one("""SELECT crm_name name, crm_logo IS NOT NULL custom, branding_version version
                          FROM settings WHERE id=1""")
    )


def index():
    config = branding()
    login = one("SELECT yandex_enabled,yandex_origin FROM settings WHERE id=1")
    return render_template(
        "index.html", crm=config, provider=login["yandex_origin"] if login["yandex_enabled"] else ""
    )


def logo_png(raw):
    from PIL import Image, ImageOps

    try:
        with Image.open(BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as img:
            if img.width * img.height > 16000000:
                abort(400, "Логотип больше 16 мегапикселей")
            img.thumbnail((512, 512), Image.Resampling.LANCZOS)
            clean = ImageOps.exif_transpose(img).convert("RGBA")
            clean.info.clear()
            out = BytesIO()
            clean.save(out, format="PNG")
            return out.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        abort(400, "Выберите изображение PNG, JPEG или WebP")


@api.route("/api/admin/branding", methods=["GET", "PUT"])
def configure():
    require("admin")
    if request.method in ("GET", "HEAD"):
        return branding()
    request.max_content_length = 5 * 1024**2
    data = request.form
    name = field(data, "name", 64, True)
    if any(ord(c) < 32 for c in name):
        abort(400, "Название должно быть в одну строку")
    upload = request.files.get("logo")
    raw = upload.read() if upload and upload.filename else b""
    if len(raw) > 4194304:
        abort(413)
    if upload and upload.filename and not raw:
        abort(400, "Пустой файл")
    logo = logo_png(raw) if raw else None
    with transaction() as conn:
        check_session()
        if data.get("version", type=int) != branding()["version"]:
            abort(409, "Настройки уже изменились. Обновите страницу.")
        conn.execute(
            """UPDATE settings SET crm_name=?,branding_version=branding_version+1,
            crm_logo=CASE WHEN ? THEN NULL ELSE COALESCE(?,crm_logo) END WHERE id=1""",
            (name, data.get("remove") == "1", logo),
        )
    return branding()


@api.get("/logo.png")
def logo():
    image = one("SELECT crm_logo FROM settings WHERE id=1")[0]
    if not image:
        return current_app.send_static_file("mark.svg")
    return Response(image, mimetype="image/png")


@api.get("/manifest.webmanifest")
def manifest():
    config = branding()
    template = Path(current_app.static_folder) / "manifest.webmanifest"
    data = json.loads(template.read_text(encoding="utf-8"))
    data.update(name=config["name"], short_name=config["name"])
    for icon in data["icons"]:
        icon["src"] += "?v=" + str(config["version"])
    return Response(json.dumps(data, ensure_ascii=False), mimetype="application/manifest+json")


@api.get("/icon/<int:size>.png")
def icon(size):
    from PIL import Image, ImageDraw

    if size not in (192, 512):
        abort(404)
    raw = one("SELECT crm_logo FROM settings WHERE id=1")[0]
    if raw:
        image = Image.new("RGBA", (640, 640), "white")
        mark = Image.open(BytesIO(raw))
        image.alpha_composite(mark, ((640 - mark.width) // 2, (640 - mark.height) // 2))
    else:
        image = Image.new("RGB", (640, 640), "#4266ff")
        draw = ImageDraw.Draw(image)
        draw.line([(175, 460), (175, 175), (378, 175)], fill="white", width=52)
        draw.arc((278, 149, 500, 389), -90, 90, fill="white", width=52)
        draw.line([(388, 363), (275, 363), (275, 460)], fill="white", width=52)
        draw.line([(275, 266), (393, 266)], fill="#90fbe0", width=45)
        draw.ellipse((355, 425, 415, 485), fill="#90fbe0")
    out = BytesIO()
    image.resize((size, size), Image.Resampling.LANCZOS).save(out, format="PNG")
    return Response(out.getvalue(), mimetype="image/png")
