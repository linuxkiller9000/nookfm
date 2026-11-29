"""Sidebar Downloader: paste a link, pick audio or video, download. No browser needed.

Uses the same engine as the web tab downloader (nookfm.media.downloader) and the same saved format,
quality and folder settings (browser.download_*).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from nookfm.media import downloader as dl


class QuickDownload(QWidget):
    def __init__(self, config, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._config = config
        self._worker: dl.DownloadWorker | None = None
        self._queue: list[dl.DownloadRequest] = []
        self._title = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 0, 2, 2)
        lay.setSpacing(4)
        self.link = QLineEdit()
        self.link.setPlaceholderText("Paste a link")
        self.link.setClearButtonEnabled(True)
        self.link.returnPressed.connect(self.start)
        lay.addWidget(self.link)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.mode = QComboBox()
        self.mode.addItem("Audio", "audio")
        self.mode.addItem("Video", "video")
        self.mode.setCurrentIndex(max(0, self.mode.findData(str(config.get("browser.download_mode", "audio")))))
        self.quality = QComboBox()
        self.mode.currentIndexChanged.connect(self._fill_quality)
        row.addWidget(self.mode)
        row.addWidget(self.quality, 1)
        lay.addLayout(row)
        self.btn = QPushButton("Download")
        self.btn.clicked.connect(self.start)
        lay.addWidget(self.btn)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setRange(0, 100)
        self.bar.hide()
        lay.addWidget(self.bar)
        self.status = QLabel("")
        self.status.setObjectName("MutedLabel")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        self._fill_quality()
        self.refresh_tools()

    def refresh_tools(self) -> None:
        problems = dl.tool_status().problems
        if problems:
            self.status.setText(problems[0] if len(problems) == 1 else problems[0] + " " + problems[1])

    def _fill_quality(self) -> None:
        video = str(self.mode.currentData()) == "video"
        self.quality.clear()
        if video:
            for q in dl.VIDEO_QUALITIES:
                self.quality.addItem("Best" if q == "best" else f"{q}p", q)
            want = str(self._config.get("browser.download_video_quality", "1080"))
        else:
            for q in dl.AUDIO_QUALITIES:
                self.quality.addItem("Best" if q == "best" else f"{q} kbps", q)
            want = str(self._config.get("browser.download_audio_quality", "192"))
        self.quality.setCurrentIndex(max(0, self.quality.findData(want)))

    def _request(self, url: str) -> dl.DownloadRequest:
        cfg = self._config
        folder = str(cfg.get("browser.download_folder", "") or (Path.home() / "Downloads"))
        req = dl.DownloadRequest(url=url, folder=folder, mode=str(self.mode.currentData()))
        req.audio_format = str(cfg.get("browser.download_audio_format", "mp3"))
        req.video_format = str(cfg.get("browser.download_video_format", "mp4"))
        if req.mode == "video":
            req.video_quality = str(self.quality.currentData())
        else:
            req.audio_quality = str(self.quality.currentData())
        return req

    def start(self) -> None:
        urls = dl.extract_urls(self.link.text())
        if not urls:
            self.status.setText("Paste a full link that starts with http or https.")
            return
        cfg = self._config
        cfg.set("browser.download_mode", str(self.mode.currentData()), save=False)
        cfg.set("browser.download_video_quality" if str(self.mode.currentData()) == "video" else "browser.download_audio_quality",
                str(self.quality.currentData()))
        self._queue.extend(self._request(u) for u in urls)
        self.link.clear()
        if self._worker is None:
            self._next()
        else:
            self.status.setText(f"Queued. {len(self._queue)} waiting.")

    def _next(self) -> None:
        if not self._queue:
            self._worker = None
            return
        req = self._queue.pop(0)
        self._title = req.url
        self.bar.setValue(0)
        self.bar.show()
        self.status.setText("Starting...")
        worker = dl.DownloadWorker(req)
        worker.title.connect(self._on_title)
        worker.progress.connect(self._on_progress)
        worker.finished_ok.connect(self._on_done)
        self._worker = worker
        worker.start()

    def _on_title(self, title: str) -> None:
        self._title = title
        self.status.setText(title)

    def _on_progress(self, pct: int) -> None:
        self.bar.setValue(pct)
        self.status.setText(f"{pct}%  {self._title}")

    def _on_done(self, ok: bool, message: str) -> None:
        self.status.setText(("Done: " if ok else "Failed: ") + (self._title if ok else message))
        self.bar.setVisible(bool(self._queue))
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.wait(2000)
        self._next()

    def busy(self) -> bool:
        return self._worker is not None and self._worker.isRunning()
