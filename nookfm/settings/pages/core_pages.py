"""Settings pages: General, Appearance, Files & Folders, Sidebars."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFontComboBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from nookfm.core.application import NookCoreApp
from nookfm.ui.layouts import DEFAULT_TOPBAR_ELEMENTS, TOPBAR_ELEMENT_LABELS, WINDOW_LAYOUTS, resolve_layout


def build_general_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    startup_row = QHBoxLayout()
    ed_startup = QLineEdit(str(core.config.get("general.startup_location", str(Path.home()))))
    btn_browse = QPushButton("Browse")
    btn_browse.clicked.connect(lambda: _pick_dir(page, ed_startup, lambda v: core.config.set("general.startup_location", v)))
    ed_startup.editingFinished.connect(lambda: core.config.set("general.startup_location", ed_startup.text().strip()))
    startup_row.addWidget(ed_startup, 1)
    startup_row.addWidget(btn_browse)

    ed_tabs = QLineEdit(", ".join(core.config.get("general.startup_tabs", []) or []))
    ed_tabs.setPlaceholderText("Optional comma-separated tab paths")
    ed_tabs.editingFinished.connect(
        lambda: core.config.set("general.startup_tabs", [p.strip() for p in ed_tabs.text().split(",") if p.strip()])
    )

    cb_restore = QCheckBox("Restore previous session tabs on launch")
    cb_restore.setChecked(bool(core.config.get("general.restore_session", True)))
    cb_restore.toggled.connect(lambda v: core.config.set("general.restore_session", v))

    cb_restore_split = QCheckBox("Restore Split View state and secondary folder on launch")
    cb_restore_split.setChecked(bool(core.config.get("general.restore_split_state", True)))
    cb_restore_split.toggled.connect(lambda v: core.config.set("general.restore_split_state", v))

    cb_background = QCheckBox("Keep running in the background for instant window opening (applies on next launch)")
    cb_background.setChecked(bool(core.config.get("general.background_mode", False)))
    cb_background.toggled.connect(lambda v: core.config.set("general.background_mode", v))

    cb_stop_music = QCheckBox("Stop music when NookFM closes")
    cb_stop_music.setChecked(bool(core.config.get("music.stop_on_close", True)))
    cb_stop_music.toggled.connect(lambda v: core.config.set("music.stop_on_close", v))

    cb_toast_key = QCheckBox("Show the shortcut in notifications (for example: Moved to Trash (Delete))")
    cb_toast_key.setChecked(bool(core.config.get("design.toast_shows_shortcut", False)))
    cb_toast_key.toggled.connect(lambda v: core.config.set("design.toast_shows_shortcut", v))

    cb_thick = QCheckBox("Thicker seek bar in the music bar (Hearth look)")
    cb_thick.setChecked(bool(core.config.get("design.thick_seek", False)))
    cb_thick.toggled.connect(lambda v: core.config.set("design.thick_seek", v))

    cb_home = QCheckBox("Start Page in the sidebar (pinned and recently visited folders)")
    cb_home.setChecked(bool(core.config.get("design.home_page", False)))
    cb_home.toggled.connect(lambda v: core.config.set("design.home_page", v))

    btn_clear_home = QPushButton("Clear recent folders")
    btn_clear_home.clicked.connect(lambda: __import__("nookfm.filesystem.home", fromlist=["x"]).clear_recent(core.config))

    cb_hover = QCheckBox("Hide the status bar until the pointer reaches the bottom edge")
    cb_hover.setChecked(bool(core.config.get("design.hover_chrome", False)))
    cb_hover.toggled.connect(lambda v: core.config.set("design.hover_chrome", v))

    combo_click = QComboBox()
    combo_click.addItems(["double", "single"])
    combo_click.setCurrentText(str(core.config.get("general.click_mode", "double")))
    combo_click.currentTextChanged.connect(lambda v: core.config.set("general.click_mode", v))


    cb_confirm_trash = QCheckBox("Ask confirmation before moving items to Trash")
    cb_confirm_trash.setChecked(bool(core.config.get("general.confirm_trash", False)))
    cb_confirm_trash.toggled.connect(lambda v: core.config.set("general.confirm_trash", v))

    cb_confirm_del = QCheckBox("Ask confirmation before permanent deletion")
    cb_confirm_del.setChecked(bool(core.config.get("general.confirm_permanent_delete", True)))
    cb_confirm_del.toggled.connect(lambda v: core.config.set("general.confirm_permanent_delete", v))

    combo_lang = QComboBox()
    combo_lang.addItems(["en"])
    combo_lang.setCurrentText(str(core.config.get("general.language", "en")))
    combo_lang.currentTextChanged.connect(lambda v: core.config.set("general.language", v))

    ed_date = QLineEdit(str(core.config.get("general.date_format", "%Y-%m-%d %H:%M")))
    ed_date.editingFinished.connect(lambda: core.config.set("general.date_format", ed_date.text().strip() or "%Y-%m-%d %H:%M"))

    combo_term = QComboBox()
    combo_term.addItems(["auto", "xfce4-terminal", "kitty", "alacritty", "foot", "wezterm", "konsole", "xterm"])
    combo_term.setCurrentText(str(core.config.get("general.preferred_terminal", "auto")))
    combo_term.currentTextChanged.connect(lambda v: core.config.set("general.preferred_terminal", v))

    form.addRow("Startup Location:", startup_row)
    form.addRow("Startup Tabs:", ed_tabs)
    form.addRow("Session:", cb_restore)
    form.addRow("Split View Session:", cb_restore_split)
    form.addRow("Background Mode:", cb_background)
    form.addRow("Music:", cb_stop_music)
    form.addRow("Toast text:", cb_toast_key)
    form.addRow("Music Bar:", cb_thick)
    form.addRow("Status Bar:", cb_hover)
    form.addRow("Start Page:", cb_home)
    form.addRow("", btn_clear_home)
    form.addRow("Open Items On:", combo_click)
    form.addRow("Trash Prompt:", cb_confirm_trash)
    form.addRow("Delete Prompt:", cb_confirm_del)
    form.addRow("Language:", combo_lang)
    form.addRow("Date/Time Format:", ed_date)
    form.addRow("Terminal App:", combo_term)
    lay.addLayout(form)
    lay.addStretch(1)
    return page


def _add_look_group(core: NookCoreApp, form: QFormLayout) -> None:
    """Interface looks: one list for the whole app, then the same list for every part."""
    from nookfm.design.parts import (
        PARTS,
        look_choices,
        overall_style,
        part_style,
        set_all_parts,
        set_part_style,
    )

    choices = look_choices()

    from nookfm.design.presets import (
        apply_preset, current_preset, has_backup, preset_choices, get_preset, restore_previous,
    )

    preset_combo = QComboBox()
    for pid, plabel in preset_choices():
        preset_combo.addItem(plabel, pid)
    preset_combo.setCurrentIndex(max(0, preset_combo.findData(current_preset(core.config))))
    preset_note = QLabel("")
    preset_note.setWordWrap(True)
    preset_note.setObjectName("MutedLabel")

    def _preset_note() -> None:
        pr = get_preset(str(preset_combo.currentData()))
        preset_note.setText(pr.description if pr else "")

    _preset_note()
    btn_apply_preset = QPushButton("Apply Design")
    btn_apply_preset.setToolTip("Sets theme, density, icon sizes, default view, toolbar, sidebar and the Settings window look")
    btn_restore_preset = QPushButton("Restore Previous")
    btn_restore_preset.setToolTip("Put back what the first applied design replaced")
    btn_restore_preset.setEnabled(has_backup(core.config))

    def _sync_variant_combo() -> None:
        vc = _variant_ref.get("combo")
        if vc is not None:
            vc.setCurrentIndex(max(0, vc.findData(str(core.config.get("appearance.design_variant", "default")))))

    _variant_ref: dict = {}

    def _apply_preset_clicked() -> None:
        apply_preset(core.config, str(preset_combo.currentData()))
        btn_restore_preset.setEnabled(has_backup(core.config))
        _sync_variant_combo()

    def _restore_preset_clicked() -> None:
        restore_previous(core.config)
        _sync_variant_combo()
        preset_combo.setCurrentIndex(max(0, preset_combo.findData(current_preset(core.config))))
        btn_restore_preset.setEnabled(has_backup(core.config))

    preset_combo.currentIndexChanged.connect(lambda _i: _preset_note())
    btn_apply_preset.clicked.connect(_apply_preset_clicked)
    btn_restore_preset.clicked.connect(_restore_preset_clicked)
    preset_row = QHBoxLayout()
    preset_row.addWidget(preset_combo, 1)
    preset_row.addWidget(btn_apply_preset)
    preset_row.addWidget(btn_restore_preset)
    form.addRow("Design:", preset_row)
    from nookfm.design.presets import VARIANT_KEY, VARIANTS_ENABLED_KEY, apply_variant, variant_choices

    variant_combo = QComboBox()
    for vid, vlabel in variant_choices():
        variant_combo.addItem(vlabel, vid)
    variant_combo.setCurrentIndex(max(0, variant_combo.findData(str(core.config.get(VARIANT_KEY, "default")))))
    variant_combo.setToolTip("Show the current design in its own colours, dark, light, or with another accent")
    variant_combo.setEnabled(bool(core.config.get(VARIANTS_ENABLED_KEY, True)))
    variant_combo.activated.connect(lambda _i: apply_variant(core.config, str(variant_combo.currentData())))
    _variant_ref["combo"] = variant_combo
    form.addRow("Variant:", variant_combo)
    form.addRow("", preset_note)
    cb_presets = QCheckBox("Restyle this Settings window to match the design")
    cb_presets.setChecked(bool(core.config.get("design.presets", True)))
    cb_presets.toggled.connect(lambda v: core.config.set("design.presets", bool(v)))
    form.addRow("", cb_presets)
    cb_variants = QCheckBox("Offer design variants (dark, light, accents)")
    cb_variants.setChecked(bool(core.config.get(VARIANTS_ENABLED_KEY, True)))
    cb_variants.toggled.connect(lambda v: (core.config.set(VARIANTS_ENABLED_KEY, bool(v)), variant_combo.setEnabled(bool(v))))
    form.addRow("", cb_variants)

    from nookfm.design.elements import ELEMENT_KEY, element_choices, get_element_style

    el_combo = QComboBox()
    for eid, elabel in element_choices():
        el_combo.addItem(elabel, eid)
    el_combo.setCurrentIndex(max(0, el_combo.findData(str(core.config.get(ELEMENT_KEY, "default")))))
    el_combo.setToolTip(get_element_style(el_combo.currentData()).description)

    def _element_changed(_i: int) -> None:
        el_combo.setToolTip(get_element_style(el_combo.currentData()).description)
        core.config.set(ELEMENT_KEY, str(el_combo.currentData()))

    el_combo.currentIndexChanged.connect(_element_changed)
    form.addRow("Element style:", el_combo)

    master = QComboBox()
    for look_id, label in choices:
        master.addItem(f"{label} everywhere", look_id)
    master.addItem("Mixed (chosen per part below)", "mixed")
    master.setCurrentIndex(max(0, master.findData(overall_style(core.config))))
    form.addRow("Interface look:", master)

    part_combos: dict[str, QComboBox] = {}
    for part, label in PARTS:
        combo = QComboBox()
        for look_id, look_name in choices:
            combo.addItem(look_name, look_id)
        combo.setCurrentIndex(max(0, combo.findData(part_style(core.config, part))))
        combo.currentIndexChanged.connect(
            lambda _i, c=combo, p=part: (
                set_part_style(core.config, p, str(c.currentData())),
                master.setCurrentIndex(max(0, master.findData(overall_style(core.config)))),
            )
        )
        part_combos[part] = combo
        form.addRow(f"    {label}:", combo)

    def _on_master(_index: int, combo: QComboBox = master) -> None:
        choice = str(combo.currentData())
        if choice == "mixed":
            return
        set_all_parts(core.config, choice)
        for part_combo in part_combos.values():
            part_combo.blockSignals(True)
            part_combo.setCurrentIndex(max(0, part_combo.findData(choice)))
            part_combo.blockSignals(False)

    master.currentIndexChanged.connect(_on_master)

    note = QLabel(
        "Every part takes its look from this list, so a new look appears here for the whole app and for each part. "
        "Choosing Classic everywhere restores the old interface exactly; nothing is lost."
    )
    note.setObjectName("MutedLabel")
    note.setWordWrap(True)
    note.setMinimumHeight(46)
    form.addRow(note)


def build_appearance_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    combo_theme = QComboBox()
    combo_theme.addItems(core.themes.list_theme_names())
    combo_theme.setCurrentText(str(core.config.get("appearance.theme", "Hearth Dark")))
    combo_theme.currentTextChanged.connect(lambda v: core.config.set("appearance.theme", v))

    _add_look_group(core, form)

    theme_btns = QHBoxLayout()
    btn_save_t = QPushButton("Save Custom Theme")
    btn_exp_t = QPushButton("Export Theme...")
    btn_imp_t = QPushButton("Import Theme...")
    btn_save_t.clicked.connect(lambda: _save_custom_theme(core, page, combo_theme))
    btn_exp_t.clicked.connect(lambda: _export_theme(core, page))
    btn_imp_t.clicked.connect(lambda: _import_theme(core, page, combo_theme))
    theme_btns.addWidget(btn_save_t)
    theme_btns.addWidget(btn_exp_t)
    theme_btns.addWidget(btn_imp_t)

    # Color overrides
    color_row = QHBoxLayout()
    for label, key in (
        ("Accent", "appearance.accent_color"),
        ("Background", "appearance.bg_color"),
        ("Text", "appearance.text_color"),
        ("Selection", "appearance.selection_color"),
    ):
        btn = QPushButton(label)
        btn.clicked.connect(lambda _=False, k=key: _pick_color(page, core, k))
        color_row.addWidget(btn)
    btn_clear_colors = QPushButton("Reset Colors")
    btn_clear_colors.clicked.connect(lambda: _reset_colors(core))
    color_row.addWidget(btn_clear_colors)

    font_combo = QFontComboBox()
    font_combo.setCurrentText(str(core.config.get("appearance.font_family", "Sans Serif")))
    font_combo.currentFontChanged.connect(lambda f: core.config.set("appearance.font_family", f.family()))

    spin_font = QSpinBox()
    spin_font.setRange(8, 18)
    spin_font.setValue(int(core.config.get("appearance.font_size", 10)))
    spin_font.valueChanged.connect(lambda v: core.config.set("appearance.font_size", v))

    spin_icon = QSpinBox()
    spin_icon.setRange(24, 128)
    spin_icon.setSingleStep(4)
    spin_icon.setValue(int(core.config.get("appearance.icon_size", 56)))
    spin_icon.valueChanged.connect(lambda v: core.config.set("appearance.icon_size", v))

    spin_thumb = QSpinBox()
    spin_thumb.setRange(48, 256)
    spin_thumb.setSingleStep(16)
    spin_thumb.setValue(int(core.config.get("appearance.thumbnail_size", 96)))
    spin_thumb.valueChanged.connect(lambda v: core.config.set("appearance.thumbnail_size", v))

    spin_spacing = QSpinBox()
    spin_spacing.setRange(2, 28)
    spin_spacing.setValue(int(core.config.get("appearance.grid_spacing", 10)))
    spin_spacing.valueChanged.connect(lambda v: core.config.set("appearance.grid_spacing", v))

    spin_row_h = QSpinBox()
    spin_row_h.setRange(18, 48)
    spin_row_h.setValue(int(core.config.get("appearance.row_height", 30)))
    spin_row_h.valueChanged.connect(lambda v: core.config.set("appearance.row_height", v))

    combo_density = QComboBox()
    combo_density.addItems(["compact", "comfortable", "spacious"])
    combo_density.setCurrentText(str(core.config.get("appearance.density", "comfortable")))
    combo_density.currentTextChanged.connect(lambda v: core.config.set("appearance.density", v))

    combo_labels = QComboBox()
    combo_labels.addItems(["single_line", "two_lines", "full"])
    combo_labels.setCurrentText(str(core.config.get("appearance.file_labels", "two_lines")))
    combo_labels.currentTextChanged.connect(lambda v: core.config.set("appearance.file_labels", v))

    combo_anim = QComboBox()
    combo_anim.addItems(["off", "subtle", "normal"])
    combo_anim.setCurrentText(str(core.config.get("appearance.animation_intensity", "subtle")))
    combo_anim.currentTextChanged.connect(lambda v: core.config.set("appearance.animation_intensity", v))

    spin_anim_spd = QDoubleSpinBox()
    spin_anim_spd.setRange(0.25, 2.5)
    spin_anim_spd.setSingleStep(0.25)
    spin_anim_spd.setValue(float(core.config.get("appearance.animation_speed", 1.0)))
    spin_anim_spd.valueChanged.connect(lambda v: core.config.set("appearance.animation_speed", v))

    cb_reduced = QCheckBox("Reduced motion (disable UI transitions)")
    cb_reduced.setChecked(bool(core.config.get("appearance.reduced_motion", False)))
    cb_reduced.toggled.connect(lambda v: core.config.set("appearance.reduced_motion", v))

    cb_toolbar = QCheckBox("Show top toolbar")
    cb_toolbar.setChecked(bool(core.config.get("appearance.show_toolbar", True)))
    cb_toolbar.toggled.connect(lambda v: core.config.set("appearance.show_toolbar", v))

    cb_breadcrumbs = QCheckBox("Show clickable breadcrumb pills (uncheck for path input bar)")
    cb_breadcrumbs.setChecked(bool(core.config.get("appearance.show_breadcrumbs", True)))
    cb_breadcrumbs.toggled.connect(lambda v: core.config.set("appearance.show_breadcrumbs", v))

    cb_status = QCheckBox("Show status bar")
    cb_status.setChecked(bool(core.config.get("appearance.show_statusbar", True)))
    cb_status.toggled.connect(lambda v: core.config.set("appearance.show_statusbar", v))

    cb_ext = QCheckBox("Show file extensions")
    cb_ext.setChecked(bool(core.config.get("appearance.show_extensions", True)))
    cb_ext.toggled.connect(lambda v: core.config.set("appearance.show_extensions", v))

    # Layout & Tabs (Zen Browser inspired + Classic default)
    layout_box = QGroupBox("Workspace Layout & Tab Behavior (Zen-Inspired)")
    layout_form = QFormLayout(layout_box)

    combo_layout = QComboBox()
    for spec in WINDOW_LAYOUTS:
        combo_layout.addItem(f"{spec.name} — {spec.tagline}", spec.layout_id)
    cur_layout_id = str(core.config.get("appearance.layout", "classic"))
    cur_idx = combo_layout.findData(cur_layout_id)
    if cur_idx >= 0:
        combo_layout.setCurrentIndex(cur_idx)

    layout_desc = QLabel(resolve_layout(cur_layout_id).description)
    layout_desc.setObjectName("SecondaryLabel")
    layout_desc.setWordWrap(True)

    def _on_layout_changed(idx: int) -> None:
        lid = str(combo_layout.itemData(idx) or "classic")
        layout_desc.setText(resolve_layout(lid).description)
        core.config.set("appearance.layout", lid)

    combo_layout.currentIndexChanged.connect(_on_layout_changed)

    cb_collapse_single = QCheckBox("Auto-collapse tab bar when only 1 tab is open (hover to reveal, close to exit)")
    cb_collapse_single.setChecked(bool(core.config.get("appearance.auto_collapse_single_tab", True)))
    cb_collapse_single.toggled.connect(lambda v: core.config.set("appearance.auto_collapse_single_tab", v))

    spin_collapse_delay = QSpinBox()
    spin_collapse_delay.setRange(40, 1500)
    spin_collapse_delay.setSingleStep(20)
    spin_collapse_delay.setSuffix(" ms")
    spin_collapse_delay.setValue(int(core.config.get("appearance.single_tab_collapse_delay_ms", 220)))
    spin_collapse_delay.valueChanged.connect(lambda v: core.config.set("appearance.single_tab_collapse_delay_ms", v))

    combo_split_orient = QComboBox()
    combo_split_orient.addItem("Side by Side (Horizontal Split)", "horizontal")
    combo_split_orient.addItem("Top & Bottom (Vertical Split)", "vertical")
    cur_split_orient = str(core.config.get("appearance.split_orientation", "horizontal"))
    sp_idx = combo_split_orient.findData(cur_split_orient)
    if sp_idx >= 0:
        combo_split_orient.setCurrentIndex(sp_idx)
    combo_split_orient.currentIndexChanged.connect(
        lambda i: core.config.set("appearance.split_orientation", str(combo_split_orient.itemData(i) or "horizontal"))
    )

    layout_form.addRow("Workspace Layout:", combo_layout)
    layout_form.addRow("", layout_desc)
    layout_form.addRow("Split View Orientation:", combo_split_orient)
    layout_form.addRow("Single-Tab Collapse:", cb_collapse_single)
    layout_form.addRow("Hover Hide Delay:", spin_collapse_delay)

    # Top Bar Elements Visibility
    topbar_box = QGroupBox("Top Bar Elements")
    topbar_outer = QVBoxLayout(topbar_box)
    topbar_grid = QGridLayout()
    saved_topbar = dict(DEFAULT_TOPBAR_ELEMENTS)
    raw_tb = core.config.get("appearance.topbar_elements", {})
    if isinstance(raw_tb, dict):
        saved_topbar.update(raw_tb)

    tb_checks: dict[str, QCheckBox] = {}
    for i, (tb_key, tb_label) in enumerate(TOPBAR_ELEMENT_LABELS):
        cb = QCheckBox(tb_label)
        cb.setChecked(bool(saved_topbar.get(tb_key, True)))
        cb.toggled.connect(lambda checked, k=tb_key: _set_topbar_element(core, k, checked))
        tb_checks[tb_key] = cb
        topbar_grid.addWidget(cb, i // 2, i % 2)
    topbar_outer.addLayout(topbar_grid)

    tb_presets = QHBoxLayout()
    btn_tb_all = QPushButton("Show All Top Bar Elements")
    btn_tb_min = QPushButton("Minimal Top Bar (Zen Focus)")

    def _apply_tb_preset(minimal: bool) -> None:
        new_map = {}
        for k in tb_checks:
            val = (k in ("nav_buttons", "location_bar", "settings")) if minimal else True
            new_map[k] = val
            tb_checks[k].blockSignals(True)
            tb_checks[k].setChecked(val)
            tb_checks[k].blockSignals(False)
        core.config.set("appearance.topbar_elements", new_map)

    btn_tb_all.clicked.connect(lambda: _apply_tb_preset(False))
    btn_tb_min.clicked.connect(lambda: _apply_tb_preset(True))
    tb_presets.addWidget(btn_tb_all)
    tb_presets.addWidget(btn_tb_min)
    tb_presets.addStretch(1)
    topbar_outer.addLayout(tb_presets)

    cards_box = QGroupBox("Link and Repository Cards")
    cards_form = QFormLayout(cards_box)
    cb_link_cards = QCheckBox("Show a card for .url, .webloc and .desktop shortcuts instead of a plain icon")
    cb_link_cards.setChecked(bool(core.config.get("appearance.link_cards", True)))
    cb_link_cards.toggled.connect(lambda v: core.config.set("appearance.link_cards", v))

    cb_repo_cards = QCheckBox("Show a card for folders that are git repositories")
    cb_repo_cards.setChecked(bool(core.config.get("appearance.repo_cards", True)))
    cb_repo_cards.toggled.connect(lambda v: core.config.set("appearance.repo_cards", v))

    cb_repo_changes = QCheckBox("Show the uncommitted change count on repository cards")
    cb_repo_changes.setChecked(bool(core.config.get("appearance.repo_card_changes", True)))
    cb_repo_changes.toggled.connect(lambda v: core.config.set("appearance.repo_card_changes", v))

    cards_hint = QLabel("Cards are drawn in the file area once thumbnails are at least 64 px.")
    cards_hint.setObjectName("MutedLabel")
    cards_hint.setWordWrap(True)

    cards_form.addRow("", cb_link_cards)
    cards_form.addRow("", cb_repo_cards)
    cards_form.addRow("", cb_repo_changes)
    cards_form.addRow("", cards_hint)

    form.addRow("Theme Preset:", combo_theme)
    form.addRow("Theme Actions:", theme_btns)
    form.addRow("Color Overrides:", color_row)
    form.addRow("Font Family:", font_combo)
    form.addRow("Font Size (pt):", spin_font)
    form.addRow("Grid Icon Size:", spin_icon)
    form.addRow("Thumbnail Size:", spin_thumb)
    form.addRow("Grid Spacing:", spin_spacing)
    form.addRow("Row Height:", spin_row_h)
    form.addRow("Layout Density:", combo_density)
    form.addRow("File Labels:", combo_labels)
    form.addRow("Animation Intensity:", combo_anim)
    form.addRow("Animation Speed:", spin_anim_spd)
    form.addRow("Accessibility:", cb_reduced)
    form.addRow("Chrome:", cb_toolbar)
    form.addRow("", cb_breadcrumbs)
    form.addRow("", cb_status)
    form.addRow("", cb_ext)
    lay.addWidget(layout_box)
    lay.addWidget(topbar_box)
    lay.addWidget(cards_box)
    lay.addLayout(form)
    lay.addStretch(1)
    return page


def build_files_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    cb_hidden = QCheckBox("Show hidden files (dotfiles) by default")
    cb_hidden.setChecked(bool(core.config.get("files.show_hidden", False)))
    cb_hidden.toggled.connect(lambda v: core.config.set("files.show_hidden", v))

    combo_view = QComboBox()
    combo_view.addItems(["grid", "detailed", "compact", "gallery", "media", "column", "tree"])
    combo_view.setCurrentText(str(core.config.get("files.default_view", "grid")))
    combo_view.currentTextChanged.connect(lambda v: core.config.set("files.default_view", v))

    combo_sort = QComboBox()
    combo_sort.addItems(["name", "size", "type", "modified"])
    combo_sort.setCurrentText(str(core.config.get("files.sort_by", "name")))
    combo_sort.currentTextChanged.connect(lambda v: core.config.set("files.sort_by", v))

    cb_asc = QCheckBox("Sort ascending")
    cb_asc.setChecked(bool(core.config.get("files.sort_ascending", True)))
    cb_asc.toggled.connect(lambda v: core.config.set("files.sort_ascending", v))

    cb_folders_first = QCheckBox("Show folders before files")
    cb_folders_first.setChecked(bool(core.config.get("files.folders_first", True)))
    cb_folders_first.toggled.connect(lambda v: core.config.set("files.folders_first", v))

    cb_calc_sz = QCheckBox("Calculate folder sizes asynchronously in Inspector")
    cb_calc_sz.setChecked(bool(core.config.get("files.calculate_folder_sizes", True)))
    cb_calc_sz.toggled.connect(lambda v: core.config.set("files.calculate_folder_sizes", v))

    cb_symlinks = QCheckBox("Follow symbolic links when inspecting directories")
    cb_symlinks.setChecked(bool(core.config.get("files.follow_symlinks", False)))
    cb_symlinks.toggled.connect(lambda v: core.config.set("files.follow_symlinks", v))

    cb_thumbs = QCheckBox("Generate lazy thumbnails for images, videos, and PDFs")
    cb_thumbs.setChecked(bool(core.config.get("files.generate_thumbnails", True)))
    cb_thumbs.toggled.connect(lambda v: core.config.set("files.generate_thumbnails", v))

    cb_qf = QCheckBox("Enable the quick filter bar (Ctrl+Shift+F) to narrow a folder by name as you type")
    cb_qf.setChecked(bool(core.config.get("files.quick_filter_enabled", True)))
    cb_qf.toggled.connect(lambda v: core.config.set("files.quick_filter_enabled", v))
    cb_qf_keep = QCheckBox("Keep the filter text when moving to another folder")
    cb_qf_keep.setChecked(bool(core.config.get("files.quick_filter_keep_on_navigate", False)))
    cb_qf_keep.toggled.connect(lambda v: core.config.set("files.quick_filter_keep_on_navigate", v))

    combo_menu = QComboBox()
    combo_menu.addItems(["compact", "full"])
    combo_menu.setCurrentText(str(core.config.get("files.context_menu_style", "compact")))
    combo_menu.currentTextChanged.connect(lambda v: core.config.set("files.context_menu_style", v))

    cb_tags = QCheckBox("Enable tags and stars (stored in file metadata, shown in the Tags column and sidebar)")
    cb_tags.setChecked(bool(core.config.get("files.tags_enabled", True)))
    cb_tags.toggled.connect(lambda v: core.config.set("files.tags_enabled", v))
    combo_group = QComboBox()
    combo_group.addItems(["none", "type", "date", "size", "name"])
    combo_group.setCurrentText(str(core.config.get("files.group_by", "none")))
    combo_group.currentTextChanged.connect(lambda v: core.config.set("files.group_by", v))
    cb_remember_view = QCheckBox("Remember the view mode separately for each folder")
    cb_remember_view.setChecked(bool(core.config.get("files.remember_view_per_folder", True)))
    cb_remember_view.toggled.connect(lambda v: core.config.set("files.remember_view_per_folder", v))
    cb_media_hover = QCheckBox("Show a still frame when hovering a video in Media view")
    cb_media_hover.setChecked(bool(core.config.get("files.media_video_hover_preview", True)))
    cb_media_hover.toggled.connect(lambda v: core.config.set("files.media_video_hover_preview", v))
    spin_row_h = QSpinBox()
    spin_row_h.setRange(90, 400)
    spin_row_h.setSuffix(" px")
    spin_row_h.setValue(int(core.config.get("files.media_row_height", 180)))
    spin_row_h.valueChanged.connect(lambda v: core.config.set("files.media_row_height", int(v)))
    spin_card_w = QSpinBox()
    spin_card_w.setRange(160, 520)
    spin_card_w.setSuffix(" px")
    spin_card_w.setValue(int(core.config.get("files.media_video_card_width", 280)))
    spin_card_w.valueChanged.connect(lambda v: core.config.set("files.media_video_card_width", int(v)))
    cb_media_duration = QCheckBox("Show video duration badges")
    cb_media_duration.setChecked(bool(core.config.get("files.media_show_duration", True)))
    cb_media_duration.toggled.connect(lambda v: core.config.set("files.media_show_duration", v))
    cb_media_dims = QCheckBox("Show file name and pixel size when hovering a photo")
    cb_media_dims.setChecked(bool(core.config.get("files.media_show_dimensions", True)))
    cb_media_dims.toggled.connect(lambda v: core.config.set("files.media_show_dimensions", v))

    spin_list_icon = QSpinBox()
    spin_list_icon.setRange(16, 48)
    spin_list_icon.setSuffix(" px")
    spin_list_icon.setValue(int(core.config.get("files.list_icon_size", 32) or 20))
    spin_list_icon.setToolTip("Icon size in list and compact views. Icon packs with fine detail need more room.")
    spin_list_icon.valueChanged.connect(lambda v: core.config.set("files.list_icon_size", int(v)))
    form.addRow("List icon size:", spin_list_icon)
    form.addRow("Context Menu:", combo_menu)
    cb_quick = QCheckBox("Show a quick action by file type (Extract Here, Copy Image, Add to Queue, Copy Text, Copy Video Details)")
    cb_quick.setChecked(bool(core.config.get("files.quick_actions", True)))
    cb_quick.toggled.connect(lambda v: core.config.set("files.quick_actions", v))
    form.addRow("Quick Actions:", cb_quick)
    cb_live = QCheckBox("Update folder views when files change outside NookFM (and leave a folder that was deleted)")
    cb_live.setChecked(bool(core.config.get("files.live_refresh", True)))
    cb_live.toggled.connect(lambda v: core.config.set("files.live_refresh", v))
    form.addRow("Live Refresh:", cb_live)
    cb_rep = QCheckBox("When a paste or drop replaces a file, send the old one to Trash (so Undo can bring it back)")
    cb_rep.setChecked(bool(core.config.get("files.replace_to_trash", True)))
    cb_rep.toggled.connect(lambda v: core.config.set("files.replace_to_trash", v))
    form.addRow("Replace:", cb_rep)
    cb_du = QCheckBox("Show Disk Usage in folder menus")
    cb_du.setChecked(bool(core.config.get("files.disk_usage", True)))
    cb_du.toggled.connect(lambda v: core.config.set("files.disk_usage", v))
    form.addRow("Disk Usage:", cb_du)
    cb_dupes = QCheckBox("Show Find Duplicate Files in folder menus")
    cb_dupes.setChecked(bool(core.config.get("files.duplicate_finder", True)))
    cb_dupes.toggled.connect(lambda v: core.config.set("files.duplicate_finder", v))
    form.addRow("Duplicates:", cb_dupes)
    cb_cmp = QCheckBox("Show Compare Files when exactly two files are selected")
    cb_cmp.setChecked(bool(core.config.get("files.compare_files", True)))
    cb_cmp.toggled.connect(lambda v: core.config.set("files.compare_files", v))
    form.addRow("Compare:", cb_cmp)

    spin_max_mb = QSpinBox()
    spin_max_mb.setRange(1, 500)
    spin_max_mb.setSuffix(" MiB")
    spin_max_mb.setValue(int(core.config.get("files.max_thumbnail_mb", 25)))
    spin_max_mb.valueChanged.connect(lambda v: core.config.set("files.max_thumbnail_mb", v))

    combo_hover_f, spin_hover_delay_f = _make_hover_select_controls(core)

    cb_spring = QCheckBox("Auto-open folders, tabs, breadcrumbs & sidebar shortcuts when hovering with dragged items")
    cb_spring.setChecked(bool(core.config.get("files.spring_loaded_enabled", True)))
    cb_spring.toggled.connect(lambda v: core.config.set("files.spring_loaded_enabled", v))

    spin_spring_delay = QSpinBox()
    spin_spring_delay.setRange(250, 2000)
    spin_spring_delay.setSingleStep(50)
    spin_spring_delay.setSuffix(" ms")
    spin_spring_delay.setValue(int(core.config.get("files.spring_loaded_delay_ms", 650)))
    spin_spring_delay.valueChanged.connect(lambda v: core.config.set("files.spring_loaded_delay_ms", v))

    form.addRow("Hidden Files:", cb_hidden)
    form.addRow("Default View Mode:", combo_view)
    form.addRow("Default Sort:", combo_sort)
    form.addRow("", cb_asc)
    form.addRow("", cb_folders_first)
    form.addRow("Hover Selection:", combo_hover_f)
    cb_hover_open = QCheckBox("Select on hover, open on single click (all views)")
    cb_hover_open.setToolTip("The item under the pointer is selected; one click opens it. Overrides the single/double click setting while on.")
    cb_hover_open.setChecked(bool(core.config.get("files.hover_open", False)))
    cb_hover_open.toggled.connect(lambda v: core.config.set("files.hover_open", bool(v)))
    form.addRow("", cb_hover_open)
    from nookfm.ui.name_display import MODE_LABELS, MODES

    combo_names = QComboBox()
    for _m in MODES:
        combo_names.addItem(MODE_LABELS[_m], _m)
    combo_names.setCurrentIndex(max(0, combo_names.findData(str(core.config.get("files.name_display", "expand")))))
    combo_names.currentIndexChanged.connect(lambda _i: core.config.set("files.name_display", str(combo_names.currentData())))
    form.addRow("Long file names:", combo_names)
    cb_name_tip = QCheckBox("Also show a tooltip with the full name for cut-off names")
    cb_name_tip.setChecked(bool(core.config.get("files.name_tooltip", True)))
    cb_name_tip.toggled.connect(lambda v: core.config.set("files.name_tooltip", bool(v)))
    form.addRow("", cb_name_tip)
    spin_name_delay = QSpinBox()
    spin_name_delay.setRange(0, 2000)
    spin_name_delay.setSingleStep(50)
    spin_name_delay.setSuffix(" ms")
    spin_name_delay.setValue(int(core.config.get("files.name_hover_delay_ms", 250)))
    spin_name_delay.valueChanged.connect(lambda v: core.config.set("files.name_hover_delay_ms", int(v)))
    form.addRow("Tooltip delay:", spin_name_delay)
    from nookfm.ui import web_tab

    cb_browser = QCheckBox("Built-in browser for pasted web addresses")
    cb_browser.setToolTip(web_tab.COST_NOTE)
    cb_browser.setChecked(bool(core.config.get("browser.builtin", False)))
    cb_browser.toggled.connect(lambda v: core.config.set("browser.builtin", bool(v)))
    form.addRow("Web tab:", cb_browser)
    cmb_pt = QComboBox()
    for label, key in (("Follow the app theme", "auto"), ("Always dark", "dark"), ("Always light", "light")):
        cmb_pt.addItem(label, key)
    cmb_pt.setCurrentIndex(max(0, cmb_pt.findData(str(core.config.get("browser.page_theme", "auto")))))
    cmb_pt.currentIndexChanged.connect(lambda _i: core.config.set("browser.page_theme", cmb_pt.currentData()))
    cmb_pt.setToolTip("Dark pages use Chromium's forced dark rendering. Light pages are left as the site made them.")
    form.addRow("Page colours:", cmb_pt)
    cb_gesture = QCheckBox("Web pages need a click before video or audio plays")
    cb_gesture.setChecked(bool(core.config.get("browser.block_autoplay", True)))
    cb_gesture.toggled.connect(lambda v: core.config.set("browser.block_autoplay", bool(v)))
    form.addRow("Autoplay:", cb_gesture)
    cmb_link = QComboBox()
    cmb_link.addItem("Nook browser (web tab)", "nook")
    cmb_link.addItem("Default browser", "external")
    cmb_link.setCurrentIndex(max(0, cmb_link.findData(str(core.config.get("browser.link_open", "nook")))))
    cmb_link.currentIndexChanged.connect(lambda _i: core.config.set("browser.link_open", cmb_link.currentData()))
    cmb_link.setToolTip("Where a .url file opens. The preview card and the right-click menu always offer the other choice.")
    form.addRow("Open .url files in:", cmb_link)
    cb_ads = QCheckBox("Block ads and trackers in the web tab")
    cb_ads.setToolTip("A built-in blocker that uses EasyList-style filter lists. It is not the uBlock Origin extension.")
    cb_ads.setChecked(bool(core.config.get("browser.adblock", True)))

    def _ads_toggled(v: bool) -> None:
        core.config.set("browser.adblock", bool(v))
        if hasattr(core, "_adblocker"):
            core._adblocker.set_enabled(bool(v))

    cb_ads.toggled.connect(_ads_toggled)
    cb_ubo = QCheckBox("Use uBlock Origin scriptlets, redirects and site rules (GPLv3 parts)")
    cb_ubo.setToolTip("Runs uBlock Origin's own scriptlets and replacement resources, and the uBlock filter lists' site rules. Takes effect for pages opened afterwards.")
    cb_ubo.setChecked(bool(core.config.get("browser.adblock_ubo", True)))

    def _ubo_toggled(v: bool) -> None:
        core.config.set("browser.adblock_ubo", bool(v))
        if hasattr(core, "_adblocker"):
            from nookfm.web import ubo as _ubo

            core._adblocker.use_ubo = bool(v) and _ubo.available()

    cb_ubo.toggled.connect(_ubo_toggled)
    form.addRow("Ad blocker:", cb_ads)
    form.addRow("", cb_ubo)
    from nookfm.web.blocker import get_adblocker

    ads_status = QLabel(get_adblocker(core).status_text())
    ads_status.setWordWrap(True)
    ads_status.setObjectName("MutedLabel")
    btn_ads_update = QPushButton("Update lists")
    btn_ads_update.setToolTip("Download EasyList and EasyPrivacy (free) and use them")

    def _ads_update() -> None:
        btn_ads_update.setEnabled(False)
        ads_status.setText("Downloading lists...")
        blocker = get_adblocker(core)
        blocker.updated.connect(lambda text: (ads_status.setText(text), btn_ads_update.setEnabled(True)))
        blocker.update_lists()

    btn_ads_update.clicked.connect(_ads_update)
    ads_row = QHBoxLayout()
    ads_row.addWidget(btn_ads_update)
    ads_row.addWidget(ads_status, 1)
    form.addRow("", ads_row)
    cb_dl = QCheckBox("Media downloader in the web tab (audio and video)")
    cb_dl.setToolTip("Adds a Download button to the web tab. Needs yt-dlp and ffmpeg installed; spotdl is optional for Spotify.")
    cb_dl.setChecked(bool(core.config.get("browser.downloader", True)))
    cb_dl.toggled.connect(lambda v: core.config.set("browser.downloader", bool(v)))
    form.addRow("Downloader:", cb_dl)
    cb_bar_urls = QCheckBox("Open web addresses typed in the address bar")
    cb_bar_urls.setToolTip("Uses the web tab when it is on and installed, otherwise your default browser")
    cb_bar_urls.setChecked(bool(core.config.get("browser.address_bar_urls", True)))
    cb_bar_urls.toggled.connect(lambda v: core.config.set("browser.address_bar_urls", bool(v)))
    form.addRow("Address bar:", cb_bar_urls)
    lbl_browser = QLabel(web_tab.COST_NOTE + ("" if web_tab.webengine_available() else " Not installed now: addresses open in your default browser."))
    lbl_browser.setWordWrap(True)
    form.addRow("", lbl_browser)
    form.addRow("Hover Select Delay:", spin_hover_delay_f)
    form.addRow("Spring-Loaded Drag Hover:", cb_spring)
    form.addRow("Spring-Hover Delay:", spin_spring_delay)
    form.addRow("Folder Sizes:", cb_calc_sz)
    form.addRow("Symlinks:", cb_symlinks)
    form.addRow("Thumbnails:", cb_thumbs)
    form.addRow("Tags & stars:", cb_tags)
    form.addRow("Group detailed list by:", combo_group)
    form.addRow("Remember view:", cb_remember_view)
    form.addRow("Media row height:", spin_row_h)
    form.addRow("Video card width:", spin_card_w)
    form.addRow("Media extras:", cb_media_duration)
    form.addRow("", cb_media_dims)
    form.addRow("", cb_media_hover)
    form.addRow("Quick filter:", cb_qf)
    form.addRow("", cb_qf_keep)
    form.addRow("Max Thumbnail File Size:", spin_max_mb)
    lay.addLayout(form)

    cols_box = QGroupBox("Detailed View Visible Columns")
    cols_lay = QHBoxLayout(cols_box)
    vis = set(core.config.get("files.visible_columns", ["name", "size", "type", "modified", "git", "permissions"]) or [])
    for col_id, title in (("size", "Size"), ("type", "Type"), ("modified", "Modified"), ("git", "Git"), ("permissions", "Permissions"), ("tags", "Tags")):
        cb = QCheckBox(title)
        cb.setChecked(col_id in vis)
        cb.toggled.connect(lambda checked, cid=col_id: _toggle_list_item(core, "files.visible_columns", cid, checked))
        cols_lay.addWidget(cb)
    term_box = QGroupBox("Embedded Terminal")
    term_form = QFormLayout(term_box)
    cb_term = QCheckBox("Allow the terminal panel (Ctrl+`)")
    cb_term.setChecked(bool(core.config.get("terminal.panel", True)))
    cb_term.toggled.connect(lambda v: core.config.set("terminal.panel", v))

    cb_term_follow = QCheckBox("Follow the folder you navigate to")
    cb_term_follow.setChecked(bool(core.config.get("terminal.follow_directory", True)))
    cb_term_follow.toggled.connect(lambda v: core.config.set("terminal.follow_directory", v))

    ed_term_shell = QLineEdit(str(core.config.get("terminal.shell", "") or ""))
    ed_term_shell.setPlaceholderText("Empty means $SHELL, then bash, then sh")
    ed_term_shell.editingFinished.connect(lambda: core.config.set("terminal.shell", ed_term_shell.text().strip()))

    spin_term_size = QSpinBox()
    spin_term_size.setRange(7, 20)
    spin_term_size.setValue(int(core.config.get("terminal.font_size", 10)))
    spin_term_size.valueChanged.connect(lambda v: core.config.set("terminal.font_size", v))

    spin_term_height = QSpinBox()
    spin_term_height.setRange(120, 600)
    spin_term_height.setSingleStep(20)
    spin_term_height.setSuffix(" px")
    spin_term_height.setValue(int(core.config.get("terminal.height", 220)))
    spin_term_height.valueChanged.connect(lambda v: core.config.set("terminal.height", v))

    term_form.addRow("", cb_term)
    term_form.addRow("", cb_term_follow)
    term_form.addRow("Shell:", ed_term_shell)
    term_form.addRow("Font size:", spin_term_size)
    term_form.addRow("Panel height:", spin_term_height)

    bar_box = QGroupBox("Music Bar")
    bar_form = QFormLayout(bar_box)
    cb_bar = QCheckBox("Show the persistent music bar")
    cb_bar.setChecked(bool(core.config.get("player.music_bar", True)))
    cb_bar.toggled.connect(lambda v: core.config.set("player.music_bar", v))

    cb_bar_open = QCheckBox("Double-clicking a song plays it in the music bar")
    cb_bar_open.setChecked(bool(core.config.get("player.open_audio_in_bar", True)))
    cb_bar_open.toggled.connect(lambda v: core.config.set("player.open_audio_in_bar", v))

    cb_bar_restore = QCheckBox("Bring back the last queue when the app starts (paused)")
    cb_bar_restore.setChecked(bool(core.config.get("player.restore_on_start", True)))
    cb_bar_restore.toggled.connect(lambda v: core.config.set("player.restore_on_start", v))

    combo_repeat = QComboBox()
    for label, value in (("No repeat", "off"), ("Repeat the queue", "all"), ("Repeat one track", "one")):
        combo_repeat.addItem(label, value)
    combo_repeat.setCurrentIndex(max(0, combo_repeat.findData(str(core.config.get("player.repeat", "off")))))
    combo_repeat.currentIndexChanged.connect(
        lambda i: core.config.set("player.repeat", str(combo_repeat.itemData(i) or "off"))
    )

    cb_shuffle = QCheckBox("Shuffle the queue")
    cb_shuffle.setChecked(bool(core.config.get("player.shuffle", False)))
    cb_shuffle.toggled.connect(lambda v: core.config.set("player.shuffle", v))

    bar_form.addRow("", cb_bar)
    bar_form.addRow("", cb_bar_open)
    bar_form.addRow("", cb_bar_restore)
    bar_form.addRow("On track end:", combo_repeat)
    bar_form.addRow("", cb_shuffle)

    lay.addWidget(term_box)
    lay.addWidget(bar_box)
    lay.addWidget(cols_box)
    lay.addStretch(1)
    return page


def build_sidebars_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    cb_left = QCheckBox("Show the navigation sidebar")
    cb_left.setChecked(bool(core.config.get("sidebars.left_visible", True)))
    cb_left.toggled.connect(lambda v: core.config.set("sidebars.left_visible", v))

    combo_side = QComboBox()
    combo_side.addItems(["left", "right"])
    combo_side.setCurrentText(str(core.config.get("sidebars.left_side", "left")))
    combo_side.setToolTip("Which side the navigation sidebar sits on")
    combo_side.currentTextChanged.connect(lambda v: core.config.set("sidebars.left_side", v))

    spin_lw = QSpinBox()
    spin_lw.setRange(150, 420)
    spin_lw.setSuffix(" px")
    spin_lw.setValue(int(core.config.get("sidebars.left_width", 220)))
    spin_lw.valueChanged.connect(lambda v: core.config.set("sidebars.left_width", v))

    combo_density = QComboBox()
    combo_density.addItems(["comfortable", "compact"])
    combo_density.setCurrentText(str(core.config.get("sidebars.density", "comfortable")))
    combo_density.currentTextChanged.connect(lambda v: core.config.set("sidebars.density", v))

    cb_icons = QCheckBox("Show icons next to sidebar entries")
    cb_icons.setChecked(bool(core.config.get("sidebars.show_icons", True)))
    cb_icons.toggled.connect(lambda v: core.config.set("sidebars.show_icons", v))

    cb_current = QCheckBox("Highlight the sidebar place that matches the current folder")
    cb_current.setChecked(bool(core.config.get("sidebars.highlight_current", True)))
    cb_current.toggled.connect(lambda v: core.config.set("sidebars.highlight_current", v))

    cb_right = QCheckBox("Show the right panel")
    cb_right.setChecked(bool(core.config.get("sidebars.right_visible", True)))
    cb_right.toggled.connect(lambda v: core.config.set("sidebars.right_visible", v))

    spin_rw = QSpinBox()
    spin_rw.setRange(200, 520)
    spin_rw.setSuffix(" px")
    spin_rw.setValue(int(core.config.get("sidebars.right_width", 290)))
    spin_rw.valueChanged.connect(lambda v: core.config.set("sidebars.right_width", v))

    combo_rtab = QComboBox()
    combo_rtab.addItems(["overview", "changes", "activity", "history"])
    combo_rtab.setCurrentText(str(core.config.get("sidebars.default_right_tab", "overview")))
    combo_rtab.currentTextChanged.connect(lambda v: core.config.set("sidebars.default_right_tab", v))

    form.addRow("Navigation sidebar:", cb_left)
    form.addRow("", cb_current)
    cb_rail = QCheckBox("Icons-only left sidebar (narrow rail, names in tooltips)")
    cb_rail.setChecked(bool(core.config.get("sidebars.icons_only", False)))
    cb_rail.toggled.connect(lambda v: core.config.set("sidebars.icons_only", bool(v)))
    form.addRow("", cb_rail)
    spin_rail_w = QSpinBox()
    spin_rail_w.setRange(32, 72)
    spin_rail_w.setSuffix(" px")
    spin_rail_w.setValue(int(core.config.get("sidebars.rail_width", 40)))
    spin_rail_w.valueChanged.connect(lambda v: core.config.set("sidebars.rail_width", int(v)))
    form.addRow("Rail width:", spin_rail_w)
    spin_rail_i = QSpinBox()
    spin_rail_i.setRange(14, 28)
    spin_rail_i.setSuffix(" px")
    spin_rail_i.setValue(int(core.config.get("sidebars.rail_icon_size", 18)))
    spin_rail_i.valueChanged.connect(lambda v: core.config.set("sidebars.rail_icon_size", int(v)))
    form.addRow("Rail icon size:", spin_rail_i)
    spin_prev_h = QSpinBox()
    spin_prev_h.setRange(80, 900)
    spin_prev_h.setSuffix(" px")
    spin_prev_h.setValue(int(core.config.get("inspector.preview_height", 240)))
    spin_prev_h.valueChanged.connect(lambda v: core.config.set("inspector.preview_height", int(v)))
    form.addRow("Right panel preview height:", spin_prev_h)
    btn_panel = QPushButton("Customize right panel...")
    btn_panel.setToolTip("Sections, order and the quick-action buttons of the right panel")

    def _open_panel_editor() -> None:
        from nookfm.core.custom_actions import load_actions as _load_custom
        from nookfm.ui.inspector_layout import InspectorLayoutDialog

        InspectorLayoutDialog(core.config, [a.name for a in _load_custom(core.config)], btn_panel).exec()

    btn_panel.clicked.connect(_open_panel_editor)
    form.addRow("", btn_panel)
    combo_addr = QComboBox()
    combo_addr.addItem("Top", "top")
    combo_addr.addItem("Bottom", "bottom")
    combo_addr.setCurrentIndex(max(0, combo_addr.findData(str(core.config.get("appearance.address_bar_position", "top")))))
    combo_addr.currentIndexChanged.connect(lambda _i: core.config.set("appearance.address_bar_position", str(combo_addr.currentData())))
    form.addRow("Address bar position:", combo_addr)
    form.addRow("Side:", combo_side)
    form.addRow("Width:", spin_lw)
    form.addRow("Density:", combo_density)
    form.addRow("Icons:", cb_icons)
    form.addRow("Show right panel:", cb_right)
    form.addRow("Right width:", spin_rw)
    form.addRow("Right panel opens on:", combo_rtab)
    lay.addLayout(form)

    cb_side_dl = QCheckBox("Show the Downloader section (paste a link, download audio or video)")
    cb_side_dl.setChecked(bool(core.config.get("sidebars.downloader", True)))
    cb_side_dl.toggled.connect(lambda v: core.config.set("sidebars.downloader", bool(v)))
    form.addRow("Downloader:", cb_side_dl)
    order_box = QGroupBox("Sidebar Sections (tick to show, order and names below)")
    order_lay = QVBoxLayout(order_box)
    section_list = QListWidget()
    section_list.setObjectName("SidebarSectionList")
    section_list.setFixedHeight(170)
    labels = {
        "places": "Places (Home, Desktop, Documents...)",
        "library": "Library (Recent Files, Trash)",
        "favorites": "Starred / Favorites",
        "bookmarks": "Bookmarks",
        "devices": "Drives & Network",
        "tags": "Tags",
        "custom": "Custom Shortcuts",
    }
    visible_sections = set(core.config.get("sidebars.visible_sections", list(labels)) or [])
    order = [s for s in (core.config.get("sidebars.section_order", []) or []) if s in labels]
    for sid in labels:
        if sid not in order:
            order.append(sid)

    def refresh_list() -> None:
        section_list.blockSignals(True)
        section_list.clear()
        titles = core.config.get("sidebars.section_titles", {}) or {}
        for sid in order:
            name = str((titles or {}).get(sid, "") or "").strip() or labels[sid]
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, sid)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if sid in visible_sections else Qt.CheckState.Unchecked)
            section_list.addItem(item)
        section_list.blockSignals(False)

    def save_order() -> None:
        core.config.set("sidebars.section_order", list(order))

    def save_visible() -> None:
        core.config.set("sidebars.visible_sections", [sid for sid in order if sid in visible_sections])

    def on_item_changed(item) -> None:
        sid = item.data(Qt.ItemDataRole.UserRole)
        if item.checkState() == Qt.CheckState.Checked:
            visible_sections.add(sid)
        else:
            visible_sections.discard(sid)
        save_visible()

    refresh_list()
    section_list.itemChanged.connect(on_item_changed)
    order_lay.addWidget(section_list)

    btn_row = QHBoxLayout()
    btn_up = QPushButton("Move Up")
    btn_down = QPushButton("Move Down")
    btn_rename = QPushButton("Rename...")
    btn_row.addWidget(btn_up)
    btn_row.addWidget(btn_down)
    btn_row.addWidget(btn_rename)
    btn_row.addStretch(1)
    order_lay.addLayout(btn_row)

    def move(delta: int) -> None:
        row = section_list.currentRow()
        target = row + delta
        if row < 0 or not (0 <= target < len(order)):
            return
        order[row], order[target] = order[target], order[row]
        save_order()
        refresh_list()
        section_list.setCurrentRow(target)

    def rename() -> None:
        item = section_list.currentItem()
        if item is None:
            return
        sid = item.data(Qt.ItemDataRole.UserRole)
        titles = dict(core.config.get("sidebars.section_titles", {}) or {})
        current = str(titles.get(sid, "") or labels[sid])
        text, ok = QInputDialog.getText(order_box, "Rename section", "Section name:", text=current)
        if not ok:
            return
        value = str(text).strip()
        if not value or value == labels[sid]:
            titles.pop(sid, None)
        else:
            titles[sid] = value
        core.config.set("sidebars.section_titles", titles)
        refresh_list()

    btn_up.clicked.connect(lambda: move(-1))
    btn_down.clicked.connect(lambda: move(1))
    btn_rename.clicked.connect(rename)
    lay.addWidget(order_box)

    tabs_box = QGroupBox("Right Panel Tabs")
    tabs_lay = QHBoxLayout(tabs_box)
    right_tabs = set(core.config.get("sidebars.right_tabs", ["overview", "changes", "activity", "history"]) or [])
    for tid, label in (("overview", "Overview"), ("changes", "Changes"), ("activity", "Activity"), ("history", "History")):
        cb = QCheckBox(label)
        cb.setChecked(tid in right_tabs)
        cb.toggled.connect(lambda checked, t=tid: _toggle_list_item(core, "sidebars.right_tabs", t, checked))
        tabs_lay.addWidget(cb)
    lay.addWidget(tabs_box)

    combo_pin = QComboBox()
    combo_pin.addItems(["", "overview", "changes", "activity", "history"])
    combo_pin.setCurrentText(str(core.config.get("sidebars.right_pinned_tab", "") or ""))
    combo_pin.setToolTip("A tab that stays visible even when its box above is unticked")
    combo_pin.currentTextChanged.connect(lambda v: core.config.set("sidebars.right_pinned_tab", v))
    pin_row = QHBoxLayout()
    pin_row.addWidget(QLabel("Always show tab:"))
    pin_row.addWidget(combo_pin, 1)
    lay.addLayout(pin_row)

    btn_reset = QPushButton("Reset sidebar layout")
    btn_reset.setObjectName("GhostButton")
    btn_reset.clicked.connect(lambda: _reset_sidebars(core))
    lay.addWidget(btn_reset)
    lay.addStretch(1)
    return page


def _reset_sidebars(core: NookCoreApp) -> None:
    defaults = {
        "sidebars.left_visible": True,
        "sidebars.left_width": 220,
        "sidebars.left_side": "left",
        "sidebars.density": "comfortable",
        "sidebars.show_icons": True,
        "sidebars.right_visible": True,
        "sidebars.right_width": 290,
        "sidebars.default_right_tab": "overview",
        "sidebars.visible_sections": ["places", "library", "bookmarks", "devices", "tags"],
        "sidebars.collapsed_sections": [],
        "sidebars.section_order": ["places", "library", "favorites", "bookmarks", "devices", "tags", "custom"],
        "sidebars.section_titles": {},
        "sidebars.right_tabs": ["overview", "changes", "activity", "history"],
        "sidebars.right_pinned_tab": "",
    }
    for key, value in defaults.items():
        core.config.set(key, value)


def _pick_dir(parent: QWidget, line_edit: QLineEdit, on_change) -> None:
    d = QFileDialog.getExistingDirectory(parent, "Select Directory", line_edit.text())
    if d:
        line_edit.setText(d)
        on_change(d)


def _pick_color(parent: QWidget, core: NookCoreApp, key: str) -> None:
    col = QColorDialog.getColor(parent=parent, title="Select Color")
    if col.isValid():
        core.config.set(key, col.name())


def _reset_colors(core: NookCoreApp) -> None:
    for k in ("appearance.accent_color", "appearance.bg_color", "appearance.text_color", "appearance.selection_color"):
        core.config.set(k, "")


def _save_custom_theme(core: NookCoreApp, parent: QWidget, combo: QComboBox) -> None:
    name, ok = QInputDialog.getText(parent, "Save Custom Theme", "Theme name:")
    if ok and name.strip():
        core.themes.save_custom_theme(name.strip())
        combo.clear()
        combo.addItems(core.themes.list_theme_names())
        combo.setCurrentText(name.strip())


def _export_theme(core: NookCoreApp, parent: QWidget) -> None:
    path, _ = QFileDialog.getSaveFileName(parent, "Export Theme", "nookfm_theme.json", "JSON (*.json)")
    if path:
        core.themes.export_theme(Path(path))


def _import_theme(core: NookCoreApp, parent: QWidget, combo: QComboBox) -> None:
    path, _ = QFileDialog.getOpenFileName(parent, "Import Theme", "", "JSON (*.json)")
    if path:
        try:
            name = core.themes.import_theme(Path(path))
            combo.clear()
            combo.addItems(core.themes.list_theme_names())
            combo.setCurrentText(name)
        except Exception as exc:
            QMessageBox.warning(parent, "Import Failed", str(exc))


def _toggle_list_item(core: NookCoreApp, key: str, value: str, checked: bool) -> None:
    cur = list(core.config.get(key, []) or [])
    if checked and value not in cur:
        cur.append(value)
    elif not checked and value in cur:
        cur.remove(value)
    if key == "files.visible_columns" and "name" not in cur:
        cur.insert(0, "name")
    core.config.set(key, cur)


def _set_topbar_element(core: NookCoreApp, key: str, visible: bool) -> None:
    cur = dict(DEFAULT_TOPBAR_ELEMENTS)
    raw = core.config.get("appearance.topbar_elements", {})
    if isinstance(raw, dict):
        cur.update(raw)
    cur[key] = bool(visible)
    core.config.set("appearance.topbar_elements", cur)


def _make_hover_select_controls(core: NookCoreApp) -> tuple[QComboBox, QSpinBox]:
    combo = QComboBox()
    options = [
        ("single_click_only", "Select on hover in single-click mode"),
        ("always", "Always select items on hover"),
        ("off", "Disabled (click only)"),
    ]
    for mode_id, label in options:
        combo.addItem(label, mode_id)
    cur_mode = str(core.config.get("files.hover_select_mode", "single_click_only"))
    idx = combo.findData(cur_mode)
    if idx >= 0:
        combo.setCurrentIndex(idx)

    def _on_mode(i: int) -> None:
        val = str(combo.itemData(i) or "single_click_only")
        core.config.set("files.hover_select_mode", val)
        core.config.set("files.single_click_select", val != "off")

    combo.currentIndexChanged.connect(_on_mode)

    spin = QSpinBox()
    spin.setRange(0, 1500)
    spin.setSingleStep(25)
    spin.setSuffix(" ms (0 = instant)")
    spin.setValue(int(core.config.get("files.hover_select_delay_ms", 180)))
    spin.valueChanged.connect(lambda v: core.config.set("files.hover_select_delay_ms", v))
    return combo, spin
