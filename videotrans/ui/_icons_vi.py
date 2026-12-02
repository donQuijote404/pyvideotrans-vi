# -*- coding: utf-8 -*-
"""Small line icons for the Vietnamese main window, drawn with QPainter.

Drawn in code (24x24 grid, round 2 px strokes) so they need no image files
or the Qt SVG plugin, and stay sharp at any display scale.
"""
from PySide6 import QtCore, QtGui
from PySide6.QtCore import QPointF, QRectF


def _poly(p, pts, close=False):
    path = QtGui.QPainterPath(QPointF(*pts[0]))
    for pt in pts[1:]:
        path.lineTo(QPointF(*pt))
    if close:
        path.closeSubpath()
    p.drawPath(path)


def _video(p):
    p.drawRoundedRect(QRectF(2, 6, 14, 12), 2.5, 2.5)
    _poly(p, [(16, 10.5), (22, 7), (22, 17), (16, 13.5)], close=True)


def _mic(p):
    p.drawRoundedRect(QRectF(9, 2.5, 6, 11.5), 3, 3)
    p.drawArc(QRectF(5, 4, 14, 13), 180 * 16, 180 * 16)
    p.drawLine(QPointF(12, 17), QPointF(12, 21))
    p.drawLine(QPointF(8.5, 21), QPointF(15.5, 21))


def _globe(p):
    p.drawEllipse(QRectF(3, 3, 18, 18))
    p.drawEllipse(QRectF(8, 3, 8, 18))
    p.drawLine(QPointF(3, 12), QPointF(21, 12))


def _speaker(p):
    _poly(p, [(3, 9), (7, 9), (12, 5), (12, 19), (7, 15), (3, 15)], close=True)
    p.drawArc(QRectF(11, 8.5, 7, 7), -55 * 16, 110 * 16)
    p.drawArc(QRectF(9.5, 5, 12, 14), -55 * 16, 110 * 16)


def _subtitle(p):
    p.drawRoundedRect(QRectF(2.5, 5, 19, 14), 3, 3)
    p.drawLine(QPointF(6.5, 11), QPointF(9.5, 11))
    p.drawLine(QPointF(12.5, 11), QPointF(17.5, 11))
    p.drawLine(QPointF(6.5, 15), QPointF(14.5, 15))


def _doc(p):
    _poly(p, [(14, 2.5), (6, 2.5), (6, 21.5), (19, 21.5), (19, 7.5), (14, 2.5), (14, 7.5), (19, 7.5)])
    p.drawLine(QPointF(9, 13), QPointF(16, 13))
    p.drawLine(QPointF(9, 17), QPointF(14, 17))


def _users(p):
    p.drawEllipse(QRectF(5, 4, 7, 7))
    p.drawArc(QRectF(2.5, 14, 12, 12), 0, 180 * 16)
    p.drawEllipse(QRectF(14, 5.5, 5, 5))
    p.drawArc(QRectF(13.5, 14, 8, 9), 0, 110 * 16)


def _layers(p):
    _poly(p, [(12, 3), (21, 8), (12, 13), (3, 8)], close=True)
    _poly(p, [(3, 12.5), (12, 17.5), (21, 12.5)])
    _poly(p, [(3, 16.5), (12, 21.5), (21, 16.5)])


def _folder(p):
    _poly(p, [(3, 6), (9.5, 6), (11.5, 8.5), (21, 8.5), (21, 19), (3, 19)], close=True)


def _plus(p):
    p.drawLine(QPointF(12, 5), QPointF(12, 19))
    p.drawLine(QPointF(5, 12), QPointF(19, 12))


def _sliders(p):
    for y, x in ((6, 15), (12, 8), (18, 13)):
        p.drawLine(QPointF(3, y), QPointF(21, y))
        p.drawEllipse(QPointF(x, y), 2, 2)


def _play(p):
    p.setBrush(p.pen().color())
    _poly(p, [(7, 4.5), (19.5, 12), (7, 19.5)], close=True)


def _info(p):
    p.drawEllipse(QRectF(3, 3, 18, 18))
    p.drawLine(QPointF(12, 11), QPointF(12, 16.5))
    p.drawPoint(QPointF(12, 7.5))


DRAW = {
    'video': _video, 'mic': _mic, 'globe': _globe, 'speaker': _speaker, 'subtitle': _subtitle,
    'doc': _doc, 'users': _users, 'layers': _layers, 'folder': _folder, 'plus': _plus,
    'sliders': _sliders, 'play': _play, 'info': _info,
}


def pixmap(name, color='#dfe1e2', size=20, ratio=None):
    if ratio is None:
        app = QtGui.QGuiApplication.instance()
        ratio = app.devicePixelRatio() if app else 1.0
    ratio = max(1.0, float(ratio))
    pm = QtGui.QPixmap(round(size * ratio), round(size * ratio))
    pm.setDevicePixelRatio(ratio)
    pm.fill(QtCore.Qt.GlobalColor.transparent)
    p = QtGui.QPainter(pm)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    p.scale(size / 24.0, size / 24.0)
    pen = QtGui.QPen(QtGui.QColor(color), 2.0)
    pen.setCapStyle(QtCore.Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    DRAW[name](p)
    p.end()
    return pm


def icon(name, color='#dfe1e2', size=20, active_color=None):
    ic = QtGui.QIcon()
    ic.addPixmap(pixmap(name, color, size), QtGui.QIcon.Mode.Normal, QtGui.QIcon.State.Off)
    if active_color:
        ic.addPixmap(pixmap(name, active_color, size), QtGui.QIcon.Mode.Normal, QtGui.QIcon.State.On)
    ic.addPixmap(pixmap(name, '#6b7c8c', size), QtGui.QIcon.Mode.Disabled, QtGui.QIcon.State.Off)
    return ic
