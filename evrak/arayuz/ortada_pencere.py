"""Ana pencerenin yerleşimi: evrak ortada, işlemler solda, liste sağda. Yerleşim PdfCraft'tan esinlenildi (kodu kullanılmadı):

  belge sekmeleri                                      yardım, ayarlar
  Menü | Tümü, Düzenle…                 İşlem ara       geri al, kaydet, yazdır
  işlemler | bilgi şeridi, sayfa ve yüzen araçları | evrak listesi | dar sütun

İşlemlerin kendisi Pencere'de ve sekmeler.py'dedir; burada yalnızca yerleşim ve evrakın kendiliğinden açılması vardır.
gorunum: 0 → sahne (ileti, birleştirme seçenekleri, Ayarlar, rehber), 1 → evrakın sayfaları ya da sayfa ızgarası"""
import os
import sys

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, QTimer, Qt
from PySide6.QtGui import QFont, QFontMetrics, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QHBoxLayout, QMenu, QScrollArea, QSizePolicy, QSplitter, QVBoxLayout,
                               QWidget)

from ..cekirdek import goruntu
from ..cekirdek.belge import Belge
from ..cekirdek.ortak import IslemHatasi, sifre_gerekli, uzanti
from . import sor, tema
from .belge_sekmeleri import BelgeSekmeleri, baslik_yazisini_gizle
from .cam import Kapsul, SimgeDugme, simge_ciz
from .goruntuleyici import acilabilir
from .islem_ara import Islem, IslemAra
from .liste import IMZA
from .parcalar import dugme, yazi
from .pencere import Pencere
from .sekmeler import SIMGELER

PDF = (".pdf",)
KARTLAR = {"Evrakları birleştir": 0, "Sıkıştır": 1, "Boyuta göre böl": 2}         # BirlestirSekmesi.kartlar içindeki yeri
# Soldaki işlemler, üstteki sekmelere göre. Seçili evraka uymayan işlem hiç görünmez.
DUZENLE, BIRLESTIR, METIN = "Sayfaları düzenle", "Evrakları birleştir", "Metni düzenle"
IYILESTIR, FOTO = "Görüntüyü iyileştir", "Fotoğrafı düzelt"          # açık sayfada çalışanlar
TUMU = "Tümü"
SATIRLAR = (
    ("Düzenle", (METIN, DUZENLE, "Boş sayfaları temizle", "Aynı sayfaları bul", IYILESTIR, FOTO, "Sayfa numarası", "Ek kapağı",
                 "Filigran")),
    ("Birleştir ve böl", (BIRLESTIR, "Sayfa aralığını ayır", "Her sayfayı ayrı dosya yap", "Boyuta göre böl", "Sıkıştır")),
    ("Dönüştür", ("PDF'ten UDF'e", "PDF'ten Word'e", "UDF'den PDF'e", "UDF'den Word'e", "Word'den UDF'e", "Word'den PDF'e",
                  "Yazıyı çıkar", "Tarih ve tutar listesi")),
    ("Gizlilik ve imza", ("Karartma", "Gizli bilgileri temizle", "PDF'e şifre koy", "PDF şifresini kaldır", "e-İmza bilgisi",
                          "Aslı Gibidir kaşesi")))
SIMGE = {**SIMGELER, METIN: "metin_duzenle", DUZENLE: "tek_tek", BIRLESTIR: "birlestir", IYILESTIR: "iyilestir", FOTO: "kirp",
         "Her sayfayı ayrı dosya yap": "evrak", "Sıkıştır": "sikistir", "Boyuta göre böl": "bol"}
# ⌘K aramasında adından başka hangi sözlerle bulunur
ANAHTAR = {METIN: "yazı değiştir düzelt paragraf word",
           DUZENLE: "sırala döndür sil taşı", BIRLESTIR: "sayfa numarası ek listesi ek kapağı delil listesi",
           IYILESTIR: "parlaklık kontrast taranmış", FOTO: "kırp düzleştir", "Sıkıştır": "boyut mb azalt", "Boyuta göre böl": "parça mb uyap sınır", "Karartma": "kvkk kişisel veri tc iban telefon gizle",
           "Yazıyı çıkar": "ocr metin metni görüntüle tanı kopyala taranmış", "PDF'e şifre koy": "parola kilitle", "Filigran": "taslaktır yazı",
           "Sayfa numarası": "numarala ek damga", "Ek kapağı": "kapak sayfası ek numarası",
           "PDF şifresini kaldır": "parola kilit aç", "Gizli bilgileri temizle": "metaveri yazar adı", "Aslı Gibidir kaşesi": "onay mühür",
           "e-İmza bilgisi": "imzalayan", "Aynı sayfaları bul": "çift tekrar", "Tarih ve tutar listesi": "para döküm"}
DUZENLEMEDE = ("Sayfaları görüntüle ve düzenle", "Sayfa döndür")       # “Düzenle” bunların yerini tutar


class Satir(QAbstractButton):
    """Soldaki işlem satırı: simge ve ad"""

    def __init__(self, simge, ad, islev):
        super().__init__()
        self.simge, self.acik = simge, False
        self.setText(ad)
        self.setAccessibleName(ad)
        self.setFixedHeight(36)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(lambda _=False: islev())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.acik:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(tema.renk("secili"))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        elif self.isEnabled() and (self.underMouse() or self.isDown() or self.hasFocus()):
            p.setPen(tema.renk("vurgu") if self.hasFocus() else Qt.PenStyle.NoPen)
            p.setBrush(tema.renk("cizgi" if self.isDown() else "yuzey2"))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
        ad = "yazi" if self.isEnabled() else "pasif"
        simge_ciz(p, self.simge, QRectF(10, 9, 18, 18), tema.simge_rengi(self.simge) if self.isEnabled() else tema.renk("pasif"))
        p.setPen(tema.renk(ad))
        p.drawText(self.rect().adjusted(40, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())


class Sekme(QAbstractButton):
    """Üst çubuktaki sekme; seçilenin altı çizilidir"""

    def __init__(self, ad):
        super().__init__()
        self.setText(ad)
        self.setAccessibleName(ad)
        self.setCheckable(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.kalin = QFont(self.font())
        self.kalin.setWeight(QFont.Weight.DemiBold)
        self.setFixedSize(QFontMetrics(self.kalin).horizontalAdvance(ad) + 24, 48)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setFont(self.kalin if self.isChecked() else self.font())
        p.setOpacity(1 if self.isEnabled() else 0.65)
        p.setPen(tema.renk("pasif" if not self.isEnabled() else "yazi" if self.isChecked() or self.underMouse() else "soluk"))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())
        if self.isChecked():
            p.fillRect(QRectF(12, self.height() - 2, self.width() - 24, 2), tema.renk("yazi" if self.isEnabled() else "pasif"))
        if self.hasFocus():
            p.setPen(tema.renk("vurgu"))
            p.drawRoundedRect(QRectF(4.5, 9.5, self.width() - 9, 29), 7, 7)


class AraDugmesi(QAbstractButton):
    """Arama kutusu gibi görünen düğme; basınca ⌘K araması açılır"""

    def __init__(self, tus, islev):
        super().__init__()
        self.tus = tus
        self.setText("İşlem ara")
        self.setAccessibleName("İşlem ara")
        self.setToolTip(f"Bütün işlemlerde ara ({tus})")
        self.setFixedHeight(34)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(lambda _=False: islev())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(tema.renk("vurgu" if self.hasFocus() else "kenar"))
        p.setBrush(tema.renk("yuzey2") if self.underMouse() else Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 17, 17)
        simge_ciz(p, "ara", QRectF(12, 9, 16, 16), tema.renk("soluk"))
        p.setPen(tema.renk("soluk"))
        p.drawText(self.rect().adjusted(35, 0, -8, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        if self.width() >= 35 + self.fontMetrics().horizontalAdvance(self.text() + self.tus) + 22:
            p.drawText(self.rect().adjusted(0, 0, -13, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, self.tus)


class Ileti(QScrollArea):
    """Ortada gösterilecek sayfa yokken: ne olduğu ve yapılabilecek tek iş"""

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        govde = QWidget()
        govde.setObjectName("govde")
        d = QVBoxLayout(govde)
        d.setSpacing(8)
        self.baslik, self.metin = yazi("", "sayfa_basligi", True), yazi("", "soluk", True)
        self.dugme = dugme("", lambda: self._islev(), ana=True)
        self._islev = None
        d.addStretch(1)
        for w in (self.baslik, self.metin):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d.addWidget(w)
        d.addSpacing(10)
        d.addWidget(self.dugme, 0, Qt.AlignmentFlag.AlignCenter)
        d.addStretch(1)
        self.setWidget(govde)

    def yaz(self, baslik, metin="", dugme_adi="", islev=None):
        self.baslik.setText(baslik)
        self.metin.setText(metin)
        self.dugme.setText(dugme_adi)
        self.dugme.setVisible(bool(dugme_adi))
        self._islev = islev


class OrtadaPencere(Pencere):
    def __init__(self):
        self._hazir = False
        self._kart = None               # ortada açık seçenek kartının sırası
        self._bakilan = None            # ortaya en son getirilen seçim
        self.duzenlemede = False
        self._panel_acik = self._liste_acik = True
        self._kapatilan = None          # bilgi şeridi kapatılan (evrak, konu)
        super().__init__()
        self._onizle_saat = QTimer(self, singleShot=True, interval=0)
        self._onizle_saat.timeout.connect(self._onizle)
        g, t = self.goruntuleyici, self.goruntuleyici.tuval

        self.sol = self._liste_paneli()
        self._izgara()
        self.panel, self.belge_seridi, self.cubuk_ust = self._panel(), self._belge_seridi(), self._ust_cubuk()
        self.sutun, self.serit = self._sutun(), self._serit()
        t.palet = self._palet()
        ortadaki = QWidget()
        d = QVBoxLayout(ortadaki)
        d.setContentsMargins(0, 0, 0, 0)
        d.setSpacing(0)
        d.addWidget(self.serit)
        d.addWidget(self.gorunum, 1)
        orta = QSplitter()
        orta.setChildrenCollapsible(False)
        orta.setHandleWidth(1)
        for w in (self.panel, ortadaki, self.sol):
            orta.addWidget(w)
        orta.setStretchFactor(1, 1)
        orta.setSizes([236, 640, 252])
        orta.splitterMoved.connect(lambda *_: self._zemini_yenile())
        govde = QWidget()
        d = QVBoxLayout(govde)
        d.setContentsMargins(0, 0, 0, 0)
        d.setSpacing(0)
        d.addWidget(self.belge_seridi)
        d.addWidget(self.cubuk_ust)
        alt = QHBoxLayout()
        alt.setSpacing(0)
        alt.addWidget(orta, 1)
        alt.addWidget(self.sutun)
        d.addLayout(alt, 1)
        for w in (self, govde, self.belge_seridi):          # sekmeler başlık çubuğuna kadar çıkar
            w.setAttribute(Qt.WidgetAttribute.WA_ContentsMarginsRespectsSafeArea, False)
        self.setCentralWidget(govde)
        # 1366x768 ekranda %125 büyütmede başlık ve görev çubuğundan sonra yaklaşık 530 nokta kalır
        boy = min(600, max(520, self.screen().availableGeometry().height() - 40))
        self.setMinimumSize(max(940, govde.minimumSizeHint().width()), boy)

        self.ileti = Ileti()
        self.sahne.yigin.addWidget(self.ileti)
        kapat = dugme("Kapat", self._evraka_don)
        kapat.setObjectName("yalin")
        kapat.setMinimumWidth(64)
        self.sahne.sag.ic.addWidget(kapat)
        esc = QShortcut(QKeySequence("Esc"), self.birlestir, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc.activated.connect(self._evraka_don)

        for e in (g.e_isaretle, g.e_metin, g.e_sec, g.e_buyutec):       # sayfanın üzerinde çalışırlar
            e.toggled.connect(lambda acik: acik and self.duzenle(False))
        g.e_ara.triggered.connect(lambda _=False: self.duzenle(False))
        for e in (g.e_bos, g.e_ayni):                       # buldukları sayfalar ızgarada seçili görünür
            e.triggered.connect(lambda _=False: self.duzenle(True))
        self.liste.degisti.connect(self._onizle_saat.start)
        self.liste.itemClicked.connect(lambda _: self._evraka_don() if self._kart is not None or self._bilgi else None)
        self.liste.model().dataChanged.connect(lambda *_: self._serit_yaz())       # e-imza sonradan okunur
        self._serit_payi()
        self._hazir = True
        self.duzenle(False)
        self.gorunum.setCurrentIndex(0)
        self.yenile()
        self._ac("")

    # ---------------------------------------------------------------- parçalar
    def _liste_paneli(self):
        w = QWidget()
        w.setMinimumWidth(220)
        d = QVBoxLayout(w)
        d.setContentsMargins(12, 8, 12, 12)
        d.setSpacing(10)
        ust = QHBoxLayout()
        ust.setContentsMargins(6, 0, 0, 0)
        self.liste_adi, self.sayi = yazi("Evraklar", "baslik"), yazi("", "soluk")
        ust.addWidget(self.liste_adi)
        ust.addSpacing(6)
        ust.addWidget(self.sayi)
        ust.addStretch(1)
        ust.addWidget(SimgeDugme("carpi", "Listeyi gizle", lambda: self._listeyi_goster(False)))
        d.addLayout(ust)
        d.addWidget(self.liste, 1)
        self._liste_menu = m = QMenu(self)
        self.e_yukari = m.addAction("Yukarı taşı", lambda: self.liste.tasi(-1))
        self.e_asagi = m.addAction("Aşağı taşı", lambda: self.liste.tasi(1))
        self.e_kaldir = m.addAction("Listeden kaldır", self.liste.secileni_kaldir)
        m.addSeparator()
        self.e_temizle = m.addAction("Listeyi temizle", self._temizle)
        m.addSeparator()
        m.addActions(self._dava_menu.actions())
        self.liste_diger = SimgeDugme("diger", "Liste ve dava dosyası", lambda: m.popup(
            self.liste_diger.mapToGlobal(QPoint(0, -m.sizeHint().height() - 6))))
        alt = QHBoxLayout()
        alt.setSpacing(4)
        self.ekle_dugme = dugme("Dosya ekle", self.dosya_ekle)
        alt.addWidget(self.ekle_dugme, 1)
        alt.addSpacing(4)
        alt.addWidget(self.liste_diger)
        d.addLayout(alt)
        self.birlestir_ana = dugme("", lambda: self._kart_ac(0), ana=True)
        self.birlestir_ana.setMinimumHeight(24)
        d.addWidget(self.birlestir_ana)
        self.liste.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.liste.customContextMenuRequested.connect(lambda n: m.popup(self.liste.viewport().mapToGlobal(n)))
        return w

    def _belge_seridi(self):
        w = QWidget()
        w.setFixedHeight(38)
        self._serit_ic = d = QHBoxLayout(w)
        d.setSpacing(2)
        self.belgeler = BelgeSekmeleri()
        self.belgeler.secildi.connect(self._sekmeden_sec)
        self.belgeler.kapansin.connect(self._sekmeyi_kapat)
        d.addWidget(self.belgeler, 0, Qt.AlignmentFlag.AlignBottom)
        self.serit_ekle = SimgeDugme("ekle", "Dosya ekle", self.dosya_ekle, "Ekle")
        d.addWidget(self.serit_ekle)
        d.addStretch(1)
        for b in self.bilgi_dugmeleri.values():
            d.addWidget(b)
        return w

    def _sekmeden_sec(self, yol):
        if self.secili() != yol:
            self.liste.yalniz_sec(yol)
        if self._kart is not None or self._bilgi:
            self._evraka_don()

    def _sekmeyi_kapat(self, yol):
        if self.isler.calisiyor and not self.liste.selectedItems():
            return
        onceki = self.secili()
        self.liste.yalniz_sec(yol)
        self.liste.secileni_kaldir()
        if onceki != yol:
            self.liste.yalniz_sec(onceki)

    def _ust_cubuk(self):
        g = self.goruntuleyici
        w = QWidget()
        w.setFixedHeight(49)
        d = QHBoxLayout(w)
        d.setContentsMargins(8, 0, 9, 1)
        d.setSpacing(0)
        self._ana_menu = m = QMenu(self)
        m.addAction("Dosya ekle…", self.dosya_ekle)
        m.addActions(self._dava_menu.actions())
        m.addSeparator()
        m.addAction(self.e_temizle)
        self._sayfa_menusu = m.addMenu("Sayfa")
        self._sayfa_menusu.addActions(g._diger_menu.actions())
        m.aboutToShow.connect(lambda: self._sayfa_menusu.setEnabled(self.sayfada()))
        m.addSeparator()
        m.addAction("Ayarlar…", self.ayarlar_ac)
        m.addAction("Nasıl kullanılır?", self.rehber_ac)
        self.menu_dugme = SimgeDugme("menu", "Menü", lambda: m.popup(
            self.menu_dugme.mapToGlobal(QPoint(0, self.menu_dugme.height() + 6))), "Menü")
        d.addWidget(self.menu_dugme)
        d.addSpacing(6)
        cizgi = QFrame()
        cizgi.setObjectName("dik_cizgi")
        cizgi.setFixedSize(1, 22)
        d.addWidget(cizgi)
        d.addSpacing(4)
        self.sekme_grubu = QButtonGroup(self)
        for i, ad in enumerate((TUMU, *(x for x, _ in SATIRLAR))):
            b = Sekme(ad)
            self.sekme_grubu.addButton(b, i)
            d.addWidget(b)
        self.sekme_grubu.button(0).setChecked(True)
        self.sekme_grubu.idClicked.connect(self._sekmeye_basildi)
        # Ekran okuyucu düğmeye basmaz, yalnızca işaretler; iki kez çalışması zararsız
        self.sekme_grubu.idToggled.connect(lambda i, acik: acik and self._sekmeye_basildi(i))
        d.addSpacing(16)
        d.addStretch(1)
        tus = QKeySequence("Ctrl+K")
        ara = AraDugmesi(tus.toString(QKeySequence.SequenceFormat.NativeText), self.islem_ara)
        ara.setFixedWidth(230)
        d.addWidget(ara)
        d.addSpacing(8)
        QShortcut(tus, self, activated=self.islem_ara)
        self.ara_kutusu = IslemAra(self)
        self.kaydet_dugme = SimgeDugme("kaydet", "Evrakı kaydet", lambda: g._kaydet_menu.popup(
            self.kaydet_dugme.mapToGlobal(QPoint(0, self.kaydet_dugme.height() + 6))))
        self.sayfa_dugmeleri = [SimgeDugme.eylemden("geri_al", g.e_geri), self.kaydet_dugme,
                                SimgeDugme.eylemden("yazdir", g.e_yazdir)]
        for b in self.sayfa_dugmeleri:
            d.addWidget(b)
            d.addSpacing(2)
        return w

    def _panel(self):
        w = QWidget()
        w.setFixedWidth(236)
        d = QVBoxLayout(w)
        d.setContentsMargins(0, 8, 0, 10)
        d.setSpacing(6)
        ust = QHBoxLayout()
        ust.setContentsMargins(16, 0, 8, 0)
        self.panel_adi = yazi("", "baslik")
        ust.addWidget(self.panel_adi)
        ust.addStretch(1)
        ust.addWidget(SimgeDugme("carpi", "İşlemleri gizle", lambda: self._paneli_goster(False)))
        d.addLayout(ust)
        self.islemler = {ad: v for s in (self.sayfalar, self.donustur, self.araclar) for ad, v in s.islemler.items()}
        govde = QWidget()
        govde.setObjectName("govde")
        ic = QVBoxLayout(govde)
        ic.setContentsMargins(8, 0, 4, 0)
        ic.setSpacing(0)
        self.satirlar = {}
        self.grup_adlari = {}           # “Tümü”nde grupların üstündeki küçük başlıklar
        for grup, isler in SATIRLAR:
            b = self.grup_adlari[grup] = yazi(grup, "grup_adi")
            ic.addWidget(b)
            for ad in isler:
                self.satirlar[ad] = Satir(SIMGE[ad], ad, lambda ad=ad: self._yap(ad))
                ic.addWidget(self.satirlar[ad])
        self.bos_panel = yazi("", "soluk", True)
        self.bos_panel.setContentsMargins(8, 4, 8, 0)
        ic.addWidget(self.bos_panel)
        ic.addStretch(1)
        kaydirma = QScrollArea()
        kaydirma.setWidgetResizable(True)
        kaydirma.setFrameShape(QFrame.Shape.NoFrame)
        kaydirma.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        kaydirma.setWidget(govde)
        d.addWidget(kaydirma, 1)
        return w

    def _sutun(self):
        """Sağ kenardaki dar sütun: üstte liste, ızgara ve arama; altta sayfa numarası ve yakınlık"""
        g = self.goruntuleyici
        w = QWidget()
        w.setFixedWidth(52)
        d = QVBoxLayout(w)
        d.setContentsMargins(0, 8, 0, 12)
        d.setSpacing(4)

        def koy(o):
            d.addWidget(o, 0, Qt.AlignmentFlag.AlignHCenter)
            return o
        self.liste_dugme = koy(SimgeDugme("liste", "Evrak listesini göster ya da gizle",
                                          lambda: self._listeyi_goster(not self._liste_acik)))
        self.izgara_dugme = koy(SimgeDugme("tek_tek", "Sayfaları yan yana göster ve düzenle",
                                           lambda: self.duzenle(not self.duzenlemede)))
        self.sutun_ust = [self.izgara_dugme, koy(SimgeDugme.eylemden("ara", g.e_ara))]
        d.addStretch(1)
        g.oran.setMinimumWidth(0)
        g.oran.setFixedWidth(50)
        g.oran.setStyleSheet("padding: 4px 0; font-size: 12px;")
        g.sayfa_no.setFixedWidth(40)
        g.toplam.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sutun_alt = [koy(o) for o in (
            g.sayfa_no, g.toplam, SimgeDugme.eylemden("ok_yukari", g.e_onceki), SimgeDugme.eylemden("ok_asagi", g.e_sonraki),
            g.oran, SimgeDugme.eylemden("sigdir", g.e_sigdir), SimgeDugme.eylemden("ekle", g.e_yakin),
            SimgeDugme.eylemden("eksi", g.e_uzak))]
        return w

    def _palet(self):
        """Sayfanın sol üstünde yüzen dikey araç kutusu"""
        g = self.goruntuleyici
        k = Kapsul(g.tuval)
        d = QVBoxLayout()
        d.setSpacing(2)
        k.ic.addLayout(d)
        self.isaretci = SimgeDugme("isaretci", "Sayfada gezin", self._araclari_birak)
        self.isaret_dugmeleri = [SimgeDugme(simge, ad, lambda i=i: self._isaret_sec(i)) for i, (simge, ad) in enumerate((
            ("fosforlu", "Fosforlu kalem"), ("not", "Not ekle"), ("yazi", "Sayfaya yaz"), ("karart", "Elle karart")))]
        for b in (self.isaretci, SimgeDugme.eylemden("metin_duzenle", g.e_metin), SimgeDugme.eylemden("sec", g.e_sec), SimgeDugme.eylemden("buyutec", g.e_buyutec),
                  *self.isaret_dugmeleri):
            d.addWidget(b)
        g.isaret_araci.hide()               # aracı bu kutu seçer; üstteki camda renkler ve bilgi kalır
        for s in (g.e_isaretle.toggled, g.e_metin.toggled, g.e_sec.toggled, g.e_buyutec.toggled, g.isaret_araci.degisti):
            s.connect(lambda *_: self._paleti_yenile())
        self._paleti_yenile()
        return k

    def _araclari_birak(self):
        g = self.goruntuleyici
        for e in (g.e_isaretle, g.e_metin, g.e_sec, g.e_buyutec):
            e.setChecked(False)

    def _isaret_sec(self, i):
        g = self.goruntuleyici
        if g.e_isaretle.isChecked() and g.isaret_araci.sira() == i:
            g.e_isaretle.setChecked(False)
        else:
            g.isaret_araci.sec(i)
            g.e_isaretle.setChecked(True)

    def _paleti_yenile(self):
        g = self.goruntuleyici
        for i, b in enumerate(self.isaret_dugmeleri):
            b.acik_ver(g.e_isaretle.isChecked() and g.isaret_araci.sira() == i)
        self.isaretci.acik_ver(not any(e.isChecked() for e in (g.e_isaretle, g.e_metin, g.e_sec, g.e_buyutec)))

    def _izgara(self):
        """Sayfa ızgarasının üstündeki araç çubuğu"""
        g = self.goruntuleyici
        izgara = g.tuval.izgara
        cubuk = QFrame()
        cubuk.setObjectName("izgara_cubugu")
        d = QHBoxLayout(cubuk)
        d.setContentsMargins(20, 5, 10, 5)
        d.setSpacing(4)
        self.secim_yazisi = yazi("", "soluk")
        self.secim_yazisi.setMinimumWidth(110)
        d.addWidget(self.secim_yazisi)
        for o in (("sola", g.e_sol), ("saga", g.e_sag), ("kaldir", g.e_sil), ("aralik", g.e_ayir), ("ekle", g.e_ekle)):
            d.addWidget(SimgeDugme.eylemden(*o))
        d.addWidget(g.diger)
        d.addStretch(1)
        d.addWidget(SimgeDugme("carpi", "Sayfa görünümüne dön", lambda: self.duzenle(False), "Kapat"))
        izgara.layout().insertWidget(0, cubuk)
        g.kucukler.itemSelectionChanged.connect(self._secimi_yaz)
        g.kucukler.itemDoubleClicked.connect(lambda _: self.duzenle(False))

    def _secimi_yaz(self):
        n = len(self.goruntuleyici.kucukler.secili_siralar())
        self.secim_yazisi.setText(f"{n} sayfa seçili" if n else f"{len(self.goruntuleyici.belge.sayfalar)} sayfa")

    def _serit(self):
        """Sayfanın üstündeki ince bilgi şeridi: bir cümle ve bir düğme"""
        w = QFrame()
        w.setObjectName("serit")
        d = QHBoxLayout(w)
        d.setContentsMargins(16, 5, 10, 5)
        self.serit_yazi = yazi("")
        self.serit_yazi.setMinimumWidth(40)
        self.serit_dugme = dugme("", lambda: self._serit_islev())
        d.addWidget(self.serit_yazi, 1)
        d.addWidget(self.serit_dugme)
        d.addWidget(SimgeDugme("carpi", "Bu bilgiyi kapat", self._seridi_kapat))
        w.hide()
        return w

    def _serit_yaz(self):
        yol, konu = self._acik(), ""
        if self.sayfada() and yol:
            i = self.liste.yollar().index(yol) if yol in self.liste.yollar() else -1
            imza = (self.liste.item(i).data(IMZA) or {}) if i >= 0 else {}
            if self.goruntuleyici.belge.degisti:
                konu, metin, ad = "degisti", "Bu evrakta kaydedilmemiş değişiklik var.", "Kaydet"
                self._serit_islev = lambda: self.goruntuleyici._kaydet_menu.popup(
                    self.serit_dugme.mapToGlobal(QPoint(0, self.serit_dugme.height() + 6)))
            elif imza.get("durum", "yok") != "yok" and self._uyar_mi("e-İmza bilgisi"):
                konu, metin, ad = "imza", "Bu evrakta e-imza var.", "İmzayı göster"
                self._serit_islev = lambda: self._yap("e-İmza bilgisi")
        self._serit_konusu = yol, konu
        if konu:
            self.serit_yazi.setText(metin)
            self.serit_dugme.setText(ad)
        if konu != "degisti" and self._kapatilan and self._kapatilan[1] == "degisti":
            self._kapatilan = None                          # kaydedildi; yeni değişiklikte yine haber verilsin
        self.serit.setVisible(bool(konu) and self._kapatilan != (yol, konu))

    def _seridi_kapat(self):
        self._kapatilan = self._serit_konusu
        self.serit.hide()

    def _paneli_goster(self, acik):
        self._panel_acik = acik
        self._sutunu_goster()

    def _listeyi_goster(self, acik):
        self._liste_acik = acik
        self._sutunu_goster()

    def _sekmeye_basildi(self, i):
        self._paneli_goster(True)
        if self.sekme_grubu.button(i).text() == "Birleştir ve böl" and self.liste.count():
            self._kart_ac(0)
        elif self._kart is not None:
            self._evraka_don()
        self.yenile()

    def _uyar_mi(self, ad) -> bool:
        """İşlem seçili evraka uygulanabilir mi?"""
        yol = self.secili()
        if ad == BIRLESTIR:
            return self.liste.count() > 0
        if ad == METIN:
            return bool(yol) and uzanti(yol) in (".pdf", ".udf")
        if ad in (DUZENLE, IYILESTIR, FOTO):
            return bool(yol) and acilabilir(yol)
        uzantilar = PDF if ad in KARTLAR else self.islemler[ad][1]
        return self.liste.count() > 0 if uzantilar is None else bool(yol) and uzanti(yol) in uzantilar

    def _yap(self, ad):
        if ad == DUZENLE:
            self._duzenlemeye_gec()
        elif ad == METIN:
            self._evraka_don()
            if self.sayfada():
                self.goruntuleyici.e_metin.setChecked(True)
        elif ad in (IYILESTIR, FOTO):
            self._sayfada_yap(self.goruntuleyici.e_iyilestir if ad == IYILESTIR else self.goruntuleyici.e_foto)
        elif ad in KARTLAR:
            self._kart_ac(KARTLAR[ad])
        else:
            self.islemler[ad][0].trigger()

    def islem_ara(self):
        """⌘K: sağda menülere dağılmış olanlar dahil bütün işlemler"""
        if not self.ara_kutusu.isHidden():
            self.ara_kutusu.kapat()
            return
        g, yol, bos = self.goruntuleyici, self.secili(), not self.isler.calisiyor
        acik = bos and bool(yol) and acilabilir(yol)
        r = [*(Islem(ad, grup, SIMGE[ad], lambda ad=ad: self._yap(ad), bos and self._uyar_mi(ad), ANAHTAR.get(ad, ""))
               for grup, isler in SATIRLAR for ad in isler)]
        for ad, simge, e, anahtar in (
                ("Belgede ara", "ara", g.e_ara, "bul kelime"),
                ("Sayfada işaretle", "fosforlu", g.e_isaretle, "fosforlu not yazı çiz"),
                ("Yazdır", "yazdir", g.e_yazdir, "yazıcı çıktı")):
            r.append(Islem(ad, "Sayfa", simge, lambda e=e: self._sayfada_yap(e), acik, anahtar))
        r += [Islem("Dosya ekle", "Liste", "ekle", self.dosya_ekle),
              Islem("Dava dosyası aç", "Liste", "dava", lambda: self.dava_ac(sor.dava_sec(self)), bos),
              Islem("Dava dosyasını kaydet", "Liste", "dava", self.dava_kaydet, bos and self.liste.count() > 0),
              Islem("Ayarlar", "Program", "ayar", self.ayarlar_ac, anahtar="koyu tema güncelleme"),
              Islem("Nasıl kullanılır?", "Program", "yardim", self.rehber_ac, anahtar="yardım rehber")]
        self.ara_kutusu.ac(r)

    def _sutunu_goster(self):
        sayfada, dolu = self.sayfada(), self.liste.count() > 0
        for w in (*self.sutun_ust, *self.sutun_alt, *self.sayfa_dugmeleri):
            w.setVisible(sayfada)
        for w in self.sutun_alt[4:]:                # ızgarada yakınlık yok
            w.setVisible(sayfada and not self.duzenlemede)
        self.sutun.setVisible(dolu)
        self.panel.setVisible(dolu and self._panel_acik)
        self.sol.setVisible(dolu and self._liste_acik)
        self.liste_dugme.acik_ver(self._liste_acik)
        self.izgara_dugme.acik_ver(self.duzenlemede)
        self._serit_yaz()
        self._zemini_yenile()

    def _duzenlemeye_gec(self):
        self._evraka_don()
        self.duzenle(self.sayfada())

    def _sayfada_yap(self, eylem):
        self._evraka_don()
        if self.sayfada():
            eylem.trigger()

    def yenile(self):
        super().yenile()
        if not self._hazir:
            return
        n, yol, bos = self.liste.count(), self.secili(), not self.isler.calisiyor
        self._sutunu_goster()
        secili = bool(self.liste.selectedItems())
        for e, acik in ((self.e_yukari, secili and n > 1), (self.e_asagi, secili and n > 1), (self.e_kaldir, secili),
                        (self.e_temizle, n > 0 and bos)):
            e.setEnabled(acik)
        self.sayi.setText(str(n))
        self.belgeler.ver(self.liste.yollar(), yol or self._acik())
        secilen = self.sekme_grubu.checkedButton().text()
        gorunur = False
        for i, (grup, isler) in enumerate(SATIRLAR, 1):
            uyan = {ad for ad in isler if self._uyar_mi(ad)}
            sekme = self.sekme_grubu.button(i)
            sekme.setEnabled(bool(uyan))
            sekme.setToolTip("" if uyan or not n else "Seçili evraka uyan işlem yok")
            self.grup_adlari[grup].setContentsMargins(10, 14 if gorunur else 2, 8, 4)
            self.grup_adlari[grup].setVisible(secilen == TUMU and bool(uyan))
            for ad in isler:
                s = self.satirlar[ad]
                acik = secilen in (TUMU, grup) and ad in uyan
                gorunur = gorunur or acik
                s.setVisible(acik)
                s.setEnabled(bos)
                s.acik = ad in KARTLAR and KARTLAR[ad] == self._kart and not self._bilgi
                s.update()
        self.panel_adi.setText("Tüm işlemler" if secilen == TUMU else secilen)
        self.bos_panel.setText("" if not n or gorunur else
                               "Bu evraka uyan işlem yok." if yol else "İşlemler için sağdaki listeden tek bir evrak seçin.")
        self.bos_panel.setVisible(bool(self.bos_panel.text()))
        self.birlestir_ana.setVisible(n > 0 and self._kart != 0)      # açık kartta kendi düğmesi var
        self.birlestir_ana.setText(f"{n} evrakı birleştir" if n > 1 else "Numarala ve kaydet")

    # ---------------------------------------------------------------- ortadaki sayfa
    def _acik(self) -> str:
        """Sayfaları yüklü olan evrak; o an görünmüyor olabilir"""
        d = self.goruntuleyici.belge.dosyalar
        return d[0] if d else ""

    def _onizle(self):
        """Listede seçilen evrakı ortaya getirir"""
        if self._dava_aciliyor:                 # eski evrak yerine yenisi geliyor
            return
        yol, acik, g = self.secili(), self._acik(), self.goruntuleyici
        if acik and acik not in self.liste.yollar():
            g.metin_bitir(True)
            if g.belge.islenmis():
                self.calismalar[acik] = g.belge         # yeniden eklenirse düzenlemeleri dursun
            g._sifirla()
            self._bakilan = None
        if yol == self._bakilan:
            return
        self._evraka_don()

    def _evraka_don(self):
        """Seçenek kartı, Ayarlar ya da rehber açıksa kapanır; seçili evrak görünür"""
        self._kart = None
        if self._bilgi:
            super().bilgi_kapat()
        self._ac(self.secili())

    def _ac(self, yol):
        self._bakilan = yol
        acik, g = self._acik(), self.goruntuleyici
        if yol == acik and acik or not yol and acik:         # birden çok evrak seçilince sonuncusu görünür kalır
            if not self.sayfada():
                self._gorunume_gec(1)
            return
        if self.sayfada():
            g.metin_bitir(True)
            self.calismayi_tut(g.belge)
        if not yol:
            self._iletiyle("Evrakları buraya bırakın", "PDF, UDF, Word, TIFF ve görseller", "Dosya ekle", self.dosya_ekle) \
                if not self.liste.count() else self._iletiyle("Evrak seçin", "Sağdaki listeden seçtiğiniz evrak burada görünür.")
            return
        if not acilabilir(yol):
            self._iletiyle(os.path.basename(yol), "Word belgesi burada gösterilemiyor. Soldaki işlemleri yine kullanabilirsiniz."
                           + ("\nEski Word dosyasından (.doc) çevrildi; sonucu asıl evrakla karşılaştırın."
                              if yol in self.eski_word_asillari() else ""),
                           "Word'de aç", lambda: sor.ac(yol))
            return
        belge = self.calismalar.get(yol)
        try:
            with goruntu._kilit:
                sifreli = any(map(sifre_gerekli, {yol, *(s.kaynak for s in belge.sayfalar)} if belge else {yol}))
            if not sifreli and belge is None:
                belge = Belge()
                belge.ekle(yol)
        except IslemHatasi as e:
            self._iletiyle("Evrak açılamadı", str(e))
            return
        if sifreli:
            self._iletiyle(os.path.basename(yol), "Bu PDF şifreli.", "Şifreyi girip aç", lambda: self.evrak_ac(yol))
            return
        odak = self.focusWidget()
        if g.ac(yol, belge):
            self._gorunume_gec(1)
        if odak is self.liste:                  # ok tuşlarıyla listede gezinmek sürsün
            self.liste.setFocus()

    def _iletiyle(self, *a):
        self.ileti.yaz(*a)
        self.baslik_yaz(os.path.basename(self.secili()))
        self.duzenle(False)
        self.sahne.yigin.setCurrentWidget(self.ileti)
        self._gorunume_gec(0)

    def _kart_ac(self, i):
        if self.sayfada():
            self.goruntuleyici.metin_bitir(True)
            self.calismayi_tut(self.goruntuleyici.belge)
        if self._bilgi:
            super().bilgi_kapat()
        for j, k in enumerate(self.birlestir.kartlar):
            k.setVisible(i == j)
        self.sahne.yigin.setCurrentWidget(self.birlestir)
        self._gorunume_gec(0)
        self._kart = i
        self.sahne.sag.show()
        self.yenile()
        self._yerlestir()
        self.birlestir.setFocus()

    def _gorunume_gec(self, i):
        self._kart = None
        self.sahne.sag.hide()
        super()._gorunume_gec(i)
        if i:
            self.goruntuleyici.basligi_yaz()
        self.yenile()

    def evrak_ac(self, yol):
        if yol and yol == self._acik():
            self._kart = None
            if self._bilgi:
                super().bilgi_kapat()
            if not self.sayfada():
                self._gorunume_gec(1)
        else:
            super().evrak_ac(yol)
        if self.sayfada() and self._acik() == yol and yol in self.liste.yollar():
            self._bakilan = yol
            if self.secili() != yol:
                self.liste.yalniz_sec(yol)

    def _listeye_don(self):
        self._gorunume_gec(0)
        self.baslik_yaz("")
        self._bakilan = None
        self._onizle_saat.start()

    def _dava_acilamadi(self):
        self._onizle_saat.start()

    def _davayi_birak(self):
        self.goruntuleyici._sifirla()
        self._iletiyle("")
        super()._davayi_birak()
        self._bakilan = None

    def _is_bitti(self):
        super()._is_bitti()
        self._onizle_saat.start()

    # ---------------------------------------------------------------- düzenleme
    def duzenle(self, acik):
        """Sayfanın yerine bütün sayfaların ızgarası gelir: seçme, sıralama, döndürme, silme"""
        g, t = self.goruntuleyici, self.goruntuleyici.tuval
        self.duzenlemede = acik
        if acik:
            g.arama_kapat()
            self._araclari_birak()
            self._secimi_yaz()
        t.izgara.setVisible(acik)
        g.alan.setHidden(acik)
        t.palet.setHidden(acik)
        self._sutunu_goster()
        t.yerlestir()
        if self.sayfada():
            (g.kucukler if acik else g.alan).setFocus()

    def baslik_yaz(self, ad):
        super().baslik_yaz(ad)
        if self._hazir:
            self._serit_yaz()
            self._secimi_yaz()

    def showEvent(self, e):
        super().showEvent(e)
        baslik_yazisini_gizle(self)

    def changeEvent(self, e):
        super().changeEvent(e)
        if self._hazir and e.type() == QEvent.Type.WindowStateChange:
            self._serit_payi()

    def _serit_payi(self):
        """Mac'in pencere düğmeleri sekmelerin solunda durur; tam ekranda yoktur"""
        self._serit_ic.setContentsMargins(84 if sys.platform == "darwin" and not self.isFullScreen() else 8, 0, 9, 0)

    # ---------------------------------------------------------------- Ayarlar ve rehber
    def _bilgi_ac(self, ad, sayfa):
        if self.sayfada():
            self.goruntuleyici.metin_bitir(True)
            self.calismayi_tut(self.goruntuleyici.belge)
        self.duzenle(False)
        super()._bilgi_ac(ad, sayfa)

    def bilgi_kapat(self):
        if self._bilgi:
            super().bilgi_kapat()
            if not self.sayfada():
                self._ac(self.secili())

    def _bilgi_degisti(self, eski):
        super()._bilgi_degisti(eski)
        self.yenile()
        self.sahne.sag.hide()

    # ---------------------------------------------------------------- dosya ekleme
    def disaridan_ac(self, yollar):
        """Dosyaya çift tıklayarak ya da “Birlikte aç” ile gelenler; tek evrak hemen açılır"""
        self._ekle(yollar)
        if len(yollar) == 1:
            self.liste.yalniz_sec(os.path.abspath(yollar[0]))

    # ---------------------------------------------------------------- zemin
    def _zemini_yenile(self):
        self._zemin = None
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._zemini_yenile()
        if self._hazir and not self.ara_kutusu.isHidden():
            self.ara_kutusu.yerlestir()

    def zemin_resmi(self):
        """Düz zemin; şerit, çubuk ve yanlar kendi renginde, aralarında ince çizgi"""
        if self._zemin is None or self._zemin.deviceIndependentSize().toSize() != self.size():
            oran = self.devicePixelRatioF()
            self._zemin = QPixmap(self.size() * oran)
            self._zemin.setDevicePixelRatio(oran)
            self._zemin.fill(tema.renk("zemin"))
            if self._hazir:
                p = QPainter(self._zemin)
                cubuk = QRect(self.cubuk_ust.mapTo(self, QPoint(0, 0)), self.cubuk_ust.size())
                en, boy, ust = self.width(), self.height(), cubuk.bottom() + 1
                p.fillRect(QRect(0, 0, en, cubuk.y()), tema.renk("serit"))
                p.fillRect(QRect(0, cubuk.y(), en, cubuk.height()), tema.renk("yan_zemin"))
                for w in (self.panel, self.sol, self.sutun):
                    if not w.isHidden():
                        x = w.mapTo(self, QPoint(0, 0)).x()
                        solda = w is self.panel
                        r = QRect(0, ust, x + w.width(), boy) if solda else QRect(x, ust, en - x, boy)
                        p.fillRect(r, tema.renk("yan_zemin"))
                        p.fillRect(QRect(r.right() if solda else r.x(), ust, 1, boy), tema.renk("kenar"))
                p.fillRect(QRect(0, ust - 1, en, 1), tema.renk("kenar"))
                p.end()
        return self._zemin
