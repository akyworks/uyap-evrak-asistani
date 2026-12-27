"""PDF sayfasındaki bir paragrafı yerinde değiştirir.

oku() sayfadaki paragrafları bulur; degistir() birini yeni metinle yazıp tek sayfalık yeni bir PDF üretir. Eski yazı
gerçekten silinir. Paragraf uzarsa altındaki bölüm, sayfadaki ilk boşluğa kadar olduğu gibi aşağı kayar; sonraki sayfaya
taşmaz. Dokunulmayan yerler işlemden önce ve sonra karşılaştırılır; fark varsa değişiklik hiç uygulanmaz.
Bütün ölçüler nokta (1/72 inç), koordinatlar sayfanın ekranda göründüğü yöndedir."""
import functools
import os
import re
import statistics
from collections import Counter
from dataclasses import dataclass, field, replace

import pymupdf
from PIL import Image, ImageChops, ImageDraw

from . import goruntu
from .ortak import FONT_YOLU, PDF_UZANTILARI, IslemHatasi, harfleri_duzelt, pdf_ac, uzanti

SOLA, ORTAYA, SAGA, IKI_YANA = "sol", "orta", "sag", "iki"
_KENAR = 24             # sayfanın altında bırakılan en az boşluk
_UST, _ALT = 0.72, 0.22     # satırın taban çizgisine göre yüksekliği (puntoya oranı)
_KAT = 2                # karşılaştırma görüntüsünün büyütmesi

# ------------------------------------------------------------------ yazı tipleri

# aile: (Windows adları: düz, kalın, eğik, kalın eğik), belgede bu aileye sayılan adlar
_AILELER = {
    "Arial": (("arial", "arialbd", "ariali", "arialbi"), ("arial", "helvetica", "liberationsans", "arimo", "nimbussans")),
    "Times New Roman": (("times", "timesbd", "timesi", "timesbi"),
                        ("times", "liberationserif", "tinos", "nimbusroman")),
    "Calibri": (("calibri", "calibrib", "calibrii", "calibriz"), ("calibri", "carlito")),
    "Cambria": (("cambria", "cambriab", "cambriai", "cambriaz"), ("cambria", "caladea")),
    "Courier New": (("cour", "courbd", "couri", "courbi"), ("courier", "liberationmono", "cousine", "nimbusmono")),
    "Georgia": (("georgia", "georgiab", "georgiai", "georgiaz"), ("georgia",)),
    "Tahoma": (("tahoma", "tahomabd", "tahoma", "tahomabd"), ("tahoma",)),
    "Trebuchet MS": (("trebuc", "trebucbd", "trebucit", "trebucbi"), ("trebuchet",)),
    "Verdana": (("verdana", "verdanab", "verdanai", "verdanaz"), ("verdana",))}
_BICIM = "", " Bold", " Italic", " Bold Italic"
_KLASORLER = (os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"), "/System/Library/Fonts/Supplemental",
              "/Library/Fonts", os.path.expanduser("~/Library/Fonts"),
              "/Applications/Microsoft Word.app/Contents/Resources/DFonts")


@functools.lru_cache(maxsize=None)
def font_dosyasi(aile, kalin=False, egik=False) -> str:
    """Yazı tipinin bilgisayardaki dosyası; yoksa boş"""
    if aile not in _AILELER:
        return ""
    n = bool(kalin) + 2 * bool(egik)
    for klasor in _KLASORLER:
        for ad in (_AILELER[aile][0][n], aile + _BICIM[n]):
            for uz in (".ttf", ".ttc"):
                yol = os.path.join(klasor, ad + uz)
                if os.path.exists(yol):
                    return yol
    return font_dosyasi(aile) if n else ""


def aileler() -> list:
    """Bu bilgisayarda kullanılabilen yazı tipleri"""
    return [a for a in _AILELER if font_dosyasi(a)] or ["Arial"]


@functools.lru_cache(maxsize=None)
def _font(aile, kalin, egik):
    yol = font_dosyasi(aile, kalin, egik) or FONT_YOLU
    return pymupdf.Font(fontfile=yol) if yol else pymupdf.Font("helv")


def aile_bul(ad, bayrak=0):
    """(kullanılacak aile, belgedeki yazı tipinin kendisi mi?)"""
    sade = re.sub(r"[^a-z]", "", ad.split("+")[-1].lower())
    var = aileler()
    for aile, (_, adlar) in _AILELER.items():
        if sade.startswith(adlar) and aile in var:
            return aile, True
    yedek = "Courier New" if bayrak & 8 else "Times New Roman" if bayrak & 4 else "Arial"
    return (yedek if yedek in var else var[0]), False


# ------------------------------------------------------------------ paragraflar

@dataclass(frozen=True)
class Stil:
    aile: str = "Arial"
    punto: float = 12.0
    kalin: bool = False
    egik: bool = False
    alti: bool = False          # altı çizili
    renk: tuple = (0, 0, 0)
    ust: bool = False           # üst simge


@dataclass
class _Satir:
    """Yan yana duran harfler: [(harf, x0, x1, Stil, görünür mü)]"""
    harfler: list
    taban: float
    blok: int
    bilinmeyen: str = ""        # bilgisayarda olmayan yazı tipi

    def __post_init__(self):
        dolu = [h for h in self.harfler if h[0].strip()]
        self.x0, self.x1 = dolu[0][1], dolu[-1][2]
        self.punto = Counter(h[3].punto for h in dolu).most_common(1)[0][0]
        self.metin = "".join(h[0] for h in self.harfler).strip()

    @property
    def kutu(self):
        return pymupdf.Rect(self.x0, self.taban - _UST * self.punto, self.x1, self.taban + _ALT * self.punto)


@dataclass
class Paragraf:
    satirlar: list
    sol: float = 0
    sag: float = 0              # yazının genişleyebileceği yer
    hiza: str = SOLA
    girinti: float = 0          # ilk satırın içeriden (eksi ise dışarıdan) başlaması
    aralik: float = 0           # satır aralığı
    parcalar: list = field(default_factory=list)        # [(metin, Stil)]

    @property
    def kutu(self) -> tuple:
        """Harflerin kapladığı yer"""
        r = pymupdf.Rect(self.satirlar[0].kutu)
        for s in self.satirlar[1:]:
            r |= s.kutu
        return tuple(r + (0, -0.2 * self.satirlar[0].punto, 0, 0.06 * self.satirlar[0].punto))

    @property
    def metin(self):
        return "".join(m for m, _ in self.parcalar)

    @property
    def taban(self):
        return self.satirlar[0].taban

    @property
    def bilinmeyen(self):
        return next((s.bilinmeyen for s in self.satirlar if s.bilinmeyen), "")


@dataclass
class Duzen:
    en: float
    boy: float
    paragraflar: list
    taranmis: bool = False


def _sayfayi_al(kaynak, kare, donus):
    """Yalnızca o sayfayı içeren, ekranda göründüğü yönde düz duran yeni belge"""
    doc = pymupdf.open()
    with pdf_ac(kaynak) as k:
        doc.insert_pdf(k, from_page=kare, to_page=kare)
    sayfa = doc[0]
    aci = (sayfa.rotation + donus) % 360
    if aci:
        if next(sayfa.annots(), None) or next(sayfa.widgets(), None):
            doc.close()
            raise IslemHatasi("Bu sayfa döndürülmüş ve içinde yorum ya da form alanı var; yazısı burada değiştirilemez.")
        if sayfa.cropbox != sayfa.mediabox:
            doc.close()
            raise IslemHatasi("Bu sayfa hem döndürülmüş hem kırpılmış; yazısı burada değiştirilemez.")
        sayfa.set_rotation(aci)
        sayfa.remove_rotation()
    elif sayfa.rotation:
        sayfa.set_rotation(0)
    return doc


def _harfler(sayfa):
    """Her harf için (harf, x0, x1, taban, blok, satır, Stil, görünür, bilinen, düz mü, yazı tipi adı)"""
    bayrak = pymupdf.TEXT_PRESERVE_WHITESPACE
    for b, blok in enumerate(sayfa.get_text("rawdict", flags=bayrak)["blocks"]):
        for n, satir in enumerate(blok.get("lines", ())):
            duz, onceki = satir["dir"][0] > 0.999, ""
            for sp in satir["spans"]:
                aile, bilinen = aile_bul(sp["font"], sp["flags"])
                ad = sp["font"].lower()
                renk = sp["color"]
                stil = Stil(aile, round(sp["size"] * 2, 0) / 2 if abs(sp["size"] * 2 - round(sp["size"] * 2)) < 0.1
                            else round(sp["size"], 2),
                            bool(sp["flags"] & 16) or "bold" in ad, bool(sp["flags"] & 2) or "italic" in ad or "oblique" in ad,
                            False, (renk >> 16 & 255, renk >> 8 & 255, renk & 255), bool(sp["flags"] & 1))
                gorunur = sp.get("alpha", 255) > 0 and bool(sp.get("char_flags", 16) & 48)      # dolu ya da çizgili
                for h in sp["chars"]:
                    if h.get("synthetic") and h["c"] == " " and onceki == " ":
                        continue            # iki yana yaslı yazıda gerçek boşluğa eklenen ikinci boşluk
                    onceki = {"\xa0": " "}.get(h["c"], h["c"])
                    c = {"\xa0": " ", "\u2011": "-", "\xad": "-", "\t": " "}.get(h["c"], h["c"])
                    yield (c, h["bbox"][0], h["bbox"][2], h["origin"][1], b, n, stil, gorunur, bilinen, duz,
                           sp["font"].split("+")[-1])


def _cizgiler(sayfa):
    """(ince yatay çizgiler, ince dikey çizgiler, öteki çizimler)"""
    yatay, dikey, oteki = [], [], []
    alan = abs(sayfa.rect)

    def ekle(r):
        r = pymupdf.Rect(r).normalize()
        (yatay if r.height <= 2 and r.width > 2 else dikey if r.width <= 2 and r.height > 2 else oteki).append(r)
    for c in sayfa.get_drawings():
        kalin = (c.get("width") or 0) if "s" in c["type"] else 0
        if c["type"] == "f" and abs(c["rect"]) > 0.8 * alan:
            continue                    # kâğıt rengi
        for o in c["items"]:
            if o[0] == "l":
                r = pymupdf.Rect(o[1], o[2]).normalize()
                ekle(r + (0, -kalin / 2, 0, kalin / 2) if r.height < r.width else r + (-kalin / 2, 0, kalin / 2, 0))
            elif o[0] == "re":
                r = pymupdf.Rect(o[1])
                if "f" in c["type"] or min(r.width, r.height) <= 2:
                    ekle(r)
                else:
                    for k in ((r.x0, r.y0, r.x1, r.y0), (r.x0, r.y1, r.x1, r.y1)):
                        ekle(pymupdf.Rect(k) + (0, -kalin / 2, 0, kalin / 2))
                    for k in ((r.x0, r.y0, r.x0, r.y1), (r.x1, r.y0, r.x1, r.y1)):
                        ekle(pymupdf.Rect(k) + (-kalin / 2, 0, kalin / 2, 0))
            else:
                ekle(c["rect"])
                break
    return yatay, dikey, oteki


def _satirlari_bul(sayfa, dikey):
    """Harfleri, arası çok açık olmayan yan yana parçalara ayırır; sütunlar ve “Davacı : …” hizaları ayrı kalır"""
    gruplar = {}
    for h in _harfler(sayfa):
        if h[9]:
            gruplar.setdefault((h[4], round(h[3] * 2) if not h[6].ust else None, h[5]), []).append(h)
    # Üst simgenin tabanı satırdan yukarıdadır; aynı satırın harfleriyle birleştirilir
    satirlar = {}
    for (b, _, n), hs in gruplar.items():
        satirlar.setdefault((b, n), []).extend(hs)
    dizi = []
    for (b, _), hs in satirlar.items():
        tabanlar = Counter(round(h[3], 1) for h in hs if h[0].strip() and not h[6].ust)
        if not tabanlar:
            continue
        taban = tabanlar.most_common(1)[0][0]
        buyuk = max(h[6].punto for h in hs if h[0].strip() and not h[6].ust)          # üst simge küçük yazılır
        if any(abs(h[3] - taban) > 0.6 * (buyuk if h[6].ust else h[6].punto) for h in hs if h[0].strip()):
            continue
        dizi.append([taban, b, sorted(hs, key=lambda h: h[1])])
    dizi.sort(key=lambda d: (d[0], d[2][0][1]))

    def arada_cizgi(x0, x1, taban, punto):
        return any(x0 - 1 <= d.x0 and d.x1 <= x1 + 1 and d.y0 < taban - 0.2 * punto and d.y1 > taban - 0.5 * punto for d in dikey)
    birlesik = []
    for taban, b, hs in dizi:
        dolu = [h for h in hs if h[0].strip()]
        for o in birlesik:
            son = [h for h in o[2] if h[0].strip()][-1]
            punto, ara = son[6].punto, dolu[0][1] - son[2]
            if (abs(o[0] - taban) < 0.6 and -0.3 * punto <= ara <= (1.0 if o[1] == b else 0.4) * punto
                    and not arada_cizgi(son[2], dolu[0][1], taban, punto)):
                if ara > 0.15 * punto and son is o[2][-1] and hs[0][0].strip():
                    o[2].append((" ", son[2], dolu[0][1], *son[3:]))
                o[2] += hs
                break
        else:
            birlesik.append([taban, b, list(hs)])
    sonuc = []
    for taban, b, hs in birlesik:
        dolu = [i for i, h in enumerate(hs) if h[0].strip()]
        aralar = [hs[j][1] - hs[i][2] for i, j in zip(dolu, dolu[1:])]
        kelime = [a for a in aralar if a > 0.12 * hs[dolu[0]][6].punto]
        orta = statistics.median(kelime) if len(kelime) > 2 else 0
        kes = [0]
        for i, j, a in zip(dolu, dolu[1:], aralar):
            punto = hs[i][6].punto
            simge = any("\ue000" <= hs[k][0] <= "\uf8ff" for k in (i, j))       # madde işareti gibi, metin olmayan harf
            if (a > 1.8 * punto and a > 2.2 * orta) or simge or (
                    a > 0.2 * punto and arada_cizgi(hs[i][2], hs[j][1], taban, punto)):
                kes.append(j)
        for i, j in zip(kes, [*kes[1:], len(hs)]):
            parca = hs[i:j]
            while parca and not parca[-1][0].strip():
                parca.pop()
            if parca:
                yabanci = next((h[10] for h in parca if not h[8] and h[0].strip()), "")
                sonuc.append(_Satir([(h[0], h[1], h[2], h[6], h[7]) for h in parca], taban, b, yabanci))
    return sorted(sonuc, key=lambda s: (s.taban, s.x0))


def _alti_cizili(satirlar, yatay):
    """Altındaki çizgiyi harfin biçimine işler; kullanılan çizgileri döndürür"""
    kullanilan = []
    for s in satirlar:
        for c in yatay:
            if (-0.02 * s.punto < c.y0 - s.taban < 0.3 * s.punto and c.x0 >= s.x0 - 2 and c.x1 <= s.x1 + 2
                    and c.height <= 0.15 * s.punto + 0.3):
                s.harfler = [(h[0], h[1], h[2], replace(h[3], alti=True), h[4]) if c.x0 - 0.5 <= (h[1] + h[2]) / 2 <= c.x1 + 0.5
                             else h for h in s.harfler]
                kullanilan.append((s, c))
    return kullanilan


_MADDE = re.compile(r"(\(?\d{1,3}[.)]|\(?[a-zçğıöşü][.)]|[-–•*])\s", re.I)


def _paragraflari_kur(satirlar, yatay, dikey, resimler, en):
    if not satirlar:
        return []
    saglar = sorted((s.x1 for s in satirlar), reverse=True)
    SAG = next((a for a, b in zip(saglar, saglar[1:]) if a - b < 3), saglar[0])
    SOL = min(s.x0 for s in satirlar)

    def engel(s):
        """Satırın solunda ve sağında yazının geçemeyeceği yer"""
        k, sol, sag = s.kutu, SOL, max(SAG, s.x1)
        for r in (*(o.kutu for o in satirlar if o is not s), *dikey, *resimler):
            if r.y0 < k.y1 - 1 and r.y1 > k.y0 + 1:
                if r.x0 >= s.x1 - 1:
                    sag = min(sag, max(s.x1, r.x0 - 4))
                elif r.x1 <= s.x0 + 1:
                    sol = max(sol, min(s.x0, r.x1 + 4))
        return sol, sag
    sinir = {id(s): engel(s) for s in satirlar}
    araliklar, kisa = Counter(), Counter()
    for i, s in enumerate(satirlar):
        alt = next((o for o in satirlar[i + 1:] if o.taban > s.taban + 1 and o.x0 < s.x1 and o.x1 > s.x0), None)
        if alt and abs(alt.punto - s.punto) < 0.6 and alt.taban - s.taban < 2.4 * s.punto:
            (araliklar if s.x1 - s.x0 > 0.5 * (SAG - SOL) else kisa)[round((alt.taban - s.taban) / s.punto, 1)] += 1
    olagan = (araliklar or kisa or Counter([1.2])).most_common(1)[0][0]

    def surer(p, s):
        son, ara = p[-1], s.taban - p[-1].taban
        if not 0.8 * s.punto < ara < 2.4 * s.punto or abs(s.punto - son.punto) > 0.6:
            return False
        if len(p) > 1 and abs(ara - (son.taban - p[0].taban) / (len(p) - 1)) > 0.15 * s.punto:
            return False
        if len(p) == 1 and ara > (olagan + 0.15) * s.punto:
            return False
        ortali = abs((s.x0 + s.x1) - (son.x0 + son.x1)) < 4 and abs(s.x0 - son.x0) > 3
        if len(p) > 1:
            hizali = abs(s.x0 - p[1].x0) < 1.5
        else:
            hizali = -60 < son.x0 - s.x0 < 90
        if not (hizali or ortali):
            return False
        if any(son.taban < c.y0 < s.taban - _UST * s.punto and c.x0 < s.x1 and c.x1 > s.x0
               and c.x1 - c.x0 > son.x1 - son.x0 + 4 for c in yatay):
            return False
        if _MADDE.match(s.metin) and son.metin[-1] in ".;:!?,":
            return False
        ilk = next((i for i, h in enumerate(s.harfler) if not h[0].strip()), len(s.harfler))
        kelime = s.harfler[ilk - 1][2] - s.x0
        sol, sag = sinir[id(son)]
        sag = min(sag, *(sinir[id(o)][1] for o in p))
        if ortali and not hizali:
            return son.x1 - son.x0 + 0.25 * s.punto + kelime > min(sag - sol, 0.98 * (SAG - SOL)) - 1
        return son.x1 + 0.2 * s.punto + kelime > sag - 1        # önceki satır dolu olduğu için alta geçmiş
    gruplar = []
    for s in satirlar:
        p = next((p for p in reversed(gruplar) if surer(p, s)), None)
        p.append(s) if p else gruplar.append([s])
    return [_paragraf(g, sinir, SOL, SAG) for g in gruplar]


def _acilmis(s) -> bool:
    """Satır sağ kenara dayansın diye kelimelerinin arası açılmış mı?"""
    dolu = [h for h in s.harfler if h[0].strip()]
    aralar = [b[1] - a[2] for a, b in zip(dolu, dolu[1:]) if b[1] - a[2] > 0.12 * s.punto]
    return bool(aralar) and statistics.median(aralar) > 1.03 * _en(" ", dolu[0][3])


def _paragraf(g, sinir, SOL, SAG):
    sol0, sag0 = max(sinir[id(s)][0] for s in g), min(sinir[id(s)][1] for s in g)
    p = Paragraf(g)
    p.aralik = (g[-1].taban - g[0].taban) / (len(g) - 1) if len(g) > 1 else 1.15 * g[0].punto
    son, bas = g[-1], g[0]
    orta = (sol0 + sag0) / 2
    if len(g) > 1:
        p.sol = min(s.x0 for s in g[1:])
        ara = [s for s in g[:-1]]
        ortali = all(abs((s.x0 + s.x1) - (bas.x0 + bas.x1)) < 4 for s in g) and any(abs(s.x0 - bas.x0) > 3 for s in g)
        dolu = max(s.x1 for s in g)
        if ortali:
            p.hiza = ORTAYA
        elif all(abs(s.x1 - dolu) < 1.5 for s in g) and any(abs(s.x0 - bas.x0) > 3 for s in g[1:]):
            p.hiza = SAGA
        elif all(abs(s.x1 - dolu) < 1.5 for s in ara) and any(map(_acilmis, ara)):
            p.hiza = IKI_YANA
        p.sag = dolu if p.hiza in (IKI_YANA, SAGA) else max(dolu, sag0)
        p.girinti = bas.x0 - p.sol if p.hiza in (SOLA, IKI_YANA) else 0
    else:
        p.sol, p.sag = bas.x0, max(bas.x1, sag0)
        bosluk = bas.x0 - sol0, sag0 - bas.x1
        if min(bosluk) > 10 and abs(bosluk[0] - bosluk[1]) < 6:
            p.hiza = ORTAYA
        elif abs(bas.x1 - SAG) < 1.5 and bosluk[0] > 0.4 * (sag0 - sol0):
            p.hiza = SAGA
    if p.hiza == ORTAYA:
        orta = (bas.x0 + bas.x1) / 2
        yari = max(max(s.x1 - s.x0 for s in g) / 2, min(orta - sol0, sag0 - orta))
        p.sol, p.sag = orta - yari, orta + yari
    elif p.hiza == SAGA:
        p.sol, p.sag = min(sol0, *(s.x0 for s in g)), max(s.x1 for s in g)
    p.sag += 0.3            # yuvarlama yüzünden son kelime alta inmesin
    parcalar = []
    for n, s in enumerate(g):
        hs = [(h[0], h[3]) for h in s.harfler]
        if n:
            hs.insert(0, (" ", replace(parcalar[-1][1], alti=parcalar[-1][1].alti and hs[0][1].alti)))
        for c, st in hs:
            if parcalar and parcalar[-1][1] == st:
                parcalar[-1][0] += c
            else:
                parcalar.append([c, st])
    p.parcalar = [tuple(x) for x in parcalar]
    return p


def _coz(sayfa):
    """(paragraflar, satırlar, çizgiler, altı çizili olanlar, resimler)"""
    yatay, dikey, oteki = _cizgiler(sayfa)
    resimler = [pymupdf.Rect(g["bbox"]) for g in sayfa.get_image_info()]
    satirlar = _satirlari_bul(sayfa, dikey)
    alti = _alti_cizili(satirlar, yatay)
    return _paragraflari_kur(satirlar, yatay, dikey, resimler, sayfa.rect.width), satirlar, (yatay, dikey, oteki), alti, resimler


def _duzenlenebilir(p) -> bool:
    return all(h[4] and h[0] != "\ufffd" and not "\ue000" <= h[0] <= "\uf8ff" for s in p.satirlar for h in s.harfler)


def oku(kaynak, kare, donus=0) -> Duzen:
    """Sayfadaki değiştirilebilir paragraflar. taranmis: sayfada yazı değil, yazının resmi var"""
    if uzanti(kaynak) not in PDF_UZANTILARI:
        return Duzen(0, 0, [], True)
    with goruntu._kilit, _sayfayi_al(kaynak, kare, donus) as doc:
        sayfa = doc[0]
        hepsi, _, _, _, resimler = _coz(sayfa)
        uygun = [p for p in hepsi if _duzenlenebilir(p)]
        buyuk = any(abs(r & sayfa.rect) > 0.6 * abs(sayfa.rect) for r in resimler)
        return Duzen(sayfa.rect.width, sayfa.rect.height, uygun, not uygun and (buyuk or not hepsi and bool(resimler)))


# ------------------------------------------------------------------ yeni metnin yerleşimi

def _en(metin, stil):
    return _font(stil.aile, stil.kalin, stil.egik).text_length(metin, stil.punto)


def yerlestir(parcalar, genislik, girinti=0.0, hiza=SOLA):
    """Metni satırlara böler: her satır [(x, metin, Stil, genişlik)]; x paragrafın soluna göredir"""
    satirlar = []
    bolumler = [[]]
    for metin, stil in parcalar:
        for n, m in enumerate(re.split(r"[\n\u2028\u2029]", metin)):
            if n:
                bolumler.append([])
            bolumler[-1] += [(p, stil) for p in re.findall(r" +|[^ ]+", m)]
    for no, bolum in enumerate(bolumler):
        # kelime: ([(parça, stil, en)], ardındaki boşluk [(parça, stil, en)])
        kelimeler = [([], [])]
        for m, st in bolum:
            if m[0] == " ":
                kelimeler[-1][1].append((m, st, _en(m, st)))
            else:
                if kelimeler[-1][1]:
                    kelimeler.append(([], []))
                kelimeler[-1][0].append((m, st, _en(m, st)))
        satir, dolu, ilk = [], 0.0, True

        def bitir(son):
            nonlocal satir, dolu, ilk
            bas = girinti if ilk and no == 0 else 0.0
            yer = genislik - bas
            en = dolu - (sum(b[2] for b in satir[-1][1]) if satir else 0)
            bos = max(0.0, yer - en)
            x = bas + (bos if hiza == SAGA else bos / 2 if hiza == ORTAYA else 0)
            ek = bos / (len(satir) - 1) if hiza == IKI_YANA and not son and len(satir) > 1 else 0
            cikti = []
            for i, (k, b) in enumerate(satir):
                for m, st, e in k + (b if i < len(satir) - 1 else []):
                    if cikti and not ek and cikti[-1][2] == st:
                        cikti[-1] = (cikti[-1][0], cikti[-1][1] + m, st, cikti[-1][3] + e)
                    else:
                        cikti.append((x, m, st, e + (ek if m[0] == " " else 0)))
                    x += e
                x += ek if b else 0
            satirlar.append(cikti)
            satir, dolu, ilk = [], 0.0, False
        for k, b in kelimeler:
            en = sum(p[2] for p in k)
            yer = genislik - (girinti if ilk and no == 0 else 0)
            if satir and dolu + en > yer + 0.01:
                bitir(False)
                yer = genislik
            while en > yer + 0.01 and sum(len(p[0]) for p in k) > 1:       # satıra sığmayan tek kelime bölünür
                harfler = [(c, st, _en(c, st)) for m, st, _ in k for c in m]
                n, t = 1, harfler[0][2]
                while n < len(harfler) and t + harfler[n][2] <= yer:
                    t, n = t + harfler[n][2], n + 1
                satir, dolu = [(harfler[:n], [])], t
                bitir(True)
                k, yer = harfler[n:], genislik
                en = sum(p[2] for p in k)
            satir.append((k, b))
            dolu += en + sum(p[2] for p in b)
        bitir(True)
    return satirlar


def _eksik_harfler(parcalar):
    eksik = []
    for m, st in parcalar:
        f = _font(st.aile, st.kalin, st.egik)
        eksik += [c for c in m if c not in " \n\u2028\u2029" and not f.has_glyph(ord(c)) and c not in eksik]
    return eksik


def _yaz(sayfa, satirlar, sol, taban, aralik):
    if not sayfa.is_wrapped:
        sayfa.wrap_contents()
    yazicilar = {}
    for n, satir in enumerate(satirlar):
        y = taban + n * aralik
        for x, m, st, en in satir:
            renk = tuple(c / 255 for c in st.renk)
            w = yazicilar.setdefault(renk, pymupdf.TextWriter(sayfa.rect))
            w.append((sol + x, y - (0.45 * st.punto if st.ust else 0)), m, font=_font(st.aile, st.kalin, st.egik), fontsize=st.punto)
            if st.alti:
                sayfa.draw_line((sol + x, y + 0.12 * st.punto), (sol + x + en, y + 0.12 * st.punto), color=renk,
                                width=max(0.4, 0.05 * st.punto))
    for renk, w in yazicilar.items():
        w.write_text(sayfa, color=renk)


# ------------------------------------------------------------------ değiştirme

def _sayim(sayfa):
    return Counter((h[0], round(h[1], 1)) for h in _harfler(sayfa) if h[0].strip())


def _satirlari_sil(sayfa, satirlar):
    """Yalnızca bu satırların harfleri silinir; komşu satıra değmesin diye ince bir şerit kullanılır"""
    for s in satirlar:
        y = s.taban - 0.3 * s.punto
        for h in s.harfler:
            if h[3].ust:
                sayfa.add_redact_annot((h[1] + 0.05, y - 0.35 * s.punto, h[2] - 0.05, y - 0.2 * s.punto), fill=False)
        sayfa.add_redact_annot((s.x0 + 0.1, y - 0.04 * s.punto, s.x1 - 0.1, y + 0.04 * s.punto), fill=False)
    sayfa.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE)


def _cizimleri_sil(sayfa, kutular, resim=False):
    for k in kutular:
        sayfa.add_redact_annot(k, fill=False)
    sayfa.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_REMOVE if resim else pymupdf.PDF_REDACT_IMAGE_NONE,
                           graphics=pymupdf.PDF_REDACT_LINE_ART_REMOVE_IF_COVERED, text=pymupdf.PDF_REDACT_TEXT_NONE)


def _resmi(sayfa):
    pix = sayfa.get_pixmap(matrix=pymupdf.Matrix(_KAT, _KAT), alpha=False, colorspace=pymupdf.csGRAY)
    return Image.frombytes("L", (pix.width, pix.height), pix.samples)


def _ayni_mi(once, sonra, kutular, bant):
    """kutular dışındaki her yer aynı mı? bant: (üst, alt, kayma) ya da None"""
    if bant:
        ust, alt, kayma = (round(v * _KAT) for v in bant)
        beklenen = once.copy()
        beklenen.paste(once.crop((0, ust, once.width, alt)), (0, ust + kayma))
        kutular = [*kutular, (0, bant[0] - 0.5, once.width / _KAT, bant[0] + bant[2] + 0.5)]
        once = beklenen
    fark = ImageChops.difference(once, sonra)
    c = ImageDraw.Draw(fark)
    for k in kutular:
        c.rectangle([v * _KAT for v in k], fill=0)
    return sum(fark.histogram()[100:]) <= 6


_SIGMIYOR = ("Yazı bu sayfaya sığmıyor. Kısaltın ya da yazıyı küçültün.", "Yazı tablodaki yerine sığmıyor. Kısaltın ya da yazıyı küçültün.")
_KORUMA = "Bu paragraf, sayfanın başka bir yerini bozmadan değiştirilemiyor. Evrak olduğu gibi bırakıldı."


def degistir(kaynak, kare, donus, p: Paragraf, parcalar, hiza, hedef):
    """p'nin yerine parcalar [(metin, Stil)] yazılır, sayfa hedef'e kaydedilir. Boş metin paragrafı siler.
    Dönen: kayan bölüm (üst, alt, kayma) sayfa boyuna oranla; bir şey kaymadıysa None"""
    parcalar = [(m, st) for m, st in parcalar if m]
    bos = not "".join(m for m, _ in parcalar).strip()
    if not bos and (eksik := _eksik_harfler(parcalar)):
        raise IslemHatasi("Seçili yazı tipinde şu işaretler yok: " + " ".join(eksik[:10]) + "\nSilin ya da başka yazı tipi seçin.")
    with goruntu._kilit, _sayfayi_al(kaynak, kare, donus) as doc:
        sayfa = doc[0]
        if any(a.type[0] == pymupdf.PDF_ANNOT_REDACT for a in sayfa.annots()):
            raise IslemHatasi("Bu sayfada başka bir programda başlatılıp bitirilmemiş bir karartma var; yazısı burada değiştirilemez.")
        hepsi, satirlar, (yatay, dikey, oteki), alti, resimler = _coz(sayfa)
        p = next((x for x in hepsi if abs(x.taban - p.taban) < 0.1 and abs(x.satirlar[0].x0 - p.satirlar[0].x0) < 0.1), None)
        if p is None or not _duzenlenebilir(p):
            raise IslemHatasi(_KORUMA)
        once, sayim = _resmi(sayfa), _sayim(sayfa)
        benim = {id(s) for s in p.satirlar}
        cizgilerim = [c for s, c in alti if id(s) in benim]
        eski = pymupdf.Rect(p.kutu)

        yeni = [] if bos else yerlestir(parcalar, p.sag - p.sol, p.girinti if hiza in (SOLA, IKI_YANA) else 0, hiza)
        buyuk = max((st.punto for _, st in parcalar), default=p.satirlar[0].punto)
        aralik = max(p.aralik, p.aralik * buyuk / p.satirlar[0].punto)
        taban = p.taban + max(0.0, buyuk - p.satirlar[0].punto) * _UST
        kutular = [pymupdf.Rect(p.sol + s[0][0], taban + n * aralik - _UST * buyuk,
                                p.sol + s[-1][0] + s[-1][3], taban + n * aralik + _ALT * buyuk)
                   for n, s in enumerate(yeni) if s]
        eski_alt = p.satirlar[-1].kutu.y1
        yeni_alt = max((k.y1 for k in kutular), default=eski_alt)

        # Altta ne var? Kayacak bölüm, araya yazı girecek kadar boşluk bulununca biter
        ogeler = [s.kutu for s in satirlar if id(s) not in benim] + resimler + oteki + dikey
        ogeler += [c for c in yatay if not any(c is x for x in cizgilerim)]
        ekler = [a.rect for a in sayfa.annots()] + [w.rect for w in sayfa.widgets()]
        ogeler += ekler + _egik_yazilar(sayfa)
        ogeler = [o for o in ogeler if o.y1 > 0 and o.y0 < sayfa.rect.height]
        alttaki = [o for o in ogeler if o.y0 >= eski_alt - 0.5]
        bant, sinir = None, sayfa.rect.height - _KENAR
        if yeni_alt > eski_alt + 0.1:
            ust = max([eski_alt, *(o.y1 for o in ogeler if o.y0 < eski_alt - 0.5 and o.y1 <= eski_alt + 0.5)]) + 0.1
            ilk = min((o.y0 for o in alttaki), default=None)
            ust = min(ust, ilk - 0.7) if ilk is not None else ust           # hemen alttaki tablo çizgisi bölünmesin
            ust = ust * _KAT // 1 / _KAT
            if ilk is not None and yeni_alt + min(ilk - eski_alt, 0.6 * aralik) > ilk:
                kayma = -(-(yeni_alt - eski_alt) * _KAT // 1) / _KAT
                bant = _bant_bul(ogeler, alttaki, ust, kayma, sinir, ekler)
            if bant is None and any(k.intersects(o) for k in kutular for o in alttaki):
                tabloda = any(d.y0 < eski.y1 and d.y1 > eski.y1 and abs(d.x0 - eski.x0) < sayfa.rect.width for d in dikey)
                raise IslemHatasi(_SIGMIYOR[tabloda])
            if bant is None and yeni_alt > max(sinir, eski_alt):
                raise IslemHatasi(_SIGMIYOR[0])

        _satirlari_sil(sayfa, p.satirlar)
        if cizgilerim:
            seritler = []           # aynı satırdaki parçalı çizgi tek seferde silinir; tek tek silinince parçası kalıyor
            for c in sorted(cizgilerim, key=lambda c: (round(c.y0), c.x0)):
                if seritler and abs(seritler[-1].y0 - c.y0) < 1:
                    seritler[-1] |= c
                else:
                    seritler.append(pymupdf.Rect(c))
            _cizimleri_sil(sayfa, [c + (-1, -0.6, 1, 0.6) for c in seritler])
            if any(c.intersects(k) for c in _cizgiler(sayfa)[0] for k in cizgilerim):
                raise IslemHatasi(_KORUMA)
        for s in p.satirlar:
            sayim -= Counter((h[0], round(h[1], 1)) for h in s.harfler if h[0].strip())
        if _sayim(sayfa) != sayim:
            raise IslemHatasi(_KORUMA)          # yazı silinemedi ya da üst üste binen başka yazı da silindi
        if bant:
            _bandi_kaydir(doc, satirlar, benim, bant)
            sayfa = doc[0]
        _yaz(sayfa, yeni, p.sol, taban, aralik)
        maske = [eski + (-3, -2, 3, 3), *(k + (-3, -0.25 * buyuk, 3, 0.1 * buyuk) for k in kutular)]
        if not _ayni_mi(once, _resmi(sayfa), maske, bant):
            raise IslemHatasi(_KORUMA)
        sabit = [o for o in ogeler if not (bant and o.y0 >= bant[0] - 0.5 and o.y1 <= bant[1] + 0.5)]
        if any(k.intersects(o) and not o.contains(k) and not any(s.kutu.intersects(o) for s in p.satirlar)
               for k in kutular for o in sabit):
            raise IslemHatasi(_SIGMIYOR[0])
        harfleri_duzelt(doc)
        sayfa.set_rotation(-donus % 360)
        boy = sayfa.rect.height if donus % 180 == 0 else sayfa.rect.width
        doc.save(hedef, garbage=4, deflate=True)
        return tuple(v / boy for v in bant) if bant else None


def _egik_yazilar(sayfa):
    return [pymupdf.Rect(s["bbox"]) for b in sayfa.get_text("dict", flags=0)["blocks"] for s in b.get("lines", ())
            if s["dir"][0] <= 0.999]


def _bant_bul(ogeler, alttaki, ust, kayma, sinir, ekler):
    """(üst, alt, kayma): aşağı kayacak yatay şerit; kaydırılamıyorsa None"""
    def kesiyor(y):
        return any(o.y0 < y - 0.6 and o.y1 > y + 0.6 for o in ogeler)
    if kesiyor(ust):
        return None
    alt = None
    for o in sorted(alttaki, key=lambda o: o.y0):
        if alt is not None and o.y0 - alt >= kayma + 6:
            break
        alt = max(alt or 0, o.y1)
    else:
        if alt is None or alt + kayma > max(sinir, 0):
            return None
    alt = -(-(alt + 1.5) * _KAT // 1) / _KAT
    if kesiyor(alt) or any(e.y1 > ust and e.y0 < alt for e in ekler):
        return None
    return ust, alt, kayma


def _bandi_kaydir(doc, satirlar, benim, bant):
    """Şerit, resme çevrilmeden aşağı taşınır. Şeritte ve kalan sayfada öteki bölümün yazısı ya da resmi gizli kalmaz."""
    ust, alt, kayma = bant
    kalan = [s for s in satirlar if id(s) not in benim]
    icte = [s for s in kalan if ust < s.taban - 0.3 * s.punto < alt]
    dista = [s for s in kalan if s not in icte]
    with pymupdf.open("pdf", doc.tobytes()) as kopya:
        k, r = kopya[0], kopya[0].rect
        _satirlari_sil(k, dista)
        _cizimleri_sil(k, [(r.x0, r.y0, r.x1, ust), (r.x0, alt, r.x1, r.y1)], resim=True)
        sayfa = doc[0]
        baglar = [b for b in sayfa.get_links() if ust < (b["from"].y0 + b["from"].y1) / 2 < alt]
        _satirlari_sil(sayfa, icte)
        _cizimleri_sil(sayfa, [(r.x0, ust, r.x1, alt)], resim=True)
        kutu = pymupdf.Rect(r.x0, ust, r.x1, alt)
        sayfa.show_pdf_page(kutu + (0, kayma, 0, kayma), kopya, 0, clip=kutu)
        kalan_bag = [b["xref"] for b in sayfa.get_links()]
        for b in baglar:
            if b["xref"] in kalan_bag:
                sayfa.delete_link(b)
            b["from"] = b["from"] + (0, kayma, 0, kayma)
            sayfa.insert_link({a: v for a, v in b.items() if a not in ("xref", "id")})
