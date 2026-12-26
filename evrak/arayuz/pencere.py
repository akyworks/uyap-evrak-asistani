"""Ana pencere."""
import os

from PySide6.QtCore import QByteArray, Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication, QKeySequence
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QMainWindow, QProgressBar, QSplitter, QTabWidget,
                               QVBoxLayout, QWidget)

from .. import __version__
from ..cekirdek import guncelleme
from ..cekirdek.ayarlar import ayar_kaydet, ayarlari_yukle
from . import sor, tema
from .anahtar import TemaAnahtari
from .isler import IsYonetici
from .liste import EvrakListesi
from .parcalar import Kart, dugme, kaydirmali, yazi
from .sekme_birlestir import BirlestirSekmesi

HAZIRLANIYOR = "Bu işlem yeni sürüme henüz taşınmadı"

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
        self.setWindowTitle("UYAP Evrak Asistanı")
        self.setMinimumSize(940, 600)
        self.setAcceptDrops(True)
        self.ayarlar = ayarlari_yukle()
        self.isler = IsYonetici(self)
        self._sonuc_yolu = self._sonuc_url = ""

        self.liste = EvrakListesi()
        self.sekmeler = QTabWidget()
        self.sekmeler.setDocumentMode(True)
        self.birlestir = BirlestirSekmesi(self)
        self.sekmeler.addTab(self.birlestir, "Birleştir")
        for ad, kartlar in BEKLEYEN.items():
            self.sekmeler.addTab(self._bekleyen_sekme(kartlar), ad)

        orta = QSplitter()
        orta.setChildrenCollapsible(False)
        orta.addWidget(self._sol())
        orta.addWidget(self.sekmeler)
        orta.setStretchFactor(1, 1)
        orta.setSizes([330, 850])
        govde = QWidget()
        d = QVBoxLayout(govde)
        d.setContentsMargins(0, 0, 0, 0)
        d.setSpacing(0)
        d.addWidget(self._ust())
        d.addWidget(orta, 1)
        d.addWidget(self._alt())
        self.setCentralWidget(govde)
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
        self.ekle_dugme.setFocus()
        self.yenile()
        if self.ayarlar["otomatik_guncelleme_kontrol"]:
            QTimer.singleShot(3000, self._sessiz_guncelleme)

    # ---------------------------------------------------------------- parçalar
    def _ust(self):
        u = QWidget()
        u.setObjectName("ust")
        d = QHBoxLayout(u)
        d.setContentsMargins(20, 10, 16, 10)
        d.setSpacing(12)
        d.addWidget(yazi("UYAP Evrak Asistanı", "marka"))
        d.addWidget(yazi("3.0 deneme", "rozet"), 0, Qt.AlignmentFlag.AlignVCenter)
        d.addStretch(1)
        d.addWidget(dugme("Ayarlar", self.ayarlar_ac))
        self.tema_anahtari = TemaAnahtari()
        self.tema_anahtari.setAccessibleName("Koyu tema")
        self.tema_anahtari.setChecked(tema.koyu_mu())
        self.tema_anahtari.clicked.connect(lambda v: self.tema_degistir("Dark" if v else "Light"))
        d.addWidget(self.tema_anahtari)
        return u

    def _sol(self):
        s = QWidget()
        s.setMinimumWidth(280)
        d = QVBoxLayout(s)
        d.setContentsMargins(16, 14, 8, 14)
        d.setSpacing(10)
        ust = QHBoxLayout()
        ust.addWidget(yazi("Evraklar", "baslik"))
        ust.addStretch(1)
        self.adet = yazi("", "soluk")
        ust.addWidget(self.adet)
        d.addLayout(ust)
        d.addWidget(self.liste, 1)
        self.ekle_dugme = dugme("Dosya ekle", self.dosya_ekle)
        d.addWidget(self.ekle_dugme)
        alt = QHBoxLayout()
        alt.setSpacing(6)
        self.yukari = dugme("Yukarı", lambda: self.liste.tasi(-1))
        self.asagi = dugme("Aşağı", lambda: self.liste.tasi(1))
        self.kaldir = dugme("Kaldır", self.liste.secileni_kaldir)
        self.temizle = dugme("Temizle", self._temizle)
        for b in (self.yukari, self.asagi, self.kaldir, self.temizle):
            b.setStyleSheet("padding-left: 6px; padding-right: 6px;")
            alt.addWidget(b, 1)
        d.addLayout(alt)
        return s

    def _alt(self):
        a = QWidget()
        a.setObjectName("alt")
        a.setFixedHeight(50)
        d = QHBoxLayout(a)
        d.setContentsMargins(20, 6, 16, 6)
        d.setSpacing(12)
        self.durum = QLabel()
        self.durum.setTextFormat(Qt.TextFormat.PlainText)
        self.cubuk = QProgressBar()
        self.cubuk.setTextVisible(False)
        self.cubuk.setFixedWidth(220)
        self.iptal = dugme("İptal", self._iptal_et)
        self.ac_dugme = dugme("Aç", lambda: sor.ac(self._sonuc_yolu))
        self.goster_dugme = dugme("Klasörde göster", lambda: sor.klasorde_goster(self._sonuc_yolu))
        self.surum_dugme = dugme("Sürüm sayfasını aç", lambda: QDesktopServices.openUrl(QUrl(self._sonuc_url)))
        d.addWidget(self.durum, 1)
        for w in (self.cubuk, self.iptal, self.ac_dugme, self.goster_dugme, self.surum_dugme):
            d.addWidget(w)
        self.sonuc("Hazır")
        self.cubuk.hide()
        self.iptal.hide()
        return a

    def _bekleyen_sekme(self, kartlar):
        sonuc = []
        for baslik, isler in kartlar:
            k = Kart(baslik)
            for n, (ad, aciklama) in enumerate(isler):
                if n:
                    k.ayrac()
                metin = QVBoxLayout()
                metin.setSpacing(2)
                metin.addWidget(yazi(ad))
                metin.addWidget(yazi(aciklama, "soluk", True))
                b = dugme("Başlat")
                b.setEnabled(False)
                b.setToolTip(HAZIRLANIYOR)
                b.setAccessibleName(ad)
                k.satir(b).insertLayout(0, metin, 1)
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
        self.adet.setText(f"{n} evrak" if n else "")
        for b in (self.yukari, self.asagi):
            b.setEnabled(secili and n > 1)
        self.kaldir.setEnabled(secili)
        self.temizle.setEnabled(n > 0)
        self.birlestir.yenile()

    def sonuc(self, metin, yol="", url=""):
        """Alt çubukta sonucu ve varsa dosyayı açan düğmeleri gösterir."""
        self._sonuc_yolu, self._sonuc_url = yol, url
        self.durum.setText(metin)
        self.ac_dugme.setVisible(bool(yol) and not os.path.isdir(yol))
        self.goster_dugme.setVisible(bool(yol))
        self.surum_dugme.setVisible(bool(url))

    def yeni_surum_bildir(self, r):
        self.sonuc(f"Yeni sürüm var: {r['surum']}", url=r["url"])

    def _is_basladi(self, ad):
        self._is_adi = ad
        self.sonuc(ad + "…")
        self.cubuk.setRange(0, 0)
        self.cubuk.show()
        self.iptal.setEnabled(True)
        self.iptal.show()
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
        tema.boya()
        self.tema_anahtari.setChecked(tema.koyu_mu())

    def _sessiz_guncelleme(self):
        """Açılışta bir kez; internet yoksa sessizce geçer. Kullanıcının işini bekletmesin diye ayrı yürür."""
        self._guncelleme_isi = IsYonetici(self)

        def goster(r):
            if r and not self.isler.calisiyor:
                self.yeni_surum_bildir(r)
        self._guncelleme_isi.baslat("", lambda _: guncelleme.yeni_surum(), goster)

    # ---------------------------------------------------------------- pencere olayları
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
