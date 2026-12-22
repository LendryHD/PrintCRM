import base64
import hashlib
import io
import json
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import pyotp
from PIL import Image
from test_app import HEADERS, PASSWORD, AppCase

from printcrm.db import cipher, db, one

CLIENT = "1234567890abcdef1234567890abcdef"


class Identity(AppCase):
    def config(self, enabled=True, **changes):
        version = self.c.get("/api/admin/yandex").json["version"]
        return self.post(
            "admin/yandex",
            dict(
                {"version": version, "client_id": CLIENT, "origin": "http://localhost", "enabled": enabled},
                **changes,
            ),
            method="PUT",
        )

    def start(self, client, link=False, password=PASSWORD):
        result = self.post(
            "yandex/link" if link else "yandex/start", {"password": password} if link else {}, client=client
        )
        url = urlsplit(result["url"])
        self.assertEqual(url.hostname, "oauth.yandex.ru")
        fields = parse_qs(url.query)
        self.assertEqual(fields["code_challenge_method"], ["S256"])
        self.assertEqual(fields["redirect_uri"], ["http://localhost/auth/yandex/callback"])
        self.assertNotIn("code_verifier", fields)
        return fields

    def complete(self, client, flow, uid="12345", app=CLIENT):
        def fake(method, url, **kwargs):
            if method == "POST":
                params = parse_qs(kwargs["body"].decode())
                challenge = hashlib.sha256(params["code_verifier"][0].encode()).digest()
                self.assertEqual(
                    flow["code_challenge"], [base64.urlsafe_b64encode(challenge).decode().rstrip("=")]
                )
                self.assertEqual(params["code"], ["code"])
                self.assertEqual(url, "https://oauth.yandex.ru/token")
                return {"access_token": "test-only"}
            self.assertEqual(url, "https://login.yandex.ru/info?format=json")
            self.assertEqual(kwargs["headers"]["Authorization"], "OAuth test-only")
            return {"id": uid, "client_id": app, "login": "admin"}

        with patch("printcrm.yandex.request_json", side_effect=fake):
            r = client.get("/auth/yandex/callback", query_string={"code": "code", "state": flow["state"][0]})
        self.assertEqual(r.status_code, 303)
        return r.location

    def test_brand(self):
        img = io.BytesIO()
        Image.new("RGBA", (110, 240), "blue").save(img, "PNG")
        img.seek(0)
        data = {"name": "Печать <Корпус> & Co", "version": "1", "logo": (img, "logo.png")}
        r = self.c.put("/api/admin/branding", data=data, headers=HEADERS)
        self.assertEqual(r.status_code, 200)
        guest = self.app.test_client()
        self.assertIn("Печать &lt;Корпус&gt; &amp; Co", guest.get("/").get_data(as_text=True))
        self.assertEqual(json.loads(guest.get("/manifest.webmanifest").data)["name"], data["name"])
        self.assertEqual(guest.get("/logo.png").mimetype, "image/png")
        self.assertEqual(Image.open(io.BytesIO(guest.get("/icon/192.png").data)).size, (192, 192))
        self.assertEqual(self.c.get("/api/documents/settings").json, {})
        self.assertEqual(
            self.c.put(
                "/api/admin/branding",
                data={"version": "2", "name": "X", "logo": (io.BytesIO(b"<svg/>"), "file.png")},
                headers=HEADERS,
            ).status_code,
            400,
        )
        self.assertEqual(
            self.c.put(
                "/api/admin/branding", data={"version": "1", "name": "X"}, headers=HEADERS
            ).status_code,
            409,
        )
        self.assertFalse(
            self.c.put(
                "/api/admin/branding",
                data={"version": "2", "name": "PrintCRM", "remove": "1"},
                headers=HEADERS,
            ).json["custom"]
        )

    def test_link_login_and_disable(self):
        guest = self.app.test_client()
        self.post("yandex/start", {}, 403, client=guest)
        self.config()
        self.assertEqual(self.complete(guest, self.start(guest)), "/?yandex=unknown")
        self.assertEqual(guest.get("/api/me").status_code, 401)
        self.post("yandex/link", {"password": "wrong"}, 400)
        flow = self.start(self.c, True)
        self.assertEqual(self.complete(guest, flow), "/?yandex=expired")
        self.assertEqual(self.complete(self.c, flow), "/?yandex=linked")
        self.assertEqual(self.complete(self.c, flow), "/?yandex=expired")
        self.assertTrue(self.c.get("/api/me").json["yandex_linked"])
        self.assertEqual(self.complete(guest, self.start(guest), app="wrong"), "/?yandex=failed")
        self.assertEqual(self.complete(guest, self.start(guest)), "/")
        self.assertEqual(guest.get("/api/me").json["login"], "admin")
        self.assertNotIn("yandex_id", guest.get("/api/me").json)
        pending = self.start(guest)
        self.config(False)
        self.assertEqual(self.complete(guest, pending), "/?yandex=expired")
        self.assertEqual(guest.get("/api/me").status_code, 401)
        self.assertEqual(self.c.get("/api/me").status_code, 200)
        self.post("yandex/link", {"password": PASSWORD}, method="DELETE")
        self.assertFalse(self.c.get("/api/me").json["yandex_linked"])

    def test_state_and_expiry(self):
        self.config()
        guest = self.app.test_client()
        self.assertEqual(guest.post("/api/yandex/start", json={}).status_code, 403)
        flow = self.start(guest)
        self.assertEqual(self.complete(guest, {"state": ["wrong"]}), "/?yandex=expired")
        with self.app.app_context():
            db().execute("UPDATE yandex_flows SET expires=0")
        self.assertEqual(self.complete(guest, flow), "/?yandex=expired")
        self.assertEqual(guest.get("/api/board").status_code, 401)

    def test_yandex_keeps_totp(self):
        self.config()
        self.complete(self.c, self.start(self.c, True))
        secret = pyotp.random_base32()
        with self.app.app_context():
            db().execute(
                "UPDATE users SET secret=? WHERE login='admin'", (cipher().encrypt(secret.encode()),)
            )
        guest = self.app.test_client()
        self.assertEqual(self.complete(guest, self.start(guest)), "/?yandex=totp")
        self.assertEqual(guest.get("/api/board").status_code, 401)
        self.post("yandex/finish", {"code": "x"}, 400, client=guest)
        self.post("yandex/finish", {"code": pyotp.TOTP(secret).now()}, client=guest)
        self.assertEqual(guest.get("/api/board").status_code, 200)
        self.post("yandex/finish", {"code": pyotp.TOTP(secret).now()}, 400, client=guest)

    def test_permissions_and_revoked_sessions(self):
        for origin in ("http://10.10.99.17:8787", "https://print.site/other", "https://test@print.site"):
            self.post(
                "admin/yandex",
                {"version": 1, "enabled": True, "client_id": CLIENT, "origin": origin},
                400,
                "PUT",
            )
        self.config()
        self.post("users", {"name": "Иван", "login": "ivan", "role": "viewer", "password": PASSWORD})
        other = self.app.test_client()
        self.post("login", {"login": "ivan", "password": PASSWORD}, client=other)
        self.post("yandex/link", {"password": PASSWORD}, 403, client=other)
        new = PASSWORD + "2"
        self.post("password", {"password": PASSWORD, "new": new}, client=other)
        for endpoint in ("admin/branding", "admin/yandex"):
            self.assertEqual(other.get("/api/" + endpoint).status_code, 403)
            self.post(endpoint, {}, 403, "PUT", other)
        self.assertEqual(self.complete(self.c, self.start(self.c, True)), "/?yandex=linked")
        self.assertEqual(self.complete(other, self.start(other, True, new)), "/?yandex=taken")
        pending = self.start(other, True, new)
        self.post("logout", {}, client=other)
        self.assertEqual(self.complete(other, pending, uid="888"), "/?yandex=expired")
        with self.app.app_context():
            self.assertIsNone(one("SELECT yandex_id FROM users WHERE login='ivan'")[0])
            self.assertEqual(one("SELECT COUNT(*) FROM users")[0], 2)
