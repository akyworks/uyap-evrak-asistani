"""Sayfadaki paragrafı yerinde değiştirme: paragrafa tıklanınca üzerinde yazılabilir hale gelir. Goruntuleyici'ye karışan sınıf."""
import os
from dataclasses import replace

from PySide6.QtCore import QEvent, QPoint, QRectF, Qt, Signal
from PySide6.QtGui import (QColor, QFontDatabase, QGuiApplication, QImage, QKeySequence, QPainter, QPen, QPixmap, QTextBlockFormat, QTextCharFormat,
                           QTextCursor, QTextFormat)
from PySide6.QtWidgets import (QBoxLayout, QComboBox, QGraphicsItem, QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsTextItem, QHBoxLayout, QMenu,
                               QPushButton, QStyle, QStyleOptionGraphicsItem, QWidget)

from ..cekirdek import duzenle, isaret
from ..cekirdek.gecici import GeciciKlasor
from ..cekirdek.imza import eimza_bilgisi_al
from ..cekirdek.ortak import IslemHatasi
from . import sor, tema
from .cam import SimgeDugme
from .parcalar import yazi

_PUNTO, _AILE, _UST = (QTextFormat.Property.UserProperty.value + n for n in (1, 2, 3))
HIZALAR = ((duzenle.SOLA, "Sola yasla", "hiza_sol", Qt.AlignmentFlag.AlignLeft),
           (duzenle.ORTAYA, "Ortala", "hiza_orta", Qt.AlignmentFlag.AlignHCenter),
           (duzenle.SAGA, "Sağa yasla", "hiza_sag", Qt.AlignmentFlag.AlignRight),
           (duzenle.IKI_YANA, "İki yana yasla", "metin", Qt.AlignmentFlag.AlignJustify))
RENKLER = {"Siyah": (0, 0, 0), "Mavi": (20, 50, 160), "Kırmızı": (190, 20, 20)}
PUNTOLAR = ("8", "9", "10", "11", "12", "13", "14", "16", "18", "20", "24")
IPUCU = "Değiştireceğiniz paragrafa tıklayın"


def _aileyi_yukle(aile):
    """Qt'nin bilmediği yazı tipi (ör. yalnızca Word'le gelen Calibri) dosyasından yüklenir"""
    if aile not in QFontDatabase.families():
        for n in range(4):
            yol = duzenle.font_dosyasi(aile, n & 1, n & 2)
            if yol:
                QFontDatabase.addApplicationFont(yol)


def _sade(parcalar):
    """Aynı biçimli komşu parçalar tek parça olur"""
    r = []
    for m, st in parcalar:
        if m and r and r[-1][1] == st:
            r[-1] = r[-1][0] + m, st
        elif m:
            r.append((m, st))
    return r


class Cerceveler(QGraphicsItem):
    """Değiştirilebilen paragrafların ince çerçeveleri; farenin altındaki belirginleşir"""

    def __init__(self, kutular):
        super().__init__()
        self.kutular, self.uzerinde = kutular, -1
        self._sinir = QRectF()
        for k in kutular:
            self._sinir |= k
        self.setZValue(1)

    def boundingRect(self):
        return self._sinir.adjusted(-4, -4, 4, 4)

    def paint(self, p, *_):
        for i, k in enumerate(self.kutular):
            r = QColor("#2559C7")
            r.setAlpha(230 if i == self.uzerinde else 70)
            kalem = QPen(r, 1)
            kalem.setCosmetic(True)
            p.setPen(kalem)
            r.setAlpha(22 if i == self.uzerinde else 0)
            p.setBrush(r)
            p.drawRect(k)


class MetinOgesi(QGraphicsTextItem):
    """Paragrafın yazılabilir hali. Sayfayla birlikte büyür, küçülür ve kayar."""
    vazgec = Signal()
    uygula = Signal()

    def __init__(self, p: duzenle.Paragraf, dpi, kagit):
        super().__init__()
        self.p, self.kat, self.kagit = p, dpi / 72, kagit
        self.temel = p.parcalar[0][1]
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setAcceptDrops(False)
        self.setZValue(9)
        d = self.document()
        d.setDocumentMargin(0)
        d.setUseDesignMetrics(True)
        self.setTextWidth((p.sag - p.sol) * self.kat)
        self.setDefaultTextColor(QColor(0, 0, 0))
        d.setUndoRedoEnabled(False)
        c = QTextCursor(d)
        for metin, stil in p.parcalar:
            c.insertText(metin, self.bicim(stil))
        self.hizala(p.hiza)
        self.satir_araligi()
        d.setUndoRedoEnabled(True)
        satir = d.firstBlock().layout().lineAt(0)
        ust = d.documentLayout().blockBoundingRect(d.firstBlock()).y() + satir.y() + satir.ascent()
        self.setPos(p.sol * self.kat, p.taban * self.kat - ust)
        c.movePosition(QTextCursor.MoveOperation.End)
        self.setTextCursor(c)
        d.contentsChanged.connect(self.update)

    # ---------------------------------------------------------------- biçim
    def bicim(self, stil) -> QTextCharFormat:
        _aileyi_yukle(stil.aile)
        f = QTextCharFormat()
        f.setFontFamilies([stil.aile])
        f.setFontPointSize(stil.punto * self.kat * 72 / QGuiApplication.primaryScreen().logicalDotsPerInchY())
        f.setFontWeight(700 if stil.kalin else 400)
        f.setFontItalic(stil.egik)
        f.setFontUnderline(stil.alti)
        f.setForeground(QColor(*stil.renk))
        f.setProperty(_PUNTO, float(stil.punto))
        f.setProperty(_AILE, stil.aile)
        f.setProperty(_UST, stil.ust)
        return f

    def stil(self, f) -> duzenle.Stil:
        if not f.hasProperty(_PUNTO):           # biçimi bilinmeyen yazı paragrafın biçimini alır
            return self.temel
        r = f.foreground().color()
        return duzenle.Stil(f.property(_AILE), float(f.property(_PUNTO)), f.fontWeight() >= 600, f.fontItalic(),
                            f.fontUnderline(), (r.red(), r.green(), r.blue()), bool(f.property(_UST)))

    def gecerli_stil(self) -> duzenle.Stil:
        return self.stil(self.textCursor().charFormat())

    def degistir(self, hepsine, **yeni):
        """Seçili yazının biçimini değiştirir. Seçim yoksa: hepsine → bütün paragraf, değilse bundan sonra yazılacaklar"""
        c = self.textCursor()
        if not c.hasSelection() and not hepsine:
            c.setCharFormat(self.bicim(replace(self.gecerli_stil(), **yeni)))
            self.setTextCursor(c)
            return
        bas, son = (c.selectionStart(), c.selectionEnd()) if c.hasSelection() else (0, self.document().characterCount() - 1)
        yerler = [(max(bas, b), min(son, s), st) for b, s, st in self._yerler() if b < son and s > bas]
        d = QTextCursor(self.document())
        d.beginEditBlock()
        for b, s, st in yerler:
            d.setPosition(b)
            d.setPosition(s, QTextCursor.MoveMode.KeepAnchor)
            d.setCharFormat(self.bicim(replace(st, **yeni)))
        if not yerler:
            self.temel = replace(self.temel, **yeni)
            c.setCharFormat(self.bicim(self.temel))
            self.setTextCursor(c)
        self.satir_araligi()
        d.endEditBlock()

    def _yerler(self):
        """[(başlangıç, bitiş, Stil)]"""
        b = self.document().firstBlock()
        while b.isValid():
            i = b.begin()
            while not i.atEnd():
                f = i.fragment()
                yield f.position(), f.position() + f.length(), self.stil(f.charFormat())
                i += 1
            b = b.next()

    def parcalar(self) -> list:
        r, son = [], None
        for bas, bit, stil in self._yerler():
            c = QTextCursor(self.document())
            c.setPosition(bas)
            c.setPosition(bit, QTextCursor.MoveMode.KeepAnchor)
            blok = self.document().findBlock(bas).blockNumber()
            onceki = son if son is not None else 0
            r.append(("\n" * (blok - onceki) + c.selectedText(), stil))
            son = blok
        return _sade([(m.replace("\xa0", " ").replace("\t", " "), st) for m, st in r])

    def _bloklar(self, islev):
        b, n = self.document().firstBlock(), 0
        while b.isValid():
            f = b.blockFormat()
            islev(f, n)
            QTextCursor(b).setBlockFormat(f)
            b, n = b.next(), n + 1

    def hizala(self, hiza):
        self.hiza = hiza
        yon = next(h[3] for h in HIZALAR if h[0] == hiza)
        girinti = self.p.girinti * self.kat if hiza in (duzenle.SOLA, duzenle.IKI_YANA) else 0

        def ver(f, n):
            f.setAlignment(yon)
            f.setTextIndent(girinti if n == 0 else 0)
        self._bloklar(ver)

    def satir_araligi(self):
        asil = self.p.satirlar[0].punto
        buyuk = max((st.punto for _, _, st in self._yerler()), default=asil)
        aralik = self.p.aralik * max(1, buyuk / asil) * self.kat
        self._bloklar(lambda f, _: f.setLineHeight(aralik, QTextBlockFormat.LineHeightTypes.FixedHeight.value))

    # ---------------------------------------------------------------- çizim ve tuşlar
    def paint(self, p, *a):
        r = self.boundingRect()
        p.fillRect(r, self.kagit)
        secenek = QStyleOptionGraphicsItem(a[0])
        secenek.state &= ~(QStyle.StateFlag.State_HasFocus | QStyle.StateFlag.State_Selected)      # kesikli çerçeve çizmesin
        super().paint(p, secenek, *a[1:])
        kalem = QPen(QColor("#2559C7"), 1.5)
        kalem.setCosmetic(True)
        p.setPen(kalem)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(r.adjusted(-0.3 * self.kat, 0, 0.3 * self.kat, 0))

    def boundingRect(self):
        return super().boundingRect().adjusted(-2 * self.kat, -2 * self.kat, 2 * self.kat, 3 * self.kat)

    def shape(self):
        s = super().shape()
        s.addRect(self.boundingRect())
        return s

    def _bicim_tusu(self, e):
        T = QKeySequence.StandardKey
        return next((ad for t, ad in ((T.Bold, "kalin"), (T.Italic, "egik"), (T.Underline, "alti")) if e.matches(t)), "")

    def sceneEvent(self, e):
        if e.type() == QEvent.Type.ShortcutOverride and (e.key() == Qt.Key.Key_Escape or self._bicim_tusu(e)):
            e.accept()              # sayfa görünümünün kısayolları yazarken çalışmasın
            return True
        return super().sceneEvent(e)

    def keyPressEvent(self, e):
        ad = self._bicim_tusu(e)
        if e.key() == Qt.Key.Key_Escape:
            self.vazgec.emit()
        elif ad:
            self.degistir(False, **{ad: not getattr(self.gecerli_stil(), ad)})
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
                self.uygula.emit()
                return
            c = self.textCursor()
            c.insertBlock()
            f = c.blockFormat()
            f.setTextIndent(0)
            c.setBlockFormat(f)
            self.setTextCursor(c)
        elif e.matches(QKeySequence.StandardKey.Paste):         # yalnızca yazı; başka belgenin biçimi gelmesin
            metin = QGuiApplication.clipboard().text().replace("\r\n", "\n").replace("\r", "\n").strip("\n")
            c = self.textCursor()
            c.insertText(metin, self.bicim(self.gecerli_stil()))
            self.setTextCursor(c)
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        e.accept()


class AltBolum(QGraphicsPixmapItem):
    """Yazarken paragraf uzadıkça altındaki bölümü aşağı kaymış gösterir; sonuçtaki gibi ilk yeterli boşluğa kadar"""

    def __init__(self, resim, ust, kagit):
        super().__init__()
        self.resim, self.ust, self.kagit, self._kayma = resim, ust, kagit, 0
        dar = resim.scaled(160, resim.height()).convertToFormat(QImage.Format.Format_Grayscale8)
        veri, en = bytes(dar.constBits()), dar.bytesPerLine()
        acik = kagit.lightness() - 6
        bos = [min(veri[y * en:y * en + dar.width()]) >= acik for y in range(ust, dar.height())]
        self._dolu, bas = [], None          # [(ilk satır, son satır)]
        for y, b in enumerate([*bos, True]):
            if not b and bas is None:
                bas = y
            elif b and bas is not None:
                self._dolu.append((ust + bas, ust + y))
                bas = None
        self.setZValue(7)
        self.setTransformationMode(Qt.TransformationMode.SmoothTransformation)

    def kaydir(self, kayma):
        kayma = max(0, round(kayma))
        if kayma == self._kayma:
            return
        self._kayma = kayma
        if not kayma or not self._dolu:
            self.setPixmap(QPixmap())
            return
        alt = next((a[1] for a, b in zip(self._dolu, self._dolu[1:]) if b[0] - a[1] > kayma), self._dolu[-1][1])
        boy = min(alt - self.ust + kayma, self.resim.height() - self.ust)
        r = QImage(self.resim.width(), max(1, boy), QImage.Format.Format_RGB32)
        r.fill(self.kagit)
        p = QPainter(r)
        p.drawImage(0, kayma, self.resim, 0, self.ust, -1, alt - self.ust)
        p.end()
        self.setPixmap(QPixmap.fromImage(r))
        self.setPos(0, self.ust)


class MetinDuzenleme:
    """Goruntuleyici'nin sayfadaki yazıyı değiştirme bölümü"""

    def _metin_cubugu(self, koy):
        self._yazan = self._ortu = self._alt = self._cerceveler = None
        self._duzen, self._duzen_anahtari, self._imza_soruldu = None, None, None
        self.metin_bilgi = yazi(IPUCU)
        self.metin_bilgi.setContentsMargins(8, 0, 4, 0)
        self.metin_araclari = w = QWidget()
        self.tuval.bicim = iki = QBoxLayout(QBoxLayout.Direction.LeftToRight, w)
        d, d2 = QHBoxLayout(), QHBoxLayout()
        for x in (iki, d, d2):
            x.setContentsMargins(0, 0, 0, 0)
            x.setSpacing(2)
        iki.addLayout(d)
        iki.addLayout(d2)
        self.aile = QComboBox()
        self.aile.setAccessibleName("Yazı tipi")
        self.aile.setToolTip("Yazı tipi")
        self.aile.addItems(duzenle.aileler())
        self.aile.setFixedWidth(138)
        self.aile.textActivated.connect(lambda a: self._bicimle(True, aile=a))
        self.punto = QComboBox()
        self.punto.setAccessibleName("Yazı boyutu")
        self.punto.setToolTip("Yazı boyutu")
        self.punto.setFixedWidth(66)
        self.punto.textActivated.connect(lambda a: self._bicimle(True, punto=float(a.replace(",", "."))))
        self.bicim_dugmeleri = {ad: SimgeDugme(simge, ipucu, lambda ad=ad: self._bicimle(
            False, **{ad: not getattr(self._yazan.gecerli_stil(), ad)})) for ad, simge, ipucu in (
                ("kalin", "kalin", "Kalın"), ("egik", "egik", "Eğik"), ("alti", "alti", "Altı çizili"))}
        renk_menu, hiza_menu = QMenu(self), QMenu(self)
        for ad, r in RENKLER.items():
            renk_menu.addAction(ad, lambda r=r: self._bicimle(True, renk=r))
        for hiza, ad, *_ in HIZALAR:
            hiza_menu.addAction(ad, lambda h=hiza: self._hizala(h))
        self.renk_dugme = SimgeDugme("damla", "Yazı rengi", lambda: self._alta_ac(renk_menu, self.renk_dugme))
        self.hiza_dugme = SimgeDugme("hiza_sol", "Hizalama", lambda: self._alta_ac(hiza_menu, self.hiza_dugme))
        self.metin_sil = SimgeDugme("kaldir", "Paragrafı sil", lambda: self.metin_bitir(sil=True))
        uygula = QPushButton("Uygula")
        uygula.setObjectName("ana")
        uygula.setAutoDefault(False)
        uygula.setToolTip("Uygula (" + QKeySequence("Ctrl+Return").toString(QKeySequence.SequenceFormat.NativeText) + ")")
        uygula.clicked.connect(lambda _=False: self.metin_bitir())
        dugmeler = [*self.bicim_dugmeleri.values(), self.renk_dugme, self.hiza_dugme, self.metin_sil]
        for o in (self.aile, self.punto):
            d.addWidget(o)
        d.addStretch(1)
        for o in dugmeler:
            d2.addWidget(o)
        for o in (*dugmeler, uygula):
            o.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        d2.addSpacing(6)
        d2.addStretch(1)
        d2.addWidget(uygula)
        w.hide()
        self.metin_kapat = SimgeDugme("carpi", "Kapat", self._metinden_cik)
        self.metin_kapat.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        koy(self.tuval.metin, self.metin_bilgi, w, self.metin_kapat)
        self.alan.uzerinde.connect(self._metin_uzerinde)

    @staticmethod
    def _alta_ac(menu, dugme):
        menu.popup(dugme.mapToGlobal(QPoint(0, dugme.height() + 6)))

    # ---------------------------------------------------------------- araç
    def metin_araci(self, acik):
        if acik:
            for e in (self.e_isaretle, self.e_sec, self.e_buyutec, self.e_ters):
                e.setChecked(False)
            self.arama_kapat()
            self.alan.arac_ver("duzenle")
        else:
            self.metin_bitir(True)
            if self.alan.arac == "duzenle":
                self.alan.arac_ver("")
        self.tuval.metin.setVisible(acik)
        self._paragraflari_goster()
        self.tuval.yerlestir()

    def _metinden_cik(self):
        if self._yazan:
            self.metin_vazgec()
        else:
            self.e_metin.setChecked(False)

    def _paragraflari_goster(self):
        """Araç açıkken değiştirilebilen paragrafları çerçeveler; sayfa görüntüsü geldikçe çağrılır"""
        if self._cerceveler:
            self.alan.scene().removeItem(self._cerceveler)
            self._cerceveler = None
        s = self.sayfa
        if not self.e_metin.isChecked() or not s or self.alan.resim is None or self._yazan:
            return
        anahtar = s.kimlik, s.donus
        if self._duzen_anahtari != anahtar:
            try:
                self._duzen, hata = duzenle.oku(s.kaynak, s.kare, s.donus), ""
            except IslemHatasi as e:
                self._duzen, hata = duzenle.Duzen(0, 0, []), str(e)
            self._duzen_anahtari, self._duzen_hatasi = anahtar, hata
        d = self._duzen
        self.metin_bilgi.setText(
            IPUCU if d.paragraflar else "Taranmış sayfa: buradaki yazı resim olduğu için değiştirilemez" if d.taranmis
            else "Bu sayfada değiştirilebilecek yazı yok")
        self.metin_bilgi.setToolTip(self._duzen_hatasi)
        k = self.alan.birim * 96 / 72
        kutular = [QRectF(x0 * k, y0 * k, (x1 - x0) * k, (y1 - y0) * k).adjusted(-3 * k, -k, 3 * k, k)
                   for x0, y0, x1, y1 in (p.kutu for p in d.paragraflar)]
        if kutular:
            self._cerceveler = Cerceveler(kutular)
            self.alan.scene().addItem(self._cerceveler)
        self.tuval.yerlestir()

    def _paragraf_bul(self, nokta) -> int:
        if not self._cerceveler:
            return -1
        icinde = [i for i, k in enumerate(self._cerceveler.kutular) if k.contains(nokta)]
        return min(icinde, key=lambda i: abs(self._cerceveler.kutular[i].center().y() - nokta.y()), default=-1)

    def _metin_uzerinde(self, nokta):
        i = self._paragraf_bul(nokta)
        if self._cerceveler and i != self._cerceveler.uzerinde:
            self._cerceveler.uzerinde = i
            self._cerceveler.update()
            self.alan.viewport().setCursor(Qt.CursorShape.IBeamCursor if i >= 0 else Qt.CursorShape.ArrowCursor)

    def _metne_tiklandi(self, nokta):
        """Açık paragraf varsa uygulanır; tıklanan yerdeki paragraf açılır"""
        yeni = self._yazan is None
        if not self.metin_bitir():
            return
        i = self._paragraf_bul(nokta)
        if i >= 0 and (yeni or self._cerceveler):
            self._paragrafi_ac(self._duzen.paragraflar[i], nokta)

    def _paragrafi_ac(self, p, nokta=None):
        s, k = self.sayfa, self.alan.birim * 96 / 72
        boyut = self.alan.resim.width(), self.alan.resim.height()
        kutu = QRectF(p.kutu[0] * k, p.kutu[1] * k, (p.kutu[2] - p.kutu[0]) * k, (p.kutu[3] - p.kutu[1]) * k)
        for i in isaret.karartmalar(s.isaretler):
            x0, y0, x1, y1 = isaret.piksele(i, s.donus, boyut)
            if QRectF(x0, y0, x1 - x0, y1 - y0).intersects(kutu):
                self.p.sonuc("Bu paragrafta karartma var. Önce karartmayı kaldırın, sonra yazıyı değiştirin.")
                return
        if self._imza_soruldu is not self.belge:
            if eimza_bilgisi_al(s.asil)["durum"] != "yok" and not sor.onayla(
                    self.window(), "Bu evrak e-imzalı", "Yazısını değiştirirseniz kaydedeceğiniz dosyada e-imza geçerli olmaz. "
                    "Açtığınız imzalı evrak olduğu gibi kalır.", "Yine de düzenle"):
                return
            self._imza_soruldu = self.belge
        self._yazan = o = MetinOgesi(p, self.alan.birim * 96, self._kagit_rengi(kutu))
        self._baslangic = _sade(p.parcalar)
        if self._cerceveler:
            self.alan.scene().removeItem(self._cerceveler)
            self._cerceveler = None
        self._ortu = QGraphicsRectItem(kutu.adjusted(-2 * k, 0, 2 * k, 2 * k))     # eski yazı altta görünmesin
        self._ortu.setBrush(o.kagit)
        self._ortu.setPen(Qt.PenStyle.NoPen)
        self._ortu.setZValue(8)
        self.alan.scene().addItem(self._ortu)
        self._alt = AltBolum(self.alan.resim, round(kutu.bottom() + 0.5 * k), o.kagit)
        self.alan.scene().addItem(self._alt)
        self._ilk_boy = o.document().size().height()
        self.alan.scene().addItem(o)
        self.alan.yazan = o
        o.vazgec.connect(self.metin_vazgec)
        o.uygula.connect(self.metin_bitir, Qt.ConnectionType.QueuedConnection)
        o.document().cursorPositionChanged.connect(lambda _: self._bicimi_yaz())
        o.document().contentsChanged.connect(self._bicimi_yaz)
        self.metin_bilgi.hide()
        self.metin_araclari.show()
        self.metin_kapat.setToolTip("Vazgeç (Esc)")
        self._bicimi_yaz()
        self.tuval.yerlestir()
        ekranda = p.satirlar[0].punto * k * self.alan.oran
        if ekranda < 11:                # küçük yazıda yazmak zor; paragraf ekrana sığdığı kadar büyütülür
            en = self.alan.viewport().width() - 60
            self.alan.yakinlastir(max(1, min(15 / ekranda, en / max(1, o.boundingRect().width() * self.alan.oran))),
                                  self.alan.mapFromScene(kutu.center()))
        self.alan.ensureVisible(o.sceneBoundingRect(), 20, 60)
        self.alan.setFocus()
        o.setFocus()
        if nokta is not None:
            yer = o.document().documentLayout().hitTest(o.mapFromScene(nokta), Qt.HitTestAccuracy.FuzzyHit)
            if yer >= 0:
                c = o.textCursor()
                c.setPosition(yer)
                o.setTextCursor(c)
        if p.bilinmeyen:
            self.p.sonuc(f"“{p.bilinmeyen}” yazı tipi bu bilgisayarda yok. Paragraf {o.temel.aile} ile yazılacak.")

    def _kagit_rengi(self, kutu):
        r = self.alan.resim
        renkler = [r.pixelColor(max(0, min(r.width() - 1, round(x))), max(0, min(r.height() - 1, round(y))))
                   for x in (kutu.left() - 4, kutu.right() + 4) for y in (kutu.top() + 2, kutu.center().y(), kutu.bottom() - 2)]
        return sorted(renkler, key=lambda c: c.lightness())[len(renkler) // 2 + 1]

    # ---------------------------------------------------------------- biçim çubuğu
    def _bicimle(self, hepsine, **yeni):
        if self._yazan:
            self._yazan.degistir(hepsine, **yeni)
            self._bicimi_yaz()
            self.alan.setFocus()
            self._yazan.setFocus()

    def _hizala(self, hiza):
        if self._yazan:
            self._yazan.hizala(hiza)
            self._bicimi_yaz()

    def _bicimi_yaz(self):
        o = self._yazan
        if not o:
            return
        self._alt.kaydir(o.document().size().height() - self._ilk_boy)
        st = o.gecerli_stil()
        self.aile.setCurrentText(st.aile)
        boy = f"{st.punto:g}".replace(".", ",")
        boylar = sorted({*PUNTOLAR, boy}, key=lambda b: float(b.replace(",", ".")))
        if [self.punto.itemText(i) for i in range(self.punto.count())] != boylar:
            self.punto.clear()
            self.punto.addItems(boylar)
        self.punto.setCurrentText(boy)
        for ad, b in self.bicim_dugmeleri.items():
            b.acik_ver(getattr(st, ad))
        self.hiza_dugme.simge = next(h[2] for h in HIZALAR if h[0] == o.hiza)
        self.hiza_dugme.update()

    # ---------------------------------------------------------------- bitirme
    def _yazani_kaldir(self):
        o, self._yazan, self.alan.yazan = self._yazan, None, None
        for x in (o, self._ortu, self._alt):
            self.alan.scene().removeItem(x)
        self._ortu = self._alt = None
        self.metin_araclari.hide()
        self.metin_bilgi.show()
        self.metin_kapat.setToolTip("Kapat")
        o.deleteLater()

    def metin_vazgec(self):
        if self._yazan:
            self._yazani_kaldir()
            self._paragraflari_goster()
            self.tuval.yerlestir()
            self.alan.setFocus()

    def metin_bitir(self, zorla=False, sil=False) -> bool:
        """Yazılanı sayfaya işler. Uygulanamıyorsa False; paragraf açık kalır.
        zorla: sayfadan çıkılıyor; uygulanamayan yazı kaybolmasın diye panoya kopyalanır."""
        o = self._yazan
        if not o:
            return True
        parcalar, s, i = [] if sil else o.parcalar(), self.sayfa, self.sira
        if not sil and parcalar == self._baslangic and o.hiza == o.p.hiza:
            self.metin_vazgec()
            return True
        klasor = GeciciKlasor("evrak-metin-")
        yol = os.path.join(klasor.name, "sayfa.pdf")
        try:
            bant = duzenle.degistir(s.kaynak, s.kare, s.donus, o.p, parcalar, o.hiza, yol)
            isaretler = isaret.kaydir(s.isaretler, s.donus, bant) if bant else s.isaretler
        except Exception as e:
            klasor.cleanup()
            metin = str(e) if isinstance(e, IslemHatasi) else "Bu paragraf değiştirilemedi. Evrak olduğu gibi bırakıldı."
            if zorla:
                QGuiApplication.clipboard().setText("".join(m for m, _ in parcalar))
                self._yazani_kaldir()
                self._paragraflari_goster()
                metin += "\n\nYazdığınız metin kaybolmasın diye panoya kopyalandı; istediğiniz yere yapıştırabilirsiniz."
            sor.uyar(self.window(), "Yazı değiştirilemedi", metin)
            return False
        self._yazani_kaldir()
        yeni = self.belge.sayfayi_yenile(i, yol, klasor, isaretler)
        self._kaydir = "koru"
        self.cizici.simdi(yeni, self.ayar)          # “Sayfa açılıyor” yazısı araya girmesin
        self.bulucu.birak()
        self._yapi_degisti(yeni.kimlik, yeri_koru=True)
        self._isaretler_degisti()
        self.alan.setFocus()
        if sil or not "".join(m for m, _ in parcalar).strip():
            self.p.sonuc("Paragraf silindi. Geri alabilirsiniz.")
        return True
