"""Built-in web tab (optional, lazy).

QtWebEngine is a full Chromium engine. It is imported only when the first page is opened, and only when
the setting `browser.builtin` is on. If it is missing or off, the address opens in the default browser.
"""

from __future__ import annotations

import re
from typing import Any, Optional

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QPushButton, QStackedWidget, QTabBar, QVBoxLayout, QWidget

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


class WebBrowserPanel(QFrame):
    """Tabs of web pages shown in place of the file area. Closing the last tab goes back to the files."""

    closed = Signal()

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
        self.tabs.tabCloseRequested.connect(self.close_tab)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.btn_back = QPushButton("Back")
        self.btn_fwd = QPushButton("Forward")
        self.btn_reload = QPushButton("Reload")
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("Web address")
        self.url_edit.setMinimumWidth(320)
        self.btn_external = QPushButton("Browser")
        self.btn_files = QPushButton("Files")
        self.btn_external.setToolTip("Open this page in your default browser")
        self.btn_files.setToolTip("Close the web tabs and go back to the files")
        for b in (self.btn_back, self.btn_fwd, self.btn_reload):
            row.addWidget(b)
        row.addWidget(self.url_edit, 1)
        row.addWidget(self.btn_external)
        row.addWidget(self.btn_files)
        self.stack = QStackedWidget()
        lay.addWidget(self.tabs)
        lay.addLayout(row)
        lay.addWidget(self.stack, 1)
        self.btn_back.clicked.connect(lambda: self._cur_call("back"))
        self.btn_fwd.clicked.connect(lambda: self._cur_call("forward"))
        self.btn_reload.clicked.connect(lambda: self._cur_call("reload"))
        self.btn_external.clicked.connect(lambda: open_external(self.url_edit.text()))
        self.btn_files.clicked.connect(self.closed.emit)
        self.url_edit.returnPressed.connect(lambda: self.open_url(self.url_edit.text(), new_tab=False))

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
        view.urlChanged.connect(lambda u, v=view: self._url_changed(v, u))
        view.titleChanged.connect(lambda t, v=view: self._title_changed(v, t))
        view.setUrl(QUrl(url))
        self.stack.addWidget(view)
        self._views.append(view)
        idx = self.tabs.addTab(url[:28])
        self.tabs.setTabToolTip(idx, url)
        self.tabs.setCurrentIndex(idx)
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
            self.tabs.setTabText(i, title[:28])
            self.tabs.setTabToolTip(i, title)

    def close_tab(self, idx: int) -> None:
        if not (0 <= idx < self.stack.count()):
            return
        w = self.stack.widget(idx)
        self.stack.removeWidget(w)
        self.tabs.removeTab(idx)
        self._views = [v for v in self._views if v is not w]
        w.setUrl(QUrl("about:blank"))
        w.deleteLater()
        if self.tabs.count() == 0:
            self.closed.emit()

    def close_all(self) -> None:
        while self.tabs.count():
            self.close_tab(self.tabs.count() - 1)
