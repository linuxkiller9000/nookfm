"""Built-in web tab: off by default, only real web addresses, lazy import, graceful fallback."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from nookfm.core.application import NookCoreApp
from nookfm.ui import web_tab
from nookfm.ui.main_window import MainWindow


def _spin(s=0.5):
    end = time.time() + s
    while time.time() < end:
        QApplication.processEvents()
        time.sleep(0.01)


class WebAddressTests(unittest.TestCase):
    def test_only_real_web_addresses(self):
        for ok in ("https://example.com/a", "http://x.org", "www.example.com/x"):
            self.assertTrue(web_tab.is_web_address(ok), ok)
        for bad in ("notes.txt", "archive.tar.gz", "two words.com", "", "ftp://x", "report.pdf"):
            self.assertFalse(web_tab.is_web_address(bad), bad)
        self.assertEqual(web_tab.normalize("www.a.com"), "https://www.a.com")

    def test_cost_note_states_size(self):
        self.assertIn("qt6-webengine", web_tab.COST_NOTE)
        self.assertIn("MB", web_tab.COST_NOTE)

    def test_import_is_lazy(self):
        self.assertNotIn("PySide6.QtWebEngineWidgets", sys.modules)


class WebTabWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _win(self, **cfg):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        core = NookCoreApp(base_dir_override=root / "s", load_plugins=False)
        for k, v in cfg.items():
            core.config.set(k, v, save=False)
        win = MainWindow(core, start_path=root)
        win.resize(1000, 640)
        win.show()
        _spin(1.0)
        self.addCleanup(win.close)
        return win

    def test_default_off_and_falls_back_to_browser(self):
        win = self._win()
        self.assertFalse(win._core.config.get("browser.builtin"))
        with mock.patch.object(web_tab, "open_external") as ext:
            win.open_web_address("https://example.com")
        ext.assert_called_once()
        self.assertIsNone(win._web_panel)

    def test_missing_webengine_falls_back(self):
        win = self._win(**{"browser.builtin": True})
        with mock.patch.object(web_tab, "webengine_available", return_value=False), \
                mock.patch.object(web_tab, "open_external") as ext:
            win.open_web_address("https://example.com")
        ext.assert_called_once()

    def test_search_bar_routes_url(self):
        win = self._win()
        got = []
        win.search_panel.url_requested.connect(got.append)
        win.search_panel.query_edit.setText("https://example.com/x")
        win.search_panel._activate_first_result()
        self.assertEqual(got, ["https://example.com/x"])
        got.clear()
        win.search_panel.query_edit.setText("notes.txt")
        win.search_panel._activate_first_result()
        self.assertEqual(got, [])

    def test_address_bar_url_goes_to_browser_not_path_error(self):
        win = self._win()
        with mock.patch.object(web_tab, "open_external", return_value=True) as ext:
            win.toolbar.location_edit.setText("https://www.youtube.com/watch?v=abc")
            win.toolbar._on_location_entered()
        ext.assert_called_once_with("https://www.youtube.com/watch?v=abc")

    def test_address_bar_url_setting_off(self):
        win = self._win(**{"browser.address_bar_urls": False})
        with mock.patch.object(web_tab, "open_external") as ext:
            win.toolbar.location_edit.setText("https://example.com")
            win.toolbar._on_location_entered()
        ext.assert_not_called()

    def test_missing_webengine_warns_in_toast(self):
        win = self._win(**{"browser.builtin": True})
        with mock.patch.object(web_tab, "webengine_available", return_value=False), \
                mock.patch.object(web_tab, "open_external", return_value=True), \
                mock.patch.object(win.toast, "show_message") as toast:
            win.open_web_address("https://example.com")
        self.assertIn("qt6-webengine", toast.call_args[0][0])

    @unittest.skipUnless(web_tab.webengine_available(), "QtWebEngine not installed")
    def test_themed_and_switching(self):
        win = self._win(**{"browser.builtin": True})
        win.open_web_address("about:blank")
        _spin(1.0)
        panel = win._web_panel
        tokens = win._core.themes.current_tokens()
        self.assertIn(tokens.colors.bg_surface, panel.styleSheet())
        win._core.config.set("appearance.theme", "Hearth Light", save=False)
        win._apply_web_look()
        self.assertIn(win._core.themes.current_tokens().colors.bg_surface, panel.styleSheet())
        # Files button keeps the web tab, shortcut brings it back
        panel.files_requested.emit()
        _spin(0.2)
        self.assertFalse(panel.isVisible())
        self.assertEqual(panel.tab_count(), 1)
        win.toggle_web_view()
        _spin(0.2)
        self.assertTrue(panel.isVisible())
        # clicking the file tab goes to the files
        win.tab_bar.tabBarClicked.emit(0)
        _spin(0.2)
        self.assertFalse(panel.isVisible())
        self.assertTrue(win._center_splitter.isVisible())

    @unittest.skipUnless(web_tab.webengine_available(), "QtWebEngine not installed")
    def test_web_tabs_live_in_the_sidebar_list(self):
        win = self._win(**{"browser.builtin": True, "appearance.layout": "zen_sidebar"})
        _spin(0.5)
        self.assertFalse(win.vertical_tabs.isHidden())
        win.open_web_address("about:blank")
        _spin(1.0)
        rail = win.vertical_tabs
        self.assertEqual(len(rail._web_rows), 1)
        self.assertTrue(win._web_panel.tabs.isHidden())  # no second tab strip on top
        self.assertEqual(rail._web_active, 0)
        # a folder tab leads back to the files, the web tab stays listed
        rail.tab_selected.emit(0)
        _spin(0.2)
        self.assertFalse(win._web_panel.isVisible())
        self.assertEqual(len(rail._web_rows), 1)
        self.assertEqual(rail._web_active, -1)
        # clicking the web row shows it again
        rail.web_tab_selected.emit(0)
        _spin(0.2)
        self.assertTrue(win._web_panel.isVisible())
        self.assertEqual(rail._web_active, 0)
        # closing it removes the row and returns to the files
        rail.web_tab_close_requested.emit(0)
        _spin(0.3)
        self.assertEqual(len(rail._web_rows), 0)
        self.assertTrue(win._center_splitter.isVisible())

    @unittest.skipUnless(web_tab.webengine_available(), "QtWebEngine not installed")
    def test_download_button_follows_setting(self):
        win = self._win(**{"browser.builtin": True})
        win.open_web_address("about:blank")
        _spin(1.0)
        self.assertFalse(win._web_panel.btn_download.isHidden())
        win._core.config.set("browser.downloader", False, save=False)
        win._apply_web_look()
        self.assertTrue(win._web_panel.btn_download.isHidden())
        with mock.patch.object(win.toast, "show_message") as toast:
            win.open_media_downloader("https://x.org")
        self.assertIn("turned off", toast.call_args[0][0])

    @unittest.skipUnless(web_tab.webengine_available(), "QtWebEngine not installed")
    def test_builtin_tab_opens_and_closes(self):
        win = self._win(**{"browser.builtin": True})
        win.open_web_address("about:blank")
        _spin(1.5)
        self.assertEqual(win._web_panel.tab_count(), 1)
        self.assertTrue(win._web_panel.isVisible())
        self.assertFalse(win._center_splitter.isVisible())
        win._web_panel.close_tab(0)
        _spin(0.3)
        self.assertTrue(win._center_splitter.isVisible())
        self.assertFalse(win._web_panel.isVisible())




class SidebarDownloaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_section_follows_setting(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            core = NookCoreApp(base_dir_override=root / "s", load_plugins=False)
            win = MainWindow(core, start_path=root)
            win.show()
            _spin(0.8)
            self.assertIn("downloader", win.sidebar._sections)
            core.config.set("sidebars.downloader", False, save=False)
            win.sidebar.rebuild()
            _spin(0.3)
            self.assertNotIn("downloader", win.sidebar._sections)
            win.close()


if __name__ == "__main__":
    unittest.main()


class PageThemeTests(unittest.TestCase):
    def test_page_dark_follows_setting(self):
        app = QApplication.instance() or QApplication([])
        root = Path(tempfile.mkdtemp())
        core = NookCoreApp(base_dir_override=root / "s", load_plugins=False)
        core.config.set("browser.builtin", True, save=False)
        w = MainWindow(core, start_path=Path.home())
        w.show()
        w.open_web_address("about:blank")
        _spin(1.0)
        from PySide6.QtWebEngineCore import QWebEngineSettings

        def forced():
            return w._web_panel._views[0].settings().testAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode)

        self.assertEqual(core.config.get("browser.page_theme"), "auto")
        w._apply_web_look()
        from nookfm.design.parts import theme_is_dark

        self.assertEqual(forced(), theme_is_dark(core.config))
        core.config.set("browser.page_theme", "light", save=False)
        w._apply_web_look()
        self.assertFalse(forced())
        core.config.set("browser.page_theme", "dark", save=False)
        w._apply_web_look()
        self.assertTrue(forced())
