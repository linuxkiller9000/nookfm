"""Settings pages: Search, Conversion, Operations, Zoxide."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.previews.media_engine import backend_note


def build_search_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    ed_fd = QLineEdit(str(core.config.get("search.fd_path", "") or ""))
    ed_fd.setPlaceholderText("Auto-detect (fd / fdfind)")
    ed_fd.editingFinished.connect(lambda: core.config.set("search.fd_path", ed_fd.text().strip()))

    ed_rg = QLineEdit(str(core.config.get("search.rg_path", "") or ""))
    ed_rg.setPlaceholderText("Auto-detect (rg)")
    ed_rg.editingFinished.connect(lambda: core.config.set("search.rg_path", ed_rg.text().strip()))

    ed_excl = QLineEdit(", ".join(core.config.get("search.exclusions", []) or []))
    ed_excl.editingFinished.connect(
        lambda: core.config.set("search.exclusions", [x.strip() for x in ed_excl.text().split(",") if x.strip()])
    )

    cb_hidden = QCheckBox("Include hidden files in searches by default")
    cb_hidden.setChecked(bool(core.config.get("search.include_hidden", False)))
    cb_hidden.toggled.connect(lambda v: core.config.set("search.include_hidden", v))

    cb_case = QCheckBox("Case-sensitive search by default")
    cb_case.setChecked(bool(core.config.get("search.case_sensitive", False)))
    cb_case.toggled.connect(lambda v: core.config.set("search.case_sensitive", v))

    cb_hist = QCheckBox("Save search query history")
    cb_hist.setChecked(bool(core.config.get("search.save_history", True)))
    cb_hist.toggled.connect(lambda v: core.config.set("search.save_history", v))

    spin_limit = QSpinBox()
    spin_limit.setRange(50, 5000)
    spin_limit.setValue(int(core.config.get("search.result_limit", 400)))
    spin_limit.valueChanged.connect(lambda v: core.config.set("search.result_limit", v))

    spin_debounce = QSpinBox()
    spin_debounce.setRange(50, 1500)
    spin_debounce.setSuffix(" ms")
    spin_debounce.setValue(int(core.config.get("search.debounce_ms", 220)))
    spin_debounce.valueChanged.connect(lambda v: core.config.set("search.debounce_ms", v))

    btn_clear_hist = QPushButton("Clear Search History")
    btn_clear_hist.clicked.connect(lambda: core.config.set("search.history", []))

    caps = core.search.capabilities()
    status_lbl = QLabel(
        f"Detected fd: {caps.get('fd') or 'Not installed (Python fallback active)'}\n"
        f"Detected rg: {caps.get('rg') or 'Not installed (Python fallback active)'}"
    )
    status_lbl.setObjectName("SecondaryLabel")

    form.addRow("fd Executable:", ed_fd)
    form.addRow("ripgrep (rg) Executable:", ed_rg)
    form.addRow("Default Exclusions:", ed_excl)
    form.addRow("Max Results:", spin_limit)
    form.addRow("Live Debounce:", spin_debounce)
    form.addRow("", cb_hidden)
    form.addRow("", cb_case)
    form.addRow("", cb_hist)
    form.addRow("", btn_clear_hist)
    lay.addLayout(form)
    lay.addWidget(status_lbl)
    lay.addStretch(1)
    return page


def build_conversion_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    out_row = QHBoxLayout()
    ed_out = QLineEdit(str(core.config.get("conversion.default_output_dir", "") or ""))
    ed_out.setPlaceholderText("Same directory as source file")
    ed_out.editingFinished.connect(lambda: core.config.set("conversion.default_output_dir", ed_out.text().strip()))
    btn_b = QPushButton("Browse")
    btn_b.clicked.connect(lambda: _browse(page, ed_out, lambda v: core.config.set("conversion.default_output_dir", v)))
    out_row.addWidget(ed_out, 1)
    out_row.addWidget(btn_b)

    tmp_row = QHBoxLayout()
    ed_tmp = QLineEdit(str(core.config.get("conversion.temp_dir", "") or ""))
    ed_tmp.setPlaceholderText(str(core.paths.temp_dir))
    ed_tmp.editingFinished.connect(lambda: core.config.set("conversion.temp_dir", ed_tmp.text().strip()))
    btn_t = QPushButton("Browse")
    btn_t.clicked.connect(lambda: _browse(page, ed_tmp, lambda v: core.config.set("conversion.temp_dir", v)))
    tmp_row.addWidget(ed_tmp, 1)
    tmp_row.addWidget(btn_t)

    combo_q = QComboBox()
    combo_q.addItems(["fast", "balanced", "high"])
    combo_q.setCurrentText(str(core.config.get("conversion.quality_preset", "balanced")))
    combo_q.currentTextChanged.connect(lambda v: core.config.set("conversion.quality_preset", v))

    spin_jobs = QSpinBox()
    spin_jobs.setRange(1, 4)
    spin_jobs.setValue(int(core.config.get("conversion.parallel_jobs", 1)))
    spin_jobs.valueChanged.connect(lambda v: core.config.set("conversion.parallel_jobs", v))

    ed_pattern = QLineEdit(str(core.config.get("conversion.naming_pattern", "{stem}_converted")))
    ed_pattern.editingFinished.connect(lambda: core.config.set("conversion.naming_pattern", ed_pattern.text().strip() or "{stem}_converted"))

    combo_col = QComboBox()
    combo_col.addItems(["rename", "skip", "overwrite"])
    combo_col.setCurrentText(str(core.config.get("conversion.collision_policy", "rename")))
    combo_col.currentTextChanged.connect(lambda v: core.config.set("conversion.collision_policy", v))

    cb_meta = QCheckBox("Preserve metadata by default")
    cb_meta.setChecked(bool(core.config.get("conversion.preserve_metadata", True)))
    cb_meta.toggled.connect(lambda v: core.config.set("conversion.preserve_metadata", v))

    form.addRow("Default Output Folder:", out_row)
    form.addRow("Temporary Folder:", tmp_row)
    form.addRow("Default Quality Preset:", combo_q)
    form.addRow("Parallel Conversions:", spin_jobs)
    form.addRow("Naming Pattern:", ed_pattern)
    form.addRow("Collision Policy:", combo_col)
    form.addRow("", cb_meta)
    lay.addLayout(form)

    lay.addWidget(QLabel("Detected ffc Engines:"))
    eng_list = QListWidget()
    for st in core.conversions.registry.refresh_capabilities():
        eng_list.addItem(f"[{'OK' if st.available else 'MISSING'}] {st.name} — {st.details}")
    lay.addWidget(eng_list, 1)
    return page


def build_operations_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    spin_workers = QSpinBox()
    spin_workers.setRange(1, 8)
    spin_workers.setValue(int(core.config.get("operations.worker_count", 2)))
    spin_workers.valueChanged.connect(lambda v: core.config.set("operations.worker_count", v))

    combo_conf = QComboBox()
    combo_conf.addItems(["ask", "skip", "replace", "rename"])
    combo_conf.setCurrentText(str(core.config.get("operations.default_conflict_action", "ask")))
    combo_conf.currentTextChanged.connect(lambda v: core.config.set("operations.default_conflict_action", v))

    cb_trash = QCheckBox("Move deleted files to XDG Trash by default")
    cb_trash.setChecked(bool(core.config.get("operations.use_trash", True)))
    cb_trash.toggled.connect(lambda v: core.config.set("operations.use_trash", v))

    spin_ret = QSpinBox()
    spin_ret.setRange(1, 365)
    spin_ret.setSuffix(" days")
    spin_ret.setValue(int(core.config.get("operations.history_retention_days", 30)))
    spin_ret.valueChanged.connect(lambda v: core.config.set("operations.history_retention_days", v))

    cb_notif = QCheckBox("Show toast notifications for completed/failed background operations")
    cb_notif.setChecked(bool(core.config.get("operations.show_notifications", True)))
    cb_notif.toggled.connect(lambda v: core.config.set("operations.show_notifications", v))

    form.addRow("Background Workers (restart for pool resize):", spin_workers)
    form.addRow("Copy/Move Conflict Behavior:", combo_conf)
    form.addRow("Trash Behavior:", cb_trash)
    form.addRow("Task History Retention:", spin_ret)
    form.addRow("Notifications:", cb_notif)
    lay.addLayout(form)
    lay.addStretch(1)
    return page


def build_icons_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    """Icon pack picker: choose a pack folder, and what it is allowed to replace."""
    from nookfm.ui.icons import BUILTIN_PACK, apply_from_config, default_pack_dir, list_icon_packs

    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    pack_dir = str(core.config.get("icons.pack_dir", "") or "") or str(default_pack_dir())

    pack_combo = QComboBox()
    pack_combo.addItem("Built-in icons", BUILTIN_PACK)

    def reload_packs() -> None:
        current = str(core.config.get("icons.pack", BUILTIN_PACK) or BUILTIN_PACK)
        pack_combo.blockSignals(True)
        pack_combo.clear()
        pack_combo.addItem("Built-in icons", BUILTIN_PACK)
        for name in list_icon_packs(pack_dir):
            pack_combo.addItem(name, name)
        idx = pack_combo.findData(current)
        pack_combo.setCurrentIndex(idx if idx >= 0 else 0)
        pack_combo.blockSignals(False)

    reload_packs()

    def on_pack_changed(_index: int) -> None:
        core.config.set("icons.pack", str(pack_combo.currentData() or BUILTIN_PACK))
        apply_from_config(core.config)
        state.setText(describe())

    def describe() -> str:
        from nookfm.ui.icons import active_pack

        st = active_pack()
        if not st.get("enabled"):
            return "Using the built-in icons."
        return f"Pack '{st.get('name')}' is active from {st.get('pack_dir')}."

    pack_combo.currentIndexChanged.connect(on_pack_changed)
    form.addRow("Icon pack:", pack_combo)

    path_lbl = QLabel(pack_dir)
    path_lbl.setObjectName("MutedLabel")
    path_lbl.setWordWrap(True)
    form.addRow("Pack folder:", path_lbl)

    def add_check(key: str, label: str, default: bool) -> None:
        cb = QCheckBox(label)
        cb.setChecked(bool(core.config.get(key, default)))
        cb.toggled.connect(lambda v, k=key: (core.config.set(k, bool(v)), apply_from_config(core.config)))
        form.addRow("", cb)

    add_check("icons.use_for_folders", "Let the pack replace folder icons", True)
    add_check("icons.use_for_file_types", "Let the pack replace file-type icons", True)

    from nookfm.ui.glyphs import current_style, nerd_font_installed, set_style as set_glyph_style

    style_combo = QComboBox()
    style_combo.addItem("Nerd Font glyphs (auto)", "auto")
    style_combo.addItem("Nerd Font glyphs (always)", "nerd")
    style_combo.addItem("Plain text", "text")
    cur_style = str(core.config.get("icons.icon_style", "auto") or "auto")
    style_combo.setCurrentIndex(max(0, style_combo.findData(cur_style)))

    def on_style_changed(_i: int) -> None:
        core.config.set("icons.icon_style", str(style_combo.currentData() or "auto"))
        set_glyph_style(str(style_combo.currentData() or "auto"))
        font_lbl.setText(
            "A Nerd Font is installed." if nerd_font_installed() else
            "No Nerd Font found, so plain text is used until one is installed."
        )

    style_combo.currentIndexChanged.connect(on_style_changed)
    form.addRow("Icon style:", style_combo)
    font_lbl = QLabel(
        "A Nerd Font is installed." if nerd_font_installed() else
        "No Nerd Font found, so plain text is used until one is installed."
    )
    font_lbl.setObjectName("MutedLabel")
    font_lbl.setWordWrap(True)
    form.addRow("", font_lbl)

    add_check(
        "icons.app_icons",
        "Show real program icons for AppImages, .desktop launchers and Windows programs",
        True,
    )
    add_check("icons.use_custom_icons", "Use per-file and per-folder icons set from the context menu", True)

    from nookfm.filesystem import app_icons as app_icon_tools

    cache_lbl = QLabel("")
    cache_lbl.setObjectName("MutedLabel")
    cache_lbl.setWordWrap(True)

    def _describe_cache() -> str:
        try:
            folder = app_icon_tools.cache_dir()
            count = len([p for p in folder.iterdir() if p.is_file()])
            size = sum(p.stat().st_size for p in folder.iterdir() if p.is_file())
            return f"Extracted program icons: {count} file(s), {size / 1024:.0f} KiB in {folder}"
        except Exception:
            return "Extracted program icons: none"

    cache_lbl.setText(_describe_cache())

    def _clear_cache() -> None:
        removed = app_icon_tools.clear_cache()
        cache_lbl.setText(f"Removed {removed} cached icon(s). " + _describe_cache())

    clear_btn = QPushButton("Clear extracted icon cache")
    clear_btn.clicked.connect(_clear_cache)
    form.addRow("", clear_btn)
    form.addRow("", cache_lbl)

    rescan = QPushButton("Rescan pack folder")
    rescan.clicked.connect(lambda: (reload_packs(), describe()))
    form.addRow("", rescan)

    state = QLabel(describe())
    state.setObjectName("MutedLabel")
    state.setWordWrap(True)

    note = QLabel(
        "Drop a folder of SVG or PNG icons into the pack folder and pick it here. "
        "Name files after the category (folder.svg, image.png, video.svg, pdf.svg, text.svg, archive.svg, "
        "audio.svg, code.svg, spreadsheet.svg, presentation.svg, executable.svg, file.svg). "
        "Missing names keep the built-in icon, so a partial pack still works. "
        "A theme.json with {\"map\": {\"text\": \"document.svg\"}} remaps unusual names."
    )
    note.setObjectName("MutedLabel")
    note.setWordWrap(True)

    lay.addLayout(form)
    lay.addWidget(state)
    lay.addWidget(note)
    lay.addStretch(1)
    return page


def build_media_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    """Video and audio playback: autoplay, volume, looping and the backend."""
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    def add_check(key: str, label: str, default: bool) -> None:
        cb = QCheckBox(label)
        cb.setChecked(bool(core.config.get(key, default)))
        cb.toggled.connect(lambda v, k=key: core.config.set(k, bool(v)))
        form.addRow("", cb)

    add_check("media.autoplay", "Play video and audio as soon as a preview opens", False)
    add_check("media.stop_on_leave", "Stop playing when the preview is hidden, the tab changes or another player opens", True)
    add_check("media.preview_mpv", "Let the right-panel preview use mpv (off: ffmpeg stills and built-in playback)", False)
    add_check("media.mpv_session_cap", "Keep at most one audio and one video mpv session open, and reuse them", True)
    add_check("media.quick_look_autoplay", "Play as soon as the Space quick look opens", False)
    add_check("media.loop", "Loop playback", False)
    add_check("media.muted", "Start muted", False)

    vol = QSpinBox()
    vol.setRange(0, 100)
    vol.setSuffix(" %")
    vol.setValue(int(core.config.get("media.volume", 75) or 0))
    vol.valueChanged.connect(lambda v: core.config.set("media.volume", int(v)))
    form.addRow("Volume:", vol)

    backend = QComboBox()
    backend.addItem("Automatic (mpv when installed)", "auto")
    backend.addItem("mpv (more formats, subtitles)", "mpv")
    backend.addItem("QtMultimedia (built into the app)", "qt")
    backend.addItem("System player (external window)", "external")
    current = str(core.config.get("media.video_backend", "auto") or "auto")
    backend.setCurrentIndex(max(0, backend.findData(current)))
    form.addRow("Video playback:", backend)

    add_check("media.subtitles_auto", "Load a subtitle file found beside the video", True)
    add_check("media.play_siblings", "Previous / Next buttons walk the other media in the folder", True)

    speed = QDoubleSpinBox()
    speed.setRange(0.25, 4.0)
    speed.setSingleStep(0.25)
    speed.setDecimals(2)
    speed.setSuffix(" x")
    speed.setValue(float(core.config.get("media.default_speed", 1.0) or 1.0))
    speed.valueChanged.connect(lambda v: core.config.set("media.default_speed", float(v)))
    form.addRow("Playback speed:", speed)
    eng = QComboBox()
    eng.addItem("ffmpeg frames (light on the interface)", "ffmpeg")
    eng.addItem("Built-in video (QtMultimedia)", "qt")
    eng.setCurrentIndex(max(0, eng.findData(str(core.config.get("media.preview_video_engine", "ffmpeg") or "ffmpeg"))))
    eng.currentIndexChanged.connect(lambda _i: core.config.set("media.preview_video_engine", eng.currentData()))
    form.addRow("Preview picture:", eng)
    pfps = QSpinBox()
    pfps.setRange(5, 60)
    pfps.setSuffix(" fps")
    pfps.setValue(int(core.config.get("media.preview_fps", 20) or 20))
    pfps.valueChanged.connect(lambda v: core.config.set("media.preview_fps", int(v)))
    form.addRow("Preview frame rate:", pfps)
    pw = QSpinBox()
    pw.setRange(240, 1280)
    pw.setSingleStep(80)
    pw.setSuffix(" px")
    pw.setValue(int(core.config.get("media.preview_width", 640) or 640))
    pw.valueChanged.connect(lambda v: core.config.set("media.preview_width", int(v)))
    form.addRow("Preview picture width:", pw)
    add_check("media.preview_hwdecode", "Use hardware decoding for the preview picture when available", True)

    note = QLabel("")
    note.setObjectName("MutedLabel")
    note.setWordWrap(True)

    def _refresh_note() -> None:
        pref = str(core.config.get("media.video_backend", "auto") or "auto")
        note.setText(backend_note(pref) + " If a codec is missing, the preview says so and the ↗ Open Player button hands the file to the system player.")

    def _on_backend(_index: int, combo: QComboBox = backend) -> None:
        core.config.set("media.video_backend", str(combo.currentData()))
        _refresh_note()

    backend.currentIndexChanged.connect(_on_backend)
    _refresh_note()
    note.setObjectName("MutedLabel")
    note.setWordWrap(True)

    keys = QLabel(
        "Keys while a preview has focus: Space play/pause · ←/→ seek 5s (Shift 30s) · ↑/↓ volume · M mute · F fullscreen · Esc leave fullscreen."
    )
    keys.setObjectName("MutedLabel")
    keys.setWordWrap(True)

    lay.addLayout(form)
    lay.addWidget(note)
    lay.addWidget(keys)
    lay.addStretch(1)
    return page


def build_zoxide_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    cb_en = QCheckBox("Enable zoxide smart directory integration")
    cb_en.setChecked(bool(core.config.get("zoxide.enabled", True)))
    cb_en.toggled.connect(lambda v: core.config.set("zoxide.enabled", v))

    cb_track = QCheckBox("Record visited directories in zoxide database")
    cb_track.setChecked(bool(core.config.get("zoxide.track_visits", True)))
    cb_track.toggled.connect(lambda v: core.config.set("zoxide.track_visits", v))

    spin_max = QSpinBox()
    spin_max.setRange(5, 100)
    spin_max.setValue(int(core.config.get("zoxide.max_results", 25)))
    spin_max.valueChanged.connect(lambda v: core.config.set("zoxide.max_results", v))

    ed_sc = QLineEdit(str(core.config.get("shortcuts.zoxide_jump", "Ctrl+J")))
    ed_sc.editingFinished.connect(lambda: core.config.set("shortcuts.zoxide_jump", ed_sc.text().strip() or "Ctrl+J"))

    status = QLabel(
        f"zoxide binary: {core.zoxide.binary_path() or 'Not installed (Arch: sudo pacman -S zoxide)'}"
    )
    status.setObjectName("SecondaryLabel")

    form.addRow("Integration:", cb_en)
    form.addRow("Visit Tracking:", cb_track)
    form.addRow("Quick-Jump Results:", spin_max)
    form.addRow("Quick-Jump Shortcut:", ed_sc)
    lay.addLayout(form)
    lay.addWidget(status)
    lay.addStretch(1)
    return page


def _browse(parent: QWidget, ed: QLineEdit, cb) -> None:
    d = QFileDialog.getExistingDirectory(parent, "Select Directory", ed.text())
    if d:
        ed.setText(d)
        cb(d)


def build_git_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    """Git marks, branch line and diff settings, all switchable."""
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    def add_check(key: str, label: str, default: bool) -> None:
        cb = QCheckBox(label)
        cb.setChecked(bool(core.config.get(key, default)))
        cb.toggled.connect(lambda v, k=key: core.config.set(k, bool(v)))
        form.addRow("", cb)

    add_check("git.show_badges", "Show git status marks in the file list (Git column)", True)
    add_check("git.show_branch", "Show the branch and change counts in the status bar", True)
    add_check("git.diff_in_panel", "Show the Changes tab in the side panel", True)

    spin_ctx = QSpinBox()
    spin_ctx.setRange(1, 12)
    spin_ctx.setValue(int(core.config.get("git.diff_context", 3)))
    spin_ctx.valueChanged.connect(lambda v: core.config.set("git.diff_context", int(v)))
    form.addRow("Diff context lines:", spin_ctx)

    add_check("git.confirm_discard", "Ask before discarding changes in the Git manager", True)
    add_check("git.push_after_commit", "Push right after a commit from the Git manager", False)

    clone = QLineEdit(str(core.config.get("git.clone_dir", "") or ""))
    clone.setPlaceholderText("empty = ~/Projects when it exists, otherwise home")
    clone.textChanged.connect(lambda v: core.config.set("git.clone_dir", v.strip()))
    form.addRow("Clone into:", clone)

    spin_log = QSpinBox()
    spin_log.setRange(5, 500)
    spin_log.setValue(int(core.config.get("git.log_limit", 50) or 50))
    spin_log.valueChanged.connect(lambda v: core.config.set("git.log_limit", int(v)))
    form.addRow("Commits shown in history:", spin_log)

    note = QLabel(
        "NookFM reads git through the git command itself, so it works with any repository and needs nothing extra installed. "
        "Ctrl+Shift+G opens the Git manager for the folder you are in; Ctrl+Shift+R lists every repository and clones new ones with your existing ssh keys."
    )
    note.setObjectName("MutedLabel")
    note.setWordWrap(True)

    lay.addLayout(form)
    lay.addWidget(note)
    lay.addStretch(1)
    return page

def build_network_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    """Server connections: where they mount and which extra sshfs options apply."""
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    root = QLineEdit(str(core.config.get("network.mount_root", "") or ""))
    root.setPlaceholderText("empty = ~/.local/share/nookfm/mounts")
    root.textChanged.connect(lambda v: core.config.set("network.mount_root", v.strip()))
    form.addRow("Mount folder:", root)

    options = QLineEdit(str(core.config.get("network.sshfs_options", "") or ""))
    options.setPlaceholderText("e.g. IdentityFile=~/.ssh/work, Compression=yes")
    options.textChanged.connect(lambda v: core.config.set("network.sshfs_options", v.strip()))
    form.addRow("Extra sshfs options:", options)

    remember = QCheckBox("Remember servers you connect to")
    remember.setChecked(bool(core.config.get("network.remember_locations", True)))
    remember.toggled.connect(lambda v: core.config.set("network.remember_locations", bool(v)))
    form.addRow("", remember)

    note = QLabel(
        "SFTP uses sshfs and the ssh keys already on this machine (BatchMode, so it never stops to ask for a password). "
        "SMB shares open through gio. Ctrl+Shift+N opens the connect window; connected servers open as normal folders."
    )
    note.setObjectName("MutedLabel")
    note.setWordWrap(True)

    lay.addLayout(form)
    lay.addWidget(note)
    lay.addStretch(1)
    return page


def build_shortcuts_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    """Entry point to the shortcuts manager, with a live conflict count."""
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    from nookfm.core.config import DEFAULT_SHORTCUTS
    from nookfm.ui.keyboard_map import find_conflicts
    from nookfm.ui.shortcuts import resolve_shortcuts

    saved = dict(core.config.get("shortcuts", {}) or {})
    bindings = {entry.action_id: entry.sequence for entry in resolve_shortcuts(saved)}
    conflicts = find_conflicts(bindings)
    custom = {k: v for k, v in saved.items() if str(DEFAULT_SHORTCUTS.get(k, "")) != str(v)}

    summary = QLabel(
        f"{len(bindings)} actions · {len(custom)} changed from the defaults · "
        f"{len(conflicts)} shared key combination(s)"
    )
    summary.setObjectName("MutedLabel")
    summary.setWordWrap(True)

    def _open_manager() -> None:
        win = parent.window()
        opener = getattr(win, "open_shortcut_manager", None)
        if callable(opener):
            opener()

    btn_open = QPushButton("Open the Shortcuts Manager")
    btn_open.clicked.connect(_open_manager)

    btn_reset = QPushButton("Reset Every Shortcut to Default")
    btn_reset.clicked.connect(lambda: core.config.set("shortcuts", {}))

    hint = QLabel(
        "The manager lists every action, records new keys, warns when two actions share a "
        "combination, and shows the binding on a physical keyboard."
    )
    hint.setObjectName("MutedLabel")
    hint.setWordWrap(True)

    form.addRow("Bindings:", summary)
    form.addRow("", btn_open)
    form.addRow("", btn_reset)
    form.addRow("", hint)
    lay.addLayout(form)
    lay.addStretch(1)
    return page


def build_custom_actions_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    """A page that opens the full custom actions editor and shows what exists."""
    from nookfm.core.custom_actions import load_actions
    from nookfm.ui.dialogs.custom_actions_editor import CustomActionsEditor

    page = QWidget(parent)
    lay = QVBoxLayout(page)
    intro = QLabel(
        "Custom actions appear in the right-click menu. Use %f for one file, %F for all selected, "
        "%u / %U for file:// URIs, %d for the current folder, %D for the selected folders."
    )
    intro.setObjectName("MutedLabel")
    intro.setWordWrap(True)
    lay.addWidget(intro)

    listing = QListWidget()
    listing.setObjectName("CustomActionsPageList")
    lay.addWidget(listing, 1)

    def refresh() -> None:
        listing.clear()
        actions = load_actions(core.config)
        if not actions:
            item = QListWidgetItem("No custom actions yet")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            listing.addItem(item)
            return
        for action in actions:
            types = ", ".join(action.extensions) or "any type"
            item = QListWidgetItem(f"{action.name}   ·   {types}")
            item.setToolTip(action.command)
            listing.addItem(item)

    row = QHBoxLayout()
    btn_edit = QPushButton("Edit custom actions...")
    btn_edit.clicked.connect(lambda: _open_editor(core, parent, refresh))
    row.addWidget(btn_edit)
    row.addStretch(1)
    lay.addLayout(row)
    refresh()
    return page


def _open_editor(core: NookCoreApp, parent: QWidget, on_done) -> None:
    from nookfm.ui.dialogs.custom_actions_editor import CustomActionsEditor

    dialog = CustomActionsEditor(core, parent)
    if dialog.exec() == CustomActionsEditor.DialogCode.Accepted:
        on_done()

