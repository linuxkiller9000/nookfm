"""Built-in web tab (optional, lazy).

QtWebEngine is a full Chromium engine. It is imported only when the first page is opened, and only when
the setting `browser.builtin` is on. If it is missing or off, the address opens in the default browser.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QSizePolicy, QLineEdit, QPushButton, QStackedWidget, QTabBar, QVBoxLayout, QWidget

_WEB_ADDRESS = re.compile(r"^(?:https?://|www\.)\S+$", re.IGNORECASE)

COST_NOTE = (
    "Opens pasted web addresses in a tab inside NookFM instead of your browser. Needs the optional package "
    "qt6-webengine (about 95 MB download, 284 MB installed on Arch). Loaded only when you open the first page: "
    "roughly 0.2 s to load and 350 MB of memory while a page is open (measured headless, your numbers will differ)."
)


def is_web_address(text: str) -> bool:
    """Only an explicit http(s) address or one starting with www. Bare names like notes.txt are not web addresses."""
    return bool(_WEB_ADDRESS.match((text or "").strip()))


def normalize(text: str) -> str:
    value = (text or "").strip()
    return value if re.match(r"^https?://", value, re.IGNORECASE) else "https://" + value


def webengine_available() -> bool:
    try:
        import importlib.util

        return importlib.util.find_spec("PySide6.QtWebEngineWidgets") is not None
    except Exception:
        return False


def prepare_for_webengine(windows) -> None:
    """Remove Python application-wide event filters before Chromium starts.

    PySide crashes the process when an app-wide Python filter is called from Chromium's own threads
    (reproduced with a filter that does nothing). The only cost: dialogs opened after the first web page
    no longer get their per-look extra styling until NookFM restarts; the theme itself still applies.
    """
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    for win in list(windows):
        filt = getattr(win, "_dialog_look_filter", None)
        if filt is not None and app is not None:
            app.removeEventFilter(filt)
            win._dialog_look_filter = None


def open_external(url: str) -> bool:
    """Default browser through Qt, with xdg-open as the fallback when Qt cannot hand it over."""
    target = normalize(url)
    if QDesktopServices.openUrl(QUrl(target)):
        return True
    import shutil
    import subprocess

    opener = shutil.which("xdg-open")
    if not opener:
        return False
    try:
        subprocess.Popen([opener, target], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except OSError:
        return False


def _close_icon_path(color: str) -> str:
    """A small themed x for the tab close buttons, drawn once per colour into the temp folder."""
    import os
    import tempfile

    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

    path = os.path.join(tempfile.gettempdir(), f"nookfm_tabclose_{color.lstrip('#')}.png")
    if not os.path.exists(path):
        pm = QPixmap(12, 12)
        pm.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(color), 1.5))
        painter.drawLine(QPointF(3, 3), QPointF(9, 9))
        painter.drawLine(QPointF(9, 3), QPointF(3, 9))
        painter.end()
        pm.save(path, "PNG")
    return path.replace("\\", "/")


class WebBrowserPanel(QFrame):
    """Tabs of web pages shown in place of the file area. Closing the last tab goes back to the files."""

    closed = Signal()
    files_requested = Signal()
    tabs_changed = Signal()
    download_requested = Signal(str)
    ads_toggle_requested = Signal(str)

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("WebBrowserPanel")
        self._views: list[Any] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.tabs = QTabBar()
        self.tabs.setTabsClosable(True)
        self.tabs.setExpanding(False)
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._on_tab)
        self.tabs.currentChanged.connect(lambda _i: self.tabs_changed.emit())
        self.tabs.tabCloseRequested.connect(self.close_tab)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.btn_back = QPushButton("Back")
        self.btn_fwd = QPushButton("Forward")
        self.btn_reload = QPushButton("Reload")
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("Web address")
        self.url_edit.setMinimumWidth(40)
        self.url_edit.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.btn_external = QPushButton("Browser")
        self.btn_files = QPushButton("Files")
        self.btn_ads = QPushButton("Ads")
        self.btn_ads.setToolTip("Ad blocker: click to switch it off or on for this site")
        self.btn_ads.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.btn_ads.clicked.connect(lambda: self.ads_toggle_requested.emit(self.url_edit.text().strip()))
        self.btn_download = QPushButton("Download")
        self.btn_download.setToolTip("Download the audio or video of this page")
        self.btn_download.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.btn_download.clicked.connect(lambda: self.download_requested.emit(self.url_edit.text().strip()))
        self.btn_external.setToolTip("Open this page in your default browser")
        self.btn_files.setToolTip("Back to the files. The web tabs stay open (Ctrl+Shift+B brings them back)")
        for b in (self.btn_back, self.btn_fwd, self.btn_reload, self.btn_external, self.btn_files, self.btn_ads, self.btn_download):
            b.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)  # keep the full label; the address field gives way
        for b in (self.btn_back, self.btn_fwd, self.btn_reload):
            row.addWidget(b)
        self.url_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row.addWidget(self.url_edit, 1)
        row.addWidget(self.btn_ads)
        row.addWidget(self.btn_download)
        row.addWidget(self.btn_external)
        row.addWidget(self.btn_files)
        self.btn_files.hide()  # the folder tabs in the sidebar lead back to the files; shown only with the top tab strip
        self.stack = QStackedWidget()
        lay.addWidget(self.tabs)
        lay.addLayout(row)
        lay.addWidget(self.stack, 1)
        self.btn_back.clicked.connect(lambda: self._cur_call("back"))
        self.btn_fwd.clicked.connect(lambda: self._cur_call("forward"))
        self.btn_reload.clicked.connect(lambda: self._cur_call("reload"))
        self.btn_external.clicked.connect(lambda: open_external(self.url_edit.text()))
        self.btn_files.clicked.connect(self.files_requested.emit)
        self.url_edit.returnPressed.connect(lambda: self.open_url(self.url_edit.text(), new_tab=False))

    def set_top_strip(self, show: bool) -> None:
        """The tab strip and the Files button are only needed when the sidebar tab list is not in use."""
        self.tabs.setVisible(bool(show))
        self.btn_files.setVisible(bool(show))

    def web_tabs(self) -> list[tuple[str, str]]:
        out = []
        for i in range(self.stack.count()):
            view = self.stack.widget(i)
            try:
                out.append((self.tabs.tabText(i), view.url().toString()))
            except Exception:
                out.append((self.tabs.tabText(i), ""))
        return out

    def current_index(self) -> int:
        return self.tabs.currentIndex()

    def select_tab(self, idx: int) -> None:
        if 0 <= idx < self.tabs.count():
            self.tabs.setCurrentIndex(idx)

    def apply_theme(self, tokens) -> None:
        """Colour the tab strip, address row and buttons from the active theme."""
        c = tokens.colors
        close_icon = _close_icon_path(c.text_secondary)
        self.setObjectName("WebBrowserPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        qss = f"""
QFrame#WebBrowserPanel {{ background-color: {c.bg_window}; }}
QFrame#WebBrowserPanel QTabBar {{ background: {c.bg_window}; }}
QFrame#WebBrowserPanel QTabBar::tab {{
    background: {c.bg_surface}; color: {c.text_secondary}; border: 1px solid {c.border_subtle};
    border-bottom: none; padding: 5px 10px; margin-right: 2px; border-top-left-radius: 6px; border-top-right-radius: 6px;
}}
QFrame#WebBrowserPanel QTabBar::tab:selected {{ background: {c.bg_selected}; color: {c.text_primary}; border-color: {c.border_strong}; }}
QFrame#WebBrowserPanel QTabBar::tab:hover {{ background: {c.bg_hover}; }}
QFrame#WebBrowserPanel QTabBar::close-button {{ subcontrol-position: right; margin: 2px; image: url("{close_icon}"); }}
QFrame#WebBrowserPanel QLineEdit {{
    background: {c.bg_input}; color: {c.text_primary}; border: 1px solid {c.border_subtle}; border-radius: 6px; padding: 4px 8px;
    selection-background-color: {c.accent};
}}
QFrame#WebBrowserPanel QLineEdit:focus {{ border-color: {c.accent}; }}
QFrame#WebBrowserPanel QPushButton {{
    background: {c.bg_surface}; color: {c.text_primary}; border: 1px solid {c.border_subtle}; border-radius: 6px; padding: 4px 8px;
}}
QFrame#WebBrowserPanel QPushButton:hover {{ background: {c.bg_hover}; border-color: {c.border_strong}; }}
QFrame#WebBrowserPanel QPushButton:pressed {{ background: {c.bg_selected}; }}
"""
        if qss != getattr(self, "_last_qss", None):
            self._last_qss = qss
            self.setStyleSheet(qss)

    _ADDR_MIN = 150
    _force_dark = False
    _need_gesture = True  # pages cannot start video or audio until you click (browser.block_autoplay)

    def set_block_autoplay(self, on: bool) -> None:
        self._need_gesture = bool(on)
        for v in list(self._views):
            self._style_view(v)
    page_factory = None  # set by the main window: builds the page that carries the ad blocker rules

    def set_page_dark(self, dark: bool) -> None:
        """Dark mode for web pages (Chromium's forced dark rendering). Pages that already have a dark style keep it."""
        self._force_dark = bool(dark)
        for v in list(self._views):
            self._style_view(v)

    def _style_view(self, view) -> None:
        try:
            from PySide6.QtWebEngineCore import QWebEngineSettings

            view.settings().setAttribute(QWebEngineSettings.WebAttribute.ForceDarkMode, self._force_dark)
            view.settings().setAttribute(
                QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, self._need_gesture
            )
        except Exception:
            pass

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_row()

    def _fit_row(self) -> None:
        """Keep the address field usable: drop the Browser button, then shorten the nav labels, when the panel is narrow."""
        full = {self.btn_back: "Back", self.btn_fwd: "Forward", self.btn_reload: "Reload"}
        short = {self.btn_back: "<", self.btn_fwd: ">", self.btn_reload: "R"}
        fm = self.btn_back.fontMetrics()
        pad = 26

        def need(labels, with_external):
            w = sum(fm.horizontalAdvance(t) + pad for t in labels.values())
            for b in (self.btn_ads, self.btn_download, self.btn_files):
                if not b.isHidden() or b is self.btn_ads or b is self.btn_download:
                    w += b.sizeHint().width()
            if with_external:
                w += self.btn_external.sizeHint().width()
            return w + self._ADDR_MIN + 40

        width = self.width()
        use_short = False
        external = True
        if need(full, True) > width:
            external = False
        if need(full, False) > width:
            use_short = True
        self.btn_external.setVisible(external)
        for btn in full:
            btn.setText(short[btn] if use_short else full[btn])
            btn.setToolTip(full[btn] if use_short else "")

    def _cur_call(self, name: str) -> None:
        v = self.stack.currentWidget()
        if v is not None and hasattr(v, name):
            getattr(v, name)()

    def tab_count(self) -> int:
        return self.tabs.count()

    def open_url(self, text: str, new_tab: bool = True) -> bool:
        """Open the address in a tab. Returns False when QtWebEngine cannot be loaded."""
        url = normalize(text)
        try:
            from PySide6.QtWebEngineWidgets import QWebEngineView  # lazy: the only place it is imported
        except Exception:
            return False
        if not new_tab and self.stack.currentWidget() is not None:
            self.stack.currentWidget().setUrl(QUrl(url))
            return True
        view = QWebEngineView()
        if self.page_factory is not None:
            try:
                view.setPage(self.page_factory(view))
            except Exception:
                pass
        self._style_view(view)
        view.urlChanged.connect(lambda u, v=view: self._url_changed(v, u))
        view.titleChanged.connect(lambda t, v=view: self._title_changed(v, t))
        try:
            view.page().recentlyAudibleChanged.connect(lambda _a, v=view: self._title_changed(v, v.title()))
        except Exception:
            pass
        view.setUrl(QUrl(url))
        self.stack.addWidget(view)
        self._views.append(view)
        idx = self.tabs.addTab(url[:28])
        self.tabs.setTabToolTip(idx, url)
        self.tabs.setCurrentIndex(idx)
        self.tabs_changed.emit()
        return True

    def _show_url(self, text: str) -> None:
        self.url_edit.setText(text)
        self.url_edit.setCursorPosition(0)  # show the start of the address, not the end

    def _on_tab(self, idx: int) -> None:
        if 0 <= idx < self.stack.count():
            self.stack.setCurrentIndex(idx)
            self._show_url(self.stack.currentWidget().url().toString())

    def _url_changed(self, view, url) -> None:
        if view is self.stack.currentWidget():
            self._show_url(url.toString())

    def _title_changed(self, view, title: str) -> None:
        i = self.stack.indexOf(view)
        if i >= 0 and title:
            self.tabs.setTabText(i, title[:28] + (" (sound)" if self._is_audible(view) else ""))
            self.tabs.setTabToolTip(i, title)
            self.tabs_changed.emit()

    @staticmethod
    def _is_audible(view) -> bool:
        try:
            return bool(view.page().recentlyAudible())
        except Exception:
            return False

    def audible_tabs(self) -> list[int]:
        return [i for i in range(self.stack.count()) if self._is_audible(self.stack.widget(i))]

    def close_tab(self, idx: int) -> None:
        if not (0 <= idx < self.stack.count()):
            return
        w = self.stack.widget(idx)
        self.stack.removeWidget(w)
        self.tabs.removeTab(idx)
        self._views = [v for v in self._views if v is not w]
        w.setUrl(QUrl("about:blank"))
        w.deleteLater()
        self.tabs_changed.emit()
        if self.tabs.count() == 0:
            self.closed.emit()

    def close_all(self) -> None:
        while self.tabs.count():
            self.close_tab(self.tabs.count() - 1)
