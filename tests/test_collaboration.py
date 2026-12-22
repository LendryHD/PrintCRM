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
from printcrm.db import SCHEMA, SCHEMA_2, db, initialize, one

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
        data = self.workbook("projects", [1, 2, 2])[2]
        self.assertEqual(len(data), 2)
        self.assertEqual({r["C"] for r in data}, {"Музыка", "Маски"})
        self.assertEqual(data[0]["D"], "=1+2")
        self.assertEqual([data[0][key] for key in "JKL"], ["4026", "510", "2.05326"])
        self.assertEqual(data[0]["N"], "Администратор")
        self.assertEqual(data[0]["P"], "Здание")
        self.assertEqual(self.workbook("projects", [1], subtree=False)[2], [])
        self.assertEqual(self.workbook("projects", [2], subtree=False)[2][0]["A"], "Печать / Школа")

    def workbook(self, kind, ids, client=None, subtree=True):
        response = (client or self.c).post(
            "/api/" + kind + "/export", json={"ids": ids, "subtree": subtree}, headers=HEADERS
        )
        self.assertEqual(response.status_code, 200)
        with ZipFile(BytesIO(response.data)) as archive:
            self.assertFalse(any("media" in n or "externalLinks" in n for n in archive.namelist()))
            strings = ["".join(s.itertext()) for s in ET.fromstring(archive.read("xl/sharedStrings.xml"))]
            result = []
            for idx in range(1, 4):
                xml = ET.fromstring(archive.read(f"xl/worksheets/sheet{idx}.xml"))
                self.assertFalse(xml.findall(".//{*}f"))
                data = []
                for row in xml.findall(".//{*}row"):
                    if int(row.get("r")) < 5:
                        continue
                    fields = {}
                    for cell in row.findall("{*}c"):
                        value = cell.findtext("{*}v")
                        key = cell.get("r").rstrip("0123456789")
                        fields[key] = strings[int(value)] if cell.get("t") == "s" else value
                    data.append(fields)
                result.append(data)
            return result

    def test_selected_sites_jobs_and_common_journal(self):
        common = self.print_at(None, "Иллюстрация")
        empty = self.post("sites", {"name": "Пустой объект"})["id"]
        second = self.post(
            "jobs",
            {
                **{k: v for k, v in JOB.items() if k != "new_site"},
                "site_id": 1,
                "title": "Панно",
                "printed": "2026-12-22",
            },
        )["id"]
        projects, sites, jobs = self.workbook("jobs", [second, second, common])
        self.assertEqual({row["C"] for row in jobs}, {"Иллюстрация", "Панно"})
        self.assertEqual({row["B"] for row in projects}, {"Печать / Школа", "Общий журнал"})
        self.assertEqual([row["E"] for row in sites], ["1", "1"])
        self.assertTrue(all(row["J"] == "2.05326" for row in projects))
        projects, sites, jobs = self.workbook("sites", [1, empty])
        self.assertEqual({row["C"] for row in jobs}, {"Музыка", "Панно"})
        self.assertEqual({row["E"] for row in sites}, {"2", "0"})
        self.assertEqual({row["J"] for row in projects}, {"4.10652", "0"})
        self.assertEqual(self.workbook("sites", [empty])[2], [])
        self.assertEqual(self.workbook("jobs", [common], self.other)[2][0]["A"], "Общий журнал")

    def test_export_checks_current_access_to_every_row(self):
        self.post("projects/2/members", {"login": "nik", "role": "viewer"})
        self.post("invitations/2", {"accept": True}, client=self.other)
        for kind in ("jobs", "sites"):
            self.post(kind + "/export", {"ids": [1]}, 401, client=self.guest)
            self.post(kind + "/export", {"ids": [1, 2]}, 403, client=self.other)
            self.post(kind + "/export", {"ids": [99999]}, 403)
            for invalid in [[], [False], [0], [1.5], [2**63]]:
                self.post(kind + "/export", {"ids": invalid}, 400)
            projects, _, jobs = self.workbook(kind, [1], self.other)
            self.assertEqual(projects[0]["B"], "Школа")
            self.assertEqual([row["C"] for row in jobs], ["Музыка"])
        self.post(f"projects/2/members/{self.peer}", {}, method="DELETE")
        for kind in ("jobs", "sites"):
            self.post(kind + "/export", {"ids": [1]}, 403, client=self.other)

    def test_admin_controls_reports_and_short_preset(self):
        config = self.c.get("/api/excel").json
        self.assertEqual(self.guest.get("/api/excel").status_code, 401)
        change = {"version": config["version"], "layout": config["short"]}
        self.post("excel", change, 403, "PUT", self.other)
        # An admin can customize just one download before committing a team default.
        with (
            self.c.post("/api/projects/export", json={"ids": [1], "layout": config["short"]},
                        headers=HEADERS) as response,
            ZipFile(BytesIO(response.data)) as archive,
        ):
            self.assertNotIn("xl/worksheets/sheet2.xml", archive.namelist())
            xml = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            self.assertEqual(len(xml.findall(".//{*}row")[0].findall("{*}c")), 6)
            self.assertFalse(xml.findall(".//{*}f"))
            strings = archive.read("xl/sharedStrings.xml").decode()
            self.assertNotIn("ул. Мира", strings)
            self.assertNotIn("Администратор", strings)
            self.assertIn("Музыка", strings)
        self.assertEqual(self.c.get("/api/excel").json, config)
        change["layout"] = {"summary": True, "sheets": {"jobs": ["title"]}}
        self.post("excel", change, method="PUT")
        self.post("excel", change, 409, "PUT")
        with self.app.app_context():
            initialize()
        self.assertEqual(self.other.get("/api/excel").json["layout"], change["layout"])
        self.post("projects/1/members", {"login": "nik", "role": "viewer"})
        self.post("invitations/1", {"accept": True}, client=self.other)
        for kind in ("projects", "sites", "jobs"):
            self.post(kind + "/export", {"ids": [1], "layout": config["full"]}, 403, client=self.other)
            with (
                self.other.post("/api/" + kind + "/export", json={"ids": [1]}, headers=HEADERS) as r,
                ZipFile(BytesIO(r.data)) as archive,
            ):
                self.assertNotIn("xl/worksheets/sheet2.xml", archive.namelist())
                xml = ET.fromstring(archive.read("xl/worksheets/sheet1.xml"))
                self.assertTrue(all(len(row.findall("{*}c")) <= 1 for row in xml.findall(".//{*}row")))
                self.assertNotIn("=1+2", archive.read("xl/sharedStrings.xml").decode())

    def test_invalid_export_layout_rejected(self):
        config = self.c.get("/api/excel").json
        for bad in [
            {},
            {"jobs": []},
            {"jobs": [None]},
            {"jobs": ["title", "title"]},
            {"users": ["name"]},
            {"jobs": ["object_key"]},
            {"sites": "name"},
        ]:
            layout = {"sheets": bad, "summary": False}
            self.post("excel", {"layout": layout, "version": config["version"]}, 400, "PUT")
            self.post("projects/export", {"layout": layout, "ids": [1]}, 400)
        self.assertEqual(self.c.get("/api/excel").json, config)

    def test_architectural_plan_persists_and_is_readable_via_link(self):
        shapes = [
            {"kind": kind, "p": [[30, 30], [100, 160]]}
            for kind in ("door", "window", "stairs", "opening", "column", "arrow")
        ]
        shapes[0]["flip"] = True
        job = self.c.get("/api/jobs/1").json
        plan = job["plan"] + shapes
        self.post(
            "jobs/1",
            {**job, "manual": False, "printed": "", "plan": plan},
            method="PUT",
        )
        self.assertEqual(self.c.get("/api/jobs/1").json["plan"], plan)
        link = self.link("projects", self.school)
        self.assertEqual(self.guest.get(link + "/jobs/1").json["plan"], plan)
        for bad in [
            {"kind": "door", "p": [[1, 1], [41, 1]], "flip": "yes"},
            {"kind": "window", "p": [[1, 1]]},
            {"kind": "column", "p": [[5, 5], [5, 10]]},
            {"kind": "stairs", "p": [[0, 0], [0, 0]]},
            {"kind": "arrow", "p": [[0, 0], [801, 100]]},
        ]:
            self.post("jobs", {**JOB, "plan": [bad]}, 400)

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
    def test_upgrade_v2_preserves_projects_storage_and_plan(self):
        with tempfile.TemporaryDirectory() as root:
            data = Path(root)
            (data / "master.key").write_bytes(Fernet.generate_key())
            app = create_app({"TESTING": True, "DATA": data})
            with app.app_context():
                db().executescript(SCHEMA + SCHEMA_2)
                admin_password()
                db().execute("UPDATE settings SET extensions='pdf,tif'")
                db().execute("""INSERT INTO projects(owner,name,description,created,updated)
                  VALUES(1,'Печать','',1,1)""")
                db().execute("INSERT INTO sites(name,address,description,project_id) VALUES('Школа','','',1)")
                plan = '[{"kind":"wall","p":[[10,20],[60,20]]}]'
                db().execute("""INSERT INTO jobs(site_id,title,description,location,planned,width_mm,height_mm,
                  area,manual,plan,author,updated) VALUES(1,'Музыка','','','2026-12-01',1000,2000,2,0,?,1,1)""",
                  (plan,))
                initialize()
                self.assertEqual(one("PRAGMA user_version")[0], 4)
                self.assertEqual(one("SELECT extensions FROM settings")[0], "pdf,tif")
                self.assertIsNone(one("SELECT excel_layout FROM settings")[0])
                self.assertEqual(one("SELECT project_id FROM sites")[0], 1)
                self.assertEqual(one("SELECT plan FROM jobs")[0], plan)
                self.assertIsNone(one("PRAGMA foreign_key_check"))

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
                self.assertEqual(one("PRAGMA user_version")[0], 4)
                self.assertIsNone(one("SELECT project_id FROM sites")[0])
                self.assertEqual(one("SELECT object_key FROM files WHERE id=23")[0], "printcrm/print")
                self.assertIsNone(one("PRAGMA foreign_key_check"))
                self.assertEqual(one("PRAGMA integrity_check")[0], "ok")
                self.assertEqual((data / "files/print").read_bytes(), b"old")
