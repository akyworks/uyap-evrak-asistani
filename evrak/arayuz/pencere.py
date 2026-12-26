"""Ana pencere."""
import os
import sys

from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication, QKeySequence, QPainter
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QMainWindow, QProgressBar, QSplitter,
                               QVBoxLayout)

from .. import __version__
from ..cekirdek import guncelleme
from ..cekirdek.ayarlar import ayar_kaydet, ayarlari_yukle
from . import sor, tema
from .anahtar import TemaAnahtari
from .cam import Golgeli, Sahne, Secici, SimgeDugme, zemin
from .isler import IsYonetici
from .liste import EvrakListesi
from .parcalar import Kart, dugme, kaydirmali, yazi
from .sekme_birlestir import BirlestirSekmesi

# 4. aşamada bağlanacak işlemler: sekme → [(kart başlığı, [(işlem, açıklama)])]
BEKLEYEN = {
    "Sayfalar": [("Seçili PDF'in sayfaları", [
        ("Sayfaları görüntüle ve düzenle", "Sayfaları büyüteçle inceleyin, sıralayın, döndürün veya silin."),
        ("Sayfa döndür", "Seçtiğiniz sayfaları 90° ya da 180° döndürür."),
        ("Boş sayfaları temizle", "Boş sayfaları bulur, onayınızla siler."),
        ("Sayfa aralığını ayır", "İstediğiniz sayfaları ayrı bir PDF yapar."),
        ("Her sayfayı ayrı dosya yap", "Belgedeki her sayfayı ayrı PDF olarak kaydeder.")])],
    "Dönüştür": [("UYAP ve Word", [
        ("PDF'ten UDF'e", "UYAP Editör'de açılabilen belge üretir."),
        ("PDF'ten Word'e", "Düzenlenebilir Word belgesi üretir."),
        ("UDF'den Word'e", "Yazı biçimi, tablo ve resimleriyle aktarır."),
        ("Word'den UDF'e", "Dilekçeyi tablo ve resimleriyle aktarır."),
        ("Word'den PDF'e", "Bilgisayarda Microsoft Word kurulu olmalıdır.")]),
        ("Metin", [("Metni görüntüle", "Evraktaki yazıyı okur ve kopyalamanızı sağlar.")])],
    "Araçlar": [("İmza ve kaşe", [
        ("e-İmza bilgisi", "İmzalayanları ve imza zamanını gösterir; geçerliliği doğrulamaz."),
        ("Aslı Gibidir kaşesi", "Seçtiğiniz sayfalara kaşe basar."),
        ("Filigran", "Sayfalara çapraz, yarı saydam yazı ekler.")]),
        ("Kişisel veriler", [
            ("Karartma", "T.C. kimlik no, IBAN, telefon ve isimleri kalıcı olarak siler."),
            ("Gizli bilgileri temizle", "Yazar adı, tarih ve düzenleme izlerini siler.")])],
}


class AyarlarPenceresi(QDialog):
    def __init__(self, p):
        super().__init__(p)
        self.p = p
        self.setWindowTitle("Ayarlar")
        self.setMinimumWidth(520)
        g = Kart("Görünüm")
        self.sistem = g.anahtar("Bilgisayarın temasını izle", p.ayarlar["tema"] == "System")
        self.sistem.toggled.connect(lambda v: p.tema_degistir("System" if v else "Dark" if tema.koyu_mu() else "Light"))
        k = Kart("Güncellemeler", "Yeni sürüm yalnızca bildirilir, kendiliğinden kurulmaz.")
        oto = k.anahtar("Açılışta yeni sürümü denetle", bool(p.ayarlar["otomatik_guncelleme_kontrol"]))
        oto.toggled.connect(lambda v: p.ayar("otomatik_guncelleme_kontrol", v))
        self.durum = yazi(f"Sürüm {__version__}", "soluk")
        self.denetle = dugme("Şimdi denetle", self._denetle)
        self.denetle.setEnabled(not p.isler.calisiyor)
        k.satir(self.durum, None, self.denetle)
        d = QVBoxLayout(self)
        d.setContentsMargins(20, 20, 20, 16)
        d.setSpacing(14)
        d.addWidget(g)
        d.addWidget(k)
        alt = QHBoxLayout()
        alt.addStretch(1)
        kapat = dugme("Kapat", self.accept, ana=True)
        alt.addWidget(kapat)
        d.addLayout(alt)

    def _denetle(self):
        self.denetle.setEnabled(False)
        self.durum.setText("Denetleniyor…")

        def goster(metin):
            self.durum.setText(metin)
            self.denetle.setEnabled(True)

        def denetle(_):
            try:
                return guncelleme.yeni_surum()
            except guncelleme.IslemHatasi as e:
                return str(e)

        def tamam(r):
            goster(r if isinstance(r, str) else f"Yeni sürüm var: {r['surum']}" if r
                   else f"Sürüm {__version__}. Yeni sürüm yok.")
            if isinstance(r, dict):
                self.p.yeni_surum_bildir(r)
        self.p.isler.baslat("Yeni sürüm denetleniyor", denetle, tamam)


class Pencere(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("UYAP Evrak Asistanı 3.0 deneme")
        self.setAcceptDrops(True)
        self.ayarlar = ayarlari_yukle()
        self.isler = IsYonetici(self)
        self._sonuc_yolu = self._sonuc_url = ""

        self._zemin = None
        if sys.platform == "darwin":       # zemin başlık çubuğunun altında da sürsün
            self.setWindowFlag(Qt.WindowType.ExpandedClientAreaHint)
            self.setWindowFlag(Qt.WindowType.NoTitleBarBackgroundHint)

        self.liste = EvrakListesi()
        self.sahne = Sahne(self)
        self.sekmeler = Secici(["Birleştir", *BEKLEYEN], ray=False)
        self.sekmeler.degisti.connect(self.sahne.yigin.setCurrentIndex)
        self.sahne.ust.ic.addWidget(self.sekmeler)
        self.birlestir = BirlestirSekmesi(self)
        self.sahne.sayfa_ekle(self.birlestir)
        for kartlar in BEKLEYEN.values():
            self.sahne.sayfa_ekle(self._bekleyen_sekme(kartlar))
        self._sag_ust()
        self._durum_kapsulu()

        orta = QSplitter()
        orta.setChildrenCollapsible(False)
        orta.setHandleWidth(4)
        orta.addWidget(self._sol())
        orta.addWidget(self.sahne)
        orta.setStretchFactor(1, 1)
        orta.setSizes([320, 860])
        self.setCentralWidget(orta)
        self.en_kucuk_boyut()
        self._menu()

        self.liste.degisti.connect(self.yenile)
        self.liste.acilsin.connect(sor.ac)       # 3. aşamada programın kendi sayfa görünümü açılacak
        self.isler.basladi.connect(self._is_basladi)
        self.isler.ilerledi.connect(self._is_ilerledi)
        self.isler.bitti.connect(self._is_bitti)
        self.isler.iptal_edildi.connect(lambda: self.sonuc("İşlem iptal edildi. Dosya kaydedilmedi."))
        self.isler.hata.connect(self._is_hatasi)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._tema_degisti)

        self.resize(1180, 760)
        if self.ayarlar.get("pencere_3"):
            self.restoreGeometry(QByteArray.fromBase64(self.ayarlar["pencere_3"].encode()))
        self.liste.setFocus()
        self.yenile()
        if self.ayarlar["otomatik_guncelleme_kontrol"]:
            QTimer.singleShot(3000, self._sessiz_guncelleme)

    # ---------------------------------------------------------------- parçalar
    def _sag_ust(self):
        self.tema_anahtari = TemaAnahtari()
        self.tema_anahtari.setAccessibleName("Koyu tema")
        self.tema_anahtari.setChecked(tema.koyu_mu())
        self.tema_anahtari.clicked.connect(lambda v: self.tema_degistir("Dark" if v else "Light"))
        self.sahne.sag.ic.addWidget(SimgeDugme("ayar", "Ayarlar", self.ayarlar_ac))
        self.sahne.sag.ic.addWidget(self.tema_anahtari)

    def _sol(self):
        dis = Golgeli()
        dis.setMinimumWidth(278)
        cevre = QVBoxLayout(dis)
        cevre.setContentsMargins(14, 14, 8, 14)
        panel = QFrame()
        panel.setObjectName("kart")
        panel.setProperty("yan", True)
        cevre.addWidget(panel)
        d = QVBoxLayout(panel)
        d.setContentsMargins(12, 14, 12, 12)
        d.setSpacing(10)
        ust = QHBoxLayout()
        ust.setContentsMargins(6, 0, 0, 0)
        self.adet = yazi("Evraklar", "baslik")
        ust.addWidget(self.adet)
        ust.addStretch(1)
        self.temizle = dugme("Temizle", self._temizle)
        self.temizle.setObjectName("yalin")
        ust.addWidget(self.temizle)
        d.addLayout(ust)
        d.addWidget(self.liste, 1)
        alt = QHBoxLayout()
        alt.setSpacing(4)
        self.ekle_dugme = dugme("Dosya ekle", self.dosya_ekle)
        alt.addWidget(self.ekle_dugme, 1)
        alt.addSpacing(4)
        self.yukari = SimgeDugme("yukari", "Yukarı taşı", lambda: self.liste.tasi(-1))
        self.asagi = SimgeDugme("asagi", "Aşağı taşı", lambda: self.liste.tasi(1))
        self.kaldir = SimgeDugme("kaldir", "Listeden kaldır", self.liste.secileni_kaldir)
        for b in (self.yukari, self.asagi, self.kaldir):
            alt.addWidget(b)
        d.addLayout(alt)
        return dis

    def _durum_kapsulu(self):
        """Yalnızca söyleyecek bir şey varken altta beliren cam"""
        d = self.sahne.alt.ic
        d.setContentsMargins(*(m + n for m, n in zip((19, 19, 19, 19), (13, 0, 0, 0))))
        self.durum = QLabel()
        self.durum.setTextFormat(Qt.TextFormat.PlainText)
        self.durum.setMinimumHeight(34)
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
        self._gizle.timeout.connect(self.sahne.alt.hide)
        self.cubuk.hide()
        self.iptal.hide()
        self.sonuc("")

    def _bekleyen_sekme(self, kartlar):
        sonuc = []
        for baslik, isler in kartlar:
            k = Kart(baslik)
            for ad, aciklama in isler:
                metin = QVBoxLayout()
                metin.setSpacing(2)
                metin.addWidget(yazi(ad))
                metin.addWidget(yazi(aciklama, "soluk", True))
                k.satir(yazi("Hazırlanıyor", "soluk")).insertLayout(0, metin, 1)
            sonuc.append(k)
        return kaydirmali(*sonuc)

    def _menu(self):
        def eylem(menu, ad, islev, kisayol=None, rol=None):
            e = QAction(ad, self)
            e.triggered.connect(lambda _=False: islev())
            if kisayol:
                e.setShortcut(QKeySequence(kisayol))
            if rol:
                e.setMenuRole(rol)
            menu.addAction(e)
        m = self.menuBar().addMenu("Dosya")
        eylem(m, "Dosya ekle…", self.dosya_ekle, QKeySequence.StandardKey.Open)
        eylem(m, "Ayarlar…", self.ayarlar_ac, "Ctrl+,", QAction.MenuRole.PreferencesRole)
        m.addSeparator()
        eylem(m, "Çıkış", self.close, QKeySequence.StandardKey.Quit, QAction.MenuRole.QuitRole)

    # ---------------------------------------------------------------- durum
    def ayar(self, ad, deger):
        self.ayarlar[ad] = deger
        ayar_kaydet(ad, deger)

    def secili_pdf(self):
        s = self.liste.secili_yollar()
        return s[0] if len(s) == 1 and s[0].lower().endswith(".pdf") else ""

    @staticmethod
    def yaninda(kaynak, on_ek):
        """Kaynağın klasöründe, başına ek konmuş dosya adı önerisi"""
        return os.path.join(os.path.dirname(kaynak), on_ek + os.path.basename(kaynak))

    def yenile(self):
        n, secili = self.liste.count(), bool(self.liste.selectedItems())
        self.adet.setText(f"{n} evrak" if n else "Evraklar")
        for b in (self.yukari, self.asagi):
            b.setEnabled(secili and n > 1)
        self.kaldir.setEnabled(secili)
        self.temizle.setEnabled(n > 0)
        self.birlestir.yenile()
        self.sahne.tazele()

    def sonuc(self, metin, yol="", url=""):
        """Alt çubukta sonucu ve varsa dosyayı açan düğmeleri gösterir."""
        self._sonuc_yolu, self._sonuc_url = yol, url
        self.durum.setText(metin)
        self.ac_dugme.setVisible(bool(yol) and not os.path.isdir(yol))
        self.goster_dugme.setVisible(bool(yol))
        self.surum_dugme.setVisible(bool(url))
        self.sahne.alt.setVisible(bool(metin))
        self.sahne.yerlestir()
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
        self.sahne.yerlestir()
        self.yenile()

    def _is_ilerledi(self, yapilan, toplam):
        if yapilan >= toplam:
            self.cubuk.setRange(0, 0)
            self.durum.setText("Kaydediliyor…")
            self.iptal.setEnabled(False)       # yazma başladı, artık yarıda kesilmez
        else:
            self.cubuk.setRange(0, toplam)
            self.cubuk.setValue(yapilan)
            self.durum.setText(f"{self._is_adi}: {yapilan} / {toplam}")
        self.sahne.yerlestir()

    def _is_bitti(self):
        self.cubuk.hide()
        self.iptal.hide()
        self.sonuc("")
        self.yenile()

    def _is_hatasi(self, metin, ayrinti):
        self.sonuc("İşlem tamamlanamadı.")
        sor.uyar(self, "İşlem tamamlanamadı", metin, ayrinti)

    def _iptal_et(self):
        self.iptal.setEnabled(False)
        self.durum.setText("İptal ediliyor…")
        self.isler.iptal_et()

    # ---------------------------------------------------------------- eylemler
    def dosya_ekle(self):
        self.dosyalari_ekle(sor.dosya_sec(self))

    def dosyalari_ekle(self, yollar):
        if not yollar:
            return
        eklenen, reddedilen = self.liste.ekle(yollar)
        metin = f"{eklenen} evrak eklendi." if eklenen else "Yeni evrak eklenmedi."
        if reddedilen:
            metin += f" {reddedilen} dosyanın türü desteklenmiyor."
        if not self.isler.calisiyor:
            self.sonuc(metin)

    def _temizle(self):
        self.liste.clear()
        self.yenile()

    def ayarlar_ac(self):
        AyarlarPenceresi(self).exec()

    def tema_degistir(self, ad):
        self.ayar("tema", ad)
        tema.tema_sec(ad)
        self._tema_degisti()

    def _tema_degisti(self, *_):
        self._zemin = None
        tema.boya()
        self.update()
        self.sahne.yerlestir()
        self.tema_anahtari.setChecked(tema.koyu_mu())

    def _sessiz_guncelleme(self):
        """Açılışta bir kez; internet yoksa sessizce geçer. Kullanıcının işini bekletmesin diye ayrı yürür."""
        self._guncelleme_isi = IsYonetici(self)

        def goster(r):
            if r and not self.isler.calisiyor:
                self.yeni_surum_bildir(r)
        self._guncelleme_isi.baslat("", lambda _: guncelleme.yeni_surum(), goster)

    # ---------------------------------------------------------------- pencere olayları
    def en_kucuk_boyut(self):
        orta = self.centralWidget()
        self.setMinimumSize(max(940, orta.minimumSizeHint().width() if orta else 0), 600)

    def zemin_resmi(self):
        if self._zemin is None or self._zemin.deviceIndependentSize().toSize() != self.size():
            self._zemin = zemin(self.size(), self.devicePixelRatioF())
        return self._zemin

    def paintEvent(self, _):
        QPainter(self).drawPixmap(0, 0, self.zemin_resmi())

    def dragEnterEvent(self, e):
        if any(u.isLocalFile() for u in e.mimeData().urls()):
            e.setDropAction(Qt.DropAction.CopyAction)
            e.accept()

    def dropEvent(self, e):
        e.setDropAction(Qt.DropAction.CopyAction)
        e.accept()
        self.dosyalari_ekle([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])

    def closeEvent(self, e):
        if self.isler.calisiyor:
            if not sor.onayla(self, "İşlem sürüyor", "Program kapanırsa işlem yarıda kalır ve dosya kaydedilmez.",
                              "Durdur ve kapat", "Sürdür"):
                e.ignore()
                return
            self.isler.iptal_et()
            self.isler.bekle(10)
        self.ayar("pencere_3", bytes(self.saveGeometry().toBase64()).decode())
        self.liste.kapat()
        e.accept()
