"""Ana pencerenin testleri. Dosya seçme ve uyarı pencereleri taklit edilir."""
import os
import threading
import time
import zipfile

import pymupdf
import pytest
from PIL import Image

pytest.importorskip("PySide6")
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QDropEvent  # noqa: E402

from evrak.arayuz import pencere as pencere_modulu  # noqa: E402
from evrak.arayuz import sor, tema  # noqa: E402
from evrak.arayuz.uygulama import Uygulama  # noqa: E402
from evrak.cekirdek import guncelleme  # noqa: E402
from evrak.cekirdek.ayarlar import ayar_kaydet, ayarlari_yukle  # noqa: E402
from evrak.cekirdek.ortak import IslemHatasi  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return Uygulama(["test"])


@pytest.fixture
def p(app, monkeypatch, tmp_path):
    ayar_kaydet("otomatik_guncelleme_kontrol", False)
    ayar_kaydet("tema", "Light")
    tema.tema_sec("Light")
    w = pencere_modulu.Pencere()
    w.uyarilar, w.onaylar, w.cevap = [], [], True
    monkeypatch.setattr(sor, "uyar", lambda ust, b, m, a="": w.uyarilar.append((b, m, a)))
    monkeypatch.setattr(sor, "onayla", lambda ust, b, m, e, h="": w.onaylar.append((b, m)) or w.cevap)
    w.show()
    yield w
    w.isler.iptal_et()
    w.isler.bekle(10)
    w.close()
    w.deleteLater()
    app.processEvents()


def bekle(app, kosul, saniye=15):
    son = time.time() + saniye
    while not kosul():
        assert time.time() < son, "zaman aşımı"
        app.processEvents()
        time.sleep(0.005)


@pytest.fixture
def dosyalar(tmp_path):
    for ad, n in (("ek10.pdf", 1), ("ek2.pdf", 3)):
        d = pymupdf.open()
        for i in range(n):
            d.new_page().insert_text((60, 80), f"{ad} {i}")
        d.save(tmp_path / ad)
    Image.new("RGB", (200, 300), "red").save(tmp_path / "foto.jpg")
    with zipfile.ZipFile(tmp_path / "dilekce.udf", "w") as z:
        z.writestr("content.xml", "<template/>")
        z.writestr("sign.sgn", "rastgele")
    (tmp_path / "liste.xlsx").write_text("x")
    return lambda ad: str(tmp_path / ad)


def test_ekleme_siralama_ve_kaldirma(app, p, dosyalar):
    p.dosyalari_ekle([dosyalar(".")])
    assert [os.path.basename(y) for y in p.liste.yollar()] == ["dilekce.udf", "ek2.pdf", "ek10.pdf", "foto.jpg"]
    p.dosyalari_ekle([dosyalar("ek2.pdf"), dosyalar("liste.xlsx")])
    assert p.liste.count() == 4 and "1 dosyanın türü desteklenmiyor" in p.durum.text()
    p.liste.clearSelection()
    p.liste.setCurrentRow(1)
    p.yukari.click()
    assert os.path.basename(p.liste.yollar()[0]) == "ek2.pdf" and p.secili_pdf().endswith("ek2.pdf")
    p.yukari.click()
    assert os.path.basename(p.liste.yollar()[0]) == "ek2.pdf"
    p.kaldir.click()
    assert p.liste.count() == 3 and p.adet.text() == "3 evrak"
    p.temizle.click()
    assert p.liste.count() == 0 and not p.birlestir.birlestir_dugme.isEnabled()


def test_surukle_birak(app, p, dosyalar):
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(dosyalar("ek2.pdf"))])
    p.dropEvent(QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, m, Qt.MouseButton.LeftButton,
                           Qt.KeyboardModifier.NoModifier))
    assert p.liste.count() == 1


def test_imza_izi_listede_gorunur(app, p, dosyalar):
    from evrak.arayuz.liste import IMZA
    p.dosyalari_ekle([dosyalar("dilekce.udf")])
    bekle(app, lambda: p.liste.item(0).data(IMZA))
    assert p.liste.item(0).data(IMZA)["durum"] == "okunamadi"
    p.grab()       # çizim hatasız


def test_birlestirme_disarida_kalani_once_sorar(app, p, dosyalar, monkeypatch, tmp_path):
    hedef = str(tmp_path / "sonuc.pdf")
    monkeypatch.setattr(sor, "kaydet_yeri", lambda *a: hedef)
    p.dosyalari_ekle([dosyalar(a) for a in ("ek2.pdf", "dilekce.udf", "foto.jpg")])
    assert "2 evrak birleştirilecek, 1 evrak dışarıda" in p.birlestir.ozet.text()
    p.cevap = False
    p.birlestir.birlestir_dugme.click()
    assert "dilekce.udf" in p.onaylar[0][1] and not p.isler.calisiyor
    p.cevap = True
    p.birlestir.numara.setChecked(True)
    p.birlestir.fihrist.setChecked(True)
    p.birlestir.birlestir_dugme.click()
    assert p.isler.calisiyor and not p.birlestir.birlestir_dugme.isEnabled() and p.iptal.isVisible()
    bekle(app, lambda: not p.isler.calisiyor)
    with pymupdf.open(hedef) as d:
        assert len(d) == 5
    assert "1 evrak dışarıda kaldı" in p.durum.text() and p.ac_dugme.isVisible() and not p.cubuk.isVisible()
    assert ayarlari_yukle()["fihrist_aktif"] is True


def test_kaynagin_uzerine_yazma_uyari_verir(app, p, dosyalar, monkeypatch):
    monkeypatch.setattr(sor, "kaydet_yeri", lambda *a: dosyalar("ek2.pdf"))
    p.dosyalari_ekle([dosyalar("ek2.pdf")])
    p.birlestir.sikistir_dugme.click()
    bekle(app, lambda: not p.isler.calisiyor)
    assert "Üzerine yazılamaz" in p.uyarilar[0][1] and not p.uyarilar[0][2]


def test_bolme_ve_sinir_uyarisi(app, p, dosyalar, monkeypatch, tmp_path):
    (tmp_path / "parcalar").mkdir()
    monkeypatch.setattr(sor, "klasor_sec", lambda *a: str(tmp_path / "parcalar"))
    p.dosyalari_ekle([dosyalar("ek2.pdf")])
    p.birlestir.sinir.setRange(0.0001, 10)
    p.birlestir.sinir.setDecimals(4)
    p.birlestir.sinir.setValue(0.0001)
    p.birlestir.bol_dugme.click()
    bekle(app, lambda: not p.isler.calisiyor)
    assert len(os.listdir(tmp_path / "parcalar")) == 3 and "sınırı aşıyor" in p.uyarilar[0][0]


def test_iptal_ve_beklenmeyen_hata(app, p):
    basladi = threading.Event()

    def uzun(ilerleme):
        for i in range(10_000):
            ilerleme(i, 10_000)
            basladi.set()
            time.sleep(0.002)
    p.isler.baslat("Deneme", uzun, lambda r: pytest.fail("bitmemeliydi"))
    bekle(app, basladi.is_set)
    assert not p.isler.baslat("İkinci", uzun, None)       # aynı anda tek iş
    p.iptal.click()
    bekle(app, lambda: not p.isler.calisiyor)
    assert "iptal edildi" in p.durum.text()
    p.isler.baslat("Hatalı", lambda i: 1 / 0, None)
    bekle(app, lambda: not p.isler.calisiyor)
    assert "Beklenmeyen" in p.uyarilar[0][1] and "ZeroDivisionError" in p.uyarilar[0][2]


def test_is_surerken_kapatma_sorar(app, p):
    p.isler.baslat("Deneme", lambda ilerleme: [(ilerleme(1, 9), time.sleep(0.01)) for _ in range(2000)], lambda r: None)
    p.cevap = False
    assert p.close() is False and p.isVisible()
    p.cevap = True
    assert p.close() is True and p.isler.bekle(0)


def test_tema_kaydedilir(app, p):
    p.tema_anahtari.click()
    assert ayarlari_yukle()["tema"] == "Dark"
    p.tema_anahtari.click()
    assert ayarlari_yukle()["tema"] == "Light"


def test_ayarlar_ve_guncelleme(app, p, monkeypatch):
    a = pencere_modulu.AyarlarPenceresi(p)

    def yok():
        raise IslemHatasi("Güncelleme denetlenemedi.")
    for islev, beklenen in ((yok, "denetlenemedi"), (lambda: None, "Yeni sürüm yok"),
                            (lambda: {"surum": "9.9.9", "url": "https://example.com"}, "9.9.9")):
        monkeypatch.setattr(guncelleme, "yeni_surum", islev)
        a.denetle.click()
        bekle(app, lambda: a.denetle.isEnabled())
        assert beklenen in a.durum.text()
    assert not p.surum_dugme.isHidden()


def test_surum_karsilastirma():
    s = guncelleme.surum_sayilari
    assert s("3.0.0") > s("2.2.0") and s("3.10.0") > s("3.9.1") and s("3.0.0") == s("v3.0.0")



@pytest.mark.parametrize("en", [940, 1500])
@pytest.mark.parametrize("punto", [None, 22])
def test_yuzen_parcalar_ust_uste_binmez(app, p, dosyalar, en, punto):
    if punto:        # geniş yazı tipi
        p.sekmeler.setStyleSheet(f"QPushButton {{ font-size: {punto}px; }}")
        p.sonuc("")
        app.processEvents()
    p.resize(en, 600)
    p.dosyalari_ekle([dosyalar("ek2.pdf")])
    p.sonuc("x" * 40, dosyalar("ek2.pdf"))
    app.processEvents()
    s = p.sahne
    pay = 2 * s.ust.GOLGE
    assert s.ust.x() + s.ust.width() - pay < s.sag.x() and s.ust.x() + s.ust.GOLGE >= 0
    assert s.alt.isVisible() and s.alt.x() >= 0 and s.alt.x() + s.alt.width() <= s.width()


def test_sekmeler_ve_acilan_ayrintilar(app, p):
    for i in (3, 1, 0):
        p.sekmeler.sec(i)
        assert p.sahne.yigin.currentIndex() == i
    p.birlestir.numara.setChecked(False)
    assert not p.birlestir.on_ek.isVisible()
    p.birlestir.numara.setChecked(True)
    assert p.birlestir.on_ek.isVisible()
    p.birlestir.fihrist_konum.sec(1)
    assert ayarlari_yukle()["fihrist_konum"] == "Sona"
    p.birlestir.fihrist_konum.sec(0)


def test_kisa_bilgi_kendiliginden_kaybolur(app, p):
    p._gizle.setInterval(10)
    p.sonuc("5 evrak eklendi.")
    assert p.sahne.alt.isVisible()
    bekle(app, lambda: not p.sahne.alt.isVisible())
