"""Birleştir sekmesi: birleştirme, sıkıştırma, boyuta göre bölme."""
import os

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QDoubleSpinBox, QLineEdit, QVBoxLayout, QWidget

from ..cekirdek import aktar, pdf_islem
from ..cekirdek.gecici import GeciciKlasor
from . import sor
from .anahtar import Anahtar
from .cam import Secici
from .parcalar import Kart, dugme, kaydirmali, yazi

PDF = ("PDF", ".pdf")


def mb(x):
    return f"{x:.2f} MB".replace(".", ",")


class BirlestirSekmesi(QWidget):
    def __init__(self, pencere):
        super().__init__()
        self.p = pencere
        a = pencere.ayarlar

        k = Kart("Evrakları birleştir", "Listedeki sırayla tek PDF olur.", "birlestir")
        self.numara = k.anahtar("Sayfa numarası", aciklama="Her sayfaya ek ve sayfa numarası basar.")
        self.on_ek = QLineEdit("EK-1")
        self.on_ek.setFixedWidth(120)
        self.on_ek.setAccessibleName("Sayfa numarası ön eki")
        self.numara_ornek = yazi("", "soluk", True)
        k.acilan(self.numara, self.on_ek, self.numara_ornek)
        self.ayri_ek, self.bastan = Anahtar(), Anahtar()
        self.ayri_ek.setChecked(True)
        for a_, ad in ((self.ayri_ek, "Her evrak ayrı ek, ek numarası ilerlesin"),
                       (self.bastan, "Sayfa sayısı her ekte baştan başlasın")):
            a_.setAccessibleName(ad)
            k.acilan(self.numara, yazi(ad, "soluk", True), a_)
            a_.toggled.connect(self.yenile)
        self.ayri_ek.toggled.connect(self.bastan.setEnabled)
        self.fihrist = k.anahtar("Ek listesi", bool(a["fihrist_aktif"]), "Eklerin adını ve sayfa aralığını gösteren bir sayfa ekler.")
        self.fihrist_baslik = QLineEdit(a["fihrist_baslik"])
        self.fihrist_baslik.setAccessibleName("Ek listesi başlığı")
        self.fihrist_konum = Secici(["Başa", "Sona"])
        self.fihrist_konum.sec(int(a["fihrist_konum"] == "Sona"))
        k.acilan(self.fihrist, self.fihrist_baslik, self.fihrist_konum)
        self.kapak = k.anahtar("Ek kapağı", bool(a["ek_kapagi"]), "Her ekin önüne numarasını ve adını yazan bir sayfa koyar.")
        self.delil = k.anahtar("Delil listesi", bool(a["delil_listesi"]), "Dilekçenize eklemeniz için ayrı bir dosya yapar.")
        self.delil_turu = Secici(["UDF", "Word"])
        self.delil_turu.sec(int(a["delil_turu"] == "Word"))
        self.delil_turu.setAccessibleName("Delil listesinin türü")
        k.acilan(self.delil, yazi("Birleşik PDF'in yanına kaydedilir.", "soluk", True), self.delil_turu)
        self.resme_cevir = k.anahtar("Küçült", aciklama="Sayfaları resme çevirir; yazılar seçilemez ve aranamaz olur.")
        self.birlestir_dugme = dugme("Birleştir", self.birlestir, ana=True)
        self.ozet = yazi("", "soluk", True)
        k.satir(self.ozet, self.birlestir_dugme).setStretch(0, 1)

        k2 = Kart("Sıkıştır", " ", "sikistir")
        self.sikistir_dosya = k2.aciklama
        self.yontem = Secici(["Akıllı", "Agresif"])
        self.yontem_aciklama = yazi("", "soluk", True)
        self.sikistir_dugme = dugme("Sıkıştır", self.sikistir)
        k2.satir(self.yontem, self.yontem_aciklama, self.sikistir_dugme).setStretch(1, 1)

        k3 = Kart("Boyuta göre böl", " ", "bol")
        self.bol_dosya = k3.aciklama
        self.sinir = QDoubleSpinBox()
        self.sinir.setLocale(QLocale(QLocale.Language.Turkish))
        self.sinir.setRange(0.1, 1000)
        self.sinir.setDecimals(1)
        self.sinir.setSingleStep(0.5)
        self.sinir.setValue(9.5)
        self.sinir.setSuffix(" MB")
        self.sinir.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        self.sinir.setFixedWidth(90)
        self.sinir.setAccessibleName("Parça sınırı")
        self.bol_dugme = dugme("Böl", self.bol)
        k3.satir(self.sinir, yazi("Parça sınırı. UYAP için 9,5 MB önerilir.", "soluk", True), self.bol_dugme)

        d = QVBoxLayout(self)
        d.setContentsMargins(0, 0, 0, 0)
        self.kartlar = k, k2, k3
        d.addWidget(kaydirmali(*self.kartlar))

        for e in (self.numara, self.fihrist, self.kapak, self.delil):
            e.toggled.connect(self.yenile)
        self.on_ek.textChanged.connect(self.yenile)
        self.yontem.degisti.connect(self.yenile)
        self.fihrist.toggled.connect(lambda v: pencere.ayar("fihrist_aktif", v))
        self.fihrist_konum.degisti.connect(lambda i: pencere.ayar("fihrist_konum", ("Başa", "Sona")[i]))
        self.fihrist_baslik.editingFinished.connect(
            lambda: pencere.ayar("fihrist_baslik", self.fihrist_baslik.text().strip() or "EK LİSTESİ"))

        self.kapak.toggled.connect(lambda v: pencere.ayar("ek_kapagi", v))
        self.delil.toggled.connect(lambda v: pencere.ayar("delil_listesi", v))
        self.delil_turu.degisti.connect(lambda i: pencere.ayar("delil_turu", ("UDF", "Word")[i]))

    def _secenekler(self):
        """Dava dosyasına giren seçenekler: ad → (okuma, yazma)"""
        def anahtar(e):
            return e.isChecked, lambda v: e.setChecked(bool(v))

        def alan(e):
            return e.text, lambda v: e.setText(str(v))

        def secici(e):
            return e.sira, lambda v: e.sec(int(bool(v)))
        return {"numara": anahtar(self.numara), "on_ek": alan(self.on_ek), "ayri_ek": anahtar(self.ayri_ek),
                "bastan": anahtar(self.bastan), "ek_listesi": anahtar(self.fihrist), "ek_basligi": alan(self.fihrist_baslik),
                "ek_sona": secici(self.fihrist_konum), "kapak": anahtar(self.kapak), "delil": anahtar(self.delil),
                "delil_turu": secici(self.delil_turu), "resme_cevir": anahtar(self.resme_cevir)}

    def durum(self) -> dict:
        return {ad: oku() for ad, (oku, _) in self._secenekler().items()}

    def durum_ver(self, d):
        for ad, (_, yaz) in self._secenekler().items():
            if ad in d:
                yaz(d[ad])

    def yenile(self, *_):
        # Kapak ve listeler ekleri EK-1, EK-2 diye sayar; sayfa damgası başka numara yazmasın
        sayili = any(e.isChecked() for e in (self.fihrist, self.kapak, self.delil))
        if sayili:
            self.ayri_ek.setChecked(True)
        self.ayri_ek.setEnabled(not sayili)
        self.ayri_ek.setToolTip("Ek kapağı, ek listesi ya da delil listesi açıkken ek numarası hep ilerler" if sayili else "")
        yollar, mesgul = self.p.liste.yollar(), self.p.isler.calisiyor
        islenen = len(self.p.guncel_calismalar())
        on_ek = self.on_ek.text().strip()
        ayri = self.ayri_ek.isChecked()
        ilk, ikinci = (f"{ad} | " if ad else "" for ad in pdf_islem.ek_adlari(on_ek, 2))
        self.numara_ornek.setText(f"Örnek: {ilk}Sayfa 1 / 5" + (
            f", sonraki evrak {ikinci}Sayfa {'1 / 3' if self.bastan.isChecked() else '3 / 5'}" if ayri else ""))
        self.yontem_aciklama.setText("Taranmış evrak için. Her sayfa resme çevrilir." if self.yontem.sira()
                                     else "Yazılar aynen kalır, görseller küçülür.")
        self.ozet.setText("Önce evrak ekleyin" if not yollar else f"{len(yollar)} evrak birleştirilecek"
                          + (f". Düzenlediğiniz {islenen} evrak son hâliyle girer." if islenen else ""))
        self.birlestir_dugme.setEnabled(bool(yollar) and not mesgul)
        pdf = self.p.secili_pdf()
        for e in (self.sikistir_dosya, self.bol_dosya):
            e.setText(os.path.basename(pdf) if pdf else "Sağdaki listeden tek bir PDF seçin")
        for d in (self.sikistir_dugme, self.bol_dugme):
            d.setEnabled(bool(pdf) and not mesgul)

    # ---------------------------------------------------------------- işlemler
    def birlestir(self):
        yollar, calismalar = self.p.liste.yollar(), self.p.calisma_kopyalari()
        if not self.p.sifre_al(yollar + [s.kaynak for c in calismalar.values() for s in c]):
            return
        if self.numara.isChecked() and not self.p.numara_onayi(yollar):
            return
        hedef = sor.kaydet_yeri(self.p, "Birleştirilmiş PDF'i kaydet",
                                os.path.join(os.path.dirname(yollar[0]), "birlestirilmis_evrak.pdf"), PDF)
        if not hedef:
            return
        ayar = dict(mod=pdf_islem.AGRESIF if self.resme_cevir.isChecked() else pdf_islem.AKILLI,
                    numara=self.numara.isChecked(), numara_on_ek=self.on_ek.text(),
                    ayri_ek=self.ayri_ek.isChecked(), bastan=self.bastan.isChecked(), ek_listesi=self.fihrist.isChecked(),
                    ek_basligi=self.fihrist_baslik.text(), ek_sona=self.fihrist_konum.sira() == 1,
                    kapak=self.kapak.isChecked(),
                    delil=(".udf", ".docx")[self.delil_turu.sira()] if self.delil.isChecked() else "")
        n = len(yollar)

        def tamam(r):
            eksik = ", ".join(f"“{os.path.basename(y)}”" for y in r["eksik"])
            eksik = f" Bazı yazılar aktarılmamış olabilir: {eksik}. Birleşik PDF'i bu belgeyle karşılaştırın." if eksik else ""
            self.p.sonuc(f"{n} evrak birleştirildi: {r['sayfa']} sayfa, {mb(r['yeni_mb'])}."
                         + (" Delil listesi yanına kaydedildi." if r["delil"] else "") + eksik, hedef)

        def birlestir(ilerleme):
            # Üzerinde çalışılan evrak listedeki dosyayla değil, son hâliyle girer: karartılan yer açık kalmaz
            with GeciciKlasor("evrak-birlestir-") as klasor:
                yerine = {}
                for i, (yol, sayfalar) in enumerate(calismalar.items()):
                    if yol in yollar:
                        yerine[yol] = os.path.join(klasor, f"{i}.pdf")
                        aktar.pdf_yaz(yerine[yol], sayfalar, ilerleme=lambda *_: ilerleme(0, n))
                return pdf_islem.birlestir(yollar, hedef, ilerleme=ilerleme, yerine=yerine, **ayar)
        self.p.isler.baslat("Evraklar birleştiriliyor", birlestir, tamam)

    def sikistir(self):
        kaynak = self.p.secili_pdf()
        if not self.p.ozgunle_devam(kaynak) or not self.p.sifre_al([kaynak]):
            return
        hedef = sor.kaydet_yeri(self.p, "Sıkıştırılmış PDF'i kaydet", self.p.yaninda(kaynak, "kucuk_"), PDF)
        if not hedef:
            return
        mod = pdf_islem.AGRESIF if self.yontem.sira() else pdf_islem.AKILLI

        def tamam(r):
            if r["kuculdu"]:
                self.p.sonuc(f"PDF küçüldü: {mb(r['eski_mb'])} yerine {mb(r['yeni_mb'])}.", hedef)
            else:
                self.p.sonuc(f"PDF daha fazla küçülmedi ({mb(r['eski_mb'])}); aynısı kaydedildi.", hedef)
        self.p.isler.baslat("PDF sıkıştırılıyor",
                            lambda ilerleme: pdf_islem.sikistir(kaynak, hedef, mod, ilerleme), tamam)

    def bol(self):
        kaynak = self.p.secili_pdf()
        if not self.p.ozgunle_devam(kaynak) or not self.p.sifre_al([kaynak]):
            return
        klasor = sor.klasor_sec(self.p, "Parçaların kaydedileceği klasör", os.path.dirname(kaynak))
        if not klasor:
            return
        sinir = self.sinir.value()

        def tamam(parcalar):
            self.p.sonuc(f"PDF {len(parcalar)} parçaya bölündü.", klasor)
            asan = [os.path.basename(y) for y, _, asti in parcalar if asti]
            if asan:
                sor.uyar(self.p, "Bazı parçalar sınırı aşıyor",
                         "Şu dosyalardaki tek sayfa bile sınırdan büyük. Önce PDF'i sıkıştırmayı deneyin:\n"
                         + "\n".join("• " + a for a in asan[:12]))
        self.p.isler.baslat("PDF bölünüyor",
                            lambda ilerleme: pdf_islem.boyuta_gore_bol(kaynak, klasor, sinir, ilerleme), tamam)
