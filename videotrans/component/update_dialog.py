# -*- coding: utf-8 -*-
"""Help > Check for updates: download only the changed files and restart into the new build."""
import json
from pathlib import Path

from PySide6 import QtCore, QtWidgets
from PySide6.QtCore import QThread, Signal

from videotrans.configure.config import tr, settings, params, logger, ROOT_DIR, app_cfg
from videotrans.util import updater


def make_github() -> updater.GitHub:
    info = updater.local_info(ROOT_DIR) or {}
    repo = (settings.get('update_repo', '') or info.get('repo') or updater.DEFAULT_REPO).strip()
    proxy = (params.get('proxy', '') or '').strip() or None
    return updater.GitHub(repo, settings.get('update_token', '') or '', proxy=proxy)


def error_text(e: Exception) -> str:
    msg = str(e)
    if msg == 'not_updatable':
        return tr('update_not_updatable')
    if msg == 'repo_not_found':
        return tr('update_repo_not_found')
    if msg == 'disk_full':
        return tr('update_disk_full')
    if msg == 'no_backup':
        return tr('update_no_backup')
    code = getattr(getattr(e, 'response', None), 'status_code', None)
    if code in (401, 403):
        return tr('update_auth_failed')
    return f"{tr('update_failed')}: {msg}"


class UpdateWorker(QThread):
    checked = Signal(object)
    progress = Signal(int, int)
    staged = Signal()
    failed = Signal(str)

    def __init__(self, plan=None, parent=None):
        super().__init__(parent)
        self.plan = plan

    def run(self):
        try:
            gh = make_github()
            if self.plan is None:
                self.checked.emit(updater.check(ROOT_DIR, gh))
            else:
                updater.stage(ROOT_DIR, self.plan, gh, progress=lambda d, t: self.progress.emit(d, t),
                              stop=self.isInterruptionRequested)
                self.staged.emit()
        except Exception as e:
            if str(e) != 'cancelled':
                logger.warning(f'[update] {e}')
                self.failed.emit(error_text(e))


class CHECK_UPDATE(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr('update_title'))
        self.resize(660, 480)
        self.setStyleSheet('QPushButton { padding: 4px 14px; }')
        self.plan = None
        self.worker = None
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet('font-size:15px;font-weight:bold')
        self.versions = QtWidgets.QLabel()
        self.versions.setStyleSheet('color:#8a9aab')
        self.notes = QtWidgets.QTextBrowser()
        self.notes.setOpenExternalLinks(True)
        self.bar = QtWidgets.QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        # GitHub token for a private repository of builds (Advanced settings > update_token)
        self.token_box = QtWidgets.QWidget()
        tl = QtWidgets.QHBoxLayout(self.token_box)
        tl.setContentsMargins(0, 0, 0, 0)
        self.token_edit = QtWidgets.QLineEdit()
        self.token_edit.setEchoMode(QtWidgets.QLineEdit.EchoMode.Password)
        self.token_edit.setPlaceholderText('github_pat_...')
        self.token_edit.setText(settings.get('update_token', '') or '')
        token_save = QtWidgets.QPushButton(tr('update_token_save'))
        token_link = QtWidgets.QLabel(
            f'<a style="color:#4aa3ff" href="https://github.com/settings/personal-access-tokens/new">'
            f'{tr("update_token_create")}</a> · {tr("update_token_notice")}')
        token_link.setOpenExternalLinks(True)
        token_link.setWordWrap(True)
        token_link.setStyleSheet('color:#8a9aab')
        tl.setDirection(QtWidgets.QBoxLayout.Direction.TopToBottom)
        line = QtWidgets.QHBoxLayout()
        line.addWidget(QtWidgets.QLabel(tr('update_token_title')))
        line.addWidget(self.token_edit, 1)
        line.addWidget(token_save)
        tl.addLayout(line)
        tl.addWidget(token_link)
        token_save.clicked.connect(self._save_token)
        self.token_box.hide()
        lay.addWidget(self.status)
        lay.addWidget(self.versions)
        lay.addWidget(self.token_box)
        lay.addWidget(self.notes, 1)
        lay.addWidget(self.bar)
        row = QtWidgets.QHBoxLayout()
        self.btn_check = QtWidgets.QPushButton(tr('Check for updates'))
        self.btn_go = QtWidgets.QPushButton()
        self.btn_go.setStyleSheet('background-color:#1f7a44;color:white;font-weight:bold;padding:6px 18px')
        self.btn_page = QtWidgets.QPushButton(tr('update_btn_page'))
        self.btn_token = QtWidgets.QPushButton('Token...')
        self.btn_token.setToolTip(tr('update_token_notice'))
        self.btn_back = QtWidgets.QPushButton()
        self.btn_close = QtWidgets.QPushButton(tr('Close'))
        for b in (self.btn_check, self.btn_token, self.btn_back, self.btn_page, self.btn_go, self.btn_close):
            b.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
            b.setMinimumHeight(32)
        row.addWidget(self.btn_check)
        row.addWidget(self.btn_token)
        row.addWidget(self.btn_back)
        row.addStretch(1)
        row.addWidget(self.btn_page)
        row.addWidget(self.btn_go)
        row.addWidget(self.btn_close)
        lay.addLayout(row)
        self.btn_check.clicked.connect(self.update_ui)
        self.btn_go.clicked.connect(self._go)
        self.btn_page.clicked.connect(self._open_page)
        self.btn_close.clicked.connect(self.close)
        self.btn_token.clicked.connect(lambda: self.token_box.setVisible(not self.token_box.isVisible()))
        self.btn_back.clicked.connect(self._rollback)
        self.update_ui()

    # called by winform.get_win each time the window is opened
    def update_ui(self):
        if self.worker and self.worker.isRunning():
            return
        info = updater.local_info(ROOT_DIR) or {}
        self.versions.setText(tr('update_current', info.get('tag') or '?'))
        self.btn_page.hide()
        self.bar.hide()
        back = updater.backup_info(ROOT_DIR)
        self.btn_back.setText(tr('update_btn_back', (back or {}).get('tag', '')))
        self.btn_back.setVisible(bool(back) and not updater.pending(ROOT_DIR))
        if updater.pending(ROOT_DIR):
            self._show_staged()
            return
        self.status.setText(tr('update_checking'))
        self.notes.clear()
        self.btn_go.hide()
        self.worker = UpdateWorker(parent=self)
        self.worker.checked.connect(self._checked)
        self.worker.failed.connect(self._failed)
        self.worker.start()

    def _checked(self, plan):
        self.plan = plan
        if not plan.available:
            self.status.setText(tr('update_latest', plan.current))
            return
        self.versions.setText(tr('update_versions', plan.current, plan.target))
        self.notes.setMarkdown(plan.notes or '')
        self.btn_page.setVisible(bool(plan.page))
        if plan.full:
            self.status.setText(tr('update_full_needed', plan.target))
            return
        mb = max(0.1, plan.download_size / 2 ** 20)
        self.status.setText(tr('update_available', plan.target) + '\n' + tr('update_size', f'{mb:.1f}', len(plan.fetch)))
        self.btn_go.setText(tr('update_btn_download'))
        self.btn_go.show()

    def _failed(self, text):
        self.status.setText(text)
        if text in (tr('update_repo_not_found'), tr('update_auth_failed')):
            self.token_box.show()
        self.bar.hide()
        self.btn_go.hide()

    def _go(self):
        if updater.pending(ROOT_DIR):
            return self._restart()
        if not self.plan or self.plan.full:
            return
        self.btn_go.setEnabled(False)
        self.btn_check.setEnabled(False)
        self.bar.setValue(0)
        self.bar.show()
        self.worker = UpdateWorker(self.plan, parent=self)
        self.worker.progress.connect(self._progress)
        self.worker.staged.connect(self._show_staged)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(self._download_ended)
        self.btn_close.setText(tr('update_btn_cancel'))
        self.worker.start()

    def _download_ended(self):
        self.btn_go.setEnabled(True)
        self.btn_check.setEnabled(True)
        self.btn_close.setText(tr('Close'))

    def _save_token(self):
        settings.save({'update_token': self.token_edit.text().strip()})
        self.token_box.hide()
        self.update_ui()

    def _rollback(self):
        back = updater.backup_info(ROOT_DIR) or {}
        if QtWidgets.QMessageBox.question(self, tr('update_title'), tr('update_back_confirm', back.get('tag', '?'))) \
                != QtWidgets.QMessageBox.StandardButton.Yes:
            return
        try:
            updater.prepare_rollback(ROOT_DIR)
        except Exception as e:
            return self._failed(error_text(e))
        self._restart()

    def _progress(self, done, total):
        self.bar.setValue(int(1000 * done / max(1, total)))
        self.status.setText(tr('update_downloading', f'{done / 2 ** 20:.1f}', f'{total / 2 ** 20:.1f}'))

    def _show_staged(self):
        self.bar.hide()
        try:
            meta = json.loads((Path(ROOT_DIR) / updater.UPDATE_DIR / 'meta' / updater.INFO_FILE).read_text(encoding='utf-8'))
            self.versions.setText(tr('update_versions', (updater.local_info(ROOT_DIR) or {}).get('tag', '?'), meta.get('tag', '?')))
        except Exception:
            pass
        self.status.setText(tr('update_staged'))
        self.btn_go.setText(tr('update_btn_restart'))
        self.btn_go.setEnabled(True)
        self.btn_go.show()

    def _restart(self):
        if app_cfg.current_status == 'ing':
            QtWidgets.QMessageBox.information(self, tr('update_title'), tr('update_busy'))
            return
        try:
            updater.launch_apply(ROOT_DIR, tr('update_apply_failed'))
        except Exception as e:
            self._failed(f"{tr('update_failed')}: {e}")
            return
        main = next((w for w in QtWidgets.QApplication.topLevelWidgets() if w.objectName() == 'MainWindow'), None)
        self.close()
        if main is not None:
            main.close()
        else:
            QtWidgets.QApplication.quit()

    def _open_page(self):
        from PySide6.QtGui import QDesktopServices
        if self.plan and self.plan.page:
            QDesktopServices.openUrl(QtCore.QUrl(self.plan.page))

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning() and self.plan is not None and not updater.pending(ROOT_DIR):
            self.worker.requestInterruption()  # stops the download; the next check starts again
            self.status.setText(tr('update_cancelled'))
        super().closeEvent(event)
