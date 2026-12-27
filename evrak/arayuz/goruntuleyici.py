"""Sayfa görünümü: TIFF, PDF ve görselleri aynı pencerede açar; döndürme, sıralama, iyileştirme, arama, kaydetme."""
import contextlib
import dataclasses
import os
import sys

from PySide6.QtCore import QPoint, QRect, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QGuiApplication, QKeySequence, QPainter, QTransform
from PySide6.QtPrintSupport import QAbstractPrintDialog, QPrintDialog, QPrinter
from PySide6.QtWidgets import (QBoxLayout, QHBoxLayout, QLineEdit, QMenu, QProgressDialog, QPushButton, QVBoxLayout,
                               QWidget)

from ..cekirdek import aktar, ayni_sayfa, foto, goruntu, isaret, yazi_tanima
from ..cekirdek.belge import Belge
from ..cekirdek.goruntu import YOK
from ..cekirdek.imza import eimza_bilgisi_al
from ..cekirdek.ortak import IslemHatasi, uzanti
from . import sor
from .cam import Kapsul, SimgeDugme
from .cizim import KelimeBulucu, KucukResimci, SayfaCizici, qresim
from .foto_penceresi import KIPLER, FotoPenceresi
from .goruntuleyici_pencere import SIGDIR, IyilestirmePenceresi, KaydetPenceresi, KisayollarPenceresi
from .isaret_cubugu import Isaretleme
from .islem_pencereleri import AyniSayfaPenceresi, YazdirPenceresi
from .kucuk_resimler import BOY, EN, KucukResimler
from .liste import boyut_yaz
from .metin_duzenle import MetinDuzenleme
from .parcalar import yazi
from .sayfa_alani import GENISLIK, SAYFA, SayfaAlani

DIL_YOK = "Taranmış sayfadaki yazı okunamıyor: Türkçe dil dosyası bu sürümde yok."


def acilabilir(yol) -> bool:
    return uzanti(yol) in goruntu.ACILABILEN


class Tuval(QWidget):
    """Sayfa alanı, sayfa ızgarası ve üzerlerinde yüzen kutular"""

    def __init__(self, alan):
        super().__init__()
        self.setMinimumWidth(320)
        self.alan = alan
        alan.setParent(self)
        self.izgara = QWidget(self)
        self.arama, self.isaret, self.metin = (Kapsul(self) for _ in range(3))
        for k in (self.izgara, self.arama, self.isaret, self.metin):
            k.hide()
        self.aranan = None          # arama kutusunun yazı alanı; dar pencerede kısalır
        self.bicim = None           # metin düzenlemenin yazı araçları
        self.palet = None           # araç kutusu; ana pencere koyar
        self.alt = None             # durum kutusu; sayfa görünümü açılınca ana pencereden taşınır

    def _bicim_yonu(self, yon):
        self.bicim.setDirection(yon)
        for d in (self.bicim, self.metin.ic):       # eski ölçü akılda kalmasın
            d.invalidate()
            d.activate()

    def yerlestir(self):
        w, h, g = self.width(), self.height(), Kapsul.GOLGE
        self.alan.setGeometry(self.rect())
        self.izgara.setGeometry(self.rect())
        if self.aranan:
            kalan = self.arama.sizeHint().width() - self.aranan.width() - 2 * g
            self.aranan.setFixedWidth(max(80, min(230, w - 12 - kalan)))
        for k in (self.arama, self.isaret, self.metin):
            if k is self.metin and self.bicim:              # yazı araçları dar pencerede iki satır olur
                self._bicim_yonu(QBoxLayout.Direction.LeftToRight)
                if not self.bicim.parentWidget().isHidden() and k.sizeHint().width() - 2 * g > w - 12:
                    self._bicim_yonu(QBoxLayout.Direction.TopToBottom)
            k.adjustSize()
            k.move((w - k.width()) // 2, 0)
        if self.palet:
            # Dar pencerede paragraf yazılırken satır başlarını örtmesin
            self.palet.setHidden(not self.izgara.isHidden() or (
                self.bicim is not None and self.bicim.direction() == QBoxLayout.Direction.TopToBottom))
            self.palet.adjustSize()
            # Dar pencerede üstteki kutu araçların yerine uzanırsa araçlar altına iner
            ust = [k.height() for k in (self.arama, self.isaret, self.metin)
                   if not k.isHidden() and k.x() + g < 20 + self.palet.width() - 2 * g]
            self.palet.move(12 - g, max([20 - g, *(b - 2 * g + 8 for b in ust)]))
        if self.alt and self.alt.parent() is self:
            self.alt.sigdir(w - 12)
            self.alt.move((w - self.alt.width()) // 2, h + g - 4 - self.alt.height())
            self.alt.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.yerlestir()


class Goruntuleyici(Isaretleme, MetinDuzenleme, QWidget):
    kapandi = Signal()

    def __init__(self, pencere):
        super().__init__()
        self.p = pencere
        self.belge, self.ayar, self.sira = Belge(), YOK, -1
        self.ters = False
        self._kaydir = "bas"
        self._iyilestirme = None
        self.acilis_notu = ""
        self._eslesmeler, self._eslesme = [], -1        # [(sayfa kimliği, kutular)]
        self._gidilen = ""          # ilk eşleşmesine götürülmüş sorgu
        self.cizici = SayfaCizici(self)
        self.cizici.hazir.connect(self._cizildi)
        self.cizici.olmadi.connect(self._cizilemedi)
        self.resimci = KucukResimci(self, EN * 2, BOY * 2)
        self.resimci.hazir.connect(self._kucuk_hazir)
        self.bulucu = KelimeBulucu(self)
        self.bulucu.bulundu.connect(self._kelime_bulundu)

        self.alan = SayfaAlani()
        self.alan.sonraki.connect(lambda: self.git(self.sira + 1))
        self.alan.onceki.connect(lambda: self.git(self.sira - 1, "son"))
        self.alan.oran_degisti.connect(lambda o: self.oran.setText(f"%{o * 100:.0f}"))
        self.alan.secildi.connect(self._secim_menusu)
        self.tuval = Tuval(self.alan)
        self.kucukler = KucukResimler()
        self.kucukler.acildi.connect(self.git)
        self.kucukler.siralandi.connect(self._siralandi)
        self.kucukler.gorunenler_degisti.connect(self._kucukleri_iste)
        self.kucukler.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._eylemler()
        self.kucukler.customContextMenuRequested.connect(
            lambda n: self._menu(self.e_sag, self.e_sol, self.e_180, None, self.e_ayir, self.e_sil).popup(
                self.kucukler.viewport().mapToGlobal(n)))
        self._camlar()

        dis = QVBoxLayout(self.tuval.izgara)            # üstüne ana pencere araç çubuğu koyar
        dis.setContentsMargins(0, 0, 0, 0)
        dis.setSpacing(0)
        ic = QVBoxLayout()
        ic.setContentsMargins(20, 10, 0, 0)
        dis.addLayout(ic)
        ic.addWidget(self.kucukler)
        d = QHBoxLayout(self)
        d.setContentsMargins(0, 0, 0, 0)
        d.addWidget(self.tuval)

    # ---------------------------------------------------------------- eylemler
    def _eylemler(self):
        self._kisayollar = []
        T = QKeySequence.StandardKey

        def e(ad, islev, *tuslar, acik=False):
            a = QAction(ad, self)
            a.setShortcuts([QKeySequence(t) for t in tuslar])
            # Tek harfli kısayollar yalnızca bu görünümde; yazı kutusundayken harf yazılır
            # Ctrl/Cmd'li olanlar odak listedeyken ya da soldaki işlemlerdeyken de çalışır
            genis = tuslar and tuslar[0] != T.Close and all(
                not isinstance(t, str) or t.startswith(("Ctrl+", "F3", "F11", "Shift+F3")) for t in tuslar)
            a.setShortcutContext(Qt.ShortcutContext.WindowShortcut if genis
                                 else Qt.ShortcutContext.WidgetWithChildrenShortcut)
            a.setCheckable(acik)
            a.toggled.connect(islev) if acik else a.triggered.connect(lambda _=False: islev())
            self.addAction(a)
            if tuslar:
                self._kisayollar.append((ad.rstrip("…"), " · ".join(
                    s.toString(QKeySequence.SequenceFormat.NativeText) for s in a.shortcuts()[:2])))
            return a
        alan = self.alan
        self.e_geri_don = e("Sayfa görünümüne dön", lambda: self.p.duzenle(False), T.Close)
        self.e_onceki = e("Önceki sayfa", lambda: self.git(self.sira - 1), "Left", "PgUp")
        self.e_sonraki = e("Sonraki sayfa", lambda: self.git(self.sira + 1), "Right", "PgDown")
        self.e_ilk = e("İlk sayfa", lambda: self.git(0), "Home")
        self.e_son = e("Son sayfa", lambda: self.git(len(self.belge.sayfalar) - 1), "End")
        self.e_yakin = e("Yakınlaştır", lambda: alan.yakinlastir(1.25), "+", "=", T.ZoomIn)
        self.e_uzak = e("Uzaklaştır", lambda: alan.yakinlastir(0.8), "-", T.ZoomOut)
        self.e_sigdir = e("Sayfaya sığdır", lambda: alan.sigdir_uygula(SAYFA), "Ctrl+0")
        self.e_genislik = e("Genişliğe sığdır", lambda: alan.sigdir_uygula(GENISLIK), "W")
        self.e_tam = e("Tam ekran", self._tam_ekran, "F11")
        self.e_buyutec = e("Büyüteç", alan.buyutec_ver, "M", acik=True)
        self.e_sec = e("Alan seç ve kopyala", self._sec_araci, "S", acik=True)
        self.e_isaretle = e("İşaretle: fosforlu, not, yazı, karartma", self.isaretleme, "K", acik=True)
        self.e_metin = e("Metni düzenle", self.metin_araci, "E", acik=True)
        self.e_karart = e("Kişisel verileri bul ve karart…", self.karartma_sor)
        self.e_sag = e("Sağa döndür", lambda: self.dondur(90), "R")
        self.e_sol = e("Sola döndür", lambda: self.dondur(-90), "Shift+R")
        self.e_180 = e("Baş aşağı çevir", lambda: self.dondur(180), "T")
        self.e_hepsi_sag = e("Bütün sayfaları sağa döndür", lambda: self.dondur(90, True), "Ctrl+Shift+R")
        self.e_hepsi_sol = e("Bütün sayfaları sola döndür", lambda: self.dondur(-90, True))
        self.e_hepsi_180 = e("Bütün sayfaları baş aşağı çevir", lambda: self.dondur(180, True))
        self.e_yon = e("Sayfa yönlerini kendiliğinden düzelt…", self.yonleri_duzelt)
        self.e_sil = e("Sayfayı sil", self.sil, "Del", "Backspace")
        self.e_geri = e("Geri al", self.geri_al, T.Undo)
        self.e_bos = e("Boş sayfaları bul…", self.bos_sayfalar)
        self.e_ayni = e("Aynı sayfaları bul…", self.ayni_sayfalar)
        self.e_iyilestir = e("Görüntüyü iyileştir…", self.iyilestir, "Ctrl+B")
        self.e_foto = e("Fotoğrafı düzelt: kırp ve düzleştir…", self.foto_duzelt, "Ctrl+D")
        self.e_ters = e("Renkleri ters çevir", self._ters_cevir, "I", acik=True)
        self.e_ara = e("Belgede ara", self.arama_ac, T.Find)
        self.e_ara_sonra = e("Sonraki eşleşme", lambda: self._eslesmeye(1), "F3")
        self.e_ara_once = e("Önceki eşleşme", lambda: self._eslesmeye(-1), "Shift+F3")
        self.e_kopya_resim = e("Seçimi resim olarak kopyala", self.resim_kopyala, T.Copy)
        self.e_kopya_yazi = e("Seçimi yazı olarak kopyala", self.yazi_kopyala, "Ctrl+Shift+C")
        self.e_kopya_kaynak = e("Seçimi kaynağıyla kopyala", lambda: self.yazi_kopyala(True), "Ctrl+Alt+C")
        self.e_kopya_dosya = e("Seçimi görsel olarak kaydet…", self.secimi_kaydet)
        self.e_pdf = e("PDF olarak kaydet…", lambda: self.kaydet("PDF"), "Ctrl+Shift+S")
        self.e_tiff = e("TIFF olarak kaydet…", lambda: self.kaydet("TIFF"), T.Save)
        self.e_ayir = e("Seçili sayfaları ayrı kaydet…", lambda: self.kaydet("PDF", True), "Ctrl+E")
        self.e_yazdir = e("Yazdır…", self.yazdir, T.Print)
        self.e_ekle = e("Başka dosyanın sayfalarını ekle…", lambda: self.ekle(sor.dosya_sec(self)), "Ctrl+Shift+O")
        self.e_tekerlek = e("Tekerlekle yakınlaştır", self._tekerlek, acik=True)
        self.e_tekerlek.setChecked(bool(self.p.ayarlar.get("tekerlek_yakinlastirir")))
        self.e_kisayol = e("Kısayollar", lambda: KisayollarPenceresi(self.window(), self._kisayollar).exec(), "F1")
        e("Aracı kapat", self._vazgec, "Esc")

    def _menu(self, *eylemler):
        m = QMenu(self)
        for a in eylemler:
            m.addAction(a) if a else m.addSeparator()
        return m

    def _camlar(self):
        t = self.tuval

        def koy(cam, *ogeler):
            cam.ic.setSpacing(2)
            for o in ogeler:
                if o is None:
                    cam.ic.addSpacing(8)
                elif isinstance(o, tuple):
                    cam.ic.addWidget(SimgeDugme.eylemden(*o))
                else:
                    cam.ic.addWidget(o)

        self.diger = SimgeDugme("diger", "Diğer işlemler", lambda: self._diger_menu.popup(
            self.diger.mapToGlobal(QPoint(0, self.diger.height() + 6))))
        self._diger_menu = self._menu(
            self.e_foto, self.e_karart, None, self.e_ekle, self.e_bos, self.e_ayni, self.e_yon, None, self.e_180, self.e_hepsi_sag, self.e_hepsi_sol, self.e_hepsi_180,
            None, self.e_ters, self.e_tekerlek, self.e_tam, None, self.e_kisayol)
        self._kaydet_menu = self._menu(self.e_pdf, self.e_tiff, self.e_ayir, None, self.e_yazdir)

        self.sayfa_no = QLineEdit("1")
        self.sayfa_no.setFixedWidth(46)
        self.sayfa_no.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sayfa_no.setAccessibleName("Sayfa numarası")
        self.sayfa_no.returnPressed.connect(self._numaraya_git)
        self.toplam = yazi("/ 1", "soluk")
        self.oran = QPushButton("%100")
        self.oran.setObjectName("yalin")
        self.oran.setAutoDefault(False)
        self.oran.setAccessibleName("Yakınlık")
        menu = QMenu(self)
        menu.addActions([self.e_sigdir, self.e_genislik])
        menu.addSeparator()
        for y in (50, 75, 100, 150, 200, 400):
            menu.addAction(f"%{y}", lambda y=y: self._yuzde(y))
        self._oran_menu = menu
        self.oran.setMinimumWidth(58)
        self.oran.clicked.connect(lambda _=False: menu.popup(
            self.oran.mapToGlobal(QPoint(0, -menu.sizeHint().height() - 6))))

        self.aranan = t.aranan = QLineEdit()
        self.aranan.setPlaceholderText("Belgede ara")
        self.aranan.setFixedWidth(230)
        self.aranan.returnPressed.connect(lambda: self._eslesmeye(1))
        self._ara_saat = QTimer(self, singleShot=True, interval=250)
        self._ara_saat.timeout.connect(self._ara)
        self.aranan.textChanged.connect(lambda _: self._ara_saat.start())
        self.bulgu = yazi("", "soluk")
        t.arama.ic.addSpacing(4)
        koy(t.arama, self.aranan, None, self.bulgu, None, ("yukari", self.e_ara_once), ("asagi", self.e_ara_sonra),
            SimgeDugme("carpi", "Aramayı kapat", self.arama_kapat))
        self._isaret_cubugu(koy)
        self._metin_cubugu(koy)

    # ---------------------------------------------------------------- belge
    @property
    def sayfa(self):
        return self.belge.sayfalar[self.sira] if 0 <= self.sira < len(self.belge.sayfalar) else None

    def ac(self, yol, belge=None) -> bool:
        """belge: evrakta daha önce yapılan düzenlemeler"""
        if not self.birak():
            return False
        yeni = belge or Belge()
        if not belge:
            try:
                yeni.ekle(yol)
            except IslemHatasi as e:
                sor.uyar(self.window(), "Evrak açılamadı", str(e))
                return False
        self._sifirla()
        self.belge = yeni
        self.kucukler.sayfalari_ver(yeni.sayfalar, 0)
        self._yenile()
        self.git(0)
        self.acilis_notu = ("Satır ve sayfa sonları UYAP Editör'dekinden biraz farklı olabilir."
                            if uzanti(yol) == ".udf" else "")       # sayfa görünümüne geçilince gösterilir
        self.alan.setFocus()
        return True

    def ekle(self, yollar):
        yollar = [y for y in yollar if os.path.isfile(y)]
        uygun = [y for y in yollar if acilabilir(y)]
        if not self.p.sifre_al(uygun) or not self.metin_bitir():
            return
        eski, hatalar = len(self.belge.sayfalar), []
        for y in uygun:
            try:
                self.belge.ekle(y)
            except IslemHatasi as e:
                hatalar.append(str(e))
        if hatalar:
            sor.uyar(self.window(), "Bazı dosyalar eklenemedi", "\n\n".join(hatalar))
        n = len(self.belge.sayfalar) - eski
        if n:
            self._yapi_degisti(self.belge.sayfalar[eski].kimlik)
            self.p.sonuc(f"{n} sayfa belgenin sonuna eklendi.")
        elif yollar and not hatalar:
            self.p.sonuc("Buraya yalnızca PDF, UDF, TIFF ve görsel eklenebilir.")

    def birak(self) -> bool:
        """Listedeki evrakın düzenlemeleri saklanır; listede olmayanınki kaydedilmediyse sorulur. Bırakılabilecekse True"""
        self.metin_bitir(True)
        return self.p.calismayi_tut(self.belge) or not self.belge.degisti or sor.onayla(
            self.window(), "Değişiklikler kaydedilmedi",
            "Sayfalarda yaptığınız değişiklikleri kaydetmediniz. Açtığınız özgün dosya olduğu gibi duruyor.",
            "Kaydetmeden çık", "Geri dön")

    def kapat(self):
        if self.birak():
            self._sifirla()
            self.kapandi.emit()

    def _sifirla(self):
        self.metin_vazgec()
        self.arama_kapat()
        self.bulucu.birak(unut=True)
        self.cizici.bosalt()
        self.resimci.bosalt()
        self.kucukler.unut()
        self.kucukler.clear()
        self.alan.bosalt()
        self.alan.sigdir = SAYFA
        self.belge, self.sira, self.ayar = Belge(), -1, YOK
        for e in (self.e_buyutec, self.e_sec, self.e_isaretle, self.e_metin, self.e_ters):
            e.setChecked(False)
        if self._iyilestirme:
            self._iyilestirme.close()
            self._iyilestirme.deleteLater()
            self._iyilestirme = None

    def _yenile(self):
        n = len(self.belge.sayfalar)
        self.toplam.setText(f"/ {n}")
        self.sayfa_no.setText(str(self.sira + 1) if n else "")
        for e in (self.e_sag, self.e_sol, self.e_180, self.e_hepsi_sag, self.e_hepsi_sol, self.e_hepsi_180, self.e_sil,
                  self.e_bos, self.e_ayni, self.e_yon, self.e_foto, self.e_iyilestir, self.e_ara, self.e_pdf, self.e_tiff, self.e_ayir,
                  self.e_yazdir, self.e_buyutec, self.e_sec, self.e_isaretle, self.e_metin, self.e_karart, self.e_sigdir, self.e_genislik, self.e_yakin, self.e_uzak):
            e.setEnabled(n > 0)
        self.e_onceki.setEnabled(self.sira > 0)
        self.e_sonraki.setEnabled(self.sira < n - 1)
        self.e_geri.setEnabled(self.belge.geri_alinabilir())
        self.basligi_yaz()
        self.tuval.yerlestir()

    def basligi_yaz(self):
        ad = os.path.basename(self.belge.dosyalar[0]) if self.belge.dosyalar else ""
        self.p.baslik_yaz(ad and ad + (" (kaydedilmedi)" if self.belge.degisti else ""))

    # ---------------------------------------------------------------- gezinme
    def git(self, sira, kaydir="bas"):
        n = len(self.belge.sayfalar)
        if not n:
            return
        sira = max(0, min(n - 1, sira))
        if sira != self.sira and not self.metin_bitir():
            return
        if sira != self.sira or self.alan.resim is None:
            self.sira = sira
            self._goster(kaydir)
        self.sayfa_no.setText(str(self.sira + 1))

    def _numaraya_git(self):
        if self.sayfa_no.text().strip().isdecimal():
            self.git(int(self.sayfa_no.text()) - 1)
        self.sayfa_no.setText(str(self.sira + 1))
        self.alan.setFocus()

    def _goster(self, kaydir="bas", yeri_koru=False):
        s = self.sayfa
        self.kucukler.gecerli_yap(self.sira)
        self.e_onceki.setEnabled(self.sira > 0)
        self.e_sonraki.setEnabled(self.sira < len(self.belge.sayfalar) - 1)
        c = self.cizici.al(s, self.ayar)
        self._kaydir = "koru" if yeri_koru else kaydir
        if c:
            self.alan.goster(c.goster(self.ters), c.dpi, kaydir, yeri_koru)
            self._isaretleri_goster()
            self._vurgula()
        else:
            self.alan.isaretleri_ver([])
            self.alan.ileti("Sayfa açılıyor…")
            self.cizici.iste(s, self.ayar, 10)
        for i in (self.sira + 1, self.sira - 1):
            if 0 <= i < len(self.belge.sayfalar):
                self.cizici.iste(self.belge.sayfalar[i], self.ayar)

    def _cizildi(self, anahtar):
        s = self.sayfa
        if s and anahtar == self.cizici.anahtar(s, self.ayar):
            c = self.cizici.al(s, self.ayar)
            if c:
                self.alan.goster(c.goster(self.ters), c.dpi, self._kaydir, self._kaydir == "koru")
                self._isaretleri_goster()
                self._vurgula()

    def _cizilemedi(self, anahtar, hata):
        if self.sayfa and anahtar == self.cizici.anahtar(self.sayfa, self.ayar):
            self.alan.bosalt()
            self.alan.ileti(hata)

    def _kucukleri_iste(self):
        for i in self.kucukler.gorunen_siralar():
            if i < len(self.belge.sayfalar) and not self.kucukler.var(self.belge.sayfalar[i]):
                self.resimci.iste(self.belge.sayfalar[i])

    def _kucuk_hazir(self, kimlik, q):
        i = self.belge.sira(kimlik)
        if i >= 0:
            self.kucukler.resim_ver(self.belge.sayfalar[i], q)

    def _yuzde(self, y):
        self.alan.sigdir = None
        self.alan.oran_ver(y / 100 / self.alan.birim, self.alan.viewport().rect().center())

    def _tam_ekran(self):
        w = self.window()
        w.showNormal() if w.isFullScreen() else w.showFullScreen()

    def _sec_araci(self, acik):
        if acik:
            self.e_isaretle.setChecked(False)
            self.e_metin.setChecked(False)
        self.alan.secim_araci(acik)

    def _tekerlek(self, acik):
        self.alan.tekerlek_yakinlastirir = acik
        self.p.ayar("tekerlek_yakinlastirir", acik)

    def _ters_cevir(self, acik):
        if acik:
            self.e_metin.setChecked(False)
        self.ters = acik
        if self.sayfa:
            self._goster(yeri_koru=True)

    def _vazgec(self):
        """Esc: en üstteki aracı kapatır, belgeyi kapatmaz"""
        if self.tuval.arama.isVisible():
            self.arama_kapat()
        elif self.alan.secim is not None:
            self.alan.secimi_kaldir()
        elif self.e_isaretle.isChecked():
            self.e_isaretle.setChecked(False)
        elif self.e_metin.isChecked():
            self._metinden_cik()
        elif self.e_buyutec.isChecked() or self.e_sec.isChecked():
            self.e_buyutec.setChecked(False)
            self.e_sec.setChecked(False)
        elif getattr(self.p, "duzenlemede", False):
            self.p.duzenle(False)
        elif self.window().isFullScreen():
            self.window().showNormal()

    # ---------------------------------------------------------------- sayfa işlemleri
    def _secili(self):
        """Izgarada seçilenler; tek sayfaya bakılırken yalnızca o sayfa"""
        s = [] if self.tuval.izgara.isHidden() else self.kucukler.secili_siralar()
        return s or ([self.sira] if self.sayfa else [])

    def dondur(self, derece, hepsi=False):
        self._dondur({i: derece for i in (range(len(self.belge.sayfalar)) if hepsi else self._secili())})

    def _dondur(self, dereceler):
        if not dereceler or not self.metin_bitir():
            return
        self.belge.dondur(dereceler)
        for i in dereceler:
            self.kucukler.tazele(self.belge.sayfalar[i])
        if self.sira in dereceler:
            self._goster()
        self._yenile()
        self._kelimeleri_iste()
        self._ara()

    def sil(self, siralar=None):
        siralar = siralar or self._secili()
        if not siralar or not self.metin_bitir():
            return
        if len(siralar) == len(self.belge.sayfalar):
            self.p.sonuc("Belgede en az bir sayfa kalmalı.")
            return
        kalan = [i for i in range(len(self.belge.sayfalar)) if i not in siralar]
        yeni = next((i for i in kalan if i >= self.sira), kalan[-1])
        kimlik = self.belge.sayfalar[yeni].kimlik
        self.belge.sil(siralar)
        self._yapi_degisti(kimlik)
        self.p.sonuc(f"{len(siralar)} sayfa silindi. Geri alabilirsiniz.")

    def geri_al(self):
        if self._yazan:
            self._yazan.document().undo() if self._yazan.document().isUndoAvailable() else self.metin_vazgec()
            return
        def yer():
            return self.sayfa and (self.sayfa.asil, self.sayfa.asil_no)
        kimlik, eski = self.sayfa.kimlik if self.sayfa else None, yer()
        self.belge.geri_al()
        self._yapi_degisti(kimlik, yeri_koru=self.sira < len(self.belge.sayfalar) and yer() == eski)

    def _siralandi(self, kimlikler):
        if not self.sayfa or set(kimlikler) != {s.kimlik for s in self.belge.sayfalar}:
            return                      # belge bu arada kapandı
        self.metin_bitir(True)
        kimlik = self.sayfa.kimlik
        self.belge.sirala(kimlikler)
        self._yapi_degisti(kimlik)

    def _yapi_degisti(self, kimlik, yeri_koru=False):
        """Sayfaların sayısı ya da sırası değişti; kimlik: gösterilecek sayfa"""
        i = self.belge.sira(kimlik)
        self.sira = i if i >= 0 else min(max(self.sira, 0), len(self.belge.sayfalar) - 1)
        self.kucukler.sayfalari_ver(self.belge.sayfalar, self.sira)
        self._goster(yeri_koru=yeri_koru)
        self._isaret_yaz()
        self._yenile()
        self._kelimeleri_iste()
        self._ara()

    def _is(self, ad, islev, tamam):
        if not self.p.isler.baslat(ad, islev, tamam):
            self.p.sonuc("Önce süren işlemin bitmesini bekleyin.")

    def bos_sayfalar(self):
        belge, sayfalar = self.belge, list(self.belge.sayfalar)

        def ara(ilerleme):
            boslar = []
            for i, s in enumerate(sayfalar):
                ilerleme(i, len(sayfalar))
                if goruntu.murekkep_orani(goruntu.sayfa_yukle(s.kaynak, s.kare)[0]) < goruntu.BOS_SAYFA_ORANI:
                    boslar.append(s.kimlik)
            return boslar

        def tamam(kimlikler):
            siralar = [i for i in map(belge.sira, kimlikler) if i >= 0]
            if belge is not self.belge:
                return
            if not siralar:
                self.p.sonuc("Boş sayfa bulunamadı.")
                return
            self.kucukler.sirala_sec(siralar)
            if len(siralar) == len(belge.sayfalar):
                self.p.sonuc("Bütün sayfalar boş görünüyor.")
            elif sor.onayla(self.window(), f"{len(siralar)} boş sayfa bulundu",
                            "Boş görünen sayfalar: " + ", ".join(str(i + 1) for i in siralar)
                            + "\n\nSilmeden önce seçili sayfalara bakabilirsiniz. Silme geri alınabilir.",
                            "Sil", "Silme"):
                self.sil(siralar) if len(siralar) > 1 else self._tek_sil(siralar[0])
        self._is("Boş sayfalar aranıyor", ara, tamam)

    def ayni_sayfalar(self):
        belge, sayfalar = self.belge, [dataclasses.replace(s) for s in self.belge.sayfalar]

        def ara(ilerleme):
            def kucuk(i):
                s = sayfalar[i]
                return goruntu.dondur(goruntu.kucuk_resim(s.kaynak, s.kare, 560, 560), s.donus)

            def resim(i):
                img = kucuk(i).convert("RGB")
                img.thumbnail((210, 297))
                return img
            return [(i, j, kesin, resim(j), resim(i)) for i, j, kesin in ayni_sayfa.bul(
                sayfalar, lambda n, toplam: ilerleme(min(n, toplam - 1), toplam))]

        def tamam(bulunan):
            if belge is not self.belge or [s.kimlik for s in belge.sayfalar] != [s.kimlik for s in sayfalar]:
                return
            if not bulunan:
                self.p.sonuc("Aynı sayfa bulunamadı.")
                return
            w = AyniSayfaPenceresi(self.window(), bulunan)
            if w.exec():
                self.kucukler.sirala_sec(w.secim)
                self.sil(list(w.secim)) if len(w.secim) > 1 else self._tek_sil(w.secim[0])
        self._is("Aynı sayfalar aranıyor", ara, tamam)

    def yeri_goster(self, yol, no, metin) -> None:
        """Açık belgede, yol dosyasından gelen no'lu sayfayı açar ve metni sayfada vurgular"""
        i = next((i for i, s in enumerate(self.belge.sayfalar) if s.asil == yol and s.asil_no == no), None)
        if i is None:
            self.p.sonuc("Bu sayfayı belgeden çıkarmışsınız.")
            return
        self.git(i)
        self.aranan.setText(metin)
        self._gidilen = metin           # zaten o sayfadayız
        self.arama_ac()

    def _tek_sil(self, i):
        self.git(i)
        self.kucukler.sirala_sec([i])
        self.sil([i])

    def foto_duzelt(self):
        """Seçili sayfaların köşeleri sırayla sorulur, hepsi tek adımda uygulanır."""
        if self.p.isler.calisiyor:              # köşeler boşuna seçilmesin
            self.p.sonuc("Önce süren işlemin bitmesini bekleyin.")
            return
        belge = self.belge
        isler = [(i, belge.sayfalar[i]) for i in self._secili()]
        if any(yazi_tanima.yazisi_var(s.kaynak, s.kare) for _, s in isler):
            self.p.sonuc("Bu araç fotoğraf ve taranmış sayfa içindir; seçtiğiniz sayfada zaten düzgün yazı var.")
            return
        if any(s.isaretler for _, s in isler):
            self.p.sonuc("Bu sayfada işaret var. Önce fotoğrafı düzeltin, sonra işaretleyin.")
            return
        secimler, kip = {}, 0
        for n, (i, s) in enumerate(isler, 1):
            try:
                img = goruntu.dondur(goruntu.sayfa_yukle(s.kaynak, s.kare)[0], s.donus)
            except IslemHatasi as h:
                sor.uyar(self.window(), "Sayfa okunamadı", str(h))
                return
            w = FotoPenceresi(self.window(), img, f" ({n}/{len(isler)})" if len(isler) > 1 else "", kip)
            if not w.exec():
                return
            secimler[i] = s, s.donus, *w.secim
            kip = KIPLER.index(w.secim[1])

        def duzelt(ilerleme):
            sonuc = {}
            for n, (i, (s, donus, koseler, kip)) in enumerate(secimler.items()):
                ilerleme(n, len(secimler))
                sonuc[i] = foto.duzelt(goruntu.dondur(goruntu.sayfa_yukle(s.kaynak, s.kare)[0], donus), koseler, kip)
            return sonuc

        def tamam(sonuc):
            if belge is not self.belge or any(
                    i >= len(belge.sayfalar) or belge.sayfalar[i] is not s or s.isaretler or s.donus != donus
                    for i, (s, donus, *_) in secimler.items()):
                return
            yeni = belge.degistir(sonuc)
            self._yapi_degisti(yeni[0].kimlik)
            self.p.sonuc("Fotoğraf düzeltildi. Geri alabilirsiniz." if len(yeni) == 1
                         else f"{len(yeni)} fotoğraf düzeltildi. Geri alabilirsiniz.")
        self._is("Fotoğraf düzeltiliyor", duzelt, tamam)

    def yonleri_duzelt(self):
        if not yazi_tanima.tanima_var():
            self.p.sonuc(DIL_YOK)
            return
        belge, sayfalar = self.belge, [(s, s.donus) for s in self.belge.sayfalar]

        def tamam(sonuc):
            if belge is self.belge:
                # Bu sırada silinen ya da elle döndürülen sayfaya dokunulmaz
                donusler = {belge.sira(s.kimlik): sonuc[s.kimlik] for s, donus in sayfalar
                            if s.kimlik in sonuc and s.donus == donus and belge.sira(s.kimlik) >= 0}
                self._dondur(donusler)
                self.p.sonuc(f"{len(donusler)} sayfanın yönü düzeltildi. Geri alabilirsiniz." if donusler
                             else "Yönü yanlış sayfa bulunamadı.")
        self._is("Sayfa yönleri inceleniyor", lambda ilerleme: yazi_tanima.yonleri_bul(sayfalar, ilerleme), tamam)

    def iyilestir(self):
        if self._iyilestirme is None:
            self._iyilestirme = IyilestirmePenceresi(self.window(), self.ayar)
            self._iyilestirme.degisti.connect(self.ayar_ver)
        self._iyilestirme.show()
        self._iyilestirme.raise_()

    def ayar_ver(self, ayar):
        if ayar != self.ayar and self.sayfa:
            self.ayar = ayar
            self._goster(yeri_koru=True)

    # ---------------------------------------------------------------- seçim
    def _secim_menusu(self, yer):
        self._menu(self.e_kopya_yazi, self.e_kopya_kaynak, self.e_kopya_resim, self.e_kopya_dosya).popup(yer + QPoint(8, 8))

    def _kesit(self):
        """Seçili alan: (görüntü, dpi, kutu)"""
        r = self.alan.secim
        c = self.cizici.al(self.sayfa, self.ayar) if self.sayfa else None
        if r is None or c is None:
            self.p.sonuc("Önce “Alan seç” aracıyla sayfada bir alan seçin.")
            return None
        kutu = tuple(int(v) for v in (r.left(), r.top(), r.right(), r.bottom()))
        s = self.sayfa
        return isaret.resme_bas(c.img, s.isaretler, s.donus, c.dpi).crop(kutu), c.dpi, kutu

    def resim_kopyala(self):
        k = self._kesit()
        if k:
            QGuiApplication.clipboard().setImage(qresim(k[0]))
            self.p.sonuc("Seçili alan resim olarak kopyalandı.")

    def yazi_kopyala(self, kaynakli=False):
        """kaynakli: “…” (Bilirkişi raporu, s. 12). Sayfa numarası asıl dosyadakidir."""
        k = self._kesit()
        if not k:
            return
        img, dpi, kutu = k
        s = self.sayfa

        def kopyala(metin):
            if metin and kaynakli:
                ad = os.path.splitext(os.path.basename(s.asil))[0]
                metin = yazi_tanima.alinti(metin, ad, s.asil_no)
            if metin:
                QGuiApplication.clipboard().setText(metin)
            self.p.sonuc("Alıntı kaynağıyla kopyalandı." if metin and kaynakli else "Seçili yazı kopyalandı." if metin else "Seçili alanda yazı bulunamadı.")
        kelimeler = self.bulucu.kelimeler(s)
        if kelimeler is None and yazi_tanima.yazisi_var(s.kaynak, s.kare):
            kelimeler = yazi_tanima.pdf_kelimeleri(s.kaynak, s.kare, dpi, s.donus)
        if kelimeler is not None:
            kopyala(yazi_tanima.kutudaki_metin(kelimeler, kutu))
        elif not yazi_tanima.tanima_var():
            self.p.sonuc(DIL_YOK)
        else:
            self._is("Yazı okunuyor", lambda _: yazi_tanima.kutudaki_metin(
                yazi_tanima.tani(img, dpi), (0, 0, img.width, img.height)), kopyala)

    def secimi_kaydet(self):
        k = self._kesit()
        if not k:
            return
        kok = os.path.splitext(self.sayfa.asil)[0]
        yol = sor.kaydet_yeri(self.window(), "Seçimi kaydet", f"{kok} s{self.sira + 1} alan.png", ("PNG", ".png"))
        if yol:
            try:
                k[0].save(yol, dpi=(k[1], k[1]))
            except OSError:
                sor.uyar(self.window(), "Kaydedilemedi", "Bu klasöre dosya yazılamıyor. Başka bir yer seçin.")
                return
            self.p.sonuc("Seçim görsel olarak kaydedildi.", yol)

    # ---------------------------------------------------------------- arama
    def arama_ac(self):
        if getattr(self.p, "duzenlemede", False):       # bulunan yer ızgaranın arkasında kalmasın
            self.p.duzenle(False)
        self.e_isaretle.setChecked(False)
        self.e_metin.setChecked(False)
        self.tuval.arama.show()
        self.tuval.yerlestir()
        self.aranan.setFocus()
        self.aranan.selectAll()
        self._kelimeleri_iste()
        self._ara()

    def arama_kapat(self):
        self.tuval.arama.hide()
        self.tuval.yerlestir()
        self.bulucu.birak()
        self._eslesmeler, self._eslesme, self._gidilen = [], -1, ""
        self.alan.vurgula([])
        self.alan.setFocus()

    def _kelimeleri_iste(self):
        if not self.tuval.arama.isHidden() and self.belge.sayfalar:
            i = max(0, self.sira)
            self.bulucu.birak()
            self.bulucu.bak(self.belge.sayfalar[i:] + self.belge.sayfalar[:i])       # önce bakılan sayfa

    def _kelime_bulundu(self, _):
        if not self.tuval.arama.isHidden():
            self._ara_saat.start() if self.aranan.text().strip() else self._bulgu_yaz()

    def _ara(self):
        if self.tuval.arama.isHidden():
            return
        onceki = self._eslesmeler[self._eslesme] if self._eslesme >= 0 else None
        sorgu = self.aranan.text()
        self._eslesmeler = [(s.kimlik, kutular) for s in self.belge.sayfalar
                            for kutular in yazi_tanima.ara(self.bulucu.kelimeler(s) or [], sorgu)]
        if onceki in self._eslesmeler and self.belge.sira(onceki[0]) == self.sira:
            self._eslesme = self._eslesmeler.index(onceki)
        elif self._eslesmeler:
            self._eslesme = next((i for i, (k, _) in enumerate(self._eslesmeler) if self.belge.sira(k) >= self.sira), 0)
            # Yeni aranan yazıda ilk sonuca götürür; sayfa döndürünce ya da okuma sürerken yer değiştirmez
            if sorgu != self._gidilen:
                self._gidilen = sorgu
                self._eslesmeyi_goster()
        else:
            self._eslesme = -1
        self._bulgu_yaz()
        self._vurgula()

    def _bulgu_yaz(self):
        sayfalar = self.belge.sayfalar
        bakilan = sum(map(self.bulucu.bakildi, sayfalar))
        okunamayan = sum(self.bulucu.bakildi(s) and self.bulucu.kelimeler(s) is None for s in sayfalar)
        metin = ""
        if self.aranan.text().strip():
            metin = f"{self._eslesme + 1} / {len(self._eslesmeler)}" if self._eslesmeler else "Bulunamadı"
        if bakilan < len(sayfalar):
            metin += f"  {bakilan} / {len(sayfalar)} sayfa okundu"
        elif okunamayan:
            metin += f"  {okunamayan} taranmış sayfa okunamadı"
        self.bulgu.setText(metin.strip())
        self.bulgu.setToolTip(DIL_YOK if okunamayan and not yazi_tanima.tanima_var() else "")
        self.tuval.yerlestir()

    def _eslesmeye(self, yon):
        if self.tuval.arama.isHidden():
            self.arama_ac()
        elif self._eslesmeler:
            self._eslesme = (self._eslesme + yon) % len(self._eslesmeler)
            self._eslesmeyi_goster()
            self._bulgu_yaz()
        else:
            self._ara()

    def _eslesmeyi_goster(self):
        self.git(self.belge.sira(self._eslesmeler[self._eslesme][0]))
        self._vurgula()

    def _vurgula(self):
        if self.tuval.arama.isHidden() or not self.sayfa:
            return
        k = self.sayfa.kimlik
        gecerli = self._eslesmeler[self._eslesme] if self._eslesme >= 0 else (None, [])
        self.alan.vurgula([kutu for kimlik, kutular in self._eslesmeler if kimlik == k for kutu in kutular],
                          gecerli[1] if gecerli[0] == k else [])

    # ---------------------------------------------------------------- kaydetme
    def kaydet(self, tur, yalniz_secili=False):
        belge = self.belge
        if not belge.sayfalar or not self.metin_bitir():
            return
        if self.p.isler.calisiyor:
            self.p.sonuc("Önce süren işlemin bitmesini bekleyin.")
            return
        imzali = any(eimza_bilgisi_al(y)["durum"] != "yok" for y in {s.asil for s in belge.sayfalar})
        w = KaydetPenceresi(self.window(), tur, len(belge.sayfalar), self._secili(), self.sira, self.p.ayarlar,
                            self.ayar != YOK, yazi_tanima.tanima_var(), imzali, yalniz_secili,
                            self.karartilacak(belge.sayfalar))
        if not w.exec():
            return
        c = w.secim
        self.p.ayar(f"kayit_{tur.lower()}", c["kalite"])
        if c["kalite"] == SIGDIR:
            self.p.ayar("kayit_sinir", c["sinir_mb"])
        if w.tani:
            self.p.ayar("kayit_ocr", c["taninsin"])
        hepsi = len(c["siralar"]) == len(belge.sayfalar)
        uz = ".pdf" if tur == "PDF" else ".tif"
        kok = os.path.splitext(belge.dosyalar[0])[0]
        karartma = self.karartilacak(belge.sayfalar[i] for i in c["siralar"])
        if karartma:
            kok = self.karartilmis_ad(kok)
        onerilen = kok + ("" if hepsi else " seçili sayfalar") + uz
        if os.path.exists(onerilen):
            onerilen = kok + (" düzenlenmiş" if hepsi else " seçili sayfalar 2") + uz
        hedef = sor.kaydet_yeri(self.window(), f"{tur} olarak kaydet", onerilen, (tur, uz))
        if not hedef:
            return
        # Kayıt sürerken belge değiştirilebilsin diye sayfaların kopyası verilir
        sayfalar = [dataclasses.replace(belge.sayfalar[i]) for i in c["siralar"]]
        durum = [(s.kimlik, s.donus, s.isaretler) for s in belge.sayfalar]
        ayar = self.ayar if c["iyilestir"] else YOK

        def yap(ilerleme):
            if tur == "TIFF":
                return aktar.tiff_yaz(hedef, sayfalar, ayar, c["kalite"], ilerleme)
            if c["kalite"] == SIGDIR:
                return aktar.pdf_sigdir(hedef, sayfalar, int(c["sinir_mb"] * 1024 * 1024), ayar, c["taninsin"], ilerleme)
            return aktar.pdf_yaz(hedef, sayfalar, ayar, c["kalite"], c["taninsin"], ilerleme)

        def tamam(r):
            if belge is self.belge and hepsi and durum == [(s.kimlik, s.donus, s.isaretler) for s in belge.sayfalar]:
                belge.kaydedildi()
                self._yenile()
            self.p.sonuc(f"{r['sayfa']} sayfa kaydedildi, {boyut_yaz(r['boyut'])}."
                         + (" Paylaşmadan önce karartılan sayfalara bakın." if karartma else ""), hedef)
            if r["okunamayan"]:
                sor.uyar(self.window(), "Bazı sayfalar aranabilir olmadı",
                         f"Dosya kaydedildi; {r['okunamayan']} sayfadaki yazı okunamadı.")
            if not r["sigdi"]:
                sor.uyar(self.window(), "Dosya istediğiniz boyuta sığmadı",
                         f"En küçük hali {boyut_yaz(r['boyut'])} oldu ve kaydedildi. "
                         "“Boyuta göre böl” işlemiyle parçalara ayırabilirsiniz.")
        self._is("Kaydediliyor", yap, tamam)

    # ---------------------------------------------------------------- yazdırma
    def yazdir(self):
        if not self.metin_bitir():
            return
        belge, n = self.belge, len(self.belge.sayfalar)
        if not n:
            return
        yazici, siralar = QPrinter(QPrinter.PrinterMode.HighResolution), [0]
        if sys.platform == "win32":
            # Windows 11'in penceresi “1-2,5” önerir ama Qt tek aralık kabul ettiğinden hata verir; sayfalar burada sorulur
            if n > 1:
                w = YazdirPenceresi(self.window(), n, self._secili(), self.sira)
                if not w.exec():
                    return
                siralar = w.secim
            w = QPrintDialog(yazici, self.window())
            w.setOptions(QAbstractPrintDialog.PrintDialogOption.PrintToFile)
            if w.exec() and belge is self.belge:
                self.sayfalari_bas(yazici, siralar)
            return
        w = QPrintDialog(yazici, self.window())
        w.setMinMax(1, n)
        O, R = QAbstractPrintDialog.PrintDialogOption, QPrinter.PrintRange
        w.setOptions(O.PrintPageRange | O.PrintCurrentPage | O.PrintSelection | O.PrintToFile)
        if not w.exec() or belge is not self.belge:
            return
        siralar = {R.PageRange: range(yazici.fromPage() - 1, yazici.toPage()), R.CurrentPage: [self.sira],
                   R.Selection: self._secili()}.get(yazici.printRange(), range(n))
        self.sayfalari_bas(yazici, list(siralar))

    def sayfalari_bas(self, yazici, siralar):
        bilgi = QProgressDialog("Yazdırılıyor…", "İptal", 0, len(siralar), self.window())
        bilgi.setWindowModality(Qt.WindowModality.WindowModal)
        p = QPainter()
        if not p.begin(yazici):
            bilgi.close()
            sor.uyar(self.window(), "Yazdırılamadı", "Yazdırma iptal edildi ya da yazıcıya ulaşılamadı.")
            return
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        sayfalar, ayar, iptal = [self.belge.sayfalar[i] for i in siralar], self.ayar, False
        try:
            for i, s in enumerate(sayfalar):
                bilgi.setValue(i)
                QGuiApplication.processEvents()
                if bilgi.wasCanceled():
                    iptal = True
                    yazici.abort()              # yazıcıya giden sayfalar da basılmasın
                    break
                if i:
                    yazici.newPage()
                img, dpi = goruntu.sayfa_yukle(s.kaynak, s.kare, 300)
                img = goruntu.iyilestir(goruntu.dondur(img, s.donus), ayar)
                q = qresim(isaret.resme_bas(img, s.isaretler, s.donus, dpi))
                kagit = p.viewport()
                if (q.width() > q.height()) != (kagit.width() > kagit.height()):
                    q = q.transformed(QTransform().rotate(90))
                yer = QRect(QPoint(), q.size().scaled(kagit.size(), Qt.AspectRatioMode.KeepAspectRatio))
                yer.moveCenter(kagit.center())
                p.drawImage(yer, q)
        except IslemHatasi as e:
            sor.uyar(self.window(), "Yazdırma yarıda kaldı", str(e))
        finally:
            p.end()
            bilgi.close()
        if iptal and yazici.outputFileName():       # dosyaya yazdırmada yarım belge kalmasın
            with contextlib.suppress(OSError):
                os.remove(yazici.outputFileName())
