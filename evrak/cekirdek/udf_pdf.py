"""UDF belgesini sayfalara yerleştirip PDF'e çevirir. UYAP Editör ya da Word gerekmez.
Satır ve sayfa sonları UYAP Editör'dekinden biraz farklı olabilir; yazının tamamı aktarılır."""
import base64
import binascii
import functools
import io
import os
import re

import pymupdf
from PIL import Image

from .metin import udf_xml
from .ortak import IslemHatasi, _font_bul, harfleri_duzelt, hedefi_denetle, pdf_kaydet
from .udf import _XML_GECERSIZ

A4 = (595.0, 842.0)
KENAR = 42.5
SEKME = 72.0            # UYAP Doküman Editörü 5.4.17’de ölçüldü
HUCRE_BOSLUGU = 3.0
MADDE_PAYI = 18.0
SOLA, ORTAYA, SAGA, IKI_YANA = range(4)

# Aile: (Windows adları, macOS adı, yedek); sıra düz, kalın, eğik, kalın eğik
_AILELER = {
    "times": (("times", "timesbd", "timesi", "timesbi"), "Times New Roman", ("tiro", "tibo", "tiit", "tibi")),
    "arial": (("arial", "arialbd", "ariali", "arialbi"), "Arial", ("helv", "hebo", "heit", "hebi")),
    "courier": (("cour", "courbd", "couri", "courbi"), "Courier New", ("cour", "cobo", "coit", "cobi")),
    "verdana": (("verdana", "verdanab", "verdanai", "verdanaz"), "Verdana", ("helv", "hebo", "heit", "hebi")),
    "tahoma": (("tahoma", "tahomabd", "tahoma", "tahomabd"), "Tahoma", ("helv", "hebo", "heit", "hebi")),
    "calibri": (("calibri", "calibrib", "calibrii", "calibriz"), "Arial", ("helv", "hebo", "heit", "hebi")),
}


@functools.lru_cache(maxsize=None)
def _font(aile, kalin, egik):
    ad = (aile or "").lower()
    anahtar = next((a for a in _AILELER if a in ad), "")
    if not anahtar:
        anahtar = "arial" if re.search("sans|dialog|helvet|segoe", ad) else "times"
    win, mac, yedek = _AILELER[anahtar]
    i = int(kalin) + 2 * int(egik)
    ek = ("", " Bold", " Italic", " Bold Italic")[i]
    yol = _font_bul(win[i] + ".ttf", f"/System/Library/Fonts/Supplemental/{mac}{ek}.ttf", f"/Library/Fonts/{mac}{ek}.ttf")
    if yol:
        return pymupdf.Font(fontfile=yol)
    return pymupdf.Font(yedek[i])


@functools.lru_cache(maxsize=20000)
def _en(aile, kalin, egik, punto, metin):
    return _font(aile, kalin, egik).text_length(metin, punto)


def _sayi(e, ad, varsayilan=0.0):
    try:
        s = float(e.get(ad))
    except (TypeError, ValueError):
        return varsayilan
    return s if abs(s) < 5000 else varsayilan


def _renk(deger):
    """UDF rengi işaretli tamsayıdır (ARGB). Yoksa ya da saydamsa None."""
    try:
        r = int(deger) & 0xFFFFFFFF
    except (TypeError, ValueError):
        return None
    return tuple(((r >> k) & 255) / 255 for k in (16, 8, 0)) if r >> 24 else None


def madde(e, sayaclar) -> str:
    """Otomatik madde numarası ya da imi; UDF bunları yazıda değil paragrafın özelliklerinde tutar"""
    if e.get("Bulleted") == "true":
        tur = e.get("BulletType") or ""
        return next((s for a, s in (("RECT", "▪"), ("ARROW", "►"), ("DIAMOND", "♦"), ("TICK", "√")) if a in tur), "•")
    if e.get("Numbered") != "true":
        return ""
    kimlik, duzey, tur = e.get("ListId"), int(_sayi(e, "ListLevel")), (e.get("NumberType") or "").upper()
    n = sayaclar[kimlik, duzey] = sayaclar.get((kimlik, duzey), 0) + 1
    for k in [k for k in sayaclar if k[0] == kimlik and k[1] > duzey]:
        del sayaclar[k]
    if "ROMAN" in tur:
        m, kalan = "", n
        for deger, harf in zip((1000, 900, 500, 400, 100, 90, 50, 40, 10, 9, 5, 4, 1),
                               "M CM D CD C XC L XL X IX V IV I".split()):
            m, kalan = m + harf * (kalan // deger), kalan % deger
    elif "CHAR" in tur or "LETTER" in tur:
        harfler = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        m = harfler[(n - 1) % 26] * ((n - 1) // 26 + 1)
    else:
        m = str(n)
    m = m.lower() if "SMALL" in tur else m
    return m + (")" if "PARANT" in tur or "PAREN" in tur else "-" if "TRE" in tur or "DASH" in tur else ".")


class _Stil:
    __slots__ = "aile", "kalin", "egik", "alti", "ustu", "punto", "renk", "zemin", "kayma"

    def __init__(self, zincir):
        def al(ad):
            return next((e[ad] for e in zincir if e.get(ad) not in (None, "")), None)

        def acik(ad):
            return al(ad) == "true"
        self.aile = al("family") or "Times New Roman"
        self.kalin, self.egik, self.alti, self.ustu = map(acik, ("bold", "italic", "underline", "strikethrough"))
        try:
            self.punto = min(200.0, max(1.0, float(al("size"))))
        except (TypeError, ValueError):
            self.punto = 12.0
        self.renk = _renk(zincir[0].get("foreground")) or (0, 0, 0)
        self.zemin = _renk(zincir[0].get("background"))
        self.kayma = 0.0
        if acik("superscript") or acik("subscript"):
            self.kayma = self.punto * (0.33 if acik("superscript") else -0.14)
            self.punto *= 0.65

    @property
    def font(self):
        return _font(self.aile, self.kalin, self.egik)

    def en(self, metin):
        return _en(self.aile, self.kalin, self.egik, self.punto, metin)

    def yaz(self, sayfa, x, y, metin, en):
        y -= self.kayma
        if self.zemin and self.zemin != (1, 1, 1):
            sayfa.draw_rect((x, y - self.font.ascender * self.punto, x + en, y - self.font.descender * self.punto),
                            color=None, fill=self.zemin)
        if metin.strip():
            t = pymupdf.TextWriter(sayfa.rect, color=self.renk)
            t.append((x, y), metin, font=self.font, fontsize=self.punto)
            t.write_text(sayfa)
        for var, oran in ((self.alti, 0.11), (self.ustu, -0.28)):
            if var:
                sayfa.draw_line((x, y + oran * self.punto), (x + en, y + oran * self.punto), color=self.renk,
                                width=max(0.4, self.punto / 20))


# ------------------------------------------------------------------ yerleşen parçalar
# Her parçanın boyu ve ciz(sayfa, x, y) işlevi vardır. bol(yer) sığan ve kalan kısmı döndürür.

class _Bosluk:
    def __init__(self, boy):
        self.boy = boy

    def ciz(self, sayfa, x, y):
        pass


class _SayfaSonu(_Bosluk):
    pass


class _Satir:
    def __init__(self, parcalar, cikis, inis, ek):
        self.parcalar, self.cikis, self.boy = parcalar, cikis, (cikis + inis) * (1 + ek)

    def ciz(self, sayfa, x, y):
        for px, en, tur, *veri in self.parcalar:
            if tur == "resim":
                sayfa.insert_image((x + px, y + self.cikis - veri[1], x + px + en, y + self.cikis), stream=veri[0],
                                   keep_proportion=False)
            else:
                veri[0].yaz(sayfa, x + px, y + self.cikis, veri[1], en)


class _TabloSatirlari:
    """rowSpan ile birbirine bağlı satırlar. hucreler: [satır, satır sayısı, x, en, parçalar, zemin, hiza]"""

    def __init__(self, hucreler, boylar, cizgi):
        self.hucreler, self.boylar, self.cizgi = hucreler, boylar, cizgi

    @property
    def boy(self):
        return sum(self.boylar)

    def ciz(self, sayfa, x, y):
        for i, n, hx, en, icerik, zemin, hiza in self.hucreler:
            ust = y + sum(self.boylar[:i])
            boy = sum(self.boylar[i:i + n])
            if zemin or self.cizgi:
                sayfa.draw_rect((x + hx, ust, x + hx + en, ust + boy), color=(0, 0, 0) if self.cizgi else None,
                                fill=zemin, width=0.5)
            bos = max(0, boy - 2 * HUCRE_BOSLUGU - sum(p.boy for p in icerik))
            iy = ust + HUCRE_BOSLUGU + bos * hiza
            for p in icerik:
                p.ciz(sayfa, x + hx + HUCRE_BOSLUGU, iy)
                iy += p.boy

    def bol(self, yer):
        """Sayfaya sığmayan tek satırı hücre içlerinden böler."""
        if len(self.boylar) > 1:
            # Bağlı satırlar sayfadan uzunsa bağ çözülür; içerik ilk satırında kalır
            satirlar = []
            for i in range(len(self.boylar)):
                h = [[0, 1, *c[2:]] for c in self.hucreler if c[0] == i]
                dolu = max([sum(p.boy for p in c[4]) + 2 * HUCRE_BOSLUGU for c in h], default=0)
                satirlar.append(_TabloSatirlari(h, [max(dolu, 1)], self.cizgi))
            return satirlar[0], satirlar[1:]
        ustler, altlar = [], []
        for i, n, hx, en, icerik, zemin, hiza in self.hucreler:
            sigan, kalan = _ayir(icerik, yer - 2 * HUCRE_BOSLUGU)
            ustler.append([0, 1, hx, en, sigan, zemin, 0])
            altlar.append([0, 1, hx, en, kalan, zemin, 0])
        if not any(h[4] for h in ustler):
            return None, [self]

        def yap(hucreler):
            return _TabloSatirlari(hucreler, [max(sum(p.boy for p in h[4]) for h in hucreler) + 2 * HUCRE_BOSLUGU],
                                   self.cizgi)
        return yap(ustler), [yap(altlar)]


def _ayir(parcalar, yer):
    """Verilen boya sığanlar ve kalanlar"""
    sigan, kalan = [], list(parcalar)
    while kalan:
        p = kalan[0]
        if isinstance(p, _SayfaSonu):
            kalan.pop(0)
        elif p.boy <= yer + 0.01:
            sigan.append(kalan.pop(0))
            yer -= p.boy
        elif isinstance(p, _TabloSatirlari):
            ust, alt = p.bol(yer)
            if ust is None or ust.boy > yer + 0.01:
                break
            sigan.append(ust)
            kalan[:1] = alt
            break
        else:
            break
    return sigan, kalan


# ------------------------------------------------------------------ UDF okuma

class _Yerlestirici:
    def __init__(self, kok):
        self.kok = kok
        c = kok.find("content")
        self.metin = (c.text or "") if c is not None else ""
        self._utf16 = self.metin.encode("utf-16-le", "surrogatepass")     # UYAP konumları UTF-16 birimiyle sayar
        self.stiller = {s.get("name"): s.attrib for s in kok.iterfind("styles/style")}
        self.elemanlar = kok.find("elements")
        self.varsayilan = {}
        if self.elemanlar is not None:
            self.varsayilan = self.stiller.get(self.elemanlar.get("resolver")) or {}
        self.okunan, self.sayaclar = [], {}
        self.atlanan = 0
        bicim = kok.find("properties/pageFormat")
        bicim = bicim if bicim is not None else {}
        self.en, self.boy = A4 if bicim.get("paperOrientation") != "0" else A4[::-1]

        def kenar(ad, varsayilan=KENAR):
            s = _sayi(bicim, ad, varsayilan)
            return s if 0 <= s <= 250 else varsayilan
        self.sol, self.sag, self.ust, self.alt = map(kenar, ("leftMargin", "rightMargin", "topMargin", "bottomMargin"))
        self.ust_bilgi_yeri, self.alt_bilgi_yeri = kenar("headerFOffset", 20.0), kenar("footerFOffset", 20.0)
        self.sayfa_boyu = self.boy - self.ust - self.alt

    @property
    def govde_en(self):
        return self.en - self.sol - self.sag

    def _stil(self, *elemanlar):
        zincir = []
        for e in elemanlar:
            zincir += [e.attrib, self.stiller.get(e.get("resolver")) or {}]
        return _Stil([*zincir, self.varsayilan])

    def _parca(self, e):
        try:
            bas, uzunluk = int(e.get("startOffset")), int(e.get("length"))
        except (TypeError, ValueError):
            return ""
        return self._utf16[2 * bas:2 * (bas + uzunluk)].decode("utf-16-le", "replace") if bas >= 0 < uzunluk else ""

    def _resim(self, o, en):
        try:
            veri = base64.b64decode(o.get("imageData") or "")
            with Image.open(io.BytesIO(veri)) as im:
                im.load()
                gen, boy = _sayi(o, "width"), _sayi(o, "height")
                if gen <= 0 or boy <= 0:
                    gen, boy = im.width * 0.75, im.height * 0.75
                if im.format not in ("PNG", "JPEG") or im.mode not in ("1", "L", "RGB", "RGBA"):
                    tampon = io.BytesIO()
                    im.convert("RGBA").save(tampon, "PNG")
                    veri = tampon.getvalue()
        except (binascii.Error, ValueError, OSError, SyntaxError):
            self.atlanan += 1
            return None
        kat = min(1, en / gen, (self.sayfa_boyu - 2 * HUCRE_BOSLUGU - 24) / boy)
        return veri, gen * kat, boy * kat

    # -------------------------------------------------------------- paragraf
    def paragraf(self, e, en) -> list:
        """Paragrafın satırları; paragraf içindeki sayfa sonu da ayrı parçadır."""
        sol, sag = max(0, _sayi(e, "LeftIndent")), max(0, _sayi(e, "RightIndent"))
        ilk = _sayi(e, "FirstLineIndent")
        isaret = madde(e, self.sayaclar)
        if isaret and sol + ilk < MADDE_PAYI:
            sol = max(sol, MADDE_PAYI)
        if en - sol - sag < 40:
            sol = sag = ilk = 0
        ilk = max(ilk, -sol)
        if en - sol - sag - ilk < 40:           # bozuk ölçü ilk sözcüğü sayfanın dışına atmasın
            ilk = 0
        satirlar, stil = [], self._stil(e)
        kutu = _SatirYapici(self, en - sag, sol, ilk, e, satirlar)
        if isaret:
            m = next((o for o in e if o.tag != "image"), e)
            ms = self._stil(m, e)
            ms.alti = ms.ustu = False
            ms.zemin = None
            kutu.isaret(isaret, ms)
        for o in e:
            if o.tag == "page-break":
                kutu.bitir(True)
                satirlar.append(_SayfaSonu(0))
                satirlar += self.icerik(o, en)
                continue
            parca = self._parca(o)
            self.okunan.append(parca)
            stil = self._stil(o, e)
            if o.tag == "image":
                r = self._resim(o, en - sol - sag)
                if r:
                    kutu.resim(*r)
                    parca = ""
                else:
                    parca = parca.replace("\u00b8", "")
            elif not parca and len(o):
                satirlar += self.icerik(o, en)
            kutu.metin(_XML_GECERSIZ.sub("", parca.replace("\u200b", "").replace("\r", "")), stil)
        if kutu.acik() or not any(isinstance(s, _Satir) for s in satirlar):    # UDF'de paragraf zaten \n ile biter
            kutu.bitir(True, stil)
        ust, alt = (max(0, _sayi(e, a)) for a in ("SpaceAbove", "SpaceBelow"))
        return ([_Bosluk(ust)] if ust else []) + satirlar + ([_Bosluk(alt)] if alt else [])

    # -------------------------------------------------------------- tablo
    def tablo(self, e, en) -> list:
        satirlar = e.findall("row")
        yerlesim, dolu, sutun = [], set(), 0
        for i, satir in enumerate(satirlar):
            j = 0
            for h in satir.findall("cell"):
                while (i, j) in dolu:
                    j += 1
                gen, boy = (max(1, int(_sayi(h, a, 1))) for a in ("colSpan", "rowSpan"))
                boy = min(boy, len(satirlar) - i)
                dolu |= {(i + a, j + b) for a in range(boy) for b in range(gen)}
                yerlesim.append((h, i, j, boy, gen))
                j += gen
                sutun = max(sutun, j)
        if not yerlesim:
            return []
        oranlar = [float(s) for s in re.findall(r"\d+(?:\.\d+)?", e.get("columnSpans") or "")]
        if len(oranlar) != sutun or min(oranlar) <= 0:
            oranlar = [1.0] * sutun
        if en / sutun < 2 * HUCRE_BOSLUGU + 4:
            raise ValueError("çok dar tablo")
        en_az = min(24.0, en / sutun)
        enler = [max(en_az, o * en / sum(oranlar)) for o in oranlar]
        enler = [g * en / sum(enler) for g in enler]
        xler = [sum(enler[:i]) for i in range(sutun + 1)]
        boylar = [min(max(0, _sayi(s, "height")), 400) or 1.0 for s in satirlar]
        hucreler = []
        for h, i, j, boy, gen in yerlesim:
            hen = xler[j + gen] - xler[j]
            hiza = {"middle": 0.5, "center": 0.5, "1": 0.5, "bottom": 1, "2": 1}.get((h.get("vAlign") or "").lower(), 0)
            hucreler.append([i, boy, xler[j], hen, self.icerik(h, hen - 2 * HUCRE_BOSLUGU), _renk(h.get("bgColor")), hiza])
        for i, n, _, _, icerik, _, _ in sorted(hucreler, key=lambda h: h[1]):
            eksik = sum(p.boy for p in icerik) + 2 * HUCRE_BOSLUGU - sum(boylar[i:i + n])
            if eksik > 0:
                boylar[i + n - 1] += eksik
        cizgi = e.get("border") != "borderNone"
        gruplar, bas = [], 0
        while bas < len(satirlar):
            son = bas + 1
            while True:
                yeni = max([h[0] + h[1] for h in hucreler if bas <= h[0] < son], default=son)
                if yeni <= son:
                    break
                son = yeni
            gruplar.append(_TabloSatirlari([[h[0] - bas, *h[1:]] for h in hucreler if bas <= h[0] < son],
                                           boylar[bas:son], cizgi))
            bas = son
        return gruplar

    def icerik(self, e, en) -> list:
        parcalar = []
        for o in e:
            if o.tag == "paragraph":
                parcalar += self.paragraf(o, en)
            elif o.tag == "table":
                parcalar += self.tablo(o, en)
            elif o.tag == "page-break":
                parcalar.append(_SayfaSonu(0))
                parcalar += self.icerik(o, en)
            elif o.tag not in ("header", "footer"):
                parcalar += self.icerik(o, en)
        return parcalar

    def duz(self) -> list:
        """Biçim okunamazsa yalnızca yazı"""
        satirlar, stil = [], _Stil([{}])
        for s in _XML_GECERSIZ.sub("", (self.metin or "".join(self.kok.itertext())).replace("\u200b", "")).splitlines():
            k = _SatirYapici(self, self.govde_en, 0, 0, {}, satirlar)
            k.metin(s, stil)
            k.bitir(True, stil)
        return satirlar

    def tamam_mi(self):
        def say(m):
            return sum(not c.isspace() for c in m)
        return say("".join(self.okunan)) >= say(self.metin)


class _SatirYapici:
    """Sözcükleri satırlara dizer. Bir sözcüğün harfleri farklı biçimde olabilir."""

    def __init__(self, y, sag, sol, ilk, e, satirlar):
        self.y, self.sag, self.sol, self.satirlar = y, sag, sol, satirlar
        self.hiza = int(_sayi(e, "Alignment")) if e.get("Alignment") in ("0", "1", "2", "3") else SOLA
        self.ek = min(3.0, max(0.0, _sayi(e, "LineSpacing")))
        self.sekmeler = []
        for s in (e.get("TabSet") or "").split(","):
            m = re.match(r"\s*(-?\d+(?:\.\d+)?)(?::(\d))?", s)
            if m:
                self.sekmeler.append((float(m[1]), int(m[2] or 0)))
        self.sekmeler.sort()
        self.x = self.bas = sol + ilk
        self.satir, self.sozcuk = [], []
        self.bekleyen = None            # sağa, ortaya ya da virgüle yaslı sekme: (satırdaki sırası, durak, tür)

    def isaret(self, m, stil):
        en = stil.en(m)
        self.satir.append((self.x - min(MADDE_PAYI, self.x) if self.x == self.sol else self.x, en, "isaret", stil, m))
        if self.x < self.sol:
            self.x = self.bas = max(self.sol, self.x + en + 3)

    def resim(self, veri, en, boy):
        self._sozcuk_koy()
        if self.x + en > self.sag + 0.5 and self._dolu():
            self.bitir()
        self.satir.append((self.x, en, "resim", veri, boy))
        self.x += en

    def metin(self, metin, stil):
        for p in re.findall(r"[^\s]+|\t|\n|[^\S\t\n]+", metin):
            if p == "\n":
                self.bitir(True, stil)
            elif p == "\t":
                self._sozcuk_koy()
                self._sekme(stil)
            elif p.isspace() and "\u00a0" not in p:
                self._sozcuk_koy()
                p = " " * len(p)
                self.satir.append((self.x, stil.en(p), "bosluk", stil, p))
                self.x += stil.en(p)
            else:
                self.sozcuk.append((p, stil))

    def _sekme(self, stil):
        """UYAP Editör'deki gibi: yer sol girintiden sayılır; TabSet varsa ondan sonrası dar bir boşluktur;
        satıra sığmayan sekme alt satırda yer tutmaz."""
        self._yasla()
        x = self.x - self.sol
        durak, tur = next(((s, t) for s, t in self.sekmeler if s > x + 0.01), (None, 0))
        if durak is None:
            durak = x + 5 if self.sekmeler else (int(x / SEKME + 0.001) + 1) * SEKME
        durak += self.sol
        if tur in (1, 2, 4) and durak <= self.sag + 1:
            self.bekleyen = len(self.satir), durak, tur
            self.satir.append((self.x, 0, "sekme", stil, " "))
            return
        if durak >= self.sag and self._dolu():
            self.bitir()
            durak = self.x
        self.satir.append((self.x, durak - self.x, "sekme", stil, " "))
        self.x = durak

    def _yasla(self):
        """Sekmeden sonra dizilen yazıyı sekmenin türüne göre yerine kaydırır"""
        if not self.bekleyen:
            return
        (sira, durak, tur), self.bekleyen = self.bekleyen, None
        bas, en = self.satir[sira][0], 0.0
        for p in self.satir[sira + 1:]:
            if tur == 4 and p[2] == "metin" and "," in p[4]:
                en += p[3].en(p[4].split(",")[0])
                break
            en += p[1]
        kay = max(0.0, durak - bas - (en / 2 if tur == 2 else en))
        self.satir[sira] = bas, kay, *self.satir[sira][2:]
        self.satir[sira + 1:] = [(p[0] + kay, *p[1:]) for p in self.satir[sira + 1:]]
        self.x += kay

    def acik(self):
        return bool(self.satir or self.sozcuk)

    def _dolu(self):
        return any(p[2] in ("metin", "resim") for p in self.satir)

    def _sozcuk_koy(self):
        parcalar, self.sozcuk = self.sozcuk, []
        en = sum(s.en(m) for m, s in parcalar)
        if self.x + en > self.sag + 0.01 and self._dolu():
            self.bitir()
        for m, s in parcalar:
            while m and self.x + s.en(m) > self.sag + 0.01 and en > self.sag - self.sol:     # satırdan uzun sözcük
                n = next((i for i in range(1, len(m)) if self.x + s.en(m[:i + 1]) > self.sag), len(m) - 1) or 1
                self.satir.append((self.x, s.en(m[:n]), "metin", s, m[:n]))
                m = m[n:]
                self.bitir()
            if m:
                self.satir.append((self.x, s.en(m), "metin", s, m))
                self.x += s.en(m)

    def bitir(self, son=False, stil=None):
        """son: paragrafın ya da elle bitirilen satırın sonu; iki yana yaslanmaz"""
        if son:
            self._sozcuk_koy()
            if not self.satir and stil is None:
                return
        self._yasla()
        satir, stil = self.satir, stil or _Stil([{}])
        while satir and satir[-1][2] == "bosluk" and any(p[2] != "bosluk" for p in satir):
            satir.pop()
        dolu = [p for p in satir if p[2] != "resim"]
        stiller = [p[3] for p in dolu] or ([] if satir else [stil])
        cikis = max([s.font.ascender * s.punto + max(0, s.kayma) for s in stiller]
                    + [p[4] for p in satir if p[2] == "resim"])
        inis = max([-s.font.descender * s.punto + max(0, -s.kayma) for s in stiller], default=2.0)
        bos = self.sag - max((p[0] + p[1] for p in satir), default=self.x)
        if self.hiza in (ORTAYA, SAGA) and bos > 0:
            kay = bos / (2 if self.hiza == ORTAYA else 1)
            satir = [(p[0] + kay, *p[1:]) for p in satir]
        elif self.hiza == IKI_YANA and not son and bos > 0:
            ilk = max((i for i, p in enumerate(satir) if p[2] in ("sekme", "isaret")), default=-1) + 1
            while ilk < len(satir) and satir[ilk][2] == "bosluk":
                ilk += 1
            adet = sum(len(p[4]) for p in satir[ilk:] if p[2] == "bosluk")
            kay, yeni = 0.0, satir[:ilk]
            for p in satir[ilk:]:
                genis = bos * len(p[4]) / adet if p[2] == "bosluk" else 0
                yeni.append((p[0] + kay, p[1] + genis, *p[2:]))
                kay += genis
            satir = yeni
        self.satirlar.append(_Satir(self._birlestir(satir), cikis, inis, self.ek))
        self.satir, self.x, self.bas = [], self.sol, self.sol

    @staticmethod
    def _birlestir(satir):
        """Yan yana duran aynı biçimli parçalar tek parça yazılır; yazı kopyalanınca boşluklar korunur."""
        yeni = []
        for p in satir:
            o = yeni[-1] if yeni else None
            if (o and p[2] in ("metin", "bosluk") and o[2] in ("metin", "bosluk") and o[3] is p[3]
                    and abs(o[1] - o[3].en(o[4])) < 0.01 and abs(p[1] - p[3].en(p[4])) < 0.01):
                yeni[-1] = o[0], o[1] + p[1], "metin", o[3], o[4] + p[4]
            else:
                yeni.append(p)
        return yeni


# ------------------------------------------------------------------ sayfalara dökme

def _bilgi(y, ad):
    """Üst ya da alt bilgi: (parçalar, eleman)"""
    e = y.elemanlar.find(ad) if y.elemanlar is not None else None
    return (y.icerik(e, y.govde_en), e) if e is not None else ([], None)


def udf_ac(yol):
    """(PDF belgesi, {'bicimli', 'atlanan'}). Belgeyi kapatmak çağıranın işidir."""
    kok = udf_xml(yol)
    y = _Yerlestirici(kok)
    ust, alt, ust_e, alt_e, bicimli = [], [], None, None, False
    try:
        if y.elemanlar is not None:
            ust, ust_e = _bilgi(y, "header")
            alt, alt_e = _bilgi(y, "footer")
            ust, alt = (_ayir(b, 200)[0] for b in (ust, alt))
            ust_boy, alt_boy = (sum(p.boy for p in b) for b in (ust, alt))
            if ust_boy:
                y.ust = max(y.ust, y.ust_bilgi_yeri + ust_boy + 6)
            if alt_boy:
                y.alt = max(y.alt, y.alt_bilgi_yeri + alt_boy + 6)
            y.sayfa_boyu = y.boy - y.ust - y.alt
            y.sayaclar.clear()
            parcalar = y.icerik(y.elemanlar, y.govde_en)
            bicimli = y.tamam_mi()              # boş belge de tamdır
    except (ValueError, TypeError, IndexError, ZeroDivisionError, RecursionError):
        bicimli = False
    if not bicimli:
        ust = alt = []
        ust_e = alt_e = None
        y.atlanan = sum(1 for _ in kok.iter("image"))
        parcalar = y.duz()
    doc = pymupdf.open()
    try:
        _dok(doc, y, parcalar)
        _bilgileri_bas(doc, y, ust, ust_e, alt, alt_e)
        harfleri_duzelt(doc)
    except Exception as e:
        doc.close()
        raise IslemHatasi(f"“{os.path.basename(yol)}” sayfalara yerleştirilemedi.") from e
    return doc, {"bicimli": bicimli, "atlanan": y.atlanan}


def _dok(doc, y, parcalar):
    sayfa, yer = doc.new_page(width=y.en, height=y.boy), y.ust
    sira = list(reversed(parcalar))
    while sira:
        p = sira.pop()
        kalan = y.boy - y.alt - yer
        if isinstance(p, _SayfaSonu):
            if yer > y.ust:
                sayfa, yer = doc.new_page(width=y.en, height=y.boy), y.ust
            continue
        if p.boy > kalan + 0.01:
            if isinstance(p, _Bosluk):
                continue                    # sayfa sonuna denk gelen boşluk taşınmaz
            if isinstance(p, _TabloSatirlari) and p.boy > y.sayfa_boyu:
                ust, alt = p.bol(kalan)
                if ust is not None:
                    sira += reversed(alt)
                    sira.append(ust)
                    continue
            if yer > y.ust:
                sayfa, yer = doc.new_page(width=y.en, height=y.boy), y.ust
                sira.append(p)
                continue
        p.ciz(sayfa, y.sol, yer)
        yer += p.boy


def _bilgileri_bas(doc, y, ust, ust_e, alt, alt_e):
    for no, sayfa in enumerate(doc, 1):
        for parcalar, e, yer in ((ust, ust_e, y.ust_bilgi_yeri),
                                 (alt, alt_e, y.boy - y.alt_bilgi_yeri - sum(p.boy for p in alt))):
            if e is None or no < _sayi(e, "startPage", 1):
                continue
            for p in parcalar:
                p.ciz(sayfa, y.sol, yer)
                yer += p.boy
        if alt_e is not None and alt_e.get("pageNumber-spec"):
            ilk = int(_sayi(alt_e, "pageNumber-pageStartNumStr", 1))
            metin = (alt_e.get("pageNumber-foreStr") or "") + str(ilk + no - 1)
            s = _Stil([{"family": alt_e.get("pageNumber-fontFace"), "size": alt_e.get("pageNumber-fontSize") or "10"}])
            s.yaz(sayfa, (y.en - s.en(metin)) / 2, y.boy - 12, metin, s.en(metin))


def udf_den_pdf(kaynak, hedef) -> dict:
    hedefi_denetle(hedef, [kaynak])
    doc, r = udf_ac(kaynak)
    with doc:
        try:
            doc.subset_fonts()
        except Exception:
            pass       # yalnızca boyut kazancı kaybolur
        pdf_kaydet(doc, hedef)
        return {**r, "sayfa": len(doc)}
