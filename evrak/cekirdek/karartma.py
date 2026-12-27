"""Kişisel verileri bulur ve sayfadan kalıcı olarak siler.

Bulunanlar önce sayfada öneri olarak gösterilir; silme, kullanıcı gözden geçirip kaydedince yapılır.
Kural: okunamayan sayfa ayrıca bildirilir, kutunun altında yazı ya da çizim kalan sayfa resme çevrilir.
"""
import difflib
import re
import unicodedata

import pymupdf

from . import goruntu, yazi_tanima
from .isaret import orana, pdf_kutusu
from .ortak import PDF_UZANTILARI, IslemHatasi, ilerleme_yok, pdf_ac, tc_kimlik_dogrula, uzanti

_AYRAC = r"[\s.\-/\u2010-\u2015\u2212]"           # kısa ve uzun tireler dahil
_ARA = _AYRAC + "{0,3}"
_TC = re.compile(rf"(?=(?<!\d)([1-9](?:{_ARA}\d){{10}})(?!\d))")
_IBAN = re.compile(rf"(t\s?r(?:{_ARA}\d){{24}})(?!\d)")
_TELEFON = re.compile(
    rf"(?<!\d)((?:\(?(?:\+|00)?{_ARA}90\)?{_ARA}\(?0?|\(?0){_ARA}\(?[2-58]\d\d\)?{_ARA}\d{{3}}{_ARA}\d\d{_ARA}\d\d"
    rf"|\(?5\d\d\)?{_ARA}\d{{3}}{_ARA}\d\d{_ARA}\d\d"
    # Başında 0 olmayan sabit hat ancak telefon gibi ayrılmışsa: (212) 123 45 67
    rf"|\(?[2-4]\d\d\)?{_AYRAC}{{1,3}}\d{{3}}{_AYRAC}{{1,3}}\d\d{_AYRAC}{{1,3}}\d\d)(?!\d)")
# Yazı tanıma rakam atlayabilir ya da yanlış okuyabilir: denetim gevşek tutulur, son sözü kullanıcı söyler
_TARAMA_TC = (re.compile(rf"(?<!\d)([1-9](?:{_ARA}\d){{10}})(?!\d)"),
              re.compile(rf"(?:kimlik|\bt\.?\s?c\b)[^\d\n]{{0,25}}(\d(?:{_ARA}\d){{7,12}})(?!\d)"))
_TARAMA_IBAN = re.compile(rf"((?:\b[a-z0-9]{{2}}\s?)?\d(?:{_ARA}\d){{19,27}})(?!\d)")
_RAKAM = str.maketrans("oıli|sb", "0111158")
# Birleşik harfleri (fi, fl) ayırır; sayfa dışına taşan gizli yazıyı da okur
_OKUMA = pymupdf.TEXT_PRESERVE_WHITESPACE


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


def _taramada_bul(kelimeler, tc, iban, telefon, aranan) -> list:
    """Yazı tanımayla okunan kelimelerde arar; eşleşen kelimelerin tamamı kapatılır. Kutular görüntü pikselidir."""
    harfler, yerler, onceki = [], [], None
    for n, k in enumerate(kelimeler):
        if onceki is not None:
            harfler.append(" " if k.satir == onceki else "\n")
            yerler.append(None)
        onceki = k.satir
        m = sadelestir(k.metin)
        bas = 2 if m.startswith("tr") else 0
        sayi = [c for c in m[bas:] if c.isalnum()]
        if sayi and set(sayi) <= set("0123456789oıli|sb") and (any(map(str.isdigit, sayi)) or set(sayi) == {"o"}):
            m = m[:bas] + m[bas:].translate(_RAKAM)
        harfler.append(m)
        yerler += [n] * len(m)
    metin = "".join(harfler)
    desenler = [(d, None) for acik, dd in ((tc, _TARAMA_TC), (iban, (_TARAMA_IBAN,)), (telefon, (_TELEFON,)))
                if acik for d in dd]
    bulunan = [sorted({y for y in yerler[a:b] if y is not None}) for a, b in _bul(metin, desenler)]
    # Bitişik okunan “Davacı:Ahmet” iki kelime sayılır
    duz = [(p, n) for n, k in enumerate(kelimeler) for p in re.split(r"[^\w]+", sadelestir(k.metin)) if p]

    def benzer(a, b):
        if a == b or (len(a) >= 3 and b.startswith(a)):          # Yılmaz'ın
            return True
        return len(a) >= 5 and difflib.SequenceMatcher(None, a, b[:len(a) + 1]).ratio() >= 0.8
    for ifade in aranan:
        parcalar = [p for p in re.split(r"[^\w]+", sadelestir(ifade)) if p]
        for i in range(len(duz) - len(parcalar) + 1 if parcalar else 0):
            if all(benzer(a, b) for a, (b, _) in zip(parcalar, duz[i:])):
                bulunan.append(sorted({n for _, n in duz[i:i + len(parcalar)]}))
    kutular = []
    for grup in bulunan:
        satirlar = {}
        for n in grup:
            k = kelimeler[n]
            pay = (k.y1 - k.y0) * 0.12
            # Pay komşu satıra taşmaz; yoksa ö, ü, ş gibi harflerin noktaları da kapanır. Kelimenin kendisi hep kapanır.
            komsu = [o for o in kelimeler if o.satir != k.satir and o.x0 < k.x1 + pay and o.x1 > k.x0 - pay]
            ust = max([k.y0 - pay] + [min(o.y1, k.y0) for o in komsu if o.y0 < k.y0])
            alt = min([k.y1 + pay] + [max(o.y0, k.y1) for o in komsu if o.y1 > k.y1])
            r = pymupdf.Rect(k.x0 - pay, ust, k.x1 + pay, alt)
            satirlar[k.satir] = satirlar[k.satir] | r if k.satir in satirlar else r
        kutular += satirlar.values()
    return kutular


def _taranmis_kutular(s, **aranan):
    img, dpi = goruntu.sayfa_yukle(s.kaynak, s.kare)
    donus = s.donus
    kelimeler = yazi_tanima.tani(goruntu.dondur(img, donus), dpi)
    # Yan ya da ters duran sayfadan da anlamsız kelimeler okunur; kelime sayısı değil, Türkçeye benzerliği önemli
    if len(kelimeler) < 8 or yazi_tanima.anlamsiz(kelimeler):
        derece = yazi_tanima.yon_bul(goruntu.dondur(img, donus), dpi)
        if derece:
            donus = (donus + derece) % 360
            kelimeler = yazi_tanima.tani(goruntu.dondur(img, donus), dpi)
    boyut = goruntu.dondur(img, donus).size
    return [orana(r, donus, boyut) for r in _taramada_bul(kelimeler, **aranan)]


def _notlar(doc) -> dict:
    """{sayfa sırası: [(yazı, döndürülmemiş sayfadaki yeri)]}: tıklayınca açılan notlar; sayfada yazısı görünmez"""
    T, notlar = pymupdf, {}
    for sayfa in doc:
        aci = sayfa.rotation
        sayfa.set_rotation(0)
        for a in sayfa.annots() or ():
            if a.type[0] not in (T.PDF_ANNOT_FREE_TEXT, T.PDF_ANNOT_POPUP, T.PDF_ANNOT_WIDGET, T.PDF_ANNOT_LINK) and a.info["content"]:
                notlar.setdefault(sayfa.number, []).append((a.info["content"], pymupdf.Rect(a.rect)))
        sayfa.set_rotation(aci)
    return notlar


def bul(sayfalar, tc=True, iban=True, telefon=False, kelimeler=(), ilerleme=ilerleme_yok) -> tuple:
    """({sayfa kimliği: [oranlı kutu]}, [okunamayan sayfanın sırası]). Hiçbir şeyi değiştirmez."""
    desenler = _desenler(tc, iban, telefon, kelimeler)
    sonuc, okunamayan, belgeler, notlar = {}, [], {}, {}
    try:
        for i, s in enumerate(sayfalar):
            ilerleme(i, len(sayfalar))
            kutular, tara = [], True
            if uzanti(s.kaynak) in PDF_UZANTILARI:
                with goruntu._kilit:
                    if s.kaynak not in belgeler:
                        belgeler[s.kaynak] = pdf_ac(s.kaynak)
                        notlar[s.kaynak] = _notlar(belgeler[s.kaynak])
                        belgeler[s.kaynak].bake()       # yorum ve form alanlarındaki veriler de bulunur
                    sayfa = belgeler[s.kaynak][s.kare]
                    cevirme, alan, aci = sayfa.rotation_matrix, sayfa.rect, sayfa.rotation
                    sayfa.set_rotation(0)
                    metin, yerler = _sayfa_metni(sayfa)
                    for a, b in _bul(metin, desenler):
                        kutular += [orana((k * cevirme).normalize(), 0, (alan.width, alan.height))
                                    for k in _kutular(yerler, a, b)]
                    # Kutu notun simgesine konur; karartma uygulanınca notun yazısı da dosyadan çıkar
                    kutular += [orana((k * cevirme).normalize(), 0, (alan.width, alan.height))
                                for yazi, k in notlar[s.kaynak].get(s.kare, ()) if _bul(sadelestir(yazi), desenler)]
                    tara = (_resim_orani(sayfa) > 0.05 if metin.strip()
                            else bool(sayfa.get_image_info() or sayfa.get_drawings()))
                    sayfa.set_rotation(aci)
            if tara:
                try:
                    for k in _taranmis_kutular(s, tc=tc, iban=iban, telefon=telefon, aranan=kelimeler):
                        x, y = (k[0] + k[2]) / 2, (k[1] + k[3]) / 2
                        if not any(e[0] <= x <= e[2] and e[1] <= y <= e[3] for e in kutular):
                            kutular.append(k)
                except IslemHatasi:
                    okunamayan.append(i)
            if kutular:
                sonuc[s.kimlik] = kutular
    finally:
        for d in belgeler.values():
            d.close()
    ilerleme(len(sayfalar), len(sayfalar))
    return sonuc, okunamayan


def _resim_orani(sayfa):
    alan = abs(sayfa.rect.width * sayfa.rect.height) or 1.0
    # Bazı tarayıcılar sayfayı ince şeritler hâlinde kaydeder; toplamına bakılır
    return min(1.0, sum(pymupdf.Rect(r["bbox"]).get_area() / alan for r in sayfa.get_image_info()))


# ------------------------------------------------------------------ silme

def _altta_kalan(sayfa, kutular) -> bool:
    """Kutuların altında okunabilir yazı ya da harf çizimi kaldı mı? Sayfa döndürülmemiş olmalı."""
    def icinde(x, y):
        return any(r.x0 <= x <= r.x1 and r.y0 <= y <= r.y1 for r in kutular)
    metin, yerler = _sayfa_metni(sayfa)
    for c, y in zip(metin, yerler):
        if y and not c.isspace() and icinde((y[0][0] + y[0][2]) / 2, (y[0][1] + y[0][3]) / 2):
            return True

    def kaldi(o):
        if o[0] == "c":
            return any(icinde(n.x, n.y) for n in o[1:5])
        if o[0] == "l":             # düz çizgilerle çizilmiş imza ya da harf; kutudan geçip giden tablo çizgisi sayılmaz
            a, b = o[1:3]
            if icinde(a.x, a.y) and icinde(b.x, b.y):
                return True
            return min(abs(a.x - b.x), abs(a.y - b.y)) > 0.5 and any(
                icinde(a.x + (b.x - a.x) * i / 50, a.y + (b.y - a.y) * i / 50) for i in range(51))
        k = o[1].rect if o[0] == "qu" else o[1]
        return icinde(k.x0, k.y0) and icinde(k.x1, k.y1)        # karekod, barkod parçaları
    return any(kaldi(o) for c in sayfa.get_drawings() for o in c["items"])


def sayfayi_karart(sayfa, oranli_kutular) -> bool:
    """Kutuların altındaki yazıyı, resim noktalarını ve çizimleri siler, yerine siyah kutu koyar.
    False: altta bir şey kaldı; çağıran sayfayı resme çevirmelidir. sayfa.rotation kaynaktaki gibi olmalı."""
    kutular, aci = [pdf_kutusu(sayfa, k) for k in oranli_kutular], sayfa.rotation
    sayfa.set_rotation(0)
    # Yazı: komşu satırlar da silinmesin diye kutunun üstünden ve altından pay bırakılır
    for r in kutular:
        pay = min(min(r.width, r.height) * 0.2, 2.5)
        sayfa.add_redact_annot(r + (min(pay, 0.5), pay, -min(pay, 0.5), -pay), fill=False)
    sayfa.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)
    # Resim: yazının altındaki tarama pikselleri de silinir, üstüne siyah kutu çizilir
    for r in kutular:
        sayfa.add_redact_annot(r, fill=False)
    sayfa.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS,
                           graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED, text=pymupdf.PDF_REDACT_TEXT_NONE)
    temiz = not _altta_kalan(sayfa, kutular)
    for r in kutular:
        sayfa.draw_rect(r, color=None, fill=(0, 0, 0))
    sayfa.set_rotation(aci)
    return temiz
