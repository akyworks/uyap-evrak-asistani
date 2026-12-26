"""Cam görünümü: yumuşak renkli zemin, içeriğin üzerinde yüzen cam kapsüller, kayan seçici, simge düğmeleri."""
from PySide6.QtCore import QByteArray, QEasingCurve, QPointF, QRect, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QPushButton, QScrollArea, QSizePolicy,
                               QStackedWidget, QWidget)

from . import tema

# (yatay, dikey, yarıçap) pencere oranı; renk
_ISIKLAR = {False: ((0.95, 0.0, 0.72, "#AFC6DF"), (0.0, 1.0, 0.68, "#BAD0C4"), (0.66, 1.08, 0.58, "#E3C5B9")),
            True: ((0.92, 0.02, 0.75, "#17375F"), (0.02, 0.98, 0.70, "#0E3A3F"), (0.60, 1.05, 0.55, "#23234A"))}


def zemin(boyut: QSize, oran: float) -> QPixmap:
    """Camın arkasında kırılacak bir şey olsun diye çok hafif renk geçişli zemin"""
    r = QPixmap(boyut * oran)
    r.setDevicePixelRatio(oran)
    r.fill(tema.renk("zemin"))
    p = QPainter(r)
    w, h = boyut.width(), boyut.height()
    for x, y, cap, ad in _ISIKLAR[tema.koyu_mu()]:
        g = QRadialGradient(QPointF(w * x, h * y), max(w, h) * cap)
        ic, dis = QColor(ad), QColor(ad)
        dis.setAlpha(0)
        g.setColorAt(0, ic)
        g.setColorAt(1, dis)
        p.fillRect(QRectF(0, 0, w, h), g)
    p.end()
    return r


class Golgeli(QWidget):
    """İçindeki kartların altına yumuşak gölge çizer; gündüz görünümünde kartlar zeminden ayrılsın"""

    def paintEvent(self, _):
        if tema.koyu_mu():
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(0, 0, 0, 4))
        for k in self.findChildren(QFrame, "kart", Qt.FindChildOption.FindDirectChildrenOnly):
            r = QRectF(k.geometry())
            # Kart yarı saydam; gölge içinden görünmesin diye yalnızca dışına çizilir
            dis, ic = QPainterPath(), QPainterPath()
            dis.addRect(QRectF(self.rect()))
            ic.addRoundedRect(r, 20, 20)
            p.setClipPath(dis.subtracted(ic))
            for i in range(1, 11):
                p.drawRoundedRect(r.adjusted(-i + 2, -i + 6, i - 2, i + 2), 20 + i, 20 + i)


def _yuvarlak(r: QRectF) -> QPainterPath:
    yol = QPainterPath()
    cap = min(r.height() / 2, 26)
    yol.addRoundedRect(r, cap, cap)
    return yol


def cam_kenari(p: QPainter, r: QRectF, cap: float) -> None:
    """Işığın camın üst ve alt kenarında parlaması"""
    koyu = tema.koyu_mu()
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    for yer, guc in ((0, 0.95), (0.35, 0.25), (0.65, 0.2), (1, 0.7)):
        g.setColorAt(yer, QColor(255, 255, 255, int(255 * guc * (0.35 if koyu else 1))))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(g, 1.2))
    p.drawRoundedRect(r.adjusted(0.6, 0.6, -0.6, -0.6), cap, cap)


class Kapsul(QWidget):
    """İçeriğin üzerinde yüzen cam. Arkasındakini bulanıklaştırır, kenarlarında büker."""
    GOLGE = 14

    def __init__(self, sahne):
        super().__init__(sahne)
        self.sahne = sahne
        self._arka = QImage()
        self.ic = QHBoxLayout(self)
        g = self.GOLGE
        self.ic.setContentsMargins(g + 5, g + 5, g + 5, g + 5)
        self.ic.setSpacing(8)

    def tazele(self):
        if not self.isVisible() or self.width() < 8:
            return
        yari = QImage(self.size() / 2, QImage.Format.Format_ARGB32_Premultiplied)
        yari.fill(tema.renk("zemin"))
        p = QPainter(yari)
        p.scale(0.5, 0.5)
        self.sahne.icerigi_ciz(p, self.geometry())
        p.end()
        kip = (Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self._arka = yari.scaled(max(1, self.width() // 10), max(1, self.height() // 10), *kip).scaled(yari.size(), *kip)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        g = self.GOLGE
        r = QRectF(self.rect()).adjusted(g, g, -g, -g)
        govde = _yuvarlak(r)
        # Yumuşak gölge, yalnızca camın dışında
        p.save()
        dis = QPainterPath()
        dis.addRect(QRectF(self.rect()))
        p.setClipPath(dis.subtracted(govde))
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(1, g, 2):
            p.setBrush(QColor(0, 10, 30, 9) if tema.koyu_mu() else QColor(0, 0, 0, 4))
            p.drawPath(_yuvarlak(r.adjusted(-i, -i + 3, i, i + 1 if i < g - 1 else i)))
        p.restore()
        p.setClipPath(govde)
        if not self._arka.isNull():
            tam = QRectF(self.rect())
            p.drawImage(tam, self._arka)
            # Kenardaki kırılma: aynı görüntü kenar halkasında büyütülmüş çizilir
            p.save()
            p.setClipPath(govde.subtracted(_yuvarlak(r.adjusted(7, 7, -7, -7))), Qt.ClipOperation.IntersectClip)
            b = 0.09
            p.drawImage(tam.adjusted(-tam.width() * b, -tam.height() * b * 3, tam.width() * b, tam.height() * b * 3),
                        self._arka)
            p.restore()
        p.fillPath(govde, tema.renk("cam"))
        p.setClipping(False)
        cam_kenari(p, r, min(r.height() / 2, 26))


class _Perde(QWidget):
    """Kayan içeriği kapsüllerin arkasında zemine doğru eritir."""

    def __init__(self, sahne, ustte):
        super().__init__(sahne)
        self.sahne, self.ustte = sahne, ustte
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _):
        oran = self.devicePixelRatioF()
        r = QPixmap(self.size() * oran)
        r.setDevicePixelRatio(oran)
        r.fill(Qt.GlobalColor.transparent)
        p = QPainter(r)
        self.sahne.zemini_ciz(p, self.geometry())
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        g = QLinearGradient(0, 0 if self.ustte else self.height(), 0, self.height() if self.ustte else 0)
        for yer, alfa in ((0, 255), (0.6, 235), (1, 0)):
            g.setColorAt(yer, QColor(0, 0, 0, alfa))
        p.fillRect(self.rect(), g)
        p.end()
        QPainter(self).drawPixmap(0, 0, r)


class Sahne(QWidget):
    """Sekmelerin içeriği; üstte sekme kapsülü, altta durum kapsülü yüzer."""
    UST, ALT = 74, 84        # kayan içeriğin kapsüllere bıraktığı pay

    def __init__(self, pencere):
        super().__init__()
        self.pencere = pencere
        self.yigin = QStackedWidget(self)
        self.perdeler = _Perde(self, True), _Perde(self, False)
        self.ust = Kapsul(self)
        self.alt = Kapsul(self)
        self.sag = Kapsul(self)
        self._saat = QTimer(self, singleShot=True, interval=0)
        self._saat.timeout.connect(lambda: [k.tazele() for k in (self.ust, self.sag, self.alt)])
        self.yigin.currentChanged.connect(self.tazele)

    def sayfa_ekle(self, w):
        self.yigin.addWidget(w)
        self._alan(w).verticalScrollBar().valueChanged.connect(self.tazele)

    @staticmethod
    def _alan(w):
        return w if isinstance(w, QScrollArea) else w.findChild(QScrollArea)

    def tazele(self, *_):
        self._saat.start()

    def zemini_ciz(self, p, alan: QRect):
        kaynak = QRect(self.mapTo(self.pencere, alan.topLeft()), alan.size())
        z = self.pencere.zemin_resmi()
        p.drawPixmap(QRectF(0, 0, alan.width(), alan.height()), z,
                     QRectF(QPointF(kaynak.topLeft()) * z.devicePixelRatio(), kaynak.size() * z.devicePixelRatio()))

    def icerigi_ciz(self, p, alan: QRect):
        self.zemini_ciz(p, alan)
        govde = self._alan(self.yigin.currentWidget()).widget()
        konum = govde.mapTo(self, govde.rect().topLeft())
        kesit = alan.translated(-konum).intersected(govde.rect())
        if not kesit.isEmpty():
            govde.render(p, kesit.topLeft() + konum - alan.topLeft(), kesit, QWidget.RenderFlag.DrawChildren)

    def yerlestir(self):
        w, h, g = self.width(), self.height(), Kapsul.GOLGE
        self.yigin.setGeometry(self.rect())
        self.perdeler[0].setGeometry(0, 0, w, self.UST - 4)
        self.perdeler[1].setGeometry(0, h - 40, w, 40)
        self.sag.adjustSize()
        self.sag.move(w - self.sag.width() - 20 + g, 0)
        self.ust.adjustSize()
        # Yazı tipi genişse pencere, iki kapsül yan yana sığacak kadar geniş kalır
        gerekli = self.ust.width() + self.sag.width() - 4 * g + 48
        if gerekli != self.minimumWidth():
            self.setMinimumWidth(gerekli)
            self.pencere.en_kucuk_boyut()
        x = min((w - self.ust.width()) // 2, self.sag.x() - self.ust.width() + 2 * g - 8)
        self.ust.move(max(20 - g, x), 0)
        self.alt.adjustSize()
        self.alt.resize(min(self.alt.width(), w - 12), self.alt.height())
        self.alt.move((w - self.alt.width()) // 2, h - self.alt.height() - 4)
        self.tazele()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.yerlestir()


class Secici(QWidget):
    """Yan yana seçenekler; seçilenin altındaki cam yumuşakça kayar."""
    degisti = Signal(int)

    def __init__(self, adlar, ray=True):
        super().__init__()
        self.ray = ray
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        d = QHBoxLayout(self)
        k = 3 if ray else 0
        d.setContentsMargins(k, k, k, k)
        d.setSpacing(2)
        self.grup = QButtonGroup(self)
        for i, ad in enumerate(adlar):
            b = QPushButton(ad)
            b.setObjectName("secenek")
            b.setCheckable(True)
            b.setAutoDefault(False)
            d.addWidget(b)
            self.grup.addButton(b, i)
        self.grup.button(0).setChecked(True)
        self._yer = QRectF()
        self._hareket = QVariantAnimation(self, duration=220)
        self._hareket.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._hareket.valueChanged.connect(self._kay)
        self.grup.idToggled.connect(self._secildi)

    def sira(self):
        return self.grup.checkedId()

    def sec(self, i):
        self.grup.button(i).setChecked(True)

    def _secildi(self, i, acik):
        if not acik:
            return
        hedef = QRectF(self.grup.button(i).geometry())
        self._hareket.stop()
        if self.isVisible() and not self._yer.isEmpty():
            self._hareket.setStartValue(self._yer)
            self._hareket.setEndValue(hedef)
            self._hareket.start()
        else:
            self._kay(hedef)
        self.degisti.emit(i)

    def _kay(self, r):
        self._yer = QRectF(r)
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.layout().activate()
        self._hareket.stop()
        self._kay(self.grup.checkedButton().geometry())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        if self.ray:
            p.setBrush(tema.renk("yuzey2"))
            p.drawRoundedRect(self.rect(), self.height() / 2, self.height() / 2)
        r = self._yer
        p.setBrush(tema.renk("mercek"))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        cam_kenari(p, r, r.height() / 2)


_SVG = {
    "ekle": '<path d="M12 5v14M5 12h14"/>',
    "yukari": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "asagi": '<path d="M12 5v14M6 13l6 6 6-6"/>',
    "kaldir": '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l.8 12.5h9.4L17.5 7M10.2 11v5M13.8 11v5"/>',
    "ayar": '<path d="M4 7.5h9M18.5 7.5H20M4 16.5h1.5M11 16.5h9"/><circle cx="15.7" cy="7.5" r="2.7"/>'
            '<circle cx="8.3" cy="16.5" r="2.7"/>',
}


def simge_ciz(p, ad, r: QRectF, renk: QColor):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{renk.name()}" '
           f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{_SVG[ad]}</svg>')
    QSvgRenderer(QByteArray(svg.encode())).render(p, r)


class SimgeDugme(QAbstractButton):
    """Yalnızca simge gösteren yuvarlak düğme; adı ipucunda ve ekran okuyucuda görünür."""

    def __init__(self, simge, ad, islev):
        super().__init__()
        self.simge = simge
        self.setToolTip(ad)
        self.setAccessibleName(ad)
        self.setFixedSize(34, 34)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(lambda _=False: islev())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.isEnabled() and (self.underMouse() or self.isDown()):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tema.renk("cizgi" if self.isDown() else "yuzey2"))
            p.drawEllipse(self.rect())
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(tema.renk("vurgu"), 1.4))
            p.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        simge_ciz(p, self.simge, QRectF(8, 8, 18, 18), tema.renk("yazi" if self.isEnabled() else "pasif"))
