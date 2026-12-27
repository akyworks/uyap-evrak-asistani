"""Sayfa görünümünün küçük pencereleri: kaydetme, görüntü iyileştirme, kısayollar."""
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QComboBox, QDialog, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLineEdit, QSlider, QVBoxLayout

from ..cekirdek.aktar import KALITE, KALITELER
from ..cekirdek.goruntu import YOK, Iyilestirme
from ..cekirdek.ortak import IslemHatasi, sayfa_araligi_ayristir
from .parcalar import Kart, dugme, yazi

SIGDIR = "sigdir"


def _alt_dugmeler(d, *dugmeler):
    alt = QHBoxLayout()
    alt.addStretch(1)
    for b in dugmeler:
        alt.addWidget(b)
    d.addLayout(alt)


class KaydetPenceresi(QDialog):
    """Kabul edilince secim: siralar, kalite, sinir_mb, iyilestir, taninsin"""

    def __init__(self, ust, tur, adet, secili, gecerli, ayarlar, iyilestirme_acik, tanima, imzali, yalniz_secili=False,
                 karartma=0):
        super().__init__(ust)
        self.adet, self.secili, self.gecerli, self.secim = adet, secili, gecerli, None
        pdf = tur == "PDF"
        self.setWindowTitle(f"{tur} olarak kaydet")
        self.setMinimumWidth(500)
        k = Kart(f"{tur} olarak kaydet", "Açtığınız dosya değişmez, yeni bir dosya oluşur.")
        self.kapsam = QComboBox()
        for ad, deger in ((f"Bütün sayfalar ({adet})", "hepsi"), (f"Seçili sayfalar ({len(secili)})", "secili"),
                          (f"Yalnızca bu sayfa ({gecerli + 1})", "bu"), ("Sayfa aralığı", "aralik")):
            self.kapsam.addItem(ad, deger)
        self.kapsam.setCurrentIndex(1 if yalniz_secili else 0)
        self.aralik = QLineEdit()
        self.aralik.setPlaceholderText("Örnek: 1-3, 7, 10-")
        k.satir("Sayfalar", None, self.kapsam)
        k.ic.addWidget(self.aralik)
        self.kalite = QComboBox()
        for q in KALITELER:
            self.kalite.addItem(q.ad, q.anahtar)
        if pdf:
            self.kalite.addItem("Belirli boyuta sığdır", SIGDIR)
        self.kalite.setCurrentIndex(max(0, self.kalite.findData(ayarlar.get(f"kayit_{tur.lower()}", "ozgun"))))
        k.satir("Kalite", None, self.kalite)
        self.aciklama = yazi("", "soluk", True)
        k.ic.addWidget(self.aciklama)
        self.sinir = QDoubleSpinBox()
        self.sinir.setRange(0.5, 500)
        self.sinir.setDecimals(1)
        self.sinir.setSuffix(" MB")
        self.sinir.setValue(float(ayarlar.get("kayit_sinir", 10)))
        self.sinir_adi = yazi("En fazla")
        k.satir(self.sinir_adi, None, self.sinir)
        self.iyilestir = k.anahtar("Görüntü iyileştirmesini uygula", True) if iyilestirme_acik else None
        self.tani = None
        if pdf and tanima:
            self.tani = k.anahtar("Taranmış sayfaları aranabilir yap", bool(ayarlar.get("kayit_ocr", True)))
        if karartma:
            k.ic.addWidget(yazi(f"İşaretlediğiniz {karartma} yerin altındaki yazı ve görüntü yeni dosyadan kalıcı olarak "
                                "silinir, geri getirilemez.", "uyari", True))
        if imzali:
            k.ic.addWidget(yazi("Kaynak PDF’te e-imza var. Yeni dosyada e-imza bulunmaz; imzalı özgün dosyayı saklayın.",
                                "uyari", True))
        self.hata = yazi("", "uyari", True)
        k.ic.addWidget(self.hata)
        d = QVBoxLayout(self)
        d.setContentsMargins(20, 20, 20, 16)
        d.setSpacing(14)
        d.addWidget(k)
        self.kaydet = dugme("Kaydet…", self._kabul, ana=True)
        self.kaydet.setDefault(True)
        _alt_dugmeler(d, dugme("Vazgeç", self.reject), self.kaydet)
        self.kapsam.model().item(1).setEnabled(bool(secili))
        for s in (self.kapsam.currentIndexChanged, self.kalite.currentIndexChanged):
            s.connect(self._yenile)
        self._yenile()

    def _yenile(self, *_):
        self.hata.hide()
        self.aralik.setVisible(self.kapsam.currentData() == "aralik")
        q = self.kalite.currentData()
        for w in (self.sinir, self.sinir_adi):
            w.setVisible(q == SIGDIR)
        self.aciklama.setText(KALITE[q].aciklama if q in KALITE else
                              "Bu boyuta sığan en yüksek kalite seçilir. Yazı içeren PDF sayfaları küçültülmez.")
        QTimer.singleShot(0, self.adjustSize)

    def _kabul(self):
        siralar = {"hepsi": list(range(self.adet)), "secili": self.secili, "bu": [self.gecerli]}.get(
            self.kapsam.currentData())
        if siralar is None:
            try:
                if not self.aralik.text().strip():
                    raise IslemHatasi("Sayfa aralığını yazın.")
                siralar = sayfa_araligi_ayristir(self.aralik.text(), self.adet)
            except IslemHatasi as e:
                self.hata.setText(str(e))
                self.hata.show()
                self.aralik.setFocus()
                return
        self.secim = dict(siralar=siralar, kalite=self.kalite.currentData(), sinir_mb=self.sinir.value(),
                          iyilestir=bool(self.iyilestir and self.iyilestir.isChecked()),
                          taninsin=bool(self.tani and self.tani.isChecked()))
        self.accept()


class IyilestirmePenceresi(QDialog):
    """Değişiklik sayfada hemen görünür."""
    degisti = Signal(object)
    HAZIR = {"Soluk yazı": Iyilestirme(karsitlik=25, koyulastir=45),
             "Karbon kopya": Iyilestirme(karsitlik=20, koyulastir=30, esik=-1, benek=True),
             "Koyu, lekeli": Iyilestirme(parlaklik=25, karsitlik=30, benek=True)}

    def __init__(self, ust, ayar):
        super().__init__(ust)
        self.setWindowTitle("Görüntü iyileştirme")
        self.setMinimumWidth(440)
        k = Kart("Görüntü iyileştirme", "Bütün sayfalara uygulanır. Dosyanıza ancak kaydederken isterseniz geçer.")
        hazir = QHBoxLayout()
        hazir.setSpacing(8)
        for ad, a in self.HAZIR.items():
            hazir.addWidget(dugme(ad, lambda a=a: self.ver(a)))
        k.ic.addLayout(hazir)
        izgara = QGridLayout()
        izgara.setHorizontalSpacing(14)
        izgara.setVerticalSpacing(10)
        self.surgu = {}
        for i, (anahtar, ad, en_az, en_cok) in enumerate((("koyulastir", "Yazıyı koyulaştır", -100, 100),
                                                          ("karsitlik", "Karşıtlık", -100, 100),
                                                          ("parlaklik", "Parlaklık", -100, 100),
                                                          ("esik", "Eşik", 1, 254))):
            s = QSlider(Qt.Orientation.Horizontal)
            s.setRange(en_az, en_cok)
            s.setAccessibleName(ad)
            deger, baslik = yazi("0", "soluk"), yazi(ad)
            deger.setMinimumWidth(34)
            deger.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            s.valueChanged.connect(lambda v, d=deger: d.setText(str(v)))
            s.valueChanged.connect(self._bekle)
            satir = i if i < 3 else 4
            for j, w in enumerate((baslik, s, deger)):
                izgara.addWidget(w, satir, j)
            self.surgu[anahtar] = s
            if anahtar == "esik":
                self._esik_satiri = baslik, s, deger
        self.kip = QComboBox()
        self.kip.addItems(["Kapalı", "Kendiliğinden", "Elle"])
        self.kip.currentIndexChanged.connect(self._bekle)
        izgara.addWidget(yazi("Siyah-beyaza çevir"), 3, 0)
        izgara.addWidget(self.kip, 3, 1, 1, 2)
        k.ic.addLayout(izgara)
        self.benek = k.anahtar("Benekleri temizle")
        self.benek.toggled.connect(self._bekle)
        d = QVBoxLayout(self)
        d.setContentsMargins(20, 20, 20, 16)
        d.setSpacing(14)
        d.addWidget(k)
        _alt_dugmeler(d, dugme("Sıfırla", lambda: self.ver(YOK)), dugme("Kapat", self.accept, ana=True))
        self._saat = QTimer(self, singleShot=True, interval=180)
        self._saat.timeout.connect(lambda: self.degisti.emit(self.ayar()))
        self.ver(ayar)

    def _bekle(self, *_):
        for w in self._esik_satiri:
            w.setVisible(self.kip.currentIndex() == 2)
        if hasattr(self, "_saat"):
            self._saat.start()

    def ayar(self):
        d = {ad: s.value() for ad, s in self.surgu.items()}
        d["esik"] = (0, -1, d["esik"])[self.kip.currentIndex()]
        return Iyilestirme(benek=self.benek.isChecked(), **d)

    def ver(self, a):
        for ad in ("parlaklik", "karsitlik", "koyulastir"):
            self.surgu[ad].setValue(getattr(a, ad))
        self.surgu["esik"].setValue(a.esik if a.esik > 0 else 128)
        self.kip.setCurrentIndex(0 if not a.esik else 1 if a.esik < 0 else 2)
        self.benek.setChecked(a.benek)
        self._bekle()


class KisayollarPenceresi(QDialog):
    def __init__(self, ust, satirlar):
        """satirlar: [(işlem, kısayol)]"""
        super().__init__(ust)
        self.setWindowTitle("Kısayollar")
        k = Kart("Kısayollar", "Yalnızca sayfa görünümünde çalışır.")
        izgara = QGridLayout()
        izgara.setHorizontalSpacing(18)
        izgara.setVerticalSpacing(7)
        yari = (len(satirlar) + 1) // 2
        izgara.setColumnMinimumWidth(2, 14)
        for i, (ad, tus) in enumerate(satirlar):
            izgara.addWidget(yazi(ad), i % yari, i // yari * 3)
            izgara.addWidget(yazi(tus, "soluk"), i % yari, i // yari * 3 + 1)
        k.ic.addLayout(izgara)
        d = QVBoxLayout(self)
        d.setContentsMargins(20, 20, 20, 16)
        d.setSpacing(14)
        d.addWidget(k)
        _alt_dugmeler(d, dugme("Kapat", self.accept, ana=True))
