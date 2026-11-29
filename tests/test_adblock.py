"""Ad blocker: filter engine rules, speed, and a real request interceptor smoke test."""

from __future__ import annotations

import http.server
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.web import adblock


class EngineTests(unittest.TestCase):
    def test_rules(self):
        e = adblock.build_engine(
            "||ads.example.com^$script,third-party\n@@||good.doubleclick.net^\n||doubleclick.net^\n/track.gif$image\n"
            "||only.com^$domain=news.com\n##.ad-banner\n! comment\n"
        )
        b = e.should_block
        self.assertTrue(b("https://ads.example.com/a.js", "https://site.com/", "script"))
        self.assertFalse(b("https://ads.example.com/a.png", "https://site.com/", "image"))
        self.assertFalse(b("https://ads.example.com/a.js", "https://example.com/", "script"))  # first party
        self.assertTrue(b("https://x.doubleclick.net/p", "https://site.com/", "xhr"))
        self.assertFalse(b("https://good.doubleclick.net/p", "https://site.com/", "xhr"))
        self.assertTrue(b("https://cdn.s.com/track.gif", "https://site.com/", "image"))
        self.assertFalse(b("https://cdn.s.com/track.gif", "https://site.com/", "script"))
        self.assertTrue(b("https://only.com/x", "https://news.com/", "script"))
        self.assertFalse(b("https://only.com/x", "https://other.com/", "script"))
        self.assertIn(".ad-banner", e.hiding_css())

    def test_big_list_is_fast(self):
        big = "\n".join(f"||ad{i}.tracker{i}.com^" for i in range(60000))
        t = time.time()
        e = adblock.build_engine(big)
        self.assertLess(time.time() - t, 5)
        self.assertTrue(e.should_block("https://ad5.tracker5.com/x.js", "https://a.com/", "script"))


class _H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/page":
            body = b"<html><body><img id=a src='http://localhost:%d/ad.gif'><img id=b src='/ok.gif'><div class='ad-banner'>x</div></body></html>" % self.server.server_port
            ctype = "text/html"
        else:
            body = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
            ctype = "image/gif"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class InterceptorSmoke(unittest.TestCase):
    def test_blocks_third_party_request_and_hides_element(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        from nookfm.core.application import NookCoreApp
        from nookfm.web.blocker import get_adblocker

        app = QApplication.instance() or QApplication([])
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_port
        base = Path(tempfile.mkdtemp())
        core = NookCoreApp(base_dir_override=base)
        blocker = get_adblocker(core)
        blocker.engine = adblock.build_engine("||localhost^$third-party\n##.ad-banner\n")
        profile = QWebEngineProfile("adtest")
        blocker.attach(profile)
        page = QWebEnginePage(profile)
        done = []
        page.loadFinished.connect(lambda ok: done.append(ok))
        page.load(QUrl(f"http://127.0.0.1:{port}/page"))
        end = time.time() + 20
        while not done and time.time() < end:
            app.processEvents()
            time.sleep(0.01)
        self.assertTrue(done and done[0])
        res = []
        js = "JSON.stringify([document.getElementById('a').complete && document.getElementById('a').naturalWidth, document.getElementById('b').naturalWidth, getComputedStyle(document.querySelector('.ad-banner')).display])"
        end = time.time() + 5
        while not (res and res[0]) and time.time() < end:
            res.clear()
            page.runJavaScript(js, lambda r: res.append(r))
            t2 = time.time() + 0.6
            while time.time() < t2 and not res:
                app.processEvents()
                time.sleep(0.01)
        srv.shutdown()
        self.assertTrue(res, "no script result")
        import json
        res = [json.loads(res[0])]
        self.assertEqual(res[0][0], 0)  # blocked image has no size
        self.assertEqual(res[0][1], 1)  # first-party image loads
        self.assertEqual(res[0][2], "none")  # cosmetic rule applied
        self.assertGreaterEqual(blocker.blocked, 1)
        page.deleteLater()

    def test_site_toggle_persists(self):
        from nookfm.core.application import NookCoreApp
        from nookfm.web.blocker import get_adblocker

        app = QApplication.instance() or QApplication([])
        core = NookCoreApp(base_dir_override=Path(tempfile.mkdtemp()))
        b = get_adblocker(core)
        self.assertFalse(b.toggle_site("news.com"))
        self.assertTrue(b.is_allowed("www.news.com"))
        self.assertEqual(core.config.get("browser.adblock_allow"), ["news.com"])
        self.assertTrue(b.toggle_site("news.com"))
        self.assertFalse(b.is_allowed("news.com"))


if __name__ == "__main__":
    unittest.main()
