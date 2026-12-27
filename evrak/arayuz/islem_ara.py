"""⌘K: bütün işlemleri adıyla bulup çalıştıran arama kutusu. Seçili evraka uymayanlar altta ve soluk görünür."""
from PySide6.QtCore import QEvent, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QFrame, QLineEdit, QListWidget, QListWidgetItem, QStyle,
                               QStyledItemDelegate, QVBoxLayout)

from . import tema
from .cam import simge_ciz

ISLEM = Qt.ItemDataRole.UserRole
_DUZ = str.maketrans("çğıöşüâîû'’", "cgiosuaiu  ")


def duz(metin) -> str:
    """Büyük/küçük harf ve Türkçe harf ayrımı kalkar: “donustur” da “DÖNÜŞTÜR” de bulunur"""
    return metin.replace("İ", "i").replace("I", "ı").lower().translate(_DUZ)


class Islem:
    def __init__(self, ad, grup, simge, islev, uygun=True, anahtar=""):
        self.ad, self.grup, self.simge, self.islev, self.uygun = ad, grup, simge, islev, uygun
        self._ad, self._hepsi = duz(ad), duz(f"{ad} {grup} {anahtar}")

    def puan(self, sozler):
        """None: aranana uymuyor. Küçük olan üstte: önce uygunlar, sonra adında geçenler"""
        if not all(s in self._hepsi for s in sozler):
            return None
        return not self.uygun, not all(s in self._ad for s in sozler), not (sozler and self._ad.startswith(sozler[0]))


class _Cizici(QStyledItemDelegate):
    def sizeHint(self, *_):
        return QSize(100, 40)

    def paint(self, p, secenek, sira):
        i, r = sira.data(ISLEM), secenek.rect
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if secenek.state & QStyle.StateFlag.State_Selected:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tema.renk("secili"))
            p.drawRoundedRect(QRectF(r), 8, 8)
        simge_ciz(p, i.simge, QRectF(r.x() + 12, r.y() + 11, 18, 18), tema.simge_rengi(i.simge) if i.uygun else tema.renk("pasif"))
        p.setPen(tema.renk("yazi" if i.uygun else "pasif"))
        p.drawText(r.adjusted(42, 0, -12, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, i.ad)
        f = QFont(secenek.font)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(tema.renk("soluk" if i.uygun else "pasif"))
        p.drawText(r.adjusted(42, 0, -12, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                   i.grup if i.uygun else "Bu evraka uymuyor")
        p.restore()


class IslemAra(QFrame):
    EN, SATIR = 560, 9

    def __init__(self, pencere):
        super().__init__(pencere)
        self.setObjectName("ara_kutusu")
        self.islemler = []
        d = QVBoxLayout(self)
        d.setContentsMargins(8, 8, 8, 8)
        d.setSpacing(6)
        self.aranan = QLineEdit()
        self.aranan.setObjectName("ara_alani")
        self.aranan.setPlaceholderText("Ne yapmak istiyorsunuz?")
        self.aranan.setAccessibleName("İşlem ara")
        self.aranan.textChanged.connect(self._suz)
        self.aranan.installEventFilter(self)
        self.liste = QListWidget()
        self.liste.setObjectName("evraklar")
        self.liste.setAccessibleName("Bulunan işlemler")
        self.liste.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.liste.setItemDelegate(_Cizici(self.liste))
        self.liste.setMouseTracking(True)
        self.liste.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.liste.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.liste.itemEntered.connect(lambda o: o.flags() & Qt.ItemFlag.ItemIsEnabled and self.liste.setCurrentItem(o))
        self.liste.itemClicked.connect(lambda _: self._calistir())
        d.addWidget(self.aranan)
        d.addWidget(self.liste)
        self.hide()

    def ac(self, islemler):
        self.islemler = islemler
        self.aranan.clear()
        self._suz()
        self.show()
        self.raise_()
        self.aranan.setFocus()

    def _suz(self, *_):
        sozler = duz(self.aranan.text()).split()
        bulunan = [(p, n, i) for n, i in enumerate(self.islemler) if (p := i.puan(sozler)) is not None]
        self.liste.clear()
        for _, _, i in sorted(bulunan, key=lambda x: x[:2]):
            o = QListWidgetItem(i.ad)
            o.setData(ISLEM, i)
            if not i.uygun:
                o.setFlags(Qt.ItemFlag.NoItemFlags)
            self.liste.addItem(o)
        if not bulunan:
            o = QListWidgetItem("")
            o.setData(ISLEM, Islem("Böyle bir işlem yok", "", "ara", None, False))
            o.setFlags(Qt.ItemFlag.NoItemFlags)
            self.liste.addItem(o)
        self._git(0, 1)
        self.yerlestir()

    def yerlestir(self):
        w = self.parentWidget()
        en = min(self.EN, w.width() - 40)
        satir = min(self.liste.count(), self.SATIR, max(3, (w.height() - 200) // 40))
        self.liste.setFixedHeight(satir * 40)
        boy = self.layout().sizeHint().height()
        self.setGeometry(QRect((w.width() - en) // 2, w.cubuk_ust.geometry().bottom() + 8, en, boy))

    def _git(self, sira, yon):
        while 0 <= sira < self.liste.count():
            if self.liste.item(sira).flags() & Qt.ItemFlag.ItemIsEnabled:
                self.liste.setCurrentRow(sira)
                return
            sira += yon

    def _calistir(self):
        o = self.liste.currentItem()
        if o and o.flags() & Qt.ItemFlag.ItemIsEnabled:
            self.kapat()
            o.data(ISLEM).islev()

    def kapat(self):
        if not self.isHidden():
            self.hide()
            self.parentWidget().liste.setFocus()

    def eventFilter(self, _, e):
        if e.type() == QEvent.Type.FocusOut and e.reason() != Qt.FocusReason.ActiveWindowFocusReason:
            self.hide()
        elif e.type() == QEvent.Type.KeyPress:
            t = e.key()
            if t in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                yon = 1 if t == Qt.Key.Key_Down else -1
                self._git(self.liste.currentRow() + yon, yon)
            elif t in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._calistir()
            elif t == Qt.Key.Key_Escape:
                self.kapat()
            else:
                return False
            return True
        return False
