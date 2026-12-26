"""Sekmelerin ortak yapı taşları."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from .anahtar import Anahtar
from .cam import Golgeli, Sahne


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


class Kart(QFrame):
    def __init__(self, baslik, aciklama=""):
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
        self.ic.addLayout(ust)

    def satir(self, *ogeler):
        """Metin, bileşen ya da None (boşluk) alır."""
        s = QHBoxLayout()
        s.setSpacing(10)
        for o in ogeler:
            if o is None:
                s.addStretch(1)
            else:
                s.addWidget(yazi(o) if isinstance(o, str) else o)
        self.ic.addLayout(s)
        return s

    def anahtar(self, metin, acik=False):
        a = Anahtar()
        a.setChecked(acik)
        a.setAccessibleName(metin)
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
        anahtar.toggled.connect(w.setVisible)


def kaydirmali(*kartlar):
    """Kartları alt alta dizen, küçük pencerede kayan sekme gövdesi"""
    govde = Golgeli()
    govde.setObjectName("govde")
    d = QVBoxLayout(govde)
    d.setContentsMargins(20, Sahne.UST, 20, Sahne.ALT)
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
    # Kaydırma çubuğu belirince kartlar yana oynamasın
    alan.verticalScrollBar().rangeChanged.connect(
        lambda _, son: d.setContentsMargins(20, Sahne.UST, 8 if son else 20, Sahne.ALT))
    return alan
