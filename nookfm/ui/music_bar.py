"""A persistent music bar: keeps playing while you browse, like a phone's mini player.

The bar owns its own queue and its own QtMultimedia player, so navigating between
folders, switching tabs or opening a preview never stops the music.
"""

from __future__ import annotations

import random
from pathlib import Path
from typing import Iterable, Optional

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.ui.glyphs import glyph
from nookfm.ui.icons import action_icon


def format_clock(ms: int) -> str:
    """mm:ss for a position or duration in milliseconds."""
    total = max(0, int(ms)) // 1000
    return f"{total // 60}:{total % 60:02d}"


class PlayQueue:
    """Track order, shuffle and repeat, kept free of Qt so it can be tested directly."""

    def __init__(self, paths: Optional[Iterable[Path]] = None, shuffle: bool = False, repeat: str = "off") -> None:
        self.tracks: list[Path] = [Path(p) for p in (paths or [])]
        self.index = 0
        self.shuffle = bool(shuffle)
        self.repeat = repeat if repeat in ("off", "all", "one") else "off"
        self._order: list[int] = list(range(len(self.tracks)))
        self._rng = random.Random()
        if self.shuffle:
            self._reshuffle()

    def __len__(self) -> int:
        return len(self.tracks)

    def set_tracks(self, paths: Iterable[Path], start: int = 0) -> None:
        self.tracks = [Path(p) for p in paths]
        self._order = list(range(len(self.tracks)))
        if self.shuffle:
            self._reshuffle(keep=start)
        self.index = max(0, min(start, len(self.tracks) - 1)) if self.tracks else 0

    def enqueue(self, paths: Iterable[Path]) -> int:
        """Add tracks at the end. Returns how many were added (duplicates are kept on purpose)."""
        added = [Path(p) for p in paths]
        if not added:
            return 0
        start = len(self.tracks)
        self.tracks.extend(added)
        self._order.extend(range(start, start + len(added)))
        return len(added)

    def set_shuffle(self, shuffle: bool, keep_current: bool = True) -> None:
        if bool(shuffle) == self.shuffle:
            return
        self.shuffle = bool(shuffle)
        current = self.current()
        self._order = list(range(len(self.tracks)))
        if self.shuffle:
            self._reshuffle(keep=self.index)
        elif keep_current and current is not None:
            self.index = self.tracks.index(current)

    def set_repeat(self, mode: str) -> None:
        if mode in ("off", "all", "one"):
            self.repeat = mode

    def _reshuffle(self, keep: int = 0) -> None:
        order = list(range(len(self.tracks)))
        self._rng.shuffle(order)
        if self.tracks and 0 <= keep < len(order):
            position = order.index(keep) if keep in order else 0
            order.insert(0, order.pop(position))
        self._order = order

    def current(self) -> Optional[Path]:
        if not self.tracks:
            return None
        return self.tracks[self.index]

    def _step(self, delta: int) -> Optional[Path]:
        if not self.tracks:
            return None
        if self.shuffle:
            if self.index in self._order:
                position = self._order.index(self.index)
            else:
                position = 0
            position += delta
            if position >= len(self._order):
                if self.repeat != "all":
                    return None
                position = 0
            if position < 0:
                if self.repeat != "all":
                    return None
                position = len(self._order) - 1
            self.index = self._order[position]
        else:
            position = self.index + delta
            if position >= len(self.tracks):
                if self.repeat != "all":
                    return None
                position = 0
            if position < 0:
                if self.repeat != "all":
                    return None
                position = len(self.tracks) - 1
            self.index = position
        return self.current()

    def next_track(self) -> Optional[Path]:
        if self.repeat == "one":
            return self.current()
        return self._step(1)

    def previous_track(self) -> Optional[Path]:
        return self._step(-1)

    def on_finished(self) -> Optional[Path]:
        """What to play when the current track ends."""
        if self.repeat == "one":
            return self.current()
        return self._step(1)


class MusicBar(QFrame):
    """Bottom bar with cover, title, transport, seek, volume and queue state."""

    track_changed = Signal(str)
    closed = Signal()

    def __init__(self, core: NookCoreApp, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self.setObjectName("MusicBar")
        self._queue = PlayQueue()
        self._player = None
        self._audio = None
        self._seeking = False
        self._cover_thumb: Optional[Path] = None
        self._original_icons: dict[int, object] = {}

        row = QHBoxLayout(self)
        row.setContentsMargins(10, 6, 10, 6)
        row.setSpacing(10)

        self.cover = QLabel()
        self.cover.setFixedSize(40, 40)
        self.cover.setObjectName("MusicBarCover")
        self.cover.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row.addWidget(self.cover)

        info = QVBoxLayout()
        info.setSpacing(0)
        self.title_lbl = QLabel("Nothing playing")
        self.title_lbl.setObjectName("MusicBarTitle")
        self.subtitle_lbl = QLabel("Pick a track from any folder")
        self.subtitle_lbl.setObjectName("MutedLabel")
        info.addWidget(self.title_lbl)
        info.addWidget(self.subtitle_lbl)
        row.addLayout(info, 2)

        self.prev_btn = self._button("prev", "Previous track")
        self.play_btn = self._button("play", "Play")
        self.next_btn = self._button("next", "Next track")
        for btn in (self.prev_btn, self.play_btn, self.next_btn):
            row.addWidget(btn)

        self.position = QSlider(Qt.Orientation.Horizontal)
        self.position.setObjectName("MusicSeek")
        self.position.setRange(0, 1000)
        self.position.setValue(0)
        self.position.sliderPressed.connect(lambda: setattr(self, "_seeking", True))
        self.position.sliderReleased.connect(self._commit_seek)
        self.position.sliderMoved.connect(self._preview_seek)
        row.addWidget(self.position, 3)

        self.time_lbl = QLabel("0:00 / 0:00")
        self.time_lbl.setObjectName("MutedLabel")
        self.time_lbl.setMinimumWidth(80)
        row.addWidget(self.time_lbl)

        self.shuffle_btn = self._button("shuffle", "Shuffle the queue", checkable=True)
        self.repeat_btn = self._button("loop", "Repeat off, all, one", checkable=True)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setFixedWidth(90)
        self.volume.setValue(int(core.config.get("media.volume", 75)))
        self.volume.valueChanged.connect(self._on_volume)
        self.close_btn = self._button("more", "Hide the music bar")
        self.close_btn.setIcon(QIcon())
        self.close_btn.setText("×")
        for widget in (self.shuffle_btn, self.repeat_btn, self.volume, self.close_btn):
            row.addWidget(widget)

        self.prev_btn.clicked.connect(self.previous)
        self.play_btn.clicked.connect(self.toggle_play)
        self.next_btn.clicked.connect(self.next)
        self.shuffle_btn.toggled.connect(self._on_shuffle)
        self.repeat_btn.clicked.connect(self._cycle_repeat)
        self.close_btn.clicked.connect(self.hide_bar)

        self.apply_settings()

    def apply_look(self, config) -> None:
        """Take the bar's look from the registry, and recolor the transport icons to match."""
        from nookfm.design.parts import ATLAS_COLORS, ATLAS_COLORS_DARK, atlas_qss_for, part_style, set_style_if_changed, theme_is_dark, tint_icon

        if part_style(config, "musicbar") == "atlas":
            dark = theme_is_dark(config)
            colors = ATLAS_COLORS_DARK if dark else ATLAS_COLORS
            sheet = atlas_qss_for(config, "musicbar")
            if bool(config.get("design.thick_seek", False)):
                # A fat, easy-to-hit seek bar (Ember's VLC redesign argues thin sliders are hard to use).
                sheet += f"""
                QFrame#MusicBar QSlider#MusicSeek::groove:horizontal {{ height: 12px; border-radius: 6px; background: {colors['hover']}; }}
                QFrame#MusicBar QSlider#MusicSeek::sub-page:horizontal {{ background: {colors['accent']}; border-radius: 6px; }}
                QFrame#MusicBar QSlider#MusicSeek::handle:horizontal {{ width: 18px; margin: -3px 0; border-radius: 9px; background: {colors['text']}; }}
                """
            set_style_if_changed(self, sheet)
            icon_color = colors["text"]
        else:
            set_style_if_changed(self, "")
            icon_color = None
        for btn in (self.prev_btn, self.play_btn, self.next_btn, self.shuffle_btn, self.repeat_btn, self.close_btn):
            icon = btn.icon()
            if icon is None or icon.isNull():
                continue
            key = id(btn)
            if key not in self._original_icons:
                self._original_icons[key] = icon
            original = self._original_icons[key]
            btn.setIcon(tint_icon(original, icon_color, 16) if icon_color else original)
        style = self.style()
        style.unpolish(self)
        style.polish(self)

    # ---- construction helpers --------------------------------------
    def _button(self, action: str, tooltip: str, checkable: bool = False) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName("MusicBarButton")
        btn.setToolTip(tooltip)
        btn.setFixedSize(30, 30)
        btn.setCheckable(checkable)
        icon = action_icon(action, 16)
        if icon is not None and not icon.isNull():
            btn.setIcon(icon)
        else:
            btn.setText({"prev": "⏮", "next": "⏭", "play": "▶", "shuffle": "⤨", "loop": "⟲", "more": "×"}.get(action, action))
        return btn

    # ---- settings --------------------------------------------------
    def apply_settings(self) -> None:
        cfg = self._core.config
        self._queue.set_shuffle(bool(cfg.get("player.shuffle", False)))
        self._queue.set_repeat(str(cfg.get("player.repeat", "off")))
        self.shuffle_btn.blockSignals(True)
        self.shuffle_btn.setChecked(self._queue.shuffle)
        self.shuffle_btn.blockSignals(False)
        self._paint_repeat_button()
        volume = int(cfg.get("media.volume", 75))
        self.volume.setValue(volume)
        if self._audio is not None:
            try:
                self._audio.setVolume(volume / 100.0)
            except Exception:
                pass

    def _paint_repeat_button(self) -> None:
        self.repeat_btn.setChecked(self._queue.repeat != "off")
        self.repeat_btn.setText("1" if self._queue.repeat == "one" else "")

    # ---- queue and playback ----------------------------------------
    def play_paths(self, paths: Iterable[Path], start: int = 0) -> None:
        tracks = [Path(p) for p in paths if Path(p).is_file()]
        if not tracks:
            return
        self._queue.set_tracks(tracks, start)
        self.show()
        self._load_current(autoplay=True)

    def enqueue_paths(self, paths: Iterable[Path]) -> int:
        """Add to the end of the queue; starts playing when nothing is queued yet."""
        tracks = [Path(p) for p in paths if Path(p).is_file()]
        if not tracks:
            return 0
        if len(self._queue) == 0:
            self.play_paths(tracks, 0)
            return len(tracks)
        return self._queue.enqueue(tracks)

    def play_file(self, path: Path, siblings: Optional[Iterable[Path]] = None) -> None:
        """Play one file, with the rest of its folder queued behind it."""
        path = Path(path)
        playlist = [Path(p) for p in (siblings or []) if Path(p).is_file()] or [path]
        start = playlist.index(path) if path in playlist else 0
        self.play_paths(playlist, start)

    def _ensure_player(self) -> bool:
        if self._player is not None:
            return True
        try:
            from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

            self._player = QMediaPlayer(self)
            self._audio = QAudioOutput(self)
            self._player.setAudioOutput(self._audio)
            self._audio.setVolume(self.volume.value() / 100.0)
            self._player.positionChanged.connect(self._on_position)
            self._player.durationChanged.connect(self._on_duration)
            self._player.playbackStateChanged.connect(self._on_state)
            self._player.mediaStatusChanged.connect(self._on_media_status)
            return True
        except Exception as exc:  # QtMultimedia missing or broken
            self._player = None
            self._audio = None
            self.subtitle_lbl.setText(f"Playback unavailable ({exc.__class__.__name__})")
            return False

    def _load_current(self, autoplay: bool) -> None:
        track = self._queue.current()
        if track is None:
            return
        self._update_labels(track)
        self._load_cover(track)
        if not self._ensure_player():
            return
        self._player.setSource(QUrl.fromLocalFile(str(track)))
        self.position.setValue(0)
        self.time_lbl.setText(f"0:00 / {format_clock(self._known_duration(track))}")
        if autoplay:
            self._player.play()
        self.track_changed.emit(str(track))
        self._remember(track)

    def _known_duration(self, track: Path) -> int:
        try:
            from nookfm.previews.video import inspect_media

            info = inspect_media(track)
            return int(float(info.get("duration_seconds", 0.0) or 0.0) * 1000)
        except Exception:
            return 0

    def _update_labels(self, track: Path) -> None:
        title = track.stem
        artist = ""
        try:
            from nookfm.previews.video import inspect_media

            info = inspect_media(track)
            title = str(info.get("title") or title)
            artist = str(info.get("artist") or info.get("album") or "")
        except Exception:
            pass
        self.title_lbl.setText(title)
        self.subtitle_lbl.setText(artist or track.parent.name)

    def _load_cover(self, track: Path) -> None:
        self.cover.clear()
        self.cover.setPixmap(QPixmap())
        self.cover.setText("")
        self.cover.setVisible(False)
        try:
            thumb = self._core.thumbnails.extract_audio_cover(track, 80)
        except Exception:
            thumb = None
        if thumb is not None:
            pix = QPixmap(str(thumb))
            if not pix.isNull():
                self.cover.setPixmap(pix.scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                self.cover.setText("")
                self.cover.setVisible(True)
                self._cover_thumb = thumb

    def toggle_play(self) -> None:
        if self._player is None:
            if self._queue.current() is None:
                return
            self._load_current(autoplay=True)
            return
        from PySide6.QtMultimedia import QMediaPlayer

        if self._player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self._player.pause()
        else:
            self._player.play()

    def next(self) -> None:
        track = self._queue.next_track()
        if track is not None:
            self._load_current(autoplay=True)

    def previous(self) -> None:
        track = self._queue.previous_track()
        if track is not None:
            self._load_current(autoplay=True)

    def stop(self) -> None:
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:
                pass
        self.play_btn.setIcon(action_icon("play", 16) or self.play_btn.icon())
        if action_icon("play", 16) is None:
            self.play_btn.setText("▶")

    def hide_bar(self) -> None:
        self.hide()
        self.closed.emit()

    def shutdown(self) -> None:
        self.stop()
        if self._player is not None:
            try:
                self._player.setSource(QUrl())
            except Exception:
                pass

    def cleanup(self) -> None:
        """Called on window close and app quit so audio never outlives the window."""
        self.shutdown()

    # ---- slots -----------------------------------------------------
    def _on_position(self, position: int) -> None:
        if self._seeking:
            return
        duration = self._player.duration() if self._player is not None else 0
        if duration > 0:
            self.position.setValue(int(position * 1000 / duration))
        self.time_lbl.setText(f"{format_clock(position)} / {format_clock(duration)}")

    def _on_duration(self, duration: int) -> None:
        self.time_lbl.setText(f"{format_clock(self._player.position() if self._player else 0)} / {format_clock(duration)}")

    def pause_for_other(self) -> None:
        """Another player started: pause the bar (the queue and position stay)."""
        if self._player is not None:
            try:
                self._player.pause()
            except Exception:
                pass

    def _on_state(self, state) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        playing = state == QMediaPlayer.PlaybackState.PlayingState
        if playing:
            from nookfm.previews import playback_hub

            playback_hub.claim(self)
        icon = action_icon("pause" if playing else "play", 16)
        if icon is not None and not icon.isNull():
            self.play_btn.setIcon(icon)
            self.play_btn.setText("")
        else:
            self.play_btn.setText(glyph("pause") if playing else glyph("play"))
        self.play_btn.setToolTip("Pause" if playing else "Play")

    def _on_media_status(self, status) -> None:
        from PySide6.QtMultimedia import QMediaPlayer

        if status != QMediaPlayer.MediaStatus.EndOfMedia:
            return
        track = self._queue.on_finished()
        if track is None:
            self.stop()
            return
        self._load_current(autoplay=True)

    def _preview_seek(self, value: int) -> None:
        duration = self._player.duration() if self._player is not None else 0
        if duration > 0:
            self.time_lbl.setText(f"{format_clock(int(value * duration / 1000))} / {format_clock(duration)}")

    def _commit_seek(self) -> None:
        self._seeking = False
        if self._player is None:
            return
        duration = self._player.duration()
        if duration > 0:
            self._player.setPosition(int(self.position.value() * duration / 1000))

    def _on_volume(self, value: int) -> None:
        self._core.config.set("media.volume", int(value))
        if self._audio is not None:
            try:
                self._audio.setVolume(value / 100.0)
            except Exception:
                pass

    def _on_shuffle(self, checked: bool) -> None:
        self._queue.set_shuffle(bool(checked))
        self._core.config.set("player.shuffle", bool(checked))

    def _cycle_repeat(self) -> None:
        order = ["off", "all", "one"]
        nxt = order[(order.index(self._queue.repeat) + 1) % len(order)]
        self._queue.set_repeat(nxt)
        self._core.config.set("player.repeat", nxt)
        self._paint_repeat_button()

    # ---- small state helpers ---------------------------------------
    def current_path(self) -> Optional[Path]:
        return self._queue.current()

    def queue_paths(self) -> list[Path]:
        return list(self._queue.tracks)

    def _remember(self, track: Path) -> None:
        if not bool(self._core.config.get("player.remember_queue", True)):
            return
        self._core.config.set("player.last_track", str(track))
        self._core.config.set("player.last_queue", [str(p) for p in self._queue.tracks])

    def restore_last(self, autoplay: bool = False) -> bool:
        """Reload the queue from the last session, paused, so the bar comes back as it was."""
        if not bool(self._core.config.get("player.remember_queue", True)):
            return False
        raw = self._core.config.get("player.last_queue", []) or []
        tracks = [Path(p) for p in raw if Path(p).is_file()]
        if not tracks:
            return False
        last = str(self._core.config.get("player.last_track", "") or "")
        start = tracks.index(Path(last)) if last and Path(last) in tracks else 0
        self._queue.set_tracks(tracks, start)
        self._load_current(autoplay=autoplay)
        return True
