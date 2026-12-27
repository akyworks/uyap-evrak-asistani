"""Word'ün otomatik madde numaraları ve imleri. Word bunları belgeye yazı olarak koymaz, açarken hesaplar;
okunmazsa “3. maddede belirtildiği üzere” gibi atıflar boşa düşer."""
import copy
import re

from docx.oxml import OxmlElement
from docx.oxml.ns import qn

_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_IMLER = {"\uf0b7": "•", "\uf0a7": "▪", "\uf0d8": "➢", "\uf0fc": "✓", "\uf0a8": "□", "\uf06f": "□", "\uf076": "❖", "\uf02d": "-"}


def _deger(e, yol, varsayilan=None):
    b = e.find("/".join(qn(y) for y in yol.split("/"))) if e is not None else None
    return varsayilan if b is None else b.get(qn("w:val"), varsayilan)


def _sayi(deger, varsayilan=None):
    try:
        return int(deger)
    except (TypeError, ValueError):
        return varsayilan


def _harf(n):
    return chr(97 + (n - 1) % 26) * ((n - 1) // 26 + 1) if n > 0 else ""


def _romen(n):
    s = ""
    for d, h in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"), (40, "xl"),
                 (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        s, n = s + h * (n // d), n % d
    return s


def _bicimle(n, tur):
    if tur in ("lowerLetter", "upperLetter"):
        return _harf(n) if tur[0] == "l" else _harf(n).upper()
    if tur in ("lowerRoman", "upperRoman"):
        return _romen(n) if tur[0] == "l" else _romen(n).upper()
    if tur == "none":
        return ""
    return {"decimalZero": f"{n:02d}", "ordinal": f"{n}.", "numberInDash": f"- {n} -"}.get(tur, str(n))


class Numaralar:
    def __init__(self, d):
        try:
            kok = d.part.numbering_part.element
        except (KeyError, NotImplementedError):
            kok = None
        self.soyut, self.liste = {}, {}
        for e in kok if kok is not None else ():
            if e.tag == qn("w:abstractNum"):
                self.soyut[e.get(qn("w:abstractNumId"))] = e
            elif e.tag == qn("w:num"):
                self.liste[e.get(qn("w:numId"))] = e
        self.stiller = {s.get(qn("w:styleId")): s for s in d.styles.element.iter(qn("w:style"))}
        self.varsayilan = next((a for a, s in self.stiller.items() if s.get(qn("w:type")) == "paragraph"
                                and s.get(qn("w:default")) in ("1", "true", "on")), None)
        self.sayaclar, self.baslayan = {}, set()

    def _zincir(self, ad):
        gorulen = set()
        while ad in self.stiller and ad not in gorulen:
            gorulen.add(ad)
            yield ad, self.stiller[ad]
            ad = _deger(self.stiller[ad], "w:basedOn")

    def _yeri(self, p):
        """(liste, düzey); numarasız paragrafta None"""
        no, duzey = _deger(p, "w:pPr/w:numPr/w:numId"), _deger(p, "w:pPr/w:numPr/w:ilvl")
        if no is None:
            for ad, s in self._zincir(_deger(p, "w:pPr/w:pStyle", self.varsayilan)):
                no = _deger(s, "w:pPr/w:numPr/w:numId")
                if no is not None:
                    if duzey is None:
                        bagli = [e.get(qn("w:ilvl")) for e in self._soyut(no)[1] if _deger(e, "w:pStyle") == ad]
                        duzey = bagli[0] if bagli else _deger(s, "w:pPr/w:numPr/w:ilvl")
                    break
        return (no, _sayi(duzey, 0)) if no in self.liste else None

    def stil_girintisi(self, p) -> bool:
        """Numara stilden geliyorsa o stilin (ya da ondan türeyenin) girintisi maddeninkinden önceliklidir"""
        if _deger(p, "w:pPr/w:numPr/w:numId") is not None:
            return False
        for _, s in self._zincir(_deger(p, "w:pPr/w:pStyle", self.varsayilan)):
            if s.find(f"{qn('w:pPr')}/{qn('w:ind')}") is not None:
                return True
            if _deger(s, "w:pPr/w:numPr/w:numId") is not None:
                return False            # daha alttaki “Normal” gibi stillerin girintisi maddeye geçmez
        return False

    def _soyut(self, no):
        """(soyut liste kimliği, düzey tanımları)"""
        kimlik = _deger(self.liste.get(no), "w:abstractNumId")
        for _ in range(5):          # liste stiline bağlıysa asıl tanım oradadır
            bag = _deger(self.soyut.get(kimlik), "w:numStyleLink")
            hedef = self.liste.get(_deger(self.stiller.get(bag), "w:pPr/w:numPr/w:numId")) if bag else None
            if hedef is None:
                break
            kimlik = _deger(hedef, "w:abstractNumId")
        e = self.soyut.get(kimlik)
        return kimlik, e.findall(qn("w:lvl")) if e is not None else []

    def _duzeyler(self, no):
        kimlik, tanimlar = self._soyut(no)
        duzeyler, baslangic = {_sayi(e.get(qn("w:ilvl")), 0): e for e in tanimlar}, {}
        for o in self.liste[no].findall(qn("w:lvlOverride")):
            i, yeni = _sayi(o.get(qn("w:ilvl")), 0), o.find(qn("w:lvl"))
            if yeni is not None:
                duzeyler[i] = yeni
            bas = _sayi(_deger(o, "w:startOverride"))
            if bas is not None:
                baslangic[i] = bas
        return kimlik, duzeyler, baslangic

    def sonraki(self, p):
        """Sıradaki paragrafın (numara yazısı, düzey tanımı); numarasızsa None. Paragraflar belge sırasıyla verilir."""
        yer = self._yeri(p)
        if not yer:
            return None
        no, duzey = yer
        kimlik, duzeyler, baslangic = self._duzeyler(no)
        if duzey not in duzeyler:
            return None

        def ilk(i):
            return baslangic.get(i, _sayi(_deger(duzeyler.get(i), "w:start"), 1 if i in duzeyler else 0))
        s = self.sayaclar.setdefault(kimlik, {})
        for i in baslangic:
            if i <= duzey and (no, i) not in self.baslayan:        # “1'den yeniden başlat”
                self.baslayan.add((no, i))
                s.pop(i, None)
        for i in range(duzey):
            s.setdefault(i, ilk(i))
        s[duzey] = s[duzey] + 1 if duzey in s else ilk(duzey)
        for i in [i for i in s if i > duzey]:
            sinir = _sayi(_deger(duzeyler.get(i), "w:lvlRestart"))
            if sinir is None or duzey < sinir:
                del s[i]
        e = duzeyler[duzey]
        kalip = _deger(e, "w:lvlText", "")
        if _deger(e, "w:numFmt", "decimal") == "bullet":
            return _IMLER.get(kalip, "•" if not kalip.strip() or "\ue000" <= kalip[0] <= "\uf8ff" else kalip), e
        yasal = e.find(qn("w:isLgl")) is not None and _deger(e, "w:isLgl", "1") not in ("0", "false", "off")

        def koy(m):
            i = int(m[1]) - 1
            tur = _deger(duzeyler.get(i), "w:numFmt", "decimal")
            return _bicimle(s.get(i, ilk(i)), "decimal" if yasal and i != duzey else tur)
        return re.sub(r"%([1-9])", koy, kalip), e


def _girintiyi_yaz(p, tanim):
    """Madde düzeyinin girintisi paragrafa geçer; paragrafın ya da numarayı veren stilin kendi girintisi önceliklidir."""
    kaynak = tanim.find(f"{qn('w:pPr')}/{qn('w:ind')}")
    if kaynak is None:
        return
    ind = p.get_or_add_pPr().get_or_add_ind()
    for grup in (("w:left",), ("w:right",), ("w:firstLine", "w:hanging")):
        if not any(ind.get(qn(a)) for a in grup):
            for a in grup:
                if kaynak.get(qn(a)):
                    ind.set(qn(a), kaynak.get(qn(a)))


def numaralari_yaz(d, girinti=False) -> int:
    """Bellekteki belgede numara ve imleri paragrafın başına yazı olarak koyar; kaç paragrafa konduğunu döndürür."""
    n, sayi = Numaralar(d), 0
    for p in list(d.element.body.iter(qn("w:p"))):
        if next(p.iterancestors(_FALLBACK), None) is not None:      # metin kutusunun ikinci, eski yazımı
            continue
        r = n.sonraki(p)
        if not r or not r[0]:
            continue
        metin, tanim = r
        if girinti and not n.stil_girintisi(p):
            _girintiyi_yaz(p, tanim)
        yeni = OxmlElement("w:r")
        ozellik = OxmlElement("w:rPr")
        ilk_yazi = p.find(".//" + qn("w:r") + "/" + qn("w:rPr"))
        for ad, kaynaklar in (("w:b", (tanim.find(qn("w:rPr")), p.find(f"{qn('w:pPr')}/{qn('w:rPr')}"))),
                              ("w:i", (tanim.find(qn("w:rPr")), p.find(f"{qn('w:pPr')}/{qn('w:rPr')}"))),
                              ("w:sz", (tanim.find(qn("w:rPr")), ilk_yazi))):
            e = next((k.find(qn(ad)) for k in kaynaklar if k is not None and k.find(qn(ad)) is not None), None)
            if e is not None:
                ozellik.append(copy.deepcopy(e))
        yeni.append(ozellik)
        t = OxmlElement("w:t")
        ara = _deger(tanim, "w:suff", "tab")
        t.text = metin + (" " if ara == "space" else "")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        yeni.append(t)
        if ara == "tab":
            yeni.append(OxmlElement("w:tab"))
        p.insert(1 if p.find(qn("w:pPr")) is not None else 0, yeni)
        sayi += 1
    return sayi
