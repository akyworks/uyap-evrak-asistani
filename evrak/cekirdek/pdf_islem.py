"""PDF işlemleri: birleştirme, sıkıştırma, bölme, döndürme, boş sayfa temizleme, kaşe ve filigran."""
import contextlib
import datetime
import io
import os

import pymupdf
from PIL import Image, ImageOps

from .ortak import (GORSEL_UZANTILARI, PDF_UZANTILARI, IslemHatasi, bos_ad, dosyaya_yaz, font, hedefi_denetle,
                    ilerleme_yok, pdf_ac, pdf_kaydet, uzanti)

Image.MAX_IMAGE_PIXELS = None      # UYAP taramaları çok büyük olabilir

AKILLI, AGRESIF = "akilli", "agresif"
MB = 1024 * 1024


def _mb(yol):
    return os.path.getsize(yol) / MB


def _kopyala(kaynak, hedef, sayfalar):
    """Verilen sayfaları sırayla kopyalar; ardışık sayfalar tek seferde aktarılır (ortak yazı tipleri bir kez girer)."""
    i = 0
    while i < len(sayfalar):
        j = i
        while j + 1 < len(sayfalar) and sayfalar[j + 1] == sayfalar[j] + 1:
            j += 1
        hedef.insert_pdf(kaynak, from_page=sayfalar[i], to_page=sayfalar[j])
        i = j + 1


def _resme_cevir(kaynak, hedef, kalite, bildir=None):
    for i, sayfa in enumerate(kaynak):
        veri = sayfa.get_pixmap(dpi=150).pil_tobytes(format="JPEG", quality=kalite, optimize=True)
        yeni = hedef.new_page(width=sayfa.rect.width, height=sayfa.rect.height)
        yeni.insert_image(yeni.rect, stream=veri)
        if bildir:
            bildir(i + 1)


# ------------------------------------------------------------------ görünen sayfaya yazma

def _gorunen_kutu(sayfa, kutu):
    """Sayfa yan çevrilmişse, ekranda görünen yere denk gelen ham koordinatı verir."""
    return (kutu * sayfa.derotation_matrix).normalize()


def _kutuya_yaz(sayfa, kutu, metin, punto, renk, param):
    """Metni görünen yöne göre ortalayarak yazar; sığmazsa hiçbir şey yazmaz ve False döner."""
    return sayfa.insert_textbox(_gorunen_kutu(sayfa, kutu), metin, fontsize=punto, color=renk,
                                align=pymupdf.TEXT_ALIGN_CENTER, rotate=sayfa.rotation, **param) >= 0


def numara_bas(doc, on_ek=""):
    _, param = font("numara_tr")
    on_ek = " ".join((on_ek or "").split())
    for i, sayfa in enumerate(doc, 1):
        metin = f"Sayfa {i} / {len(doc)}"
        if on_ek:
            metin = f"{on_ek} | {metin}"
        w, h = sayfa.rect.width, sayfa.rect.height
        if not _kutuya_yaz(sayfa, pymupdf.Rect(0, h - 24, w, h - 6), metin, 8.5, (0.2, 0.2, 0.2), param):
            raise IslemHatasi("Sayfa numarasının ön eki sayfaya sığmıyor. Daha kısa bir ön ek yazın.")


# ------------------------------------------------------------------ birleştirme

def _a4_sayfaya_koy(img, hedef, kalite=75):
    siyah_beyaz = img.mode == "1"
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        zemin = Image.new("RGB", img.size, "white")
        zemin.paste(img, mask=img.getchannel("A"))
        img = zemin
    elif img.mode.startswith("I;16"):
        img = img.point(lambda p: p / 256).convert("L")
    elif not siyah_beyaz and img.mode not in ("L", "RGB"):
        img = img.convert("RGB")

    a4 = (842.0, 595.0) if img.width > img.height else (595.0, 842.0)
    sayfa = hedef.new_page(width=a4[0], height=a4[1])
    kenar = 28.0
    oran = min((a4[0] - 2 * kenar) / img.width, (a4[1] - 2 * kenar) / img.height)
    w, h = img.width * oran, img.height * oran
    x, y = (a4[0] - w) / 2, (a4[1] - h) / 2
    tampon = io.BytesIO()
    if siyah_beyaz:
        img.save(tampon, "PNG", optimize=True)       # siyah-beyaz tarama kayıpsız kalır, yazılar bozulmaz
    else:
        img.save(tampon, "JPEG", quality=kalite, optimize=True)
    sayfa.insert_image(pymupdf.Rect(x, y, x + w, y + h), stream=tampon.getvalue())


def gorsel_ekle(yol, hedef):
    """Görseli A4 sayfaya yerleştirir. Çok sayfalı TIFF'in her sayfası ayrı sayfa olur."""
    try:
        with Image.open(yol) as im:
            for kare in range(getattr(im, "n_frames", 1) if im.format == "TIFF" else 1):
                im.seek(kare)
                im.load()
                dpi = im.info.get("dpi")
                img = ImageOps.exif_transpose(im)
                if im.format == "TIFF" and dpi and min(dpi) > 0 and img.size == im.size:
                    xd, yd = float(dpi[0]), float(dpi[1])
                    if abs(xd - yd) / max(xd, yd) > 0.05:      # faks taraması: kare piksele getir
                        img = img.resize((img.width, max(1, round(img.height * xd / yd))),
                                         Image.Resampling.NEAREST if img.mode == "1" else Image.Resampling.BICUBIC)
                _a4_sayfaya_koy(img, hedef)
    except (OSError, ValueError, SyntaxError, EOFError):
        raise IslemHatasi(f"“{os.path.basename(yol)}” okunamadı. Görsel bozuk olabilir.")


def birlestirilemeyenler(yollar) -> list:
    """Birleştirmeye giremeyecek dosyalar (UDF, Word). Arayüz bunları işlemden ÖNCE gösterir."""
    return [y for y in yollar if uzanti(y) not in PDF_UZANTILARI + GORSEL_UZANTILARI]


def birlestir(yollar, hedef, mod=AKILLI, numara=False, numara_on_ek="", ek_listesi=False,
              ek_basligi="EK LİSTESİ", ek_sona=False, ilerleme=ilerleme_yok) -> dict:
    disarida = birlestirilemeyenler(yollar)
    if disarida:
        raise IslemHatasi("Şu dosyalar birleştirilemez, önce PDF'e çevirin:\n"
                          + "\n".join("• " + os.path.basename(y) for y in disarida))
    if not yollar:
        raise IslemHatasi("Birleştirmek için listeye PDF ya da görsel ekleyin.")
    hedefi_denetle(hedef, yollar)
    with pymupdf.open() as yeni:
        ekler = []
        for n, yol in enumerate(yollar):
            ilk = len(yeni)
            if uzanti(yol) in PDF_UZANTILARI:
                with pdf_ac(yol) as k:
                    if mod == AGRESIF:
                        _resme_cevir(k, yeni, 65)
                    else:
                        yeni.insert_pdf(k)
            else:
                gorsel_ekle(yol, yeni)
            ekler.append((yol, ilk, len(yeni) - ilk))
            ilerleme(n + 1, len(yollar))
        if numara:
            numara_bas(yeni, numara_on_ek)       # ek listesi numarasız kalsın diye önce basılır
        if ek_listesi:
            _ek_listesi_ekle(yeni, ekler, " ".join(ek_basligi.split()) or "EK LİSTESİ", ek_sona)
        try:
            yeni.subset_fonts()
        except Exception:
            pass       # yalnızca boyut kazancı kaybolur
        pdf_kaydet(yeni, hedef, clean=True)
        return {"sayfa": len(yeni), "eski_mb": sum(map(_mb, yollar)), "yeni_mb": _mb(hedef)}


def _ek_listesi_ekle(doc, ekler, baslik, sona):
    """ekler: [(yol, ilk sayfa sırası, sayfa sayısı)]. Aralıklar listenin kendisi hariç gösterilir."""
    font_n, param_n = font("fihrist_n")
    font_b, param_b = font("fihrist_b", kalin=True)
    gen, yuk, kenar, ust, satir_h = 595.0, 842.0, 42.0, 124.0, 22.0
    lacivert, gri, cizgi = (0.06, 0.09, 0.16), (0.35, 0.40, 0.47), (0.80, 0.84, 0.89)
    sutunlar = [("Ek No", 58.0, False), ("Belge Adı", gen - 2 * kenar - 202.0, False),
                ("Sayfa Aralığı", 92.0, True), ("Sayfa", 52.0, True)]
    kapasite = int((yuk - ust - satir_h - 70.0) // satir_h)
    liste_sayfasi = (len(ekler) + kapasite - 1) // kapasite
    liste_ilk = len(doc) if sona else 0
    kayma = 0 if sona else liste_sayfasi

    def sigdir(metin, f, punto, w):
        if f.text_length(metin, fontsize=punto) <= w:
            return metin
        while metin and f.text_length(metin + "…", fontsize=punto) > w:
            metin = metin[:-1]
        return metin.rstrip() + "…"

    def hucre(sayfa, x, w, y, metin, orta, f, param, renk):
        metin = sigdir(metin, f, 9, w - 12)
        tx = x + (w - f.text_length(metin, fontsize=9)) / 2 if orta else x + 6
        sayfa.insert_text((tx, y + satir_h / 2 + 3.24), metin, fontsize=9, color=renk, **param)

    def ortala(sayfa, y, metin, f, param, punto, renk):
        metin = sigdir(metin, f, punto, gen - 2 * kenar)
        sayfa.insert_text(((gen - f.text_length(metin, fontsize=punto)) / 2, y), metin,
                          fontsize=punto, color=renk, **param)

    def ek_adi(yol):
        return os.path.splitext(os.path.basename(yol))[0].replace("_", " ").strip()

    ozet = (f"Düzenleme Tarihi: {datetime.datetime.now():%d.%m.%Y}   •   "
            f"Toplam {len(ekler)} ek, {sum(e[2] for e in ekler)} sayfa")
    for s in range(liste_sayfasi):
        sayfa = doc.new_page(pno=liste_ilk + s, width=gen, height=yuk)
        ortala(sayfa, 72, baslik if s == 0 else f"{baslik} (devam)", font_b, param_b, 16, lacivert)
        ortala(sayfa, 92, ozet, font_n, param_n, 9, gri)
        sayfa.draw_line((kenar, 104), (gen - kenar, 104), color=cizgi, width=0.8)
        y = ust
        sayfa.draw_rect(pymupdf.Rect(kenar, y, gen - kenar, y + satir_h), color=None, fill=lacivert)
        x = kenar
        for ad, w, orta in sutunlar:
            hucre(sayfa, x, w, y, ad, orta, font_b, param_b, (1, 1, 1))
            x += w
        y += satir_h
        for j, (yol, ilk, adet) in enumerate(ekler[s * kapasite:(s + 1) * kapasite]):
            satir = pymupdf.Rect(kenar, y, gen - kenar, y + satir_h)
            if j % 2:
                sayfa.draw_rect(satir, color=None, fill=(0.95, 0.96, 0.98))
            sayfa.draw_line(satir.bl, satir.br, color=cizgi, width=0.5)
            aralik = f"S. {ilk + 1}" if adet == 1 else f"S. {ilk + 1}-{ilk + adet}"
            x = kenar
            for k, ((_, w, orta), deger) in enumerate(zip(sutunlar, (f"EK-{s * kapasite + j + 1}", ek_adi(yol),
                                                                   aralik, str(adet)))):
                hucre(sayfa, x, w, y, deger, orta, font_n if k else font_b, param_n if k else param_b, lacivert)
                x += w
            sayfa.insert_link({"kind": pymupdf.LINK_GOTO, "from": satir, "page": kayma + ilk,
                               "to": pymupdf.Point(0, 0)})
            y += satir_h
        sayfa.draw_rect(pymupdf.Rect(kenar, ust, gen - kenar, y), color=cizgi, width=0.8)
        ortala(sayfa, yuk - 40, "Sayfa aralıkları bu liste hariç, ilk ek sayfası S. 1 kabul edilerek gösterilmiştir. "
                                "Satırlara tıklayarak ilgili eke gidebilirsiniz.", font_n, param_n, 7.5, gri)
        if liste_sayfasi > 1:
            ortala(sayfa, yuk - 26, f"Liste Sayfası {s + 1} / {liste_sayfasi}", font_n, param_n, 7.5, gri)

    liste_no = {"startpage": liste_ilk, "prefix": "", "style": "r", "firstpagenum": 1}
    ek_no = {"startpage": kayma, "prefix": "", "style": "D", "firstpagenum": 1}
    doc.set_page_labels([ek_no, liste_no] if sona else [liste_no, ek_no])
    yer_imleri = [[1, f"EK-{n}: {ek_adi(yol)}", kayma + ilk + 1] for n, (yol, ilk, _) in enumerate(ekler, 1)]
    liste_imi = [1, baslik, liste_ilk + 1]
    doc.set_toc(yer_imleri + [liste_imi] if sona else [liste_imi] + yer_imleri)


# ------------------------------------------------------------------ sıkıştırma ve bölme

def sikistir(kaynak, hedef, mod=AKILLI, ilerleme=ilerleme_yok) -> dict:
    """Akıllı: yazılar aynen kalır, renkli ve gri görseller 150 dpi'ye iner. Agresif: her sayfa resme çevrilir.
    Sonuç küçülmezse kaynak aynen kopyalanır; dosya hiçbir zaman büyümez."""
    hedefi_denetle(hedef, [kaynak])
    with pdf_ac(kaynak) as doc:
        n = len(doc)
        if mod == AGRESIF:
            with pymupdf.open() as yeni:
                _resme_cevir(doc, yeni, 60, lambda i: ilerleme(i, n))
                veri = yeni.tobytes(garbage=4, deflate=True)
        else:
            doc.rewrite_images(dpi_threshold=180, dpi_target=150, quality=70, bitonal=False)
            veri = doc.tobytes(garbage=4, deflate=True, clean=True)
    kuculdu = len(veri) < os.path.getsize(kaynak)
    if not kuculdu:
        with open(kaynak, "rb") as f:
            veri = f.read()
    ilerleme(n, n)       # son iptal noktası; bundan sonra dosya yazılır
    _bayt_yaz(hedef, veri)
    return {"kuculdu": kuculdu, "eski_mb": _mb(kaynak), "yeni_mb": _mb(hedef)}


def _bayt_yaz(hedef, veri):
    def yaz(gecici):
        with open(gecici, "wb") as f:
            f.write(veri)
    dosyaya_yaz(hedef, yaz)


@contextlib.contextmanager
def _yarim_kalirsa_sil(yollar):
    """İşlem iptal edilir ya da hata verirse o ana kadar yazılmış parçaları siler."""
    try:
        yield
    except BaseException:
        for yol in yollar:
            if os.path.exists(yol):
                os.remove(yol)
        raise


def boyuta_gore_bol(kaynak, klasor, sinir_mb, ilerleme=ilerleme_yok) -> list:
    """Her parça sınırın altında kalır. [(yol, MB, sınırı aşıyor mu)] döner; tek başına sınırı aşan sayfa
    ayrı parça olur ve işaretlenir."""
    if not sinir_mb > 0:
        raise IslemHatasi("Parça boyutu sıfırdan büyük olmalı.")
    sinir = int(sinir_mb * MB)
    kok = os.path.splitext(os.path.basename(kaynak))[0]
    parcalar, yazilan = [], []
    with pdf_ac(kaynak) as doc, _yarim_kalirsa_sil(yazilan):
        n = len(doc)

        def paketle(bas, son):
            with pymupdf.open() as p:
                p.insert_pdf(doc, from_page=bas, to_page=son)
                return p.tobytes(garbage=4, deflate=True)

        bas = 0
        tahmin = max(1, int(n * sinir / max(1, os.path.getsize(kaynak))))
        while bas < n:
            # Sığan en uzun aralık: önce tahmin, sonra ikiye bölerek arama
            iyi, veri = bas, paketle(bas, bas)
            asti = len(veri) > sinir
            alt, ust = bas + 1, n - 1
            deneme = min(bas + tahmin - 1, n - 1)
            while not asti and alt <= ust:
                deneme = min(max(deneme, alt), ust)
                aday = paketle(bas, deneme)
                if len(aday) <= sinir:
                    iyi, veri, alt = deneme, aday, deneme + 1
                else:
                    ust = deneme - 1
                deneme = (alt + ust) // 2
            yol = bos_ad(klasor, f"{kok}_parca_{len(parcalar) + 1}.pdf")
            _bayt_yaz(yol, veri)
            yazilan.append(yol)
            parcalar.append((yol, len(veri) / MB, asti))
            tahmin = iyi - bas + 1
            bas = iyi + 1
            ilerleme(bas, n)
    return parcalar


def sayfa_sayfa_bol(kaynak, klasor, ilerleme=ilerleme_yok) -> list:
    kok = os.path.splitext(os.path.basename(kaynak))[0]
    yollar = []
    with pdf_ac(kaynak) as doc, _yarim_kalirsa_sil(yollar):
        for i in range(len(doc)):
            with pymupdf.open() as tek:
                tek.insert_pdf(doc, from_page=i, to_page=i)
                yol = bos_ad(klasor, f"{kok}_sayfa_{i + 1}.pdf")
                pdf_kaydet(tek, yol)
                yollar.append(yol)
            ilerleme(i + 1, len(doc))
    return yollar


# ------------------------------------------------------------------ sayfa düzenleme

def sayfalari_ayir(kaynak, hedef, sayfalar) -> None:
    hedefi_denetle(hedef, [kaynak])
    if not sayfalar:
        raise IslemHatasi("Kaydedilecek sayfa kalmadı.")
    with pdf_ac(kaynak) as doc, pymupdf.open() as yeni:
        _kopyala(doc, yeni, list(sayfalar))
        pdf_kaydet(yeni, hedef)


def sayfalari_duzenle(kaynak, hedef, duzen) -> None:
    """duzen: [(kaynaktaki sayfa sırası, döndürme açısı)]; yeni belgedeki sıraya göre."""
    hedefi_denetle(hedef, [kaynak])
    if not duzen:
        raise IslemHatasi("Kaydedilecek sayfa kalmadı.")
    with pdf_ac(kaynak) as doc, pymupdf.open() as yeni:
        _kopyala(doc, yeni, [d[0] for d in duzen])
        for sayfa, (_, aci) in zip(yeni, duzen):
            sayfa.set_rotation(aci % 360)
        pdf_kaydet(yeni, hedef)


def dondur(kaynak, hedef, sayfalar, derece) -> None:
    hedefi_denetle(hedef, [kaynak])
    with pdf_ac(kaynak) as doc:
        for i in sayfalar:
            doc[i].set_rotation((doc[i].rotation + derece) % 360)
        pdf_kaydet(doc, hedef)


def bos_sayfalari_bul(kaynak, ilerleme=ilerleme_yok) -> list:
    boslar = []
    with pdf_ac(kaynak) as doc:
        for i, sayfa in enumerate(doc):
            if not sayfa.get_text().strip():
                pix = sayfa.get_pixmap(dpi=36, colorspace=pymupdf.csGRAY)
                hist = Image.frombytes("L", (pix.width, pix.height), pix.samples).histogram()
                if sum(hist[:240]) / (pix.width * pix.height) < 0.0008:
                    boslar.append(i)
            ilerleme(i + 1, len(doc))
    return boslar


# ------------------------------------------------------------------ kaşe ve filigran

KASE_KONUMLARI = ("Sağ Alt", "Sol Alt", "Alt Orta", "Sağ Üst")
KASE_RENKLERI = {"kirmizi": (0.75, 0.05, 0.05), "lacivert": (0.0, 0.18, 0.38)}
FILIGRAN_RENKLERI = {"Gri": (0.45, 0.45, 0.45), "Kırmızı": (0.80, 0.05, 0.05),
                     "Lacivert": (0.0, 0.18, 0.38), "Siyah": (0.0, 0.0, 0.0)}


def kase_bas(kaynak, hedef, satirlar, konum="Sağ Alt", renk="kirmizi", sayfalar=None) -> int:
    hedefi_denetle(hedef, [kaynak])
    metin = "\n".join(s.strip() for s in satirlar if s and s.strip())
    if not metin:
        raise IslemHatasi("Kaşede yazacak en az bir satır girin.")
    renk = KASE_RENKLERI.get(renk, KASE_RENKLERI["kirmizi"])
    _, param = font("kase_tr")
    gen, yuk, kenar = 175.0, 56.0, 20.0
    with pdf_ac(kaynak) as doc:
        sayfalar = range(len(doc)) if sayfalar is None else sayfalar
        for i in sayfalar:
            sayfa = doc[i]
            w, h = sayfa.rect.width, sayfa.rect.height
            x = {"Sol Alt": kenar, "Alt Orta": (w - gen) / 2}.get(konum, w - gen - kenar)
            y = kenar if konum == "Sağ Üst" else h - yuk - kenar
            kutu = pymupdf.Rect(x, y, x + gen, y + yuk)
            if not any(_kutuya_yaz(sayfa, kutu + (4, 4, -4, -4), metin, p / 2, renk, param)
                       for p in range(18, 9, -1)):       # 9 puntodan 5 puntoya
                raise IslemHatasi("Kaşe metni kutuya sığmıyor. Metni kısaltın.")
            sayfa.draw_rect(_gorunen_kutu(sayfa, kutu), color=renk, width=1.5)
        pdf_kaydet(doc, hedef)
        return len(sayfalar)


def filigran_bas(kaynak, hedef, metin, renk="Gri", opaklik=0.25, arkada=True, sayfalar=None) -> int:
    hedefi_denetle(hedef, [kaynak])
    metin = " ".join(metin.split())
    if not metin:
        raise IslemHatasi("Filigran metnini yazın.")
    f, param = font("filigran_tr")
    birim = f.text_length(metin, fontsize=1) or 1.0
    with pdf_ac(kaynak) as doc:
        sayfalar = range(len(doc)) if sayfalar is None else sayfalar
        for i in sayfalar:
            sayfa = doc[i]
            w, h = sayfa.rect.width, sayfa.rect.height
            punto = max(10.0, min(120.0, min(w, h) * 1.41421356 * 0.80 / birim))
            merkez = pymupdf.Point(w / 2, h / 2) * sayfa.derotation_matrix
            # Metinsiz (taranmış) sayfada arkaya basılan yazıyı tarama örter; öne basılır
            arkaya = arkada and bool(sayfa.get_text().strip())
            sayfa.insert_text((merkez.x - birim * punto / 2, merkez.y + punto * 0.35), metin, fontsize=punto,
                              color=FILIGRAN_RENKLERI.get(renk, FILIGRAN_RENKLERI["Gri"]),
                              fill_opacity=opaklik, stroke_opacity=opaklik,
                              morph=(merkez, pymupdf.Matrix(45 + sayfa.rotation)), overlay=not arkaya, **param)
        pdf_kaydet(doc, hedef)
        return len(sayfalar)
