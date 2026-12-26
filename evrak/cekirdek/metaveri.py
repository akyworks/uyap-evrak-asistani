"""PDF ve Word belgelerindeki gizli bilgileri (yazar, tarih, revizyon izi) siler."""
import datetime
import re
import zipfile

from .ortak import dosyaya_yaz, hedefi_denetle, pdf_ac, pdf_kaydet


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
            for xref, _, _ in sayfa.annot_xrefs():
                tur, deger = doc.xref_get_key(xref, "T")
                if tur != "null":
                    if tur == "string" and deger:
                        not_yazarlari.add(deger)
                    doc.xref_set_key(xref, "T", "null")
        if not_yazarlari:
            bulunanlar.append("Not/Yorum Yazarları: " + ", ".join(sorted(not_yazarlari)))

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

    with zipfile.ZipFile(kaynak, "r") as zin:
        parcalar = {ad: zin.read(ad) for ad in zin.namelist()}
        bilgiler = {ad: zin.getinfo(ad) for ad in zin.namelist()}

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
            deger = ilk(rf"<{tag}>(.*?)</{tag}>", app)
            if deger and deger != "0":
                bulunanlar.append(f"{etiket}: {deger}")
        app = re.sub(r"<(Company|Manager|HyperlinkBase)>.*?</\1>", "", app, flags=re.S)
        app = re.sub(r"<TotalTime>.*?</TotalTime>", "<TotalTime>0</TotalTime>", app, flags=re.S)
        app = re.sub(r"<Template>.*?</Template>", "<Template>Normal.dotm</Template>", app, flags=re.S)
        parcalar["docProps/app.xml"] = app.encode("utf-8")

    # --- docProps/custom.xml : özel özellikler ---
    if "docProps/custom.xml" in parcalar:
        custom = parcalar["docProps/custom.xml"].decode("utf-8", errors="ignore")
        adlar = re.findall(r'<property[^>]*\bname="([^"]*)"', custom)
        if adlar:
            bulunanlar.append("Özel Özellikler: " + ", ".join(adlar))
            custom = re.sub(r"<property\b.*?</property>", "", custom, flags=re.S)
            parcalar["docProps/custom.xml"] = custom.encode("utf-8")

    # --- word/*.xml : rsid revizyon kimlikleri, değişiklik/yorum yazarları, şablon yolu ---
    yazarlar = set()
    rsid_bulundu = False
    for ad in list(parcalar):
        if not (ad.startswith("word/") and ad.endswith(".xml")):
            continue
        xml = parcalar[ad].decode("utf-8", errors="ignore")
        orijinal = xml

        yazarlar.update(a for a in re.findall(r'\b(?:w|w15):author="([^"]*)"', xml) if a and a != "Anonim")
        xml = re.sub(r'\b((?:w|w15):author)="[^"]*"', r'\1="Anonim"', xml)
        xml = re.sub(r'w:initials="[^"]*"', 'w:initials="A"', xml)
        # Kişi kartlarındaki e-posta / kullanıcı kimliği (people.xml)
        xml = re.sub(r"<w15:presenceInfo\b[^>]*/>", "", xml)

        if re.search(r'\sw:rsid\w*="', xml) or "<w:rsid" in xml:
            rsid_bulundu = True
        xml = re.sub(r'\sw:rsid\w*="[^"]*"', "", xml)
        xml = re.sub(r"<w:rsids>.*?</w:rsids>", "", xml, flags=re.S)
        xml = re.sub(r"<w:rsid\b[^>]*/>", "", xml)

        if ad == "word/settings.xml":
            if "<w:attachedTemplate" in xml:
                bulunanlar.append("Bağlı Şablon Yolu (bilgisayar/kullanıcı klasörü)")
            xml = re.sub(r"<w:attachedTemplate\b[^>]*/>", "", xml)

        if xml != orijinal:
            parcalar[ad] = xml.encode("utf-8")

    rels = "word/_rels/settings.xml.rels"
    if rels in parcalar:
        r = parcalar[rels].decode("utf-8", errors="ignore")
        r = re.sub(r'<Relationship\b[^>]*attachedTemplate[^>]*/>', "", r)
        parcalar[rels] = r.encode("utf-8")

    if yazarlar:
        bulunanlar.append("Değişiklik/Yorum Yazarları: " + ", ".join(sorted(yazarlar)))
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
