"""En üstteki belge sekmeleri: listedeki her evrak bir sekme. Mac'te pencere düğmelerinin yanında, başlık çubuğunda durur."""
import ctypes
import ctypes.util
import os
import sys

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QAbstractButton, QTabBar

from ..cekirdek.ortak import uzanti
from . import tema
from .cam import simge_ciz


class _Kapat(QAbstractButton):
    def __init__(self, ad, islev):
        super().__init__()
        self.setToolTip("Listeden kaldır")
        self.setAccessibleName(f"{ad}: listeden kaldır")
        self.setFixedSize(20, 20)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(lambda _=False: islev())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse():
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tema.renk("cizgi"))
            p.drawRoundedRect(QRectF(self.rect()), 5, 5)
        simge_ciz(p, "carpi", QRectF(3, 3, 14, 14), tema.renk("soluk"))


class BelgeSekmeleri(QTabBar):
    EN, BOY = 210, 32
    secildi = Signal(str)           # yol
    kapansin = Signal(str)

    def __init__(self):
        super().__init__()
        self.yollar = []
        self.setAccessibleName("Açık evraklar")
        self.setObjectName("belgeler")
        self.setDrawBase(False)
        self.setExpanding(False)
        self.setElideMode(Qt.TextElideMode.ElideMiddle)
        self.setUsesScrollButtons(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        # Basılan sekme zaten seçiliyse de haber verir (o sırada Ayarlar açık olabilir)
        self.tabBarClicked.connect(self._basildi)
        self.currentChanged.connect(self._basildi)

    def _basildi(self, i):
        if 0 <= i < len(self.yollar):
            self.secildi.emit(self.yollar[i])

    def ver(self, yollar, gecerli):
        self.blockSignals(True)
        if yollar != self.yollar:
            while self.count():
                self.removeTab(0)
            self.yollar = list(yollar)
            for i, y in enumerate(yollar):
                ad = os.path.basename(y)
                self.addTab(ad.replace("&", "&&"))
                self.setTabToolTip(i, y)
                self.setTabButton(i, QTabBar.ButtonPosition.RightSide, _Kapat(ad, lambda y=y: self.kapansin.emit(y)))
        self.setVisible(bool(yollar))
        if gecerli in self.yollar:
            self.setCurrentIndex(self.yollar.index(gecerli))
        self.blockSignals(False)

    def tabSizeHint(self, i):
        return QSize(min(self.EN, self.fontMetrics().horizontalAdvance(self.tabText(i)) + 78), self.BOY)

    def minimumTabSizeHint(self, i):
        return self.tabSizeHint(i)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for i in range(self.count()):
            r, secili = QRectF(self.tabRect(i)), i == self.currentIndex()
            if secili or self.tabRect(i).contains(self.mapFromGlobal(self.cursor().pos())):
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(tema.renk("yan_zemin" if secili else "yuzey2"))
                p.save()
                p.setClipRect(r)
                p.drawRoundedRect(r.adjusted(1, 1, -1, 8), 7, 7)           # altı çubukla birleşir
                p.restore()
            if secili and self.hasFocus():
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.setPen(tema.renk("vurgu"))
                p.drawRoundedRect(r.adjusted(3.5, 3.5, -3.5, -3.5), 5, 5)
            simge_ciz(p, "evrak", QRectF(r.x() + 10, r.y() + 8, 17, 17),
                      tema.tur_rengi(tema.TURLER.get(uzanti(self.yollar[i]), ("", "#475569"))[1]))
            p.setPen(tema.renk("yazi" if secili else "soluk"))
            yer = r.adjusted(33, 0, -34, 0)
            p.drawText(yer, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.fontMetrics().elidedText(
                self.tabText(i).replace("&&", "&"), Qt.TextElideMode.ElideMiddle, int(yer.width())))


def baslik_yazisini_gizle(pencere) -> None:
    """Mac'te pencerenin adı sekmelerin üstüne yazılmasın; ad, Pencere menüsünde ve ekran okuyucuda kalır"""
    if sys.platform != "darwin" or pencere.windowHandle() is None:
        return
    from PySide6.QtGui import QGuiApplication
    if QGuiApplication.platformName() != "cocoa":
        return
    o = ctypes.CDLL(ctypes.util.find_library("objc"))
    o.sel_registerName.restype, o.sel_registerName.argtypes = ctypes.c_void_p, [ctypes.c_char_p]
    al = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(("objc_msgSend", o))
    ver = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long)(("objc_msgSend", o))
    w = al(int(pencere.winId()), o.sel_registerName(b"window"))
    if w:
        ver(w, o.sel_registerName(b"setTitleVisibility:"), 1)
