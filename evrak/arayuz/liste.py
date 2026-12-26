"""Soldaki evrak listesi: sürükle-bırak, sıralama, e-imza bilgisi."""
import os
import re
from concurrent.futures import ThreadPoolExecutor

from PySide6.QtCore import QRect, QSize, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate

from ..cekirdek.imza import eimza_bilgisi_al
from ..cekirdek.ortak import DESTEKLENEN_UZANTILAR, uzanti
from . import tema

YOL, IMZA, BOYUT = (Qt.ItemDataRole.UserRole + i for i in range(3))


def dogal_sira(ad):
    """'ek2' dosyası 'ek10' dosyasından önce gelsin."""
    return [int(p) if p.isdigit() else p.casefold() for p in re.split(r"([0-9]+)", ad)]


def boyut_yaz(bayt):
    if bayt < 1024 * 1024:
        return f"{max(1, round(bayt / 1024))} KB"
    return f"{bayt / 1024 / 1024:.1f} MB".replace(".", ",")


class _Cizici(QStyledItemDelegate):
    YUKSEKLIK = 54

    def sizeHint(self, *_):
        return QSize(100, self.YUKSEKLIK)

    def paint(self, p, secenek, sira):
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = secenek.rect.adjusted(2, 2, -2, -2)
        secili = bool(secenek.state & QStyle.StateFlag.State_Selected)
        if secili or secenek.state & QStyle.StateFlag.State_MouseOver:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tema.renk("secim" if secili else "yuzey2"))
            p.drawRoundedRect(r, 12, 12)

        uz = uzanti(sira.data(YOL))
        tur, renk = tema.TURLER.get(uz, (uz[1:4].upper(), "#475569"))
        rozet = QRect(r.x() + 8, r.y() + (r.height() - 32) // 2, 34, 32)
        p.setPen(Qt.PenStyle.NoPen)
        renk = QColor(renk)
        if tema.koyu_mu():
            renk = renk.lighter(210) if renk.lightness() < 110 else renk.lighter(150)
        soluk = QColor(renk)
        soluk.setAlpha(34)
        p.setBrush(soluk)
        p.drawRoundedRect(rozet, 9, 9)
        f = QFont(secenek.font)
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        p.setPen(renk)
        p.drawText(rozet, Qt.AlignmentFlag.AlignCenter, tur)

        x, gen = rozet.right() + 10, r.right() - rozet.right() - 18
        f = QFont(secenek.font)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(tema.renk("yazi"))
        ad = QFontMetrics(f).elidedText(sira.data(Qt.ItemDataRole.DisplayRole), Qt.TextElideMode.ElideMiddle, gen)
        p.drawText(QRect(x, r.y() + 6, gen, 19), Qt.AlignmentFlag.AlignVCenter, ad)

        f.setPixelSize(12)
        p.setFont(f)
        olcu = QFontMetrics(f)
        alt = QRect(x, r.y() + 26, gen, 17)
        p.setPen(tema.renk("soluk"))
        boyut = boyut_yaz(sira.data(BOYUT))
        p.drawText(alt, Qt.AlignmentFlag.AlignVCenter, boyut)
        imza = sira.data(IMZA) or {"durum": "yok"}
        if imza["durum"] != "yok":
            metin, ton = ((f"e-imza: {imza['imzalayan']}", "iyi") if imza["durum"] == "bulundu"
                          else ("e-imza okunamadı", "uyari"))
            kayma = olcu.horizontalAdvance(boyut) + 12
            p.setPen(tema.renk(ton))
            p.drawText(alt.adjusted(kayma, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter,
                       olcu.elidedText(metin, Qt.TextElideMode.ElideRight, gen - kayma))
        p.restore()


class EvrakListesi(QListWidget):
    degisti = Signal()               # dosyalar, sıra ya da seçim değişti
    acilsin = Signal(str)
    _imza_okundu = Signal(str, object)

    def __init__(self, ust=None):
        super().__init__(ust)
        self.setObjectName("evraklar")
        self.setAccessibleName("Evrak listesi")
        self.setItemDelegate(_Cizici(self))
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._okuyucu = ThreadPoolExecutor(1)
        self._imza_okundu.connect(self._imza_yaz)
        self.itemSelectionChanged.connect(self.degisti)
        self.itemActivated.connect(lambda o: self.acilsin.emit(o.data(YOL)))
        for s in (self.model().rowsInserted, self.model().rowsRemoved, self.model().rowsMoved):
            s.connect(lambda *_: self.degisti.emit())

    # ---------------------------------------------------------------- içerik
    def yollar(self) -> list:
        return [self.item(i).data(YOL) for i in range(self.count())]

    def secili_yollar(self) -> list:
        return [self.item(i).data(YOL) for i in range(self.count()) if self.item(i).isSelected()]

    def ekle(self, yollar) -> tuple:
        """(eklenen, desteklenmeyen) sayıları. Klasörlerin içindeki evraklar da eklenir."""
        dosyalar, reddedilen = [], 0
        for yol in yollar:
            if os.path.isdir(yol):
                for kok, klasorler, adlar in os.walk(yol):
                    klasorler[:] = sorted((k for k in klasorler if not k.startswith(".")), key=dogal_sira)
                    dosyalar += [os.path.join(kok, a) for a in sorted(adlar, key=dogal_sira)
                                 if uzanti(a) in DESTEKLENEN_UZANTILAR and not a.startswith((".", "~$"))]
            elif os.path.isfile(yol) and uzanti(yol) in DESTEKLENEN_UZANTILAR:
                dosyalar.append(yol)
            else:
                reddedilen += 1
        var, eklenen = set(self.yollar()), 0
        for yol in map(os.path.abspath, dosyalar):
            if yol in var:
                continue
            var.add(yol)
            eklenen += 1
            oge = QListWidgetItem(os.path.basename(yol))
            oge.setData(YOL, yol)
            oge.setData(BOYUT, os.path.getsize(yol))
            oge.setToolTip(yol)
            self.addItem(oge)
            self._okuyucu.submit(self._imza_oku, yol)
        if eklenen and not self.selectedItems():
            self.setCurrentRow(self.count() - eklenen)
        return eklenen, reddedilen

    def secileni_kaldir(self):
        satir = min((self.row(o) for o in self.selectedItems()), default=0)
        for o in self.selectedItems():
            self.takeItem(self.row(o))
        if self.count():
            self.setCurrentRow(min(satir, self.count() - 1))
        self.degisti.emit()

    def tasi(self, yon):
        """Seçili evrakları bir sıra yukarı (-1) ya da aşağı (+1) taşır."""
        satirlar = sorted((self.row(o) for o in self.selectedItems()), reverse=yon > 0)
        if not satirlar or not 0 <= satirlar[0] + yon < self.count():
            return
        secili = [self.item(s) for s in satirlar]
        for s in satirlar:
            self.insertItem(s + yon, self.takeItem(s))
        self.clearSelection()
        self.setCurrentItem(secili[0])
        for o in secili:
            o.setSelected(True)
        self.degisti.emit()

    def kapat(self):
        self._okuyucu.shutdown(wait=False, cancel_futures=True)

    # ---------------------------------------------------------------- e-imza
    def _imza_oku(self, yol):
        try:
            self._imza_okundu.emit(yol, eimza_bilgisi_al(yol))
        except RuntimeError:
            pass         # pencere kapandı

    @Slot(str, object)
    def _imza_yaz(self, yol, bilgi):
        for i in range(self.count()):
            if self.item(i).data(YOL) == yol:
                self.item(i).setData(IMZA, bilgi)
                if bilgi["durum"] != "yok":
                    self.item(i).setToolTip(f"{yol}\n{bilgi['aciklama']}")

    # ---------------------------------------------------------------- fare ve klavye
    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.secileni_kaldir()
        else:
            super().keyPressEvent(e)

    # Dışarıdan gelen dosyaları ana pencere karşılar; burada yalnızca sıralama yapılır
    def dragEnterEvent(self, e):
        e.ignore() if e.mimeData().hasUrls() else super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        e.ignore() if e.mimeData().hasUrls() else super().dragMoveEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.count():
            return
        p = QPainter(self.viewport())
        r = self.viewport().rect().adjusted(24, 0, -24, 0)
        f = self.font()
        f.setPixelSize(14)
        f.setBold(True)
        p.setFont(f)
        p.setPen(tema.renk("yazi"))
        orta = r.center().y()
        p.drawText(QRect(r.x(), orta - 34, r.width(), 24), Qt.AlignmentFlag.AlignCenter, "Evrakları buraya bırakın")
        f.setBold(False)
        f.setPixelSize(13)
        p.setFont(f)
        p.setPen(tema.renk("soluk"))
        p.drawText(QRect(r.x(), orta - 6, r.width(), 60),
                   Qt.AlignmentFlag.AlignHCenter | Qt.TextFlag.TextWordWrap, "PDF, UDF, Word, TIFF ve görseller")
