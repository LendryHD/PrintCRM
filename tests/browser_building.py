"""Optional browser test. Run with PYTHONPATH=. python tests/browser_building.py and Playwright Chromium."""

import os
import unittest
from math import cos, sin
from threading import Thread

from playwright.sync_api import sync_playwright
from test_app import PASSWORD, AppCase
from werkzeug.serving import make_server


class BuildingBrowser(AppCase):
    def test_move_marker_and_open_card(self):
        job = self.job()
        wall = {"kind": "wall", "p": [[470, 80], [470, 260]], "length": 4300, "height": 2900}
        self.post("sites/1/floors", {"level": 1, "name": "Первый этаж", "plan": [wall]})
        server = make_server("127.0.0.1", 0, self.app, threaded=True)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(f"http://127.0.0.1:{server.server_port}")
            page.fill("[name=login]", "admin")
            page.fill("[name=password]", PASSWORD)
            page.click("#login button")
            page.click("aside [data-page=sites]")
            page.click("#building1")
            page.fill("#findPrint", job["title"])
            page.click("[data-locate]")
            page.click("#placeMark")
            page.select_option("#wallSelect", "0")
            page.wait_for_function("() => document.querySelector('#scene').width>300")
            box = page.locator("#scene").bounding_box()
            x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
            with page.expect_response(lambda r: r.url.endswith("/api/jobs/1/pin") and r.status == 200):
                page.mouse.click(x, y)
            page.wait_for_selector("#wallSelect", state="detached")
            self.assertEqual(
                self.c.get("/api/sites/1/floors").json[0]["pins"],
                [{"job_id": job["id"], "x": 470, "y": 240, "wall": 0}],
            )
            page.click("#orbit")
            page.wait_for_function("() => document.querySelector('#orbit').classList.contains('primary')")
            page.evaluate(
                "()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve())))"
            )
            # With one floor, the camera centers the screen at 35 units above the origin.
            scale = min(
                (box["width"] - 42) / (800 * cos(0.48) + 480 * sin(0.48)),
                (box["height"] - 54) / (sin(0.72) * (800 * sin(0.48) + 480 * cos(0.48)) + 92 * cos(0.72)),
            )
            page.mouse.click(
                x + 70 * cos(0.48) * scale,
                y + (35 * cos(0.72) - 70 * sin(0.48) * sin(0.72)) * scale - max(18, 38 * scale),
            )
            page.wait_for_selector("#jobTools")
            self.assertIn(job["title"], page.locator("#modal header").inner_text())
            self.assertFalse(errors)
            browser.close()


if __name__ == "__main__":
    unittest.main()
