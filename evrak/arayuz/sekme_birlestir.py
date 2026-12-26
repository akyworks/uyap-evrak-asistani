"""Birleştir sekmesi: birleştirme, sıkıştırma, boyuta göre bölme."""
import os

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QButtonGroup, QCheckBox, QComboBox, QDoubleSpinBox, QLineEdit, QRadioButton, QVBoxLayout, QWidget

from ..cekirdek import pdf_islem
from . import sor
from .parcalar import Kart, dugme, kaydirmali, yazi

PDF = ("PDF", ".pdf")


def mb(x):
    return f"{x:.2f} MB".replace(".", ",")


class BirlestirSekmesi(QWidget):
    def __init__(self, pencere):
        super().__init__()
        self.p = pencere
        a = pencere.ayarlar

        k = Kart("Listedeki evrakları birleştir", "PDF, TIFF ve görseller soldaki sırayla tek PDF olur.")
        self.numara = k.anahtar("Sayfa numarası bas")
        self.on_ek = QLineEdit("EK-1")
        self.on_ek.setMaximumWidth(220)
        self.on_ek.setAccessibleName("Sayfa numarası ön eki")
        self.numara_ornek = yazi("", "soluk")
        k.satir("Ön ek", self.on_ek, self.numara_ornek, None)
        k.ayrac()
        self.fihrist = k.anahtar("Ek listesi ekle", bool(a["fihrist_aktif"]))
        self.fihrist_baslik = QLineEdit(a["fihrist_baslik"])
        self.fihrist_baslik.setAccessibleName("Ek listesi başlığı")
        self.fihrist_konum = QComboBox()
        self.fihrist_konum.addItems(["Başa", "Sona"])
        self.fihrist_konum.setCurrentText(a["fihrist_konum"])
        self.fihrist_konum.setAccessibleName("Ek listesinin yeri")
        k.satir("Başlık", self.fihrist_baslik, "Yeri", self.fihrist_konum)
        k.ayrac()
        self.resme_cevir = QCheckBox("Dosyayı küçültmek için sayfaları resme çevir (yazılar seçilemez olur)")
        self.birlestir_dugme = dugme("Birleştir", self.birlestir, ana=True)
        self.ozet = yazi("", "soluk")
        k.satir(self.resme_cevir, None)
        k.satir(self.ozet, None, self.birlestir_dugme)

        k2 = Kart("Seçili PDF'i sıkıştır")
        self.sikistir_dosya = yazi("", "soluk")
        k2.satir(self.sikistir_dosya)
        self.akilli = QRadioButton("Akıllı: yazılar aynen kalır, görseller küçülür")
        self.agresif = QRadioButton("Agresif: her sayfa resme çevrilir, taranmış evrak için")
        self.akilli.setChecked(True)
        self._grup = QButtonGroup(self)
        for d in (self.akilli, self.agresif):
            self._grup.addButton(d)
            k2.satir(d, None)
        self.sikistir_dugme = dugme("Sıkıştır", self.sikistir)
        k2.satir(None, self.sikistir_dugme)

        k3 = Kart("Seçili PDF'i MB sınırına göre böl", "Sayfalar bölünmez; her parça sınırın altında kalır.")
        self.bol_dosya = yazi("", "soluk")
        k3.satir(self.bol_dosya)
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
        k3.satir("Her parça en çok", self.sinir, yazi("UYAP için 9,5 MB önerilir", "soluk"), None, self.bol_dugme)

        d = QVBoxLayout(self)
        d.setContentsMargins(0, 0, 0, 0)
        d.addWidget(kaydirmali(k, k2, k3))

        self.numara.toggled.connect(self.yenile)
        self.on_ek.textChanged.connect(self.yenile)
        self.fihrist.toggled.connect(self.yenile)
        self.fihrist.toggled.connect(lambda v: pencere.ayar("fihrist_aktif", v))
        self.fihrist_konum.currentTextChanged.connect(lambda v: pencere.ayar("fihrist_konum", v))
        self.fihrist_baslik.editingFinished.connect(
            lambda: pencere.ayar("fihrist_baslik", self.fihrist_baslik.text().strip() or "EK LİSTESİ"))

    def yenile(self, *_):
        yollar, mesgul = self.p.liste.yollar(), self.p.isler.calisiyor
        disarida = len(pdf_islem.birlestirilemeyenler(yollar))
        girecek = len(yollar) - disarida
        self.on_ek.setEnabled(self.numara.isChecked())
        on_ek = self.on_ek.text().strip()
        self.numara_ornek.setText(f"Örnek: {on_ek + ' | ' if on_ek else ''}Sayfa 1 / 5")
        self.fihrist_baslik.setEnabled(self.fihrist.isChecked())
        self.fihrist_konum.setEnabled(self.fihrist.isChecked())
        self.ozet.setText("Soldan evrak ekleyin" if not yollar else f"{girecek} evrak birleştirilecek"
                          + (f", {disarida} evrak dışarıda kalacak (UDF, Word)" if disarida else ""))
        self.birlestir_dugme.setEnabled(girecek > 0 and not mesgul)
        pdf = self.p.secili_pdf()
        for e in (self.sikistir_dosya, self.bol_dosya):
            e.setText(os.path.basename(pdf) if pdf else "Soldan tek bir PDF seçin")
        for d in (self.sikistir_dugme, self.bol_dugme):
            d.setEnabled(bool(pdf) and not mesgul)

    # ---------------------------------------------------------------- işlemler
    def birlestir(self):
        yollar = self.p.liste.yollar()
        disarida = pdf_islem.birlestirilemeyenler(yollar)
        if disarida:
            adlar = "\n".join("• " + os.path.basename(y) for y in disarida[:12])
            if len(disarida) > 12:
                adlar += f"\n… ve {len(disarida) - 12} evrak daha"
            if not sor.onayla(self.p, "Bazı evraklar birleştirilemez",
                              f"Şunlar birleşik PDF'e girmeyecek:\n{adlar}\n\nGirmeleri için önce PDF'e çevirin.",
                              "Diğerlerini birleştir"):
                return
            yollar = [y for y in yollar if y not in disarida]
        hedef = sor.kaydet_yeri(self.p, "Birleştirilmiş PDF'i kaydet",
                                os.path.join(os.path.dirname(yollar[0]), "birlestirilmis_evrak.pdf"), PDF)
        if not hedef:
            return
        ayar = dict(mod=pdf_islem.AGRESIF if self.resme_cevir.isChecked() else pdf_islem.AKILLI,
                    numara=self.numara.isChecked(), numara_on_ek=self.on_ek.text(), ek_listesi=self.fihrist.isChecked(),
                    ek_basligi=self.fihrist_baslik.text(), ek_sona=self.fihrist_konum.currentText() == "Sona")
        n = len(yollar)

        def tamam(r):
            eksik = f" {len(disarida)} evrak dışarıda kaldı." if disarida else ""
            self.p.sonuc(f"{n} evrak birleştirildi: {r['sayfa']} sayfa, {mb(r['yeni_mb'])}.{eksik}", hedef)
        self.p.isler.baslat("Evraklar birleştiriliyor",
                            lambda ilerleme: pdf_islem.birlestir(yollar, hedef, ilerleme=ilerleme, **ayar), tamam)

    def sikistir(self):
        kaynak = self.p.secili_pdf()
        hedef = sor.kaydet_yeri(self.p, "Sıkıştırılmış PDF'i kaydet", self.p.yaninda(kaynak, "kucuk_"), PDF)
        if not hedef:
            return
        mod = pdf_islem.AGRESIF if self.agresif.isChecked() else pdf_islem.AKILLI

        def tamam(r):
            if r["kuculdu"]:
                self.p.sonuc(f"PDF küçüldü: {mb(r['eski_mb'])} yerine {mb(r['yeni_mb'])}.", hedef)
            else:
                self.p.sonuc(f"PDF daha fazla küçülmedi ({mb(r['eski_mb'])}); aynısı kaydedildi.", hedef)
        self.p.isler.baslat("PDF sıkıştırılıyor",
                            lambda ilerleme: pdf_islem.sikistir(kaynak, hedef, mod, ilerleme), tamam)

    def bol(self):
        kaynak = self.p.secili_pdf()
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
