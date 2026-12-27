"""Evraklarda geçen tarihleri ve para tutarlarını yerleriyle listeler. Yalnızca yazılanı bulur; hesap ya da yorum yapmaz."""
import datetime
import os
import re
from dataclasses import dataclass

from . import goruntu, yazi_tanima
from .belge import Belge
from .metin import belge_metni_cikar
from .ortak import IslemHatasi, ilerleme_yok, uzanti

TARIH, TUTAR = "tarih", "tutar"
_AYLAR = ("ocak", "subat", "mart", "nisan", "mayis", "haziran", "temmuz", "agustos", "eylul", "ekim", "kasim", "aralik")
_KUCUK = str.maketrans({"I": "i", "İ": "i", "ı": "i", "Ş": "s", "ş": "s", "Ğ": "g", "ğ": "g", "Ç": "c", "ç": "c",
                        "Ö": "o", "ö": "o", "Ü": "u", "ü": "u", "\xa0": " "})
_RAKAMLI = re.compile(r"(?<![\d.,/-])(\d{1,2})\s?([./-])\s?(\d{1,2})\s?\2\s?((?:19|20)\d\d)(?!\d)")
_YAZILI = re.compile(rf"(?<!\d)(\d{{1,2}})\.?\s+({'|'.join(_AYLAR)})[\s,.]+((?:19|20)\d\d)(?!\d)")
_SAYI = r"(?:\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:[.,]\d{1,2})?)"
_BIRIM = r"(?:₺|€|\$|(?:tl|try|usd|eur)(?![a-z0-9])|(?:(?:turk\s)?lira|(?:abd\s|amerikan\s)?dolar|euro|avro)[a-z]{0,7})"
_SONRA = re.compile(rf"(?<![\d.,/])({_SAYI})(?:\s?[.,]?-)?\s?({_BIRIM})")
_ONCE = re.compile(rf"(₺|€|\$|\b(?:tl|usd|eur)\s)\s?({_SAYI})(?![\d/])")
_PARA = {"₺": "TL", "tl": "TL", "tr": "TL", "tu": "TL", "li": "TL", "€": "EUR", "eu": "EUR", "av": "EUR", "$": "USD",
         "us": "USD", "ab": "USD", "am": "USD", "do": "USD"}


@dataclass(frozen=True)
class Bulgu:
    tur: str
    deger: object       # datetime.date ya da (para birimi, kuruş)
    metin: str          # evrakta yazdığı gibi
    baglam: str         # geçtiği yer
    yol: str
    sayfa: int          # 1'den başlar; Word belgesinde 0


def _kurus(sayi) -> int:
    son = re.search(r"[.,](\d{1,2})$", sayi)
    tam = re.sub(r"\D", "", sayi[:son.start()] if son else sayi)
    return int(tam) * 100 + (int(son[1].ljust(2, "0")) if son else 0)


def metinde_bul(metin) -> list:
    """[(tür, değer, başlangıç, bitiş)], metindeki sırayla"""
    duz = metin.translate(_KUCUK)
    duz = "".join(c.lower() if len(c.lower()) == 1 else c for c in duz)      # yerler kaymasın
    sonuc = []
    for m in (*_RAKAMLI.finditer(duz), *_YAZILI.finditer(duz)):
        ay = _AYLAR.index(m[2]) + 1 if m.re is _YAZILI else int(m[3])
        try:
            sonuc.append((TARIH, datetime.date(int(m[m.lastindex]), ay, int(m[1])), *m.span()))
        except ValueError:
            pass            # 45.13.2024 gibi
    dolu = [s[2:] for s in sonuc]
    for desen, sayi, birim in ((_SONRA, 1, 2), (_ONCE, 2, 1)):
        for m in desen.finditer(duz):
            a, b = m.span()
            if not any(a < y and b > x for x, y in dolu):
                dolu.append((a, b))
                b = a + len(metin[a:b].rstrip())
                sonuc.append((TUTAR, (_PARA[m[birim].strip()[:2]], _kurus(m[sayi])), a, b))
    return sorted(sonuc, key=lambda s: s[2])


def _baglam(metin, a, b, once=22, sonra=60) -> str:
    """Öncesi kısa tutulur: dar sütunda bulunanın kendisi de görünsün"""
    bas, son = max(0, a - once), min(len(metin), b + sonra)
    if bas:
        bas = metin.find(" ", bas, a) + 1 or bas
    if son < len(metin):
        son = metin.rfind(" ", b, son) if metin.rfind(" ", b, son) > b else son
    return ("… " if bas else "") + " ".join(metin[bas:son].split()) + (" …" if son < len(metin) else "")


def tara(yollar, ilerleme=ilerleme_yok) -> dict:
    """{'bulgular': [Bulgu], 'taninan': yazı tanımayla okunan sayfa sayısı, 'okunamayan': [(evrak adı, sayfa no ya da 0)]}"""
    bulgular, taninan, okunamayan, isler, acik = [], 0, [], [], []
    for yol in yollar:
        ilerleme(0, max(1, len(yollar)))
        if uzanti(yol) == ".docx":
            isler.append((yol, None))
            continue
        belge = Belge()
        try:
            belge.ekle(yol)
        except IslemHatasi:
            okunamayan.append((os.path.basename(yol), 0))
            continue
        acik.append(belge)
        isler += [(yol, s) for s in belge.sayfalar]
    for n, (yol, s) in enumerate(isler):
        ilerleme(n, len(isler))
        try:
            if s is None:
                metin = belge_metni_cikar(yol)
            elif yazi_tanima.yazisi_var(s.kaynak, s.kare):
                metin = _sayfa_metni(yazi_tanima.pdf_kelimeleri(s.kaynak, s.kare, 72))
            else:
                kelimeler = yazi_tanima.tani(*goruntu.sayfa_yukle(s.kaynak, s.kare)) if yazi_tanima.tanima_var() else None
                if kelimeler is None:
                    okunamayan.append((os.path.basename(yol), s.asil_no))
                    continue
                taninan += bool(kelimeler)
                metin = _sayfa_metni(kelimeler)
        except IslemHatasi:
            okunamayan.append((os.path.basename(yol), s.asil_no if s else 0))
            continue
        metin = " ".join(metin.split())
        bulgular += [Bulgu(tur, deger, metin[a:b], _baglam(metin, a, b), yol, s.asil_no if s else 0)
                     for tur, deger, a, b in metinde_bul(metin)]
    return {"bulgular": bulgular, "taninan": taninan, "okunamayan": okunamayan}


def _sayfa_metni(kelimeler):
    return yazi_tanima.kutudaki_metin(kelimeler, (float("-inf"),) * 2 + (float("inf"),) * 2)
