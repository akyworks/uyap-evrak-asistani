"""Sekmelerdeki işlemlerin seçenek ve sonuç pencereleri."""
import datetime
import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtWidgets import (QComboBox, QDialog, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QPlainTextEdit,
                               QScrollArea, QSlider, QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from ..cekirdek import goruntu, pdf_islem
from ..cekirdek.ortak import IslemHatasi, sayfa_araligi_ayristir, sifreyi_dene
from .anahtar import Anahtar
from .cam import Secici
from .cizim import qresim
from .parcalar import Kart, dugme, yazi


def _sifre_alani(w, ad):
    e = w.alan(ad)
    e.setEchoMode(QLineEdit.EchoMode.Password)
    e.setMaxLength(40)
    return e


class Pencerecik(QDialog):
    """Tek kartlı küçük pencere. Seçenek pencerelerinde oku() değerleri döndürür ya da IslemHatasi fırlatır."""

    def __init__(self, ust, baslik, aciklama="", onay="", genislik=500):
        super().__init__(ust)
        self.setWindowTitle(baslik)
        self.setMinimumWidth(genislik)
        self.secim = None
        self.k = Kart(baslik, aciklama)
        self.hata = yazi("", "uyari", True)
        self.hata.hide()
        self.alt = QHBoxLayout()
        self.alt.addStretch(1)
        if onay:
            self.alt.addWidget(dugme("Vazgeç", self.reject))
        self.ana = dugme(onay or "Kapat", self._kabul if onay else self.accept, ana=True)
        self.ana.setDefault(True)
        self.alt.addWidget(self.ana)
        d = QVBoxLayout(self)
        d.setContentsMargins(20, 20, 20, 16)
        d.setSpacing(14)
        d.addWidget(self.k, 1)
        d.addWidget(self.hata)
        d.addLayout(self.alt)

    def alan(self, ad, deger="", ornek=""):
        e = QLineEdit(deger)
        e.setPlaceholderText(ornek)
        e.setAccessibleName(ad)
        e.setMinimumWidth(260)
        self.k.satir(ad, None, e)
        if self.focusWidget() is None:      # pencere açılınca ilk kutuya doğrudan yazılabilsin
            e.setFocus()
        return e

    def secenek(self, ad, secenekler, secili=0):
        s = Secici(secenekler)
        s.sec(secili)
        s.setAccessibleName(ad)
        self.k.satir(ad, None, s)
        return s

    def sayfalar(self, adet, zorunlu=False):
        self._adet, self._zorunlu = adet, zorunlu
        self.aralik = self.alan("Sayfalar", "", "Örnek: 1-3, 7" if zorunlu else "Hepsi (ya da 1-3, 7)")

    def secili_sayfalar(self):
        if self._zorunlu and not self.aralik.text().strip():
            raise IslemHatasi("Sayfa numaralarını yazın.")
        return sayfa_araligi_ayristir(self.aralik.text(), self._adet)

    def oku(self):
        raise NotImplementedError

    def _kabul(self):
        try:
            self.secim = self.oku()
        except IslemHatasi as e:
            self.hata.setText(str(e))
            self.hata.show()
            QTimer.singleShot(0, self.adjustSize)
            return
        self.accept()


class YazdirPenceresi(Pencerecik):
    """Yazdırılacak sayfalar; secim: sayfa sıraları"""

    def __init__(self, ust, adet, secili, gecerli):
        super().__init__(ust, "Yazdır", "Yazıcı sonraki pencerede seçilir.", "Devam")
        self._adet, self._zorunlu = adet, True
        self._siralar = {"hepsi": list(range(adet)), "bu": [gecerli], "secili": list(secili)}
        self.kapsam = QComboBox()
        self.kapsam.setAccessibleName("Yazdırılacak sayfalar")
        for ad, deger in ((f"Bütün sayfalar ({adet})", "hepsi"), (f"Yalnızca bu sayfa ({gecerli + 1})", "bu"),
                          (f"Seçili sayfalar ({len(secili)})", "secili"), ("Sayfa aralığı", "aralik")):
            if deger != "secili" or len(secili) > 1:
                self.kapsam.addItem(ad, deger)
        self.k.satir("Sayfalar", None, self.kapsam)
        self.aralik = QLineEdit()
        self.aralik.setPlaceholderText("Örnek: 1-3, 7, 10-")
        self.aralik.setAccessibleName("Sayfa aralığı")
        self.k.ic.addWidget(self.aralik)
        self.kapsam.currentIndexChanged.connect(self._yenile)
        self._yenile()

    def _yenile(self, *_):
        aralik = self.kapsam.currentData() == "aralik"
        self.hata.hide()
        self.aralik.setVisible(aralik)
        if aralik:
            self.aralik.setFocus()
        QTimer.singleShot(0, self.adjustSize)

    def oku(self):
        return self._siralar.get(self.kapsam.currentData()) or self.secili_sayfalar()


class DondurPenceresi(Pencerecik):
    def __init__(self, ust, adet):
        super().__init__(ust, "Sayfa döndür", f"Evrak {adet} sayfa.", "Kaydet…")
        self.yon = self.secenek("Yön", ["Sağa 90°", "Sola 90°", "180°"])
        self.sayfalar(adet)

    def oku(self):
        return dict(sayfalar=self.secili_sayfalar(), derece=(90, 270, 180)[self.yon.sira()])


class AyirPenceresi(Pencerecik):
    def __init__(self, ust, adet):
        super().__init__(ust, "Sayfa aralığını ayır", f"Evrak {adet} sayfa. Seçtikleriniz yeni bir PDF olur.", "Kaydet…")
        self.sayfalar(adet, zorunlu=True)

    def oku(self):
        return dict(sayfalar=self.secili_sayfalar())


class KasePenceresi(Pencerecik):
    KONUMLAR = pdf_islem.KASE_KONUMLARI

    def __init__(self, ust, adet, ayarlar):
        super().__init__(ust, "Aslı Gibidir kaşesi", "Bilgileriniz bir sonraki sefer için hatırlanır.", "Kaydet…")
        self.baslik = self.alan("Kaşe başlığı", ayarlar["kase_baslik"])
        self.kisi = self.alan("Ad, unvan, sicil no", ayarlar["avukat_bilgisi"], "Av. Ad Soyad, Baro Sicil No")
        self.ek = self.alan("Tarih ya da açıklama", f"Tarih: {datetime.date.today():%d.%m.%Y}")
        konum = ayarlar["kase_konum"]
        self.konum = self.secenek("Yeri", list(self.KONUMLAR),
                                  self.KONUMLAR.index(konum) if konum in self.KONUMLAR else 0)
        self.renk = self.secenek("Renk", ["Kırmızı", "Lacivert"], int(ayarlar["kase_renk"] == "lacivert"))
        self.sayfalar(adet)

    def oku(self):
        satirlar = [e.text().strip() for e in (self.baslik, self.kisi, self.ek)]
        if not any(satirlar):
            raise IslemHatasi("Kaşede yazacak en az bir satır girin.")
        return dict(satirlar=satirlar, konum=self.KONUMLAR[self.konum.sira()],
                    renk=("kirmizi", "lacivert")[self.renk.sira()], sayfalar=self.secili_sayfalar())


class FiligranPenceresi(Pencerecik):
    HAZIR = ("TASLAKTIR", "GİZLİDİR", "SURETTİR", "ÖRNEKTİR")
    RENKLER = tuple(pdf_islem.FILIGRAN_RENKLERI)

    def __init__(self, ust, adet, ayarlar):
        super().__init__(ust, "Filigran", "Sayfaya çapraz ve yarı saydam yazılır.", "Kaydet…")
        self.metin = self.alan("Yazı", ayarlar["filigran_metin"])
        self.k.satir(None, *(dugme(m, lambda m=m: self.metin.setText(m))
                             for m in self.HAZIR))
        renk = ayarlar["filigran_renk"]
        self.renk = self.secenek("Renk", list(self.RENKLER), self.RENKLER.index(renk) if renk in self.RENKLER else 0)
        self.koyuluk = QSlider(Qt.Orientation.Horizontal)
        self.koyuluk.setRange(5, 80)
        self.koyuluk.setMinimumWidth(220)
        self.koyuluk.setAccessibleName("Koyuluk")
        self.yuzde = yazi("", "soluk")
        self.yuzde.setMinimumWidth(38)
        self.koyuluk.valueChanged.connect(lambda v: self.yuzde.setText(f"%{v}"))
        try:
            self.koyuluk.setValue(round(float(ayarlar["filigran_opaklik"]) * 100))
        except (TypeError, ValueError):
            self.koyuluk.setValue(25)
        self.k.satir("Koyuluk", None, self.koyuluk, self.yuzde)
        self.arkada = self.k.anahtar("Yazıların arkasında kalsın (taranmış sayfada öne geçer)",
                                     bool(ayarlar["filigran_arkada"]))
        self.sayfalar(adet)

    def oku(self):
        if not self.metin.text().strip():
            raise IslemHatasi("Filigran yazısını girin.")
        return dict(metin=self.metin.text(), renk=self.RENKLER[self.renk.sira()], opaklik=self.koyuluk.value() / 100,
                    arkada=self.arkada.isChecked(), sayfalar=self.secili_sayfalar())


class NumaraPenceresi(Pencerecik):
    def __init__(self, ust, adet, _ayarlar=None):
        super().__init__(ust, "Sayfa numarası", "Her sayfanın altına, ortaya yazılır. Yalnızca bu evraka uygulanır.", "Kaydet…")
        self.on_ek = self.alan("Ön ek (isteğe bağlı)", "", "Örnek: EK-3")
        self.on_ek.setMaxLength(60)
        self.ilk = QSpinBox()
        self.ilk.setRange(1, 99999)
        self.ilk.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.ilk.setFixedWidth(90)
        self.ilk.setAccessibleName("İlk numara")
        self.k.satir("İlk numara", None, self.ilk)
        self.sayfalar(adet)
        self.ornek = yazi("", "soluk", True)
        self.k.satir(self.ornek)
        for s in (self.on_ek.textChanged, self.ilk.valueChanged, self.aralik.textChanged):
            s.connect(self._ornekle)
        self._ornekle()

    def _ornekle(self, *_):
        try:
            n = len(self.secili_sayfalar())
        except IslemHatasi:                      # sayfa aralığı henüz yazılıyor
            return
        ilk = self.ilk.value()
        self.ornek.setText("İlk sayfada: " + pdf_islem.numara_yazisi(self.on_ek.text(), ilk, ilk + n - 1))

    def oku(self):
        return dict(on_ek=self.on_ek.text(), ilk=self.ilk.value(), sayfalar=self.secili_sayfalar())


class KapakPenceresi(Pencerecik):
    def __init__(self, ust, ad):
        super().__init__(ust, "Ek kapağı", "Evrakın başına, ek numarasını ve adını yazan bir sayfa koyar.", "Kaydet…")
        self.ek = self.alan("Ek numarası", "EK-1")
        self.ek.setMaxLength(40)
        self.ek.selectAll()
        self.ad = self.alan("Evrak adı", ad)
        self.ad.setMaxLength(200)
        self.ad.setCursorPosition(0)

    def oku(self):
        if not self.ek.text().strip():
            raise IslemHatasi("Ek numarasını yazın.")
        return dict(ek=self.ek.text(), ad=self.ad.text())


class KarartmaPenceresi(Pencerecik):
    def __init__(self, ust):
        super().__init__(ust, "Karartma", "Bulunanlar önce sayfada gösterilir. Gözden geçirip kaydedince kalıcı olarak silinir.",
                         "Bul", 540)
        self.tc = self.k.anahtar("T.C. kimlik numaraları", True)
        self.iban = self.k.anahtar("IBAN numaraları", True)
        self.telefon = self.k.anahtar("Telefon numaraları")
        self.k.ic.addWidget(yazi("İsim ya da başka ifadeler (virgülle ayırın)"))
        self.kelimeler = QLineEdit()
        self.kelimeler.setPlaceholderText("Örnek: Ayşe Örnek, Deneme Limited Şirketi")
        self.kelimeler.setAccessibleName("Karartılacak ifadeler")
        self.k.ic.addWidget(self.kelimeler)
        self.k.ic.addWidget(yazi("Taranmış sayfalar yazı tanımayla okunur; harfler yanlış okunabilir. Bulunamayan yerleri sayfada "
                                 "kendiniz çizebilirsiniz.",
                                 "soluk", True))

    def oku(self):
        s = dict(tc=self.tc.isChecked(), iban=self.iban.isChecked(), telefon=self.telefon.isChecked(),
                 kelimeler=[k.strip() for k in self.kelimeler.text().split(",") if k.strip()])
        if not any(s.values()):
            raise IslemHatasi("Karartılacak en az bir bilgi türü seçin ya da ifade yazın.")
        return s


class ImzaPenceresi(Pencerecik):
    def __init__(self, ust, ad, bilgi):
        super().__init__(ust, "e-İmza bilgisi", ad, genislik=540)
        self.k.ic.addWidget(yazi(bilgi["aciklama"], "" if bilgi["durum"] == "bulundu" else "uyari", True))
        izgara = QGridLayout()
        izgara.setHorizontalSpacing(18)
        izgara.setVerticalSpacing(8)
        izgara.setColumnStretch(1, 1)
        self.satirlar = []
        for i in bilgi["imzalayanlar"]:
            tc = "".join(c for c in str(i.get("tc") or "") if c.isdigit())
            for etiket, deger in (("İmzalayan", i.get("ad")), ("Unvan", i.get("unvan")),
                                  ("T.C. kimlik no", f"{tc[:3]}******{tc[-2:]}" if len(tc) == 11 else ""),
                                  ("Sertifikayı veren", i.get("saglayici")), ("İmza zamanı", i.get("imza_zamani")),
                                  ("Zaman damgası", i.get("zaman_damgasi_saati")
                                   or ("Var" if i.get("zaman_damgasi") else ""))):
                if deger:
                    self.satirlar.append((etiket, str(deger)))
        for n, (etiket, deger) in enumerate(self.satirlar):
            e = yazi(deger, "", True)
            e.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            izgara.addWidget(yazi(etiket, "soluk"), n, 0, Qt.AlignmentFlag.AlignTop)
            izgara.addWidget(e, n, 1)
        self.k.ic.addLayout(izgara)


class MetinPenceresi(Pencerecik):
    def __init__(self, ust, ad, sonuc):
        n = sonuc["taninan"]
        bilgi = f"{ad}. Taranmış {n} sayfa yazı tanımayla okundu; harf hataları olabilir." if n else ad
        super().__init__(ust, "Evraktaki metin", bilgi, genislik=680)
        self.kutu = QPlainTextEdit("\n\n".join(s for s in sonuc["sayfalar"] if s.strip()))
        self.kutu.setReadOnly(True)
        self.kutu.setMinimumHeight(420)
        self.k.ic.addWidget(self.kutu, 1)
        self.kopyala = dugme("Kopyala", self._kopyala)
        self.alt.insertWidget(1, self.kopyala)

    def _kopyala(self):
        QGuiApplication.clipboard().setText(self.kutu.toPlainText())
        self.kopyala.setText("Kopyalandı")


class BulguPenceresi(Pencerecik):
    """Silinen gizli bilgiler gibi uzunca listeler"""

    def __init__(self, ust, baslik, aciklama, satirlar):
        super().__init__(ust, baslik, aciklama, genislik=560)
        kutu = QPlainTextEdit("\n".join(satirlar))
        kutu.setReadOnly(True)
        self.k.ic.addWidget(kutu, 1)


class _Hucre(QTableWidgetItem):
    """Ekranda yazan metne göre değil, değerine göre sıralanır"""

    def __init__(self, metin, anahtar):
        super().__init__(metin)
        self.anahtar = anahtar
        self.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)

    def __lt__(self, o):
        return self.anahtar < o.anahtar


class BulgularPenceresi(Pencerecik):
    """Tarih ve tutar listesi. Açık kalır; satıra çift tıklayınca ana pencere o yere gider."""

    def __init__(self, p, sonuc):
        aciklama = "Bir satıra çift tıklayın, evrakta geçtiği yer açılsın. Başlığa tıklayınca sıralanır."
        if sonuc["taninan"]:
            aciklama += f" Taranmış {sonuc['taninan']} sayfa yazı tanımayla okundu; rakamları evraktan doğrulayın."
        super().__init__(p, "Tarih ve tutar listesi", aciklama, genislik=860)
        self.p, self.bulgular = p, sonuc["bulgular"]
        if sonuc["okunamayan"]:
            adlar = [ad + (f" (s. {no})" if no else "") for ad, no in sonuc["okunamayan"]]
            self.k.ic.addWidget(yazi("Okunamayan: " + ", ".join(adlar[:8])
                                     + (f" ve {len(adlar) - 8} yer daha" if len(adlar) > 8 else ""), "uyari", True))
        self.tur = Secici(["Tarihler", "Tutarlar"])
        self.adet = yazi("", "soluk")
        self.k.satir(self.tur, None, self.adet)
        self.tablo = QTableWidget(0, 4)
        self.tablo.setObjectName("bulgular")
        self.tablo.setMinimumHeight(400)
        self.tablo.setAccessibleName("Bulunan tarih ve tutarlar")
        self.tablo.verticalHeader().hide()
        self.tablo.verticalHeader().setDefaultSectionSize(32)
        self.tablo.setShowGrid(False)
        self.tablo.setWordWrap(False)
        self.tablo.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.tablo.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.tablo.itemActivated.connect(lambda _: self._git())
        self.tablo.itemDoubleClicked.connect(lambda _: self._git())
        self.k.ic.addWidget(self.tablo, 1)
        self.kopyala = dugme("Listeyi kopyala", self._kopyala)
        self.git = dugme("Sayfaya git", self._git)
        self.alt.insertWidget(1, self.kopyala)
        self.alt.insertWidget(2, self.git)
        self.ana.setDefault(False)
        self.tablo.itemSelectionChanged.connect(lambda: self.git.setEnabled(bool(self.tablo.selectedItems())))
        self.tur.degisti.connect(self._doldur)
        if not any(b.tur == "tarih" for b in self.bulgular):
            self.tur.sec(1)
        self._doldur()

    def _doldur(self, *_):
        tutar = self.tur.sira() == 1
        self.gorunen = [b for b in self.bulgular if (b.tur == "tutar") == tutar]
        t = self.tablo
        t.setSortingEnabled(False)
        t.setRowCount(0)
        t.setRowCount(len(self.gorunen))
        t.setHorizontalHeaderLabels(["Tutar" if tutar else "Tarih", "Geçtiği yer", "Evrak", "Sayfa"])
        for n, b in enumerate(self.gorunen):
            ad = os.path.basename(b.yol)
            for s, (metin, anahtar) in enumerate((
                    (b.metin if tutar else f"{b.deger:%d.%m.%Y}", (b.deger, n)), (b.baglam, (b.baglam.casefold(), n)),
                    (ad, (ad.casefold(), n)), (str(b.sayfa) if b.sayfa else "", (b.sayfa, n)))):
                h = _Hucre(metin, anahtar)
                h.setToolTip(metin)
                h.setData(Qt.ItemDataRole.UserRole, n)
                t.setItem(n, s, h)
        baslik = t.horizontalHeader()
        baslik.setHighlightSections(False)
        baslik.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for s, en in ((0, 150), (2, 200), (3, 70)):
            t.setColumnWidth(s, en)
        baslik.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        t.setSortingEnabled(True)
        t.sortByColumn(2 if tutar else 0, Qt.SortOrder.AscendingOrder)
        self.adet.setText(f"{len(self.gorunen)} {'tutar' if tutar else 'tarih'}")
        self.kopyala.setEnabled(bool(self.gorunen))
        self.git.setEnabled(False)

    def _git(self):
        satir = self.tablo.currentRow()
        if satir >= 0:
            b = self.gorunen[self.tablo.item(satir, 0).data(Qt.ItemDataRole.UserRole)]
            self.p.yere_git(b.yol, b.sayfa, b.metin)

    def _kopyala(self):
        """Word'e ve Excel'e tablo olarak yapışır"""
        t = self.tablo
        satirlar = [[t.horizontalHeaderItem(s).text() for s in range(4)]] + [
            [t.item(n, s).text().replace("\t", " ") for s in range(4)] for n in range(t.rowCount())]
        QGuiApplication.clipboard().setText("\n".join("\t".join(s) for s in satirlar))
        self.kopyala.setText("Kopyalandı")


class AyniSayfaPenceresi(Pencerecik):
    """bulunan: [(sonraki sıra, ilk sıra, kesin mi, ilk resim, sonraki resim)]. secim: çıkarılacak sıralar"""

    def __init__(self, ust, bulunan):
        super().__init__(ust, "Aynı sayfalar", "Soldaki sayfa kalır. Sağdakini çıkarmak istiyorsanız anahtarı açın; silme "
                         "geri alınabilir.", "Seçilenleri çıkar", 720)
        govde = QWidget()
        govde.setObjectName("govde")
        d = QVBoxLayout(govde)
        d.setContentsMargins(0, 0, 10, 0)
        d.setSpacing(18)
        self.anahtarlar = {}
        for sonraki, ilk, kesin, resim1, resim2 in bulunan:
            s = QHBoxLayout()
            s.setSpacing(16)
            for no, resim in ((ilk, resim1), (sonraki, resim2)):
                sutun = QVBoxLayout()
                sutun.setSpacing(4)
                e = QLabel()
                e.setPixmap(QPixmap.fromImage(qresim(resim)))
                e.setAccessibleName(f"Sayfa {no + 1}")
                sutun.addWidget(e)
                sutun.addWidget(yazi(f"Sayfa {no + 1}", "soluk"), 0, Qt.AlignmentFlag.AlignHCenter)
                sutun.addStretch(1)
                s.addLayout(sutun)
            sag = QVBoxLayout()
            sag.addWidget(yazi("Birebir aynı" if kesin else "Çok benziyor", "baslik"))
            sag.addWidget(yazi(f"Sayfa {sonraki + 1}, sayfa {ilk + 1} ile aynı." if kesin else
                               "İkinci kez taranmış olabilir. İmza, kaşe ve el yazısı farkına bakıp karar verin.", "soluk", True))
            a = Anahtar()
            a.setChecked(kesin)
            a.setAccessibleName(f"Sayfa {sonraki + 1} çıkarılsın")
            alt = QHBoxLayout()
            alt.addWidget(yazi(f"Sayfa {sonraki + 1} çıkarılsın"))
            alt.addStretch(1)
            alt.addWidget(a)
            sag.addSpacing(8)
            sag.addLayout(alt)
            sag.addStretch(1)
            s.addLayout(sag, 1)
            d.addLayout(s)
            self.anahtarlar[sonraki] = a
        d.addStretch(1)
        alan = QScrollArea()
        alan.setWidgetResizable(True)
        alan.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        alan.setMinimumHeight(420)
        alan.setWidget(govde)
        self.k.ic.addWidget(alan, 1)

    def oku(self):
        siralar = [i for i, a in self.anahtarlar.items() if a.isChecked()]
        if not siralar:
            raise IslemHatasi("Çıkarılacak sayfa seçmediniz.")
        return siralar


class SifreSorPenceresi(Pencerecik):
    """Doğru şifre girilince kapanır; şifre program kapanınca unutulur."""

    def __init__(self, ust, yol):
        super().__init__(ust, "Bu PDF şifreli", f"“{os.path.basename(yol)}” dosyasını açmak için şifresini girin. "
                         "Programın kaydettiği yeni dosyalar şifresiz olur.", "Aç")
        self.yol = yol
        self.sifre = _sifre_alani(self, "Şifre")
        self.sifre.setMaxLength(127)
        self.sifre.setFocus()

    def oku(self):
        with goruntu._kilit:
            dogru = sifreyi_dene(self.yol, self.sifre.text())
        if not dogru:
            self.sifre.selectAll()
            raise IslemHatasi("Şifre yanlış. Büyük-küçük harfe dikkat edip yeniden deneyin.")
        return True


class SifreKoyPenceresi(Pencerecik):
    """secim: şifre"""

    def __init__(self, ust):
        super().__init__(ust, "Şifre koy", "Yeni dosya yalnızca bu şifreyle açılır. Şifre unutulursa dosya açılamaz, "
                         "kurtarma yolu yoktur.", "Kaydet…")
        self.sifre = _sifre_alani(self, "Şifre")
        self.tekrar = _sifre_alani(self, "Şifre, yeniden")
        self.k.ic.addWidget(yazi("En az 6 karakter. Şifreyi dosyayla aynı iletide göndermeyin.", "soluk", True))
        self.sifre.setFocus()

    def oku(self):
        if len(self.sifre.text()) < 6:
            raise IslemHatasi("Şifre en az 6 karakter olmalı.")
        if self.sifre.text() != self.tekrar.text():
            raise IslemHatasi("İki şifre aynı değil.")
        return self.sifre.text()
