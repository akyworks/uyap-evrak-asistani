"""Sayfaların yan yana dizildiği ızgara; sürükleyerek sıralanır."""
from PySide6.QtCore import QPoint, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap, QTransform
from PySide6.QtWidgets import QAbstractItemView, QListWidget, QListWidgetItem, QStyle, QStyledItemDelegate

from . import tema

EN, BOY = 116, 150
KIMLIK, RESIM, ISARETLI = (Qt.ItemDataRole.UserRole + i for i in (1, 2, 3))


class _Cizer(QStyledItemDelegate):
    def sizeHint(self, *_):
        return QSize(EN + 20, BOY + 34)

    def paint(self, p, o, i):
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        secili = bool(o.state & QStyle.StateFlag.State_Selected)
        if secili:
            p.setPen(QPen(tema.renk("vurgu"), 1.5))
            p.setBrush(tema.renk("secili"))
            p.drawRoundedRect(QRectF(o.rect).adjusted(4, 1, -4, -1), 8, 8)
        alan = QRect(o.rect.center().x() - EN // 2, o.rect.y() + 8, EN, BOY)
        pix = i.data(RESIM)
        boyut = pix.size() if pix else QSize(100, 141)
        yer = QRect(QPoint(), boyut.scaled(alan.size(), Qt.AspectRatioMode.KeepAspectRatio))
        yer.moveCenter(alan.center())
        p.fillRect(yer, QColor("white"))
        if pix:
            p.drawPixmap(yer, pix)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(tema.renk("cizgi"), 1))
        p.drawRect(QRectF(yer))
        if i.data(ISARETLI):
            p.setPen(QPen(QColor("white"), 1.5))
            p.setBrush(QColor("#E11D48"))
            p.drawEllipse(QRectF(yer.right() - 15, yer.top() + 5, 10, 10))
        p.setPen(tema.renk("yazi" if secili else "soluk"))
        p.drawText(QRect(o.rect.x(), alan.bottom() + 3, o.rect.width(), 20), Qt.AlignmentFlag.AlignCenter,
                   str(i.row() + 1))
        p.restore()


class KucukResimler(QListWidget):
    acildi = Signal(int)            # sıra
    siralandi = Signal(list)        # kimlikler
    gorunenler_degisti = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("evraklar")
        self.setAccessibleName("Sayfalar")
        self.setItemDelegate(_Cizer(self))
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setUniformItemSizes(True)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Pencere genişledikçe satıra daha çok sayfa sığar
        self.setFlow(QListWidget.Flow.LeftToRight)
        self.setWrapping(True)
        self.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.setGridSize(QSize(EN + 36, BOY + 48))
        self._ham, self._cevrik = {}, {}
        self._saat = QTimer(self, singleShot=True, interval=40)
        self._saat.timeout.connect(self.gorunenler_degisti)
        self.verticalScrollBar().valueChanged.connect(lambda _: self._saat.start())
        self.currentRowChanged.connect(lambda i: i >= 0 and self.acildi.emit(i))

    def sayfalari_ver(self, sayfalar, gecerli):
        yer = self.verticalScrollBar().value()
        self.blockSignals(True)
        self.clear()
        for s in sayfalar:
            o = QListWidgetItem()
            o.setData(KIMLIK, s.kimlik)
            o.setData(RESIM, self._resim(s))
            o.setData(ISARETLI, bool(s.isaretler))
            o.setFlags(o.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
            self.addItem(o)
        if 0 <= gecerli < len(sayfalar):
            self.setCurrentRow(gecerli)
        self.blockSignals(False)
        self.verticalScrollBar().setValue(yer)
        self._saat.start()

    def resim_ver(self, s, q):
        self._ham[s.kimlik] = q
        self.tazele(s)

    def tazele(self, s):
        for i in range(self.count()):
            if self.item(i).data(KIMLIK) == s.kimlik:
                self.item(i).setData(RESIM, self._resim(s))
                return

    def isaretlileri_ver(self, kimlikler):
        for i in range(self.count()):
            self.item(i).setData(ISARETLI, self.item(i).data(KIMLIK) in kimlikler)

    def var(self, s):
        return s.kimlik in self._ham

    def unut(self):
        self._ham.clear()
        self._cevrik.clear()

    def _resim(self, s):
        a = s.kimlik, s.donus
        if a not in self._cevrik:
            q = self._ham.get(s.kimlik)
            if q is None or q.isNull():
                return None
            self._cevrik[a] = QPixmap.fromImage(q.transformed(QTransform().rotate(s.donus)) if s.donus else q)
        return self._cevrik[a]

    def gecerli_yap(self, i):
        if i == self.currentRow() and self.item(i) and self.item(i).isSelected():
            return
        self.blockSignals(True)
        self.setCurrentRow(i)
        self.blockSignals(False)
        self.viewport().update()
        if self.item(i):
            self.scrollToItem(self.item(i))

    def secili_siralar(self):
        return sorted(self.row(o) for o in self.selectedItems())

    def sirala_sec(self, siralar):
        self.clearSelection()
        for i in siralar:
            self.item(i).setSelected(True)
        self.scrollToItem(self.item(siralar[0]))

    def gorunen_siralar(self):
        n, boy, yan = self.count(), self.gridSize().height(), max(1, self.viewport().width() // self.gridSize().width())
        bas = self.verticalScrollBar().value() // boy
        return range(max(0, bas - 3) * yan, min(n, (bas + self.viewport().height() // boy + 5) * yan))

    def dropEvent(self, e):
        if e.source() is self:
            super().dropEvent(e)
            QTimer.singleShot(0, lambda: self.siralandi.emit([self.item(i).data(KIMLIK) for i in range(self.count())]))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._saat.start()
