"""Low-latency audio/video previewer using hardware-accelerated ffmpeg keyframe thumbnails."""

from __future__ import annotations

import shutil
import subprocess
import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QSizePolicy,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from nookfm.previews.media_engine import (
    MpvPlayback,
    can_embed_video,
    find_subtitles,
    is_video_path,
    resolve_backend,
    sibling_media,
)
from nookfm.previews.frame_stream import FrameStream, ffmpeg_available
from nookfm.previews.thumbnails import ThumbnailCache, detect_ffmpeg_hwaccel
from nookfm.previews.video import inspect_media
from nookfm.ui.qt_safety import is_qt_valid, mark_alive, mark_destroyed, safe_emit
from nookfm.ui.glyphs import glyph, use_nerd
from nookfm.ui.icons import action_icon

_MEDIA_THUMB_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="nookfm-media-thumb")


def _format_ms(ms: int) -> str:
    sec = max(0, int(ms // 1000))
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:d}:{s:02d}"


def _set_symbol(btn, action: str, text: str, size: int = 18) -> None:
    """Pack icon when the active pack has one, otherwise the glyph or word."""
    icon = action_icon(action, size)
    if icon is not None and not icon.isNull():
        btn.setIcon(icon)
        btn.setIconSize(QSize(size, size))
        btn.setText("")
    else:
        btn.setText(text)


_MPV_OWNERS: "dict[str, Any]" = {}


class VideoSurface(QWidget):
    """Draws video frames itself (QVideoSink to QImage). A QVideoWidget is a native surface that can stay black
    inside styled, nested panels; painting the frames ourselves always shows them and never opens another window."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        from PySide6.QtMultimedia import QVideoSink

        self.sink = QVideoSink(self)
        self._image: Any = None
        self._last_t = 0.0
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    max_fps = 24
    smooth = False  # small ffmpeg frames are scaled up smoothly; big Qt frames are scaled the fast way

    def set_image(self, img: Any) -> None:
        """A frame that is already preview size (from the ffmpeg pipe)."""
        if self.isVisible() and not img.isNull():
            self._image = img
            self.update()

    def _on_frame(self, frame: Any) -> None:
        if not self.isVisible() or not frame.isValid():
            return
        now = time.monotonic()
        if now - self._last_t < 1.0 / max(1, self.max_fps):
            return  # QtMultimedia path: drop frames above the preview rate instead of converting each one
        self._last_t = now
        img = frame.toImage()
        if not img.isNull():
            self._image = img
            self.update()

    def clear(self) -> None:
        self._image = None
        self.update()

    def isFullScreen(self) -> bool:  # noqa: N802
        win = self.window()
        return bool(win is not None and win.isFullScreen())

    def setFullScreen(self, on: bool) -> None:  # noqa: N802
        win = self.window()
        if win is not None:
            win.showFullScreen() if on else win.showNormal()

    def paintEvent(self, _event: Any) -> None:  # noqa: N802
        from PySide6.QtGui import QColor, QPainter

        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#05070c"))
        img = self._image
        if img is not None and not img.isNull():
            scaled = img.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
            x = (self.width() - scaled.width()) // 2
            y = (self.height() - scaled.height()) // 2
            if img.size() == scaled:
                p.drawImage(x, y, img)
            else:
                from PySide6.QtCore import QRect

                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.smooth)
                p.drawImage(QRect(x, y, scaled.width(), scaled.height()), img)
        p.end()


class SideViewMediaPlayer(QFrame):
    """Low-latency inline preview using hw-accelerated ffmpeg thumbnails instead of live-streaming mpv."""

    media_dropped = Signal(Path)
    _frame_ready_sig = Signal(int, float, object)     # token, pos_sec, Optional[Path]
    _storyboard_ready_sig = Signal(int, object, float)  # token, list[(sec, Path)], duration_sec
    _err_sig = Signal(str)
    _mpv_pos_sig = Signal(float, float)               # position_sec, duration_sec
    _mpv_state_sig = Signal(bool)                     # playing

    def __init__(self, compact: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        mark_alive(self)
        self.setObjectName("MediaPlayerCard")
        self.setAcceptDrops(True)
        self._compact = compact
        self._thumbnails: Optional[ThumbnailCache] = None

        self._qt_player: Any = None
        self._qt_audio: Any = None
        self._qt_video_out: Any = None
        self._video_widget: Any = None
        self._fullscreen = False
        self._label_locked = False  # set once the in-app player owns the surface
        # Playback preferences (filled from settings by apply_prefs)
        self._pref_autoplay = False
        self._stop_on_leave = True
        self._pref_preview_mpv = False
        self._video_engine = "ffmpeg"
        self._pv_fps = 20
        self._pv_width = 640
        self._pv_hw = True
        self._stream: Any = None
        self._stream_pos = 0.0
        self._pref_mpv_cap = True
        self._pref_loop = False
        self._pref_volume = 75
        self._pref_muted = False
        self._pref_backend = "auto"
        self._pref_subtitles = True
        self._pref_play_siblings = True
        self._pref_speed = 1.0
        self._mpv: Optional[MpvPlayback] = None
        self._subtitles: list[Path] = []
        self._siblings: list[Path] = []
        self._sub_idx = 0
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.destroyed.connect(self._on_destroyed)

        self._seeking = False
        self._playing = False
        self._muted = False
        self._load_token = 0
        self._scrub_seq = 0
        self._current_path: Optional[Path] = None
        self._is_video = False
        self._duration_sec = 0.0
        self._duration_ms = 0
        self._current_pos_ms = 0
        self._storyboard: list[tuple[float, Path]] = []
        self._storyboard_idx = 0

        self._frame_ready_sig.connect(self._on_frame_ready)
        self._storyboard_ready_sig.connect(self._on_storyboard_ready)
        self._err_sig.connect(self._on_backend_error)
        self._mpv_pos_sig.connect(self._on_mpv_position)
        self._mpv_state_sig.connect(self._on_mpv_state)

        # Debounced seek extraction timer (prevents spawning multiple ffmpeg processes while dragging)
        self._seek_debounce = QTimer(self)
        self._seek_debounce.setSingleShot(True)
        self._seek_debounce.setInterval(120)
        self._seek_debounce.timeout.connect(self._dispatch_seek_frame)

        # Light keyframe slideshow timer (active ONLY when playing video thumbnail preview)
        self._cycle_timer = QTimer(self)
        self._cycle_timer.setInterval(900)
        self._cycle_timer.timeout.connect(self._advance_storyboard_frame)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)

        # Header showing hardware-accelerated ffmpeg status + explicit external open
        head = QHBoxLayout()
        head.setSpacing(6)
        self._backend_lbl = QLabel("ffmpeg · hw-accel thumbnails")
        self._backend_lbl.setObjectName("MutedLabel")
        self._backend_lbl.setStyleSheet("font-size: 7.5pt; font-weight: 700;")
        self._btn_external = QPushButton("↗ Open Player")
        self._btn_external.setObjectName("GhostButton")
        self._btn_external.setStyleSheet("font-size: 7.5pt; padding: 1px 6px;")
        self._btn_external.setToolTip("Launch file in default external desktop media player")
        self._btn_external.clicked.connect(self._launch_external_player)
        head.addWidget(self._backend_lbl)
        head.addStretch(1)
        head.addWidget(self._btn_external)
        lay.addLayout(head)

        # Crisp keyframe / cover preview surface (zero live-stream GPU overhead)
        self._frame_lbl = QLabel("Thumbnail preview")
        self._frame_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._frame_lbl.setMinimumHeight(130 if compact else 240)
        self._frame_lbl.setStyleSheet("background-color: #090d14; border-radius: 6px; padding: 4px;")
        self._frame_lbl.hide()
        lay.addWidget(self._frame_lbl)

        # Clickable 5-frame storyboard strip (video keyframes)
        self._strip_row = QHBoxLayout()
        self._strip_row.setSpacing(4)
        self._strip_host = QWidget(self)
        self._strip_host.setLayout(self._strip_row)
        self._strip_host.hide()
        lay.addWidget(self._strip_host)

        self._status_lbl = QLabel("")
        self._status_lbl.setObjectName("MutedLabel")
        self._status_lbl.setWordWrap(True)
        self._status_lbl.hide()
        lay.addWidget(self._status_lbl)

        # Seek bar + timestamp
        seek_row = QHBoxLayout()
        seek_row.setSpacing(6)
        self._seek_slider = QSlider(Qt.Orientation.Horizontal)
        self._seek_slider.setRange(0, 0)
        self._seek_slider.sliderPressed.connect(self._on_seek_start)
        self._seek_slider.sliderReleased.connect(self._on_seek_end)
        self._seek_slider.sliderMoved.connect(self._on_seek_preview)

        self._time_lbl = QLabel("00:00 / 00:00")
        self._time_lbl.setObjectName("SecondaryLabel")
        self._time_lbl.setStyleSheet("font-size: 8pt;")

        seek_row.addWidget(self._seek_slider, 1)
        seek_row.addWidget(self._time_lbl)
        lay.addLayout(seek_row)

        # Transport, speed & volume row (speed controls keyframe step rate / audio playback rate)
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(4)

        self._btn_play = QPushButton("▶")
        self._btn_play.setObjectName("PrimaryButton")
        self._btn_play.setFixedWidth(34)
        self._btn_play.setToolTip("Play / Pause thumbnail cycle (Video) or Audio")
        self._btn_play.clicked.connect(self.toggle_play)

        self._btn_stop = QPushButton(glyph("stop", "Stop"))
        _set_symbol(self._btn_stop, "stop", glyph("stop", "Stop"))
        self._btn_stop.setObjectName("GhostButton")
        self._btn_stop.setMinimumHeight(24)
        self._btn_stop.setToolTip("Stop preview")
        self._btn_stop.clicked.connect(self.stop_playback)

        self._speed_combo = QComboBox()
        self._speed_combo.addItems(["0.75x", "1.0x", "1.25x", "1.5x", "2.0x"])
        self._speed_combo.setCurrentText("1.0x")
        self._speed_combo.setMinimumWidth(64)
        self._speed_combo.setMaximumWidth(76)
        self._speed_combo.setToolTip("Preview Speed")
        self._speed_combo.currentTextChanged.connect(self._on_speed_changed)

        self._btn_mute = QPushButton(glyph("volume", "Vol"))
        _set_symbol(self._btn_mute, "volume", glyph("volume", "Vol"))
        self._btn_mute.setObjectName("GhostButton")

        self._btn_mute.setToolTip("Mute / Unmute Audio")
        self._btn_mute.clicked.connect(self._toggle_mute)

        self._vol_slider = QSlider(Qt.Orientation.Horizontal)
        self._vol_slider.setRange(0, 100)
        self._vol_slider.setValue(75)
        self._vol_slider.setMaximumWidth(72 if compact else 105)
        self._vol_slider.setToolTip("Audio Volume")
        self._vol_slider.valueChanged.connect(self._on_volume_changed)

        self._btn_loop = QPushButton(glyph("loop", "Loop"))
        _set_symbol(self._btn_loop, "loop", glyph("loop", "Loop"))
        self._btn_loop.setObjectName("GhostButton")
        self._btn_loop.setCheckable(True)

        self._btn_loop.setToolTip("Loop playback")
        self._btn_loop.toggled.connect(self._on_loop_toggled)

        self._btn_full = QPushButton(glyph("fullscreen", "Full"))
        _set_symbol(self._btn_full, "fullscreen", glyph("fullscreen", "Full"))
        self._btn_full.setObjectName("GhostButton")

        self._btn_full.setToolTip("Fullscreen (F, Esc to leave)")
        self._btn_full.clicked.connect(self.toggle_fullscreen)

        self._btn_prev = QPushButton(glyph("prev", "Prev"))
        _set_symbol(self._btn_prev, "prev", glyph("prev", "Prev"))
        self._btn_prev.setObjectName("GhostButton")
        self._btn_prev.setToolTip("Play the previous file in this folder")
        self._btn_prev.clicked.connect(lambda: self.play_sibling(-1))

        self._btn_next = QPushButton(glyph("next", "Next"))
        _set_symbol(self._btn_next, "next", glyph("next", "Next"))
        self._btn_next.setObjectName("GhostButton")
        self._btn_next.setToolTip("Play the next file in this folder")
        self._btn_next.clicked.connect(lambda: self.play_sibling(1))

        ctrl_row.addWidget(self._btn_prev)
        ctrl_row.addWidget(self._btn_play)
        ctrl_row.addWidget(self._btn_next)
        ctrl_row.addWidget(self._btn_stop)
        ctrl_row.addWidget(self._btn_loop)
        ctrl_row.addWidget(self._speed_combo)
        ctrl_row.addStretch(1)

        # Volume and fullscreen sit on their own row so text labels never squeeze.
        ctrl_row2 = QHBoxLayout()
        ctrl_row2.setSpacing(4)
        self._btn_subs = QPushButton("CC")
        self._btn_subs.setObjectName("GhostButton")
        self._btn_subs.setToolTip("Subtitles found next to this file (needs mpv to show)")
        self._btn_subs.clicked.connect(self.cycle_subtitles)

        ctrl_row2.addWidget(self._btn_mute)
        ctrl_row2.addWidget(self._btn_subs)
        ctrl_row2.addWidget(self._vol_slider, 1)
        ctrl_row2.addWidget(self._btn_full)

        ctrl_box = QVBoxLayout()
        ctrl_box.setSpacing(4)
        ctrl_box.addLayout(ctrl_row)
        ctrl_box.addLayout(ctrl_row2)
        lay.addLayout(ctrl_box)
        for _btn in (self._btn_prev, self._btn_play, self._btn_next, self._btn_stop,
                     self._btn_loop, self._btn_mute, self._btn_subs, self._btn_full):
            self._fit_button(_btn)
        self._set_play_label(False)

    def _fit_button(self, button: Any, minimum: int = 46) -> None:
        """Icon buttons stay square; text buttons get room for their words."""
        if use_nerd():
            button.setMinimumWidth(30)
            button.setMaximumWidth(30)
            return
        button.setMaximumWidth(220)
        hint = button.sizeHint().width()
        metrics = button.fontMetrics().horizontalAdvance(button.text()) + 22
        width = max(minimum, hint, metrics)
        button.setMinimumWidth(width)
        button.setMaximumWidth(width + 6)

    def _engine(self) -> str:
        """The engine that really plays here. Previews use ffmpeg stills and QtMultimedia unless mpv is allowed."""
        eng = resolve_backend(self._pref_backend)
        if eng == "mpv" and not self._pref_preview_mpv:
            return "qt"
        return eng

    def release_mpv(self) -> None:
        """Give up this player's mpv session (another player needs the one allowed session of its kind)."""
        if self._mpv is not None:
            try:
                self._mpv.stop()
                self._mpv.release()
            except Exception:
                pass
            self._mpv = None
            self._playing = False
            self._set_play_label(False)

    def pause_for_other(self) -> None:
        """Another player started: stop this one."""
        self.pause_playback()

    def _set_play_label(self, playing: bool) -> None:
        if playing:
            from nookfm.previews import playback_hub

            playback_hub.claim(self)
        self._btn_play.setText(glyph("pause", "Pause") if playing else glyph("play", "Play"))
        _set_symbol(self._btn_play, "pause" if playing else "play",
                    glyph("pause", "Pause") if playing else glyph("play", "Play"))
        self._fit_button(self._btn_play, minimum=54 if not use_nerd() else 30)

    def apply_prefs(
        self,
        *,
        autoplay: Optional[bool] = None,
        stop_on_leave: Optional[bool] = None,
        preview_mpv: Optional[bool] = None,
        video_engine: Optional[str] = None,
        preview_fps: Optional[int] = None,
        preview_width: Optional[int] = None,
        hwdecode: Optional[bool] = None,
        mpv_cap: Optional[bool] = None,
        loop: Optional[bool] = None,
        volume: Optional[int] = None,
        muted: Optional[bool] = None,
        backend: Optional[str] = None,
        subtitles: Optional[bool] = None,
        play_siblings: Optional[bool] = None,
        speed: Optional[float] = None,
    ) -> None:
        """Apply playback settings (media.* in the config) to this player."""
        if autoplay is not None:
            self._pref_autoplay = bool(autoplay)
        if stop_on_leave is not None:
            self._stop_on_leave = bool(stop_on_leave)
        if preview_mpv is not None:
            self._pref_preview_mpv = bool(preview_mpv)
        if video_engine is not None:
            self._video_engine = "qt" if str(video_engine) == "qt" else "ffmpeg"
        if preview_fps is not None:
            self._pv_fps = max(5, min(60, int(preview_fps)))
            VideoSurface.max_fps = self._pv_fps
        if preview_width is not None:
            self._pv_width = max(240, min(1280, int(preview_width)))
        if hwdecode is not None:
            self._pv_hw = bool(hwdecode)
        if mpv_cap is not None:
            self._pref_mpv_cap = bool(mpv_cap)
        if loop is not None:
            self._pref_loop = bool(loop)
            self._btn_loop.blockSignals(True)
            self._btn_loop.setChecked(self._pref_loop)
            self._btn_loop.blockSignals(False)
            self._apply_loop_to_player()
        if volume is not None:
            self._pref_volume = max(0, min(100, int(volume)))
            self._vol_slider.blockSignals(True)
            self._vol_slider.setValue(self._pref_volume)
            self._vol_slider.blockSignals(False)
            if self._qt_audio is not None:
                self._qt_audio.setVolume(self._pref_volume / 100.0)
        if muted is not None:
            self._pref_muted = bool(muted)
            self._muted = self._pref_muted
            self._btn_mute.setText(glyph("mute", "Mute") if self._muted else glyph("volume", "Vol"))
            _set_symbol(self._btn_mute, "mute" if self._muted else "volume",
                        glyph("mute", "Mute") if self._muted else glyph("volume", "Vol"))
            self._fit_button(self._btn_mute)
            if self._qt_audio is not None:
                self._qt_audio.setMuted(self._muted)
        if backend is not None:
            self._pref_backend = str(backend or "auto")
        if subtitles is not None:
            self._pref_subtitles = bool(subtitles)
        if play_siblings is not None:
            self._pref_play_siblings = bool(play_siblings)
            self._update_sibling_buttons()
        if speed is not None:
            self._pref_speed = max(0.25, min(4.0, float(speed)))
            text = f"{self._pref_speed:.2f}".rstrip("0").rstrip(".") + "x"
            if text in [self._speed_combo.itemText(i) for i in range(self._speed_combo.count())]:
                self._speed_combo.setCurrentText(text)

    def _apply_loop_to_player(self) -> None:
        if self._mpv is not None:
            self._mpv.set_loop(self._pref_loop)
        if self._qt_player is None:
            return
        try:
            from PySide6.QtMultimedia import QMediaPlayer

            loops = QMediaPlayer.Loops.Infinite if self._pref_loop else QMediaPlayer.Loops.Once
            self._qt_player.setLoops(loops)
        except Exception:
            pass

    def _on_loop_toggled(self, checked: bool) -> None:
        self._pref_loop = bool(checked)
        self._apply_loop_to_player()

    def _ensure_video_widget(self) -> Any:
        """Create (once) the surface that shows live video frames."""
        if self._video_widget is not None:
            return self._video_widget
        try:
            widget = VideoSurface(self)
            widget.setMinimumHeight(140 if self._compact else 260)
            widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
            # place it directly under the thumbnail label, inside the same layout
            lay = self.layout()
            idx = lay.indexOf(self._frame_lbl)
            lay.insertWidget(idx if idx >= 0 else 1, widget)
            widget.hide()
            self._video_widget = widget
            return widget
        except Exception as exc:
            self._err_sig.emit(f"In-app video unavailable ({exc.__class__.__name__}); use ↗ Open Player.")
            return None

    def toggle_fullscreen(self) -> None:
        widget = self._video_widget
        if widget is None or not widget.isVisible():
            # nothing playing video: fall back to the window that hosts us
            win = self.window()
            if win is None:
                return
            if win.isFullScreen():
                win.showNormal()
                self._fullscreen = False
            else:
                win.showFullScreen()
                self._fullscreen = True
            return
        if widget.isFullScreen():
            widget.setFullScreen(False)
            self._fullscreen = False
        else:
            widget.setFullScreen(True)
            self._fullscreen = True
            widget.setFocus()

    def keyPressEvent(self, event: Any) -> None:  # noqa: N802 (Qt naming)
        key = event.key()
        if key == Qt.Key.Key_Space:
            self.toggle_play()
            event.accept()
            return
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = 5000 if not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 30000
            delta = -step if key == Qt.Key.Key_Left else step
            target = max(0, min(self._duration_ms, self._current_pos_ms + delta))
            self._seek_slider.setValue(target)
            self._on_seek_end()
            event.accept()
            return
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            delta = 5 if key == Qt.Key.Key_Up else -5
            self._vol_slider.setValue(max(0, min(100, self._vol_slider.value() + delta)))
            event.accept()
            return
        if key == Qt.Key.Key_M:
            self._toggle_mute()
            event.accept()
            return
        if key == Qt.Key.Key_F:
            self.toggle_fullscreen()
            event.accept()
            return
        if key == Qt.Key.Key_Escape and self._fullscreen:
            self.toggle_fullscreen()
            event.accept()
            return
        super().keyPressEvent(event)

    def set_thumbnail_cache(self, cache: Optional[ThumbnailCache]) -> None:
        self._thumbnails = cache

    def _launch_external_player(self) -> None:
        if self._current_path is None:
            return
        from nookfm.previews import playback_hub

        playback_hub.stop_all()  # one player at a time: the system player takes over
        self.pause_playback()
        for opener in ("gio", "xdg-open"):
            exe = shutil.which(opener)
            if not exe:
                continue
            args = [exe, "open", str(self._current_path)] if opener == "gio" else [exe, str(self._current_path)]
            try:
                subprocess.Popen(
                    args,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return
            except OSError:
                continue
        self._on_backend_error("No desktop opener (`gio` / `xdg-open`) found.")

    def _video_is_live(self) -> bool:
        """True while the in-app video surface is on screen (thumbnails stay out of its way)."""
        w = self._video_widget
        try:
            return w is not None and w.isVisible()
        except Exception:
            return False

    def _show_frame_pixmap(self, img_path: Optional[Path]) -> None:
        if img_path is None or not img_path.is_file():
            return
        if self._video_is_live():
            return
        pix = QPixmap(str(img_path))
        if pix.isNull():
            return
        max_w = 240 if self._compact else 540
        max_h = 150 if self._compact else 300
        self._frame_lbl.setPixmap(
            pix.scaled(max_w, max_h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        )
        self._frame_lbl.show()

    def _rebuild_strip(self, frames: list[tuple[float, Path]]) -> None:
        while self._strip_row.count():
            it = self._strip_row.takeAt(0)
            if it.widget():
                w = it.widget()
                w.hide()
                w.setParent(None)
                w.deleteLater()
        if len(frames) < 2 or self._video_is_live():
            self._strip_host.hide()
            return
        for ts, thumb_p in frames:
            btn = QPushButton()
            btn.setObjectName("GhostButton")
            btn.setToolTip(f"Jump to {_format_ms(int(ts * 1000))}")
            btn.setStyleSheet("padding: 2px;")
            pix = QPixmap(str(thumb_p))
            if not pix.isNull():
                icon_sz = (40, 26) if self._compact else (84, 50)
                btn.setIcon(QIcon(pix))
                btn.setIconSize(QSize(*icon_sz))
                btn.setFixedSize(icon_sz[0] + 6, icon_sz[1] + 6)
            else:
                btn.setText(_format_ms(int(ts * 1000)))
            btn.clicked.connect(lambda _=False, t=ts, p=thumb_p: self._jump_to_storyboard_frame(t, p))
            self._strip_row.addWidget(btn)
        self._strip_host.show()

    def _jump_to_storyboard_frame(self, sec: float, path: Path) -> None:
        self._show_frame_pixmap(path)
        pos_ms = int(sec * 1000)
        self._current_pos_ms = pos_ms
        self._seek_slider.setValue(pos_ms)
        self._time_lbl.setText(f"{_format_ms(pos_ms)} / {_format_ms(self._duration_ms)}")

    def load_media(
        self,
        path: Path,
        is_video: bool,
        *,
        duration_sec: float = 0.0,
        initial_thumb: Optional[Path] = None,
        thumbnails: Optional[ThumbnailCache] = None,
    ) -> None:
        """Load media with cached hardware-accelerated ffmpeg thumbnails (zero mpv streaming)."""
        if thumbnails is not None:
            self._thumbnails = thumbnails
        self.stop_and_release()
        self._load_token += 1
        token = self._load_token
        self._current_path = path
        self._is_video = is_video
        self._playing = False
        self._storyboard = []
        self._storyboard_idx = 0
        self._current_pos_ms = 0
        self._status_lbl.hide()
        self._strip_host.hide()
        self._subtitles = find_subtitles(path)
        self._sub_idx = 0
        self._siblings = sibling_media(path) if self._pref_play_siblings else [path]
        self._update_sibling_buttons()
        self._update_subtitle_button()
        if self._mpv is not None and not self._mpv.is_loaded(path):
            self._mpv.stop()

        caps = detect_ffmpeg_hwaccel()
        hw_tag = caps.preferred_hwaccel if caps.has_ffmpeg else "static"
        self._label_locked = False
        engine = self._engine()
        if engine == "mpv":
            self._backend_lbl.setText(f"mpv ready · ffmpeg ({hw_tag}) thumbnails")
        elif engine == "external":
            self._backend_lbl.setText("external player")
        else:
            self._backend_lbl.setText(f"ffmpeg ({hw_tag}) · thumbnails")

        self._duration_sec = max(0.0, float(duration_sec))
        self._duration_ms = int(self._duration_sec * 1000)
        self._seek_slider.setRange(0, self._duration_ms)
        self._seek_slider.setValue(0)
        self._time_lbl.setText(f"00:00 / {_format_ms(self._duration_ms)}")
        self._set_play_label(False)

        if initial_thumb and initial_thumb.is_file():
            self._show_frame_pixmap(initial_thumb)
        else:
            self._frame_lbl.hide()

        # Enable controls cleanly without loading any persistent streaming decoder
        self._btn_mute.setEnabled(True)
        self._vol_slider.setEnabled(True)
        self._btn_full.setEnabled(True)
        for w in (self._btn_play, self._btn_stop, self._seek_slider, self._speed_combo, self._btn_external):
            w.setEnabled(True)
        if self._video_widget is not None:
            self._video_widget.hide()
            self._fullscreen = False
        if self._pref_autoplay and not self._pref_backend == "external":
            QTimer.singleShot(0, self.toggle_play)

        if is_video and self._thumbnails is not None and caps.has_ffmpeg:
            self._start_storyboard_worker(token, path, self._duration_sec)
        elif not is_video and self._thumbnails is not None and initial_thumb is None and caps.has_ffmpeg:
            self._start_audio_cover_worker(token, path)

    def _start_audio_cover_worker(self, token: int, path: Path) -> None:
        thumbs = self._thumbnails
        if thumbs is None:
            return
        self_ref = weakref.ref(self)
        size_px = 240 if self._compact else 400

        def _work() -> None:
            owner = self_ref()
            if not is_qt_valid(owner) or owner._load_token != token:
                return
            cover = thumbs.extract_audio_cover(path, size_px=size_px)
            owner = self_ref()
            if is_qt_valid(owner) and owner._load_token == token:
                safe_emit(owner, owner._frame_ready_sig, token, 0.0, cover)

        try:
            _MEDIA_THUMB_POOL.submit(_work)
        except RuntimeError:
            pass

    def _start_storyboard_worker(self, token: int, path: Path, known_dur: float) -> None:
        thumbs = self._thumbnails
        if thumbs is None:
            return
        self_ref = weakref.ref(self)
        size_px = 260 if self._compact else 440

        def _work() -> None:
            owner = self_ref()
            if not is_qt_valid(owner) or owner._load_token != token:
                return
            t0 = time.monotonic()
            dur = known_dur
            if dur <= 0.0:
                info = inspect_media(path)
                dur = float(info.get("duration_seconds", 0.0) or 0.0)
            owner = self_ref()
            if not is_qt_valid(owner) or owner._load_token != token:
                return
            frames = thumbs.generate_video_storyboard(
                path,
                dur,
                count=5,
                size_px=size_px,
            )
            elapsed_ms = (time.monotonic() - t0) * 1000.0
            owner = self_ref()
            if frames and is_qt_valid(owner) and owner._load_token == token:
                safe_emit(owner, owner._storyboard_ready_sig, token, (frames, elapsed_ms), dur)

        try:
            _MEDIA_THUMB_POOL.submit(_work)
        except RuntimeError:
            pass

    def _on_storyboard_ready(self, token: int, payload: object, dur_sec: float) -> None:
        if token != self._load_token or not isinstance(payload, tuple):
            return
        frames, elapsed_ms = payload
        self._storyboard = list(frames)
        if dur_sec > 0 and self._duration_ms == 0:
            self._duration_sec = dur_sec
            self._duration_ms = int(dur_sec * 1000)
            self._seek_slider.setRange(0, self._duration_ms)
            self._time_lbl.setText(f"{_format_ms(self._current_pos_ms)} / {_format_ms(self._duration_ms)}")
        if self._storyboard:
            self._show_frame_pixmap(self._storyboard[0][1])
            self._rebuild_strip(self._storyboard)
            caps = detect_ffmpeg_hwaccel()
            if not self._label_locked:
                self._backend_lbl.setText(
                    f"ffmpeg ({caps.preferred_hwaccel}) · {len(self._storyboard)} frame{'' if len(self._storyboard) == 1 else 's'} ({elapsed_ms:.0f}ms)"
                )

    def _on_frame_ready(self, token: int, pos_sec: float, thumb_path: object) -> None:
        if token != self._load_token:
            return
        if isinstance(thumb_path, Path) and thumb_path.is_file():
            self._show_frame_pixmap(thumb_path)
            pos_ms = int(pos_sec * 1000)
            if not self._seeking:
                self._current_pos_ms = pos_ms
                self._seek_slider.setValue(pos_ms)
                self._time_lbl.setText(f"{_format_ms(pos_ms)} / {_format_ms(self._duration_ms)}")

    def _advance_storyboard_frame(self) -> None:
        if not self._storyboard or not self._playing:
            self._cycle_timer.stop()
            return
        self._storyboard_idx = (self._storyboard_idx + 1) % len(self._storyboard)
        ts, thumb_p = self._storyboard[self._storyboard_idx]
        self._jump_to_storyboard_frame(ts, thumb_p)

    def _init_qt_media(self, with_video: bool = False) -> bool:
        """Create the QtMultimedia player (audio always, video output on request)."""
        if self._qt_player is not None:
            if with_video and self._qt_video_out is None:
                widget = self._ensure_video_widget()
                if widget is not None:
                    try:
                        self._qt_player.setVideoSink(widget.sink)
                        self._qt_video_out = widget
                    except Exception:
                        return False
            return True
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

            player = QMediaPlayer(self)
            audio = QAudioOutput(self)
            audio.setVolume(self._vol_slider.value() / 100.0)
            audio.setMuted(self._muted)
            player.setAudioOutput(audio)
            player.positionChanged.connect(self._on_qt_position)
            player.durationChanged.connect(self._on_qt_duration)
            player.playbackStateChanged.connect(self._on_qt_state)
            player.errorOccurred.connect(self._on_qt_error)
            if with_video:
                widget = self._ensure_video_widget()
                if widget is None:
                    return False
                player.setVideoSink(widget.sink)
                self._qt_video_out = widget
            self._qt_player = player
            self._qt_audio = audio
            self._apply_loop_to_player()
            return True
        except Exception as exc:
            self._err_sig.emit(f"Media playback unavailable ({exc.__class__.__name__}); use ↗ Open Player.")
            return False

    def _init_qt_audio_only(self) -> bool:
        return self._init_qt_media(with_video=False)

    def _on_qt_error(self, *_args: Any) -> None:
        msg = ""
        try:
            msg = self._qt_player.errorString() if self._qt_player is not None else ""
        except Exception:
            msg = ""
        self._status_lbl.setText(f"In-app playback failed{(': ' + msg) if msg else ''}. Use ↗ Open Player.")
        self._status_lbl.show()
        self._set_play_label(False)

    def toggle_play(self) -> None:
        if self._current_path is None:
            return
        if self._is_video:
            if self._pref_backend == "external":
                self._launch_external_player()
                return
            if self._engine() == "mpv" and self._pref_backend == "mpv" and can_embed_video():
                if self._mpv is not None and self._mpv.is_loaded(self._current_path):
                    playing = self._mpv.toggle_paused()
                    self._playing = playing
                    self._set_play_label(playing)
                    return
                if self._start_mpv(with_video=True):
                    return
            use_pipe = self._video_engine == "ffmpeg" and ffmpeg_available()
            if self._init_qt_media(with_video=not use_pipe) and self._qt_player is not None:
                from PySide6.QtMultimedia import QMediaPlayer

                if use_pipe:
                    self._attach_stream()
                if self._qt_player.source().isEmpty():
                    self._qt_player.setSource(QUrl.fromLocalFile(str(self._current_path)))
                self._backend_lbl.setText("in-app player · ffmpeg frames" if use_pipe else "in-app player · QtMultimedia")
                self._label_locked = True
                widget = self._ensure_video_widget() if use_pipe else self._video_widget
                if widget is not None:
                    widget.show()
                    self._frame_lbl.hide()
                    self._strip_host.hide()
                if self._qt_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                    self._qt_player.pause()
                else:
                    self._qt_player.play()
                return
            # QtMultimedia refused: fall back to the keyframe slideshow
            self._playing = not self._playing
            self._set_play_label(self._playing)
            if self._playing:
                self._update_cycle_interval()
                if not self._storyboard:
                    self._dispatch_seek_frame()
                else:
                    self._cycle_timer.start()
            else:
                self._cycle_timer.stop()
            return

        # Audio file lightweight playback
        if self._engine() == "mpv":
            if self._mpv is not None and self._mpv.is_loaded(self._current_path):
                playing = self._mpv.toggle_paused()
                self._playing = playing
                self._set_play_label(playing)
                return
            if self._start_mpv(with_video=False):
                return
        if self._init_qt_audio_only() and self._qt_player is not None:
            from PySide6.QtMultimedia import QMediaPlayer

            if self._qt_player.source().isEmpty():
                self._qt_player.setSource(QUrl.fromLocalFile(str(self._current_path)))
            self._backend_lbl.setText("in-app player · QtMultimedia")
            self._label_locked = True
            if self._qt_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
                self._qt_player.pause()
            else:
                self._qt_player.play()

    def _current_speed(self) -> float:
        try:
            return float(self._speed_combo.currentText().rstrip("x"))
        except ValueError:
            return self._pref_speed or 1.0

    def _ensure_mpv(self, with_video: bool) -> Optional[MpvPlayback]:
        """One mpv engine per player, rebuilt when it has to switch to a video surface."""
        if self._mpv is not None:
            if self._mpv.video_mode == bool(with_video) or not with_video:
                return self._mpv
            self._mpv.release()
            self._mpv = None
        if self._pref_mpv_cap:
            kind = "video" if with_video else "audio"
            other = _MPV_OWNERS.get(kind)
            other = other() if other is not None else None
            if other is not None and other is not self:
                other.release_mpv()  # reuse: at most one audio and one video mpv in the whole app
            _MPV_OWNERS[kind] = weakref.ref(self)
        win_id: Optional[int] = None
        if with_video:
            widget = self._ensure_video_widget()
            if widget is not None:
                try:
                    win_id = int(widget.winId())
                except Exception:
                    win_id = None
        self._mpv = MpvPlayback(
            win_id=win_id,
            on_position=lambda pos, dur: safe_emit(self, self._mpv_pos_sig, float(pos), float(dur)),
            on_state=lambda playing: safe_emit(self, self._mpv_state_sig, bool(playing)),
            on_error=lambda msg: safe_emit(self, self._err_sig, str(msg)),
        )
        return self._mpv

    def _start_mpv(self, with_video: bool) -> bool:
        """Play through mpv; False means the caller should fall back to QtMultimedia."""
        if self._current_path is None:
            return False
        if with_video and not can_embed_video():
            return False  # mpv would open its own window next to the preview
        engine = self._ensure_mpv(with_video)
        if engine is None or not engine.available:
            return False
        subs = self._subtitles if self._pref_subtitles else []
        ok = engine.load(
            self._current_path,
            is_video=with_video,
            start_paused=True,
            subtitles=subs,
            loop=self._pref_loop,
            volume=self._vol_slider.value(),
            muted=self._muted,
            speed=self._current_speed(),
        )
        if not ok:
            return False
        self._backend_lbl.setText(f"in-app player · {engine.kind}")
        self._label_locked = True
        if with_video and self._video_widget is not None:
            self._video_widget.show()
            self._frame_lbl.hide()
            self._strip_host.hide()
        engine.set_paused(False)
        self._playing = True
        self._set_play_label(True)
        if subs:
            self._status_lbl.setText(f"Playing with {engine.kind} · {len(subs)} subtitle file(s) loaded")
            self._status_lbl.show()
        return True

    def play_sibling(self, delta: int) -> None:
        """Step to the previous (-1) or next (+1) playable file in this folder."""
        if self._current_path is None or len(self._siblings) < 2:
            return
        try:
            idx = self._siblings.index(self._current_path)
        except ValueError:
            idx = 0
        self.open_sibling(self._siblings[(idx + delta) % len(self._siblings)])

    def open_sibling(self, path: Path) -> None:
        """Load another file into this same player and keep playing if it was playing."""
        was_playing = bool(self._playing)
        duration = 0.0
        try:
            info = inspect_media(path)
            duration = float(info.get("duration_seconds", 0.0) or 0.0)
        except Exception:
            duration = 0.0
        self.load_media(
            path,
            is_video=is_video_path(path),
            duration_sec=duration,
            thumbnails=self._thumbnails,
        )
        if was_playing or self._pref_autoplay:
            self.toggle_play()

    def cycle_subtitles(self) -> None:
        """Off, then each subtitle file found beside the media, then off again."""
        if not self._subtitles:
            self._status_lbl.setText("No subtitles next to this file (.srt, .vtt, .ass).")
            self._status_lbl.show()
            return
        if self._mpv is None:
            self._status_lbl.setText("Subtitles need mpv. Choose mpv under Media playback in Settings.")
            self._status_lbl.show()
            return
        self._sub_idx = (self._sub_idx + 1) % (len(self._subtitles) + 1)
        self._mpv.clear_subtitles()
        if self._sub_idx == 0:
            self._status_lbl.setText("Subtitles off")
        else:
            sub_path = self._subtitles[self._sub_idx - 1]
            self._mpv.add_subtitles([sub_path])
            self._status_lbl.setText(f"Subtitles: {sub_path.name}")
        self._status_lbl.show()
        self._update_subtitle_button()

    def _update_sibling_buttons(self) -> None:
        can_step = self._pref_play_siblings and len(self._siblings) > 1
        for btn in (getattr(self, "_btn_prev", None), getattr(self, "_btn_next", None)):
            if btn is not None:
                btn.setEnabled(bool(can_step))

    def _update_subtitle_button(self) -> None:
        btn = getattr(self, "_btn_subs", None)
        if btn is None:
            return
        count = len(self._subtitles)
        btn.setText("CC" if not count else f"CC {count}")
        btn.setEnabled(count > 0)
        btn.setToolTip(
            f"{count} subtitle file(s) beside this media" if count
            else "No subtitle file beside this media"
        )

    def _on_mpv_position(self, pos_sec: float, dur_sec: float) -> None:
        if dur_sec > 0:
            dur_ms = int(dur_sec * 1000)
            if dur_ms != self._duration_ms:
                self._duration_ms = dur_ms
                self._duration_sec = dur_sec
                self._seek_slider.setRange(0, dur_ms)
        if not self._seeking:
            pos_ms = int(max(0.0, pos_sec) * 1000)
            self._current_pos_ms = pos_ms
            self._seek_slider.setValue(min(pos_ms, self._seek_slider.maximum()))
            self._time_lbl.setText(f"{_format_ms(pos_ms)} / {_format_ms(self._duration_ms)}")

    def _on_mpv_state(self, playing: bool) -> None:
        self._playing = bool(playing)
        self._set_play_label(self._playing)

    def is_playing(self) -> bool:
        return bool(self._playing)

    def pause_playback(self) -> None:
        """Stop whatever this panel is playing right now (no player process or audio is left behind)."""
        if not self._playing and self._mpv is None and self._qt_player is None:
            return
        self.stop_playback()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        if getattr(self, "_stop_on_leave", True) and self._playing:
            self.stop_playback()

    def stop_playback(self) -> None:
        self._playing = False
        self._cycle_timer.stop()
        self._set_play_label(False)
        if self._mpv is not None:
            self._mpv.stop()
        if self._qt_player is not None:
            try:
                self._qt_player.stop()
            except Exception:
                pass
        self._current_pos_ms = 0
        self._seek_slider.setValue(0)
        self._time_lbl.setText(f"00:00 / {_format_ms(self._duration_ms)}")
        if self._video_widget is not None and self._video_widget.isVisible():
            self._video_widget.hide()
            self._frame_lbl.show()
        if self._storyboard:
            self._storyboard_idx = 0
            self._show_frame_pixmap(self._storyboard[0][1])

    def apply_look(self, config) -> None:
        """Take the player card's look from the registry and match the theme palette."""
        from nookfm.design.parts import atlas_qss_for, part_style, set_style_if_changed

        if part_style(config, "media") == "atlas":
            set_style_if_changed(self, atlas_qss_for(config, "media"))
        else:
            set_style_if_changed(self, "")
        style = self.style()
        style.unpolish(self)
        style.polish(self)

    def _on_destroyed(self, *_args: Any) -> None:
        mark_destroyed(self)
        self.stop_and_release(release_audio=True)

    def _release_qt_audio(self) -> None:
        player = self._qt_player
        audio = self._qt_audio
        self._qt_player = None
        self._qt_audio = None
        self._qt_video_out = None
        if player is not None:
            try:
                player.stop()
                player.setSource(QUrl())
                player.setVideoSink(None)
                player.setAudioOutput(None)
                player.deleteLater()
            except Exception:
                pass
        if audio is not None:
            try:
                audio.deleteLater()
            except Exception:
                pass

    def stop_and_release(self, *, release_audio: bool = False) -> None:
        """Stop timers/decoders and clear pending worker tokens immediately."""
        self._load_token += 1
        self._scrub_seq += 1
        try:
            self._seek_debounce.stop()
            self._cycle_timer.stop()
        except Exception:
            pass
        self._playing = False
        if self._stream is not None:
            self._stream.stop()
        if self._mpv is not None:
            try:
                self._mpv.stop()
            except Exception:
                pass
            if release_audio:
                self._mpv.release()
                self._mpv = None
        if release_audio:
            self._release_qt_audio()
        elif self._qt_player is not None:
            try:
                self._qt_player.stop()
                self._qt_player.setSource(QUrl())
            except Exception:
                pass
        self._storyboard.clear()
        if is_qt_valid(self):
            self._frame_lbl.hide()
            self._strip_host.hide()
            if self._video_widget is not None:
                try:
                    self._video_widget.hide()
                except Exception:
                    pass
            self._set_play_label(False)
        self._current_path = None

    def _toggle_mute(self) -> None:
        self._muted = not self._muted
        if self._mpv is not None:
            self._mpv.set_muted(self._muted)
        if self._qt_audio is not None:
            self._qt_audio.setMuted(self._muted)
        self._btn_mute.setText(glyph("mute", "Mute") if self._muted else glyph("volume", "Vol"))
        self._fit_button(self._btn_mute)

    def _on_volume_changed(self, value: int) -> None:
        if self._mpv is not None:
            self._mpv.set_volume(value)
        if self._qt_audio is not None:
            self._qt_audio.setVolume(max(0.0, min(1.0, value / 100.0)))
        if value == 0 and not self._muted:
            self._btn_mute.setText(glyph("mute", "Mute"))
            self._fit_button(self._btn_mute)
        elif value > 0 and not self._muted:
            self._btn_mute.setText(glyph("volume", "Vol"))
            self._fit_button(self._btn_mute)

    def _update_cycle_interval(self) -> None:
        try:
            speed = float(self._speed_combo.currentText().rstrip("x"))
        except ValueError:
            speed = 1.0
        self._cycle_timer.setInterval(max(280, int(900 / max(0.25, speed))))

    def _on_speed_changed(self, text: str) -> None:
        try:
            speed = float(text.rstrip("x"))
        except ValueError:
            speed = 1.0
        self._update_cycle_interval()
        if self._mpv is not None:
            self._mpv.set_speed(speed)
        if self._qt_player is not None:
            self._qt_player.setPlaybackRate(speed)

    def _on_seek_start(self) -> None:
        self._seeking = True

    def _on_seek_preview(self, pos_ms: int) -> None:
        self._time_lbl.setText(f"{_format_ms(pos_ms)} / {_format_ms(self._duration_ms)}")
        if self._is_video:
            self._seek_debounce.start()

    def _on_seek_end(self) -> None:
        self._seeking = False
        pos_ms = self._seek_slider.value()
        self._current_pos_ms = pos_ms
        if self._mpv is not None:
            self._seek_debounce.stop()
            self._mpv.seek(pos_ms / 1000.0)
        elif self._qt_player is not None:
            self._seek_debounce.stop()
            self._qt_player.setPosition(pos_ms)
            if self._stream is not None and self._playing:
                self._stream_pos = -99.0  # force a restart at the new position
                self._stream_state(True, False)
        elif self._is_video:
            self._seek_debounce.stop()
            self._dispatch_seek_frame()

    def _dispatch_seek_frame(self) -> None:
        if not self._is_video or self._current_path is None or self._thumbnails is None:
            return
        pos_sec = max(0.0, self._seek_slider.value() / 1000.0)
        token = self._load_token
        self._scrub_seq += 1
        seq = self._scrub_seq
        path = self._current_path
        thumbs = self._thumbnails
        size_px = 260 if self._compact else 460
        self_ref = weakref.ref(self)

        def _work() -> None:
            owner = self_ref()
            if not is_qt_valid(owner) or seq != owner._scrub_seq or token != owner._load_token:
                return
            frame = thumbs.extract_video_frame_at(path, pos_sec, size_px=size_px)
            owner = self_ref()
            if is_qt_valid(owner) and seq == owner._scrub_seq and token == owner._load_token:
                safe_emit(owner, owner._frame_ready_sig, token, pos_sec, frame)

        try:
            _MEDIA_THUMB_POOL.submit(_work)
        except RuntimeError:
            pass

    def _on_qt_position(self, pos_ms: int) -> None:
        if not self._seeking:
            self._current_pos_ms = pos_ms
            self._seek_slider.setValue(pos_ms)
            self._time_lbl.setText(f"{_format_ms(pos_ms)} / {_format_ms(self._duration_ms)}")

    def _on_qt_duration(self, dur_ms: int) -> None:
        self._duration_ms = max(0, dur_ms)
        self._duration_sec = self._duration_ms / 1000.0
        self._seek_slider.setRange(0, self._duration_ms)
        self._time_lbl.setText(f"{_format_ms(self._seek_slider.value())} / {_format_ms(self._duration_ms)}")

    # ---- ffmpeg frame pipe (video picture); QtMultimedia then only plays the sound ----
    def _attach_stream(self) -> None:
        if self._stream is not None:
            return
        self._stream = FrameStream(self)
        widget = self._ensure_video_widget()
        if widget is not None:
            widget.smooth = True
            self._stream.frame_ready.connect(widget.set_image)
        self._stream.failed.connect(self._on_stream_failed)

    def _on_stream_failed(self, msg: str) -> None:
        """ffmpeg could not give frames: switch this player to the QtMultimedia picture."""
        self._video_engine = "qt"
        self._status_lbl.setText("ffmpeg preview failed, using the built-in video path")
        self._status_lbl.show()
        if self._stream is not None:
            self._stream.stop()
        if self._qt_player is not None and self._video_widget is not None and self._qt_video_out is None:
            try:
                self._qt_player.setVideoSink(self._video_widget.sink)
                self._qt_video_out = self._video_widget
                self._video_widget.smooth = False
            except Exception:
                pass

    def _stream_state(self, playing: bool, paused: bool) -> None:
        st = self._stream
        if st is None or self._video_engine != "ffmpeg":
            return
        if playing:
            pos = (self._qt_player.position() / 1000.0) if self._qt_player is not None else 0.0
            if st.is_running() and abs(pos - self._stream_pos) < 0.6:
                st.resume()
            else:
                self._stream_pos = pos
                st.start(self._current_path, pos, width=self._pv_width, fps=self._pv_fps, hwdecode=self._pv_hw)
        elif paused:
            st.pause()
        else:
            st.stop()

    def _on_qt_state(self, state: Any) -> None:
        try:
            from PySide6.QtMultimedia import QMediaPlayer

            playing = state == QMediaPlayer.PlaybackState.PlayingState
            if self._is_video and self._stream is not None:
                self._stream_state(playing, state == QMediaPlayer.PlaybackState.PausedState)
            self._playing = playing
            self._set_play_label(playing)
        except Exception:
            pass

    def _on_backend_error(self, msg: str) -> None:
        self._status_lbl.setText(msg or "Preview unavailable for this media format.")
        self._status_lbl.show()

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile():
                p = Path(url.toLocalFile())
                if p.is_file():
                    is_vid = p.suffix.lower() in (".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".mpg", ".mpeg")
                    self.load_media(p, is_video=is_vid)
                    self.media_dropped.emit(p)
                    event.acceptProposedAction()
                    return
