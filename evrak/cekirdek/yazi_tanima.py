"""Sayfadaki kelimeler ve yerleri: önce PDF'in kendi yazısı, taranmış sayfada yazı tanıma (OCR).

Yazı tanıma motoru pymupdf'in içindedir; ayrıca program kurulmaz, yalnızca Türkçe dil dosyası gerekir.
Motor çalışırken programı kilitlediği için her sayfa ayrı bir alt süreçte okunur."""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import NamedTuple

import pymupdf
from PIL import Image

from . import goruntu
from .ortak import PDF_UZANTILARI, IslemHatasi, ilerleme_yok, kaynak_yolu, pdf_ac, uygulama_komutu, uzanti

DIL = "tur"


class Kelime(NamedTuple):
    metin: str
    x0: float
    y0: float
    x1: float
    y1: float
    satir: tuple        # (öbek, satır)


def dil_klasoru() -> str:
    """Türkçe dil dosyasının klasörü; yoksa boş"""
    klasor = kaynak_yolu("tessdata")
    return klasor if os.path.isfile(os.path.join(klasor, DIL + ".traineddata")) else ""


def tanima_var() -> bool:
    return bool(dil_klasoru())


# ------------------------------------------------------------------ alt süreç

def alt_surec(resim, sonuc, klasor) -> int:
    """Alt süreçte çalışır: resimdeki kelimeleri JSON olarak yazar."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.Pixmap(resim))      # gri görüntüde motor hatasız ama boş döner
    pix.set_dpi(300, 300)
    sonuc = os.path.abspath(sonuc)
    os.chdir(klasor)        # Windows'ta motor, yolunda Türkçe harf olan klasördeki dil dosyasını açamıyor
    pdf = pix.pdfocr_tobytes(language=DIL, tessdata=".")
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        kat = pix.width / doc[0].rect.width
        kelimeler = [(w[4], w[0] * kat, w[1] * kat, w[2] * kat, w[3] * kat, (w[5], w[6]))
                     for w in doc[0].get_text("words")]
    with open(sonuc, "w", encoding="utf-8") as f:
        json.dump(kelimeler, f)
    return 0


def tani(img, dpi, durdur=lambda: False) -> list:
    """Görüntüdeki kelimeler. durdur() True dönerse alt süreç kesilir ve boş liste döner."""
    klasor = dil_klasoru()
    if not klasor:
        raise IslemHatasi("Taranmış sayfadaki yazıyı okumak için gereken dil dosyası bulunamadı.")
    kat = 300 / dpi if dpi < 200 or dpi > 400 else 1        # motor 300 dpi civarında en iyi okur
    girdi = img.convert("L")
    if kat != 1:
        girdi = girdi.resize((max(1, round(img.width * kat)), max(1, round(img.height * kat))),
                             Image.Resampling.LANCZOS)
    with tempfile.TemporaryDirectory(prefix="evrak-ocr-") as g:
        resim, sonuc = os.path.join(g, "sayfa.png"), os.path.join(g, "sonuc.json")
        girdi.save(resim, compress_level=1)
        ek = {"creationflags": 0x08004000} if os.name == "nt" else {}       # penceresiz, düşük öncelik
        ortam = {**os.environ, "OMP_THREAD_LIMIT": "2"}
        if not getattr(sys, "frozen", False):
            ortam["PYTHONPATH"] = kaynak_yolu("")
        s = subprocess.Popen(uygulama_komutu() + ["--yazi-tani", resim, sonuc, klasor], env=ortam,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **ek)
        son = time.time() + 300
        while s.poll() is None:
            if durdur() or time.time() > son:
                s.kill()
                s.wait()
                if durdur():
                    return []
                break
            time.sleep(0.03)
        if s.returncode or not os.path.exists(sonuc):
            raise IslemHatasi("Sayfadaki yazı okunamadı.")
        with open(sonuc, encoding="utf-8") as f:
            return [Kelime(m, x0 / kat, y0 / kat, x1 / kat, y1 / kat, tuple(st))
                    for m, x0, y0, x1, y1, st in json.load(f)]


# ------------------------------------------------------------------ sayfanın kelimeleri

def pdf_kelimeleri(yol, kare, dpi, donus=0) -> list:
    """PDF'in kendi yazısı, sayfa görüntüsünün koordinatlarında. Yazı yoksa boş liste."""
    with goruntu._kilit, pdf_ac(yol) as doc:
        sayfa = doc[kare]
        kat = dpi / 72
        en, boy = sayfa.rect.width * kat, sayfa.rect.height * kat
        m = sayfa.rotation_matrix * pymupdf.Matrix(kat, kat)
        m *= {0: pymupdf.Matrix(1, 1), 90: pymupdf.Matrix(0, 1, -1, 0, boy, 0),
              180: pymupdf.Matrix(-1, 0, 0, -1, en, boy), 270: pymupdf.Matrix(0, -1, 1, 0, 0, en)}[donus % 360]
        return [Kelime(w[4], *(pymupdf.Rect(w[:4]) * m), (w[5], w[6])) for w in sayfa.get_text("words")]


def yazisi_var(yol, kare) -> bool:
    if uzanti(yol) not in PDF_UZANTILARI:
        return False
    with goruntu._kilit, pdf_ac(yol) as doc:
        return bool(doc[kare].get_text().strip())


def sayfa_kelimeleri(s, donus, durdur=lambda: False):
    """Sayfanın kelimeleri; taranmış sayfada dil dosyası yoksa None (okunamadı)."""
    img, dpi = goruntu.sayfa_yukle(s.kaynak, s.kare)
    if uzanti(s.kaynak) in PDF_UZANTILARI:
        kelimeler = pdf_kelimeleri(s.kaynak, s.kare, dpi, donus)
        if kelimeler:
            return kelimeler
    if not tanima_var():
        return None
    return tani(goruntu.dondur(img, donus), dpi, durdur)


def kutudaki_metin(kelimeler, kutu) -> str:
    """Ortası kutunun içinde kalan kelimeler, satırlarıyla"""
    x0, y0, x1, y1 = kutu
    satirlar = {}
    for k in kelimeler:
        if x0 <= (k.x0 + k.x1) / 2 <= x1 and y0 <= (k.y0 + k.y1) / 2 <= y1:
            satirlar.setdefault(k.satir, []).append(k.metin)
    return "\n".join(" ".join(s) for s in satirlar.values())


def alinti(metin, belge, sayfa) -> str:
    """Tek paragraf hâlinde, kaynağıyla: “…” (Bilirkişi raporu, s. 12)"""
    metin = re.sub(r"(?<=[^\W\d_])[-\xad]\n(?=[a-zçğıöşü])", "", metin.strip())      # satır sonunda bölünmüş kelime
    metin = " ".join(metin.split()).replace("“", "‘").replace("”", "’")
    return f"“{metin}” ({' '.join(belge.replace('_', ' ').split())}, s. {sayfa})"


def satir_kutulari(kelimeler, kutu) -> list:
    """Kutunun değdiği kelimeleri örten, satır başına bir kutu"""
    x0, y0, x1, y1 = kutu
    satirlar = {}
    for k in kelimeler:
        if k.x0 < x1 and k.x1 > x0 and y0 <= (k.y0 + k.y1) / 2 <= y1:
            e = satirlar.get(k.satir, k[1:5])
            satirlar[k.satir] = min(e[0], k.x0), min(e[1], k.y0), max(e[2], k.x1), max(e[3], k.y1)
    return list(satirlar.values())


# ------------------------------------------------------------------ arama

_KUCUK = str.maketrans({"I": "ı", "İ": "i"})
_SADE = str.maketrans("çğıöşüâîû", "cgiosuaiu")


def sade(metin) -> str:
    """Türkçe harf farkı ve noktalama aramayı bozmasın"""
    return re.sub(r"[^\w]+", "", metin.translate(_KUCUK).lower().translate(_SADE))


def ara(kelimeler, sorgu) -> list:
    """Her eşleşme, satır başına bir kutu (x0, y0, x1, y1) içeren listedir."""
    aranan = [t for t in map(sade, sorgu.split()) if t]
    if not aranan:
        return []
    kelimeler = [k for k in kelimeler if sade(k.metin)]
    duz, n, sonuc = [sade(k.metin) for k in kelimeler], len(aranan), []
    for i in range(len(duz) - n + 1):
        if n == 1:
            uyar = aranan[0] in duz[i]
        else:
            uyar = (duz[i].endswith(aranan[0]) and duz[i + n - 1].startswith(aranan[-1])
                    and duz[i + 1:i + n - 1] == aranan[1:-1])
        if uyar:
            kutular = {}
            for k in kelimeler[i:i + n]:
                x0, y0, x1, y1 = kutular.get(k.satir, k[1:5])
                kutular[k.satir] = min(x0, k.x0), min(y0, k.y0), max(x1, k.x1), max(y1, k.y1)
            sonuc.append(list(kutular.values()))
    return sonuc


# ------------------------------------------------------------------ sayfa yönü

# Türkçede sık geçen harf ikilileri; ters duran yazıdan çıkan anlamsız kelimelerde seyrektir
_IKILI = frozenset(
    "ab ac ad ah ak al am an ap ar as at av ay az aç ağ aş ba be bi bo bu ca ce ci co cı da de df di do dö dü "
    "dı ed ek el em en er es et ev ey eç eğ eş fa fi ge gi gr gu gö ha ic ik il im in ip ir is it iy iz iç iğ "
    "iş ka ke ki kl ko kr kt ku kı la ld le lg li ll lm lt lu lü lı ma me mi ml mo mı na nc nd ne ni nl nm nt "
    "nu nü nı od ok ol on or os ot pa pd pe pl ra rd re ri rk rl rm ro rs rt ru rü rı sa se si so st sy sö sü "
    "sı ta te ti tl to tr tu tü tı ud ul um un ur ut uy va ve vr ya ye yf yg yi yl yo yı za ze zl zı ça çe çi "
    "çı ön ör öz ük ül üm ün ür üz üş ği ğı ık ıl ım ın ır ıs ıy ız ığ ış şa şi şl şt şı".split())


def _puan(kelimeler):
    """(Türkçeye benzeyen kelimelerdeki harf sayısı, bunun bütün yazıya oranı)"""
    iyi = toplam = 0
    for k in kelimeler:
        ham = k.metin.strip(".,;:()'\"-“”’")
        m = ham.translate(_KUCUK).lower()
        if len(m) < 3:
            continue
        toplam += len(m)
        duzgun = m.isalpha() and len(set(m)) > 2 and (ham.isupper() or ham[1:] == ham[1:].lower())
        if duzgun and sum(m[i:i + 2] in _IKILI for i in range(len(m) - 1)) >= 0.75 * (len(m) - 1):
            iyi += len(m)
    return iyi, iyi / toplam if toplam else 0


# Bilgisayarı kilitlememek için aynı anda çalışan okuma sayısı; her okuma iki çekirdeğe kadar kullanır
ES_ZAMANLI = max(1, min(4, (os.cpu_count() or 2) // 2))
_sira = threading.BoundedSemaphore(ES_ZAMANLI)
SERIT = 0.3


def _yogun_serit(img):
    """Sayfanın en çok yazı bulunan yatay şeridi"""
    boy = max(1, round(img.height * SERIT))
    satir = img.convert("L").resize((1, 100), Image.Resampling.BOX).tobytes()
    n = round(100 * SERIT)
    bas = min(range(100 - n + 1), key=lambda i: (sum(satir[i:i + n]), abs(i - (100 - n) / 2)))
    ust = min(img.height - boy, round(img.height * bas / 100))
    return img.crop((0, ust, img.width, ust + boy))


def _yon_puani(img, derece, dpi, serit, durdur):
    with _sira:
        if durdur():
            return 0, 0
        cevrik = goruntu.dondur(img, derece)
        return _puan(tani(_yogun_serit(cevrik) if serit else cevrik, dpi, durdur))


def anlamsiz(kelimeler) -> bool:
    """Okunanların çoğu Türkçeye benzemiyor mu? Sayfa yan ya da ters duruyor olabilir."""
    return _puan(kelimeler)[1] < 0.35


def _net(puan):
    """Yan duran yazıdan da tesadüfen birkaç düzgün kelime çıkabilir; ancak çok net okumada erken durulur"""
    return puan[0] >= 150 and puan[1] >= 0.7


def yon_bul(img, dpi, durdur=lambda: False, once=0) -> int:
    """Sayfayı düz okumak için gereken saat yönü dönüş; emin olunamazsa 0.
    once: ilk denenecek yön (önceki sayfanınki). Önce sayfanın bir şeridi okunur, net değilse tamamı."""
    def oku(yonler, serit):
        with ThreadPoolExecutor(len(yonler)) as havuz:
            return dict(zip(yonler, havuz.map(lambda d: _yon_puani(img, d, dpi, serit, durdur), yonler)))

    puan = oku([once], True)
    if durdur():
        return 0
    if _net(puan[once]):
        return once
    puan |= oku([d for d in (0, 180, 90, 270) if d != once], True)
    if durdur():
        return 0
    sirali = sorted(puan, key=puan.get, reverse=True)
    if _net(puan[sirali[0]]):
        return sirali[0]
    puan = oku(sirali[:1], False)               # tam sayfa: önce şeritte en iyi görünen yön
    if _net(puan[sirali[0]]):
        return sirali[0]
    puan |= oku(sirali[1:], False)
    if durdur():
        return 0
    ilk, ikinci = sorted(puan, key=puan.get, reverse=True)[:2]
    iyi, oran = puan[ilk]
    if _net(puan[ilk]):
        return ilk
    return ilk if iyi >= 40 and oran >= 0.35 and iyi > 2 * puan[ikinci][0] else 0


def yonleri_bul(sayfalar, ilerleme=ilerleme_yok) -> dict:
    """[(sayfa, dönüş)] için {sayfa kimliği: gereken dönüş}. Birkaç sayfa birlikte okunur; ilerleme()
    iptal ederse süren okumalar da hemen kesilir."""
    dur, son_yon, sonuc = threading.Event(), [0], {}

    def bak(s, donus):
        if dur.is_set():
            return 0
        try:
            img, dpi = goruntu.sayfa_yukle(s.kaynak, s.kare)
            img = goruntu.dondur(img.convert("L"), donus)           # renkli hâli bellekte kalmasın
            derece = yon_bul(img, dpi, dur.is_set, son_yon[0])
        except BaseException:
            dur.set()                           # öteki okumalar boşuna sürmesin
            raise
        son_yon[0] = derece                     # aynı evrakın sayfaları çoğunlukla aynı yönde taranır
        return derece

    ilerleme(0, len(sayfalar))
    havuz = ThreadPoolExecutor(ES_ZAMANLI)
    try:
        isler = {havuz.submit(bak, s, donus): s for s, donus in sayfalar}
        kalan = set(isler)
        while kalan:
            biten, kalan = wait(kalan, timeout=0.1, return_when=FIRST_COMPLETED)
            for i in biten:
                if i.result():
                    sonuc[isler[i].kimlik] = i.result()
            ilerleme(len(sayfalar) - len(kalan), len(sayfalar))
    finally:
        dur.set()
        havuz.shutdown(cancel_futures=True)
    return sonuc
