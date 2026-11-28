"""ffc — Universal Offline Conversion Center Dialog."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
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
    QSplitter,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from nookfm.conversion.presets import ConversionPreset
from nookfm.conversion.registry import ConversionOptions
from nookfm.core.application import NookCoreApp
from nookfm.filesystem.browser import format_size
from nookfm.ui.dnd import extract_local_paths_from_mime
from nookfm.ui.qt_safety import clear_focus_safely, mark_destroyed


class _DropFileList(QListWidget):
    files_dropped = Signal(list)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        paths = extract_local_paths_from_mime(event.mimeData())
        if paths:
            self.files_dropped.emit(paths)
            event.acceptProposedAction()


class ConversionDialog(QDialog):
    """Full modular offline conversion studio backed by ffc + view-process."""

    def __init__(self, core: NookCoreApp, initial_sources: list[Path] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._core = core
        self.setWindowTitle("ffc — Universal Offline Conversion Center")
        self.resize(860, 560)
        self._sources: list[Path] = []

        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)

        # --- TAB 1: Convert & Batch Queue ---
        conv_tab = QWidget()
        conv_lay = QVBoxLayout(conv_tab)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        conv_lay.addWidget(splitter, 1)

        # Left: Source files & drag-and-drop
        left = QWidget()
        l_lay = QVBoxLayout(left)
        l_lay.setContentsMargins(0, 0, 6, 0)
        l_lay.addWidget(QLabel("Source Files (Drag & drop or add files/folders):"))
        self._src_list = _DropFileList(self)
        self._src_list.files_dropped.connect(self.add_sources)
        l_lay.addWidget(self._src_list, 1)

        src_btns = QHBoxLayout()
        btn_add = QPushButton("+ Add Files")
        btn_rem = QPushButton("Remove Selected")
        btn_clear = QPushButton("Clear")
        btn_add.clicked.connect(self._browse_sources)
        btn_rem.clicked.connect(self._remove_selected)
        btn_clear.clicked.connect(self._clear_sources)
        src_btns.addWidget(btn_add)
        src_btns.addWidget(btn_rem)
        src_btns.addWidget(btn_clear)
        l_lay.addLayout(src_btns)
        splitter.addWidget(left)

        # Right: Format, presets, parameters, safety options
        right = QWidget()
        r_lay = QVBoxLayout(right)
        r_lay.setContentsMargins(6, 0, 0, 0)

        preset_row = QHBoxLayout()
        self.preset_combo = QComboBox()
        self._reload_presets()
        self.preset_combo.currentIndexChanged.connect(self._apply_selected_preset)
        btn_save_preset = QPushButton("Save Preset")
        btn_save_preset.clicked.connect(self._save_preset)
        preset_row.addWidget(QLabel("Preset:"))
        preset_row.addWidget(self.preset_combo, 1)
        preset_row.addWidget(btn_save_preset)
        r_lay.addLayout(preset_row)

        form = QFormLayout()
        self.fmt_combo = QComboBox()
        self.fmt_combo.setEditable(False)

        out_row = QHBoxLayout()
        self.out_dir_edit = QLineEdit(str(core.config.get("conversion.default_output_dir", "") or ""))
        self.out_dir_edit.setPlaceholderText("Same folder as each source file")
        btn_out = QPushButton("Browse...")
        btn_out.clicked.connect(self._browse_output_dir)
        out_row.addWidget(self.out_dir_edit, 1)
        out_row.addWidget(btn_out)

        self.quality_combo = QComboBox()
        self.quality_combo.addItems(["fast", "balanced", "high"])
        self.quality_combo.setCurrentText(str(core.config.get("conversion.quality_preset", "balanced")))

        self.custom_q_spin = QSpinBox()
        self.custom_q_spin.setRange(0, 100)
        self.custom_q_spin.setSpecialValueText("Auto")

        self.res_edit = QLineEdit()
        self.res_edit.setPlaceholderText("e.g. 1280x720 or 800x600")

        self.fps_edit = QLineEdit()
        self.fps_edit.setPlaceholderText("e.g. 30 or 12 (GIF)")

        self.vcodec_edit = QLineEdit()
        self.vcodec_edit.setPlaceholderText("Auto (e.g. libx264, libvpx-vp9)")

        self.abitrate_edit = QLineEdit()
        self.abitrate_edit.setPlaceholderText("Auto (e.g. 192k, 320k)")

        self.pdf_pages_edit = QLineEdit()
        self.pdf_pages_edit.setPlaceholderText("All pages (e.g. 1-3)")

        self.naming_edit = QLineEdit(str(core.config.get("conversion.naming_pattern", "{stem}_converted")))
        self.collision_combo = QComboBox()
        self.collision_combo.addItems(["rename", "skip", "overwrite"])
        self.collision_combo.setCurrentText(str(core.config.get("conversion.collision_policy", "rename")))

        self.cb_meta = QCheckBox("Preserve metadata")
        self.cb_meta.setChecked(bool(core.config.get("conversion.preserve_metadata", True)))
        self.cb_trans = QCheckBox("Preserve transparency (flatten to white when unsupported)")
        self.cb_trans.setChecked(True)

        form.addRow("Output Format:", self.fmt_combo)
        form.addRow("Output Folder:", out_row)
        form.addRow("Quality Preset:", self.quality_combo)
        form.addRow("Custom Quality (1-100):", self.custom_q_spin)
        form.addRow("Resolution:", self.res_edit)
        form.addRow("Frame Rate (FPS):", self.fps_edit)
        form.addRow("Video Codec:", self.vcodec_edit)
        form.addRow("Audio Bitrate:", self.abitrate_edit)
        form.addRow("PDF Pages:", self.pdf_pages_edit)
        form.addRow("Naming Pattern:", self.naming_edit)
        form.addRow("Collision Policy:", self.collision_combo)
        form.addRow("", self.cb_meta)
        form.addRow("", self.cb_trans)
        r_lay.addLayout(form)

        self._support_note = QLabel("Originals are always preserved; outputs are written via validated temp files.")
        self._support_note.setObjectName("SecondaryLabel")
        self._support_note.setWordWrap(True)
        r_lay.addWidget(self._support_note)
        r_lay.addStretch(1)

        splitter.addWidget(right)
        splitter.setSizes([340, 480])

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.clicked.connect(self.reject)
        self._btn_start = QPushButton("Queue Conversion Batch")
        self._btn_start.setObjectName("PrimaryButton")
        self._btn_start.clicked.connect(self._start_batch)
        bottom.addWidget(btn_close)
        bottom.addWidget(self._btn_start)
        conv_lay.addLayout(bottom)

        tabs.addTab(conv_tab, "Convert & Batch")

        # --- TAB 2: Detected Engines & Arch Linux Capabilities ---
        eng_tab = QWidget()
        e_lay = QVBoxLayout(eng_tab)
        self._eng_list = QListWidget()
        e_lay.addWidget(QLabel("Detected Conversion Engines (live system probe):"))
        e_lay.addWidget(self._eng_list, 1)
        btn_reprobe = QPushButton("Re-detect Installed Engines")
        btn_reprobe.clicked.connect(self._populate_engines)
        e_lay.addWidget(btn_reprobe, alignment=Qt.AlignmentFlag.AlignLeft)
        tabs.addTab(eng_tab, "Engines & Capabilities")

        self._populate_engines()
        if initial_sources:
            self.add_sources(initial_sources)

    def _reload_presets(self) -> None:
        self.preset_combo.clear()
        self.preset_combo.addItem("(Custom settings)", None)
        for p in self._core.conversions.presets.list_presets():
            self.preset_combo.addItem(p.name, p)

    def _apply_selected_preset(self) -> None:
        preset: Optional[ConversionPreset] = self.preset_combo.currentData()
        if preset is None:
            return
        idx = self.fmt_combo.findText(preset.output_format)
        if idx >= 0:
            self.fmt_combo.setCurrentIndex(idx)
        self.quality_combo.setCurrentText(preset.quality_preset)
        self.custom_q_spin.setValue(preset.custom_quality or 0)
        self.res_edit.setText(preset.resolution)
        self.fps_edit.setText(str(preset.fps) if preset.fps else "")
        self.abitrate_edit.setText(preset.audio_bitrate)
        self.cb_meta.setChecked(preset.preserve_metadata)
        self.cb_trans.setChecked(preset.preserve_transparency)

    def _save_preset(self) -> None:
        fmt = self.fmt_combo.currentText().strip()
        if not fmt:
            return
        name, ok = QInputDialog.getText(self, "Save Preset", "Preset name:")
        if ok and name.strip():
            fps_val = float(self.fps_edit.text()) if self.fps_edit.text().strip().replace(".", "", 1).isdigit() else None
            p = ConversionPreset(
                name=name.strip(),
                output_format=fmt,
                quality_preset=self.quality_combo.currentText(),
                custom_quality=self.custom_q_spin.value() or None,
                resolution=self.res_edit.text().strip(),
                fps=fps_val,
                audio_bitrate=self.abitrate_edit.text().strip(),
                preserve_metadata=self.cb_meta.isChecked(),
                preserve_transparency=self.cb_trans.isChecked(),
            )
            self._core.conversions.presets.save_preset(p)
            self._reload_presets()

    def add_sources(self, paths: list[Path]) -> None:
        for p in paths:
            if p.exists() and p not in self._sources:
                self._sources.append(p)
                sz = "Folder" if p.is_dir() else format_size(p.stat().st_size)
                item = QListWidgetItem(f"{p.name}  ({sz})  —  {p.parent}")
                item.setData(Qt.ItemDataRole.UserRole, str(p))
                self._src_list.addItem(item)
        self._refresh_target_formats()

    def _browse_sources(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(self, "Select Files to Convert")
        if files:
            self.add_sources([Path(f) for f in files])

    def _remove_selected(self) -> None:
        for item in self._src_list.selectedItems():
            raw = item.data(Qt.ItemDataRole.UserRole)
            self._sources = [p for p in self._sources if str(p) != raw]
            self._src_list.takeItem(self._src_list.row(item))
        self._refresh_target_formats()

    def _clear_sources(self) -> None:
        self._sources.clear()
        self._src_list.clear()
        self._refresh_target_formats()

    def _browse_output_dir(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Output Directory")
        if d:
            self.out_dir_edit.setText(d)

    def _refresh_target_formats(self) -> None:
        current = self.fmt_combo.currentText()
        self.fmt_combo.clear()
        if not self._sources:
            return
        # Show formats supported for at least one source; warn if mixed batch
        union_targets: list[str] = []
        seen: set[str] = set()
        for src in self._sources:
            ext = self._core.conversions.source_extension(src)
            for tgt in self._core.conversions.registry.targets_for_extension(ext):
                if tgt not in seen:
                    seen.add(tgt)
                    union_targets.append(tgt)
        self.fmt_combo.addItems(union_targets)
        if current in union_targets:
            self.fmt_combo.setCurrentText(current)
        if not union_targets:
            self._support_note.setText("No installed conversion engine supports the selected source format(s). See 'Engines & Capabilities' tab.")
        else:
            self._support_note.setText(f"{len(union_targets)} supported output formats detected for selected inputs.")

    def _populate_engines(self) -> None:
        self._eng_list.clear()
        for st in self._core.conversions.registry.refresh_capabilities():
            badge = "AVAILABLE" if st.available else "MISSING"
            outs = ", ".join(sorted(st.supported_outputs)) or "None"
            text = (
                f"[{badge}] {st.name}\n"
                f"  Details: {st.details}\n"
                f"  Output formats: {outs}\n"
                f"  Arch install: {st.arch_install_hint}"
            )
            self._eng_list.addItem(text)
        self._refresh_target_formats()

    def _start_batch(self) -> None:
        if not self._sources:
            QMessageBox.information(self, "ffc", "Add at least one file or folder to convert.")
            return
        fmt = self.fmt_combo.currentText().strip()
        if not fmt:
            QMessageBox.warning(self, "ffc", "Select a supported output format.")
            return

        out_dir = Path(self.out_dir_edit.text().strip()).expanduser() if self.out_dir_edit.text().strip() else None
        fps_txt = self.fps_edit.text().strip()
        fps_val = float(fps_txt) if fps_txt.replace(".", "", 1).isdigit() else None

        opts = ConversionOptions(
            output_format=fmt,
            output_dir=out_dir,
            quality_preset=self.quality_combo.currentText(),
            custom_quality=self.custom_q_spin.value() or None,
            resolution=self.res_edit.text().strip(),
            fps=fps_val,
            video_codec=self.vcodec_edit.text().strip(),
            audio_bitrate=self.abitrate_edit.text().strip(),
            preserve_metadata=self.cb_meta.isChecked(),
            preserve_transparency=self.cb_trans.isChecked(),
            gif_fps=int(fps_val) if fps_val else 12,
            pdf_pages=self.pdf_pages_edit.text().strip(),
            naming_pattern=self.naming_edit.text().strip() or "{stem}_converted",
            collision_policy=self.collision_combo.currentText(),
        )

        # Validate capability up front for clear immediate feedback
        unsupported = []
        valid_jobs: list[tuple[Path, ConversionOptions]] = []
        for src in self._sources:
            src_ext = self._core.conversions.source_extension(src)
            if self._core.conversions.registry.find_engine(src_ext, fmt) is None:
                unsupported.append(src.name)
            else:
                valid_jobs.append((src, opts))

        if unsupported and not valid_jobs:
            QMessageBox.warning(self, "Unsupported Conversion", self._core.conversions.registry.explain_missing_support(self._core.conversions.source_extension(self._sources[0]), fmt))
            return

        self._core.conversions.submit_batch(valid_jobs)
        msg = f"Queued {len(valid_jobs)} conversion job(s) in view-process."
        if unsupported:
            msg += f"\nSkipped unsupported: {', '.join(unsupported)}"
        QMessageBox.information(self, "ffc Batch Queued", msg)
        self.accept()

    def done(self, result: int) -> None:
        mark_destroyed(self)
        clear_focus_safely(self)
        super().done(result)
