import os
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from cryptography.fernet import Fernet
from test_app import HEADERS, JOB, PASSWORD, AppCase

from printcrm import create_app
from printcrm.auth import admin_password
from printcrm.db import SCHEMA, db, initialize, one

VIDEO = b"\x00\x00\x00\x18ftypisom" + bytes(range(256)) * 4


class Collaboration(AppCase):
    def setUp(self):
        super().setUp()
        self.guest = self.app.test_client()
        self.other = self.app.test_client()
        self.peer = self.post(
            "users", {"name": "Николай", "login": "nik", "role": "manager", "password": PASSWORD}
        )["id"]
        self.post("login", {"login": "nik", "password": PASSWORD}, client=self.other)
        self.post("password", {"password": PASSWORD, "new": PASSWORD + "1"}, client=self.other)
        self.root_id = self.project("Печать")
        self.school = self.project("Школа", self.root_id)
        self.center = self.project("Молодёжный центр", self.root_id)
        self.jid = self.print_at(self.school, "Музыка")
        self.other_job = self.print_at(self.center, "Маски")
        self.fid = self.upload(self.jid, "макет.tif", b"private")["id"]
        self.secret = self.upload(self.other_job, "другой.tif", b"separate")["id"]

    def project(self, name, parent=None):
        return self.post("projects", {"name": name, "parent_id": parent})["id"]

    def print_at(self, pid, title):
        return self.post(
            "jobs",
            {
                **JOB,
                "title": title,
                "description": "=1+2",
                "new_site": {**JOB["new_site"], "description": "Здание", "project_id": pid},
            },
        )["id"]

    def link(self, kind, pid, **options):
        share = self.post(f"{kind}/{pid}/share", options, method="PUT")
        return "/s/" + share["token"]

    def stage(self, data=VIDEO, name="sample.mp4"):
        r = self.c.put("/api/posts/uploads", data=data, query_string={"name": name}, headers=HEADERS)
        self.assertEqual(r.status_code, 200)
        return r.json

    def test_invite_rights_revocation(self):
        self.assertEqual(self.other.get("/api/board").json, {"jobs": [], "sites": []})
        self.assertEqual(self.other.get(f"/api/jobs/{self.jid}").status_code, 404)
        self.assertEqual(self.other.get(f"/api/files/{self.fid}").status_code, 404)
        self.post("projects", {"name": "Новое", "parent_id": self.school}, 404, client=self.other)
        self.post("projects/export", {"ids": [self.school]}, 403, client=self.other)
        self.post("projects/1/members", {"login": "nik", "role": "viewer"})
        self.assertEqual(len(self.other.get("/api/projects").json["invites"]), 1)
        self.assertFalse(self.other.get("/api/board").json["jobs"])
        self.post("invitations/1", {"accept": True}, client=self.other)
        self.assertEqual(len(self.other.get("/api/board").json["jobs"]), 2)
        self.post("projects/2/share", {}, 403, "PUT", self.other)
        self.post("jobs/1", {"version": 1}, 403, "DELETE", self.other)
        self.post("files/1", {}, 403, "DELETE", self.other)
        self.assertEqual(
            self.other.put("/api/jobs/1/files?name=x", data=b"x", headers=HEADERS).status_code, 403
        )
        self.post("projects/2/members", {"login": "nik", "role": "editor"})
        self.post("invitations/2", {"accept": True}, client=self.other)
        self.post("sites", {"name": "Объект", "project_id": self.school}, client=self.other)
        self.post("sites", {"name": "Объект", "project_id": self.center}, 403, client=self.other)
        # Editors cannot change who sees existing data by transferring it.
        self.post("sites/1", {"name": "Школа", "version": 1, "project_id": None}, 403, "PUT", self.other)
        self.post(f"projects/1/members/{self.peer}", {}, method="DELETE")
        projects = self.other.get("/api/projects").json["projects"]
        self.assertEqual([(p["name"], p["parent_id"]) for p in projects], [("Школа", None)])
        self.assertEqual(self.other.get(f"/api/files/{self.secret}").status_code, 404)
        self.post(f"projects/2/members/{self.peer}", {}, method="DELETE")
        self.assertEqual(self.other.get(f"/api/files/{self.fid}").status_code, 404)

    def test_public_scopes(self):
        link = self.link("projects", self.school)
        with self.guest.get(link) as landing:
            self.assertEqual(landing.status_code, 200)
        data = self.guest.get(link + "/data").json
        self.assertEqual([j["title"] for j in data["jobs"]], ["Музыка"])
        self.assertIsNone(data["projects"][0]["parent_id"])
        self.assertEqual(self.guest.get(link + "/jobs/1").json["files"], [])
        self.assertEqual(self.guest.get(link + "/files/1").status_code, 404)
        self.assertEqual(self.guest.get("/api/board").status_code, 401)
        self.assertEqual(self.guest.delete(link + "/jobs/1").status_code, 405)
        self.assertEqual(self.link("projects", self.school, attachments=True), link)
        with self.guest.get(link + "/files/1") as file:
            self.assertEqual(file.data, b"private")
        # A visitor's own session never expands the scope of a public link.
        for client in (self.guest, self.c):
            for path in ("/jobs/2", "/files/2"):
                self.assertEqual(client.get(link + path).status_code, 404)
        root = self.link("projects", self.root_id)
        self.assertEqual(self.guest.get(root + "/data").json["jobs"], [])
        self.link("projects", self.root_id, subtree=True)
        self.assertEqual(len(self.guest.get(root + "/data").json["jobs"]), 2)
        new = self.link("projects", self.school, rotate=True, attachments=True)
        self.assertNotEqual(link, new)
        self.assertEqual(self.guest.get(link + "/files/1").status_code, 404)
        self.post("projects/2/share", {}, method="DELETE")
        self.assertEqual(self.guest.get(new + "/data").status_code, 404)
        self.assertEqual(self.guest.get(root + "/jobs/1").status_code, 200)

    def test_move_branch_and_invitations(self):
        nested = self.project("Третий этаж", self.school)
        self.post("projects/1", {"name": "Печать", "version": 1, "parent_id": nested}, 400, "PUT")
        self.post("projects/1", {"version": 1}, 409, "DELETE")
        self.post("projects/1/members", {"login": "nik", "role": "editor"})
        self.post("invitations/1", {"accept": False}, client=self.other)
        self.assertEqual(self.other.get("/api/projects").json["invites"], [])
        root = self.link("projects", self.root_id, subtree=True, attachments=True)
        self.post("projects/2", {"name": "Школа", "version": 1, "parent_id": None}, method="PUT")
        self.assertEqual(self.guest.get(root + "/files/1").status_code, 404)
        self.post("projects/2", {"name": "Конфликт", "version": 1}, 409, "PUT")

    def test_xlsx_no_duplicates_or_active_content(self):
        def workbook(ids, subtree):
            with self.c.post(
                "/api/projects/export", json={"ids": ids, "subtree": subtree}, headers=HEADERS
            ) as r:
                self.assertEqual(r.status_code, 200)
                with ZipFile(BytesIO(r.data)) as archive:
                    self.assertFalse(any("media" in n or "externalLinks" in n for n in archive.namelist()))
                    strings = ET.fromstring(archive.read("xl/sharedStrings.xml"))
                    titles = ["".join(node.itertext()) for node in strings]
                    xml = ET.fromstring(archive.read("xl/worksheets/sheet3.xml"))
                    self.assertFalse(xml.findall(".//{*}f"))
                    result = []
                    for row in xml.findall(".//{*}row"):
                        if int(row.get("r")) < 5:
                            continue
                        cells = []
                        for cell in row.findall("{*}c"):
                            value = cell.findtext("{*}v")
                            cells.append(titles[int(value)] if cell.get("t") == "s" else value)
                        result.append(cells)
                    return result

        data = workbook([1, 2, 2], True)
        self.assertEqual(len(data), 2)
        self.assertEqual({r[2] for r in data}, {"Музыка", "Маски"})
        self.assertEqual(data[0][3], "=1+2")
        self.assertEqual(data[0][9:12], ["4026", "510", "2.05326"])
        self.assertEqual(data[0][13], "Администратор")
        self.assertEqual(data[0][15], "Здание")
        self.assertEqual(workbook([1], False), [])
        self.assertEqual(workbook([2], False)[0][0], "Печать / Школа")

    def test_post_privacy_order_and_video(self):
        video = self.stage()
        self.assertEqual(video["mime"], "video/mp4")
        fid = video["id"]
        self.assertEqual(self.other.get(f"/api/files/{fid}").status_code, 404)
        post = {
            "title": "Белая подложка",
            "kind": "manual",
            "blocks": [
                {"type": "heading", "text": "Шаг 1"},
                {"type": "text", "text": "<i>Текст</i>"},
                {"type": "video", "url": "https://youtu.be/abcd1234_EF?t=45"},
                {"type": "file", "file_id": fid},
                {"type": "video", "url": "https://rutube.ru/video/" + "f" * 32 + "/"},
                {"type": "text", "text": "Проверка"},
            ],
        }
        self.post("posts/preview", post, 404, client=self.other)
        self.post("posts/preview", post)
        self.assertEqual(self.c.get("/api/posts").json, [])
        self.post("posts", post, 404, client=self.other)
        self.post("posts", post)
        self.assertEqual(self.other.get("/api/posts").json, [])
        self.assertEqual(self.other.get("/api/posts/1").status_code, 404)
        self.post("posts/1/share", {}, 404, "PUT", self.other)
        link = self.link("posts", 1)
        data = self.guest.get(link + "/data").json["post"]
        self.assertEqual(data["author"], "Администратор")
        self.assertEqual([b["type"] for b in data["blocks"]], [b["type"] for b in post["blocks"]])
        self.assertEqual(data["blocks"][2]["url"], "https://www.youtube-nocookie.com/embed/abcd1234_EF")
        self.assertTrue(data["blocks"][4]["url"].startswith("https://rutube.ru/play/embed/"))
        self.assertEqual(self.guest.get(link + "/files/1").status_code, 404)
        self.assertEqual(self.guest.get(link + "/jobs/1").status_code, 404)
        self.assertEqual(
            self.guest.get(
                self.link("projects", 1, subtree=True, attachments=True) + f"/files/{fid}"
            ).status_code,
            404,
        )
        with self.guest.get(link + f"/files/{fid}?preview=1", headers={"Range": "bytes=10-33"}) as response:
            self.assertEqual(response.status_code, 206)
            self.assertEqual(response.data, VIDEO[10:34])
        self.post("posts/1", {**post, "team": True, "version": 1}, method="PUT")
        self.assertEqual(self.other.get("/api/posts/1").status_code, 200)
        self.post("posts/1", {"version": 2}, 404, "DELETE", self.other)
        self.post("posts/1", {**post, "version": 1}, 409, "PUT")
        self.post("posts/1", {"version": 2}, method="DELETE")
        self.assertEqual(self.guest.get(link + "/data").status_code, 404)
        self.assertEqual(self.c.get(f"/api/files/{fid}").status_code, 404)

    def test_post_validation_and_staged_files(self):
        entry = {"title": "Запись", "kind": "note"}
        for block in [
            {"type": "html", "text": "bad"},
            {"type": "video", "url": "https://youtube.com.example.org/watch?v=abcd1234_EF"},
            {"type": "video", "url": "javascript:alert(1)"},
        ]:
            self.post("posts", {**entry, "blocks": [block]}, 400)
        item = self.stage(b"file", "file.pdf")
        block = {"type": "file", "file_id": item["id"]}
        self.post("posts", {**entry, "blocks": [block]})
        self.post("posts", {**entry, "blocks": [block]}, 404)
        self.post("posts", {**entry, "blocks": [{"type": "file", "file_id": 1}]}, 404)
        self.post(
            "posts/1",
            {**entry, "version": 1, "blocks": [{"type": "text", "text": "Без файла"}]},
            method="PUT",
        )
        self.assertEqual(self.c.get("/api/files/" + str(item["id"])).status_code, 404)

    @unittest.skipUnless(os.getenv("TEST_S3_URL"), "S3 test server required")
    def test_s3_post_range(self):
        self.post(
            "storage",
            {
                "enabled": True,
                "endpoint": os.environ["TEST_S3_URL"],
                "bucket": os.environ["TEST_S3_BUCKET"],
                "access": os.environ["TEST_S3_ACCESS"],
                "secret": os.environ["TEST_S3_SECRET"],
                "extensions": "mp4",
            },
            method="PUT",
        )
        item = self.stage()
        self.assertTrue(item["cloud"])
        self.post(
            "posts",
            {"title": "Видео", "kind": "manual", "blocks": [{"type": "file", "file_id": item["id"]}]},
        )
        url = self.link("posts", 1) + "/files/" + str(item["id"]) + "?preview=1"
        for span, start, end in (
            ("100-331", 100, 332),
            ("1000-", 1000, len(VIDEO)),
            ("-10", len(VIDEO) - 10, len(VIDEO)),
        ):
            with self.guest.get(url, headers={"Range": "bytes=" + span}) as response:
                self.assertEqual(response.status_code, 206)
                self.assertEqual(response.headers["Content-Range"], f"bytes {start}-{end - 1}/{len(VIDEO)}")
                self.assertEqual(response.data, VIDEO[start:end])
        self.assertEqual(self.guest.get(url, headers={"Range": "bytes=23000-"}).status_code, 416)
        self.post("posts/1", {"version": 1}, method="DELETE")


class Migration(unittest.TestCase):
    def test_upgrade_v1_with_files(self):
        with tempfile.TemporaryDirectory() as root:
            data = Path(root)
            (data / "master.key").write_bytes(Fernet.generate_key())
            (data / "files").mkdir()
            (data / "files/print").write_bytes(b"old")
            app = create_app({"TESTING": True, "DATA": data})
            with app.app_context():
                db().executescript(SCHEMA)
                admin_password()
                db().execute("INSERT INTO sites(name,address,description) VALUES('Школа','','')")
                db().execute("""INSERT INTO jobs(site_id,title,description,location,planned,width_mm,height_mm,area,manual,plan,author,updated)
                  VALUES(1,'Музыка','','','2026-12-01',1000,2000,2,0,'[]',1,1)""")
                db().execute(
                    "INSERT INTO files(id,job_id,name,object_key,size) VALUES(23,1,'file.tif','printcrm/print',3)"
                )
                initialize()
                initialize()
                self.assertEqual(one("PRAGMA user_version")[0], 2)
                self.assertIsNone(one("SELECT project_id FROM sites")[0])
                self.assertEqual(one("SELECT object_key FROM files WHERE id=23")[0], "printcrm/print")
                self.assertIsNone(one("PRAGMA foreign_key_check"))
                self.assertEqual(one("PRAGMA integrity_check")[0], "ok")
                self.assertEqual((data / "files/print").read_bytes(), b"old")
