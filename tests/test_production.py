import io
import os
import sqlite3
import zipfile
from pathlib import Path
from unittest import skipUnless

from PIL import Image
from test_app import HEADERS, JOB, PASSWORD, AppCase

from printcrm.backup import decrypt
from printcrm.files import connection, target


def picture(fmt="PNG"):
    stream = io.BytesIO()
    Image.new("RGB", (200, 140), "red").save(stream, fmt)
    return stream.getvalue()


class Production(AppCase):
    def setUp(self):
        super().setUp()
        self.project = self.post("projects", {"name": "Корпус"})["id"]
        self.jobdata = {
            **JOB,
            "new_site": {**JOB["new_site"], "project_id": self.project},
            "passport": {"minutes": "98", "printer": "DX-7", "mode": "CMYK+W"},
            "checklist": [True, False, True],
            "stage": "progress",
        }
        self.post("jobs", self.jobdata)
        self.floor = {
            "name": "Первый этаж",
            "level": 1,
            "plan": [{"kind": "wall", "p": [[20, 40], [520, 40]], "length": 5000, "height": 3100}],
        }
        self.post("sites/1/floors", self.floor)

    def test_building(self):
        self.post("sites/1/floors", self.floor, 409)
        self.post("sites/1/floors", {**self.floor, "level": 2, "plan": JOB["plan"]}, 400)
        marker = {"version": 1, "floor_id": 1, "x": 90, "y": 110, "wall": 0}
        self.post("jobs/1/pin", marker, method="PUT")
        self.post("jobs/1/pin", {**marker, "x": 920}, 400, "PUT")
        self.post("jobs/1/pin", {**marker, "version": 2}, 409, "PUT")
        self.post("jobs", JOB)
        self.post("jobs/2/pin", marker, 404, "PUT")
        current = self.c.get("/api/sites/1/floors").json[0]
        self.assertEqual(current["pins"][0]["y"], 40)
        r = self.c.put("/api/floors/1/image?page=1&version=1", data=picture("PDF"), headers=HEADERS)
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(self.c.get("/api/floors/1/image").mimetype, "image/jpeg")
        self.post("floors/1", {"version": 2}, method="DELETE")
        self.post("trash/1", {})
        self.assertEqual(self.c.get("/api/sites/1/floors").json[0]["pins"], current["pins"])
        self.assertEqual(self.c.get("/api/sites/1/qr").mimetype, "image/png")

    def test_revisions_archive_and_trash(self):
        for n in (1, 2):
            self.post("jobs/1/editions", {"note": str(n)})
            self.post(f"jobs/1/editions/{n}", {"note": "правка", "approved": True}, method="PUT")
        r = self.c.put("/api/jobs/1/files?name=test.tif&edition=2", data=picture("TIFF"), headers=HEADERS)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.c.get("/api/files/1/thumbnail").mimetype, "image/jpeg")
        self.post("jobs/1/comments", {"text": "готово"})
        self.post("jobs/1/favorite", {}, method="PUT")
        self.assertEqual(len(self.c.get("/api/favorites").json), 1)
        self.post("jobs/1", {"version": 1}, method="DELETE")
        self.assertEqual(self.c.get("/api/favorites").json, [])
        self.post("trash/1", {})
        job = self.c.get("/api/jobs/1").json
        self.assertEqual([e["approved"] for e in job["editions"]], [1, 0])
        self.assertEqual(job["files"][0]["edition_id"], 2)
        self.assertEqual(job["comments"][0]["content"], "готово")
        self.assertEqual(job["passport"]["printer"], "DX-7")
        self.assertEqual(job["checklist"], [True, False, True])
        self.assertGreater(len(self.c.get("/api/jobs/1/history").json), 4)
        with zipfile.ZipFile(io.BytesIO(self.c.get("/api/projects/1/archive").data)) as z:
            self.assertIn("/v2/", z.namelist()[0])
            self.assertEqual(z.read(z.namelist()[0]), picture("TIFF"))

    def test_shared_password_expiry_and_media(self):
        self.upload(1, "a.png", picture())
        options = {"attachments": True, "download": False, "password": PASSWORD}
        link = self.post("projects/1/share", options, method="PUT")
        self.assertNotIn("password", link)
        url = "/s/" + link["token"]
        guest = self.app.test_client()
        self.assertEqual(guest.get(url + "/data").status_code, 401)
        self.assertEqual(
            guest.post(url + "/unlock", json={"password": "bad"}, headers=HEADERS).status_code, 400
        )
        self.assertEqual(
            guest.post(url + "/unlock", json={"password": PASSWORD}, headers=HEADERS).status_code, 200
        )
        self.assertNotIn("staff", guest.get(url + "/data").json["jobs"][0])
        job = guest.get(url + "/jobs/1").json
        self.assertNotIn("passport", job)
        self.assertNotIn("worker", job)
        self.assertEqual(guest.get(url + "/files/1").status_code, 403)
        self.assertEqual(guest.get(url + "/files/1?preview=1").mimetype, "image/jpeg")
        self.post("projects/1/share", {**options, "password": PASSWORD + "2"}, method="PUT")
        self.assertEqual(guest.get(url + "/data").status_code, 401)
        self.post("projects/1/share", {"expires": "2000-01-01"}, method="PUT")
        self.assertEqual(guest.get(url + "/data").status_code, 404)

    def test_permissions(self):
        other = self.app.test_client()
        self.post(
            "users", {"name": "Оператор", "login": "operator", "role": "operator", "password": PASSWORD}
        )
        self.post("login", {"login": "operator", "password": PASSWORD}, client=other)
        self.post("password", {"password": PASSWORD, "new": PASSWORD + "1"}, client=other)
        self.post("documents", {"kind": "passport", "site_id": 1}, 404, client=other)
        self.post("jobs/1/comments", {"text": "x"}, 404, client=other)
        for url in ("projects/1/archive", "sites/1/floors", "floors/1/image", "jobs/1/history", "jobs/1/qr"):
            self.assertEqual(other.get("/api/" + url).status_code, 404)
        for url in ("documents/settings", "backup"):
            self.assertEqual(other.get("/api/" + url).status_code, 403)
        self.post("jobs/1", {"version": 1}, method="DELETE")
        self.assertFalse(other.get("/api/trash").json)
        self.post("trash/1", {}, 404, client=other)

    def test_inventory_visits_and_shell(self):
        self.post("stock", {"name": "Салфетки", "minimum": 2, "unit": "шт."})
        self.post("stock/6/move", {"quantity": 5.5})
        self.post("stock/6/move", {"quantity": -6}, 409)
        self.assertEqual(self.post("stock/6/move", {"quantity": -4})["balance"], 1.5)
        self.assertEqual(len(self.c.get("/api/stock").json["events"]), 2)
        self.post("visits", {"site_id": 1, "day": "2027-01-02", "note": "Замер", "at": "10:00"})
        self.assertEqual(len(self.c.get("/api/visits").json), 1)
        self.post("visits/1", {}, method="DELETE")
        self.assertEqual(self.c.get("/api/visits").json, [])
        self.assertEqual(self.c.get("/icon/512.png").mimetype, "image/png")
        self.assertIn(b"scene.js", self.c.get("/sw.js").data)

    def test_reports(self):
        data = dict(self.jobdata, version=1, printed="2026-12-22", site_id=1)
        data.pop("new_site")
        self.post("jobs/1", data, method="PUT")
        self.post("documents/settings", {"company": "Городская печать", "footer": "Пример"}, method="PUT")
        self.assertEqual(self.c.put("/api/documents/logo", data=picture(), headers=HEADERS).status_code, 200)
        self.c.put("/api/jobs/1/files?name=photo.png&purpose=after", data=picture(), headers=HEADERS)
        self.post("jobs/1/pin", {"floor_id": 1, "x": 200, "y": 40, "version": 1}, method="PUT")
        for kind in ("offer", "estimate", "act", "report", "photos", "passport"):
            r = self.c.post(
                "/api/documents", json={"project_id": 1, "kind": kind, "rate": "128.9"}, headers=HEADERS
            )
            self.assertEqual(r.status_code, 200, r.data[:200])
            self.assertTrue(r.data.startswith(b"%PDF-"))
            if os.environ.get("TEST_PDF_DIR"):
                (Path(os.environ["TEST_PDF_DIR"]) / (kind + ".pdf")).write_bytes(r.data)

    @skipUnless(os.environ.get("TEST_S3_URL"), "MinIO not configured")
    def test_backup(self):
        self.post(
            "storage",
            {
                "enabled": True,
                "endpoint": os.environ["TEST_S3_URL"],
                "bucket": os.environ["TEST_S3_BUCKET"],
                "access": os.environ["TEST_S3_ACCESS"],
                "secret": os.environ["TEST_S3_SECRET"],
                "extensions": "tiff",
            },
            method="PUT",
        )
        self.assertFalse(self.c.get("/api/backup").json["backup_store"])
        self.post("backup", {"enabled": True}, method="PUT")
        self.assertTrue(self.post("backup", {})["last_backup"])
        with self.app.app_context():
            store = target()
            client = connection(store)
            bucket = store["bucket"]
            key = list(client.list_objects(bucket, prefix="printcrm/backups/", recursive=True))[
                -1
            ].object_name
            client.fget_object(bucket, key, str(self.root / "backup.enc"))
            decrypt(self.root / "backup.enc", self.root / "test.db")
            conn = sqlite3.connect(self.root / "test.db")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0], 0)
            self.assertEqual(conn.execute("SELECT title FROM jobs").fetchone()[0], JOB["title"])
            conn.close()
            client.remove_object(bucket, key)
