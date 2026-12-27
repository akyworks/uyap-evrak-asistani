"""Sayfaya konan işaretler: fosforlu kalem, not ve karartma. Kaydedilene kadar sayfanın üzerinde durur, geri alınabilir.

Kutular, sayfanın döndürülmemiş görüntüsüne orandır (0..1); çözünürlükten ve sonradan döndürmeden etkilenmez."""
import functools
from dataclasses import dataclass, replace

import pymupdf
from PIL import Image, ImageChops, ImageDraw, ImageFont

from .goruntu import dondur
from .ortak import FONT_YOLU, IslemHatasi, font

KARART, VURGU, NOT, YAZI = "karart", "vurgu", "not", "yazi"
SIRA = VURGU, NOT, YAZI, KARART          # alttan üste
RENKLER = {"Sarı": (255, 229, 60), "Yeşil": (150, 235, 130), "Mavi": (140, 210, 255), "Pembe": (255, 170, 205)}
NOT_ZEMIN, NOT_KENAR = (255, 247, 196), (214, 178, 60)
NOT_PUNTO, NOT_PAY, NOT_EN = 10.5, 6, 190        # punto
YAZI_PAY = 1
YAZI_RENKLERI = {"Siyah": (0, 0, 0), "Mavi": (20, 50, 160)}


@dataclass(frozen=True)
class Isaret:
    tur: str
    kutu: tuple
    metin: str = ""
    renk: tuple = RENKLER["Sarı"]
    aci: int = 0            # not yazılırken sayfanın yönü; yazı o yönde düz durur
    punto: float = NOT_PUNTO


def cevir(kutu, derece) -> tuple:
    """Oranlı kutuyu saat yönünde döndürür"""
    x0, y0, x1, y1 = kutu
    return {0: (x0, y0, x1, y1), 90: (1 - y1, x0, 1 - y0, x1), 180: (1 - x1, 1 - y1, 1 - x0, 1 - y0),
            270: (y0, 1 - x1, y1, 1 - x0)}[derece % 360]


def piksele(kutu, donus, boyut) -> tuple:
    """Oranlı kutunun, döndürülmüş sayfa görüntüsündeki yeri"""
    x0, y0, x1, y1 = cevir(kutu, donus)
    return x0 * boyut[0], y0 * boyut[1], x1 * boyut[0], y1 * boyut[1]


def orana(kutu, donus, boyut) -> tuple:
    x0, y0, x1, y1 = kutu
    return cevir((x0 / boyut[0], y0 / boyut[1], x1 / boyut[0], y1 / boyut[1]), -donus)


def kaydir(isaretler, donus, bant) -> tuple:
    """Sayfanın bant (üst, alt, kayma) bölümü aşağı kayınca oradaki işaretler de birlikte kayar"""
    ust, alt, kayma = bant
    yeni = []
    for i in isaretler:
        x0, y0, x1, y1 = cevir(i.kutu, donus)
        icinde = ust <= (y0 + y1) / 2 <= alt
        if i.tur == KARART and (y0 < ust < y1 - 0.002 or y0 + 0.002 < alt < y1):
            raise IslemHatasi("Bu değişiklik sayfayı aşağı kaydırıyor ve bir karartma kutusu bölünüyor. "
                              "Önce o karartmayı kaldırın, yazıyı değiştirdikten sonra yeniden çizin.")
        yeni.append(replace(i, kutu=cevir((x0, y0 + kayma, x1, y1 + kayma), -donus)) if icinde else i)
    return tuple(yeni)


def karartmalar(isaretler) -> list:
    return [i.kutu for i in isaretler if i.tur == KARART]


# ------------------------------------------------------------------ not

@functools.lru_cache(maxsize=1)
def _not_font():
    return font("not_tr")


def not_satirlari(metin, en, punto=NOT_PUNTO, pay=NOT_PAY) -> list:
    """Yazıyı verilen genişliğe (punto) göre satırlara böler."""
    f, satirlar = _not_font()[0], []

    def sigar(m):
        return f.text_length(m, punto) <= en - 2 * pay
    for paragraf in metin.strip().splitlines():
        satir = ""
        for s in paragraf.split():
            if satir and not sigar(f"{satir} {s}"):
                satirlar.append(satir)
                satir = ""
            while not sigar(s) and len(s) > 1:
                n = next(i for i in range(len(s) - 1, 0, -1) if i == 1 or sigar(s[:i]))
                satirlar.append(s[:n])
                s = s[n:]
            satir = f"{satir} {s}".strip()
        satirlar.append(satir)
    return satirlar


def not_kutusu(metin, x, y, sayfa_en, sayfa_boy, en=NOT_EN) -> tuple:
    """Notun sığdığı kutu; sayfadan taşmaz. Bütün ölçüler punto."""
    en = min(max(en, 70), sayfa_en - 8)
    boy = min(len(not_satirlari(metin, en)) * NOT_PUNTO * 1.25 + 2 * NOT_PAY, sayfa_boy - 8)
    x, y = max(4, min(x, sayfa_en - en - 4)), max(4, min(y, sayfa_boy - boy - 4))
    return x, y, x + en, y + boy


def yazi_kutusu(metin, x, y, sayfa_en, sayfa_boy, punto) -> tuple:
    """Zeminsiz yazının kutusu. İlk satırın ortası y'ye gelir; sağa sığmayan yazı alt satıra geçer."""
    en = max(_not_font()[0].text_length(s, punto) for s in metin.strip().splitlines()) + 2 * YAZI_PAY + 1
    x = max(4, min(x, sayfa_en - 44))
    en = min(en, sayfa_en - x - 4)
    boy = min(len(not_satirlari(metin, en, punto, YAZI_PAY)) * punto * 1.25 + 2 * YAZI_PAY, sayfa_boy - 8)
    y = max(4, min(y - punto * 0.625 - YAZI_PAY, sayfa_boy - boy - 4))
    return x, y, x + en, y + boy


def _satirlari_ciz(c, metin, en, kat, punto, pay, renk):
    f = ImageFont.truetype(FONT_YOLU, max(4, round(punto * kat))) if FONT_YOLU else ImageFont.load_default()
    for i, s in enumerate(not_satirlari(metin, en / kat, punto, pay)):
        c.text((pay * kat, (pay + (i + 0.85) * punto * 1.25) * kat), s, fill=renk, font=f, anchor="ls")


def yazi_maskesi(i, en, boy, dpi):
    """Zeminsiz yazı: mürekkebin düştüğü yerler beyaz. en, boy: piksel"""
    img = Image.new("L", (max(4, round(en)), max(4, round(boy))), 0)
    _satirlari_ciz(ImageDraw.Draw(img), i.metin, en, dpi / 72, i.punto, YAZI_PAY, 255)
    return img


def not_resmi(metin, en, boy, dpi):
    """en, boy: piksel"""
    kat = dpi / 72
    img = Image.new("RGB", (max(4, round(en)), max(4, round(boy))), NOT_ZEMIN)
    c = ImageDraw.Draw(img)
    c.rectangle((0, 0, img.width - 1, img.height - 1), outline=NOT_KENAR, width=max(1, round(0.8 * kat)))
    _satirlari_ciz(c, metin, en, kat, NOT_PUNTO, NOT_PAY, (30, 30, 30))
    return img


# ------------------------------------------------------------------ görüntüye ve PDF'e basma

def resme_bas(img, isaretler, donus, dpi):
    """Döndürülmüş sayfa görüntüsüne işaretleri kalıcı olarak basar; özgün görüntü değişmez."""
    if not isaretler:
        return img
    renkli = any(i.tur in (VURGU, NOT) or i.tur == YAZI and any(i.renk) for i in isaretler)
    img = img.convert("RGB") if renkli and img.mode != "RGB" else img.copy()
    for i in sorted(isaretler, key=lambda i: SIRA.index(i.tur)):
        x0, y0, x1, y1 = piksele(i.kutu, donus, img.size)
        k = max(0, int(x0)), max(0, int(y0)), min(img.width, int(x1 + 1)), min(img.height, int(y1 + 1))
        if k[0] >= k[2] or k[1] >= k[3]:
            continue
        if i.tur == KARART:
            img.paste(0 if img.mode != "RGB" else (0, 0, 0), k)
        elif i.tur == VURGU:
            img.paste(ImageChops.multiply(img.crop(k), Image.new("RGB", (k[2] - k[0], k[3] - k[1]), i.renk)), k)
        else:
            fark = (donus - i.aci) % 360
            en, boy = (y1 - y0, x1 - x0) if fark in (90, 270) else (x1 - x0, y1 - y0)
            yer = round(x0), round(y0)
            if i.tur == NOT:
                img.paste(dondur(not_resmi(i.metin, en, boy, dpi), fark), yer)
            else:
                maske = dondur(yazi_maskesi(i, en, boy, dpi), fark)
                if img.mode == "1":
                    maske = maske.point(lambda v: 255 if v > 110 else 0)
                img.paste(i.renk if img.mode == "RGB" else 0, (*yer, yer[0] + maske.width, yer[1] + maske.height), maske)
    return img


def pdf_kutusu(sayfa, kutu) -> pymupdf.Rect:
    """Oranlı kutunun PDF sayfasındaki ham (döndürülmemiş) yeri. sayfa.rotation kaynaktaki gibi olmalı."""
    r = sayfa.rect
    return (pymupdf.Rect(kutu[0] * r.width, kutu[1] * r.height, kutu[2] * r.width, kutu[3] * r.height)
            * sayfa.derotation_matrix).normalize()


def pdfe_bas(sayfa, isaretler) -> None:
    """Fosforlu kalem PDF işareti, not ve yazı ise sayfanın kendi yazısı olur. sayfa.rotation kaynaktaki gibi olmalı."""
    ozgun = sayfa.rotation
    kutular = [pdf_kutusu(sayfa, i.kutu) for i in isaretler]
    param = _not_font()[1]
    for i, r in sorted(zip(isaretler, kutular), key=lambda c: SIRA.index(c[0].tur)):
        if i.tur == VURGU:
            sayfa.set_rotation(0)
            a = sayfa.add_highlight_annot(r)
            a.set_colors(stroke=[c / 255 for c in i.renk])
            a.update()
        elif i.tur in (NOT, YAZI):
            punto, pay = (NOT_PUNTO, NOT_PAY) if i.tur == NOT else (i.punto, YAZI_PAY)
            sayfa.set_rotation((ozgun + i.aci) % 360)
            g = (r * sayfa.rotation_matrix).normalize()          # notun düz durduğu görünüm
            if i.tur == NOT:
                sayfa.draw_rect(r, color=[c / 255 for c in NOT_KENAR], fill=[c / 255 for c in NOT_ZEMIN], width=0.8)
            for n, s in enumerate(not_satirlari(i.metin, g.width, punto, pay)):
                yer = pymupdf.Point(g.x0 + pay, g.y0 + pay + (n + 0.85) * punto * 1.25)
                renk = (0.12, 0.12, 0.12) if i.tur == NOT else [c / 255 for c in i.renk]
                sayfa.insert_text(yer * sayfa.derotation_matrix, s, fontsize=punto, color=renk,
                                  rotate=sayfa.rotation, **param)
    sayfa.set_rotation(ozgun)
