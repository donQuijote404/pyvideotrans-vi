# -*- coding: utf-8 -*-
"""Cast dialog (film dubbing, F3): name the characters of a series and choose their voices.

The cast file is filled automatically: every episode dubbed in film mode
adds the speakers it did not recognise as "Character N", with a short sample
of their voice.  Here the user listens to the samples, names the characters
and picks a voice for each on the current dubbing channel.
"""
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QLineEdit, QComboBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QFileDialog, QMessageBox, QAbstractItemView
)

from videotrans.configure.config import tr, params, logger
from videotrans.util import film_series as fs

AUTO = ''  # voice combobox data: choose automatically by gender


class FilmCastDialog(QDialog):
    COL_NAME, COL_GENDER, COL_VOICE, COL_PITCH, COL_SAMPLE, COL_EPISODES, COL_DELETE = range(7)

    def __init__(self, parent=None, tts_type=0, voices=(), clone_ok=False):
        super().__init__(parent)
        self.setWindowTitle(tr('Film cast'))
        self.setMinimumSize(900, 520)
        self.tts_type = tts_type
        self.voices = [v for v in voices if str(v).strip() and str(v).strip().lower() not in ('no', 'clone')]
        if clone_ok:
            self.voices.append('clone')
        self.path = str(params.get('film_cast_file', '') or '')
        self.data = fs.load(self.path) if self.path else fs.empty()
        self._player = None
        self._audio = None
        self._deleted = set()

        root = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr('Cast file')))
        self.path_edit = QLineEdit(self.path)
        self.path_edit.setReadOnly(True)
        self.path_edit.setPlaceholderText(tr('film_cast_none'))
        top.addWidget(self.path_edit, 1)
        for text, slot in ((tr('Open...'), self._open), (tr('New...'), self._new), (tr('Do not use'), self._clear)):
            b = QPushButton(text)
            b.clicked.connect(slot)
            top.addWidget(b)
        root.addLayout(top)

        tips = QLabel(tr('film_cast_dialog_tips'))
        tips.setWordWrap(True)
        root.addWidget(tips)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([tr('Character name'), tr('Gender'), tr('Voice'), tr('Pitch'),
                                              tr('Voice sample'), tr('Episodes'), ''])
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(self.COL_NAME, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(self.COL_VOICE, QHeaderView.ResizeMode.Stretch)
        for c in (self.COL_GENDER, self.COL_PITCH, self.COL_SAMPLE, self.COL_EPISODES, self.COL_DELETE):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self.table, 1)

        bottom = QHBoxLayout()
        bottom.addStretch()
        save = QPushButton(tr('Save'))
        save.clicked.connect(self._save)
        cancel = QPushButton(tr('Cancel'))
        cancel.clicked.connect(self.reject)
        bottom.addWidget(save)
        bottom.addWidget(cancel)
        root.addLayout(bottom)
        self._fill()

    # ------------------------------------------------------------------
    def _fill(self):
        self.table.setRowCount(0)
        for char in self.data.get('characters', []):
            self._add_row(char)

    def _add_row(self, char):
        r = self.table.rowCount()
        self.table.insertRow(r)
        name = QTableWidgetItem(char.get('name', char['id']))
        name.setData(Qt.ItemDataRole.UserRole, char['id'])
        self.table.setItem(r, self.COL_NAME, name)

        gender = QComboBox()
        for key, label in (('male', tr('gender_male')), ('female', tr('gender_female')),
                           ('unknown', tr('gender_unknown'))):
            gender.addItem(label, key)
        gender.setCurrentIndex(max(0, gender.findData(char.get('gender', 'unknown'))))
        self.table.setCellWidget(r, self.COL_GENDER, gender)

        cur = fs.voice_for(char, self.tts_type) or {}
        voice = QComboBox()
        voice.addItem(tr('Automatic'), AUTO)
        for v in self.voices:
            voice.addItem(v, v)
        if cur.get('voice') and voice.findData(cur['voice']) < 0:
            voice.addItem(cur['voice'], cur['voice'])  # saved voice not in this list: keep it
        voice.setCurrentIndex(max(0, voice.findData(cur.get('voice', AUTO))))
        self.table.setCellWidget(r, self.COL_VOICE, voice)

        pitch = QLineEdit(cur.get('pitch', '') or '')
        pitch.setPlaceholderText('+0Hz')
        pitch.setMaximumWidth(80)
        self.table.setCellWidget(r, self.COL_PITCH, pitch)

        sample = fs.sample_of(char, self.path) if self.path else None
        play = QPushButton(tr('Listen'))
        play.setEnabled(bool(sample))
        if sample:
            play.setToolTip(sample[1])
            play.clicked.connect(lambda _=False, p=sample[0]: self._play(p))
        self.table.setCellWidget(r, self.COL_SAMPLE, play)

        eps = QTableWidgetItem(str(char.get('episodes', 1)))
        eps.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.table.setItem(r, self.COL_EPISODES, eps)

        delete = QPushButton('✕')
        delete.setToolTip(tr('Delete'))
        delete.clicked.connect(lambda _=False, cid=char['id']: self._delete(cid))
        self.table.setCellWidget(r, self.COL_DELETE, delete)

    def _row_of(self, cid):
        for r in range(self.table.rowCount()):
            if self.table.item(r, self.COL_NAME).data(Qt.ItemDataRole.UserRole) == cid:
                return r
        return -1

    # ------------------------------------------------------------------
    def _collect(self):
        """Write the table back into self.data."""
        chars = fs.by_id(self.data)
        for r in range(self.table.rowCount()):
            cid = self.table.item(r, self.COL_NAME).data(Qt.ItemDataRole.UserRole)
            char = chars.get(cid)
            if not char:
                continue
            char['name'] = self.table.item(r, self.COL_NAME).text().strip() or char.get('name', cid)
            char['gender'] = self.table.cellWidget(r, self.COL_GENDER).currentData()
            voice = self.table.cellWidget(r, self.COL_VOICE).currentData()
            pitch = self.table.cellWidget(r, self.COL_PITCH).text().strip() or '+0Hz'
            if voice:
                fs.set_voice(char, self.tts_type, voice, pitch)
            else:
                (char.get('voices') or {}).pop(str(self.tts_type), None)

    def _save(self):
        self._stop_audio()
        if self.path:
            self._collect()
            try:
                from videotrans.configure._atomic_json import path_lock
                with path_lock(self.path):
                    # Keep voice prints another task may have added meanwhile
                    disk = fs.by_id(fs.load(self.path))
                    for char in self.data.get('characters', []):
                        old = disk.get(char['id'])
                        if old and old.get('embedding'):
                            char['embedding'] = old['embedding']
                            char['episodes'] = old.get('episodes', char.get('episodes', 1))
                    known = {c['id'] for c in self.data.get('characters', [])} | self._deleted
                    self.data['characters'] += [c for cid, c in disk.items() if cid not in known]
                    fs.save(self.path, self.data)
            except Exception as e:
                logger.exception(f'save cast file failed: {e}', exc_info=True)
                QMessageBox.critical(self, tr('Film cast'), str(e))
                return
        params['film_cast_file'] = self.path
        params.save()
        self.accept()

    def _delete(self, cid):
        r = self._row_of(cid)
        if r < 0:
            return
        name = self.table.item(r, self.COL_NAME).text()
        if QMessageBox.question(self, tr('Film cast'), tr('film_cast_delete_confirm', name)) != QMessageBox.StandardButton.Yes:
            return
        self._deleted = set(self._deleted) | {cid}
        self.data['characters'] = [c for c in self.data['characters'] if c['id'] != cid]
        self.table.removeRow(r)

    def _open(self):
        path, _ = QFileDialog.getOpenFileName(self, tr('Cast file'), str(Path(self.path).parent) if self.path else '',
                                              'JSON (*.json)')
        if path:
            self._switch(path)

    def _new(self):
        path, _ = QFileDialog.getSaveFileName(self, tr('Cast file'), str(Path(self.path).parent) if self.path else '',
                                              'JSON (*.json)')
        if not path:
            return
        if not path.lower().endswith('.json'):
            path += '.json'
        if not Path(path).exists():
            fs.save(path, fs.empty())
        self._switch(path)

    def _clear(self):
        self._switch('')

    def _switch(self, path):
        self._stop_audio()
        self.path = path
        self._deleted = set()
        self.data = fs.load(path) if path else fs.empty()
        self.path_edit.setText(path)
        self._fill()

    # ------------------------------------------------------------------
    def _play(self, wav):
        try:
            from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
            if self._player is None:
                self._player = QMediaPlayer(self)
                self._audio = QAudioOutput(self)
                self._player.setAudioOutput(self._audio)
            self._player.stop()
            self._player.setSource(QUrl.fromLocalFile(wav))
            self._player.play()
        except Exception as e:
            logger.warning(f'play sample failed: {e}')

    def _stop_audio(self):
        if self._player is not None:
            try:
                self._player.stop()
            except Exception:
                pass

    def reject(self):
        self._stop_audio()
        super().reject()
