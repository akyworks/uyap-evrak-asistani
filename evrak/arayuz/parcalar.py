"""Sekmelerin ortak yapı taşları."""
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QScrollBar, QVBoxLayout, QWidget

from .anahtar import Anahtar
from .cam import Sahne, Simge


def yazi(metin, tur="", sar=False):
    e = QLabel(metin)
    e.setObjectName(tur)
    e.setTextFormat(Qt.TextFormat.PlainText)
    e.setWordWrap(sar)
    return e


def dugme(metin, islev=None, ana=False):
    d = QPushButton(metin)
    d.setAutoDefault(False)
    if ana:
        d.setObjectName("ana")
    if islev:
        d.clicked.connect(lambda _=False: islev())
    return d


def ikili(ad, aciklama):
    """Üstte ad, altında soluk açıklaması"""
    d = QVBoxLayout()
    d.setSpacing(2)
    d.addWidget(yazi(ad))
    d.addWidget(yazi(aciklama, "soluk", True))
    return d


class Kart(QFrame):
    def __init__(self, baslik, aciklama="", simge=""):
        super().__init__()
        self.setObjectName("kart")
        self.ic = QVBoxLayout(self)
        self.ic.setContentsMargins(24, 20, 24, 20)
        self.ic.setSpacing(14)
        ust = QVBoxLayout()
        ust.setSpacing(3)
        ust.addWidget(yazi(baslik, "baslik"))
        self.aciklama = yazi(aciklama, "soluk", True)
        ust.addWidget(self.aciklama)
        self.aciklama.setVisible(bool(aciklama))
        if simge:
            s = QHBoxLayout()
            s.setSpacing(14)
            s.addWidget(Simge(simge))
            s.addLayout(ust, 1)
            self.ic.addLayout(s)
        else:
            self.ic.addLayout(ust)

    def satir(self, *ogeler):
        """Metin, bileşen ya da None (boşluk) alır."""
        s = QHBoxLayout()
        s.setSpacing(10)
        for o in ogeler:
            if o is None:
                s.addStretch(1)
            else:
                sarar = isinstance(o, QLabel) and o.wordWrap()          # dar pencerede alt satıra geçen yazı kalan yeri kaplar
                s.addWidget(yazi(o) if isinstance(o, str) else o, int(sarar))
        self.ic.addLayout(s)
        return s

    def anahtar(self, metin, acik=False, aciklama=""):
        a = Anahtar()
        a.setChecked(acik)
        a.setAccessibleName(metin)
        if aciklama:
            a.setAccessibleDescription(aciklama)
            self.satir(None, a).insertLayout(0, ikili(metin, aciklama), 1000)
        else:
            self.satir(metin, None, a)
        return a

    def acilan(self, anahtar, *ogeler):
        """Yalnızca anahtar açıkken görünen ayrıntı satırı"""
        w = QWidget()
        self.ic.addWidget(w)
        s = self.satir(*ogeler)
        self.ic.removeItem(s)
        s.setParent(None)
        s.setContentsMargins(0, 0, 0, 4)
        w.setLayout(s)
        w.setVisible(anahtar.isChecked())
        anahtar.toggled.connect(lambda acik: titremeden(self, lambda: w.setVisible(acik)))


def titremeden(oge, degistir):
    """Bir satırı gösterip gizlerken ara yerleşim ekrana çizilmesin; kartlar tek adımda yerine otursun"""
    pencere = oge.window()
    pencere.setUpdatesEnabled(False)
    try:
        degistir()
        while oge is not None and not isinstance(oge, QScrollArea):
            if oge.layout():
                oge.layout().activate()
            QApplication.sendEvent(oge, QEvent(QEvent.Type.LayoutRequest))
            oge = oge.parentWidget()
    finally:
        pencere.setUpdatesEnabled(True)


class _Cubuk(QScrollBar):
    """Yeri hep ayrılı duran, gerekmediğinde görünmeyen kaydırma çubuğu; belirip kaybolurken kartlar yana oynamaz"""

    def paintEvent(self, e):
        if self.maximum() > self.minimum():
            super().paintEvent(e)


def kaydirmali(*kartlar):
    """Kartları alt alta dizen, küçük pencerede kayan sekme gövdesi"""
    govde = QWidget()
    govde.setObjectName("govde")
    d = QVBoxLayout(govde)
    d.setContentsMargins(20, Sahne.UST, 8, Sahne.ALT)      # sağdaki 12 kaydırma çubuğunun
    d.setSpacing(18)
    for k in kartlar:
        k.setMaximumWidth(760)
        satir = QHBoxLayout()          # geniş pencerede ortalanır
        satir.addStretch(1)
        satir.addWidget(k, 1000)
        satir.addStretch(1)
        d.addLayout(satir)
    d.addStretch(1)
    alan = QScrollArea()
    alan.setWidgetResizable(True)
    alan.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    alan.setWidget(govde)
    alan.setVerticalScrollBar(_Cubuk())
    alan.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    return alan
