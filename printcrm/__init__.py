import json
import os
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request
from werkzeug.exceptions import HTTPException

from . import (
    assets,
    auth,
    backup,
    building,
    documents,
    export,
    files,
    identity,
    operations,
    posts,
    projects,
    records,
    sharing,
    work,
    yandex,
)
from .db import close_db, db, one


def create_app(config=None):
    app = Flask(__name__)
    marker = Path(__file__).resolve().parents[1] / "REVISION"
    revision = marker.read_text().strip() if marker.exists() else "dev"
    app.config.from_mapping(
        DATA=Path(os.environ.get("PRINTCRM_DATA", "data")).resolve(),
        SECURE=os.environ.get("PRINTCRM_SECURE") == "1",
        MAX_CONTENT_LENGTH=512 * 1024,
        FILE_LIMIT=int(os.environ.get("PRINTCRM_MAX_MB", "4096")) * 1024**2,
    )
    if config:
        app.config.update(config)
    app.json.ensure_ascii = False
    app.teardown_appcontext(close_db)
    app.register_blueprint(auth.api)
    app.register_blueprint(files.api)
    app.register_blueprint(work.api)
    for module in (
        identity,
        yandex,
        projects,
        posts,
        sharing,
        export,
        records,
        assets,
        building,
        operations,
        backup,
        documents,
    ):
        app.register_blueprint(module.api)

    @app.get("/")
    def index():
        return identity.index()

    @app.get("/sw.js")
    def worker():
        static = Path(app.static_folder)
        version = (
            str(identity.branding()["version"]) + "-" + str(one("SELECT yandex_version FROM settings")[0])
        )
        assets = ["/", "/logo.png", "/icon/192.png", "/icon/512.png", "/manifest.webmanifest"] + [
            "/static/" + item.name
            for item in sorted(static.iterdir())
            if item.suffix in (".js", ".css", ".svg", ".webmanifest") and item.name != "worker.js"
        ]
        prefix = (
            "const cacheName="
            + json.dumps("printcrm-shell-" + revision + "-" + version)
            + ",shell="
            + json.dumps(assets)
            + ";\n"
        )
        return Response(
            prefix + (static / "worker.js").read_text(encoding="utf-8"), mimetype="text/javascript"
        )

    @app.get("/health")
    def health():
        one("SELECT id FROM settings WHERE id=1")
        return {"ok": True, "revision": revision}

    @app.before_request
    def guard():
        if request.method in ("GET", "HEAD") and request.blueprint in (
            "projects",
            "posts",
            "work",
            "sharing",
            "files",
            "records",
            "assets",
            "building",
            "operations",
        ):
            db().execute("BEGIN")
        if request.path.startswith("/api/"):
            # This custom header is mandatory even on login. No cross-origin CORS grants.
            if request.method not in ("GET", "HEAD", "OPTIONS") and (
                request.headers.get("X-PrintCRM") != "1"
                or request.headers.get("Sec-Fetch-Site") == "cross-site"
            ):
                abort(403, "Недопустимый источник запроса")
            if request.endpoint not in ("auth.login", "yandex.start", "yandex.finish"):
                auth.authenticate()

    @app.after_request
    def security(response):
        response.headers.update(
            {
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
                "Cross-Origin-Resource-Policy": "same-origin",
            }
        )
        if request.blueprint == "sharing":
            response.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; "
            "media-src 'self' blob:; frame-src https://www.youtube-nocookie.com https://rutube.ru; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        msg = error.description
        if error.code == 413:
            msg = "Превышен допустимый размер данных"
        elif error.code >= 500 and error.code != 502:
            msg = "Ошибка сервера. Проверьте журнал приложения."
        response = jsonify(error=msg)
        if error.code == 416 and error.length is not None:
            response.headers["Content-Range"] = f"bytes */{error.length}"
        return response, error.code

    return app
