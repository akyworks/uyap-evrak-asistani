"""İçeriğin üzerinde yüzen kutular, kayan seçici, simge düğmeleri."""
import math

from PySide6.QtCore import QByteArray, QEvent, QPointF, QRect, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QHBoxLayout, QPushButton, QSizePolicy,
                               QStackedWidget, QWidget)

from . import tema
from .hareket import azalt, yay, yay_hizi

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
    """İçeriğin üzerinde yüzen kutu"""
    GOLGE = 14

    def __init__(self, sahne):
        super().__init__(sahne)
        self.ic = QHBoxLayout(self)
        g = self.GOLGE
        self.ic.setContentsMargins(g + 5, g + 5, g + 5, g + 5)
        self.ic.setSpacing(8)
        self.yazi = None            # sığmayınca alt satıra geçecek yazı

    def sigdir(self, en):
        if self.yazi:
            self.yazi.setWordWrap(False)
        self.adjustSize()
        if self.width() > en:
            if self.yazi:
                self.yazi.setWordWrap(True)
            self.ic.activate()
            self.resize(en, max(self.ic.minimumSize().height(), self.ic.totalHeightForWidth(en)))

    def tasi(self, sahne):
        """Kutuyu başka bir görünümün üzerine geçirir; görünürlüğü korunur."""
        gizli = self.isHidden()
        self.setParent(sahne)
        self.setHidden(gizli)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        g = self.GOLGE
        p.setBrush(tema.renk("yuzey"))
        p.setPen(QPen(tema.renk("kenar"), 1))
        r = QRectF(self.rect()).adjusted(g, g, -g, -g)
        cap = min(r.height() / 2, 12)
        p.drawRoundedRect(r, cap, cap)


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
    """Evrakın yerinde açılan sayfalar; sağ üstte Kapat, altta durum kutusu yüzer."""
    UST, ALT = 74, 84        # kayan içeriğin kapsüllere bıraktığı pay

    def __init__(self, pencere):
        super().__init__()
        self.pencere = pencere
        self.yigin = QStackedWidget(self)
        self.perdeler = _Perde(self, True), _Perde(self, False)
        self.alt = Kapsul(self)
        self.sag = Kapsul(self)

    def zemini_ciz(self, p, alan: QRect):
        kaynak = QRect(self.mapTo(self.pencere, alan.topLeft()), alan.size())
        z = self.pencere.zemin_resmi()
        p.drawPixmap(QRectF(0, 0, alan.width(), alan.height()), z,
                     QRectF(QPointF(kaynak.topLeft()) * z.devicePixelRatio(), kaynak.size() * z.devicePixelRatio()))

    def yerlestir(self):
        w, h, g = self.width(), self.height(), Kapsul.GOLGE
        self.yigin.setGeometry(self.rect())
        self.perdeler[0].setGeometry(0, 0, w, self.UST - 4)
        # Durum kutusu görünürken altındaki kart erir
        perde = self.ALT - 4 if self.alt.parent() is self and not self.alt.isHidden() else 40
        self.perdeler[1].setGeometry(0, h - perde, w, perde)
        self.sag.adjustSize()
        self.sag.move(w - self.sag.width() - 20 + g, 0)
        if self.alt.parent() is self:         # sayfa görünümü açıkken durum kutusu oradadır
            self.alt.sigdir(w - 12)
            self.alt.move((w - self.alt.width()) // 2, h - self.alt.height() - 4)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.yerlestir()


class Secici(QWidget):
    """Yan yana seçenekler. Seçilenin camı mercek gibi kayar: geçtiği yazıyı büyütür, kenarında büker, yaylanarak oturur."""
    ASMA = 4        # hedefi en çok bu kadar piksel aşar
    degisti = Signal(int)

    def __init__(self, adlar):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        d = QHBoxLayout(self)
        d.setContentsMargins(3, 3, 3, 3)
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
        self._bas = self._son = QRectF()
        self._guc = 0.0             # merceğin gücü; dururken 0, hızlıyken 1
        self._hareket = QVariantAnimation(self, duration=460)
        self._hareket.setStartValue(0.0)
        self._hareket.setEndValue(1.0)
        self._hareket.valueChanged.connect(self._ilerle)
        for b in self.grup.buttons():
            b.installEventFilter(self)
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
        if self.isVisible() and not self._yer.isEmpty() and not azalt():
            self._bas, self._son = QRectF(self._yer), hedef
            self._hareket.start()
        else:
            self._kay(hedef)
        self.degisti.emit(i)

    def eventFilter(self, _, e):
        if e.type() in (QEvent.Type.HoverEnter, QEvent.Type.HoverLeave, QEvent.Type.Enter, QEvent.Type.Leave):
            self.update()           # yazıları bu bileşen çiziyor
        return False

    def _ilerle(self, t):
        o, a, b = yay(t), self._bas, self._son
        yol = b.x() - a.x()
        x = a.x() + yol * min(o, 1.0)
        if o > 1:
            x += self.ASMA * math.tanh((o - 1) * yol / self.ASMA)
        guc = yay_hizi(t) * min(1.0, abs(yol) / 60)
        en = a.width() + (b.width() - a.width()) * min(o, 1.0)
        self._kay(QRectF(x, b.y(), en, b.height()).adjusted(-6 * guc, 1.5 * guc, 6 * guc, -1.5 * guc)
                  .intersected(QRectF(self.rect())), guc)           # uçta duvara yaslanır, kesilmez

    def _kay(self, r, guc=0.0):
        self._yer, self._guc = QRectF(r), guc
        self.update()

    def _yazilar(self, p, mercekte):
        for b in self.grup.buttons():
            one = mercekte or b.isChecked() and self._guc == 0 or b.underMouse()
            p.setPen(tema.renk("pasif" if not b.isEnabled() else "yazi" if one else "soluk"))
            p.setFont(b.font())
            p.drawText(b.geometry(), Qt.AlignmentFlag.AlignCenter, b.text())

    def _mercek(self, p, r):
        """Camın altındaki yazıyı ortada büyütür, kenarda büker"""
        oran = self.devicePixelRatioF()
        pay = 24                    # kenardaki sütunlar camın dışından da görüntü alır
        ic = QPixmap(QSize(round(r.width()) + 2 * pay, self.height()) * oran)
        ic.setDevicePixelRatio(oran)
        ic.fill(Qt.GlobalColor.transparent)
        q = QPainter(ic)
        q.translate(pay - r.x(), 0)
        self._yazilar(q, True)
        q.end()
        yol = QPainterPath()
        yol.addRoundedRect(r, 7, 7)
        p.save()
        p.setClipPath(yol, Qt.ClipOperation.IntersectClip)
        yari, orta, buyutme = r.width() / 2, self.height() / 2, 1 + 0.16 * self._guc
        adim = 2
        for i in range(0, math.ceil(r.width()), adim):
            def kaynak(u):
                t = u / yari - 1
                return pay + yari + yari * t * (1 + 0.55 * self._guc * t ** 6) / buyutme
            x0, x1 = kaynak(i), kaynak(min(i + adim, r.width()))
            boy = self.height() * buyutme
            p.drawPixmap(QRectF(r.x() + i, orta - boy / 2, adim + 0.3, boy), ic,
                         QRectF(x0 * oran, 0, (x1 - x0) * oran, self.height() * oran))
        p.restore()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.layout().activate()
        self._hareket.stop()
        self._kay(self.grup.checkedButton().geometry())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tema.renk("yuzey2"))
        p.drawRoundedRect(self.rect(), 10, 10)
        r = self._yer
        yol, dis = QPainterPath(), QPainterPath()
        yol.addRoundedRect(r, 7, 7)
        dis.addRect(QRectF(self.rect()))
        p.fillPath(yol, tema.renk("mercek"))
        if self._guc < 0.01:
            self._yazilar(p, False)
        else:
            p.save()
            p.setClipPath(dis.subtracted(yol))
            self._yazilar(p, False)
            p.restore()
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            self._mercek(p, r)
        cam_kenari(p, r, 7)


_SAYFA = '<path d="M6 3.5h8l4 4v13H6zM14 3.5v4h4"/>'
_SVG = {
    "ekle": '<path d="M12 5v14M5 12h14"/>',
    "yukari": '<path d="M12 19V5M6 11l6-6 6 6"/>',
    "asagi": '<path d="M12 5v14M6 13l6 6 6-6"/>',
    "kaldir": '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l.8 12.5h9.4L17.5 7M10.2 11v5M13.8 11v5"/>',
    "ayar": '<path d="M4 7.5h9M18.5 7.5H20M4 16.5h1.5M11 16.5h9"/><circle cx="15.7" cy="7.5" r="2.7"/>'
            '<circle cx="8.3" cy="16.5" r="2.7"/>',
    "sol": '<path d="M14.5 5.5L8 12l6.5 6.5"/>',
    "sag": '<path d="M9.5 5.5L16 12l-6.5 6.5"/>',
    "eksi": '<path d="M5 12h14"/>',
    "carpi": '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>',
    "sola": '<path d="M10.5 10h9v10.5h-9zM14 4h-3.5a5 5 0 0 0-5 5v3.5M2.7 9.8l2.8 2.9 2.8-2.9"/>',      # sayfa ve döndüğü yön
    "saga": '<path d="M4.5 10h9v10.5h-9zM10 4h3.5a5 5 0 0 1 5 5v3.5M15.7 9.8l2.8 2.9 2.8-2.9"/>',
    "geri_al": '<path d="M8.5 5L4.5 9l4 4"/><path d="M4.5 9H14a5 5 0 0 1 0 10H9"/>',
    "buyutec": '<circle cx="10.5" cy="10.5" r="6.3"/><path d="M15.3 15.3L20 20M8 10.5h5M10.5 8v5"/>',
    "ara": '<circle cx="10.5" cy="10.5" r="6.3"/><path d="M15.3 15.3L20 20"/>',
    "sec": '<path d="M4.5 8.5v-4h4M15.5 4.5h4v4M19.5 15.5v4h-4M8.5 19.5h-4v-4M11 4.5h2M11 19.5h2M4.5 11v2M19.5 11v2"/>',
    "sigdir": '<path d="M4.5 8.5v-4h4M15.5 4.5h4v4M19.5 15.5v4h-4M8.5 19.5h-4v-4M9.3 8.5h5.4v7H9.3z"/>',
    "menu": '<path d="M4.5 5h15v14h-15zM9.8 5v14"/>',
    "kirp": '<path d="M7 3v14h14M3 7h14v14"/>',
    "kaydet": '<path d="M5 5h11l3 3v11H5zM8.5 5v4.5h6V5M8 19v-5.5h8V19"/>',
    "yazdir": '<path d="M7.5 9V4h9v5M7.5 16.5h-3V9h15v7.5h-3M7.5 14h9v6h-9z"/>',
    "ok_yukari": '<path d="M6 14.5L12 8.5l6 6"/>',
    "ok_asagi": '<path d="M6 9.5l6 6 6-6"/>',
    "isaretci": '<path d="M5.5 4.5l13.5 5.4-5.7 2.1-2.1 5.7z"/>',
    "fosforlu": '<path d="M8.5 13.5L16 5l3.5 3.2-7.7 8.2-4.3.8zM4.5 20.5h15"/>',
    "not": '<path d="M4.5 5h15v11.5h-8L7.5 20v-3.5h-3zM8 9h8M8 12.3h5"/>',
    "yazi": '<path d="M5.5 7.5V5h13v2.5M12 5v14M9.5 19h5"/>',
    "liste": '<path d="M9 6.5h11M9 12h11M9 17.5h11M4.5 6.5h.01M4.5 12h.01M4.5 17.5h.01"/>',
    "metin_duzenle": '<path d="M4 7V5h11v2M9.5 5v13M7 18h5M17 9.5h3.5M17 18.5h3.5M18.75 9.5v9"/>',
    "kalin": '<path d="M7.5 4.8h5.3a3.5 3.5 0 0 1 0 7H7.5zM7.5 11.8h6.2a3.7 3.7 0 0 1 0 7.4H7.5z" stroke-width="2.4"/>',
    "egik": '<path d="M10.5 5h7M6.5 19h7M14 5l-4 14"/>',
    "alti": '<path d="M7 4.5v7a5 5 0 0 0 10 0v-7M5.5 20h13"/>',
    "damla": '<path d="M6.5 16L12 4l5.5 12M8.4 12h7.2"/><path d="M5 20.2h14" stroke-width="3"/>',
    "hiza_sol": '<path d="M4.5 6h15M4.5 10h9M4.5 14h15M4.5 18h9"/>',
    "hiza_orta": '<path d="M4.5 6h15M7.5 10h9M4.5 14h15M7.5 18h9"/>',
    "hiza_sag": '<path d="M4.5 6h15M10.5 10h9M4.5 14h15M10.5 18h9"/>',
    "kalem": '<path d="M4.5 19.5l1-4.2L15.8 5a1.9 1.9 0 0 1 2.7 0l.5.5a1.9 1.9 0 0 1 0 2.7L8.7 18.5zM13.8 7l3.2 3.2"/>',
    "iyilestir": '<circle cx="12" cy="12" r="7.8"/><path d="M12 4.2v15.6M12 8h6.6M12 12h7.8M12 16h6.6"/>',
    "yardim": '<circle cx="12" cy="12" r="7.8"/><path d="M9.8 9.9a2.3 2.3 0 1 1 3.3 2.1c-.8.4-1.1.8-1.1 1.6M12 16.2h.01"/>',
    "diger": '<path d="M5.5 12h.01M12 12h.01M18.5 12h.01" stroke-width="3"/>',
    # Rehberin bölüm başlıkları
    "donustur": '<path d="M5 9h14l-3.5-3.5M19 15H5l3.5 3.5"/>',
    "arac": '<path d="M4 8.5h16v11H4zM9 8.5v-3h6v3M4 13.5h16M12 12v3"/>',
    # Sekmelerdeki işlemler
    "goruntule": '<path d="M3 12s3.3-6 9-6 9 6 9 6-3.3 6-9 6-9-6-9-6z"/><circle cx="12" cy="12" r="2.6"/>',
    "bos_sayfa": _SAYFA + '<path d="M9.8 12.2l4.4 4.4M14.2 12.2l-4.4 4.4"/>',
    "aralik": '<circle cx="6.5" cy="6.8" r="2.4"/><circle cx="6.5" cy="17.2" r="2.4"/><path d="M8.6 8.1L20 16.5M8.6 15.9L20 7.5"/>',
    "ayni": '<path d="M4.5 4.5h10v12h-10zM9.5 19.5h10v-12M7.5 8.5h4M7.5 12h4"/>',
    "takvim": '<path d="M4.5 6h15v13.5h-15zM4.5 10.2h15M8.5 3.8V7M15.5 3.8V7M8.3 14h.01M12 14h.01M15.7 14h.01M8.3 16.8h.01M12 16.8h.01"/>',
    "dava": '<path d="M3.5 18.5v-12h6l2 2.5h9v9.5zM3.5 12h17"/>',
    "tek_tek": '<path d="M4 4.5h6.2v6.2H4zM13.8 4.5H20v6.2h-6.2zM4 13.3h6.2v6.2H4zM13.8 13.3H20v6.2h-6.2z"/>',
    "birlestir": '<path d="M12 3.5L3.8 8 12 12.5 20.2 8zM3.8 12L12 16.5l8.2-4.5M3.8 16L12 20.5l8.2-4.5"/>',
    "sikistir": '<path d="M12 3v6M9 6.5L12 9.5l3-3M12 21v-6M9 17.5l3-3 3 3M4.5 12h15"/>',
    "bol": '<path d="M12 9V3M9 5.5L12 2.5l3 3M12 15v6M9 18.5l3 3 3-3M4.5 12h2M9.5 12h1.5M13.5 12H15M17.5 12h2"/>',
    "evrak": _SAYFA + '<path d="M9 12.2h6M9 15.8h6"/>',
    "belge_p": _SAYFA + '<path d="M10.2 17.5v-5.6h2.2a1.7 1.7 0 0 1 0 3.4h-2.2"/>',
    "numara": _SAYFA + '<path d="M10.6 12.4l1.6-1v5.4"/>',
    "kapak": _SAYFA + '<path d="M8.8 11.4h6.4v4.2H8.8z"/>',
    "belge_u": _SAYFA + '<path d="M9.8 11.9v3.4a2.2 2.2 0 0 0 4.4 0v-3.4"/>',
    "belge_w": _SAYFA + '<path d="M8.8 12l1.5 5.3 1.7-4.3 1.7 4.3 1.5-5.3"/>',
    "metin": '<path d="M4.5 6h15M4.5 10h15M4.5 14h15M4.5 18h8.5"/>',
    "imza": '<path d="M3.5 15.5c2.6-1.2 5.8-5.4 5.8-8.5 0-1.8-2.1-1.8-2.4.4-.5 3.4.4 8 2.3 8 1.6 0 1.9-3 3.2-3s.9 2.6 2.3 2.6 1.6-1.6 3-1.6"/>'
            '<path d="M4 19.8h16"/>',
    "kase": '<path d="M9.8 13.2c0-2.2-1.3-3.2-1.3-5.4a3.5 3.5 0 0 1 7 0c0 2.2-1.3 3.2-1.3 5.4M5 13.2h14v3.6H5zM6 20h12"/>',
    "filigran": '<path d="M12 3.5s6.2 6.4 6.2 10.8a6.2 6.2 0 0 1-12.4 0C5.8 9.9 12 3.5 12 3.5zM9 14.6a3 3 0 0 0 3 3"/>',
    "karart": '<path d="M4.5 5.5h15M4.5 18.5h9"/><path d="M5.5 12h13" stroke-width="4.6"/>',
    "temizle": '<path d="M12 3.5l7 2.6v5.2c0 4.4-2.9 7.6-7 9.2-4.1-1.6-7-4.8-7-9.2V6.1zM9 12l2.2 2.2L15.2 10"/>',
    "kilit": '<path d="M5.5 10.5h13v9.5h-13zM8.2 10.5V7.8a3.8 3.8 0 0 1 7.6 0v2.7M12 14.2v2"/>',
    "kilit_acik": '<path d="M5.5 10.5h13v9.5h-13zM8.2 10.5V7.8a3.8 3.8 0 0 1 7.3-1.5M12 14.2v2"/>',
}


def simge_ciz(p, ad, r: QRectF, renk: QColor):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{renk.name()}" '
           f'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{_SVG[ad]}</svg>')
    QSvgRenderer(QByteArray(svg.encode())).render(p, r)


class Simge(QWidget):
    """İşlem adının solunda duran, tıklanmayan simge. Yanındaki düğme kapalıyken soluklaşır."""

    def __init__(self, ad, dugme=None):
        super().__init__()
        self.ad, self.dugme = ad, dugme
        self.setFixedSize(36, 36)
        if dugme is not None:
            dugme.installEventFilter(self)

    def eventFilter(self, _, e):
        if e.type() == QEvent.Type.EnabledChange:
            self.update()
        return False

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(tema.renk("yuzey2"))
        p.drawRoundedRect(QRectF(self.rect()), 10, 10)
        kapali = self.dugme is not None and not self.dugme.isEnabled()
        simge_ciz(p, self.ad, QRectF(8, 8, 20, 20), tema.renk("pasif" if kapali else "vurgu"))


class SimgeDugme(QAbstractButton):
    """Simge gösteren düğme; adı ipucunda ve ekran okuyucuda görünür. İstenirse simgenin yanına yazı gelir."""

    def __init__(self, simge, ad, islev, metin=""):
        super().__init__()
        self.simge, self.acik = simge, False
        self.setText(metin)
        self.setToolTip(ad)
        self.setAccessibleName(ad)
        self.setFixedSize(34 + (self.fontMetrics().horizontalAdvance(metin) + 10 if metin else 0), 34)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(lambda _=False: islev())

    def acik_ver(self, acik):
        self.acik = acik
        self.update()

    @classmethod
    def eylemden(cls, simge, eylem):
        """Eylemin adını, kısayolunu, açık/kapalı ve kullanılabilir durumunu izleyen düğme"""
        b = cls(simge, eylem.text().rstrip("…"), eylem.trigger)
        tus = eylem.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        if tus:
            b.setToolTip(f"{b.toolTip()} ({tus})")

        def izle():
            b.acik = eylem.isChecked()
            b.setEnabled(eylem.isEnabled())
            b.update()
        eylem.changed.connect(izle)
        izle()
        return b

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.acik:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tema.renk("secili"))
            p.drawRoundedRect(self.rect(), 8, 8)
        elif self.isEnabled() and (self.underMouse() or self.isDown()):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tema.renk("cizgi" if self.isDown() else "yuzey2"))
            p.drawRoundedRect(self.rect(), 8, 8)
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(tema.renk("vurgu"), 1.4))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 7, 7)
        renk = tema.renk("vurgu" if self.acik else "yazi" if self.isEnabled() else "pasif")
        simge_ciz(p, self.simge, QRectF(8, 8, 18, 18), renk)
        if self.text():
            p.setPen(renk)
            p.drawText(self.rect().adjusted(32, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
