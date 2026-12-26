"""Kişisel verileri PDF'ten kalıcı olarak siler.

Kural: emin olunamayan hiçbir şey "karartıldı" diye bildirilmez. Kaydedilen dosya yeniden taranır;
okunamayan (taranmış, resimli) sayfalar sonuçta ayrıca listelenir.
"""
import re
import unicodedata
from dataclasses import dataclass, field

import pymupdf

from .ortak import IslemHatasi, hedefi_denetle, ilerleme_yok, pdf_ac, pdf_kaydet, tc_kimlik_dogrula

_ARA = r"[\s.\-]{0,3}"
_TC = re.compile(rf"(?=(?<!\d)([1-9](?:{_ARA}\d){{10}})(?!\d))")
_IBAN = re.compile(rf"(t\s?r(?:{_ARA}\d){{24}})(?!\d)")
_TELEFON = re.compile(
    rf"(?<!\d)((?:(?:\+|00)?{_ARA}90{_ARA}\(?0?|\(?0){_ARA}\(?[2-5]\d\d\)?{_ARA}\d{{3}}{_ARA}\d\d{_ARA}\d\d"
    rf"|\(?5\d\d\)?{_ARA}\d{{3}}{_ARA}\d\d{_ARA}\d\d)(?!\d)")
# Birleşik harfleri (fi, fl) ayırır; sayfa dışına taşan gizli yazıyı da okur
_OKUMA = pymupdf.TEXT_PRESERVE_WHITESPACE


@dataclass
class KarartmaSonucu:
    adet: int = 0
    kaydedildi: bool = False
    taranmis_sayfalar: list = field(default_factory=list)   # metni okunamayan sayfalar (1'den başlar)
    resimli_sayfalar: list = field(default_factory=list)    # metin yanında resim de olan sayfalar
    kalan_sayfalar: list = field(default_factory=list)      # kayıttan sonra hâlâ veri bulunan sayfalar


def sadelestir(metin: str) -> str:
    """Büyük-küçük harf ve Türkçe harf farkını siler: 'İSMAİL IŞIK' ve 'İsmail Işık' aynı olur."""
    harfler = unicodedata.normalize("NFKD", metin)
    return "".join(c for c in harfler if not unicodedata.combining(c)).lower().replace("ı", "i")


def _desenler(tc, iban, telefon, kelimeler):
    desenler = []
    if tc:
        desenler.append((_TC, lambda s: tc_kimlik_dogrula(re.sub(r"\D", "", s))))
    if iban:
        desenler.append((_IBAN, None))
    if telefon:
        desenler.append((_TELEFON, None))
    for k in kelimeler:
        parcalar = [re.escape(p) for p in sadelestir(k).split()]
        if parcalar:
            desenler.append((re.compile("(" + r"[\s\-]*".join(parcalar) + ")"), None))
    if not desenler:
        raise IslemHatasi("Karartılacak veri türünü seçin ya da bir kelime yazın.")
    return desenler


def _sayfa_metni(sayfa):
    """(sadeleştirilmiş metin, her harfin (kutu, satır no) bilgisi)"""
    harfler, yerler = [], []
    satir_no = 0
    for blok in sayfa.get_text("rawdict", flags=_OKUMA)["blocks"]:
        for satir in blok.get("lines", ()):
            satir_no += 1
            for parca in satir["spans"]:
                for h in parca["chars"]:
                    for c in sadelestir(h["c"]):
                        if unicodedata.category(c) != "Cf":      # görünmez karakterler (yumuşak tire vb.)
                            harfler.append(c)
                            yerler.append((h["bbox"], satir_no))
            harfler.append("\n")
            yerler.append(None)
    return "".join(harfler), yerler


def _bul(metin, desenler):
    """Çakışmayan (başlangıç, bitiş) aralıkları"""
    aralar = sorted(m.span(1) for desen, kosul in desenler for m in desen.finditer(metin)
                    if kosul is None or kosul(m.group(1)))
    birlesik = []
    for a, b in aralar:
        if birlesik and a < birlesik[-1][1]:
            birlesik[-1][1] = max(b, birlesik[-1][1])
        else:
            birlesik.append([a, b])
    return birlesik


def _kutular(yerler, a, b):
    satirlar = {}
    for y in yerler[a:b]:
        if y:
            r = pymupdf.Rect(y[0])
            satirlar[y[1]] = satirlar[y[1]] | r if y[1] in satirlar else r
    return list(satirlar.values())


def _sayfayi_karart(sayfa, kutular):
    # Yazı: komşu satırlar da silinmesin diye kutunun üstünden ve altından pay bırakılır
    for r in kutular:
        pay = min(r.width, r.height) * 0.2
        sayfa.add_redact_annot(r + (min(pay, 0.5), pay, -min(pay, 0.5), -pay), fill=False)
    sayfa.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    # Resim: yazının altındaki tarama pikselleri de silinir, üstüne siyah kutu çizilir
    for r in kutular:
        sayfa.add_redact_annot(r, fill=(0, 0, 0))
    sayfa.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                           text=pymupdf.PDF_REDACT_TEXT_NONE)


def _resim_orani(sayfa):
    alan = abs(sayfa.rect.width * sayfa.rect.height) or 1.0
    return max((pymupdf.Rect(r["bbox"]).get_area() / alan for r in sayfa.get_image_info()), default=0.0)


def karart(kaynak, hedef, tc=True, iban=True, telefon=False, kelimeler=(), ilerleme=ilerleme_yok) -> KarartmaSonucu:
    """Hiçbir şey bulunamazsa dosya OLUŞTURULMAZ (kaydedildi=False)."""
    hedefi_denetle(hedef, [kaynak])
    desenler = _desenler(tc, iban, telefon, kelimeler)
    sonuc = KarartmaSonucu()
    with pdf_ac(kaynak) as doc:
        doc.bake()       # yorumlar ve form alanları sayfa yazısına dönüşür; onların içindeki veriler de bulunur
        for i, sayfa in enumerate(doc):
            aci = sayfa.rotation
            sayfa.set_rotation(0)
            metin, yerler = _sayfa_metni(sayfa)
            if not metin.strip():
                if sayfa.get_image_info() or sayfa.get_drawings():
                    sonuc.taranmis_sayfalar.append(i + 1)
            elif _resim_orani(sayfa) > 0.05:
                sonuc.resimli_sayfalar.append(i + 1)
            aralar = _bul(metin, desenler)
            if aralar:
                sonuc.adet += len(aralar)
                _sayfayi_karart(sayfa, [k for a, b in aralar for k in _kutular(yerler, a, b)])
            sayfa.set_rotation(aci)
            ilerleme(i + 1, len(doc))

        yer_imleri = doc.get_toc(simple=False)
        for n, im in enumerate(yer_imleri):
            bulunan = len(_bul(sadelestir(im[1]), desenler))
            if bulunan:
                sonuc.adet += bulunan
                doc.set_toc_item(n, title="[karartıldı]")
        if not sonuc.adet:
            return sonuc
        doc.scrub(attached_files=True, clean_pages=True, metadata=True, xml_metadata=True)
        pdf_kaydet(doc, hedef)
    sonuc.kaydedildi = True

    with pdf_ac(hedef) as doc:
        sonuc.kalan_sayfalar = [i + 1 for i, s in enumerate(doc) if _bul(_sayfa_metni(s)[0], desenler)]
    return sonuc
