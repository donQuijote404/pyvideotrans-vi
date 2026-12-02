# -*- coding: utf-8 -*-
"""Look for a new build once a day when the app starts; show a button in the status bar."""
import datetime

from PySide6 import QtCore, QtWidgets

from videotrans.configure.config import tr, settings, logger, ROOT_DIR
from videotrans.util import updater


def _button(main, text):
    btn = getattr(main, 'update_btn', None)
    if btn is None:
        btn = QtWidgets.QPushButton()
        btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        btn.setStyleSheet('color:#7ee787;font-weight:bold;background:transparent')
        btn.clicked.connect(lambda: __import__('videotrans.winform', fromlist=['get_win']).get_win('check_update'))
        main.statusBar.addWidget(btn)
        main.update_btn = btn
    btn.setText(text)
    btn.show()


def schedule_update_check(main):
    """Called once the main window is up. Only builds made with update files can update."""
    try:
        info = updater.local_info(ROOT_DIR)
        if not info:
            return
        sets = QtCore.QSettings('pyvideotrans', 'settings')
        last = sets.value('update_last_tag', '')
        if last and last != info.get('tag'):
            # the app was just updated (or went back to the build before)
            main.statusBar.showMessage('✔ ' + tr('update_done', info.get('tag', '')), 20000)
        sets.setValue('update_last_tag', info.get('tag', ''))
        if updater.pending(ROOT_DIR):
            _button(main, '⬆ ' + tr('update_ready_btn'))
            return
        if not settings.get('update_check_on_start', True):
            return
        today = datetime.date.today().isoformat()
        if sets.value('update_last_check', '') == today:
            return
        QtCore.QTimer.singleShot(20000, lambda: _start(main, sets, today))
    except Exception as e:
        logger.debug(f'[update] no startup check: {e}')


def _start(main, sets, today):
    from videotrans.component.update_dialog import UpdateWorker
    worker = UpdateWorker(parent=main)

    def done(plan):
        sets.setValue('update_last_check', today)
        if plan.available:
            _button(main, '⬆ ' + tr('update_available', plan.target))

    worker.checked.connect(done)
    worker.failed.connect(lambda m: logger.debug(f'[update] startup check failed: {m}'))
    main._update_worker = worker  # keep a reference while it runs
    worker.start()
