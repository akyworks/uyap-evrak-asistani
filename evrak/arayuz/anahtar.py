"""Açık/kapalı anahtarı (TIFF Editörü'nden)."""
from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy

class Anahtar(QAbstractButton):
    """Kaydırmalı açık/kapalı anahtarı."""

    def __init__(self, parent=None, width: int = 44, height: int = 24):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._size = QSize(width, height)
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(160)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.toggled.connect(self._animate)

    def sizeHint(self) -> QSize:
        return self._size

    def _get_knob(self) -> float:
        return self._pos

    def _set_knob(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, _get_knob, _set_knob)

    def _animate(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def setChecked(self, on: bool) -> None:  # noqa: N802 - Qt adı
        super().setChecked(on)
        self._anim.stop()
        self._set_knob(1.0 if on else 0.0)

    def track_color(self) -> QColor:
        if not self.isEnabled():
            if self.isChecked():            # kilitli ama açık: soluk ana renk
                r = QColor(self.palette().color(QPalette.ColorGroup.Active, QPalette.ColorRole.Highlight))
                r.setAlpha(110)
                return r
            return self.palette().mid().color()
        on = self.palette().highlight().color()
        off = self.palette().mid().color()
        t = self._pos
        return QColor(round(off.red() + (on.red() - off.red()) * t),
                      round(off.green() + (on.green() - off.green()) * t),
                      round(off.blue() + (on.blue() - off.blue()) * t))

    def knob_rect(self) -> QRectF:
        h = self.height()
        d = h - 6
        x = 3 + (self.width() - d - 6) * self._pos
        return QRectF(x, 3, d, d)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.track_color())
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        self.paint_knob(p, self.knob_rect())
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(self.palette().windowText().color(), 1.4))
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), r.height() / 2, r.height() / 2)
        p.end()

    def paint_knob(self, p: QPainter, k: QRectF) -> None:
        p.setBrush(QColor(255, 255, 255))
        p.setPen(QPen(QColor(0, 0, 0, 40), 1))
        p.drawEllipse(k)
