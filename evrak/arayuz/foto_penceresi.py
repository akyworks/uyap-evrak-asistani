"""Telefon fotoğrafını düzeltme penceresi: köşeler sürüklenir, sonuç yanda görünür."""
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ..cekirdek import foto
from .cizim import qresim
from .islem_pencereleri import Pencerecik
from .parcalar import dugme, yazi

KIPLER = foto.BELGE, foto.RENKLI, foto.SIYAH_BEYAZ
KENAR = 14


class KoseAlani(QWidget):
    """Fotoğraf ve üzerinde sürüklenen dört köşe"""
    degisti = Signal()
    birakildi = Signal()

    def __init__(self):
        super().__init__()
        self.resim, self.koseler, self.tutulan = QPixmap(), foto.TAMAMI, -1
        self.setMinimumSize(380, 440)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Fotoğraf köşeleri")
        self.setToolTip("Köşeleri kâğıdın köşelerine sürükleyin. Klavyeyle: köşe için 1-4, taşımak için ok tuşları.")

    def ver(self, img, koseler):
        self.resim, self.koseler, self.tutulan = QPixmap.fromImage(qresim(img)), koseler, -1
        self.update()

    def yer(self) -> QRectF:
        a = QRectF(self.rect()).adjusted(KENAR, KENAR, -KENAR, -KENAR)
        b = self.resim.deviceIndependentSize()
        if b.isEmpty():
            return a
        kat = min(a.width() / b.width(), a.height() / b.height())
        r = QRectF(0, 0, b.width() * kat, b.height() * kat)
        r.moveCenter(a.center())
        return r

    def noktalar(self):
        r = self.yer()
        return [QPointF(r.x() + x * r.width(), r.y() + y * r.height()) for x, y in self.koseler]

    def tasi(self, i, x, y):
        k = list(self.koseler)
        k[i] = min(1.0, max(0.0, x)), min(1.0, max(0.0, y))
        if foto.gecerli_mi(k):              # köşeler birbirinin üzerinden geçemez
            self.koseler = tuple(k)
            self.update()
            self.degisti.emit()

    def _yakin(self, p):
        uzaklik = [(p - n).manhattanLength() for n in self.noktalar()]
        i = min(range(4), key=uzaklik.__getitem__)
        return i if uzaklik[i] < 45 else -1

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.tutulan = self._yakin(e.position())
            self.update()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.MouseButton.LeftButton:
            if self.tutulan >= 0:
                r, p = self.yer(), e.position()
                self.tasi(self.tutulan, (p.x() - r.x()) / r.width(), (p.y() - r.y()) / r.height())
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor if self._yakin(e.position()) < 0 else Qt.CursorShape.SizeAllCursor)

    def mouseReleaseEvent(self, e):
        self.birakildi.emit()

    def keyPressEvent(self, e):
        yon = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1),
               Qt.Key.Key_Down: (0, 1)}.get(e.key())
        if Qt.Key.Key_1 <= e.key() <= Qt.Key.Key_4:
            self.tutulan = e.key() - Qt.Key.Key_1
            self.update()
        elif yon and self.tutulan >= 0:
            x, y = self.koseler[self.tutulan]
            self.tasi(self.tutulan, x + yon[0] * 0.003, y + yon[1] * 0.003)
            self.birakildi.emit()
        else:
            super().keyPressEvent(e)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r, n = self.yer(), self.noktalar()
        p.drawPixmap(r, self.resim, QRectF(self.resim.rect()))
        p.setPen(QPen(QColor("#2563EB"), 2.5))
        p.setBrush(QColor(37, 99, 235, 28))
        p.drawPolygon(QPolygonF(n))
        for i, k in enumerate(n):
            p.setPen(QPen(QColor("#2563EB"), 3))
            p.setBrush(QColor("#2563EB") if i == self.tutulan else QColor("white"))
            p.drawEllipse(k, 8, 8)


class FotoPenceresi(Pencerecik):
    """secim: (köşeler, kip)"""

    def __init__(self, ust, img, sira="", kip=0):
        super().__init__(ust, "Fotoğrafı düzelt" + sira,
                         "Mavi köşeleri kâğıdın köşelerine sürükleyin. Eğrilik ve gölge giderilir.", "Uygula", 860)
        self.kucuk = img.convert("RGB") if img.mode == "1" else img.copy()
        self.kucuk.thumbnail((1100, 1100))
        self.alan = KoseAlani()
        self.onizleme = QLabel()
        self.onizleme.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.onizleme.setMinimumSize(340, 440)
        self.onizleme.setAccessibleName("Düzeltilmiş hali")
        satir = QHBoxLayout()
        satir.setSpacing(16)
        satir.addWidget(self.alan, 1)
        sag = QVBoxLayout()
        sag.addWidget(self.onizleme, 1)
        satir.addLayout(sag, 1)
        self.k.ic.addLayout(satir, 1)
        self.kip = self.secenek("Görünüm", ["Belge", "Renkli", "Siyah-beyaz"], kip)
        self.bilgi = yazi("", "soluk", True)
        self.k.ic.addWidget(self.bilgi)
        self.alt.insertWidget(0, dugme("Köşeleri yeniden bul", self.bul))
        self.alt.insertWidget(1, dugme("Bütün fotoğraf", lambda: self._koseler(foto.TAMAMI, "")))
        self._saat = QTimer(self, singleShot=True, interval=60)
        self._saat.timeout.connect(self._goster)
        self.alan.degisti.connect(self._saat.start)
        self.kip.degisti.connect(lambda _: self._goster())
        self.bul()

    def bul(self):
        k = foto.koseleri_bul(self.kucuk)
        self._koseler(k or foto.TAMAMI, "" if k else "Kâğıdın köşeleri bulunamadı. Köşeleri siz sürükleyin.")

    def _koseler(self, k, bilgi):
        self.bilgi.setText(bilgi)
        self.bilgi.setVisible(bool(bilgi))
        self.alan.ver(self.kucuk, k)
        self._goster()

    def _goster(self):
        img, _ = foto.duzelt(self.kucuk, self.alan.koseler, KIPLER[self.kip.sira()])
        oran = self.devicePixelRatioF()
        q = QPixmap.fromImage(qresim(img)).scaled(
            self.onizleme.minimumSize() * oran, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        q.setDevicePixelRatio(oran)
        self.onizleme.setPixmap(q)

    def oku(self):
        return self.alan.koseler, KIPLER[self.kip.sira()]
