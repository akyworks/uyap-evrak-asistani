"""Sayfayı ekranda göstermek ve kaydetmek için görüntüye çevirir: TIFF, PDF ve görsel.
Faks çözünürlüğü düzeltme, döndürme ve okunabilirlik iyileştirmesi de burada."""
import os
import threading
from dataclasses import dataclass

import pymupdf
from PIL import Image, ImageChops, ImageFilter

from .ortak import GORSEL_UZANTILARI, PDF_UZANTILARI, IslemHatasi, pdf_ac, uzanti

Image.MAX_IMAGE_PIXELS = None       # büyük taramalar Pillow'un güvenlik sınırına takılmasın

ACILABILEN = PDF_UZANTILARI + GORSEL_UZANTILARI + (".udf",)      # UDF, belge.py'de PDF'e çevrilip gösterilir
_A4_EN = 8.27                       # inç
_EN_COK_PIKSEL = 40_000_000
_kilit = threading.RLock()          # pymupdf aynı anda birden çok iş parçacığından çağrılmaz


# ------------------------------------------------------------------ yükleme

def sayfa_sayisi(yol: str) -> int:
    if uzanti(yol) in PDF_UZANTILARI:
        with _kilit, pdf_ac(yol) as doc:
            return len(doc)
    try:
        with Image.open(yol) as im:
            return int(getattr(im, "n_frames", 1)) if im.format == "TIFF" else 1
    except Exception:
        raise IslemHatasi(f"“{os.path.basename(yol)}” açılamadı. Dosya bozuk ya da desteklenmeyen türde olabilir.")


def sayfa_yukle(yol: str, kare: int, dpi: float = 0):
    """(görüntü, dpi). Görüntünün kipi '1', 'L' ya da 'RGB' olur. dpi yalnızca PDF'te seçilebilir."""
    if uzanti(yol) in PDF_UZANTILARI:
        with _kilit, pdf_ac(yol) as doc:
            return _pdf_sayfasi(doc[kare], dpi)
    try:
        with Image.open(yol) as im:
            im.seek(kare)
            yazili = im.info.get("dpi")
            yan = im.format == "TIFF" and im.getexif().get(274) in (5, 6, 7, 8)
            im.load()                   # TIFF burada kendi yönüne döner; en ve boy çözünürlüğü de yer değiştirir
            if yan and yazili:
                yazili = yazili[1], yazili[0]
            if im.format != "TIFF":
                from PIL import ImageOps
                ImageOps.exif_transpose(im, in_place=True)      # telefon fotoğrafı yan durmasın
            img = _sadelestir(im)
    except Exception:
        img, yazili = _yedek_yukle(yol, kare)
    x, y = _dpi_coz(yazili, img.width)
    if abs(x - y) / max(x, y) > 0.05:       # faks: basık yazılar kare piksele getirilir
        yontem = Image.Resampling.NEAREST if img.mode == "1" else Image.Resampling.BICUBIC
        # Az noktalı yön büyütülür, çözünürlük kaybolmaz
        img = img.resize((max(1, round(img.width * max(1, y / x))), max(1, round(img.height * max(1, x / y)))), yontem)
    return img, max(x, y)


def _yedek_yukle(yol, kare):
    """Pillow'un okuyamadığı eski tür sıkıştırmalar için"""
    try:
        with _kilit, pymupdf.open(yol) as doc:
            return _pdf_sayfasi(doc[kare], 0)[0], None
    except Exception:
        raise IslemHatasi(f"“{os.path.basename(yol)}” dosyasının {kare + 1}. sayfası okunamadı.")


def _pdf_sayfasi(sayfa, dpi):
    dpi = dpi or _pdf_dpi(sayfa)
    alan = sayfa.rect.width * sayfa.rect.height / 5184
    if alan * dpi * dpi > _EN_COK_PIKSEL:
        dpi = (_EN_COK_PIKSEL / alan) ** 0.5
    olcek = pymupdf.Matrix(dpi / 72, dpi / 72)
    pix = sayfa.get_pixmap(matrix=olcek, alpha=False, colorspace=pymupdf.csRGB)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    return (img.convert("L") if gri_mi(img) else img), float(dpi)


def _pdf_dpi(sayfa):
    """Taranmış sayfada taramanın kendi çözünürlüğü, diğerlerinde 200"""
    en_iyi = 0
    for g in sayfa.get_image_info():
        en, boy = pymupdf.Rect(g["bbox"]).width, pymupdf.Rect(g["bbox"]).height
        if en * boy > 0.6 * abs(sayfa.rect.width * sayfa.rect.height):
            en_iyi = max(en_iyi, max(g["width"], g["height"]) * 72 / max(en, boy))
    return min(400, max(150, round(en_iyi))) if en_iyi else 200


def _dpi_coz(dpi, en):
    try:
        x, y = float(dpi[0]), float(dpi[1])
    except Exception:
        x = y = 0.0
    tahmin = max(100.0, min(600.0, round(en / _A4_EN)))
    if not (1 < x < 10000 and 1 < y < 10000 and 0.2 < x / y < 5):         # yok ya da bozuk
        return tahmin, tahmin
    if x < 100 and en > 1500:       # bazı tarayıcılar 300 dpi taramaya 72 yazar
        return tahmin, tahmin * y / x
    return x, y


def _sadelestir(im):
    if im.mode in ("1", "L", "RGB"):
        return im.copy()
    if im.mode.startswith("I") or im.mode == "F":
        f = im.convert("F")
        kat = 255.0 / (f.getextrema()[1] or 1.0)
        return f.point(lambda v: v * kat + 0).convert("L")
    if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
        saydam = im.convert("RGBA")
        zemin = Image.new("RGBA", im.size, "white")         # saydam yerler siyah çıkmasın
        rgb = Image.alpha_composite(zemin, saydam).convert("RGB")
    else:
        rgb = im.convert("RGB")
    return rgb.convert("L") if gri_mi(rgb) else rgb


def gri_mi(img) -> bool:
    kucuk = img.copy()
    kucuk.thumbnail((300, 300))
    k, y, m = kucuk.convert("RGB").split()
    return max(ImageChops.difference(a, b).getextrema()[1] for a, b in ((k, y), (y, m))) < 13


# ------------------------------------------------------------------ dönüşüm

_CEVIR = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}


def dondur(img, derece):
    """Saat yönünde"""
    derece %= 360
    return img.transpose(_CEVIR[derece]) if derece else img


@dataclass(frozen=True)
class Iyilestirme:
    """-100..100 arası değerler. esik: 0 kapalı, -1 kendiliğinden, 1..254 elle."""
    parlaklik: int = 0
    karsitlik: int = 0
    koyulastir: int = 0
    esik: int = 0
    benek: bool = False


YOK = Iyilestirme()


def iyilestir(img, a: Iyilestirme):
    if a == YOK:
        return img
    if img.mode == "1":
        img = img.convert("L")
    if a.benek:
        img = img.filter(ImageFilter.MedianFilter(3))
    if a.parlaklik or a.karsitlik or a.koyulastir:
        def deger(i):
            v = (i / 255) ** (2 ** (a.koyulastir / 50))
            c = a.karsitlik / 100
            v = (v - 0.5) * (1 + 3 * c if c > 0 else 1 + c) + 0.5 + a.parlaklik / 200
            return max(0, min(255, round(v * 255)))
        img = img.point([deger(i) for i in range(256)] * len(img.getbands()))
    if a.esik:
        img = siyah_beyaz(img, a.esik if a.esik > 0 else None)
    return img


def _otsu(gri):
    """Yazı ile kâğıdı en iyi ayıran eşik"""
    h = gri.histogram()
    toplam, hepsi = sum(h), sum(i * n for i, n in enumerate(h))
    en_iyi, esik, w0, m0 = -1.0, 128, 0, 0
    for i, n in enumerate(h):
        w0 += n
        m0 += i * n
        if 0 < w0 < toplam:
            fark = (hepsi * w0 / toplam - m0) ** 2 / (w0 * (toplam - w0))
            if fark > en_iyi:
                en_iyi, esik = fark, i
    return esik


def siyah_beyaz(img, esik=None):
    if img.mode == "1":
        return img
    gri = img.convert("L")
    t = _otsu(gri) if esik is None else esik
    return gri.point([255 if i > t else 0 for i in range(256)]).convert("1", dither=Image.Dither.NONE)


def murekkep_orani(img) -> float:
    """Kenarlar dışındaki koyu nokta oranı. Eşik kâğıdın rengine göre; soluk kopyalar boş sanılmaz."""
    gri = img.convert("L")
    gri.thumbnail((500, 500), Image.Resampling.BOX)
    x, y = int(gri.width * 0.06), int(gri.height * 0.06)
    h = gri.crop((x, y, gri.width - x, gri.height - y)).histogram()
    toplam = sum(h)
    if not toplam:
        return 0.0
    birikim = kagit = 0
    for kagit, n in enumerate(h):
        birikim += n
        if birikim >= toplam * 0.9:
            break
    return sum(h[:max(0, kagit - 40)]) / toplam


BOS_SAYFA_ORANI = 0.003


def kucuk_resim(yol, kare, en, boy):
    if uzanti(yol) in PDF_UZANTILARI:
        img, _ = sayfa_yukle(yol, kare, 40)
    else:
        img, _ = sayfa_yukle(yol, kare)
    if img.mode == "1":
        img = img.convert("L")
    img.thumbnail((en, boy), Image.Resampling.LANCZOS, reducing_gap=3.0)
    return img
