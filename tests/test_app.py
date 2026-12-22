import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import pyotp

from printcrm import create_app
from printcrm.auth import admin_password
from printcrm.db import initialize, one

HEADERS = {"X-PrintCRM": "1"}
PASSWORD = "test-only-December!"
JOB = {
    "title": "Музыка",
    "new_site": {"name": "Школа", "address": "ул. Мира, 10"},
    "planned": "2026-12-21",
    "location": "Лестница, 2 этаж",
    "width_mm": 4026,
    "height_mm": 510,
    "plan": [{"kind": "room", "p": [[10, 10], [300, 240]]}, {"kind": "pin", "p": [[140, 10]]}],
}


class AppCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = create_app({"TESTING": True, "DATA": self.root})
        self.c = self.app.test_client()
        with self.app.app_context():
            initialize()
            pwd = admin_password()
            initialize()
            self.assertIsNone(admin_password())
        self.post("login", {"login": "Admin", "password": pwd})
        self.assertEqual(self.c.get("/api/board").status_code, 403)
        self.post("password", {"password": pwd, "new": PASSWORD})

    def post(self, url, data, status=200, method="POST", client=None):
        response = (client or self.c).open("/api/" + url, method=method, json=data, headers=HEADERS)
        self.assertEqual(response.status_code, status, response.get_data(as_text=True)[:350])
        return response.json

    def job(self):
        jid = self.post("jobs", JOB)["id"]
        return self.c.get(f"/api/jobs/{jid}").json

    def upload(self, jid, name, content, status=200):
        r = self.c.put(f"/api/jobs/{jid}/files", query_string={"name": name}, data=content, headers=HEADERS)
        self.assertEqual(r.status_code, status, r.get_data(as_text=True))
        return r.json


class PrintCRM(AppCase):
    def test_sizes_dates_site_and_conflict(self):
        job = self.job()
        self.assertAlmostEqual(job["area"], 2.05326)
        self.assertEqual(job["plan"], JOB["plan"])
        self.assertEqual(self.c.get("/api/board").json["jobs"][0]["has_plan"], 1)
        change = {**job, "printed": "2026-12-22", "manual": True, "area": 1.99}
        self.post("jobs/1", change, method="PUT")
        self.post("jobs/1", change, 409, "PUT")
        row = self.c.get("/api/board").json["jobs"][0]
        self.assertEqual((row["printed"], row["planned"], row["area"]), ("2026-12-22", "2026-12-21", 1.99))
        self.post("sites/1", {"version": 1}, 409, "DELETE")
        self.post("jobs/1", {"version": row["version"]}, method="DELETE")
        self.post("sites/1", {"version": 1}, method="DELETE")

    def test_validation(self):
        for bad in [
            {"width_mm": -10},
            {"height_mm": True},
            {"planned": "2025-02-29"},
            {"plan": [{"kind": "pin", "p": [[-1, 0]]}]},
            {"plan": [{"kind": "html", "p": [[1, 2]]}]},
            {"manual": True, "area": 0},
            {"plan": [JOB["plan"][1]] * 2},
        ]:
            self.post("jobs", {**JOB, **bad}, 400)
        self.assertEqual(self.c.get("/api/board").json, {"sites": [], "jobs": []})

    def test_auth_and_rate_limit(self):
        self.assertEqual(self.c.post("/api/login", json={}).status_code, 403)
        self.assertEqual(
            self.c.post(
                "/api/logout", json={}, headers={**HEADERS, "Sec-Fetch-Site": "cross-site"}
            ).status_code,
            403,
        )
        self.assertTrue(self.c.get_cookie("printcrm").http_only)
        self.post("logout", {})
        self.assertEqual(self.c.get("/api/board").status_code, 401)
        for _ in range(10):
            self.post("login", {"login": "admin", "password": "wrong"}, 400)
        self.post("login", {"login": "admin", "password": PASSWORD}, 429)

    def test_rights_and_revocation(self):
        self.job()
        self.post(
            "users",
            {
                "name": "Оператор",
                "login": "print",
                "role": "operator",
                "password": PASSWORD,
                "permissions": ["admin"],
            },
            400,
        )
        user = self.post(
            "users",
            {
                "name": "Оператор",
                "login": "print",
                "role": "operator",
                "password": PASSWORD,
                "permissions": ["upload"],
            },
        )
        other = self.app.test_client()
        self.post("login", {"login": "print", "password": PASSWORD}, client=other)
        self.post("password", {"password": PASSWORD, "new": PASSWORD + "1"}, client=other)
        self.assertEqual(other.get("/api/board").status_code, 200)
        for url in ("users", "storage"):
            self.assertEqual(other.get("/api/" + url).status_code, 403)
        self.post("jobs", JOB, 403, client=other)
        self.post("jobs/1", {"version": 1}, 403, "DELETE", other)
        r = other.put("/api/jobs/1/files?name=x.txt", data=b"yes", headers=HEADERS)
        self.assertEqual(r.status_code, 200)
        self.post(
            "users/" + str(user["id"]),
            {"name": "Оператор", "role": "viewer", "active": False},
            method="PUT",
        )
        self.assertEqual(other.get("/api/board").status_code, 401)
        self.post("users/1", {"role": "viewer"}, 400, "PUT")

    def test_totp_required_and_replay(self):
        other = self.app.test_client()
        self.post(
            "users",
            {"name": "Вера", "login": "vera", "role": "viewer", "password": PASSWORD, "require_totp": True},
        )
        data = {"login": "vera", "password": PASSWORD}
        self.post("login", data, client=other)
        self.post("password", {"password": PASSWORD, "new": PASSWORD + "x"}, client=other)
        data["password"] += "x"
        self.assertEqual(other.get("/api/board").status_code, 403)
        result = self.post("totp/setup", data, client=other)
        self.assertTrue(result["qr"].startswith("data:image/png;base64,"))
        now = int(time.time())
        totp = pyotp.TOTP(result["key"])
        data["code"] = totp.at(now)
        self.post("totp/enable", data, client=other)
        self.assertEqual(other.get("/api/board").status_code, 200)
        self.post("totp/disable", data, 403, client=other)
        self.post("logout", {}, client=other)
        self.post("login", data, 400, client=other)
        self.assertEqual(other.get("/api/board").status_code, 401)
        with patch("time.time", return_value=now + 60):
            self.assertTrue(self.post("login", {**data, "code": ""}, client=other)["need_totp"])
            self.post("login", {**data, "code": totp.at(now + 60)}, client=other)
        with self.app.app_context():
            self.assertNotIn(result["key"].encode(), one("SELECT secret FROM users WHERE login='vera'")[0])

    def test_files(self):
        jid = self.job()["id"]
        self.upload(jid, "../x", b"x", 400)
        self.app.config["FILE_LIMIT"] = 64
        self.upload(jid, "x", b"x" * 65, 413)
        self.upload(jid, "1.svg", b"<svg></svg>")
        fid = self.upload(jid, "фото.png", b"\x89PNG\r\n\x1a\nabc")["id"]
        self.assertEqual(self.c.get("/api/board").json["jobs"][0]["preview"], fid)
        self.assertEqual(self.app.test_client().get("/api/files/1").status_code, 401)
        with self.c.get("/api/files/1?preview=1") as r:
            self.assertIn("attachment", r.headers["Content-Disposition"])
        with self.c.get(f"/api/files/{fid}?preview=1") as r:
            self.assertEqual(r.mimetype, "image/png")
        self.post(f"files/{fid}", {}, method="DELETE")
        self.post(f"jobs/{jid}", {"version": 1}, method="DELETE")
        self.assertEqual(self.c.get(f"/api/files/{fid}").status_code, 404)
        self.assertEqual(len(self.c.get("/api/trash").json), 2)
        for record in self.c.get("/api/trash").json:
            self.post("trash/" + str(record["id"]), {}, method="DELETE")
        self.assertEqual(list((self.root / "files").iterdir()), [])

    def test_storage_validation(self):
        self.post("storage", {"enabled": True, "endpoint": "http://insecure.example.org"}, 400, "PUT")
        self.post(
            "storage",
            {
                "enabled": True,
                "endpoint": "https://minio.example.org",
                "bucket": "layouts",
                "extensions": "tiff",
            },
            400,
            "PUT",
        )
        self.assertFalse(self.c.get("/api/storage").json["enabled"])

    @unittest.skipUnless(os.getenv("TEST_S3_URL"), "Set TEST_S3_URL for an S3 integration test")
    def test_s3_end_to_end(self):
        settings = {
            "enabled": True,
            "endpoint": os.environ["TEST_S3_URL"],
            "bucket": os.environ["TEST_S3_BUCKET"],
            "access": os.environ["TEST_S3_ACCESS"],
            "secret": os.environ["TEST_S3_SECRET"],
            "extensions": ".Tif, TIFF",
        }
        result = self.post("storage", settings, method="PUT")
        self.assertNotIn("credentials", result)
        self.assertNotIn("secret", result)
        self.post("storage", {**settings, "access": "", "secret": ""}, method="PUT")
        jid = self.job()["id"]
        self.assertFalse(self.upload(jid, "кадр.jpg", b"jpeg")["cloud"])
        content = b"T" * (9 * 1024**2)
        f = self.upload(jid, "макет.TIF", content)
        self.assertTrue(f["cloud"])
        self.post("storage", {"enabled": False}, method="PUT")
        self.assertFalse(self.upload(jid, "local.tiff", b"local")["cloud"])
        with self.c.get("/api/files/" + str(f["id"])) as r:
            self.assertEqual(r.data, content)
        self.post(f"jobs/{jid}", {"version": 1}, method="DELETE")
        self.assertEqual(self.c.get("/api/storage").json["pending"], 0)
