"""Ana pencere."""
import dataclasses
import os
import sys

from PySide6.QtCore import QByteArray, QPoint, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication, QKeySequence, QPainter
from PySide6.QtWidgets import (QAbstractButton, QAbstractItemView, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox,
                               QGraphicsView, QLabel, QLineEdit, QMainWindow, QMenu,
                               QPlainTextEdit, QProgressBar, QSplitterHandle, QStackedWidget, QTextEdit)
from shiboken6 import isValid

from .. import __version__
from ..cekirdek import dava, eski_model, eski_word, goruntu, guncelleme, pdf_islem, windows_menu
from ..cekirdek.ayarlar import ayar_kaydet, ayarlari_yukle
from ..cekirdek.ortak import ESKI_WORD, IslemHatasi, sifre_gerekli, uzanti
from . import sor, tema
from .cam import Sahne, SimgeDugme
from .goruntuleyici import Goruntuleyici, acilabilir
from .islem_pencereleri import SifreSorPenceresi
from .isler import IsYonetici
from .liste import EvrakListesi, boyut_yaz
from .parcalar import Kart, dugme, yazi
from .rehber import BilgiSayfasi, RehberSayfasi
from .sekme_birlestir import BirlestirSekmesi
from .sekmeler import AracIslemleri, DonusturmeIslemleri, SayfaIslemleri


# Fareyle kendi işi olan parçalar; pencere bunlardan tutulup taşınmaz (pasif düğme basmayı pencereye iletir)
_TUTULMAZ = (QAbstractButton, QAbstractItemView, QAbstractSlider, QAbstractSpinBox, QComboBox, QGraphicsView, QLineEdit,
             QPlainTextEdit, QSplitterHandle, QTextEdit)


SURUM, DENETLENIYOR = f"Sürüm {__version__}", "Denetleniyor…"


class AyarlarSayfasi(BilgiSayfasi):
    def __init__(self, p):
        self.p = p
        g = Kart("Görünüm")
        self.sistem = g.anahtar("Bilgisayarın temasını izle", p.ayarlar["tema"] == "System")
        self.sistem.toggled.connect(lambda v: p.tema_degistir("System" if v else "Dark" if tema.koyu_mu() else "Light"))
        self.koyu = g.anahtar("Koyu tema", tema.koyu_mu())
        self.koyu.toggled.connect(lambda v: p.tema_degistir("Dark" if v else "Light"))
        k = Kart("Güncellemeler", "Yeni sürüm yalnızca bildirilir, kendiliğinden kurulmaz.")
        oto = k.anahtar("Açılışta yeni sürümü denetle", bool(p.ayarlar["otomatik_guncelleme_kontrol"]))
        oto.toggled.connect(lambda v: p.ayar("otomatik_guncelleme_kontrol", v))
        self.durum = yazi(SURUM, "soluk")
        self.denetle = dugme("Şimdi denetle", self._denetle)
        k.satir(self.durum, None, self.denetle)
        super().__init__("Ayarlar", p.bilgi_kapat, g, *([self._windows_karti()] if sys.platform == "win32" else []), k,
                         *([self._model_karti()] if eski_model.dosyalar() else []))
        self.yenile()

    def yenile(self):
        self.denetle.setEnabled(not self.p.isler.calisiyor)
        if not self.p.isler.calisiyor and self.durum.text() == DENETLENIYOR:       # iptal edildi
            self.durum.setText(SURUM)

    def tema_degisti(self):
        """İki anahtar birbirine uyar: koyu ya da açık seçilince “Bilgisayarın temasını izle” kapanır"""
        for a, acik in ((self.sistem, self.p.ayarlar["tema"] == "System"), (self.koyu, tema.koyu_mu())):
            a.blockSignals(True)
            a.setChecked(acik)
            a.blockSignals(False)
            a.update()

    def _windows_karti(self):
        k = Kart("Evrakları bu programla açma", "Çift tıklayınca bu programla açılması için Windows ayarlarından "
                                                "varsayılan program olarak seçin.")
        self.birlikte = k.anahtar("“Birlikte aç” listesinde göster", bool(self.p.ayarlar["birlikte_ac"]))
        self.birlikte.toggled.connect(self._birlikte_degisti)
        self.sag_tik = k.anahtar("TIFF dosyalarının sağ tık menüsüne ekle", windows_menu.menude())
        self.sag_tik.toggled.connect(self._sag_tik_degisti)
        k.satir(None, dugme("Varsayılan programlar", windows_menu.varsayilan_ayarlari_ac))
        return k

    def _model_karti(self):
        k = Kart("Eski yapay zekâ modeli", "Önceki sürümde evrak özeti için indirilmişti. Bu sürüm kullanmıyor; silerseniz "
                                           "diskte yer açılır.")
        self.model_durum = yazi(boyut_yaz(sum(b for _, b in eski_model.dosyalar())), "soluk")
        self.model_sil = dugme("Modeli sil", self._modeli_sil)
        k.satir(self.model_durum, None, self.model_sil)
        return k

    def _modeli_sil(self):
        dosyalar = eski_model.dosyalar()
        if dosyalar and not sor.onayla(
                self, "Model silinsin mi?", "Şu dosyalar kalıcı olarak silinir:\n" + "\n".join("• " + y for y, _ in dosyalar)
                + "\n\nÖnceki sürüme dönerseniz yeniden indirmeniz gerekir.", "Sil"):
            return
        hatalar = []
        for yol, _ in dosyalar:
            try:
                os.remove(yol)
            except OSError as e:
                hatalar.append(str(e))
        kalan = eski_model.dosyalar()
        self.model_durum.setText(boyut_yaz(sum(b for _, b in kalan)) if kalan else "Silindi.")
        self.model_sil.setEnabled(bool(kalan))
        if hatalar:
            sor.uyar(self, "Model silinemedi", "Dosya başka bir programda açık olabilir. Önceki sürüm açıksa kapatıp yeniden "
                     "deneyin.", "\n".join(hatalar))

    @staticmethod
    def _geri_al(anahtar, acik):
        """Windows'a yazılamadıysa anahtar eski yerine döner"""
        anahtar.blockSignals(True)
        anahtar.setChecked(acik)
        anahtar.blockSignals(False)
        anahtar.update()

    def _birlikte_degisti(self, acik):
        try:
            windows_menu.birlikte_ekle() if acik else windows_menu.birlikte_kaldir()
            self.p.ayar("birlikte_ac", acik)
        except OSError as e:
            self._geri_al(self.birlikte, not acik)
            sor.uyar(self, "Windows ayarı değiştirilemedi", "“Birlikte aç” listesi güncellenemedi.", str(e))

    def _sag_tik_degisti(self, acik):
        try:
            windows_menu.menuye_ekle() if acik else windows_menu.menuden_kaldir()
        except OSError as e:
            self._geri_al(self.sag_tik, not acik)
            sor.uyar(self, "Windows ayarı değiştirilemedi", "Sağ tık menüsü güncellenemedi.", str(e))

    def _denetle(self):
        self.durum.setText(DENETLENIYOR)

        def denetle(_):
            try:
                return guncelleme.yeni_surum()
            except guncelleme.IslemHatasi as e:
                return str(e)

        def tamam(r):
            if isValid(self):           # sayfa bu sırada kapatılmış olabilir
                self.durum.setText(r if isinstance(r, str) else f"Yeni sürüm var: {r['surum']}" if r
                                   else f"{SURUM}. Yeni sürüm yok.")
            if isinstance(r, dict):
                self.p.yeni_surum_bildir(r)
        self.p.isler.baslat("Yeni sürüm denetleniyor", denetle, tamam)


class Pencere(QMainWindow):
    """Ana pencerenin işleri: evraklar, dava dosyası, süren işlem, ayarlar. Yerleşimi ortada_pencere.OrtadaPencere kurar."""

    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.ayarlar = ayarlari_yukle()
        self.isler = IsYonetici(self)
        self._sonuc_yolu = self._sonuc_url = ""
        self.calismalar = {}            # yol → üzerinde değişiklik yapılmış Belge; program ya da dava dosyası kapanana kadar durur
        self._dava_yolu, self._dava_klasoru, self._dava_kayitli = "", None, None
        self._eski_word = {}            # .doc → (geçici klasör, .docx kopyası, aktarılamayanlar)
        self._bilgi, self._bilgi_adi = None, ""        # evrakın yerinde açılan Ayarlar ya da rehber
        self._dava_aciliyor = False
        self._askida = False            # o sayfa, sayfa görünümündeyken açıldı; kapanınca oraya dönülür
        self.baslik_yaz("")

        self._zemin = None
        self._tutulan = None               # pencereyi taşımak için basılan yer
        if sys.platform == "darwin":       # zemin başlık çubuğunun altında da sürsün
            self.setWindowFlag(Qt.WindowType.ExpandedClientAreaHint)
            self.setWindowFlag(Qt.WindowType.NoTitleBarBackgroundHint)

        self.liste = EvrakListesi()
        self.sahne = Sahne(self)
        self.birlestir = BirlestirSekmesi(self)
        self.sahne.yigin.addWidget(self.birlestir)
        self.sayfalar, self.donustur, self.araclar = SayfaIslemleri(self), DonusturmeIslemleri(self), AracIslemleri(self)
        self.bilgi_dugmeleri = {"rehber": SimgeDugme("yardim", "Nasıl kullanılır?", self.rehber_ac),
                                "ayarlar": SimgeDugme("ayar", "Ayarlar", self.ayarlar_ac)}
        self.goruntuleyici = Goruntuleyici(self)
        self.goruntuleyici.kapandi.connect(self._listeye_don)
        self.gorunum = QStackedWidget()          # 0: birleştirme seçenekleri, Ayarlar, rehber; 1: evrakın sayfaları
        self.gorunum.addWidget(self.sahne)
        self.gorunum.addWidget(self.goruntuleyici)
        self._durum_kapsulu()
        self._menu()

        self.liste.degisti.connect(self.yenile)
        self.liste.acilsin.connect(self.evrak_ac)
        self._odak = None
        self.isler.basladi.connect(self._is_basladi)
        self.isler.ilerledi.connect(self._is_ilerledi)
        self.isler.bitti.connect(self._is_bitti)
        self.isler.iptal_edildi.connect(lambda: self.sonuc("İşlem iptal edildi. Dosya kaydedilmedi."))
        self.isler.hata.connect(self._is_hatasi)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._tema_degisti)

        ekran = self.screen().availableGeometry()       # küçük ya da büyütmeli ekranda pencere dışarı taşmasın
        self.resize(min(1180, ekran.width()), min(760, ekran.height() - 40))        # 40: başlık çubuğu
        if self.ayarlar.get("pencere_3"):
            self.restoreGeometry(QByteArray.fromBase64(self.ayarlar["pencere_3"].encode()))
        if self.ayarlar["otomatik_guncelleme_kontrol"]:
            QTimer.singleShot(3000, self._sessiz_guncelleme)

    # ---------------------------------------------------------------- parçalar
    def _durum_kapsulu(self):
        """Yalnızca söyleyecek bir şey varken altta beliren kutu"""
        d = self.sahne.alt.ic
        d.setContentsMargins(*(m + n for m, n in zip((19, 19, 19, 19), (13, 0, 0, 0))))
        self.durum = QLabel()
        self.durum.setTextFormat(Qt.TextFormat.PlainText)
        self.durum.setMinimumHeight(34)
        self.sahne.alt.yazi = self.durum
        self.cubuk = QProgressBar()
        self.cubuk.setTextVisible(False)
        self.cubuk.setFixedWidth(160)
        self.iptal = dugme("İptal", self._iptal_et)
        self.ac_dugme = dugme("Aç", lambda: sor.ac(self._sonuc_yolu))
        self.goster_dugme = dugme("Klasörde göster", lambda: sor.klasorde_goster(self._sonuc_yolu))
        self.surum_dugme = dugme("Sürüm sayfasını aç", lambda: QDesktopServices.openUrl(QUrl(self._sonuc_url)))
        d.addWidget(self.durum, 1)
        for w in (self.cubuk, self.iptal, self.ac_dugme, self.goster_dugme, self.surum_dugme):
            d.addWidget(w)
        d.addSpacing(8)
        self._gizle = QTimer(self, singleShot=True, interval=6000)
        self._gizle.timeout.connect(lambda: (self.sahne.alt.hide(), self._yerlestir()))
        self.cubuk.hide()
        self.iptal.hide()
        self.sonuc("")

    def _menu(self):
        self._dava_menu = QMenu(self)

        def eylem(menu, ad, islev, kisayol=None, rol=None):
            e = QAction(ad, self)
            e.triggered.connect(lambda _=False: islev())
            if kisayol:
                e.setShortcut(QKeySequence(kisayol))
            if rol:
                e.setMenuRole(rol)
            menu.addAction(e)
            return e
        m = self.menuBar().addMenu("Dosya")
        eylem(m, "Dosya ekle…", self.dosya_ekle, QKeySequence.StandardKey.Open)
        m.addSeparator()
        for a in (eylem(m, "Dava dosyası aç…", lambda: self.dava_ac(sor.dava_sec(self)), "Ctrl+Alt+O"),
                  eylem(m, "Dava dosyasını kaydet", self.dava_kaydet, "Ctrl+Alt+S"),
                  eylem(m, "Dava dosyasını farklı kaydet…", lambda: self.dava_kaydet(farkli=True))):
            self._dava_menu.addAction(a)
        m.addSeparator()
        eylem(m, "Ayarlar…", self.ayarlar_ac, "Ctrl+,", QAction.MenuRole.PreferencesRole)
        m.addSeparator()
        eylem(m, "Çıkış", self.close, QKeySequence.StandardKey.Quit, QAction.MenuRole.QuitRole)
        m = self.menuBar().addMenu("Yardım")
        eylem(m, "Nasıl kullanılır?", self.rehber_ac,
              QKeySequence.StandardKey.HelpContents if sys.platform == "darwin" else None)      # Windows'ta F1 kısayol listesidir

    # ---------------------------------------------------------------- sayfa görünümü
    def baslik_yaz(self, ad):
        ad = ad or os.path.splitext(os.path.basename(self._dava_yolu))[0]
        self.setWindowTitle((ad + " · " if ad else "") + "UYAP Evrak Asistanı")

    def sayfada(self) -> bool:
        return self.gorunum.currentIndex() == 1

    def evrak_ac(self, yol):
        """PDF, UDF, TIFF ve görseller bu pencerede; Word belgesi kendi programında açılır."""
        if not acilabilir(yol):
            sor.ac(yol)
            return
        self._askidan_don()
        if self.sayfada():
            self.goruntuleyici.metin_bitir(True)
            self.calismayi_tut(self.goruntuleyici.belge)
        belge = self.calismalar.get(yol)
        if not self.sifre_al(dict.fromkeys([yol] + [s.kaynak for s in belge.sayfalar] if belge else [yol])):
            return
        if self.goruntuleyici.ac(yol, belge):
            self._gorunume_gec(1)
            self.bilgi_kapat()
            self.goruntuleyici.alan.setFocus()

    def sifre_al(self, yollar) -> bool:
        """Şifreli PDF'lerin şifresini sorar. Vazgeçilirse False."""
        for y in yollar:
            with goruntu._kilit:
                gerekli = sifre_gerekli(y)
            if gerekli and not SifreSorPenceresi(self, y).exec():
                return False
        return True

    def numara_onayi(self, yollar) -> bool:
        """Önceden numaralanmış evrakta sayfaya ikinci numara basılmadan önce sorar."""
        with goruntu._kilit:
            var = [os.path.basename(y) for y in yollar if pdf_islem.numarali_mi(y)]
        if not var:
            return True
        adlar = ", ".join(f"“{a}”" for a in var[:5]) + (f" ve {len(var) - 5} evrak daha" if len(var) > 5 else "")
        return sor.onayla(self, "Sayfalarda zaten numara var",
                          f"{adlar} önceden numaralanmış. Devam ederseniz yeni numara eskisinin üstüne basılır. "
                          "Bunun yerine evrakın numarasız hâlini kullanın.", "Yine de devam et")

    def yere_git(self, yol, sayfa, metin):
        """Listelenen tarih ya da tutarın geçtiği yer"""
        self._askidan_don()
        g = self.goruntuleyici
        if not os.path.isfile(yol):
            self.sonuc("Evrak yerinde bulunamadı.")
            return
        if not (self.sayfada() and g.belge.dosyalar and g.belge.dosyalar[0] == yol):
            self.evrak_ac(yol)
        self.activateWindow()
        if sayfa and self.sayfada() and g.belge.dosyalar[0] == yol:
            g.yeri_goster(yol, sayfa, metin)

    # ---------------------------------------------------------------- düzenlemeler ve dava dosyası
    def calismayi_tut(self, belge) -> bool:
        """Listedeki evrakın düzenlemelerini saklar. Evrak listede değilse False"""
        yol = belge.dosyalar[0] if belge.dosyalar else ""
        if yol not in self.liste.yollar():
            return False
        if belge.islenmis():
            self.calismalar[yol] = belge
        else:
            self.calismalar.pop(yol, None)
        return True

    def guncel_calismalar(self) -> dict:
        """Listedeki evraklardan düzenlenmiş olanlar; o an açık olan dahil"""
        if self.sayfada():
            self.calismayi_tut(self.goruntuleyici.belge)
        return {y: self.calismalar[y] for y in self.liste.yollar() if y in self.calismalar}

    def calisma_kopyalari(self) -> dict:
        """Arka plandaki iş sürerken sayfalar değişebilsin diye kopyaları"""
        self.goruntuleyici.metin_bitir(True)
        return {y: [dataclasses.replace(s) for s in b.sayfalar] for y, b in self.guncel_calismalar().items()}

    def ozgunle_devam(self, yol) -> bool:
        self.goruntuleyici.metin_bitir(True)
        return yol not in self.guncel_calismalar() or sor.onayla(
            self, "Bu evrakta düzenlemeniz var", "Bu işlem açtığınız özgün dosyaya uygulanır; sayfalarda yaptığınız "
            "değişiklikler ve karartmalar sonuca geçmez.\n\nGeçmesini isterseniz evrakı açıp önce PDF olarak kaydedin, "
            "sonra o dosyayı kullanın.", "Özgün dosyayla devam et")

    def _dava_durumu(self):
        self.goruntuleyici.metin_bitir(True)
        return (tuple(self.liste.yollar()), tuple(self.birlestir.durum().items()),
                tuple((y, b.ozet()) for y, b in self.guncel_calismalar().items()))

    def _birakilabilir(self, sonra) -> bool:
        """Kaydedilmemiş iş varsa sorar. “Kaydet” denirse kayıt bitince sonra() çağrılır ve şimdilik False döner."""
        if self._dava_yolu:
            kirli = self._dava_durumu() != self._dava_kayitli
            metin = f"“{os.path.basename(self._dava_yolu)}” dosyasında kaydedilmemiş değişiklik var."
        else:
            self.goruntuleyici.metin_bitir(True)
            kirli = any(b.degisti for b in self.guncel_calismalar().values())
            metin = ("Evraklarda yaptığınız düzenlemeler kaydedilmedi. Dava dosyası olarak kaydederseniz sonra kaldığınız "
                     "yerden sürdürürsünüz. Özgün evraklarınız olduğu gibi duruyor.")
        if kirli:
            c = sor.kaydet_sor(self, "Değişiklikler kaydedilsin mi?", metin)
            if c == "kaydet":
                self.dava_kaydet(sonra)
            if c != "birak":
                return False
        # Listeden kaldırılan evrakın düzenlemesi dava dosyasına girmez; sormadan kaybolmasın
        yollar = self.liste.yollar()
        kalan = [os.path.basename(y) for y, b in self.calismalar.items() if y not in yollar and b.degisti]
        return not kalan or sor.onayla(
            self, "Kaldırdığınız evrakta düzenleme var", "Şu evrakları düzenleyip kaydetmeden listeden kaldırdınız:\n"
            + "\n".join("• " + a for a in kalan[:10]) + "\n\nGeri dönüp evrakı yeniden eklerseniz düzenlemeniz durur.",
            "Kaydetmeden devam et", "Geri dön")

    def _davayi_birak(self):
        """Listeyi, düzenlemeleri ve dava dosyasının geçici kopyalarını kaldırır"""
        self.liste.clear()
        self.calismalar.clear()
        self._eski_word.clear()                 # geçici kopyalar da silinir
        if self._dava_klasoru:
            self._dava_klasoru.cleanup()
        self._dava_yolu, self._dava_klasoru, self._dava_kayitli = "", None, None
        sor.dava_yerini_ver()
        self.baslik_yaz("")

    def _listeye_gec(self) -> bool:
        self._askidan_don()
        if self.sayfada():
            self.goruntuleyici.kapat()
        return not self.sayfada()

    def dava_ac(self, yol, sonra=None):
        if not yol:
            return
        if self.isler.calisiyor:
            self.sonuc("Önce süren işlemin bitmesini bekleyin.")
            return
        self._dava_aciliyor = True
        if not (self._listeye_gec() and self._birakilabilir(lambda: self.dava_ac(yol, sonra)) and (
                not self.liste.count() or self._dava_yolu or sor.onayla(
                    self, "Dava dosyası açılsın mı?", "Listedeki evrakların yerine dava dosyasındakiler gelir. Diskteki "
                    "evraklarınız silinmez.", "Aç"))):
            self._dava_aciliyor = False
            self._dava_acilamadi()
            return

        def tamam(r):
            self._davayi_birak()
            self._dava_yolu, self._dava_klasoru = os.path.abspath(yol), r["klasor"]
            sor.dava_yerini_ver(r["klasor"].name, os.path.dirname(self._dava_yolu))
            self.calismalar = r["calismalar"]
            self.liste.ekle(r["evraklar"])
            self.liste.setCurrentRow(0)
            self.birlestir.durum_ver(r["ayarlar"])
            self._dava_kayitli = self._dava_durumu()
            self.baslik_yaz("")
            self.yenile()
            self.sonuc(f"Dava dosyası açıldı: {self.liste.count()} evrak.")
            if sonra:
                sonra()
        self.isler.baslat("Dava dosyası açılıyor", lambda i: dava.ac(yol, i), tamam)

    def _dava_acilamadi(self):
        """Vazgeçildi; açık evrak yeniden gösterilir"""

    def dava_kaydet(self, sonra=None, farkli=False):
        """sonra: kayıt bitince çağrılır"""
        if self.isler.calisiyor:
            self.sonuc("Önce süren işlemin bitmesini bekleyin.")
            return
        self._askidan_don()
        if self.sayfada() and self.goruntuleyici.belge.dosyalar[0] not in self.liste.yollar():
            self.liste.ekle(self.goruntuleyici.belge.dosyalar[:1])
        yollar = self.liste.yollar()
        if not yollar:
            self.sonuc("Önce listeye evrak ekleyin.")
            return
        hedef = "" if farkli else self._dava_yolu
        if not hedef:
            onerilen = self._dava_yolu or os.path.join(os.path.dirname(yollar[0]), "Dava dosyası.dava")
            hedef = sor.kaydet_yeri(self, "Dava dosyasını kaydet", onerilen, ("Dava dosyası", dava.UZANTI))
        if not hedef:
            return
        durum, calismalar, ayarlar = self._dava_durumu(), self.calisma_kopyalari(), self.birlestir.durum()
        belgeler = {b: b.ozet() for b in self.guncel_calismalar().values()}

        def tamam(_):
            self._dava_yolu, self._dava_kayitli = os.path.abspath(hedef), durum
            if self._dava_klasoru:
                sor.dava_yerini_ver(self._dava_klasoru.name, os.path.dirname(self._dava_yolu))
            for b, ozet in belgeler.items():
                if b.ozet() == ozet:
                    b.kaydedildi()
            if self.sayfada():
                self.goruntuleyici.basligi_yaz()
            else:
                self.baslik_yaz("")
            self.sonuc(f"Dava dosyası kaydedildi: {len(yollar)} evrak.", hedef)
            self.ac_dugme.hide()            # “Aç” onu bu programda yeniden açardı
            if sonra:
                sonra()
        self.isler.baslat("Dava dosyası kaydediliyor", lambda i: dava.kaydet(hedef, yollar, calismalar, ayarlar, i), tamam)

    def _gorunume_gec(self, i):
        g = self.goruntuleyici
        if not self.isler.calisiyor:
            self.sonuc(g.acilis_notu if i else "")          # önceki belgenin iletisi kalmasın
        if i:
            g.acilis_notu = ""
        self.sahne.alt.tasi(self.goruntuleyici.tuval if i else self.sahne)
        self.goruntuleyici.tuval.alt = self.sahne.alt
        self.gorunum.setCurrentIndex(i)
        self._yerlestir()

    def _yerlestir(self):
        (self.goruntuleyici.tuval if self.sayfada() else self.sahne).yerlestir()

    # ---------------------------------------------------------------- durum
    def ayar(self, ad, deger):
        self.ayarlar[ad] = deger
        ayar_kaydet(ad, deger)

    def secili(self):
        """Listede tek evrak seçiliyse yolu"""
        s = self.liste.secili_yollar()
        return s[0] if len(s) == 1 else ""

    def secili_pdf(self):
        yol = self.secili()
        return yol if yol.lower().endswith(".pdf") else ""

    @staticmethod
    def yaninda(kaynak, on_ek):
        """Kaynağın klasöründe, başına ek konmuş dosya adı önerisi"""
        return os.path.join(os.path.dirname(kaynak), on_ek + os.path.basename(kaynak))

    def yenile(self):
        self.liste.duzenlenenleri_ver(self.calismalar)
        for w in (self.birlestir, self.sayfalar, self.donustur, self.araclar):
            w.yenile()
        if self._bilgi:
            self._bilgi.yenile()

    def sonuc(self, metin, yol="", url=""):
        """Alt çubukta sonucu ve varsa dosyayı açan düğmeleri gösterir."""
        self._sonuc_yolu, self._sonuc_url = yol, url
        self.durum.setText(metin)
        self.ac_dugme.setVisible(bool(yol) and not os.path.isdir(yol))
        self.goster_dugme.setVisible(bool(yol))
        self.surum_dugme.setVisible(bool(url))
        self.sahne.alt.setVisible(bool(metin))
        self._yerlestir()
        # Düğmesi olmayan kısa bilgiler kendiliğinden kaybolur
        self._gizle.stop() if yol or url or self.isler.calisiyor else self._gizle.start()

    def yeni_surum_bildir(self, r):
        self.sonuc(f"Yeni sürüm var: {r['surum']}", url=r["url"])

    def _is_basladi(self, ad):
        self._is_adi = ad
        self.sonuc(ad + "…")
        self.cubuk.setRange(0, 0)
        self.cubuk.show()
        self.iptal.setEnabled(True)
        self.iptal.show()
        self._yerlestir()
        # Basılan düğme iş boyunca kapanır. Odağı üzerinde kalırsa Qt sonraki düğmeye geçip sayfayı oraya kaydırır.
        odak = self.focusWidget()
        self._odak = odak if isinstance(odak, QAbstractButton) else None
        if self._odak:
            odak.clearFocus()
        self.yenile()

    def _is_ilerledi(self, yapilan, toplam):
        if not toplam:          # ne kadar süreceği bilinmiyor; yalnızca iptal denetlendi
            return
        if yapilan >= toplam:
            self.cubuk.setRange(0, 0)
            self.durum.setText("Kaydediliyor…")
            self.iptal.setEnabled(False)       # yazma başladı, artık yarıda kesilmez
        else:
            self.cubuk.setRange(0, toplam)
            self.cubuk.setValue(yapilan)
            self.durum.setText(f"{self._is_adi}: {yapilan} / {toplam}")
        self._yerlestir()

    def _is_bitti(self):
        self._dava_aciliyor = False
        self.cubuk.hide()
        self.iptal.hide()
        self.sonuc("")
        self.yenile()
        odak, self._odak = self._odak, None
        if odak and isValid(odak) and self.focusWidget() is None:       # düğmenin sayfası bu sırada kapanmış olabilir
            odak.setFocus()

    def _is_hatasi(self, metin, ayrinti):
        self.sonuc("İşlem tamamlanamadı.")
        sor.uyar(self, "İşlem tamamlanamadı", metin, ayrinti)

    def _iptal_et(self):
        self.iptal.setEnabled(False)
        self.durum.setText("İptal ediliyor…")
        self.isler.iptal_et()

    # ---------------------------------------------------------------- eylemler
    def dosya_ekle(self):
        self._ekle(sor.dosya_sec(self))

    def _ekle(self, yollar):
        """Listeye ekler; dava dosyası listenin yerine açılır."""
        davalar = [y for y in yollar if y.lower().endswith(dava.UZANTI)]
        if davalar:
            kalan = [y for y in yollar if y not in davalar]
            self.dava_ac(davalar[0], (lambda: self.dosyalari_ekle(kalan)) if kalan else None)
            return
        self.dosyalari_ekle(yollar)

    def dosyalari_ekle(self, yollar):
        if not yollar:
            return
        sor.son_klasoru_ver(yollar[0])
        dosyalar, reddedilen = self.liste.topla(yollar)
        listede = set(self.liste.yollar())
        eskiler = [y for y in dict.fromkeys(dosyalar) if uzanti(y) == ESKI_WORD
                   and self._eski_word.get(y, ("", ""))[1] not in listede]
        if not eskiler:
            self._listeye_ekle(dosyalar, reddedilen)
        elif self.isler.calisiyor:
            self._listeye_ekle([y for y in dosyalar if y not in eskiler], reddedilen)
            sor.uyar(self, "Eski Word dosyaları eklenmedi", "Süren işlem bitince .doc dosyalarını yeniden ekleyin.")
        else:
            self._eski_word_cevir(dosyalar, reddedilen, eskiler)

    def _listeye_ekle(self, dosyalar, reddedilen):
        dosyalar = [self._eski_word[y][1] if y in self._eski_word else y for y in dosyalar if
                    uzanti(y) != ESKI_WORD or y in self._eski_word]
        eklenen = self.liste.ekle(dosyalar, self.eski_word_asillari())
        metin = f"{eklenen} evrak eklendi." if eklenen else "Yeni evrak eklenmedi."
        if reddedilen:
            metin += f" {reddedilen} dosyanın türü desteklenmiyor."
        if not self.isler.calisiyor:
            self.sonuc(metin)

    def _eski_word_cevir(self, dosyalar, reddedilen, eskiler):
        """.doc dosyalarını arka planda .docx kopyalarına çevirir, sonra hepsini listeye sırasıyla ekler"""
        def cevir(ilerleme):
            sonuclar, hatalar = {}, []
            for n, yol in enumerate(eskiler):
                ilerleme(n, len(eskiler))
                try:
                    sonuclar[yol] = eski_word.cevir(yol)
                except IslemHatasi as e:
                    hatalar.append(str(e))
            return sonuclar, hatalar

        def tamam(r):
            sonuclar, hatalar = r
            for yol in eskiler:
                self._eski_word.pop(yol, None)
            for yol, s in sonuclar.items():
                self._eski_word[yol] = s
                sor.kopya_yeri_ver(s[0].name, os.path.dirname(yol))
            self._listeye_ekle(dosyalar, reddedilen)
            if len(dosyalar) == 1 and sonuclar:
                self.liste.yalniz_sec(sonuclar[eskiler[0]][1])
            if hatalar:
                sor.uyar(self, "Bazı Word dosyaları eklenemedi", "\n\n".join(hatalar))
            kayiplar = [f"• {os.path.basename(y)}: {', '.join(s[2])}" for y, s in sonuclar.items() if s[2]]
            if kayiplar:
                sor.uyar(self, "Eksik aktarılmış olabilir", "Şunları asıl evrakla karşılaştırın:\n" + "\n".join(kayiplar))
        self.isler.baslat("Eski Word dosyası çevriliyor", cevir, tamam)

    def eski_word_asillari(self) -> dict:
        """{.docx kopyası: çevrildiği .doc}"""
        return {s[1]: yol for yol, s in self._eski_word.items()}

    def _temizle(self):
        if self.isler.calisiyor:                # süren iş dava dosyasının geçici kopyalarını okuyor olabilir
            self.sonuc("Önce süren işlemin bitmesini bekleyin.")
            return
        if self._birakilabilir(self._temizle):
            self._davayi_birak()
            self.yenile()

    # ---------------------------------------------------------------- Ayarlar ve rehber
    def rehber_ac(self):
        self._bilgi_ac("rehber", RehberSayfasi)

    def ayarlar_ac(self):
        self._bilgi_ac("ayarlar", AyarlarSayfasi)

    def _bilgi_ac(self, ad, sayfa):
        """Sayfayı evrakın yerinde açar; açıksa kapatır. Üzerinde çalışılan evrak olduğu gibi bekler."""
        if self._bilgi_adi == ad:
            self.bilgi_kapat()
            return
        if self.sayfada():
            self._askida = True
            self._gorunume_gec(0)
        eski, self._bilgi, self._bilgi_adi = self._bilgi, sayfa(self), ad
        self.sahne.yigin.addWidget(self._bilgi)
        self.sahne.yigin.setCurrentWidget(self._bilgi)
        self._bilgi_degisti(eski)
        self._bilgi.alan.setFocus()

    def bilgi_kapat(self):
        if not self._bilgi:
            return
        eski, self._bilgi, self._bilgi_adi = self._bilgi, None, ""
        odakta = self.focusWidget() is not None and eski.isAncestorOf(self.focusWidget())
        askida, self._askida = self._askida, False
        self._bilgi_degisti(eski)
        if askida:
            self._gorunume_gec(1)
            self.goruntuleyici.alan.setFocus()
        elif odakta:
            self.liste.setFocus()

    def _bilgi_degisti(self, eski):
        if eski:
            self.sahne.yigin.removeWidget(eski)
            eski.hide()
            eski.deleteLater()
        for ad, b in self.bilgi_dugmeleri.items():
            b.acik_ver(ad == self._bilgi_adi)

    def _askidan_don(self):
        """Dışarıdan bir istek gelince bekleyen evraka dönülür ki istek ona uygulansın"""
        if self._askida:
            self.bilgi_kapat()

    def tema_degistir(self, ad):
        self.ayar("tema", ad)
        tema.tema_sec(ad)
        self._tema_degisti()

    def _tema_degisti(self, *_):
        self._zemin = None
        tema.boya()
        self.update()
        if isinstance(self._bilgi, AyarlarSayfasi):
            self._bilgi.tema_degisti()

    def _sessiz_guncelleme(self):
        """Açılışta bir kez; internet yoksa sessizce geçer. Kullanıcının işini bekletmesin diye ayrı yürür."""
        self._guncelleme_isi = IsYonetici(self)

        def goster(r):
            if r and not self.isler.calisiyor:
                self.yeni_surum_bildir(r)
        self._guncelleme_isi.baslat("", lambda _: guncelleme.yeni_surum(), goster)

    # ---------------------------------------------------------------- pencere olayları
    def paintEvent(self, _):
        QPainter(self).drawPixmap(0, 0, self.zemin_resmi())

    # Başlık çubuğu görünmediği için Mac'te pencere boş yerlerinden tutulup taşınır
    def _bos_yer(self, yer: QPoint) -> bool:
        w = self.childAt(yer)
        while w is not None and w is not self:
            if isinstance(w, _TUTULMAZ):
                return False
            w = w.parentWidget()
        return True

    def mousePressEvent(self, e):
        yer = e.position().toPoint()
        self._tutulan = yer if (sys.platform == "darwin" and e.button() == Qt.MouseButton.LeftButton
                                and not self.isFullScreen() and self._bos_yer(yer)) else None
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if (self._tutulan is not None and e.buttons() & Qt.MouseButton.LeftButton
                and (e.position().toPoint() - self._tutulan).manhattanLength() >= QApplication.startDragDistance()):
            self._tutulan = None
            self.windowHandle().startSystemMove()
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._tutulan = None
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        yer = e.position().toPoint()
        self._tutulan = None
        if (sys.platform == "darwin" and e.button() == Qt.MouseButton.LeftButton and yer.y() < Sahne.UST
                and not self.isFullScreen() and self._bos_yer(yer)):
            self.showNormal() if self.isMaximized() else self.showMaximized()

    def dragEnterEvent(self, e):
        if any(u.isLocalFile() for u in e.mimeData().urls()):
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()

    def dropEvent(self, e):
        e.setDropAction(Qt.DropAction.CopyAction)
        e.accept()
        self._ekle([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def closeEvent(self, e):
        self._askidan_don()
        if not self.goruntuleyici.birak() or not self._birakilabilir(self.close):
            e.ignore()
            return
        if self.isler.calisiyor:
            if not sor.onayla(self, "İşlem sürüyor", "Program kapanırsa işlem yarıda kalır ve dosya kaydedilmez.",
                              "Durdur ve kapat", "Sürdür"):
                e.ignore()
                return
            self.isler.iptal_et()
            self.isler.bekle(10)
        self.ayar("pencere_3", bytes(self.saveGeometry().toBase64()).decode())
        self.liste.kapat()
        self.goruntuleyici.bulucu.kapat()
        self._eski_word.clear()
        if self._dava_klasoru:
            self._dava_klasoru.cleanup()        # evrak kopyaları diskte kalmasın
            sor.dava_yerini_ver()
        e.accept()
