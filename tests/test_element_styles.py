import tempfile
from pathlib import Path
from nookfm.core.application import NookCoreApp
from nookfm.design import elements
from nookfm.design.presets import apply_preset, restore_previous
from nookfm.design.themes import ThemeManager
from nookfm.core.events import EventBus


_KEEP = []


def _cfg(tmp_path):
    tmp = tempfile.TemporaryDirectory()
    core = NookCoreApp(base_dir_override=Path(tmp.name), load_plugins=False)
    _KEEP.append((tmp, core))
    return core.config


def test_default_is_empty_and_styles_differ(tmp_path):
    cfg = _cfg(tmp_path)
    tm = ThemeManager(cfg, EventBus())
    tokens = tm.current_tokens()
    assert elements.element_qss(cfg, tokens) == ""
    sheets = set()
    for sid in elements.element_style_ids()[1:]:
        cfg.set(elements.ELEMENT_KEY, sid, save=False)
        q = elements.element_qss(cfg, tokens)
        assert "QPushButton" in q and "QScrollBar" in q
        sheets.add(q)
    assert len(sheets) == 6


def test_off_when_presets_off(tmp_path):
    cfg = _cfg(tmp_path)
    tm = ThemeManager(cfg, EventBus())
    cfg.set(elements.ELEMENT_KEY, "soft", save=False)
    cfg.set("design.presets", False, save=False)
    assert elements.element_qss(cfg, tm.current_tokens()) == ""


def test_preset_default_and_override(tmp_path):
    cfg = _cfg(tmp_path)
    apply_preset(cfg, "dolphin")
    assert cfg.get(elements.ELEMENT_KEY) == "flat"
    cfg.set(elements.ELEMENT_KEY, "outlined", save=False)
    assert elements.current_element_style(cfg).style_id == "outlined"
    restore_previous(cfg)
    assert cfg.get(elements.ELEMENT_KEY) == "default"


def test_unknown_falls_back(tmp_path):
    assert elements.get_element_style("nope").style_id == "default"
