"""Sayfa görünümünde işaretleme: fosforlu kalem, not, düz yazı ve karartma. Goruntuleyici'ye karışan sınıf."""
import os
from dataclasses import replace

from PIL import Image
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractButton, QGraphicsItem, QHBoxLayout, QPlainTextEdit, QWidget

from ..cekirdek import goruntu, isaret, karartma, yazi_tanima
from ..cekirdek.isaret import KARART, NOT, VURGU, YAZI, Isaret
from ..cekirdek.ortak import IslemHatasi
from . import sor, tema
from .cam import Secici, SimgeDugme
from .cizim import qresim
from .islem_pencereleri import KarartmaPenceresi, Pencerecik
from .parcalar import yazi

ARACLAR = VURGU, NOT, YAZI, KARART
PUNTOLAR = {"Küçük": 9, "Orta": 11, "Büyük": 14, "Çok büyük": 18}
IPUCU = {VURGU: "Çizilecek yazının üzerinde sürükleyin", NOT: "Notun yerine tıklayın; taşımak için notu sürükleyin",
         YAZI: "Yazının başlayacağı yere tıklayın; taşımak için yazıyı sürükleyin",
         KARART: "Kapatılacak yerin üzerinde sürükleyin; kaldırmak için kutuya tıklayın"}


class IsaretOgesi(QGraphicsItem):
    """Sayfanın üzerinde duran işaret. Karartma, altı görülebilsin diye kaydedilene kadar yarı saydamdır."""

    def __init__(self, i, r: QRectF, donus, dpi):
        super().__init__()
        self.isaret, self.r, self._resim = i, r, None
        self.setZValue(2 + isaret.SIRA.index(i.tur))
        if i.tur in (NOT, YAZI):
            fark = (donus - i.aci) % 360
            en, boy = (r.height(), r.width()) if fark in (90, 270) else (r.width(), r.height())
            if i.tur == NOT:
                img = isaret.not_resmi(i.metin, en, boy, dpi)
            else:
                maske = isaret.yazi_maskesi(i, en, boy, dpi)
                img = Image.new("RGB", maske.size, "white")
                img.paste(i.renk, (0, 0, *img.size), maske)
            self._resim = QPixmap.fromImage(qresim(goruntu.dondur(img, fark)))

    def boundingRect(self):
        return self.r.adjusted(-3, -3, 3, 3)

    def paint(self, p, *_):
        if self.isaret.tur in (NOT, YAZI):
            if self.isaret.tur == YAZI:         # beyaz zemin görünmez, yalnızca harfler kalır
                p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawPixmap(self.r, self._resim, QRectF(self._resim.rect()))
        elif self.isaret.tur == VURGU:
            p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
            p.fillRect(self.r, QColor(*self.isaret.renk))
        else:
            p.fillRect(self.r, QColor(0, 0, 0, 120))
            kalem = QPen(QColor("#E11D48"), 2)
            kalem.setCosmetic(True)
            p.setPen(kalem)
            p.drawRect(self.r)


class RenkNoktasi(QAbstractButton):
    def __init__(self, ad, renk):
        super().__init__()
        self.renk = renk
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setToolTip(ad)
        self.setAccessibleName(ad)
        self.setFixedSize(28, 28)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(tema.renk("yazi"), 2) if self.isChecked() else QPen(QColor(0, 0, 0, 50), 1))
        p.setBrush(QColor(*self.renk))
        p.drawEllipse(QRectF(5, 5, 18, 18))
        if self.hasFocus():
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(tema.renk("vurgu"), 1.4))
            p.drawEllipse(QRectF(1.5, 1.5, 25, 25))


class NotPenceresi(Pencerecik):
    def __init__(self, ust, metin=""):
        super().__init__(ust, "Not", "Kaydettiğiniz dosyada sarı kutu içinde görünür, yazdırınca da çıkar.", "Tamam", 440)
        self.kutu = QPlainTextEdit(metin)
        self.kutu.setAccessibleName("Not")
        self.kutu.setTabChangesFocus(True)
        self.kutu.setMinimumHeight(110)
        self.k.ic.addWidget(self.kutu, 1)
        self.kutu.setFocus()

    def oku(self):
        m = self.kutu.toPlainText().strip()
        if not m:
            raise IslemHatasi("Not boş. Bir şey yazın ya da vazgeçin.")
        return m


class YaziPenceresi(Pencerecik):
    """secim: (metin, punto, renk)"""

    def __init__(self, ust, metin="", punto=11, renk=(0, 0, 0)):
        super().__init__(ust, "Sayfaya yaz", "Form doldurmak için. Yazı, zemini kapatmadan sayfanın üzerine gelir.",
                         "Tamam", 480)
        self.kutu = QPlainTextEdit(metin)
        self.kutu.setAccessibleName("Yazı")
        self.kutu.setTabChangesFocus(True)
        self.kutu.setMinimumHeight(80)
        self.k.ic.addWidget(self.kutu, 1)
        boylar, renkler = list(PUNTOLAR.values()), list(isaret.YAZI_RENKLERI.values())
        self.boy = self.secenek("Boyut", list(PUNTOLAR), boylar.index(punto) if punto in boylar else 1)
        self.renk = self.secenek("Renk", list(isaret.YAZI_RENKLERI), renkler.index(renk) if renk in renkler else 0)
        self.kutu.setFocus()

    def oku(self):
        m = self.kutu.toPlainText().strip()
        if not m:
            raise IslemHatasi("Yazı boş. Bir şey yazın ya da vazgeçin.")
        return m, list(PUNTOLAR.values())[self.boy.sira()], list(isaret.YAZI_RENKLERI.values())[self.renk.sira()]


class Isaretleme:
    """Goruntuleyici'nin işaretlerle ilgili bölümü"""

    def _isaret_cubugu(self, koy):
        self.isaret_araci = Secici(["Fosforlu", "Not", "Yazı", "Karart"])
        self._yazi_bicimi = 11, (0, 0, 0)
        self.isaret_araci.degisti.connect(lambda _: self._isaret_araci_degisti())
        self.renkler = QWidget()
        d = QHBoxLayout(self.renkler)
        d.setContentsMargins(4, 0, 0, 0)
        d.setSpacing(0)
        self._renk_dugmeleri = [RenkNoktasi(ad, r) for ad, r in isaret.RENKLER.items()]
        for b in self._renk_dugmeleri:
            d.addWidget(b)
        self._renk_dugmeleri[0].setChecked(True)
        self.isaret_bilgi = yazi("", "soluk")
        self.isaret_onceki = SimgeDugme("yukari", "Önceki işaretli sayfa", lambda: self._isaretliye(-1))
        self.isaret_sonraki = SimgeDugme("asagi", "Sonraki işaretli sayfa", lambda: self._isaretliye(1))
        koy(self.tuval.isaret, self.isaret_araci, self.renkler, None, self.isaret_bilgi, None, self.isaret_onceki,
            self.isaret_sonraki, SimgeDugme("carpi", "İşaretlemeyi kapat", lambda: self.e_isaretle.setChecked(False)))
        self.alan.cizildi.connect(self._isaret_cizildi)
        self.alan.tiklandi.connect(self._isaret_tiklandi)
        self.alan.tasindi.connect(self._isaret_tasindi)

    @property
    def _tur(self):
        return ARACLAR[self.isaret_araci.sira()]

    def isaretleme(self, acik):
        if acik:
            self.e_sec.setChecked(False)
            self.e_metin.setChecked(False)
            self.arama_kapat()
        self.tuval.isaret.setVisible(acik)
        self._isaret_araci_degisti()

    def _isaret_araci_degisti(self):
        if self.e_isaretle.isChecked():
            self.alan.arac_ver(self._tur)
            self.renkler.setVisible(self._tur == VURGU)
            self.alan.viewport().setToolTip(IPUCU[self._tur])
        else:
            if self.alan.arac in ARACLAR:
                self.alan.arac_ver("")
            self.alan.viewport().setToolTip("")
        self._isaret_yaz()

    def _isaret_yaz(self):
        n = sum(len(isaret.karartmalar(s.isaretler)) for s in self.belge.sayfalar)
        sayfa = sum(bool(s.isaretler) for s in self.belge.sayfalar)
        self.isaret_bilgi.setText(f"{n} yer karartılacak" if n else f"{sayfa} sayfa işaretli" if sayfa else "")
        for b in (self.isaret_onceki, self.isaret_sonraki):
            b.setEnabled(sayfa > 0)
        self.tuval.yerlestir()

    def _isaretleri_goster(self):
        """Gösterilen sayfanın işaretleri; sayfa görüntüsü geldikçe çağrılır"""
        self._paragraflari_goster()
        s = self.sayfa
        if not s or self.alan.resim is None:
            self.alan.isaretleri_ver([])
            return
        boyut = self.alan.resim.width(), self.alan.resim.height()
        ogeler = []
        for i in s.isaretler:
            x0, y0, x1, y1 = isaret.piksele(i.kutu, s.donus, boyut)
            ogeler.append(IsaretOgesi(i, QRectF(x0, y0, x1 - x0, y1 - y0), s.donus, self.alan.birim * 96))
        self.alan.isaretleri_ver(ogeler)

    def _isaretle(self, isaretler: dict):
        self.belge.isaretle(isaretler)
        self._isaretler_degisti()

    def _isaretler_degisti(self):
        self._isaretleri_goster()
        self.kucukler.isaretlileri_ver({s.kimlik for s in self.belge.sayfalar if s.isaretler})
        self._isaret_yaz()
        self._yenile()

    def _isaretliye(self, yon):
        n = len(self.belge.sayfalar)
        for k in range(1, n + 1):
            i = (self.sira + yon * k) % n
            if self.belge.sayfalar[i].isaretler:
                self.git(i)
                return

    # ---------------------------------------------------------------- çizme ve tıklama
    def _isaret_cizildi(self, r: QRectF):
        s, boyut = self.sayfa, (self.alan.resim.width(), self.alan.resim.height())
        kutu = r.left(), r.top(), r.right(), r.bottom()
        if self._tur == NOT:
            self._not_ekle(kutu)
            return
        if self._tur == YAZI:
            self._yazi_ekle(kutu[0], (kutu[1] + kutu[3]) / 2)
            return
        kutular = [kutu]
        if self._tur == VURGU:          # yazısı bilinen sayfada satırlara oturur
            kelimeler = self.bulucu.kelimeler(s)
            if kelimeler is None and yazi_tanima.yazisi_var(s.kaynak, s.kare):
                kelimeler = yazi_tanima.pdf_kelimeleri(s.kaynak, s.kare, self.alan.birim * 96, s.donus)
            kutular = yazi_tanima.satir_kutulari(kelimeler or [], kutu) or kutular
        renk = next(b.renk for b in self._renk_dugmeleri if b.isChecked())
        yeni = [Isaret(self._tur, isaret.orana(k, s.donus, boyut), renk=renk) for k in kutular]
        self._isaretle({self.sira: [*s.isaretler, *yeni]})

    def _not_ekle(self, kutu):
        w = NotPenceresi(self.window())
        if w.exec():
            self._notu_koy(w.secim, kutu)

    def _notu_koy(self, metin, kutu, eski=None):
        s, kat = self.sayfa, 72 / (self.alan.birim * 96)
        boyut = self.alan.resim.width(), self.alan.resim.height()
        en = (kutu[2] - kutu[0]) * kat
        k = isaret.not_kutusu(metin, kutu[0] * kat, kutu[1] * kat, boyut[0] * kat, boyut[1] * kat,
                              en if en > 40 else isaret.NOT_EN)
        yeni = Isaret(NOT, isaret.orana([x / kat for x in k], s.donus, boyut), metin, aci=s.donus)
        self._isaretle({self.sira: [x for x in s.isaretler if x is not eski] + [yeni]})

    def _yazi_ekle(self, x, y, eski=None):
        """x: yazının solu, y: ilk satırın ortası; sayfa görüntüsünde piksel"""
        w = YaziPenceresi(self.window(), eski.metin if eski else "",
                          *((eski.punto, eski.renk) if eski else self._yazi_bicimi))
        if not w.exec():
            return
        metin, punto, renk = w.secim
        self._yazi_bicimi = punto, renk
        s, kat = self.sayfa, 72 / (self.alan.birim * 96)
        boyut = self.alan.resim.width(), self.alan.resim.height()
        k = isaret.yazi_kutusu(metin, x * kat, y * kat, boyut[0] * kat, boyut[1] * kat, punto)
        yeni = Isaret(YAZI, isaret.orana([v / kat for v in k], s.donus, boyut), metin, renk, s.donus, punto)
        self._isaretle({self.sira: [i for i in s.isaretler if i is not eski] + [yeni]})

    def _isaret_tasindi(self, oge, fark):
        s, sinir, r = self.sayfa, self.alan.resim.rect(), oge.r.translated(fark)
        r.moveLeft(max(0, min(r.left(), sinir.width() - r.width())))
        r.moveTop(max(0, min(r.top(), sinir.height() - r.height())))
        kutu = isaret.orana((r.left(), r.top(), r.right(), r.bottom()), s.donus, (sinir.width(), sinir.height()))
        self._isaretle({self.sira: [replace(i, kutu=kutu) if i is oge.isaret else i for i in s.isaretler]})

    def _isaret_tiklandi(self, nokta, ekran: QPoint):
        if self.e_metin.isChecked():
            self._metne_tiklandi(nokta)
            return
        oge = next((o for o in reversed(self.alan.isaretler) if o.r.contains(nokta)), None)
        tur = self._tur if self.e_isaretle.isChecked() else ""
        if oge is None:
            if self.alan.resim is not None and self.alan.resim.rect().contains(nokta.toPoint()):
                if tur == NOT:
                    self._not_ekle((nokta.x(), nokta.y(), nokta.x(), nokta.y()))
                elif tur == YAZI:
                    self._yazi_ekle(nokta.x(), nokta.y())
            return
        i, s = oge.isaret, self.sayfa

        def kaldir():
            self._isaretle({self.sira: [x for x in s.isaretler if x is not i]})
        if i.tur == KARART and tur == KARART:
            kaldir()
            return
        m = self._menu()
        if i.tur == NOT:
            m.addAction("Notu düzenle…", lambda: self._not_duzenle(i, oge.r))
        if i.tur == YAZI and i.aci == s.donus:
            satir = (i.punto * 0.625 + isaret.YAZI_PAY) * self.alan.birim * 96 / 72
            m.addAction("Yazıyı düzenle…", lambda: self._yazi_ekle(oge.r.left(), oge.r.top() + satir, i))
        m.addAction({NOT: "Notu kaldır", YAZI: "Yazıyı kaldır", VURGU: "Çizgiyi kaldır", KARART: "Karartmayı kaldır"}[i.tur], kaldir)
        self._acik_menu = m
        m.popup(ekran + QPoint(6, 6))

    def _not_duzenle(self, i, r):
        w = NotPenceresi(self.window(), i.metin)
        if w.exec():
            self._notu_koy(w.secim, (r.left(), r.top(), r.right(), r.bottom()), i)

    # ---------------------------------------------------------------- kişisel verileri bulma
    def karartma_sor(self):
        w = KarartmaPenceresi(self.window())
        if w.exec():
            self.karartma_bul(w.secim)

    def karartma_bul(self, secim):
        belge, sayfalar = self.belge, list(self.belge.sayfalar)

        def tamam(r):
            if belge is not self.belge:
                return
            bulunan, okunamayan = r
            yeni = {}
            for kimlik, kutular in bulunan.items():
                i = belge.sira(kimlik)
                if i >= 0:
                    var = [x for x in belge.sayfalar[i].isaretler if x.tur == KARART]
                    ek = [Isaret(KARART, k) for k in kutular if not any(
                        max(abs(a - b) for a, b in zip(k, x.kutu)) < 0.002 for x in var)]
                    if ek:
                        yeni[i] = [*belge.sayfalar[i].isaretler, *ek]
            self.isaret_araci.sec(ARACLAR.index(KARART))
            self.e_isaretle.setChecked(True)
            n = sum(map(len, bulunan.values()))
            if yeni:
                self._isaretle(yeni)
                self.git(min(yeni))
            self.p.sonuc(f"{n} yer bulundu. Sayfaları gözden geçirin, eksikse kutu çizin, sonra kaydedin." if n
                         else "Aranan bilgi bulunamadı. Kapatılacak yerleri elle çizebilirsiniz.")
            if okunamayan:
                sor.uyar(self.window(), "Bazı sayfalar okunamadı",
                         "Şu sayfalardaki yazı okunamadı, içlerinde kişisel veri olabilir: "
                         + ", ".join(str(i + 1) for i in okunamayan) + ".\n\nBu sayfalara kendiniz bakın.")
        self._is("Kişisel veriler aranıyor", lambda ilerleme: karartma.bul(sayfalar, ilerleme=ilerleme, **secim), tamam)

    def karartilacak(self, sayfalar) -> int:
        return sum(len(isaret.karartmalar(s.isaretler)) for s in sayfalar)

    @staticmethod
    def karartilmis_ad(kok):
        return kok if os.path.basename(kok).endswith(" karartılmış") else kok + " karartılmış"
