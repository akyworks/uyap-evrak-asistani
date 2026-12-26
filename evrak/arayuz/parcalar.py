"""Sekmelerin ortak yapı taşları."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from .anahtar import Anahtar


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
        self.ic.setContentsMargins(20, 16, 20, 16)
        self.ic.setSpacing(12)
        ust = QVBoxLayout()
        ust.setSpacing(3)
        ust.addWidget(yazi(baslik, "baslik"))
        if aciklama:
            ust.addWidget(yazi(aciklama, "soluk", True))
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

    def ayrac(self):
        c = QFrame()
        c.setObjectName("ayrac")
        self.ic.addWidget(c)


def kaydirmali(*kartlar):
    """Kartları alt alta dizen, küçük pencerede kayan sekme gövdesi"""
    govde = QWidget()
    govde.setObjectName("govde")
    d = QVBoxLayout(govde)
    d.setContentsMargins(20, 18, 20, 18)
    d.setSpacing(14)
    for k in kartlar:
        k.setMaximumWidth(860)
        d.addWidget(k)
    d.addStretch(1)
    alan = QScrollArea()
    alan.setWidgetResizable(True)
    alan.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    alan.setWidget(govde)
    return alan
