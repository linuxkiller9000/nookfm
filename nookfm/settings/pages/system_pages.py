"""Settings pages: Plugins, Keyboard Shortcuts (conflict detection), and Advanced."""

from __future__ import annotations

import copy
import platform
import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nookfm import __plugin_api_version__, __version__
from nookfm.core.application import NookCoreApp
from nookfm.core.config import DEFAULT_SHORTCUTS
from nookfm.filesystem.browser import format_size


def build_plugins_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)

    dir_lbl = QLabel(f"Plugin Directory: {core.plugins.plugins_dir}\nAPI Version: {__plugin_api_version__} · Note: In-process plugins run with full user permissions.")
    dir_lbl.setWordWrap(True)
    dir_lbl.setObjectName("SecondaryLabel")
    lay.addWidget(dir_lbl)

    lst = QListWidget()
    details = QPlainTextEdit()
    details.setReadOnly(True)
    details.setMaximumHeight(130)

    def refresh() -> None:
        lst.clear()
        for pl in core.plugins.list_plugins():
            state = "ACTIVE" if pl.loaded else ("ERROR" if pl.error else "DISABLED")
            item = QListWidgetItem(f"[{state}] {pl.manifest.name} v{pl.manifest.version} ({pl.manifest.plugin_id})")
            item.setData(Qt.ItemDataRole.UserRole, pl.manifest.plugin_id)
            lst.addItem(item)

    def show_sel() -> None:
        item = lst.currentItem()
        if not item:
            details.clear()
            return
        pid = item.data(Qt.ItemDataRole.UserRole)
        pl = next((p for p in core.plugins.list_plugins() if p.manifest.plugin_id == pid), None)
        if not pl:
            return
        m = pl.manifest
        txt = (
            f"ID: {m.plugin_id}\n"
            f"Author: {m.author} · Version: {m.version} · Min API: {m.min_api_version}\n"
            f"Description: {m.description}\n"
            f"Capabilities: {', '.join(m.capabilities) or 'General'}\n"
            f"Permissions: {m.permissions_note}\n"
            f"Status: {'Loaded' if pl.loaded else 'Not Loaded'}\n"
        )
        if pl.error:
            txt += f"\nError:\n{pl.error}"
        details.setPlainText(txt)

    lst.currentItemChanged.connect(lambda *_: show_sel())

    btns = QHBoxLayout()
    btn_toggle = QPushButton("Enable / Disable")
    btn_reload = QPushButton("Reload")
    btn_install = QPushButton("Install from Folder...")
    btn_remove = QPushButton("Remove")

    def toggle_sel() -> None:
        it = lst.currentItem()
        if not it:
            return
        pid = it.data(Qt.ItemDataRole.UserRole)
        pl = next((p for p in core.plugins.list_plugins() if p.manifest.plugin_id == pid), None)
        if pl:
            core.plugins.set_enabled(pid, not pl.enabled)
            refresh()
            show_sel()

    def reload_sel() -> None:
        it = lst.currentItem()
        if it:
            core.plugins.reload_plugin(it.data(Qt.ItemDataRole.UserRole))
            refresh()
            show_sel()

    def install_dir() -> None:
        d = QFileDialog.getExistingDirectory(page, "Select Plugin Directory (with plugin.json)")
        if d:
            try:
                core.plugins.install_from_directory(Path(d))
                refresh()
            except Exception as exc:
                QMessageBox.warning(page, "Plugin Install Error", str(exc))

    def remove_sel() -> None:
        it = lst.currentItem()
        if it:
            pid = it.data(Qt.ItemDataRole.UserRole)
            core.plugins.remove_plugin(pid)
            refresh()
            details.clear()

    btn_toggle.clicked.connect(toggle_sel)
    btn_reload.clicked.connect(reload_sel)
    btn_install.clicked.connect(install_dir)
    btn_remove.clicked.connect(remove_sel)
    for b in (btn_toggle, btn_reload, btn_install, btn_remove):
        btns.addWidget(b)

    lay.addWidget(lst, 1)
    lay.addLayout(btns)
    lay.addWidget(details)
    refresh()
    return page


def build_keyboard_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)

    warn_lbl = QLabel("Edit key sequences (e.g. Ctrl+F). Conflicts are highlighted automatically.")
    warn_lbl.setObjectName("SecondaryLabel")
    lay.addWidget(warn_lbl)

    shortcuts = dict(core.config.get("shortcuts", DEFAULT_SHORTCUTS) or DEFAULT_SHORTCUTS)
    table = QTableWidget(len(DEFAULT_SHORTCUTS), 2)
    table.setHorizontalHeaderLabels(["Action", "Shortcut"])
    table.horizontalHeader().setStretchLastSection(True)

    keys = sorted(DEFAULT_SHORTCUTS.keys())
    for row, action_id in enumerate(keys):
        k_item = QTableWidgetItem(action_id.replace("_", " ").title())
        k_item.setFlags(k_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        k_item.setData(Qt.ItemDataRole.UserRole, action_id)
        v_item = QTableWidgetItem(shortcuts.get(action_id, DEFAULT_SHORTCUTS[action_id]))
        table.setItem(row, 0, k_item)
        table.setItem(row, 1, v_item)

    def check_conflicts_and_save(item: QTableWidgetItem) -> None:
        if item.column() != 1:
            return
        seen: dict[str, list[str]] = {}
        new_map: dict[str, str] = {}
        for r in range(table.rowCount()):
            aid = table.item(r, 0).data(Qt.ItemDataRole.UserRole)
            seq = table.item(r, 1).text().strip()
            new_map[aid] = seq
            if seq:
                seen.setdefault(seq.lower(), []).append(aid)
        dups = [f"{seq}: {', '.join(acts)}" for seq, acts in seen.items() if len(acts) > 1]
        if dups:
            warn_lbl.setText("Conflict detected: " + " | ".join(dups))
            warn_lbl.setStyleSheet("color: #f87171;")
        else:
            warn_lbl.setText("Shortcuts saved (no conflicts).")
            warn_lbl.setStyleSheet("")
            core.config.set("shortcuts", new_map)

    table.itemChanged.connect(check_conflicts_and_save)

    btn_reset = QPushButton("Reset All Shortcuts to Defaults")

    def reset_all() -> None:
        table.blockSignals(True)
        for r in range(table.rowCount()):
            aid = table.item(r, 0).data(Qt.ItemDataRole.UserRole)
            table.item(r, 1).setText(DEFAULT_SHORTCUTS[aid])
        table.blockSignals(False)
        core.config.set("shortcuts", copy.deepcopy(DEFAULT_SHORTCUTS))
        warn_lbl.setText("Shortcuts restored to defaults.")

    btn_reset.clicked.connect(reset_all)
    lay.addWidget(table, 1)
    lay.addWidget(btn_reset, alignment=Qt.AlignmentFlag.AlignLeft)
    return page


def build_advanced_page(core: NookCoreApp, parent: QWidget) -> QWidget:
    page = QWidget(parent)
    lay = QVBoxLayout(page)
    form = QFormLayout()

    combo_log = QComboBox()
    combo_log.addItems(["DEBUG", "INFO", "WARNING", "ERROR"])
    combo_log.setCurrentText(str(core.config.get("advanced.log_level", "INFO")))
    combo_log.currentTextChanged.connect(lambda v: core.config.set("advanced.log_level", v))

    spin_cache = QSpinBox()
    spin_cache.setRange(20, 1024)
    spin_cache.setSuffix(" MiB")
    spin_cache.setValue(int(core.config.get("advanced.thumbnail_cache_mb", 120)))
    spin_cache.valueChanged.connect(lambda v: core.config.set("advanced.thumbnail_cache_mb", v))

    cache_lbl = QLabel(f"Current thumbnail cache: {format_size(core.thumbnails.cache_size_bytes())}")
    btn_clear_cache = QPushButton("Clear Thumbnail Cache")

    def clear_cache() -> None:
        removed = core.thumbnails.clear()
        cache_lbl.setText(f"Cleared {removed} cached thumbnails (0 B)")

    btn_clear_cache.clicked.connect(clear_cache)

    form.addRow("Log Level:", combo_log)
    form.addRow("Max Thumbnail Cache:", spin_cache)
    form.addRow("Cache Status:", cache_lbl)
    form.addRow("", btn_clear_cache)
    lay.addLayout(form)

    cfg_btns = QHBoxLayout()
    btn_exp = QPushButton("Export Config...")
    btn_imp = QPushButton("Import Config...")
    btn_reset = QPushButton("Restore All Defaults")

    def export_cfg() -> None:
        p, _ = QFileDialog.getSaveFileName(page, "Export NookFM Config", "nookfm_config.json", "JSON (*.json)")
        if p:
            core.config.export_to(Path(p))

    def import_cfg() -> None:
        p, _ = QFileDialog.getOpenFileName(page, "Import NookFM Config", "", "JSON (*.json)")
        if p:
            try:
                core.config.import_from(Path(p))
                QMessageBox.information(page, "Imported", "Configuration imported successfully.")
            except Exception as exc:
                QMessageBox.warning(page, "Import Failed", str(exc))

    def reset_cfg() -> None:
        ans = QMessageBox.question(page, "Restore Defaults", "Reset all NookFM settings to defaults?")
        if ans == QMessageBox.StandardButton.Yes:
            core.config.reset_to_defaults()

    btn_exp.clicked.connect(export_cfg)
    btn_imp.clicked.connect(import_cfg)
    btn_reset.clicked.connect(reset_cfg)
    for b in (btn_exp, btn_imp, btn_reset):
        cfg_btns.addWidget(b)
    lay.addLayout(cfg_btns)

    from nookfm.core.rust_bridge import rust_backend_status

    rs = rust_backend_status()
    diag = QPlainTextEdit()
    diag.setReadOnly(True)
    diag_lines = [
        f"NookFM v{__version__} (Plugin API {__plugin_api_version__})",
        f"Core Backend: {'Rust (' + rs.name + ' v' + rs.version + ', ' + rs.target_arch + ')' if rs.active else 'Python fallback (' + rs.fallback_reason + ')'}",
        f"Python: {platform.python_version()} · OS: {platform.platform()}",
        f"Config: {core.paths.config_file}",
        f"SQLite History: {core.paths.history_db}",
        f"Plugins Dir: {core.paths.plugins_dir}",
        "",
        "System Utilities:",
    ]
    for bin_name in ("fd", "rg", "zoxide", "ffmpeg", "ffprobe", "magick", "convert", "soffice", "pdftoppm", "pandoc", "7z", "unrar", "gio", "xdg-open"):
        diag_lines.append(f"  {bin_name:12s}: {shutil.which(bin_name) or 'not found'}")
    diag.setPlainText("\n".join(diag_lines))
    lay.addWidget(QLabel("Diagnostics:"))
    lay.addWidget(diag, 1)
    return page
