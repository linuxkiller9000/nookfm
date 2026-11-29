"""Download audio or video from a link, from the built-in browser. Queue with progress."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from nookfm.media import downloader as dl


class MediaDownloadDialog(QDialog):
    """Not modal: the queue keeps running while the browser is used."""

    def __init__(self, parent: QWidget | None, config, url: str = "") -> None:
        super().__init__(parent)
        self._config = config
        self.setWindowTitle("Download media")
        self.resize(560, 460)
        self._jobs: list[tuple[QListWidgetItem, dl.DownloadWorker]] = []
        self._tools = dl.tool_status()

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(8)

        self.banner = QLabel("")
        self.banner.setWordWrap(True)
        self.banner.setObjectName("MutedLabel")
        lay.addWidget(self.banner)

        self.url_edit = QLineEdit(url)
        self.url_edit.setPlaceholderText("Link to a video, song or playlist page (YouTube, many other sites, Spotify with spotdl)")
        lay.addWidget(self.url_edit)

        row = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItem("Audio", "audio")
        self.mode.addItem("Video", "video")
        self.fmt = QComboBox()
        self.quality = QComboBox()
        row.addWidget(QLabel("Download"))
        row.addWidget(self.mode)
        row.addWidget(QLabel("Format"))
        row.addWidget(self.fmt)
        row.addWidget(QLabel("Quality"))
        row.addWidget(self.quality)
        row.addStretch(1)
        lay.addLayout(row)

        frow = QHBoxLayout()
        default_folder = str(config.get("browser.download_folder", "") or (Path.home() / "Downloads"))
        self.folder = QLineEdit(default_folder)
        self.btn_browse = QPushButton("Choose folder")
        self.btn_browse.clicked.connect(self._choose_folder)
        frow.addWidget(self.folder, 1)
        frow.addWidget(self.btn_browse)
        lay.addLayout(frow)

        arow = QHBoxLayout()
        self.btn_go = QPushButton("Download")
        self.btn_go.clicked.connect(self.start)
        self.btn_cancel = QPushButton("Cancel selected")
        self.btn_cancel.clicked.connect(self._cancel_selected)
        self.btn_open = QPushButton("Open folder")
        self.btn_open.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder.text().strip())))
        arow.addWidget(self.btn_go)
        arow.addWidget(self.btn_cancel)
        arow.addStretch(1)
        arow.addWidget(self.btn_open)
        lay.addLayout(arow)

        self.queue = QListWidget()
        self.queue.setObjectName("DownloadQueue")
        lay.addWidget(self.queue, 1)

        self.mode.currentIndexChanged.connect(self._fill_options)
        self.mode.setCurrentIndex(max(0, self.mode.findData(str(config.get("browser.download_mode", "audio")))))
        self._fill_options()
        self._refresh_banner()

    # ---- options -----------------------------------------------------
    def _fill_options(self) -> None:
        mode = str(self.mode.currentData())
        cfg = self._config
        self.fmt.clear()
        self.quality.clear()
        if mode == "video":
            self.fmt.addItems(dl.VIDEO_FORMATS)
            self.quality.addItems(dl.VIDEO_QUALITIES)
            self.fmt.setCurrentText(str(cfg.get("browser.download_video_format", "mp4")))
            self.quality.setCurrentText(str(cfg.get("browser.download_video_quality", "1080")))
        else:
            self.fmt.addItems(dl.AUDIO_FORMATS)
            self.quality.addItems(dl.AUDIO_QUALITIES)
            self.fmt.setCurrentText(str(cfg.get("browser.download_audio_format", "mp3")))
            self.quality.setCurrentText(str(cfg.get("browser.download_audio_quality", "192")))

    def _refresh_banner(self) -> None:
        self._tools = dl.tool_status()
        if self._tools.problems:
            self.banner.setText("Not ready: " + " ".join(self._tools.problems))
        else:
            self.banner.setText("yt-dlp and ffmpeg found." + ("" if self._tools.spotdl else " spotdl is not installed, so Spotify links are off."))

    def _choose_folder(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Save downloads to", self.folder.text() or str(Path.home()))
        if chosen:
            self.folder.setText(chosen)

    def request(self) -> dl.DownloadRequest:
        mode = str(self.mode.currentData())
        req = dl.DownloadRequest(url=self.url_edit.text().strip(), folder=self.folder.text().strip() or str(Path.home() / "Downloads"), mode=mode)
        if mode == "video":
            req.video_format = self.fmt.currentText()
            req.video_quality = self.quality.currentText()
        else:
            req.audio_format = self.fmt.currentText()
            req.audio_quality = self.quality.currentText()
        return req

    # ---- queue -------------------------------------------------------
    def start(self) -> None:
        self._refresh_banner()
        urls = dl.extract_urls(self.url_edit.text()) or ([self.url_edit.text().strip()] if self.url_edit.text().strip() else [])
        if not urls:
            self.banner.setText("Paste a link first.")
            return
        base = self.request()
        cfg = self._config
        cfg.set("browser.download_folder", base.folder)
        cfg.set("browser.download_mode", base.mode)
        if base.mode == "video":
            cfg.set("browser.download_video_format", base.video_format)
            cfg.set("browser.download_video_quality", base.video_quality)
        else:
            cfg.set("browser.download_audio_format", base.audio_format)
            cfg.set("browser.download_audio_quality", base.audio_quality)
        for url in urls:
            req = dl.DownloadRequest(**{**base.__dict__, "url": url})
            item = QListWidgetItem(f"Waiting   {url}")
            self.queue.addItem(item)
            worker = dl.DownloadWorker(req, self._tools)
            label = {"title": url}
            worker.title.connect(lambda t, it=item, lb=label: (lb.update(title=t), it.setText(f"Starting   {t}")))
            worker.progress.connect(lambda p, it=item, lb=label: it.setText(f"{p:3d}%   {lb['title']}"))
            worker.finished_ok.connect(lambda ok, msg, it=item, lb=label: it.setText(("Done   " if ok else "Failed   ") + lb["title"] + ("" if ok else f"  ({msg})")))
            self._jobs.append((item, worker))
            worker.start()

    def _cancel_selected(self) -> None:
        item = self.queue.currentItem()
        for it, worker in self._jobs:
            if it is item:
                worker.cancel()

    def busy(self) -> bool:
        return any(w.isRunning() for _i, w in self._jobs)

    def wait_all(self, ms: int = 30000) -> None:
        for _i, w in self._jobs:
            w.wait(ms)

    def closeEvent(self, event) -> None:
        # Hiding keeps running downloads alive; they are cancelled only when the window is destroyed.
        event.accept()
