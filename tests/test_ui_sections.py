"""Main window sections of the Vietnamese build (videotrans/ui/_sections_vi.py)."""
import os
from types import SimpleNamespace

import pytest

QtWidgets = pytest.importorskip("PySide6.QtWidgets")
if not hasattr(QtWidgets, "QApplication") or type(QtWidgets).__name__ == "MagicMock":
    pytest.skip("PySide6 is mocked", allow_module_level=True)


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _ui(qapp):
    from videotrans.ui import _setup_rows as r
    from videotrans.ui._sections_vi import build_sections
    ui = SimpleNamespace()
    host = QtWidgets.QWidget()
    layout = QtWidgets.QVBoxLayout(host)
    rows = [r._create_file_row(ui, host), r._create_asr_row(ui, host), r._create_translation_row(ui, host),
            r._create_tts_row(ui, host), r._create_alignment_row(ui, host)]
    widgets = [rows[i].itemAt(j).widget() for i in range(5) for j in range(rows[i].count())
               if rows[i].itemAt(j).widget() is not None]
    build_sections(ui, host, rows, layout)
    return ui, host, widgets


def test_every_row_widget_lands_in_the_window(qapp):
    ui, host, widgets = _ui(qapp)
    assert len(ui.vt_sections) == 5
    for w in widgets:
        assert host.isAncestorOf(w), w.objectName() or type(w).__name__


def test_hidden_section_and_numbering(qapp):
    from videotrans.ui._sections_vi import refresh_sections
    ui, host, _ = _ui(qapp)
    assert [s.badge.text() for s in ui.vt_sections] == ["1", "2", "3", "4", "5"]
    assert all(s.title.text() and not s.title.text()[0].isdigit() for s in ui.vt_sections)
    # extracting subtitles only: no dubbing
    for w in (ui.tts_type, ui.voice_role, ui.film_mode, ui.subtitle_type):
        w.hide()
    refresh_sections(ui)
    dub = ui.vt_sections[3]
    assert dub.frame.isHidden()
    assert ui.vt_sections[4].badge.text() == "4"
    assert ui.sub_style_btn.isHidden()


def test_icons_are_drawn(qapp):
    from videotrans.ui._icons_vi import DRAW, pixmap
    for name in DRAW:
        img = pixmap(name, '#ffffff', 20, ratio=1).toImage()
        assert any(img.pixelColor(x, y).alpha() for x in range(20) for y in range(20)), name


def test_side_bar_buttons_trigger_the_actions(qapp):
    from PySide6 import QtGui
    from videotrans.ui._sections_vi import style_side_bar
    ui = SimpleNamespace(toolBar=QtWidgets.QToolBar())
    hits = []
    for name in ("action_biaozhun", "action_tiquzimu", "fn_vas"):
        act = QtGui.QAction(name)
        act.setObjectName(name)
        act.triggered.connect(lambda _=False, n=name: hits.append(n))
        ui.toolBar.addAction(act)
        setattr(ui, name, act)
    style_side_bar(ui)
    ui.side_buttons["fn_vas"].click()
    assert hits == ["fn_vas"]
    assert ui.side_buttons["action_biaozhun"].property("current") is True
    ui.action_biaozhun.setChecked(False)
    ui.action_tiquzimu.setChecked(True)
    assert ui.side_buttons["action_biaozhun"].property("current") is False
    assert ui.side_buttons["action_tiquzimu"].property("current") is True
