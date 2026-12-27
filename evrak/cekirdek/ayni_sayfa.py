"""Belgede iki kez bulunan sayfaları arar: aynı dosyadan iki kez eklenmiş ya da ikinci kez taranmış sayfa."""
import hashlib
import re
from collections import Counter
from difflib import SequenceMatcher

import pymupdf
from PIL import Image, ImageChops, ImageFilter, ImageOps

from . import goruntu, yazi_tanima
from .ortak import PDF_UZANTILARI, ilerleme_yok, pdf_ac, uzanti

_EN, _BOY = 40, 56              # kaba karşılaştırma
_KAT = 4                        # ince karşılaştırma bu kadar kat büyük
ADAY, AYNI = 0.7, 0.985        # ince benzerlik: bakmaya değer / nokta nokta aynı


def _toplam(img) -> int:
    return sum(i * n for i, n in enumerate(img.histogram()))


def _iz(img):
    """(kaba, ince) mürekkep haritası: kâğıt 0, koyu yazı büyük. Kâğıdın rengi ve taramanın koyuluğu etkilemez."""
    gri = img.convert("L")
    if gri.width > gri.height:
        gri = gri.rotate(90, expand=True)
    gri = gri.resize((_EN * _KAT, _BOY * _KAT), Image.Resampling.BOX)
    h, birikim, kagit = gri.histogram(), 0, 255
    for kagit, n in enumerate(h):
        birikim += n
        if birikim >= gri.width * gri.height * 0.7:
            break
    ters = gri.point([max(0, kagit - 14 - i) for i in range(256)])
    # Tarayıcı kenarındaki gölge yazı sanılmasın
    ic = Image.new("L", ters.size, 0)
    pay = _KAT
    kutu = (pay, pay, ters.width - pay, ters.height - pay)
    ic.paste(ters.crop(kutu), kutu)
    ortalama = _toplam(ic) / (ic.width * ic.height)
    if ortalama < 0.25:
        return None             # boş sayfa; bunun ayrı aracı var
    ic = ic.point([min(255, round(i * 14 / ortalama)) for i in range(256)]).filter(ImageFilter.GaussianBlur(1.3))
    return ic.resize((_EN, _BOY), Image.Resampling.BOX), ic


def _benzerlik(a, b, adimlar):
    """En iyi oturduğu kaymadaki benzerlik (0..1) ve o kayma"""
    toplam = _toplam(a) + _toplam(b) or 1
    en_iyi = 0.0, (0, 0)
    for x, y in adimlar:
        k = ImageChops.offset(b, x, y) if x or y else b
        en_iyi = max(en_iyi, (1 - _toplam(ImageChops.difference(a, k)) / toplam, (x, y)))
    return en_iyi


_KABA = [(x, y) for y in (0, -1, 1, -2, 2) for x in (0, -1, 1, -2, 2)]


def goruntu_benzerligi(a, b) -> float:
    kaba, (x, y) = _benzerlik(a[0], b[0], _KABA)
    if kaba < 0.6:
        return 0.0
    return _benzerlik(a[1], b[1], [(x * _KAT + i, y * _KAT + j) for i in (-2, 0, 2) for j in (-2, 0, 2)])[0]


def _tarama_mi(s) -> bool:
    """Sayfayı bir resim mi kaplıyor? Altında yazı katmanı olsa da harfleri tanımayla okunmuştur."""
    if uzanti(s.kaynak) not in PDF_UZANTILARI:
        return True
    with goruntu._kilit, pdf_ac(s.kaynak) as doc:
        sayfa = doc[s.kare]
        alan = abs(sayfa.rect.width * sayfa.rect.height) or 1.0
        return any(pymupdf.Rect(r["bbox"]).get_area() > alan * 0.5 for r in sayfa.get_image_info())


def _kelimeler(kelimeler) -> list:
    return [m for m in (yazi_tanima.sade(k.metin) for k in kelimeler) if m]


def yazi_benzerligi(a, b) -> tuple:
    """(yazının, içindeki sayıların) benzerliği. Aynı formun başka tarihli örneği sayılardan anlaşılır."""
    yazi = SequenceMatcher(None, a, b, autojunk=False).ratio()
    x, y = (Counter(k for k in t if re.search(r"\d", k)) for t in (a, b))
    adet = sum(x.values()) + sum(y.values())
    return yazi, 2 * sum((x & y).values()) / adet if adet else 1.0


def bul(sayfalar, ilerleme=ilerleme_yok) -> list:
    """[(sonraki sayfanın sırası, ilk sayfanın sırası, kesin mi)]. Kesin olmayanlara kullanıcı bakıp karar verir."""
    izler, yazilar, yazili, n = [], {}, [], len(sayfalar)
    asillar, azlar = {}, {}
    sonuc = []

    def yazi(i):
        if i not in yazilar:
            s = sayfalar[i]
            if yazi_tanima.yazisi_var(s.kaynak, s.kare):
                yazilar[i] = not _tarama_mi(s), _kelimeler(yazi_tanima.pdf_kelimeleri(s.kaynak, s.kare, 72))
            elif yazi_tanima.tanima_var():
                img, dpi = goruntu.sayfa_yukle(s.kaynak, s.kare)
                yazilar[i] = False, _kelimeler(yazi_tanima.tani(goruntu.dondur(img, s.donus), dpi))
            else:
                yazilar[i] = False, None
        return yazilar[i]

    for i, s in enumerate(sayfalar):
        ilerleme(i, n)
        asil = s.kaynak, s.kare
        yazili.append(yazi_tanima.yazisi_var(*asil) and yazi(i)[0])
        if asil in asillar:         # aynı dosyanın aynı sayfası iki kez eklenmiş
            izler.append(None)
            sonuc.append((i, asillar[asil], True))
            continue
        asillar[asil] = i
        img = goruntu.dondur(goruntu.sayfa_yukle(s.kaynak, s.kare)[0], s.donus)
        if img.mode == "1":
            img = img.convert("L")
        izler.append(_iz(ImageOps.grayscale(img)))
        if izler[i] is None:
            # Birkaç kelimelik sayfa: izi karşılaştırmaya yetmez, yazısı ve görüntüsü tıpatıp aynı olmalı
            if yazili[i] and yazi(i)[1]:
                ozet = tuple(yazi(i)[1]), img.size, hashlib.sha256(img.tobytes()).digest()
                if ozet in azlar:
                    sonuc.append((i, azlar[ozet], True))
                else:
                    azlar[ozet] = i
            continue
        for j in range(i):
            if izler[j] is None:
                continue
            if yazili[i] and yazili[j]:         # ikisi de bilgisayarda yazılmış: harfi harfine aynı olmalı
                (_, a), (_, b) = yazi(j), yazi(i)
                if a != b:
                    continue
            g = goruntu_benzerligi(izler[j], izler[i])
            if g < ADAY:
                continue
            (_, a), (_, b) = yazi(j), yazi(i)
            if a is None or b is None or min(len(a), len(b)) < 8:       # yazısı okunamayan sayfa: yalnızca görüntü
                if g >= 0.9:                # birkaç satırlık sayfada tek fark tarih olabilir: yazı da aynıysa kesindir
                    sonuc.append((i, j, g >= AYNI and bool(a) and a == b))
                    izler[i] = None
                    break
                continue
            if yazili[i] and yazili[j]:
                uyar, kesin = g >= 0.8, g >= AYNI
            else:
                if 2 * sum((Counter(a) & Counter(b)).values()) < 0.8 * (len(a) + len(b)):
                    continue
                y, sayi = yazi_benzerligi(a, b)
                uyar, kesin = y >= 0.8 and sayi >= 0.7, False
            if uyar:
                sonuc.append((i, j, kesin))
                izler[i] = None
                break
    ilerleme(n, n)
    return sonuc
