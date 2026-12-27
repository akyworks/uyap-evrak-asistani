"""Telefonla çekilmiş evrak: kâğıdın köşelerini bulma, eğriliği düzeltme ve gölgeyi giderme."""
import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageMath, ImageOps

from .goruntu import gri_mi, siyah_beyaz

RENKLI, BELGE, SIYAH_BEYAZ = "renkli", "belge", "sb"
TAMAMI = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))       # sol üst, sağ üst, sağ alt, sol alt
_A4 = 297 / 210
_EN_COK_DPI = 300


def _alan(k):
    return abs(sum(k[i][0] * k[(i + 1) % 4][1] - k[(i + 1) % 4][0] * k[i][1] for i in range(4))) / 2


def _otsu(img):
    h, toplam = img.histogram(), img.width * img.height
    genel = sum(i * n for i, n in enumerate(h))
    en_iyi, esik, w, t = 0, 128, 0, 0
    for i, n in enumerate(h):
        w += n
        t += i * n
        if 0 < w < toplam:
            fark = w * (toplam - w) * (t / w - (genel - t) / (toplam - w)) ** 2
            if fark > en_iyi:
                en_iyi, esik = fark, i
    return esik


def _en_buyuk_oge(maske):
    """Beyaz bölgelerin en büyüğünün noktaları"""
    en, boy = maske.size
    veri, en_buyuk = bytearray(maske.tobytes()), []
    for bas in range(len(veri)):
        if not veri[bas]:
            continue
        veri[bas], yigin, oge = 0, [bas], []
        while yigin:
            n = yigin.pop()
            oge.append(n)
            x = n % en
            for k, uygun in ((n - 1, x > 0), (n + 1, x < en - 1), (n - en, n >= en), (n + en, n < en * (boy - 1))):
                if uygun and veri[k]:
                    veri[k] = 0
                    yigin.append(k)
        if len(oge) > len(en_buyuk):
            en_buyuk = oge
    return [(n % en, n // en) for n in en_buyuk]


def _uc_noktalar(oge):
    return (min(oge, key=lambda n: n[0] + n[1]), max(oge, key=lambda n: n[0] - n[1]),
            max(oge, key=lambda n: n[0] + n[1]), min(oge, key=lambda n: n[0] - n[1]))


def _kenarlara_oturt(kose, oge):
    """Kaba köşeleri, kâğıdın dört kenarına uydurulan doğruların kesişimine taşır"""
    dogrular = []
    for i in range(4):
        (ax, ay), (bx, by) = kose[i], kose[(i + 1) % 4]
        boy = math.dist((ax, ay), (bx, by))
        if boy < 10:
            return kose
        ux, uy = (bx - ax) / boy, (by - ay) / boy
        dis = {}                                    # kenar boyunca her adımda en dıştaki nokta
        for x, y in oge:
            t, d = (x - ax) * ux + (y - ay) * uy, (x - ax) * uy - (y - ay) * ux
            if 0.08 * boy < t < 0.92 * boy and d > dis.get(int(t), (0, -0.08 * boy))[1]:
                dis[int(t)] = t, d
        n = list(dis.values())
        if len(n) < 5:
            return kose
        yari = len(n) // 2
        n.sort()
        egimler = sorted((b[1] - a[1]) / (b[0] - a[0]) for a, b in zip(n, n[yari:]) if b[0] > a[0])
        egim = egimler[len(egimler) // 2]
        sabit = sorted(d - egim * t for t, d in n)[yari] - 0.7          # kenar çizgisi sayfaya girmesin
        dogrular.append(((ax + uy * sabit, ay - ux * sabit), (ux + uy * egim, uy - ux * egim)))
    yeni = []
    for i in range(4):
        (px, py), (dx, dy) = dogrular[i - 1]
        (qx, qy), (ex, ey) = dogrular[i]
        b = dx * ey - dy * ex
        if abs(b) < 0.1:
            return kose
        t = ((qx - px) * ey - (qy - py) * ex) / b
        yeni.append((px + dx * t, py + dy * t))
    return yeni if all(math.dist(a, b) < 25 for a, b in zip(kose, yeni)) else kose


def _maskeler(img):
    """Kâğıt olabilecek bölgeler: aydınlığa göre ve kenar izine göre (açık renk masa, gölge)"""
    k, y, m = img.split()
    aydinlik = ImageChops.darker(ImageChops.darker(k, y), m).filter(ImageFilter.MedianFilter(5))   # beyaz kâğıtta üçü de yüksek
    orta = _otsu(aydinlik)
    for esik in (orta - 30, orta - 15, orta, orta + 15, orta + 30):
        maske = aydinlik.point(lambda v, e=esik: 255 if v > e else 0)
        maske = maske.filter(ImageFilter.MinFilter(5)).filter(ImageFilter.MaxFilter(5))       # ince köprüler kopar
        yield maske.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.MinFilter(5))         # yazı boşlukları kapanır
    ust, alt = aydinlik.filter(ImageFilter.MaxFilter(3)), aydinlik.filter(ImageFilter.MinFilter(3))
    for oran in (6, 10, 16):                  # kenar: komşular arası göreli fark (%)
        kenar = ImageMath.lambda_eval(lambda a, o=oran: a["convert"]((a["u"] - a["a"]) * 100 > a["u"] * o, "L"), u=ust, a=alt)
        cerceve = ImageOps.expand(kenar.point(lambda v: 255 if v else 0), 1, 0)
        ImageDraw.floodfill(cerceve, (0, 0), 128)   # dışarıdan kenara kadar olan her yer masa
        maske = cerceve.point(lambda v: 0 if v == 128 else 255).crop((1, 1, img.width + 1, img.height + 1))
        yield maske.filter(ImageFilter.MinFilter(7)).filter(ImageFilter.MaxFilter(5))


def koseleri_bul(img):
    """Kâğıdın köşeleri, görüntüye oranla (0..1); güvenilir bulunamazsa None."""
    kucuk = img.convert("RGB")
    kucuk.thumbnail((300, 300))
    en, boy = kucuk.size
    en_iyi, puan = None, 0
    for maske in _maskeler(kucuk):
        oge = _en_buyuk_oge(maske)
        if len(oge) < 0.15 * en * boy:
            continue
        kose = _kenarlara_oturt(_uc_noktalar(oge), oge)
        alan = _alan(kose)
        if not 0.15 * en * boy < alan < 0.97 * en * boy:
            continue
        doluluk = min(len(oge), alan) / max(len(oge), alan)
        if doluluk > 0.93 and doluluk ** 4 * alan ** 0.25 > puan:
            en_iyi, puan = kose, doluluk ** 4 * alan ** 0.25
    if not en_iyi:
        return None
    oranli = tuple((min(1.0, max(0.0, (x + 0.5) / en)), min(1.0, max(0.0, (y + 0.5) / boy))) for x, y in en_iyi)
    return oranli if gecerli_mi(oranli) else None


def gecerli_mi(koseler) -> bool:
    """Köşeler sırasıyla dışbükey bir dörtgen oluşturuyor mu?"""
    yonler = []
    for i in range(4):
        a, b, c = koseler[i], koseler[(i + 1) % 4], koseler[(i + 2) % 4]
        yonler.append((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0]))
    return min(yonler) > 0 and _alan(koseler) > 0.01


def _katsayilar(hedef, kaynak):
    """Hedefteki noktayı kaynağa götüren perspektif dönüşümünün 8 katsayısı"""
    s = []
    for (x, y), (u, v) in zip(hedef, kaynak):
        s.append([x, y, 1, 0, 0, 0, -u * x, -u * y, u])
        s.append([0, 0, 0, x, y, 1, -v * x, -v * y, v])
    for i in range(8):
        p = max(range(i, 8), key=lambda r: abs(s[r][i]))
        s[i], s[p] = s[p], s[i]
        s[i] = [d / s[i][i] for d in s[i]]
        for r in range(8):
            if r != i:
                s[r] = [a - s[r][i] * b for a, b in zip(s[r], s[i])]
    return [satir[8] for satir in s]


def _golgesiz(kanal):
    """Zemin aydınlığını yazıdan ayırıp eşitler"""
    kucuk = kanal.copy()
    kucuk.thumbnail((160, 160))
    # Kapama: yazı, mühür gibi dar koyu alanlar zemine dolar; sayfanın geniş gölgesi kalır
    zemin = kucuk.filter(ImageFilter.MaxFilter(27)).filter(ImageFilter.MinFilter(27)).filter(ImageFilter.GaussianBlur(3))
    zemin = zemin.resize(kanal.size, Image.Resampling.BICUBIC)
    esit = ImageMath.lambda_eval(lambda a: a["convert"](a["min"](a["k"] * 262 / a["max"](a["z"], 1), 255), "L"),
                                 k=kanal, z=zemin)
    return esit.point(lambda v: max(0, min(255, round((v - 25) * 255 / 215))))


def duzelt(img, koseler=TAMAMI, kip=BELGE):
    """(görüntü, dpi). Köşeler arasındaki alan düz ve dik bir sayfa olur."""
    p = [(x * img.width, y * img.height) for x, y in koseler]
    en = max(math.dist(p[0], p[1]), math.dist(p[3], p[2]))
    boy = max(math.dist(p[0], p[3]), math.dist(p[1], p[2]))
    if koseler != TAMAMI:                   # A4'e yakınsa tam A4 oranı; perspektif boyu kısaltmış olabilir
        if 1.1 < boy / en < 1.65:
            boy = en * _A4
        elif 1.1 < en / boy < 1.65:
            en = boy * _A4
    en, boy = max(8, round(en)), max(8, round(boy))
    if img.mode != "L":
        img = img.convert("RGB")
    if koseler != TAMAMI:
        k = _katsayilar(((0, 0), (en, 0), (en, boy), (0, boy)), p)
        img = img.transform((en, boy), Image.Transform.PERSPECTIVE, k, Image.Resampling.BICUBIC, fillcolor="white")
    dpi = min(img.size) / (210 / 25.4)
    if dpi > _EN_COK_DPI:
        img = ImageOps.scale(img, _EN_COK_DPI / dpi, Image.Resampling.LANCZOS)
        dpi = _EN_COK_DPI
    if kip != RENKLI:
        img = Image.merge(img.mode, [_golgesiz(c) for c in img.split()])
        if img.mode == "RGB" and gri_mi(img):
            img = img.convert("L")
    if kip == SIYAH_BEYAZ:
        img = siyah_beyaz(img.convert("L"), 170)
    return img, float(max(72, round(dpi)))
