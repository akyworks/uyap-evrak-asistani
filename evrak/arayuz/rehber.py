"""Evrakın yerinde açılan sayfalar ve “Nasıl kullanılır?” metni."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from .parcalar import Kart, dugme, ikili, kaydirmali, yazi

_DEGISMEZ = ("Özgün dosyanız değişmez", "Her işlem yeni bir dosya oluşturur.")
_METIN = ("Metni düzenleme", "PDF ve UDF'de Metni düzenle aracını açıp paragrafa tıklayın ve yazın. Paragraf uzarsa altındaki "
                            "bölüm aşağı kayar; yazı sonraki sayfaya geçmez. Taranmış sayfada çalışmaz.")
_AYNI = ("Aynı sayfalar", "İki kez eklenmiş ya da taranmış sayfaları yan yana gösterir. Hangisinin çıkacağına siz karar "
                          "verirsiniz.")
_FILIGRAN = ("Filigran", "Seçtiğiniz sayfaların arkasına ya da üstüne yazı basar; tercihleriniz hatırlanır.")
_ARA = QKeySequence("Ctrl+K").toString(QKeySequence.SequenceFormat.NativeText)

# (başlık, simge, ((konu, açıklama), …)). 
_BASLARKEN = ("Başlarken", "ekle", (
    ("Evrak ekleme", "Dosyaları ya da klasörü pencereye sürükleyin ya da üstteki Ekle'ye basın. PDF, UDF, Word, TIFF ve "
                     "fotoğraflar eklenir."),
    ("Evrak seçme", "Üstteki sekmeden ya da sağdaki listeden seçtiğiniz evrak ortada açılır. Word belgesi burada gösterilmez; "
                    "Word'de aç düğmesiyle açılır, işlemleri yine yapılır."),
    ("Eski Word dosyası", "Uzantısı .doc olan belge eklenirken .docx kopyasına çevrilir; asıl dosya değişmez. Biçim küçük "
                          "farklar gösterebilir, sonucu asıl evrakla karşılaştırın."),
    ("İşlem bulma", "Soldaki listede yalnızca seçili evraka uyan işlemler görünür. Üstteki menüler listeyi daraltır; soluk "
                    f"menüde bu evraka uyan işlem yoktur. {_ARA} ile işlemi adından da bulursunuz."),
    _DEGISMEZ,
    ("Kaydetme", "Sayfada yaptığınız değişiklikleri sağ üstteki Kaydet simgesiyle yeni bir PDF ya da TIFF olarak kaydedin. "
                 "Yanındaki ok son değişikliği geri alır."),
    ("Dava dosyası", "Evrak listesinin altındaki üç noktadan kaydedin. Evrakların kopyaları, sıraları, notlarınız ve "
                     "birleştirme seçenekleri tek dosyada durur; açınca kaldığınız yerden sürdürürsünüz. Dosyayı alan "
                     "herkes evrakları görebilir. Asıl evrak sonradan değişirse içindeki kopya değişmez.")))
_DUZENLE = ("Düzenle", "kalem", (
    ("Sayfada gezinme", "Sağ kenardaki sütunda sayfa numarası, yakınlık ve belgede arama vardır."),
    ("Araç kutusu", "Sayfanın yanındaki kutuda metin düzenleme, alan seçme, büyüteç, fosforlu kalem, not, yazı ve karartma "
                    "vardır. En üstteki ok aracı bırakır."),
    _METIN,
    ("Sayfaları düzenleme", "Sayfalar yan yana açılır. Sürükleyerek sıralayın; döndürün, silin ya da başka dosyanın sayfalarını "
                            "ekleyin. Kapat deyince sayfaya dönersiniz."),
    _AYNI,
    ("Soluk tarama", "Görüntüyü iyileştir, soluk yazıyı koyulaştırır ve lekeleri azaltır."),
    ("Telefon fotoğrafı", "Fotoğrafı düzelt; kâğıdı kırpar, düzleştirir, gölgeyi giderir."),
    ("Yazı kopyalama", "Araç kutusundan alan seçmeyi açıp sayfada bir alan çizin; açılan menüden yazı ya da resim olarak "
                       "kopyalayın. Taranmış sayfadaki yazı da tanınır."),
    ("Kaynaklı alıntı", "Aynı menüde Seçimi kaynağıyla kopyala deyin. Yazının sonuna evrak adı ve sayfa numarası eklenir."),
    ("İşaretleme", "Notu ve sayfaya yazdığınız yazıyı sürükleyerek taşırsınız. İşaretler yeni dosyaya geçer."),
    ("Sayfa numarası", "Yalnızca açık evrakı numaralar. EK-3 gibi bir ön ek yazabilir, ilk numarayı ve sayfaları seçebilirsiniz."),
    ("Ek kapağı", "Açık evrakın başına ek numarasını ve adını yazan bir sayfa koyar. Birden çok ek için Evrakları birleştir "
                  "daha hızlıdır; numara ve kapağı hepsine birden ekler."),
    _FILIGRAN,
    ("Kısayollar", "Evrak açıkken sol üstteki Menü'de Sayfa'nın altındaki Kısayollar bütün kısayolları gösterir.")))
_BOLUMLER = (
    _BASLARKEN,
    _DUZENLE,
    ("Birleştir ve böl", "birlestir", (
        ("Birleştirme", "PDF, UDF, Word ve görseller listedeki sırayla tek PDF olur. Sırayı listede sürükleyerek değiştirin."),
        ("Ek numarası", "Sayfa numarasını açın: her evrak sırayla EK-1, EK-2 damgası alır. İsterseniz hepsi tek ek kalır."),
        ("Ek listesi", "Her ekin adını ve sayfa aralığını gösteren bir sayfa ekler. Satıra tıklayınca o eke gidilir."),
        ("Ek kapağı", "Her ekin önüne numarasını ve adını yazan bir sayfa koyar. Kapak, ekin ilk sayfası sayılır."),
        ("Delil listesi", "Ek numaralarını, evrak adlarını ve sayfa aralıklarını ayrı bir UDF ya da Word dosyası yapar."),
        ("Düzenlediğiniz evrak", "Not, karartma ve silinen sayfalar birleştirmeye de geçer; ayrıca kaydetmeniz gerekmez."),
        ("Sıkıştırma", "Akıllı yöntem yazıları korur. Agresif yöntem sayfaları resme çevirir, taranmış evrakta işe yarar."),
        ("Boyuta göre bölme", "Büyük PDF'i UYAP'a yüklenebilecek parçalara ayırır; hiçbir sayfa bölünmez."))),
    ("Dönüştür", "donustur", (
        ("UDF ve Word", "UYAP belgelerini PDF'e ve Word'e, Word dilekçelerini UDF'e çevirir. Asıl UDF'yi saklayın."),
        ("PDF'ten UDF ve Word'e", "Yazı ve görselleri aktarır. Tablolar UDF'e tablo olarak, Word'e düz yazı olarak geçer. "
         "Sonucu göndermeden önce gözden geçirin."),
        ("Yazıyı çıkarma", "Evraktaki yazıyı tek pencerede gösterir, kopyalamanızı sağlar."),
        ("Tarih ve tutar listesi", "Listedeki bütün evrakları tarar. Satıra çift tıklayınca geçtiği yer açılır. Yalnızca "
                                   "yazılanı bulur, hesap yapmaz; önemli olanları evraktan doğrulayın."))),
    ("Gizlilik ve imza", "temizle", (
        ("e-İmza bilgisi", "İmzalayanı ve zamanı gösterir. İmzanın geçerli olup olmadığını doğrulamaz."),
        ("Aslı Gibidir kaşesi", "Seçtiğiniz sayfalara basılır; tercihleriniz hatırlanır."),
        ("Karartma", "Kişisel verileri bulup sayfada gösterir, taranmış evrak dahil. Kutu ekleyip çıkarın, "
                     "sonra kaydedin; kapatılan yerler yeni dosyadan silinir."),
        ("Gizli bilgiler", "Dosyadaki yazar adını, tarihi ve düzenleme izlerini siler; içerik değişmez."),
        ("PDF şifresi", "PDF'e açılış şifresi koyar ya da bildiğiniz şifreyi kaldırır. Unutulan şifre kurtarılamaz."),
        ("e-İmzalı evrak", "Düzenlenen PDF'te e-imza kalmaz. İmzalı özgün dosyayı saklayın."))),
)


class BilgiSayfasi(QWidget):
    """Evrakın yerinde açılan sayfa: üstte başlığı ve Kapat düğmesi, altında kartlar. Esc de kapatır."""

    def __init__(self, baslik, kapat, *kartlar):
        super().__init__()
        ust = QWidget()
        s = QHBoxLayout(ust)
        s.setContentsMargins(24, 0, 24, 0)
        s.addWidget(yazi(baslik, "sayfa_basligi"))
        s.addStretch(1)
        s.addWidget(dugme("Kapat", kapat))
        self.alan = kaydirmali(ust, *kartlar)
        d = QVBoxLayout(self)
        d.setContentsMargins(0, 0, 0, 0)
        d.addWidget(self.alan)
        esc = QShortcut(QKeySequence("Esc"), self, context=Qt.ShortcutContext.WidgetWithChildrenShortcut)
        esc.activated.connect(kapat)

    def yenile(self):
        pass


class RehberSayfasi(BilgiSayfasi):
    def __init__(self, p):
        kartlar = []
        for baslik, simge, maddeler in _BOLUMLER:
            k = Kart(baslik, simge=simge)
            for ad, aciklama in maddeler:
                k.ic.addLayout(ikili(ad, aciklama))
            kartlar.append(k)
        super().__init__("Nasıl kullanılır?", p.bilgi_kapat, *kartlar)
