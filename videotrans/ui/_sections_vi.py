# -*- coding: utf-8 -*-
"""Main window of the Vietnamese build: the settings grouped into numbered steps.

The widgets are still made by _setup_rows (kept as upstream has them, so it
stays easy to merge); this module only moves them out of the one-line rows
into framed sections with a two-column grid, so labels line up, nothing
overlaps on a small screen and the order follows the job: file, speech
recognition, translation, dubbing, sync and subtitles.
"""
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtWidgets import QSizePolicy

from videotrans.configure.config import tr
from videotrans.ui._icons_vi import icon, pixmap

# colours of the main window (dark, like the app style sheet it sits on)
CARD_BG = '#202c38'
CARD_BORDER = '#2c3c4c'
INPUT_BG = '#16202a'
ACCENT = '#3d9cf0'
MUTED = '#8a9aab'
# one accent per step, also used by its badge and icon
SECTION_ACCENTS = {
    'sec_files': ('#3d9cf0', 'video'),
    'sec_asr': ('#a77bf3', 'mic'),
    'sec_translate': ('#2ec4b6', 'globe'),
    'sec_dubbing': ('#f2994a', 'speaker'),
    'sec_sync': ('#ef6f9a', 'subtitle'),
}

SECTION_CSS = """
QFrame#vtSection { background-color: %(card)s; border: 1px solid %(border)s; border-radius: 10px; }
QFrame#vtSection:hover { border-color: #3a5066; }
#vtSection QLabel, #vtSection QCheckBox, #vtSection QRadioButton { background-color: transparent; }
#vtSection QLabel { color: #b9c6d2; }
#vtSection QLabel:disabled, #vtSection QCheckBox:disabled { background-color: transparent; color: #6b7c8c; }
#vtSection QCheckBox { spacing: 6px; }
#vtSection QComboBox, #vtSection QLineEdit, #vtSection QSpinBox {
    background-color: %(input)s; border: 1px solid #36495c; border-radius: 6px; padding: 3px 8px; min-height: 20px; }
#vtSection QComboBox:hover, #vtSection QLineEdit:hover, #vtSection QComboBox:focus { border-color: %(accent)s; }
#vtSection QComboBox:disabled { background-color: #1b2530; border-color: #2a3846; }
#vtSection QComboBox::drop-down { border: none; width: 20px; }
#vtSection QPushButton { background-color: #2b3b4c; color: #dfe6ee; border-radius: 6px; padding: 4px 12px; }
#vtSection QPushButton:hover { background-color: #36506a; }
#vtSection QPushButton:disabled { background-color: #26313d; color: #6b7c8c; }
#vtSection QPushButton#btn_get_video { background-color: #2f7fd0; color: #ffffff; font-weight: bold; padding: 6px 16px; }
#vtSection QPushButton#btn_get_video:hover { background-color: #3d92e6; }
#vtSection QPushButton#btn_get_video:disabled { background-color: #2b3b4c; color: #8a9aab; }
#vtSection QSlider { background-color: transparent; }
#vtSection QSlider::groove:horizontal { height: 4px; background: #36495c; border-radius: 2px; }
#vtSection QSlider::sub-page:horizontal { background: #f2994a; border-radius: 2px; }
#vtSection QSlider::sub-page:horizontal:disabled { background: #4a5a6a; }
#vtSection QSlider::handle:horizontal { background: #e8eef4; width: 14px; height: 14px; margin: -5px 0; border-radius: 7px; }
#vtSection QSlider::handle:horizontal:disabled { background: #6b7c8c; }
#vtSectionTitle { color: #e9eef3; }
#vtSectionHint { color: %(muted)s; }
""" % {'card': CARD_BG, 'border': CARD_BORDER, 'input': INPUT_BG, 'accent': ACCENT, 'muted': MUTED}

# The app style sheet styles every button inside a QScrollArea like a row of
# the task list; inside the settings scroll area the buttons keep the normal
# look, only the task list (#scroll_area) keeps its own. The start button is
# styled here, not on the button, because the app replaces the button's own
# style sheet when ffmpeg fails.
LEFT_SCROLL_CSS = """
QPushButton { background-color: #2b3b4c; color: #DFE1E2; border-radius: 6px; padding: 4px 10px; text-align: center; }
QPushButton:hover { background-color: #36506a; }
QPushButton:disabled { color: #788D9C; }
QLineEdit { background-color: %(input)s; border: 1px solid #36495c; border-radius: 6px; padding: 4px 8px; }
QLineEdit:hover, QLineEdit:focus { border-color: %(accent)s; }
QLabel { background-color: transparent; }
#set_adv_status { background-color: transparent; border: 1px solid #3a5066; padding: 5px 14px; }
#set_adv_status:hover { background-color: #22374b; border-color: %(accent)s; }
#show_tips { background-color: #1c2731; border: 1px solid #263544; border-radius: 8px; padding: 8px 12px; color: #9fb0c0; }
#startbtn { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #22a35f, stop:1 #17907f);
    color: #ffffff; font-size: 15px; font-weight: bold; border-radius: 10px; padding: 8px 30px; }
#startbtn:hover { background-color: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #29b86c, stop:1 #1aa592); }
#startbtn:pressed { background-color: #1a8150; }
#startbtn:disabled { background-color: #2b3846; color: #9aa7b3; }
#retrybtn { background-color: #7a5a1f; }
#scroll_area { border: 1px solid %(border)s; border-radius: 10px; }
#scroll_area QPushButton { background-color: rgba(50, 65, 75, 0.5); border-radius: 0; text-align: left; padding-left: 5px; }
#scroll_area QPushButton:hover { background-color: #19232D; }
""" % {'input': INPUT_BG, 'accent': ACCENT, 'border': CARD_BORDER}

SIDEBAR_CSS = """
QToolBar#toolBar { background-color: #121a22; border: none; border-right: 1px solid #24313e; padding: 6px 8px; spacing: 2px; }
QToolBar#toolBar QWidget { background-color: transparent; }
QToolBar#toolBar QPushButton { background-color: transparent; color: #c3cdd6; text-align: left; padding: 9px 12px;
    border-radius: 8px; font-weight: normal; border: none; }
QToolBar#toolBar QPushButton:hover { background-color: #1e2a36; color: #ffffff; }
QToolBar#toolBar QPushButton[current="true"] { background-color: #1d3d5c; color: #ffffff; font-weight: bold; }
QToolBar#toolBar QPushButton:disabled { color: #5d6d7c; }
#navGroup { color: #6f8193; font-size: 11px; font-weight: bold; padding: 14px 12px 4px 12px; }
#brandName { color: #ffffff; font-size: 16px; font-weight: bold; }
#brandSub { color: #7f91a3; font-size: 11px; }
"""

RIGHT_CSS = """
QWidget#verticalLayoutWidget QLabel { background-color: transparent; }
#subtitle_area { background-color: %(input)s; border: 1px solid %(border)s; border-radius: 10px; padding: 6px; }
#subtitle_area:focus { border-color: %(accent)s; }
#previewTitle { color: #e9eef3; font-weight: bold; }
QWidget#verticalLayoutWidget QPushButton { background-color: #2b3b4c; border-radius: 6px; padding: 6px 10px; }
QWidget#verticalLayoutWidget QPushButton:hover { background-color: #36506a; }
""" % {'input': INPUT_BG, 'border': CARD_BORDER, 'accent': ACCENT}
LABEL_W = 132  # first label column, fits "Nhận dạng giọng nói"
LABEL_W2 = 104


def _release(rows, widgets):
    """Take widgets out of the old one-line row layouts."""
    for w in widgets:
        for layout in rows:
            layout.removeWidget(w)


def _hbox(*items, stretch=True, spacing=8):
    box = QtWidgets.QHBoxLayout()
    box.setContentsMargins(0, 0, 0, 0)
    box.setSpacing(spacing)
    for it in items:
        if it == 'stretch':
            box.addStretch(1)
        elif isinstance(it, int):
            box.addSpacing(it)
        elif isinstance(it, tuple):  # (widget, stretch)
            box.addWidget(it[0], it[1])
        else:
            box.addWidget(it)
    if stretch:
        box.addStretch(1)
    return box


def _grow(*widgets, min_w=150):
    for w in widgets:
        w.setMinimumWidth(min_w)
        w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if isinstance(w, QtWidgets.QComboBox):
            w.setSizeAdjustPolicy(QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            w.setMinimumContentsLength(12)


class ElideLabel(QtWidgets.QLabel):
    """One-line label that ends in "..." instead of being cut when it is narrow."""

    def paintEvent(self, event):
        p = QtGui.QPainter(self)
        text = self.fontMetrics().elidedText(self.text(), QtCore.Qt.TextElideMode.ElideRight, self.width())
        p.setPen(self.palette().color(self.foregroundRole()))
        p.drawText(self.rect(), int(self.alignment()), text)

    def minimumSizeHint(self):
        return QtCore.QSize(0, super().minimumSizeHint().height())


class AutoHideLabel(QtWidgets.QLabel):
    """Hidden while it has no text, so an empty framed tip takes no room."""

    def __init__(self, *args):
        super().__init__(*args)
        if not self.text():
            self.hide()

    def setText(self, text):
        super().setText(text)
        self.setVisible(bool(text))


_TITLE_FONT = None


def title_font(size=10.5):
    """Be Vietnam Pro SemiBold (bundled for the subtitles) for the headings."""
    global _TITLE_FONT
    if _TITLE_FONT is None:
        _TITLE_FONT = ''
        try:
            from videotrans.util.sub_fonts import FONTS_DIR
            for f in sorted(FONTS_DIR.glob('BeVietnamPro-*.ttf')):
                fid = QtGui.QFontDatabase.addApplicationFont(str(f))
                fams = QtGui.QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
                if fams:
                    _TITLE_FONT = fams[0]
                    break
        except Exception:
            pass
    font = QtGui.QFont(_TITLE_FONT) if _TITLE_FONT else QtGui.QFont()
    font.setPointSizeF(size)
    font.setWeight(QtGui.QFont.Weight.DemiBold)
    return font


class _Section:
    def __init__(self, parent, title_key):
        accent, icon_name = SECTION_ACCENTS.get(title_key, (ACCENT, 'info'))
        self.frame = QtWidgets.QFrame(parent)
        self.frame.setObjectName('vtSection')
        self.frame.setStyleSheet(SECTION_CSS)
        outer = QtWidgets.QVBoxLayout(self.frame)
        outer.setContentsMargins(14, 10, 14, 12)
        outer.setSpacing(8)
        self.title_key = title_key
        head = QtWidgets.QHBoxLayout()
        head.setSpacing(8)
        self.badge = QtWidgets.QLabel(self.frame)
        self.badge.setFixedSize(22, 22)
        self.badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.badge.setStyleSheet(f'background-color:{accent};color:#10171e;border-radius:11px;'
                                 'font-weight:bold;padding:0')
        self.icon = QtWidgets.QLabel(self.frame)
        self.icon.setPixmap(pixmap(icon_name, accent, 18))
        self.icon.setFixedSize(20, 22)
        self.title = QtWidgets.QLabel(self.frame)
        self.title.setObjectName('vtSectionTitle')
        self.title.setFont(title_font())
        self.hint = ElideLabel(tr(title_key + '_hint'), self.frame)
        self.hint.setToolTip(self.hint.text())
        self.hint.setObjectName('vtSectionHint')
        self.hint.setAlignment(QtCore.Qt.AlignmentFlag.AlignRight | QtCore.Qt.AlignmentFlag.AlignVCenter)
        # the hint gives way (is cut) when the window is narrow, the title never
        self.hint.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.hint.setMinimumWidth(0)
        head.addWidget(self.badge)
        head.addWidget(self.icon)
        head.addWidget(self.title)
        head.addSpacing(12)
        head.addWidget(self.hint, 1)
        outer.addLayout(head)
        self.grid = QtWidgets.QGridLayout()
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(8)
        self.grid.setColumnMinimumWidth(0, LABEL_W)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(3, 1)
        outer.addLayout(self.grid)
        self.members = []  # widgets that decide whether the section is shown

    def label(self, w, row, col):
        w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        if col == 2:
            w.setMinimumWidth(LABEL_W2)
        self.grid.addWidget(w, row, col)
        if isinstance(w, QtWidgets.QPushButton):
            w.setStyleSheet('background-color:transparent;color:#b9c6d2;text-align:left;padding:2px')
        return w

    def add(self, item, row, col, colspan=1):
        if isinstance(item, QtWidgets.QLayout):
            self.grid.addLayout(item, row, col, 1, colspan)
        else:
            self.grid.addWidget(item, row, col, 1, colspan)


def build_sections(ui, parent, rows, target_layout):
    """Arrange the widgets of the five rows into sections added to target_layout."""
    file_l, asr_l, tr_l, tts_l, al_l = rows
    allw = []
    for layout in rows:
        for i in range(layout.count()):
            w = layout.itemAt(i).widget()
            if w is not None:
                allw.append(w)
    _release(rows, allw)

    # 1. Files: what to process and where the results go
    s1 = _Section(parent, 'sec_files')
    ui.btn_get_video.setMinimumSize(QtCore.QSize(170, 34))
    ui.btn_get_video.setIcon(icon('plus', '#ffffff', 16))
    ui.btn_save_dir.setMinimumSize(QtCore.QSize(110, 32))
    ui.btn_save_dir.setIcon(icon('folder', '#dfe6ee', 16))
    s1.add(_hbox(ui.btn_get_video, ui.select_file_type, ui.source_mp4, 'stretch', ui.btn_save_dir, stretch=False),
           0, 0, 4)
    s1.add(_hbox(ui.clear_cache, ui.only_out_mp4, ui.copysrt_rawvideo, ui.shutdown), 1, 0, 4)
    s1.members = [ui.btn_get_video]

    # 2. Speech recognition, with the language spoken in the video
    s2 = _Section(parent, 'sec_asr')
    s2.label(ui.reglabel, 0, 0)
    s2.add(ui.recogn_type, 0, 1)
    s2.label(ui.model_name_help, 0, 2)
    s2.add(ui.model_name, 0, 3)
    s2.label(ui.label_2, 1, 0)
    s2.add(ui.source_language, 1, 1)
    s2.add(_hbox(ui.rephrase, ui.recogn2pass), 1, 2, 2)
    _grow(ui.recogn_type, ui.model_name, ui.source_language)
    s2.members = [ui.recogn_type]

    # 3. Translation
    s3 = _Section(parent, 'sec_translate')
    s3.label(ui.label_9, 0, 0)
    s3.add(ui.translate_type, 0, 1)
    s3.label(ui.label_3, 0, 2)
    s3.add(ui.target_language, 0, 3)
    s3.add(_hbox(ui.aisendsrt, ui.glossary), 1, 1, 3)
    _grow(ui.translate_type, ui.target_language)
    s3.members = [ui.translate_type]

    # 4. Dubbing, film options on their own line
    s4 = _Section(parent, 'sec_dubbing')
    s4.label(ui.tts_text, 0, 0)
    s4.add(_hbox((ui.tts_type, 1), (ui.tts_model, 1), stretch=False), 0, 1)
    s4.label(ui.label_4, 0, 2)
    s4.add(_hbox((ui.voice_role, 1), ui.listen_btn, stretch=False), 0, 3)
    _grow(ui.tts_type, ui.tts_model, ui.voice_role)
    ui.voice_role.setMinimumWidth(150)
    s4.add(_hbox(ui.film_mode, ui.film_cast_btn, 24, ui.film_orig_label, ui.film_orig_slider, ui.film_orig_value),
           1, 0, 4)
    s4.members = [ui.tts_type, ui.voice_role, ui.film_mode]

    # 5. Sync and subtitles
    s5 = _Section(parent, 'sec_sync')
    s5.label(ui.align_btn, 0, 0)
    s5.add(_hbox(ui.voice_autorate, ui.video_autorate, ui.remove_silent_mid, ui.align_sub_audio), 0, 1, 3)
    ui.sub_row_label = QtWidgets.QLabel(tr('sub_row_label'), s5.frame)
    s5.label(ui.sub_row_label, 1, 0)
    ui.subtitle_type.setMinimumWidth(170)
    # the style editor was only reachable through "more settings"
    ui.sub_style_btn = QtWidgets.QPushButton(tr('Modify hard subtitle style'), s5.frame)
    ui.sub_style_btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    ui.output_srt_label.setText(tr('Output'))
    s5.add(_hbox(ui.subtitle_type, ui.cover_hardsub, ui.sub_style_btn, 16, ui.output_srt_label, ui.output_srt),
           1, 1, 3)
    s5.members = [ui.voice_autorate, ui.subtitle_type, ui.output_srt]

    ui.vt_sections = [s1, s2, s3, s4, s5]
    for s in ui.vt_sections:
        # never squeezed: the task list below gives up the space instead
        s.frame.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        target_layout.addWidget(s.frame)
    for w in (ui.clear_cache, ui.shutdown, ui.select_file_type, ui.only_out_mp4, ui.copysrt_rawvideo):
        w.setMinimumSize(0, 0)  # their text decides the width, not a fixed 50 px

    # proxy and "more settings" under the sections
    ui.proxy.setMinimumWidth(200)
    ui.set_adv_status.setMinimumSize(QtCore.QSize(130, 30))
    ui.set_adv_status.setToolTip(tr('more_settings_tips'))
    ui.set_adv_status.setObjectName('set_adv_status')
    ui.set_adv_status.setIcon(icon('sliders', '#c3cdd6', 16))
    bottom = _hbox(ui.label, (ui.proxy, 1), 12, ui.set_adv_status, stretch=False)
    target_layout.addLayout(bottom)
    refresh_sections(ui)


def arrange_more_settings(ui):
    """'More settings': two short lines per group instead of one long cut-off line.

    The widgets stay inside dubb_thread_layout and bgm_layout (as nested
    layouts), which toggle_adv walks to show and hide them.
    """
    groups = (
        (ui.dubb_thread_layout, [
            [ui.label_6, ui.voice_rate, 12, ui.volume_label, ui.volume_rate, 12, ui.pitch_label, ui.pitch_rate],
            [ui.fix_punc, 12, ui.remove_noise, ui.enable_diariz, ui.nums_diariz],
        ]),
        (ui.bgm_layout, [
            [ui.is_separate, ui.embed_bgm, ui.is_loop_bgm, 12, ui.bgmvolume_label, ui.bgmvolume],
            [ui.addbackbtn, (ui.back_audio, 1)],  # the style button is in section 5 now
        ]),
    )
    for layout, lines in groups:
        while layout.count():
            layout.takeAt(0)
        col = QtWidgets.QVBoxLayout()
        col.setSpacing(4)
        for line in lines:
            col.addLayout(_hbox(*line, stretch=not any(isinstance(x, tuple) for x in line)))
        layout.addLayout(col)
    ui.set_ass.hide()
    ui.advcontainer.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
    ui.advcontainer.setStyleSheet(SECTION_CSS.replace('vtSection', 'advContainer').replace('QFrame#', 'QWidget#'))
    ui.adv_layout_outer.setContentsMargins(10, 6, 10, 6)


def refresh_sections(ui):
    """Hide a section whose widgets are all hidden (e.g. dubbing when only
    extracting subtitles) and number the visible ones 1, 2, 3..."""
    sections = getattr(ui, 'vt_sections', None)
    if not isinstance(sections, list):  # a window built without the sections
        return
    ui.sub_style_btn.setVisible(not ui.subtitle_type.isHidden())
    n = 0
    for s in sections:
        show = any(not w.isHidden() for w in s.members)
        s.frame.setVisible(show)
        if show:
            n += 1
            s.badge.setText(str(n))
            s.title.setText(tr(s.title_key))


def style_start_button(ui):
    ui.startbtn.setMinimumSize(QtCore.QSize(240, 46))
    ui.startbtn.setIcon(icon('play', '#ffffff', 16))
    ui.startbtn.setIconSize(QtCore.QSize(16, 16))
    ui.startbtn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    ui.retrybtn.setObjectName('retrybtn')
    ui.show_tips.setStyleSheet('')  # styled by LEFT_SCROLL_CSS (#show_tips)
    task_list_hint(ui)


class _EmptyHint(QtCore.QObject):
    """Writes a hint in the task list while it has no task (painted, so the
    code that fills and clears the list is not affected)."""

    def __init__(self, ui, widget, text):
        super().__init__(widget)
        self.ui, self.text = ui, text

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.Type.Paint and self.ui.processlayout.count() == 0:
            p = QtGui.QPainter(obj)
            p.setPen(QtGui.QColor('#6f8193'))
            p.drawText(obj.rect().adjusted(16, 0, -16, 0),
                       int(QtCore.Qt.AlignmentFlag.AlignCenter | QtCore.Qt.TextFlag.TextWordWrap), self.text)
            p.end()
        return False


def task_list_hint(ui):
    view = ui.scroll_area.widget()
    if view is not None:
        ui._task_hint = _EmptyHint(ui, view, tr('task_list_empty'))
        view.installEventFilter(ui._task_hint)


# left bar: icon of each button and the group it is listed under
SIDE_ICONS = {
    'action_biaozhun': 'video', 'action_tiquzimu': 'subtitle', 'fn_recogn': 'mic', 'fn_peiyin': 'speaker',
    'fn_fanyisrt': 'globe', 'fn_peiyinrole': 'users', 'fn_vas': 'layers',
}
SIDE_GROUPS = (('nav_main', ('action_biaozhun', 'action_tiquzimu')),
               ('nav_tools', ('fn_recogn', 'fn_peiyin', 'fn_fanyisrt', 'fn_peiyinrole', 'fn_vas')))


def _brand(parent):
    from videotrans import VERSION
    from videotrans.configure.config import ROOT_DIR
    box = QtWidgets.QWidget(parent)
    lay = QtWidgets.QHBoxLayout(box)
    lay.setContentsMargins(8, 6, 8, 4)
    lay.setSpacing(10)
    logo = QtWidgets.QLabel(box)
    pm = QtGui.QPixmap(f'{ROOT_DIR}/videotrans/styles/logo.png')
    if not pm.isNull():
        logo.setPixmap(pm.scaled(38, 38, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                                 QtCore.Qt.TransformationMode.SmoothTransformation))
    texts = QtWidgets.QVBoxLayout()
    texts.setSpacing(0)
    name = QtWidgets.QLabel('pyVideoTrans', box)
    name.setObjectName('brandName')
    name.setFont(title_font(12.5))
    sub = QtWidgets.QLabel(f"{tr('brand_sub')} · v{VERSION.lstrip('vV')}", box)
    sub.setObjectName('brandSub')
    texts.addWidget(name)
    texts.addWidget(sub)
    lay.addWidget(logo)
    lay.addLayout(texts, 1)
    return box


def _mark_current(btn, on):
    btn.setProperty('current', bool(on))
    btn.style().unpolish(btn)
    btn.style().polish(btn)


def style_side_bar(ui):
    """The left bar as a list: logo, the two modes of the main window, then the
    tools that open their own window. Each action gets a plain push button
    (text and icon aligned left); the actions themselves stay, so the code
    that triggers them or ticks the current mode keeps working."""
    tb = ui.toolBar
    tb.setMovable(False)
    tb.setFloatable(False)
    tb.setStyleSheet(SIDEBAR_CSS)
    tb.setIconSize(QtCore.QSize(18, 18))
    tb.setMinimumWidth(230)
    actions = {a.objectName(): a for a in tb.actions()}
    if not actions:
        return
    for a in list(tb.actions()):
        tb.removeAction(a)
    tb.addWidget(_brand(tb))
    ui.side_buttons = {}
    listed = set()
    for group_key, names in SIDE_GROUPS:
        group = QtWidgets.QLabel(tr(group_key).upper(), tb)
        group.setObjectName('navGroup')
        tb.addWidget(group)
        for name in names:
            if name in actions:
                _side_button(ui, tb, actions[name])
                listed.add(name)
    for name, act in actions.items():  # anything upstream adds later
        if name not in listed:
            _side_button(ui, tb, act)
    # the two modes of the main window are shown as selected
    for name in ('action_biaozhun', 'action_tiquzimu'):
        act = actions.get(name)
        if act is not None:
            act.setCheckable(True)
            act.setChecked(name == 'action_biaozhun')  # the mode the window opens in
            _mark_current(ui.side_buttons[name], act.isChecked())
    spacer = QtWidgets.QWidget(tb)
    spacer.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
    tb.addWidget(spacer)


def _side_button(ui, tb, act):
    name = act.objectName()
    btn = QtWidgets.QPushButton(act.text(), tb)
    btn.setObjectName('nav_' + name)
    btn.setToolTip(act.toolTip())
    btn.setIcon(icon(SIDE_ICONS.get(name, 'info'), '#9fb0c0', 18))
    btn.setIconSize(QtCore.QSize(18, 18))
    btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    btn.clicked.connect(lambda _=False, a=act: a.trigger())
    act.toggled.connect(lambda on, b=btn: _mark_current(b, on))
    act.changed.connect(lambda b=btn, a=act: (b.setToolTip(a.toolTip()), b.setEnabled(a.isEnabled())))
    tb.addWidget(btn)
    ui.side_buttons[name] = btn
    return btn


def style_right_panel(ui):
    """Subtitle preview with a heading, and the task list as cards."""
    ui.verticalLayoutWidget.setStyleSheet(RIGHT_CSS)
    head = QtWidgets.QHBoxLayout()
    head.setSpacing(8)
    ic = QtWidgets.QLabel(ui.verticalLayoutWidget)
    ic.setPixmap(pixmap('subtitle', ACCENT, 18))
    title = QtWidgets.QLabel(tr('subtitle_preview_title'), ui.verticalLayoutWidget)
    title.setObjectName('previewTitle')
    title.setFont(title_font())
    head.addWidget(ic)
    head.addWidget(title, 1)
    ui.subtitle_layout.insertLayout(0, head)
    ui.subtitle_layout.setSpacing(8)
    ui.subtitle_layout.setContentsMargins(8, 4, 4, 0)
    ui.scroll_area.setStyleSheet('')  # LEFT_SCROLL_CSS (#scroll_area)
    # the two import buttons one above the other, so the preview can be narrow
    for i in range(ui.subtitle_layout.count()):
        lay = ui.subtitle_layout.itemAt(i).layout()
        if lay is not None and lay.indexOf(ui.import_subtitle) >= 0:
            lay.setDirection(QtWidgets.QBoxLayout.Direction.TopToBottom)
            lay.setSpacing(6)
        w = ui.subtitle_layout.itemAt(i).widget()
        if isinstance(w, QtWidgets.QLabel) and w.wordWrap():  # the "only for one video" tip
            w.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
            w.setStyleSheet('font-size:12px;color:#7f91a3')
    ui.verticalLayoutWidget.setMinimumWidth(240)
