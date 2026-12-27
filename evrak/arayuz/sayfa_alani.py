"""Sayfanın gösterildiği alan: yakınlaştırma, kaydırma, alan seçme, büyüteç ve arama vurguları."""
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (QFrame, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene, QGraphicsView,
                               QRubberBand, QWidget)

from . import tema

SAYFA, GENISLIK = "sayfa", "genislik"
PAY, YAN = 24, 20          # sayfanın çevresindeki boşluk


class Buyutec(QWidget):
    def __init__(self, alan):
        super().__init__(alan.viewport())
        self.alan, self.kat, self._orta = alan, 2.5, QPointF()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.resize(260, 260)
        self.hide()

    def izle(self, yer: QPoint):
        self._orta = self.alan.mapToScene(yer)
        self.move(yer - self.rect().center())
        self.show()
        self.raise_()
        self.update()

    def paintEvent(self, _):
        if self.alan.resim is None:
            return
        en = self.width() / max(self.alan.oran * self.kat, 0.05)
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        yol = QPainterPath()
        yol.addEllipse(r)
        p.setClipPath(yol)
        p.fillRect(self.rect(), tema.renk("zemin"))
        p.drawImage(QRectF(self.rect()), self.alan.resim,
                    QRectF(self._orta.x() - en / 2, self._orta.y() - en / 2, en, en))
        p.setClipping(False)
        p.setPen(QPen(QColor(0, 0, 0, 60), 5))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(255, 255, 255, 235), 3))
        p.drawEllipse(r)


class SayfaAlani(QGraphicsView):
    oran_degisti = Signal(float)
    gorunum_degisti = Signal()
    sonraki = Signal()
    onceki = Signal()
    secildi = Signal(QPoint)
    cizildi = Signal(QRectF)            # işaret aracıyla çizilen kutu
    tasindi = Signal(object, QPointF)   # sürüklenen işaret öğesi ve kayma
    uzerinde = Signal(QPointF)          # yazı değiştirme aracı açıkken farenin sayfadaki yeri
    tiklandi = Signal(QPointF, QPoint)  # sayfadaki ve ekrandaki yer

    def __init__(self):
        super().__init__()
        self.setScene(QGraphicsScene(self))
        self._oge = QGraphicsPixmapItem()
        self._oge.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.scene().addItem(self._oge)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setObjectName("sayfa_alani")
        self.viewport().setAutoFillBackground(False)
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.NoAnchor)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)      # zemin saydam
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setMouseTracking(True)
        self.resim = self._tam = None
        self.oran, self.sigdir = 1.0, SAYFA

        self.birim = 1.0            # %100 yakınlıkta kâğıt gerçek boyutuna yakın görünür (dpi / 96)
        self.tekerlek_yakinlastirir = False
        self.arac, self._bosluk = "", False         # '', 'sec', 'duzenle' ya da işaret türü
        self.yazan = None           # o an üzerinde yazılan paragraf
        self.isaretler, self._basildi, self._tasinan = [], None, None
        self._ileti, self._kenar, self._orta_tus, self._sec_bas = "", 0, None, None
        self._lastik = QRubberBand(QRubberBand.Shape.Rectangle, self.viewport())
        self._secim, self._vurgular = None, []
        self.buyutec, self.buyutec_acik = Buyutec(self), False
        self._net = QTimer(self, singleShot=True, interval=120)
        self._net.timeout.connect(self._netlestir)
        for c in (self.verticalScrollBar(), self.horizontalScrollBar()):
            c.valueChanged.connect(self.gorunum_degisti)
        self._imlec()

    # ---------------------------------------------------------------- görüntü
    def goster(self, resim, dpi=96, kaydir="bas", yeri_koru=False):
        """kaydir: 'bas' ya da 'son'. yeri_koru: aynı boyuttaki görüntüde bakılan yer değişmez."""
        eski = self.resim.size() if self.resim is not None else None
        self.resim, self._tam = resim, QPixmap.fromImage(resim)
        self._oge.setPixmap(self._tam)
        self._oge.setScale(1)
        self._ileti = ""
        yuzde, self.birim = self.oran * self.birim, dpi / 96
        self.vurgula([])
        if not (yeri_koru and eski == resim.size()):
            self.secimi_kaldir()
            self.sigdir_uygula(self.sigdir) if self.sigdir else self.oran_ver(yuzde / self.birim)
            c = self.verticalScrollBar()
            c.setValue(c.maximum() if kaydir == "son" else c.minimum())
            c = self.horizontalScrollBar()
            c.setValue((c.minimum() + c.maximum()) // 2)
        self._net.start()
        self._yenile()

    def bosalt(self):
        self.resim = self._tam = None
        self._oge.setPixmap(QPixmap())
        self.isaretleri_ver([])
        self.secimi_kaldir()
        self.vurgula([])
        self.buyutec.hide()
        self._yenile()

    def ileti(self, metin):
        self._ileti = metin
        self._yenile()

    def _yenile(self):
        self.viewport().update()
        self.gorunum_degisti.emit()

    def drawBackground(self, p, _):
        """Sayfanın çevresine ince çizgi"""
        if self.resim is not None:
            p.fillRect(QRectF(self.resim.rect()).adjusted(*(k / self.oran for k in (-1, -1, 1, 1))), tema.renk("kenar"))

    def drawForeground(self, p, _):
        if not self._ileti:
            return
        p.save()
        p.resetTransform()
        f = p.font()
        f.setPixelSize(15)
        p.setFont(f)
        alan = self.viewport().rect().adjusted(40, PAY, -40, -PAY)
        kip = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
        kutu = QRectF(p.boundingRect(alan, kip, self._ileti)).adjusted(-20, -12, 20, 12)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tema.renk("yuzey"))
        p.drawRoundedRect(kutu, 18, 18)
        p.setPen(tema.renk("yazi"))
        p.drawText(alan, kip, self._ileti)
        p.restore()

    def _netlestir(self):
        """Uzaktan bakınca yazılar kırılmasın diye görüntü ekran boyutuna düzgün küçültülür"""
        if self.resim is None:
            return
        gercek = self.oran * self.devicePixelRatioF()
        if gercek >= 0.95:
            if self._oge.pixmap().cacheKey() != self._tam.cacheKey():
                self._oge.setPixmap(self._tam)
                self._oge.setScale(1)
            return
        en, boy = max(1, round(self.resim.width() * gercek)), max(1, round(self.resim.height() * gercek))
        self._oge.setPixmap(QPixmap.fromImage(self.resim.scaled(
            en, boy, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)))
        self._oge.setScale(self.resim.width() / en)

    # ---------------------------------------------------------------- yakınlaştırma
    def oran_ver(self, oran, sabit: QPoint = None):
        """sabit: ekranda yeri değişmeyecek nokta"""
        oran = max(0.03, min(16.0, oran))
        nokta = self.mapToScene(sabit) if sabit is not None else None
        self.oran = oran
        if self.resim is not None:
            self.setSceneRect(QRectF(self.resim.rect()).adjusted(-YAN / oran, -PAY / oran, YAN / oran, PAY / oran))
        self.setTransform(QTransform.fromScale(oran, oran))
        if nokta is not None:
            fark = self.mapFromScene(nokta) - sabit
            for c, d in ((self.horizontalScrollBar(), fark.x()), (self.verticalScrollBar(), fark.y())):
                c.setValue(c.value() + d)
        self._net.start()
        self.oran_degisti.emit(oran * self.birim)
        self._yenile()

    def yakinlastir(self, kat, sabit=None):
        self.sigdir = None
        self.oran_ver(self.oran * kat, sabit or self.viewport().rect().center())

    def sigdir_uygula(self, kip):
        self.sigdir = kip
        if self.resim is None:
            return
        en = max(10, self.width() - 2 * YAN)
        boy = max(10, self.height() - 2 * PAY)
        oran = min(en / self.resim.width(), boy / self.resim.height())
        if kip == GENISLIK:
            oran = en / self.resim.width()
            if self.resim.height() * oran > boy:
                oran = (en - self.verticalScrollBar().sizeHint().width() - 2) / self.resim.width()
        self.oran_ver(oran - 1e-4 if kip == SAYFA else oran)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.sigdir:
            self.sigdir_uygula(self.sigdir)

    # ---------------------------------------------------------------- araçlar
    def arac_ver(self, arac):
        self.arac = arac
        if arac != "sec":
            self.secimi_kaldir()
        self._imlec()

    def secim_araci(self, acik):
        if acik or self.arac == "sec":
            self.arac_ver("sec" if acik else "")

    def isaretleri_ver(self, ogeler):
        self._tasinan = None
        for o in self.isaretler:
            self.scene().removeItem(o)
        self.isaretler = ogeler
        for o in ogeler:
            self.scene().addItem(o)
        self._yenile()

    def _imlec(self):
        el = self._bosluk or not self.arac
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag if el else QGraphicsView.DragMode.NoDrag)
        self.viewport().setCursor(Qt.CursorShape.OpenHandCursor if el else Qt.CursorShape.ArrowCursor
                                  if self.arac == "duzenle" else Qt.CursorShape.CrossCursor)

    def buyutec_ver(self, acik):
        self.buyutec_acik = acik
        yer = self.viewport().mapFromGlobal(self.cursor().pos())
        if acik and self.resim is not None and self.viewport().rect().contains(yer):
            self.buyutec.izle(yer)
        else:
            self.buyutec.hide()

    @property
    def secim(self):
        return self._secim.rect() if self._secim else None

    def secimi_kaldir(self):
        if self._secim:
            self.scene().removeItem(self._secim)
            self._secim = None

    def _kutu(self, r, renk, dolgu, z, bicim=Qt.PenStyle.SolidLine):
        k = QGraphicsRectItem(r)
        kalem = QPen(QColor(renk), 2, bicim)
        kalem.setCosmetic(True)
        k.setPen(kalem)
        d = QColor(renk)
        d.setAlpha(dolgu)
        k.setBrush(d)
        k.setZValue(z)
        self.scene().addItem(k)
        return k

    def sec(self, r: QRectF):
        self.secimi_kaldir()
        self._secim = self._kutu(r, "#2559C7", 36, 10, Qt.PenStyle.DashLine)

    def vurgula(self, kutular, gecerli=()):
        """kutular: aramada bulunan bütün yerler; gecerli: şu an gezilen eşleşme"""
        for k in self._vurgular:
            self.scene().removeItem(k)
        self._vurgular = []
        for k in kutular:
            r = QRectF(QPointF(*k[:2]), QPointF(*k[2:]))
            pay = r.height() * 0.1           # alt alta satırların vurguları birbirine değmesin
            k = self._kutu(r.adjusted(-pay, pay, pay, -pay), "#FF7A00" if k in gecerli else "#FFD400", 95, 5)
            k.setPen(Qt.PenStyle.NoPen)
            self._vurgular.append(k)
        if gecerli:
            k = gecerli[0]
            self.ensureVisible(QRectF(QPointF(*k[:2]), QPointF(*k[2:])), 80, 110)
        self._yenile()

    # ---------------------------------------------------------------- fare ve klavye
    def event(self, e):
        if e.type() == QEvent.Type.NativeGesture and e.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
            self.yakinlastir(1 + e.value(), e.position().toPoint())      # izleme dörtgeninde iki parmak
            return True
        if e.type() == QEvent.Type.ShortcutOverride and self.yazan is not None and self._yazana_ver(e):
            return True
        return super().event(e)

    def viewportEvent(self, e):
        if e.type() == QEvent.Type.NativeGesture:
            return self.event(e)
        return super().viewportEvent(e)

    def wheelEvent(self, e):
        tus, dy = e.modifiers(), e.angleDelta().y()
        if self.buyutec_acik and tus & Qt.KeyboardModifier.ShiftModifier:
            self.buyutec.kat = max(1.2, min(8.0, self.buyutec.kat * 1.0015 ** (dy or e.angleDelta().x())))
            self.buyutec.update()
            return
        if tus & Qt.KeyboardModifier.ControlModifier or (self.tekerlek_yakinlastirir and not tus):
            if dy:
                self.yakinlastir(1.0015 ** dy, e.position().toPoint())
            return
        # Sayfanın sonunda kaydırmayı sürdürmek sonraki sayfaya geçirir
        c = self.verticalScrollBar()
        dipte, tepede = c.value() >= c.maximum(), c.value() <= c.minimum()
        if dy and ((dy < 0 and dipte) or (dy > 0 and tepede)):
            self._kenar = dy + (self._kenar if self._kenar * dy > 0 else 0)
            if abs(self._kenar) >= (120 if c.minimum() == c.maximum() else 240):
                self._kenar = 0
                (self.sonraki if dy < 0 else self.onceki).emit()
            return
        self._kenar = 0
        super().wheelEvent(e)

    def _yazana_ver(self, e):
        """Pencere öndeki pencere değilken sahne odağı tutmaz; tuşlar yine de yazılan paragrafa gider, kısayollara düşmez"""
        if self.yazan.hasFocus():
            return False
        self.scene().sendEvent(self.yazan, e)
        return True

    def keyPressEvent(self, e):
        if self.yazan is not None:
            if not self._yazana_ver(e):
                QGraphicsView.keyPressEvent(self, e)
            return
        if e.key() == Qt.Key.Key_Space:
            if not e.isAutoRepeat():
                self._bosluk = True
                self._imlec()
            return
        super().keyPressEvent(e)

    def _boslugu_birak(self):
        self._bosluk = False
        self._imlec()

    def keyReleaseEvent(self, e):
        if self.yazan is not None:
            QGraphicsView.keyReleaseEvent(self, e)
            return
        if e.key() == Qt.Key.Key_Space:
            if not e.isAutoRepeat():
                self._boslugu_birak()
            return
        super().keyReleaseEvent(e)

    def focusOutEvent(self, e):
        self._boslugu_birak()
        super().focusOutEvent(e)

    def mousePressEvent(self, e):
        yer = e.position().toPoint()
        self._basildi = yer if e.button() == Qt.MouseButton.LeftButton else None
        if e.button() == Qt.MouseButton.MiddleButton:
            self._orta_tus = yer
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
        elif self.arac == "duzenle" and not self._bosluk:
            if self.yazan is not None and self.yazan.sceneBoundingRect().contains(self.mapToScene(yer)):
                self._basildi = None
                super().mousePressEvent(e)
        elif (e.button() == Qt.MouseButton.LeftButton and self.arac and not self._bosluk
              and self.resim is not None):
            nokta = self.mapToScene(yer)
            oge = next((o for o in reversed(self.isaretler) if o.r.contains(nokta)), None)
            if self.arac in ("not", "yazi") and oge is not None and oge.isaret.tur in ("not", "yazi"):
                self._tasinan = oge, nokta
                return
            self._sec_bas = yer
            self._lastik.setGeometry(QRect(yer, QSize()))
            self._lastik.show()
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        yer = e.position().toPoint()
        if self.buyutec_acik and self.resim is not None:
            self.buyutec.izle(yer)
        if self._orta_tus is not None:
            fark, self._orta_tus = yer - self._orta_tus, yer
            for c, d in ((self.horizontalScrollBar(), fark.x()), (self.verticalScrollBar(), fark.y())):
                c.setValue(c.value() - d)
        elif self._tasinan is not None:
            self._tasinan[0].setPos(self.mapToScene(yer) - self._tasinan[1])
        elif self._sec_bas is not None:
            self._lastik.setGeometry(QRect(self._sec_bas, yer).normalized())
        elif self.arac == "duzenle" and self.yazan is None and not self._bosluk:
            self.uzerinde.emit(self.mapToScene(yer))
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.MiddleButton and self._orta_tus is not None:
            self._orta_tus = None
            self._imlec()
        elif self._tasinan is not None and e.button() == Qt.MouseButton.LeftButton:
            (oge, bas), self._tasinan, yer = self._tasinan, None, e.position().toPoint()
            oge.setPos(0, 0)
            if self._basildi is not None and (yer - self._basildi).manhattanLength() >= 5:
                self.tasindi.emit(oge, self.mapToScene(yer) - bas)
            else:
                self._tikla(e)
        elif self._sec_bas is not None and e.button() == Qt.MouseButton.LeftButton:
            k = QRect(self._sec_bas, e.position().toPoint()).normalized()
            self._sec_bas = None
            self._lastik.hide()
            r = self.mapToScene(k).boundingRect().intersected(QRectF(self.resim.rect()))
            if min(k.width(), k.height()) > 4 and min(r.width(), r.height()) >= 2:
                if self.arac == "sec":
                    self.sec(QRectF(r.toAlignedRect()))
                    self.secildi.emit(e.globalPosition().toPoint())
                else:
                    self.cizildi.emit(r)
            else:
                self.secimi_kaldir()
                self._tikla(e)
        else:
            super().mouseReleaseEvent(e)
            if self.arac != "duzenle" or self._bosluk:
                self._imlec()
            self._tikla(e)

    def _tikla(self, e):
        yer, basildi, self._basildi = e.position().toPoint(), self._basildi, None
        if basildi is not None and (yer - basildi).manhattanLength() < 5 and self.resim is not None:
            self.tiklandi.emit(self.mapToScene(yer), e.globalPosition().toPoint())

    def leaveEvent(self, e):
        self.buyutec.hide()
        super().leaveEvent(e)
