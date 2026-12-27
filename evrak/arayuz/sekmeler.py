"""Sayfa, dönüştürme ve araç işlemleri. Her işlem listede seçili tek evraka uygulanır."""
import os

from PySide6.QtCore import QObject
from PySide6.QtGui import QAction

from ..cekirdek import bulgular, docx_pdf, goruntu, metaveri, metin, pdf_cevir, pdf_islem, udf, udf_pdf, word, yazi_tanima
from ..cekirdek.imza import eimza_bilgisi_al
from ..cekirdek.ortak import GORSEL_UZANTILARI, IslemHatasi, hedefi_denetle, pdf_ac, sifreli_mi, uzanti
from . import islem_pencereleri as pencereler
from . import sor

PDF, UDF, WORD = ("PDF", ".pdf"), ("UYAP belgesi", ".udf"), ("Word belgesi", ".docx")


SIMGELER = {
    "Sayfaları görüntüle ve düzenle": "goruntule", "Sayfa döndür": "saga", "Boş sayfaları temizle": "bos_sayfa",
    "Sayfa aralığını ayır": "aralik", "Her sayfayı ayrı dosya yap": "tek_tek",
    "Aynı sayfaları bul": "ayni", "Tarih ve tutar listesi": "takvim",
    "PDF'ten UDF'e": "belge_u", "Word'den UDF'e": "belge_u", "PDF'ten Word'e": "belge_w", "UDF'den Word'e": "belge_w",
    "UDF'den PDF'e": "belge_p", "Word'den PDF'e": "belge_p", "Yazıyı çıkar": "metin",      # çevrilen türün harfi
    "e-İmza bilgisi": "imza", "Aslı Gibidir kaşesi": "kase", "Filigran": "filigran",
    "Sayfa numarası": "numara", "Ek kapağı": "kapak", "Karartma": "karart",
    "Gizli bilgileri temizle": "temizle", "PDF'e şifre koy": "kilit", "PDF şifresini kaldır": "kilit_acik"}


def tek_adim(islev):
    """Yarıda kesilemeyen işlem: ilerleme hemen “Kaydediliyor” olur."""
    def calis(ilerleme):
        ilerleme(1, 1)
        return islev()
    return calis


def sayi_listesi(sayilar, en_cok=20):
    return ", ".join(map(str, sayilar[:en_cok])) + (f" ve {len(sayilar) - en_cok} sayfa daha"
                                                    if len(sayilar) > en_cok else "")


class IslemGrubu(QObject):
    """isler(): [(işlem, uzantılar, işlev)]
    uzantılar None ise işlem seçili evraka değil listenin tamamına uygulanır; işlev bütün yolları alır."""

    def __init__(self, pencere):
        super().__init__(pencere)
        self.p = pencere
        self.islemler = {}               # işlem adı → (eylem, uzantılar)
        self.sifresiz = []               # şifreli PDF'te şifre sorulmadan çalışan işlevler
        self.soru_yok = []               # düzenlenmiş evrakta “özgün dosyayla devam” sorusu gerekmeyenler
        for ad, uzantilar, islev in self.isler():
            e = QAction(ad, self)
            e.triggered.connect(lambda _=False, islev=islev, hepsi=uzantilar is None: self._baslat(islev, hepsi))
            self.islemler[ad] = e, uzantilar

    def yenile(self):
        yol = self.p.secili()
        for e, uzantilar in self.islemler.values():
            e.setEnabled((self.p.liste.count() > 0 if uzantilar is None else bool(yol) and uzanti(yol) in uzantilar)
                         and not self.p.isler.calisiyor)

    def _baslat(self, islev, hepsi=False):
        if hepsi:
            yollar = self.p.liste.yollar()
            if self.p.sifre_al(yollar):
                islev(yollar)
            return
        yol = self.p.secili()
        if islev not in self.soru_yok and not self.p.ozgunle_devam(yol):
            return
        if islev in self.sifresiz or self.p.sifre_al([yol]):
            islev(yol)

    # ---------------------------------------------------------------- ortak adımlar
    def sayfa_sayisi(self, yol):
        """PDF açılamazsa kullanıcıya söyler ve 0 döner."""
        try:
            with pdf_ac(yol) as doc:
                return len(doc)
        except IslemHatasi as e:
            sor.uyar(self.p, "Evrak açılamadı", str(e))
            return 0

    def imza_onayi(self, yol):
        return eimza_bilgisi_al(yol)["durum"] == "yok" or sor.onayla(
            self.p, "Evrakta e-imza var", "Yeni dosyada e-imza bulunmaz. Açtığınız imzalı dosya değişmez; onu saklayın.",
            "Yine de devam et")

    def hedef(self, yol, baslik, on_ek="", tur=PDF):
        onerilen = self.p.yaninda(yol, on_ek)
        return sor.kaydet_yeri(self.p, baslik, os.path.splitext(onerilen)[0] + tur[1], tur)

    def calistir(self, ad, islev, mesaj, hedef):
        """mesaj: metin ya da sonucu alıp metin döndüren işlev"""
        self.p.isler.baslat(ad, islev, lambda r: self.p.sonuc(mesaj(r) if callable(mesaj) else mesaj, hedef))


class SayfaIslemleri(IslemGrubu):
    def isler(self):
        pdf = (".pdf",)
        self.soru_yok = [self.p.evrak_ac, self.ayni_sayfalar]
        return [("Sayfaları görüntüle ve düzenle", goruntu.ACILABILEN, self.p.evrak_ac),
                ("Sayfa döndür", pdf, self.dondur),
                ("Boş sayfaları temizle", pdf, self.bos_sayfalar),
                ("Aynı sayfaları bul", goruntu.ACILABILEN, self.ayni_sayfalar),
                ("Sayfa aralığını ayır", pdf, self.ayir),
                ("Her sayfayı ayrı dosya yap", pdf, self.tek_tek)]

    def ayni_sayfalar(self, yol):
        self.p.evrak_ac(yol)
        if self.p.sayfada():
            self.p.goruntuleyici.ayni_sayfalar()

    def dondur(self, yol):
        adet = self.sayfa_sayisi(yol)
        w = adet and pencereler.DondurPenceresi(self.p, adet)
        if not w or not w.exec() or not self.imza_onayi(yol):
            return
        hedef = self.hedef(yol, "Döndürülmüş PDF'i kaydet", "donduruldu_")
        if hedef:
            self.calistir("Sayfalar döndürülüyor", tek_adim(lambda: pdf_islem.dondur(yol, hedef, **w.secim)),
                          f"{len(w.secim['sayfalar'])} sayfa döndürüldü.", hedef)

    def ayir(self, yol):
        adet = self.sayfa_sayisi(yol)
        w = adet and pencereler.AyirPenceresi(self.p, adet)
        if not w or not w.exec():
            return
        hedef = self.hedef(yol, "Ayrılan sayfaları kaydet", "secili_sayfalar_")
        if hedef:
            self.calistir("Sayfalar ayrılıyor",
                          tek_adim(lambda: pdf_islem.sayfalari_ayir(yol, hedef, w.secim["sayfalar"])),
                          f"{len(w.secim['sayfalar'])} sayfa ayrı dosyaya kaydedildi.", hedef)

    def tek_tek(self, yol):
        klasor = sor.klasor_sec(self.p, "Sayfaların kaydedileceği klasör", os.path.dirname(yol))
        if klasor:
            self.calistir("Sayfalar ayrı dosya yapılıyor", lambda i: pdf_islem.sayfa_sayfa_bol(yol, klasor, i),
                          lambda r: f"{len(r)} sayfa ayrı dosya olarak kaydedildi.", klasor)

    def bos_sayfalar(self, yol):
        def bulundu(boslar):
            adet = self.sayfa_sayisi(yol)
            if not boslar:
                self.p.sonuc("Boş sayfa bulunamadı.")
            elif len(boslar) == adet:
                sor.uyar(self.p, "Bütün sayfalar boş görünüyor", "Evrakta kaydedilecek dolu sayfa kalmıyor.")
            elif sor.onayla(self.p, f"{len(boslar)} boş sayfa bulundu",
                            f"Boş görünen sayfalar: {sayi_listesi([i + 1 for i in boslar])}\n\n"
                            "Bunlar yeni dosyaya alınmayacak; açtığınız dosya değişmez.", "Çıkar ve kaydet…") \
                    and self.imza_onayi(yol):
                hedef = self.hedef(yol, "Temizlenmiş PDF'i kaydet", "bos_sayfasiz_")
                kalan = [i for i in range(adet) if i not in set(boslar)]
                if hedef:
                    self.calistir("Boş sayfalar çıkarılıyor",
                                  tek_adim(lambda: pdf_islem.sayfalari_ayir(yol, hedef, kalan)),
                                  f"{len(boslar)} boş sayfa çıkarıldı.", hedef)
        self.p.isler.baslat("Boş sayfalar aranıyor", lambda i: pdf_islem.bos_sayfalari_bul(yol, i), bulundu)


class DonusturmeIslemleri(IslemGrubu):
    def isler(self):
        okunan = (".pdf", ".udf", ".docx") + (GORSEL_UZANTILARI if yazi_tanima.tanima_var() else ())
        self.soru_yok = [self.metin]
        return [("PDF'ten UDF'e", (".pdf",), self.pdf_udf),
                ("PDF'ten Word'e", (".pdf",), self.pdf_word),
                ("UDF'den PDF'e", (".udf",), self.udf_pdf),
                ("UDF'den Word'e", (".udf",), self.udf_word),
                ("Word'den UDF'e", (".docx",), self.word_udf),
                ("Word'den PDF'e", (".docx",), self.word_pdf),
                ("Yazıyı çıkar", okunan, self.metin)]

    @staticmethod
    def _ozet(r):
        m = f"{r['paragraf']} paragraf, {r['resim']} resim aktarıldı."
        m += f" {r['atlanan']} çizim aktarılamadı; elle ekleyin." if r.get("atlanan") else ""
        if r.get("disarida"):
            bolumler = " ve ".join(filter(None, (", ".join(r["disarida"][:-1]), r["disarida"][-1])))
            m += f" Belgedeki {bolumler} yazısı UDF'e aktarılmadı; elle ekleyin."
        return m

    def pdf_udf(self, yol):
        hedef = self.hedef(yol, "UDF olarak kaydet", tur=UDF)

        def cevir(ilerleme):
            hedefi_denetle(hedef, [yol])
            belge = udf.UdfBelge()
            r = pdf_cevir.pdf_den_udf(yol, belge, 510, False, [], ilerleme=ilerleme)
            ilerleme(1, 1)
            belge.kaydet(hedef)
            return r
        if hedef:
            self.calistir("PDF, UDF'e çevriliyor", cevir, self._ozet, hedef)

    def pdf_word(self, yol):
        hedef = self.hedef(yol, "Word belgesi olarak kaydet", tur=WORD)
        if hedef:
            self.calistir("PDF, Word'e çevriliyor", lambda i: pdf_cevir.pdf_den_docx(yol, hedef, ilerleme=i),
                          self._ozet, hedef)

    def udf_pdf(self, yol):
        if not self.imza_onayi(yol):
            return
        hedef = self.hedef(yol, "PDF olarak kaydet")

        def mesaj(r):
            if not r["bicimli"]:
                return "UDF'nin yalnızca yazısı aktarıldı; biçimi okunamadı."
            return f"UDF, {r['sayfa']} sayfalık PDF'e çevrildi." + (
                f" {r['atlanan']} resim aktarılamadı." if r["atlanan"] else "")
        if hedef:
            self.calistir("UDF, PDF'e çevriliyor", tek_adim(lambda: udf_pdf.udf_den_pdf(yol, hedef)), mesaj, hedef)

    def udf_word(self, yol):
        hedef = self.hedef(yol, "Word belgesi olarak kaydet", tur=WORD)
        if hedef:
            self.calistir("UDF, Word'e çevriliyor", tek_adim(lambda: word.udf_den_docx(yol, hedef)),
                          lambda r: "UDF, Word belgesine çevrildi." if r["bicimli"]
                          else "UDF'nin yalnızca yazısı aktarıldı; biçimi okunamadı.", hedef)

    def word_udf(self, yol):
        hedef = self.hedef(yol, "UDF olarak kaydet", tur=UDF)

        def cevir():
            hedefi_denetle(hedef, [yol])
            belge, r, _ = udf.docx_to_udf_cevir(yol)
            belge.kaydet(hedef)
            return r
        if hedef:
            self.calistir("Word belgesi UDF'e çevriliyor", tek_adim(cevir), self._ozet, hedef)

    def word_pdf(self, yol):
        hedef = self.hedef(yol, "PDF olarak kaydet")

        def mesaj(r):
            m = f"Word belgesi {r['sayfa']} sayfalık PDF'e çevrildi."
            if r["eksik"]:
                ornek = ", ".join(f"“{k}”" for k in r["eksik"][:3])
                m += f" Bazı yazılar aktarılmamış olabilir ({ornek}); PDF'i belgeyle karşılaştırın."
            return m
        if hedef:
            self.calistir("Word belgesi PDF'e çevriliyor", lambda i: docx_pdf.word_den_pdf(yol, hedef, i), mesaj, hedef)

    def metin(self, yol):
        def tamam(r):
            if any(s.strip() for s in r["sayfalar"]):
                pencereler.MetinPenceresi(self.p, os.path.basename(yol), r).exec()
            else:
                sor.uyar(self.p, "Metin bulunamadı", "Bu evrakta okunabilir yazı yok.")
        self.p.isler.baslat("Metin okunuyor", lambda i: metin.belge_oku(yol, i), tamam)


class AracIslemleri(IslemGrubu):
    def isler(self):
        self.sifresiz = [self.imza]      # imza bilgisi dosyanın ham hâlinden okunur
        self.soru_yok = [self.imza, self.karart]
        return [("Tarih ve tutar listesi", None, self.bulgular),
                ("e-İmza bilgisi", (".pdf", ".udf"), self.imza),
                ("Aslı Gibidir kaşesi", (".pdf",), self.kase),
                ("Filigran", (".pdf",), self.filigran),
                ("Sayfa numarası", (".pdf",), self.numara),
                ("Ek kapağı", (".pdf",), self.kapak),
                ("Karartma", goruntu.ACILABILEN, self.karart),
                ("Gizli bilgileri temizle", (".pdf", ".docx"), self.metaveri),
                ("PDF'e şifre koy", (".pdf",), self.sifre_koy),
                ("PDF şifresini kaldır", (".pdf",), self.sifre_kaldir)]

    def bulgular(self, yollar):
        def tamam(r):
            if not r["bulgular"] and not r["okunamayan"]:
                self.p.sonuc("Evraklarda tarih ya da tutar bulunamadı.")
                return
            self.p.bulgu_penceresi = pencereler.BulgularPenceresi(self.p, r)
            self.p.bulgu_penceresi.show()
        self.p.isler.baslat("Evraklar okunuyor", lambda i: bulgular.tara(yollar, i), tamam)

    def sifre_koy(self, yol):
        w = self.imza_onayi(yol) and pencereler.SifreKoyPenceresi(self.p)
        hedef = w and w.exec() and self.hedef(yol, "Şifreli PDF'i kaydet", "sifreli_")
        if hedef:
            self.calistir("PDF şifreleniyor", tek_adim(lambda: pdf_islem.sifre_koy(yol, hedef, w.secim)),
                          "Şifreli PDF kaydedildi.", hedef)

    def sifre_kaldir(self, yol):
        if not self.sayfa_sayisi(yol):
            return
        if not sifreli_mi(yol):
            self.p.sonuc("Bu PDF zaten şifresiz.")
            return
        hedef = self.imza_onayi(yol) and self.hedef(yol, "Şifresiz PDF'i kaydet", "sifresiz_")
        if hedef:
            self.calistir("Şifre kaldırılıyor", tek_adim(lambda: pdf_islem.sifre_kaldir(yol, hedef)),
                          "Şifresiz kopya kaydedildi.", hedef)

    def imza(self, yol):
        pencereler.ImzaPenceresi(self.p, os.path.basename(yol), eimza_bilgisi_al(yol)).exec()

    def _bas(self, yol, pencere_sinifi, ayar_adlari, islev, baslik, on_ek, ad, mesaj):
        adet = self.sayfa_sayisi(yol)
        w = adet and pencere_sinifi(self.p, adet, self.p.ayarlar)
        if not w or not w.exec():
            return
        for ayar, deger in ayar_adlari(w.secim).items():
            self.p.ayar(ayar, deger)
        hedef = self.imza_onayi(yol) and self.hedef(yol, baslik, on_ek)
        if hedef:
            self.calistir(ad, tek_adim(lambda: islev(yol, hedef, **w.secim)), mesaj, hedef)

    def kase(self, yol):
        self._bas(yol, pencereler.KasePenceresi,
                  lambda s: dict(kase_baslik=s["satirlar"][0], avukat_bilgisi=s["satirlar"][1], kase_konum=s["konum"],
                                 kase_renk=s["renk"]),
                  pdf_islem.kase_bas, "Kaşeli PDF'i kaydet", "kaseli_", "Kaşe basılıyor",
                  lambda n: f"{n} sayfaya kaşe basıldı.")

    def filigran(self, yol):
        self._bas(yol, pencereler.FiligranPenceresi,
                  lambda s: dict(filigran_metin=s["metin"], filigran_renk=s["renk"], filigran_opaklik=s["opaklik"],
                                 filigran_arkada=s["arkada"]),
                  pdf_islem.filigran_bas, "Filigranlı PDF'i kaydet", "filigranli_", "Filigran ekleniyor",
                  lambda n: f"{n} sayfaya filigran eklendi.")

    def numara(self, yol):
        if not self.p.numara_onayi([yol]):
            return
        self._bas(yol, pencereler.NumaraPenceresi, lambda s: {}, pdf_islem.numara_ekle, "Numaralı PDF'i kaydet", "numarali_",
                  "Sayfalar numaralanıyor", lambda n: f"{n} sayfa numaralandı.")

    def kapak(self, yol):
        self._bas(yol, lambda ust, adet, ayarlar: pencereler.KapakPenceresi(ust, pdf_islem.ek_adi(yol)), lambda s: {},
                  pdf_islem.kapak_ekle, "Kapaklı PDF'i kaydet", "kapakli_", "Ek kapağı ekleniyor", "Ek kapağı eklendi.")

    def karart(self, yol):
        w = pencereler.KarartmaPenceresi(self.p)
        if not w.exec():
            return
        self.p.evrak_ac(yol)
        if self.p.sayfada():
            self.p.goruntuleyici.karartma_bul(w.secim)

    def metaveri(self, yol):
        if not self.imza_onayi(yol):
            return
        word_mu = uzanti(yol) == ".docx"
        hedef = self.hedef(yol, "Temizlenmiş dosyayı kaydet", "temiz_", WORD if word_mu else PDF)
        islev = metaveri.docx_metaveri_kazi if word_mu else metaveri.pdf_metaveri_kazi

        def tamam(bulunan):
            self.p.sonuc(f"{len(bulunan)} gizli bilgi silindi." if bulunan else "Gizli bilgi bulunamadı; temiz kopya kaydedildi.",
                         hedef)
            if bulunan:
                pencereler.BulguPenceresi(self.p, "Silinen gizli bilgiler", "Yeni dosyada bunlar yok.", bulunan).exec()
        if hedef:
            self.p.isler.baslat("Gizli bilgiler temizleniyor", tek_adim(lambda: islev(yol, hedef)), tamam)
