"""Word belgesini Office olmadan, bu bilgisayarda PDF'e çevirir. Sayfayı dxpdf dizer.

dxpdf'in atladığı biçimler burada tamamlanır: belgenin bellekteki kopyası önce sadeleştirilir (form alanı, büyük harf, metin
kutusu), üstü çizili yazının çizgisi sonradan eklenir. En sonda PDF'e geçmeyen yazı aranır ve kullanıcıya söylenir."""
import copy
import io
import os
import re
import unicodedata
import zipfile
import zlib

import dxpdf
import pymupdf
from lxml import etree

from . import goruntu
from .metin import sarmali_ac
from .ortak import IslemHatasi, hedefi_denetle, ilerleme_yok, pdf_kaydet, uzanti

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_WPS = "{http://schemas.microsoft.com/office/word/2010/wordprocessingShape}"
_BOLUM = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml$")
_ISARET = 0xFE01FD          # üstü çizili yazıların yerini bulmak için ikinci, atılan çevirmede kullanılan renk
_CIZIK = _W + "strike", _W + "dstrike"


def word_den_pdf(kaynak, hedef, ilerleme=ilerleme_yok) -> dict:
    """{'sayfa': sayı, 'eksik': PDF'te bulunamayan kelimeler}"""
    hedefi_denetle(hedef, [kaynak])
    if uzanti(kaynak) != ".docx":
        raise IslemHatasi("Yalnızca .docx uzantılı Word belgeleri çevrilebilir.")
    doc, eksik = word_ac(kaynak, ilerleme)
    with goruntu._kilit, doc:
        pdf_kaydet(doc, hedef)
        return {"sayfa": len(doc), "eksik": eksik}


def word_ac(yol, ilerleme=ilerleme_yok):
    """(PDF belgesi, PDF'te bulunamayan kelimeler). Belgeyi kapatmak çağıranın işidir."""
    ad = os.path.basename(yol)
    ilerleme(0, 3)
    parcalar, agaclar, stiller = _oku(yol, ad)
    for a in agaclar.values():
        _sadelestir(a, stiller)
    kelimeler = {k for b, a in agaclar.items() if not re.search("header|footer", b) for k in _kelimeler(a)}
    pdf = _cevir(parcalar, agaclar, ad)
    ilerleme(1, 3)
    cizik = [r for a in agaclar.values() for r in a.iter(_W + "r") if _acik(r, stiller, _CIZIK)]
    isaretli = None
    if cizik:
        for r in cizik:
            _boya(r)
        isaretli = _cevir(parcalar, agaclar, ad)
    ilerleme(2, 3)
    with goruntu._kilit:
        doc = pymupdf.open("pdf", pdf)
        try:
            if isaretli:
                with pymupdf.open("pdf", isaretli) as m:
                    _ustunu_ciz(doc, m, ad)
            yazi = _duz("".join(s.get_text() for s in doc))
        except BaseException:
            doc.close()
            raise
    return doc, sorted(k for k in kelimeler if _duz(k) not in yazi)


# ------------------------------------------------------------------ okuma ve çevirme

def _oku(yol, ad):
    try:
        with zipfile.ZipFile(yol) as z:
            parcalar = {b.filename: z.read(b) for b in z.infolist() if not b.is_dir()}
        oku = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
        agaclar = {ad: etree.fromstring(v, oku) for ad, v in parcalar.items() if _BOLUM.match(ad)}
        if "word/document.xml" not in agaclar:
            raise ValueError("document.xml yok")
        s = parcalar.get("word/styles.xml")
        return parcalar, agaclar, {e.get(_W + "styleId"): e for e in etree.fromstring(s, oku).iter(_W + "style")} if s else {}
    except (OSError, ValueError, KeyError, RuntimeError, NotImplementedError, EOFError, zipfile.BadZipFile, zlib.error,
            etree.XMLSyntaxError):
        raise IslemHatasi(f"“{ad}” açılamadı. Dosya bozuk ya da şifreli olabilir.")


def _cevir(parcalar, agaclar, ad) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        for parca, veri in parcalar.items():
            z.writestr(parca, etree.tostring(agaclar[parca], encoding="UTF-8", standalone=True, xml_declaration=True)
                       if parca in agaclar else veri)
    try:
        return dxpdf.convert(b.getvalue())
    except (KeyboardInterrupt, SystemExit, MemoryError):
        raise
    except BaseException:           # kitaplığın çökme bildirimi Exception'dan türemez
        raise IslemHatasi(f"“{ad}” PDF'e çevrilemedi. Belgeyi Word'de açıp yeniden kaydedin ve tekrar deneyin.")


# ------------------------------------------------------------------ sadeleştirme

def _acik(r, stiller, etiketler) -> bool:
    """Biçim yazıda ya da bağlı olduğu stillerde açık mı? Yazının kendi ayarı stilden önce gelir."""
    def bak(ozellik):
        for e in ozellik if ozellik is not None else ():
            if e.tag in etiketler:
                yield e.get(_W + "val", "1") not in ("0", "false", "off")

    def zincir(ad):
        gorulen = set()
        while ad in stiller and ad not in gorulen:
            gorulen.add(ad)
            yield from bak(stiller[ad].find(_W + "rPr"))
            ust = stiller[ad].find(_W + "basedOn")
            ad = ust.get(_W + "val") if ust is not None else None
    ozellik = r.find(_W + "rPr")
    kendi = list(bak(ozellik))
    if kendi:
        return any(kendi)
    stil = ozellik.find(_W + "rStyle") if ozellik is not None else None
    p = next(r.iterancestors(_W + "p"), None)
    p_stil = p.find(f"{_W}pPr/{_W}pStyle") if p is not None else None
    for s in (stil, p_stil):
        for deger in zincir(s.get(_W + "val")) if s is not None else ():
            return deger
    return False


def _yerine(e, yeniler):
    ust, yer = e.getparent(), e.getparent().index(e)
    ust[yer:yer + 1] = yeniler


def _sadelestir(kok, stiller):
    for e in list(kok.iter(_MC + "AlternateContent")):      # metin kutusu: eski yazımı (Fallback) okunabiliyor
        eski = e.find(_MC + "Fallback")
        if eski is not None and len(eski) and next(e.iter(_WPS + "txbx"), None) is not None:
            _yerine(e, list(eski))
    sarmali_ac(kok, ("w:sdt",))                             # form alanı: içindeki yazı kalır
    for r in list(kok.iter(_W + "r")):
        cocuklar = [c for c in r if c.tag != _W + "rPr"]
        if len(cocuklar) > 1 and any(c.tag == _W + "fldChar" for c in cocuklar):    # sayfa numarası tek parçada yazılmış
            ozellik, yeniler = r.find(_W + "rPr"), []
            for c in cocuklar:
                y = etree.Element(_W + "r")
                if ozellik is not None:
                    y.append(copy.deepcopy(ozellik))
                y.append(c)
                yeniler.append(y)
            _yerine(r, yeniler)
    acik = []           # sonuç bölümü yazılmamış alan, ardındaki yazıyla birlikte kayboluyor; boş bir sonuç eklenir
    yonerge = ""
    for e in list(kok.iter(_W + "fldChar", _W + "instrText")):
        if e.tag == _W + "instrText":
            yonerge += e.text or ""
            continue
        tur = e.get(_W + "fldCharType")
        if tur == "begin":
            acik.append(False)
            yonerge = ""
        elif acik and tur == "separate":
            acik[-1] = True
        elif acik and tur == "end" and not acik.pop():
            # Dizin ve atıf girdileri Word'de de görünmez
            gorunmez = yonerge.split()[:1] and yonerge.split()[0].upper() in ("XE", "TC", "TA", "RD", "PRIVATE")
            for ic, deger in (("fldChar", "separate"), ("t", "" if gorunmez else "0")):
                r = etree.Element(_W + "r")
                y = etree.SubElement(r, _W + ic)
                if ic == "t":
                    y.text = deger
                else:
                    y.set(_W + "fldCharType", deger)
                e.getparent().addprevious(r)
    for r in kok.iter(_W + "r"):
        if _acik(r, stiller, (_W + "caps",)):
            for t in r.iter(_W + "t"):
                t.text = (t.text or "").replace("i", "İ").upper()


def _boya(r):
    ozellik = r.find(_W + "rPr")
    if ozellik is None:
        ozellik = etree.Element(_W + "rPr")
        r.insert(0, ozellik)
    for e in ozellik.findall(_W + "color"):
        ozellik.remove(e)
    e = etree.Element(_W + "color")
    e.set(_W + "val", f"{_ISARET:06X}")
    sonra = {_W + a for a in ("spacing", "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect", "bdr", "shd",
                              "fitText", "vertAlign", "rtl", "cs", "em", "lang", "eastAsianLayout", "specVanish", "oMath")}
    ozellik.insert(next((i for i, c in enumerate(ozellik) if c.tag in sonra), len(ozellik)), e)


# ------------------------------------------------------------------ üstü çizili yazı ve denetim

def _parcalar(sayfa):
    return [(s, satir["dir"]) for b in sayfa.get_text("dict")["blocks"] for satir in b.get("lines", ()) for s in satir["spans"]]


def _ustunu_ciz(doc, isaretli, ad):
    """Renk yerleşimi değiştirmez: işaretli çevirmedeki yer, asıl PDF'teki yerle aynıdır."""
    if len(doc) != len(isaretli):
        raise IslemHatasi(f"“{ad}” belgesindeki üstü çizili yazılar PDF'e aktarılamadı.")
    for sayfa, m in zip(doc, isaretli):
        asil = None
        for s, (dx, dy) in _parcalar(m):
            if s["color"] != _ISARET or not s["text"].strip():
                continue
            asil = asil or [(pymupdf.Rect(a["bbox"]), a["color"]) for a, _ in _parcalar(sayfa)]
            kutu = pymupdf.Rect(s["bbox"])
            renk = max(asil, key=lambda a: abs(a[0] & kutu) if a[0].intersects(kutu) else 0, default=(None, 0))[1]
            boy = kutu.width if abs(dx) > abs(dy) else kutu.height
            yukari = s["size"] * 0.27
            bas = pymupdf.Point(s["origin"]) + pymupdf.Point(dy, -dx) * yukari
            sayfa.draw_line(bas, bas + pymupdf.Point(dx, dy) * boy, color=pymupdf.sRGB_to_pdf(renk),
                            width=max(0.5, s["size"] * 0.05))


def _duz(metin) -> str:
    metin = unicodedata.normalize("NFKC", metin).replace("\u00ad", "").replace("\u2011", "-").replace("\u2010", "-")
    return "".join(metin.split())


def _kelimeler(kok):
    """PDF'te görünmesi gereken kelimeler. Gizli yazı ve sayfa numarası gibi değişen sayılar aranmaz."""
    alan = []           # iç içe alanlar: sonuç bölümünde miyiz?
    for e in kok.iter(_W + "fldChar", _W + "t"):
        if e.tag == _W + "fldChar":
            tur = e.get(_W + "fldCharType")
            if tur == "begin":
                alan.append(False)
            elif alan and tur == "separate":
                alan[-1] = True
            elif alan and tur == "end":
                alan.pop()
            continue
        r = e.getparent()
        gizli = r.find(f"{_W}rPr/{_W}vanish")
        if gizli is not None and gizli.get(_W + "val", "1") not in ("0", "false", "off"):
            continue
        degisir = any(alan) or next(r.iterancestors(_W + "fldSimple"), None) is not None
        for k in (e.text or "").split():
            if not (degisir and not any(c.isalpha() for c in k)):
                yield k
