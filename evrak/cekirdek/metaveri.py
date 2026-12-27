"""PDF ve Word belgelerindeki gizli bilgileri (yazar, tarih, revizyon izi) siler."""
import datetime
import io
import re
import zipfile
import zlib

import pymupdf
from PIL import Image

from .ortak import IslemHatasi, dosyaya_yaz, hedefi_denetle, pdf_ac, pdf_kaydet


_JPEG_ATILAN = {0xE1, *range(0xE3, 0xEE), 0xEF, 0xFE}       # EXIF, XMP, IPTC, açıklama; renk profili ve Adobe bilgisi kalır
_PNG_ATILAN = {b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"}


def _jpeg_kazi(veri: bytes, yon_kalsin=False) -> bytes:
    """Görüntüye dokunmadan çekim yeri, tarih, cihaz ve yazar bilgisini atar. Tanınmayan dosya olduğu gibi döner."""
    if veri[:2] != b"\xff\xd8":
        return veri
    yeni, i = [b"\xff\xd8"], 2
    if yon_kalsin:
        try:
            with Image.open(io.BytesIO(veri)) as im:
                yon = im.getexif().get(274, 1)
        except Exception:
            yon = 1
        if yon in range(2, 9):          # Word fotoğrafı bu bilgiye göre çevirir
            yeni.append(b"\xff\xe1\x00\x22Exif\0\0MM\0\x2a\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0"
                        + bytes([yon]) + b"\0\0\0\0\0\0")
    while i + 4 <= len(veri) and veri[i] == 0xFF and veri[i + 1] != 0xDA:
        if veri[i + 1] == 0xFF:         # dolgu
            i += 1
            continue
        son = i + 2 + int.from_bytes(veri[i + 2:i + 4], "big")
        if son > len(veri):
            return veri
        if veri[i + 1] not in _JPEG_ATILAN and not (veri[i + 1] == 0xE2 and veri[i + 4:i + 15] != b"ICC_PROFILE"):
            yeni.append(veri[i:son])
        i = son
    return b"".join(yeni) + veri[i:] if veri[i:i + 2] == b"\xff\xda" else veri


def _png_kazi(veri: bytes) -> bytes:
    if veri[:8] != b"\x89PNG\r\n\x1a\n":
        return veri
    yeni, i = [veri[:8]], 8
    while i + 12 <= len(veri):
        son = i + 12 + int.from_bytes(veri[i:i + 4], "big")
        if son > len(veri):
            return veri
        if veri[i + 4:i + 8] not in _PNG_ATILAN:
            yeni.append(veri[i:son])
        i = son
    return b"".join(yeni)


def pdf_metaveri_kazi(kaynak: str, hedef: str) -> list:
    """PDF'in yazar, üretici, tarih, XMP ve not yazarı bilgilerini siler.
    Bulunan (silinen) alanları 'Alan: değer' listesi olarak döndürür."""
    alan_adlari = {"author": "Yazar", "creator": "Oluşturan Program", "producer": "Üretici",
                   "title": "Başlık", "subject": "Konu", "keywords": "Anahtar Kelimeler",
                   "creationDate": "Oluşturma Tarihi", "modDate": "Değiştirme Tarihi"}
    hedefi_denetle(hedef, [kaynak])
    bulunanlar = []
    with pdf_ac(kaynak) as doc:

        for anahtar, etiket in alan_adlari.items():
            deger = (doc.metadata or {}).get(anahtar)
            if deger:
                bulunanlar.append(f"{etiket}: {deger}")
        if doc.get_xml_metadata().strip():
            bulunanlar.append("XMP metaverisi (gizli XML)")

        not_yazarlari = set()
        for sayfa in doc:
            # Açılır (popup) notlar dahil tüm not nesnelerinin yazar (/T) alanını sil
            for a in list(sayfa.annots(types=[pymupdf.PDF_ANNOT_FILE_ATTACHMENT])):
                bulunanlar.append(f"Ekli dosya: {a.file_info.get('filename') or 'adsız'}")
                sayfa.delete_annot(a)
            for xref, tur_no, _ in sayfa.annot_xrefs():
                if tur_no == pymupdf.PDF_ANNOT_WIDGET:
                    continue            # form alanında /T kişinin değil alanın adıdır; silinirse form bozulur
                for tarih in ("M", "CreationDate"):
                    doc.xref_set_key(xref, tarih, "null")
                tur, deger = doc.xref_get_key(xref, "T")
                if tur != "null":
                    if tur == "string" and deger:
                        not_yazarlari.add(deger)
                    doc.xref_set_key(xref, "T", "null")
        if not_yazarlari:
            bulunanlar.append("Not/Yorum Yazarları: " + ", ".join(sorted(not_yazarlari)))

        for ad in doc.embfile_names():
            bulunanlar.append(f"Ekli dosya: {ad}")
            doc.embfile_del(ad)

        # Sayfaların ve resimlerin kendi gizli bilgileri (XMP, Word ya da Illustrator'ın çalışma verisi)
        gizli = False
        for xref in range(1, doc.xref_length()):
            if not doc.xref_object(xref).startswith("<<"):
                continue
            for ad in ("Metadata", "PieceInfo", "LastModified"):
                if doc.xref_get_key(xref, ad)[0] != "null" and not (ad == "Metadata" and xref == doc.pdf_catalog()):
                    doc.xref_set_key(xref, ad, "null")
                    gizli = True
            if doc.xref_get_key(xref, "Filter")[1].strip("[] ") == "/DCTDecode":
                ham = doc.xref_stream_raw(xref)
                temiz = _jpeg_kazi(ham)
                if temiz != ham:
                    doc.update_stream(xref, temiz, compress=False)
                    doc.xref_set_key(xref, "Filter", "/DCTDecode")
                    gizli = True
        if gizli:
            bulunanlar.append("Sayfa ya da resimlerin içindeki gizli bilgiler")
        doc.set_metadata({})
        doc.del_xml_metadata()
        # garbage=4 ile eski artımlı kayıtlar (revizyon geçmişi) ve sahipsiz nesneler atılır
        pdf_kaydet(doc, hedef, clean=True)
    return bulunanlar


def docx_metaveri_kazi(kaynak: str, hedef: str) -> list:
    """Word belgesinin yazar, son düzenleyen, şirket, düzenleme süresi, şablon yolu,
    revizyon kimlikleri (rsid) ve değişiklik/yorum yazarlarını siler veya anonimleştirir."""
    hedefi_denetle(hedef, [kaynak])
    bulunanlar = []
    simdi = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def ilk(desen, metin):
        m = re.search(desen, metin, re.S)
        return m.group(1).strip() if m and m.group(1).strip() else None

    try:
        with zipfile.ZipFile(kaynak, "r") as zin:
            parcalar = {ad: zin.read(ad) for ad in zin.namelist()}
            bilgiler = {ad: zin.getinfo(ad) for ad in zin.namelist()}
        if "[Content_Types].xml" not in parcalar:
            raise ValueError
    except (OSError, ValueError, RuntimeError, NotImplementedError, EOFError, zipfile.BadZipFile, zlib.error):
        raise IslemHatasi("Word belgesi okunamadı. Dosya bozuk ya da şifreli olabilir.")

    # --- docProps/thumbnail : belgenin ilk sayfasının eski önizleme resmi ---
    onizleme = [ad for ad in parcalar if ad.startswith("docProps/thumbnail")]
    if onizleme:
        bulunanlar.append("Önizleme resmi")
        for ad in onizleme:
            del parcalar[ad]
        if "_rels/.rels" in parcalar:
            parcalar["_rels/.rels"] = re.sub(rb'<Relationship\b[^>]*docProps/thumbnail[^>]*>(?:\s*</Relationship>)?', b"", parcalar["_rels/.rels"])

    # --- docProps/core.xml : yazar, son düzenleyen, revizyon sayısı, tarihler ---
    if "docProps/core.xml" in parcalar:
        core = parcalar["docProps/core.xml"].decode("utf-8", errors="ignore")
        for etiket, desen in (("Yazar", r"<dc:creator>(.*?)</dc:creator>"),
                              ("Son Düzenleyen", r"<cp:lastModifiedBy>(.*?)</cp:lastModifiedBy>"),
                              ("Revizyon Sayısı", r"<cp:revision>(.*?)</cp:revision>"),
                              ("Başlık", r"<dc:title>(.*?)</dc:title>"),
                              ("Konu", r"<dc:subject>(.*?)</dc:subject>"),
                              ("Anahtar Kelimeler", r"<cp:keywords>(.*?)</cp:keywords>"),
                              ("Açıklama", r"<dc:description>(.*?)</dc:description>"),
                              ("Oluşturma Tarihi", r"<dcterms:created[^>]*>(.*?)</dcterms:created>"),
                              ("Son Yazdırma", r"<cp:lastPrinted>(.*?)</cp:lastPrinted>")):
            deger = ilk(desen, core)
            if deger and not (etiket == "Revizyon Sayısı" and deger == "1"):
                bulunanlar.append(f"{etiket}: {deger}")
        parcalar["docProps/core.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:dcmitype="http://purl.org/dc/dcmitype/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<cp:revision>1</cp:revision>'
            f'<dcterms:created xsi:type="dcterms:W3CDTF">{simdi}</dcterms:created>'
            f'<dcterms:modified xsi:type="dcterms:W3CDTF">{simdi}</dcterms:modified>'
            '</cp:coreProperties>'
        ).encode("utf-8")

    # --- docProps/app.xml : şirket, yönetici, toplam düzenleme süresi, şablon ---
    if "docProps/app.xml" in parcalar:
        app = parcalar["docProps/app.xml"].decode("utf-8", errors="ignore")
        for etiket, tag in (("Şirket", "Company"), ("Yönetici", "Manager"),
                            ("Toplam Düzenleme Süresi (dk)", "TotalTime"), ("Köprü Tabanı", "HyperlinkBase")):
            deger = ilk(rf"<{tag}\b[^>]*>([^<]*)</{tag}>", app)
            if deger and deger != "0":
                bulunanlar.append(f"{etiket}: {deger}")
        app = re.sub(r"<(Company|Manager|HyperlinkBase)\b[^>]*>[^<]*</\1>", "", app, flags=re.S)
        app = re.sub(r"<TotalTime\b[^>]*>[^<]*</TotalTime>", "<TotalTime>0</TotalTime>", app, flags=re.S)
        app = re.sub(r"<Template\b[^>]*>[^<]*</Template>", "<Template>Normal.dotm</Template>", app, flags=re.S)
        parcalar["docProps/app.xml"] = app.encode("utf-8")

    # --- docProps/custom.xml : özel özellikler ---
    if "docProps/custom.xml" in parcalar:
        custom = parcalar["docProps/custom.xml"].decode("utf-8", errors="ignore")
        adlar = re.findall(r'<property[^>]*\bname="([^"]*)"', custom)
        if adlar:
            bulunanlar.append("Özel Özellikler: " + ", ".join(adlar))
            custom = re.sub(r"<property\b.*?</property>", "", custom, flags=re.S)
            parcalar["docProps/custom.xml"] = custom.encode("utf-8")

    # --- customXml : şablonun ya da başka programın belgeye koyduğu veri; bağlı alanların yazısı belgede kalır ---
    ozel = [ad for ad in parcalar if ad.startswith("customXml/")]
    if ozel:
        bulunanlar.append("Belgeye eklenmiş özel veriler (customXml)")
        for ad in ozel:
            del parcalar[ad]
        for ad in [a for a in parcalar if a.endswith(".rels")]:
            parcalar[ad] = re.sub(rb'<Relationship\b[^>]*\bTarget="[^"]*customXml/[^>]*>(?:\s*</Relationship>)?', b"", parcalar[ad])
        parcalar["[Content_Types].xml"] = re.sub(rb'<Override\b[^>]*"/customXml/[^>]*>(?:\s*</Override>)?', b"",
                                                 parcalar["[Content_Types].xml"])

    # --- word/media : fotoğrafların çekim yeri, tarihi, yazarı ---
    foto = False
    for ad in [a for a in parcalar if a.startswith("word/media/")]:
        temiz = _png_kazi(_jpeg_kazi(parcalar[ad], yon_kalsin=True))
        foto, parcalar[ad] = foto or temiz != parcalar[ad], temiz
    if foto:
        bulunanlar.append("Resimlerin içindeki gizli bilgiler (çekim yeri, tarih, cihaz)")

    # --- word/*.xml : rsid revizyon kimlikleri, değişiklik/yorum yazarları, şablon yolu ---
    yazarlar = set()
    rsid_bulundu = tarih_bulundu = False
    for ad in list(parcalar):
        if not (ad.startswith("word/") and ad.endswith(".xml")):
            continue
        xml = parcalar[ad].decode("utf-8", errors="ignore")
        orijinal = xml

        yazarlar.update(a for a in re.findall(r'\b(?:w|w15):author="([^"]*)"', xml) if a and a != "Anonim")
        xml = re.sub(r'\b((?:w|w15):author)="[^"]*"', r'\1="Anonim"', xml)
        xml = re.sub(r'w:initials="[^"]*"', 'w:initials="A"', xml)
        if re.search(r'\s(?:w:date|\w+:dateUtc)="', xml):
            tarih_bulundu = True
            xml = re.sub(r'\s(?:w:date|\w+:dateUtc)="[^"]*"', "", xml)       # yorum ve değişiklik saatleri
        # Kişi kartlarındaki e-posta / kullanıcı kimliği (people.xml)
        xml = re.sub(r"<w15:presenceInfo\b[^>]*>(?:\s*</w15:presenceInfo>)?", "", xml)
        if ozel:
            xml = re.sub(r"<(w|w15):dataBinding\b[^>]*>(?:\s*</\1:dataBinding>)?", "", xml)

        if re.search(r'\sw:rsid\w*="', xml) or "<w:rsid" in xml:
            rsid_bulundu = True
        xml = re.sub(r'\sw:rsid\w*="[^"]*"', "", xml)
        xml = re.sub(r"<w:rsids>.*?</w:rsids>", "", xml, flags=re.S)
        xml = re.sub(r"<w:rsid\b[^>]*>(?:\s*</w:rsid>)?", "", xml)

        if ad == "word/settings.xml":
            if "<w:attachedTemplate" in xml:
                bulunanlar.append("Bağlı Şablon Yolu (bilgisayar/kullanıcı klasörü)")
            xml = re.sub(r"<w:attachedTemplate\b[^>]*>(?:\s*</w:attachedTemplate>)?", "", xml)

        if xml != orijinal:
            parcalar[ad] = xml.encode("utf-8")

    rels = "word/_rels/settings.xml.rels"
    if rels in parcalar:
        r = parcalar[rels].decode("utf-8", errors="ignore")
        r = re.sub(r'<Relationship\b[^>]*attachedTemplate[^>]*>(?:\s*</Relationship>)?', "", r)
        parcalar[rels] = r.encode("utf-8")

    if yazarlar:
        bulunanlar.append("Değişiklik/Yorum Yazarları: " + ", ".join(sorted(yazarlar)))
    if tarih_bulundu:
        bulunanlar.append("Değişiklik/Yorum Tarihleri")
    if rsid_bulundu:
        bulunanlar.append("Revizyon geçmişi kimlikleri (rsid)")

    def yaz(gecici):
        with zipfile.ZipFile(gecici, "w", zipfile.ZIP_DEFLATED) as zout:
            # [Content_Types].xml ilk sırada kalmalı
            for ad in sorted(parcalar, key=lambda a: a != "[Content_Types].xml"):
                bilgi = zipfile.ZipInfo(ad, date_time=(1980, 1, 1, 0, 0, 0))
                bilgi.compress_type = zipfile.ZIP_DEFLATED
                bilgi.external_attr = bilgiler[ad].external_attr
                zout.writestr(bilgi, parcalar[ad])
    dosyaya_yaz(hedef, yaz)
    return bulunanlar
