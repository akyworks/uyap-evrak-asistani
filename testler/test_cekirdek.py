"""Çekirdek işlemlerin testleri. Bütün veriler uydurmadır.   python -m pytest testler"""
import os
import shutil
import subprocess
import zipfile

import docx
import pymupdf
import pytest
from PIL import Image, ImageDraw

from evrak.cekirdek import imza, karartma, metaveri, metin, ortak, pdf_cevir, pdf_islem, udf, word
from evrak.cekirdek.ortak import IslemHatasi

TC = "10000000146"      # algoritmaya uyan, herkesçe bilinen deneme numarası
IBAN = "TR" + "0" * 24


def pdf_yap(yol, sayfalar, aci=0, punto=11):
    d = pymupdf.open()
    for satirlar in sayfalar:
        s = d.new_page()
        for i, t in enumerate(satirlar):
            s.insert_text((60, 80 + 30 * i), t, fontsize=punto, fontfile=ortak.FONT_YOLU, fontname="tr")
        s.set_rotation(aci)
    d.save(str(yol))
    return str(yol)


def duz(m):
    return m.replace("\u00a0", " ").replace("\u00ad", "-")      # Arial'de boşluk ve tire böyle geri okunuyor


def yazi(yol):
    with pymupdf.open(str(yol)) as d:
        return duz("\n".join(s.get_text() for s in d))


@pytest.fixture
def k(tmp_path):
    return lambda ad: str(tmp_path / ad)


# ------------------------------------------------------------------ ortak

def test_sayfa_araligi():
    a = ortak.sayfa_araligi_ayristir
    assert a("", 3) == [0, 1, 2]
    assert a("1-2, 5", 5) == [0, 1, 4]
    assert a("2–3", 5) == [1, 2] and a("4-", 5) == [3, 4]
    for kotu in ("abc", "0", "6", "3-1", "1-9", "-2", "1-2-3"):
        with pytest.raises(IslemHatasi):
            a(kotu, 5)


def test_her_islem_kaynagin_uzerine_yazmayi_reddeder(k):
    p = pdf_yap(k("a.pdf"), [["bir"], ["iki"]])
    once = open(p, "rb").read()
    dolayli = os.path.join(os.path.dirname(p), ".", "a.pdf")
    for islem in (lambda: pdf_islem.birlestir([p, p], dolayli), lambda: pdf_islem.sikistir(p, dolayli),
                  lambda: pdf_islem.dondur(p, p, [0], 90), lambda: pdf_islem.sayfalari_ayir(p, p, [0]),
                  lambda: pdf_islem.sayfalari_duzenle(p, p, [(0, 0)]), lambda: pdf_islem.kase_bas(p, p, ["x"]),
                  lambda: pdf_islem.filigran_bas(p, p, "x"), lambda: karartma.karart(p, p),
                  lambda: metaveri.pdf_metaveri_kazi(p, p)):
        with pytest.raises(IslemHatasi, match="Üzerine yazılamaz"):
            islem()
    assert open(p, "rb").read() == once


def test_yarida_kalan_islem_eski_dosyayi_bozmaz(k):
    open(k("h.pdf"), "w").write("eski")

    def patla(gecici):
        open(gecici, "w").write("yarım")
        raise RuntimeError
    with pytest.raises(RuntimeError):
        ortak.dosyaya_yaz(k("h.pdf"), patla)
    assert open(k("h.pdf")).read() == "eski" and len(os.listdir(k("."))) == 1


def test_sifreli_ve_bozuk_pdf_turkce_hata_verir(k):
    with pymupdf.open(pdf_yap(k("a.pdf"), [["x"]])) as d:
        d.save(k("s.pdf"), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="a", owner_pw="b")
    open(k("b.pdf"), "w").write("pdf değil")
    with pytest.raises(IslemHatasi, match="şifreli"):
        pdf_islem.dondur(k("s.pdf"), k("c.pdf"), [0], 90)
    with pytest.raises(IslemHatasi, match="açılamadı"):
        pdf_islem.sikistir(k("b.pdf"), k("c.pdf"))


# ------------------------------------------------------------------ karartma

def test_karartma_yazim_farklarini_yakalar(k):
    p = pdf_yap(k("a.pdf"), [[
        "Müvekkil: AHMET YILMAZ", "Davacı Ahmet Yılmaz'ın beyanı", "Tanık İSMAİL IŞIK geldi", "Ahmet", "Yılmaz imza",
        f"TC {TC}", "TC 100 000 001 46", "Sayı 12345678901 kalsın", f"IBAN {IBAN}", "IBAN TR00 0000 0000 0000 0000 0000 00",
        "TR00 0000 0000 0000", "0000 0000 00 bitti", "Tel 0532 000 00 00", "Tel +90 (532) 000 00 00", "Tel 0(212) 000 00 00",
        "Komşu satır kalsın"]])
    s = karartma.karart(p, k("o.pdf"), telefon=True, kelimeler=["ahmet yılmaz", "İsmail Işık"])
    m = yazi(k("o.pdf"))
    assert s.kaydedildi and not s.kalan_sayfalar and not s.taranmis_sayfalar
    for gizli in ("AHMET", "YILMAZ", "Ahmet", "Yılmaz", "İSMAİL", "IŞIK", TC, "100 000", "0000", "532", "212"):
        assert gizli not in m, (gizli, m)
    for kalan in ("Müvekkil", "Davacı", "beyanı", "Tanık", "geldi", "imza", "12345678901", "bitti", "Komşu satır kalsın"):
        assert kalan in m, (kalan, m)


def test_karartma_sik_satirlarda_komsuyu_silmez(k):
    d = pymupdf.open()
    s = d.new_page()
    for i, t in enumerate(["Üst satır ğjy", f"TC {TC}", "Alt satır ÇĞİ"]):
        s.insert_text((60, 80 + 11 * i), t, fontsize=11, fontfile=ortak.FONT_YOLU, fontname="tr")
    d.save(k("a.pdf"))
    karartma.karart(k("a.pdf"), k("o.pdf"))
    m = yazi(k("o.pdf"))
    assert "Üst satır ğjy" in m and "Alt satır ÇĞİ" in m and TC not in m


@pytest.mark.parametrize("aci", [0, 90, 180, 270])
def test_karartma_yan_sayfada_dogru_yeri_siler(k, aci):
    p = pdf_yap(k("a.pdf"), [[f"TC {TC}", "kalsın"]], aci)
    karartma.karart(p, k("o.pdf"))
    m = yazi(k("o.pdf"))
    assert TC not in m and "kalsın" in m
    with pymupdf.open(k("o.pdf")) as d:
        assert d[0].rotation == aci
        yer = pymupdf.Rect(82, 73, 130, 79) * d[0].rotation_matrix
        pix = d[0].get_pixmap(clip=yer.normalize(), colorspace=pymupdf.csGRAY)
        assert max(pix.samples) < 60      # siyah kutu tam numaranın üstünde


def test_karartma_yorum_form_ve_yer_imini_de_temizler(k):
    d = pymupdf.open(pdf_yap(k("a.pdf"), [["metin"]]))
    s = d[0]
    s.add_freetext_annot((60, 200, 300, 230), "Not: Mehmet Deneme")
    s.add_text_annot((60, 300), "Gizli not Mehmet Deneme")
    w = pymupdf.Widget()
    w.field_name, w.field_type, w.field_value = "ad", pymupdf.PDF_WIDGET_TYPE_TEXT, "Mehmet Deneme"
    w.rect = pymupdf.Rect(60, 400, 300, 420)
    s.add_widget(w)
    d.set_toc([[1, "Mehmet Deneme dosyası", 1]])
    d.save(k("b.pdf"))
    sonuc = karartma.karart(k("b.pdf"), k("o.pdf"), kelimeler=["MEHMET DENEME"])
    assert sonuc.kaydedildi and not sonuc.kalan_sayfalar
    with pymupdf.open(k("o.pdf")) as o:
        hepsi = o[0].get_text() + str(o.get_toc()) + "".join(o.xref_object(x) for x in range(1, o.xref_length()))
        hepsi += "".join((o.xref_stream(x) or b"").decode("latin-1") for x in range(1, o.xref_length()))
        assert "Mehmet" not in hepsi and "Deneme" not in hepsi and "metin" in o[0].get_text()


def test_karartma_taranmis_sayfayi_bildirir_ve_bos_yere_dosya_yazmaz(k):
    Image.new("L", (600, 800), 200).save(k("t.png"))
    d = pymupdf.open(pdf_yap(k("a.pdf"), [["veri yok"], [f"TC {TC}"]]))
    s = d.new_page()
    s.insert_image(s.rect, filename=k("t.png"))
    d[1].insert_image((60, 300, 400, 700), filename=k("t.png"))
    d.save(k("b.pdf"))
    r = karartma.karart(k("b.pdf"), k("o.pdf"))
    assert (r.adet, r.taranmis_sayfalar, r.resimli_sayfalar) == (1, [3], [2])
    r = karartma.karart(k("b.pdf"), k("o2.pdf"), tc=False, iban=True)
    assert not r.kaydedildi and r.adet == 0 and r.taranmis_sayfalar == [3] and not os.path.exists(k("o2.pdf"))


def test_karartma_yazinin_altindaki_tarama_piksellerini_siler(k):
    Image.new("RGB", (595, 842), (255, 0, 0)).save(k("t.png"))
    d = pymupdf.open()
    s = d.new_page()
    s.insert_image(s.rect, filename=k("t.png"))
    s.insert_text((60, 80), TC, fontsize=11)
    d.save(k("a.pdf"))
    karartma.karart(k("a.pdf"), k("o.pdf"))
    with pymupdf.open(k("o.pdf")) as o:
        pix = pymupdf.Pixmap(o, o[0].get_images()[0][0])
        assert pix.pixel(80, 76)[:3] != (255, 0, 0) and pix.pixel(300, 400)[:3] == (255, 0, 0)


# ------------------------------------------------------------------ birleştirme, bölme, sayfalar

def test_birlestirme_udf_ve_wordu_sessizce_atlamaz(k):
    p = pdf_yap(k("a.pdf"), [["x"]])
    assert pdf_islem.birlestirilemeyenler([p, k("b.udf"), k("c.docx")]) == [k("b.udf"), k("c.docx")]
    with pytest.raises(IslemHatasi, match="b.udf"):
        pdf_islem.birlestir([p, k("b.udf")], k("o.pdf"))
    assert not os.path.exists(k("o.pdf"))


@pytest.mark.parametrize("sona", [False, True])
def test_birlestirme_ek_listesi_ve_numara(k, sona):
    a = pdf_yap(k("Dava_dilekçesi.pdf"), [["bir"], ["iki"]])
    Image.new("RGBA", (300, 200), (10, 200, 10, 128)).save(k("seffaf.png"))
    r = pdf_islem.birlestir([a, k("seffaf.png")], k("o.pdf"), numara=True, numara_on_ek="EK-1", ek_listesi=True, ek_sona=sona)
    with pymupdf.open(k("o.pdf")) as d:
        assert r["sayfa"] == len(d) == 4
        liste = d[3 if sona else 0]
        m = duz(liste.get_text())
        assert "EK LİSTESİ" in m and "S. 1-2" in m and "Dava dilekçesi" in m and "Sayfa 1 / 3" not in m
        assert "EK-1 | Sayfa 1 / 3" in duz(d[0 if sona else 1].get_text())
        assert [b["page"] for b in liste.get_links()] == ([0, 2] if sona else [1, 3])
        assert len(d.get_toc()) == 3


def test_birlestirme_cok_sayfali_tiff(k):
    kareler = []
    for n in range(3):
        im = Image.new("1", (1728, 1145), 1)
        ImageDraw.Draw(im).rectangle((100, 100, 400, 100 + 50 * (n + 1)), fill=0)
        kareler.append(im)
    kareler[0].save(k("faks.tif"), save_all=True, append_images=kareler[1:], compression="group4", dpi=(204, 98))
    pdf_islem.birlestir([k("faks.tif")], k("o.pdf"))
    with pymupdf.open(k("o.pdf")) as d:
        assert len(d) == 3
        r = d[0].get_image_info()[0]
        # 204x98 dpi faks: 1728x1145 piksel aslında dikey bir A4 sayfadır
        assert d[0].rect.height > d[0].rect.width and r["bbox"][3] - r["bbox"][1] > r["bbox"][2] - r["bbox"][0]


@pytest.mark.parametrize("aci", [0, 90, 180, 270])
def test_numara_ve_kase_gorunen_yere_basilir(k, aci):
    p = pdf_yap(k("a.pdf"), [["x"]], aci)
    pdf_islem.birlestir([p], k("n.pdf"), numara=True)
    pdf_islem.kase_bas(p, k("k.pdf"), ["ASLI GİBİDİR", "Av. Deneme Kişi"], konum="Sağ Alt")
    for yol, aranan, alt, sag in ((k("n.pdf"), "Sayfa", 30, None), (k("k.pdf"), "ASLI", 80, 200)):
        with pymupdf.open(yol) as d:
            s = d[0]
            for blok in s.get_text("dict")["blocks"]:
                for satir in blok.get("lines", ()):
                    if aranan in satir["spans"][0]["text"]:
                        r = pymupdf.Rect(satir["bbox"]) * s.rotation_matrix
                        m = s.rotation_matrix
                        yon = pymupdf.Point(satir["dir"]) * pymupdf.Matrix(m.a, m.b, m.c, m.d, 0, 0)
                        assert r.y0 > s.rect.height - alt and yon.x > 0.99, (aci, r, yon)
                        assert sag is None or r.x0 > s.rect.width - sag
                        break
                else:
                    continue
                break
            else:
                pytest.fail("yazı bulunamadı")


def test_kase_sigmazsa_bos_kutu_basmaz(k):
    p = pdf_yap(k("a.pdf"), [["x"]])
    with pytest.raises(IslemHatasi, match="sığmıyor"):
        pdf_islem.kase_bas(p, k("o.pdf"), ["çok uzun bir kaşe metni " * 30])
    assert not os.path.exists(k("o.pdf"))


def _renkli_pdf(yol, sayfa):
    d = pymupdf.open()
    for n in range(sayfa):
        Image.effect_noise((1700, 2200), 60 + n).convert("RGB").save(yol + ".jpg", quality=92)
        s = d.new_page()
        s.insert_image(s.rect, filename=yol + ".jpg")
        s.insert_text((60, 80), f"sayfa {n}")
    d.save(yol)
    return yol


def test_akilli_sikistirma_gorseli_kucultur_yaziyi_korur(k):
    p = _renkli_pdf(k("a.pdf"), 1)
    r = pdf_islem.sikistir(p, k("o.pdf"))
    assert r["kuculdu"] and r["yeni_mb"] < r["eski_mb"] * 0.7 and "sayfa 0" in yazi(k("o.pdf"))


def test_sikistirma_dosyayi_buyutmez(k):
    p = pdf_yap(k("a.pdf"), [["kısa"]])
    pdf_islem.sikistir(p, k("b.pdf"))
    r = pdf_islem.sikistir(k("b.pdf"), k("o.pdf"), mod=pdf_islem.AGRESIF)
    assert r["yeni_mb"] <= r["eski_mb"]


def test_boyuta_gore_bolme(k):
    p = _renkli_pdf(k("a.pdf"), 6)
    os.mkdir(k("c"))
    sinir = os.path.getsize(p) / pdf_islem.MB / 6 * 2.5
    parcalar = pdf_islem.boyuta_gore_bol(p, k("c"), sinir)
    assert len(parcalar) == 3 and all(os.path.getsize(y) <= sinir * pdf_islem.MB and not asti for y, _, asti in parcalar)
    assert "".join(yazi(y) for y, _, _ in parcalar).split() == yazi(p).split()
    assert all(asti for _, _, asti in pdf_islem.boyuta_gore_bol(p, k("c"), sinir / 10))
    assert len(os.listdir(k("c"))) == 9       # ilk bölmenin dosyalarının üzerine yazılmadı


@pytest.mark.parametrize("nerede", [2, 4])
def test_iptal_edilen_islem_dosya_birakmaz(k, nerede):
    p = pdf_yap(k("a.pdf"), [["bir"], ["iki"], ["üç"], ["dört"]])
    os.mkdir(k("c"))

    def iptal(yapilan, toplam):
        if yapilan >= nerede:
            raise ortak.IptalEdildi
    for islem in (lambda: pdf_islem.boyuta_gore_bol(p, k("c"), 0.001, iptal),
                  lambda: pdf_islem.sayfa_sayfa_bol(p, k("c"), iptal),
                  lambda: pdf_islem.sikistir(p, k("c/s.pdf"), ilerleme=iptal),
                  lambda: pdf_islem.birlestir([p] * 4, k("c/b.pdf"), ilerleme=iptal),
                  lambda: karartma.karart(p, k("c/k.pdf"), kelimeler=["bir"], ilerleme=iptal)):
        with pytest.raises(ortak.IptalEdildi):
            islem()
        assert os.listdir(k("c")) == []


def test_sayfa_islemleri(k):
    p = pdf_yap(k("a.pdf"), [["bir"], [], ["üç"], ["dört"]])
    assert pdf_islem.bos_sayfalari_bul(p) == [1]
    pdf_islem.sayfalari_ayir(p, k("o.pdf"), [0, 2])
    assert yazi(k("o.pdf")).split() == ["bir", "üç"]
    pdf_islem.sayfalari_duzenle(p, k("d.pdf"), [(3, 90), (0, 0)])
    with pymupdf.open(k("d.pdf")) as d:
        assert [s.rotation for s in d] == [90, 0] and "dört" in d[0].get_text()
    pdf_islem.dondur(p, k("e.pdf"), [0, 1], 270)
    with pymupdf.open(k("e.pdf")) as d:
        assert [s.rotation for s in d] == [270, 270, 0, 0]
    assert len(pdf_islem.sayfa_sayfa_bol(p, k("."))) == 4
    pdf_islem.filigran_bas(p, k("f.pdf"), "GİZLİDİR")
    assert yazi(k("f.pdf")).count("GİZLİDİR") == 4


# ------------------------------------------------------------------ dönüştürme

def _dilekce(yol, resim):
    Image.new("RGB", (80, 40), (0, 0, 200)).save(resim)
    d = docx.Document()
    d.core_properties.author = "Gizli Yazar"
    d.add_paragraph().add_run("Sayın Mahkeme çğıöşü").bold = True
    d.add_picture(resim)
    t = d.add_table(2, 2)
    for i, m in enumerate(("Ad", "Tutar", "Ali Veli", "100")):
        t.cell(i // 2, i % 2).text = m
    d.add_paragraph("Saygılarımla")
    d.save(yol)


def test_word_udf_word_gidis_donus(k):
    _dilekce(k("a.docx"), k("r.png"))
    belge, ist, _ = udf.docx_to_udf_cevir(k("a.docx"))
    belge.kaydet(k("a.udf"))
    assert ist["resim"] == 1
    r = word.udf_den_docx(k("a.udf"), k("b.docx"))
    assert r == {"bicimli": True, "resim": 1, "atlanan": 0}
    d = docx.Document(k("b.docx"))
    m = "\n".join(p.text for p in d.paragraphs)
    assert "Sayın Mahkeme çğıöşü" in m and "Saygılarımla" in m and "\u00b8" not in m
    assert d.tables[0].cell(1, 0).text.strip() == "Ali Veli" and len(d.inline_shapes) == 1
    assert next(r for p in d.paragraphs for r in p.runs if "Sayın" in r.text).bold
    assert "Ali Veli" in metin.belge_metni_cikar(k("a.docx")) and "Ali Veli" in metin.belge_metni_cikar(k("a.udf"))


def test_udf_beklenmedik_yapida_yazi_kaybolmaz(k):
    with zipfile.ZipFile(k("a.udf"), "w") as z:
        z.writestr("content.xml", '<template><content><![CDATA[Birinci satır\nİkinci satır\n]]></content><elements>'
                                  '<paragraph><content startOffset="0" length="7"/></paragraph></elements></template>')
    assert word.udf_den_docx(k("a.udf"), k("b.docx"))["bicimli"] is False
    assert [p.text for p in docx.Document(k("b.docx")).paragraphs] == ["Birinci satır", "İkinci satır"]
    open(k("bozuk.udf"), "w").write("x")
    with pytest.raises(IslemHatasi):
        word.udf_den_docx(k("bozuk.udf"), k("c.docx"))


def test_pdf_udf_ve_word(k):
    p = pdf_yap(k("a.pdf"), [["Davacı Ayşe Deneme"], ["İkinci sayfa"]])
    b = udf.UdfBelge()
    pdf_cevir.pdf_den_udf(p, b, 510, False, [])
    b.kaydet(k("a.udf"))
    pdf_cevir.pdf_den_docx(p, k("a.docx"))
    for yol in (k("a.udf"), k("a.docx")):
        m = duz(metin.belge_metni_cikar(yol))
        assert "Davacı Ayşe Deneme" in m and "İkinci sayfa" in m


def test_metaveri(k):
    _dilekce(k("a.docx"), k("r.png"))
    assert any("Gizli Yazar" in b for b in metaveri.docx_metaveri_kazi(k("a.docx"), k("b.docx")))
    assert not docx.Document(k("b.docx")).core_properties.author
    with pymupdf.open(pdf_yap(k("a.pdf"), [["x"]])) as d:
        d.set_metadata({"author": "Gizli Yazar"})
        d.save(k("b.pdf"))
    metaveri.pdf_metaveri_kazi(k("b.pdf"), k("c.pdf"))
    assert b"Gizli" not in open(k("c.pdf"), "rb").read()


# ------------------------------------------------------------------ e-imza

def test_imza_izi_gecerli_diye_gosterilmez(k):
    with zipfile.ZipFile(k("s.udf"), "w") as z:
        z.writestr("content.xml", "<template><content>x</content></template>")
        z.writestr("sign.sgn", "rastgele")
    p = pdf_yap(k("a.pdf"), [["Signature kelimesi geçiyor"]])
    assert imza.eimza_bilgisi_al(p)["durum"] == "yok"
    open(p, "ab").write(b"\n% /ByteRange /Contents\n")
    for yol in (k("s.udf"), p):
        b = imza.eimza_bilgisi_al(yol)
        assert b["durum"] == "okunamadi" and b["imzalayan"] is None, b
        assert "geçerli" not in b["aciklama"].lower()


@pytest.mark.skipif(not shutil.which("openssl"), reason="openssl yok")
def test_gercek_imzada_imzalayan_okunur(k):
    def ssl(*a):
        subprocess.run(["openssl", *a], check=True, capture_output=True, cwd=k("."))
    open(k("istek.cnf"), "w").write("[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN=Deneme Imzaci\nO=Deneme Kurum\n")
    open(k("veri"), "w").write("x")
    ssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "a.key", "-out", "a.crt", "-config", "istek.cnf")
    ssl("cms", "-sign", "-binary", "-nodetach", "-in", "veri", "-signer", "a.crt", "-inkey", "a.key", "-outform", "DER", "-out", "i.p7")
    with zipfile.ZipFile(k("s.udf"), "w") as z:
        z.writestr("content.xml", "<template/>")
        z.write(k("i.p7"), "sign.sgn")
    b = imza.eimza_bilgisi_al(k("s.udf"))
    assert (b["durum"], b["imzalayan"]) == ("bulundu", "Deneme Imzaci") and "doğrulanmaz" in b["aciklama"]
