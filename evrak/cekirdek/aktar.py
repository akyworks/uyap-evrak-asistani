"""Açık belgeyi yeni PDF ya da TIFF olarak kaydeder.

Yazısı olan PDF sayfaları olduğu gibi kopyalanır, resme çevrilmez; yalnızca görüntü iyileştirmesi istenirse çevrilir."""
import io
import os
from dataclasses import dataclass

import pymupdf
from PIL import Image, TiffImagePlugin

from . import goruntu, isaret, karartma, yazi_tanima
from .goruntu import YOK
from .ortak import (PDF_UZANTILARI, IslemHatasi, dosyaya_yaz, font, harfleri_duzelt, hedefi_denetle, ilerleme_yok,
                    pdf_ac, uzanti)


@dataclass(frozen=True)
class Kalite:
    anahtar: str
    ad: str
    dpi: int            # 0: değiştirme
    jpeg: int
    siyah_beyaz: bool
    aciklama: str


KALITELER = (
    Kalite("ozgun", "Özgün kalite", 0, 90, False, "Çözünürlük korunur. Siyah-beyaz sayfalar kayıpsız saklanır."),
    Kalite("dengeli", "Dengeli (200 dpi)", 200, 75, False, "UYAP için önerilir. Büyük taramalar küçültülür."),
    Kalite("kucuk", "Küçük (150 dpi, siyah-beyaz)", 150, 60, True,
           "En küçük dosya. Fotoğraf ve renkli mühürler siyah-beyaz olur."))
KALITE = {k.anahtar: k for k in KALITELER}


def sayfa_hazirla(s, ayar, kalite):
    img, dpi = goruntu.sayfa_yukle(s.kaynak, s.kare)
    img = goruntu.iyilestir(goruntu.dondur(img, s.donus), ayar)
    if kalite.dpi and dpi > kalite.dpi * 1.05:
        kat = kalite.dpi / dpi
        boyut = max(1, round(img.width * kat)), max(1, round(img.height * kat))
        if img.mode == "1":
            img = goruntu.siyah_beyaz(img.convert("L").resize(boyut, Image.Resampling.LANCZOS), 160)
        else:
            img = img.resize(boyut, Image.Resampling.LANCZOS)
        dpi = float(kalite.dpi)
    img = isaret.resme_bas(img, s.isaretler, s.donus, dpi)
    if img.mode == "RGB" and goruntu.gri_mi(img):
        img = img.convert("L")
    if kalite.siyah_beyaz:
        img = goruntu.siyah_beyaz(img)
    return img, dpi


# ------------------------------------------------------------------ PDF

def _resim_koy(doc, img, dpi, jpeg):
    sayfa = doc.new_page(width=img.width * 72 / dpi, height=img.height * 72 / dpi)
    b = io.BytesIO()
    if img.mode != "1":
        img.save(b, "JPEG", quality=jpeg, optimize=True)
        sayfa.insert_image(sayfa.rect, stream=b.getvalue())
        return sayfa
    # Siyah-beyaz sayfa: faks sıkıştırması (G4) PDF'e çözülmeden gömülür
    img.save(b, "TIFF", compression="group4", strip_size=2 ** 30)
    with Image.open(b) as t:
        bas, uzun = t.tag_v2[273][0], t.tag_v2[279][0]
        bir_beyaz = t.tag_v2[262] == 1
    x = doc.get_new_xref()
    doc.update_object(x, f"<</Type/XObject/Subtype/Image/Width {img.width}/Height {img.height}"
                         "/BitsPerComponent 1/ColorSpace/DeviceGray>>")
    doc.update_stream(x, b.getvalue()[bas:bas + uzun], new=True, compress=False)
    doc.xref_set_key(x, "Filter", "/CCITTFaxDecode")
    doc.xref_set_key(x, "DecodeParms", f"<</K -1/Columns {img.width}/Rows {img.height}"
                                       f"/BlackIs1 {str(bir_beyaz).lower()}>>")
    sayfa.insert_image(sayfa.rect, xref=x)
    return sayfa


def _yazi_katmani(sayfa, kelimeler, dpi, yazi_tipi):
    """Görünmeyen yazı: belge aranabilir ve kopyalanabilir olur. Koordinatlar sayfanın görünen halindedir."""
    olcum, param = yazi_tipi
    for k in kelimeler:
        en = (k.x1 - k.x0) * 72 / dpi
        birim = olcum.text_length(k.metin, 1)
        if en <= 0 or birim <= 0:
            continue
        taban = pymupdf.Point(k.x0, k.y1 - (k.y1 - k.y0) * 0.2) * (72 / dpi)
        sayfa.insert_text(taban * sayfa.derotation_matrix, k.metin + " ", fontsize=en / birim, render_mode=3,
                          rotate=sayfa.rotation, **param)


def _acikta(kelimeler, s, boyut):
    """Karartılan yerlere değmeyen kelimeler"""
    kutular = [isaret.piksele(k, s.donus, boyut) for k in isaret.karartmalar(s.isaretler)]
    return [k for k in kelimeler
            if not any(k.x0 < r[2] and k.x1 > r[0] and k.y0 < r[3] and k.y1 > r[1] for r in kutular)]


def _pdf_kur(sayfalar, ayar, kalite, taninsin, ilerleme, bas, toplam):
    """(belge, yazısı okunamayan sayfa sayısı)"""
    doc, kaynaklar, okunamayan = pymupdf.open(), {}, 0
    karartilan = {s.kaynak for s in sayfalar if isaret.karartmalar(s.isaretler)}
    yazi_tipi = font("ocr")
    try:
        for i, s in enumerate(sayfalar):
            ilerleme(bas + i, toplam)
            pdf = uzanti(s.kaynak) in PDF_UZANTILARI
            yazili = pdf and yazi_tanima.yazisi_var(s.kaynak, s.kare)
            kapali = isaret.karartmalar(s.isaretler)
            kopya = pdf and ayar == YOK and (yazili or kalite.anahtar == "ozgun")
            if kopya:
                if s.kaynak not in kaynaklar:
                    kaynaklar[s.kaynak] = pdf_ac(s.kaynak)
                    if s.kaynak in karartilan:
                        kaynaklar[s.kaynak].bake()      # yorum ve form alanları da silinebilsin
                doc.insert_pdf(kaynaklar[s.kaynak], from_page=s.kare, to_page=s.kare)
                sayfa = doc[-1]
                isaret.pdfe_bas(sayfa, s.isaretler)     # karartma sonra: üstüne geldiği notu ve yazıyı da siler
                if kapali and not karartma.sayfayi_karart(sayfa, kapali):
                    doc.delete_page(-1)
                    kopya = False
            if kopya:
                sayfa.set_rotation((sayfa.rotation + s.donus) % 360)
                if yazili or not taninsin:
                    continue
                img, dpi = goruntu.sayfa_yukle(s.kaynak, s.kare)
                img = isaret.resme_bas(goruntu.dondur(img, s.donus), [x for x in s.isaretler if x.tur == isaret.KARART],
                                       s.donus, dpi)      # karartılan yazı yeniden okunmasın
            else:
                img, dpi = sayfa_hazirla(s, ayar, kalite)
                sayfa = _resim_koy(doc, img, dpi, kalite.jpeg)
                if yazili:          # resme çevrilen sayfanın kendi yazısı kaybolmasın
                    kelimeler = yazi_tanima.pdf_kelimeleri(s.kaynak, s.kare, dpi, s.donus)
                    _yazi_katmani(sayfa, _acikta(kelimeler, s, img.size), dpi, yazi_tipi)
                    continue
            if taninsin:
                try:
                    _yazi_katmani(sayfa, _acikta(yazi_tanima.tani(img, dpi), s, img.size), dpi, yazi_tipi)
                except IslemHatasi:
                    okunamayan += 1
        try:
            doc.subset_fonts()
        except Exception:
            pass        # yalnızca boyut kazancı kaybolur
        if karartilan:
            doc.scrub(hidden_text=False)       # taranmış sayfaların görünmez arama yazısı kalsın
        harfleri_duzelt(doc)
        return doc, okunamayan
    except BaseException:
        doc.close()
        raise
    finally:
        for k in kaynaklar.values():
            k.close()


def _karartmayi_denetle(veri, sayfalar) -> None:
    """Yazılacak dosyayı baştan açar; karartılan bir yerde yazı kalmışsa dosya hiç kaydedilmez."""
    with pymupdf.open("pdf", veri) as doc:
        for no, (sayfa, s) in enumerate(zip(doc, sayfalar), 1):
            kapali = [isaret.pdf_kutusu(sayfa, isaret.cevir(k, s.donus)) for k in isaret.karartmalar(s.isaretler)]
            if not kapali:
                continue
            for blok in sayfa.get_text("rawdict", flags=0)["blocks"]:
                for harf in (h for satir in blok.get("lines", ()) for p in satir["spans"] for h in p["chars"]):
                    r = pymupdf.Rect(harf["bbox"])
                    orta = (r.tl + r.br) / 2
                    if harf["c"].strip() and any(orta in k for k in kapali):
                        raise IslemHatasi(f"{no}. sayfada karartılan bir yerin altındaki yazı silinemedi. "
                                          "Güvenlik için dosya kaydedilmedi.")


def _veriyi_yaz(hedef, veri, sayfalar) -> None:
    if any(isaret.karartmalar(s.isaretler) for s in sayfalar):
        _karartmayi_denetle(veri, sayfalar)

    def yaz(gecici):
        with open(gecici, "wb") as f:
            f.write(veri)
    dosyaya_yaz(hedef, yaz)


def _sonuc(hedef, sayfalar, kalite, okunamayan=0, sinir=0):
    boyut = os.path.getsize(hedef)
    return {"yol": hedef, "sayfa": len(sayfalar), "boyut": boyut, "kalite": kalite, "okunamayan": okunamayan,
            "sigdi": not sinir or boyut <= sinir}


def _denetle(hedef, sayfalar):
    """Fotoğrafı düzeltilen ya da yazısı değiştirilen sayfanın kaynağı geçici kopyadır; kullanıcının dosyası asil'dedir."""
    if not sayfalar:
        raise IslemHatasi("Kaydedilecek sayfa kalmadı.")
    hedefi_denetle(hedef, {y for s in sayfalar for y in (s.kaynak, s.asil) if y})


def pdf_yaz(hedef, sayfalar, ayar=YOK, kalite="ozgun", taninsin=False, ilerleme=ilerleme_yok) -> dict:
    _denetle(hedef, sayfalar)
    k, n = KALITE[kalite], len(sayfalar)
    doc, okunamayan = _pdf_kur(sayfalar, ayar, k, taninsin, ilerleme, 0, n)
    with doc:
        ilerleme(n, n)
        veri = doc.tobytes(garbage=4, deflate=True)
    _veriyi_yaz(hedef, veri, sayfalar)
    return _sonuc(hedef, sayfalar, k, okunamayan)


def pdf_sigdir(hedef, sayfalar, sinir_bayt, ayar=YOK, taninsin=False, ilerleme=ilerleme_yok) -> dict:
    """Sınıra sığan en yüksek kaliteyi seçer; hiçbiri sığmazsa en küçüğünü kaydeder."""
    _denetle(hedef, sayfalar)
    n = len(sayfalar)
    toplam = n * (len(KALITELER) + bool(taninsin))
    for sira, k in enumerate(KALITELER):
        doc, okunamayan = _pdf_kur(sayfalar, ayar, k, False, ilerleme, sira * n, toplam)
        with doc:
            veri = doc.tobytes(garbage=4, deflate=True)
        if len(veri) <= sinir_bayt:
            break
    if taninsin:
        for k in KALITELER[sira:]:          # arama yazısı da yer tutar; sınırı aşarsa bir alt kalite denenir
            doc, okunamayan = _pdf_kur(sayfalar, ayar, k, True, ilerleme, toplam - n, toplam)
            with doc:
                veri = doc.tobytes(garbage=4, deflate=True)
            if len(veri) <= sinir_bayt:
                break
    ilerleme(toplam, toplam)
    _veriyi_yaz(hedef, veri, sayfalar)
    return _sonuc(hedef, sayfalar, k, okunamayan, sinir_bayt)


# ------------------------------------------------------------------ TIFF

def tiff_yaz(hedef, sayfalar, ayar=YOK, kalite="ozgun", ilerleme=ilerleme_yok) -> dict:
    _denetle(hedef, sayfalar)
    k, n = KALITE[kalite], len(sayfalar)

    def yaz(gecici):
        with TiffImagePlugin.AppendingTiffWriter(gecici, True) as tf:
            for i, s in enumerate(sayfalar):
                ilerleme(i, n)
                img, dpi = sayfa_hazirla(s, ayar, k)
                if img.mode == "1":
                    secenek = {"compression": "group4"}
                elif k.anahtar == "ozgun":
                    secenek = {"compression": "tiff_adobe_deflate"}
                else:
                    secenek = {"compression": "jpeg", "quality": k.jpeg}
                img.save(tf, format="TIFF", dpi=(dpi, dpi), **secenek)
                tf.newFrame()
        ilerleme(n, n)       # son iptal noktası
    dosyaya_yaz(hedef, yaz)
    return _sonuc(hedef, sayfalar, k)
