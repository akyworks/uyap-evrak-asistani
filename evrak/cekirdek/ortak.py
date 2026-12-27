"""Bütün işlemlerin paylaştığı yardımcılar: hata türü, güvenli açma ve kaydetme, sayfa aralığı, yazı tipi."""
import os
import re
import sys
import tempfile

import pymupdf

IS_MAC = sys.platform == "darwin"
if os.name != "nt":
    _MASKE = os.umask(0)            # bir kez okunur: başka iş parçacığı bu arada dosya oluşturmasın
    os.umask(_MASKE)

PDF_UZANTILARI = (".pdf",)
TIFF_UZANTILARI = (".tif", ".tiff")
GORSEL_UZANTILARI = (".jpg", ".jpeg", ".png", ".webp", ".bmp") + TIFF_UZANTILARI
BELGE_UZANTILARI = (".udf", ".docx")
DESTEKLENEN_UZANTILAR = PDF_UZANTILARI + GORSEL_UZANTILARI + BELGE_UZANTILARI
ESKI_WORD = ".doc"          # listeye .docx kopyası girer
EKLENEN_UZANTILAR = DESTEKLENEN_UZANTILAR + (ESKI_WORD,)


class IslemHatasi(Exception):
    """Metni kullanıcıya olduğu gibi gösterilebilecek hata."""


class IptalEdildi(Exception):
    """Kullanıcı işlemi durdurdu. İlerleme bildirimini alan işlev bunu fırlatarak işlemi keser."""


def uzanti(yol: str) -> str:
    return os.path.splitext(yol)[1].lower()


def ilerleme_yok(yapilan: int, toplam: int) -> None:
    """Varsayılan ilerleme bildirimi: hiçbir şey yapmaz."""


def kaynak_yolu(ad: str) -> str:
    """Programla birlikte dağıtılan dosyanın yolu (paketlenmiş ya da kaynak koddan çalışırken)."""
    kok = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return os.path.join(kok, ad)


def uygulama_komutu() -> list:
    """Programın kendisini alt süreç olarak başlatan komut."""
    return [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "evrak"]


# ------------------------------------------------------------------ dosya güvenliği

def ayni_dosya(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        def sade(y):
            return os.path.normcase(os.path.realpath(y))
        return sade(a) == sade(b)


def hedefi_denetle(hedef: str, kaynaklar) -> None:
    """Kaynak evrakın üzerine yazılmasını engeller."""
    for k in kaynaklar:
        if ayni_dosya(k, hedef):
            raise IslemHatasi(f"“{os.path.basename(k)}” kaynak evrakın kendisi. Üzerine yazılamaz; "
                              "lütfen farklı bir ad seçin.")


def dosyaya_yaz(hedef: str, yazici) -> None:
    """yazici(gecici_yol) ile önce geçici dosyaya yazar, başarılı olursa hedefe taşır.
    Böylece yarıda kalan işlem bozuk dosya bırakmaz ve eski dosyayı silmez."""
    klasor = os.path.dirname(os.path.abspath(hedef))
    try:
        fd, gecici = tempfile.mkstemp(prefix=".evrak-", suffix=uzanti(hedef), dir=klasor)
    except OSError:
        raise IslemHatasi(f"Bu klasöre dosya kaydedilemiyor:\n{klasor}")
    os.close(fd)
    try:
        yazici(gecici)
        if os.name != "nt":
            os.chmod(gecici, 0o666 & ~_MASKE)    # mkstemp dosyayı yalnızca sahibine açar
        try:
            os.replace(gecici, hedef)
        except PermissionError:
            raise IslemHatasi(f"“{os.path.basename(hedef)}” başka bir programda açık olabilir. "
                              "Kapatıp yeniden deneyin.")
    finally:
        if os.path.exists(gecici):
            os.remove(gecici)


def bos_ad(klasor: str, ad: str) -> str:
    """Klasörde aynı adlı dosya varsa ' (2)', ' (3)' ekler; var olan dosyanın üzerine yazılmaz."""
    kok, uz = os.path.splitext(ad)
    yol, n = os.path.join(klasor, ad), 2
    while os.path.exists(yol):
        yol, n = os.path.join(klasor, f"{kok} ({n}){uz}"), n + 1
    return yol


_sifreler = {}          # yol → kullanıcının bu oturumda girdiği şifre; diske yazılmaz


def _kilidi_ac(doc, yol, sifre=None) -> bool:
    return not doc.needs_pass or bool(doc.authenticate(_sifreler.get(os.path.abspath(yol), "") if sifre is None else sifre))


def sifre_gerekli(yol: str) -> bool:
    """PDF, bu oturumda girilmemiş bir şifre istiyor mu? Bozuk dosyada False; hatayı asıl işlem bildirir."""
    if uzanti(yol) not in PDF_UZANTILARI:
        return False
    try:
        with pymupdf.open(yol) as doc:
            return not _kilidi_ac(doc, yol)
    except Exception:
        return False


def sifreli_mi(yol: str) -> bool:
    """Şifresi girilmiş olsa da dosyanın kendisi şifreli mi?
    Dosya ayrıca açılır: needs_pass, açılmış bir belgede sorulursa belgeyi yeniden kilitler ve sayfalar boş kaydedilir."""
    with pymupdf.open(yol) as doc:
        return bool(doc.needs_pass)


def sifreyi_dene(yol: str, sifre: str) -> bool:
    """Doğruysa oturum boyunca hatırlar"""
    with pymupdf.open(yol) as doc:
        dogru = _kilidi_ac(doc, yol, sifre)
    if dogru:
        _sifreler[os.path.abspath(yol)] = sifre
    return dogru


def pdf_ac(yol: str) -> pymupdf.Document:
    ad = os.path.basename(yol)
    try:
        doc = pymupdf.open(yol)
    except Exception:
        raise IslemHatasi(f"“{ad}” açılamadı. Dosya bozuk olabilir ya da gerçek bir PDF değildir.")
    if not _kilidi_ac(doc, yol):
        doc.close()
        raise IslemHatasi(f"“{ad}” şifreli. Açmak için şifresini girin.")
    if len(doc) == 0:
        doc.close()
        raise IslemHatasi(f"“{ad}” içinde sayfa bulunamadı.")
    return doc


def pdf_kaydet(doc: pymupdf.Document, hedef: str, **secenekler) -> None:
    ayar = {"garbage": 4, "deflate": True, **secenekler}
    dosyaya_yaz(hedef, lambda gecici: doc.save(gecici, **ayar))


def harfleri_duzelt(doc):
    """Bazı yazı tiplerinde boşluk ve tire, kopyalanınca görünmeyen benzerine dönüşüyor; arama ve kopyalama bozulmasın."""
    for x in range(1, doc.xref_length()):
        tur, deger = doc.xref_get_key(x, "ToUnicode")
        if tur != "xref":
            continue
        no = int(deger.split()[0])
        if not 0 < no < doc.xref_length():
            continue                    # bozuk PDF: olmayan nesneyi gösteriyor
        eski = yeni = doc.xref_stream(no) or b""
        for yanlis, dogru in ((b"00a0", b"0020"), (b"00ad", b"002d")):
            if not re.search(rb"> *<" + dogru + b">", yeni, re.I):
                yeni = re.sub(rb"(<[0-9a-f]{4}> *)<" + yanlis + rb">(?=\s*\n)", rb"\1<" + dogru + b">", yeni, flags=re.I)
        if yeni != eski:
            doc.update_stream(no, yeni)


# ------------------------------------------------------------------ sayfa aralığı

def sayfa_araligi_ayristir(metin: str, toplam_sayfa: int) -> list:
    """'1-3, 7, 10-' → [0, 1, 2, 6, 9, ...]. Boş metin bütün sayfalar demektir."""
    parcalar = [p.strip() for p in re.split(r"[,;]", metin or "") if p.strip()]
    if not parcalar:
        return list(range(toplam_sayfa))
    secilenler = set()
    for p in parcalar:
        m = re.fullmatch(r"(\d+)(?:\s*[-–—]\s*(\d*))?", p, re.ASCII)
        if not m:
            raise IslemHatasi(f"“{p}” anlaşılamadı. Sayfaları “1-3, 5” biçiminde yazın.")
        bas = int(m.group(1))
        son = bas if m.group(2) is None else int(m.group(2) or toplam_sayfa)
        if bas < 1 or max(bas, son) > toplam_sayfa:
            raise IslemHatasi(f"“{p}” belgede yok. Belge {toplam_sayfa} sayfa.")
        if bas > son:
            raise IslemHatasi(f"“{p}” ters yazılmış. Küçük sayfa numarası önce gelmeli.")
        secilenler.update(range(bas - 1, son))
    return sorted(secilenler)


# ------------------------------------------------------------------ yazı tipi ve kimlik no

def _font_bul(*adlar):
    windir = os.environ.get("WINDIR", "C:\\Windows")
    for ad in adlar:
        yol = ad if ad.startswith("/") else os.path.join(windir, "Fonts", ad)
        if os.path.exists(yol):
            return yol
    return None


FONT_YOLU = _font_bul("arial.ttf", "calibri.ttf", "segoeui.ttf",
                      "/System/Library/Fonts/Supplemental/Arial.ttf", "/Library/Fonts/Arial.ttf",
                      "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Helvetica.ttc")
KALIN_FONT_YOLU = _font_bul("arialbd.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
                            "/Library/Fonts/Arial Bold.ttf",
                            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf") or FONT_YOLU


def font(ad: str, kalin: bool = False):
    """(ölçüm için Font, sayfaya yazarken verilecek parametreler)"""
    yol = KALIN_FONT_YOLU if kalin else FONT_YOLU
    if yol:
        return pymupdf.Font(fontfile=yol), {"fontfile": yol, "fontname": ad}
    return pymupdf.Font("helv"), {"fontname": "helv"}


def tc_kimlik_dogrula(tc_no: str) -> bool:
    if not re.fullmatch(r"[1-9][0-9]{10}", tc_no):
        return False
    b = [int(ch) for ch in tc_no]
    return (sum(b[0:9:2]) * 7 - sum(b[1:8:2])) % 10 == b[9] and sum(b[:10]) % 10 == b[10]
