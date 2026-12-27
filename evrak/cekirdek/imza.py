"""UDF ve PDF içindeki e-imza bilgisini okur.

İmzanın matematiksel doğruluğu ve sertifikanın geçerliliği DENETLENMEZ; bu yüzden hiçbir metinde
"geçerli" ya da "doğrulandı" denmez.
"""
import base64
import datetime
import os
import re
import zipfile


# --- Küçük ASN.1 / DER (BER) çözümleyici: PKCS#7 / CAdES imzalarından imzalayan sertifikayı okur ---
_OID_SIGNED_DATA = bytes.fromhex("2a864886f70d010702")
_OID_TSTINFO = bytes.fromhex("2a864886f70d0109100104")
_OID_IMZA_ZAMANI = bytes.fromhex("2a864886f70d010905")
_OID_ZAMAN_DAMGASI = bytes.fromhex("2a864886f70d010910020e")
_OID_AD = {bytes.fromhex("550403"): "CN", bytes.fromhex("550405"): "seri", bytes.fromhex("55040a"): "O",
           bytes.fromhex("55042a"): "ad", bytes.fromhex("550404"): "soyad", bytes.fromhex("55040c"): "unvan"}


def _der_oku(v, i):
    """(etiket, içerik_başı, içerik_sonu, sonraki_konum). BER belirsiz uzunluk da desteklenir."""
    etiket = v[i]
    i += 1
    if etiket & 0x1F == 0x1F:
        while v[i] & 0x80:
            i += 1
        i += 1
    uz = v[i]
    i += 1
    if uz == 0x80:
        bas = i
        while not (v[i] == 0 and v[i + 1] == 0):
            i = _der_oku(v, i)[3]
        return etiket, bas, i, i + 2
    if uz & 0x80:
        n = uz & 0x7F
        uz = int.from_bytes(v[i:i + n], "big")
        i += n
    if i + uz > len(v):
        raise ValueError("DER uzunluğu taşıyor")
    return etiket, i, i + uz, i + uz


def _der_cocuklar(v, bas, son):
    cocuklar, i = [], bas
    while i < son:
        if v[i] == 0 and i + 1 < son and v[i + 1] == 0:
            break
        etiket, b, e, i = _der_oku(v, i)
        cocuklar.append((etiket, b, e))
    return cocuklar


def _der_metin(etiket, ham):
    if etiket == 0x1E:
        return ham.decode("utf-16-be", errors="replace")
    if etiket == 0x1C:
        return ham.decode("utf-32-be", errors="replace")
    try:
        return ham.decode("utf-8")
    except UnicodeDecodeError:
        return ham.decode("iso-8859-9", errors="replace")


def _der_zaman(etiket, ham):
    try:
        m = re.fullmatch(r"(\d+)(?:[.,]\d+)?(?:Z|([+-])(\d\d)(\d\d))?", ham.decode("ascii"))
        s = m[1]
        fark = datetime.timedelta(hours=int(m[3]), minutes=int(m[4])) * (-1 if m[2] == "-" else 1) if m[2] else datetime.timedelta()
        if len(s) in (10, 12) and len(s) == (10 if etiket == 0x17 else 12):
            s += "00"               # saniyesi yazılmamış
        if etiket == 0x17:      # UTCTime
            yil = int(s[:2])
            s = ("19" if yil >= 50 else "20") + s
        dt = datetime.datetime.strptime(s[:14], "%Y%m%d%H%M%S").replace(tzinfo=datetime.timezone.utc) - fark
        return dt.astimezone().strftime("%d.%m.%Y %H:%M:%S")
    except Exception:
        return None


def _der_isim(v, b, e):
    """X.500 Name → {'CN': .., 'seri': .., ...}"""
    alanlar = {}
    for _, sb, se in _der_cocuklar(v, b, e):            # SET
        for _, ab, ae in _der_cocuklar(v, sb, se):      # AttributeTypeAndValue
            c = _der_cocuklar(v, ab, ae)
            if len(c) == 2 and c[0][0] == 0x06:
                anahtar = _OID_AD.get(v[c[0][1]:c[0][2]])
                if anahtar and anahtar not in alanlar:
                    alanlar[anahtar] = _der_metin(c[1][0], v[c[1][1]:c[1][2]]).strip()
    return alanlar


def _der_sertifika(v, b, e):
    tbs = _der_cocuklar(v, b, e)[0]
    c = _der_cocuklar(v, tbs[1], tbs[2])
    if c[0][0] == 0xA0:     # version [0]
        c = c[1:]
    # serialNumber, signature, issuer, validity, subject
    return {"seri": v[c[0][1]:c[0][2]], "yayinci_ham": v[c[2][1]:c[2][2]],
            "yayinci": _der_isim(v, c[2][1], c[2][2]), "konu": _der_isim(v, c[4][1], c[4][2])}


def _der_zaman_damgasi_saati(v, b, e):
    """Zaman damgası jetonu (ContentInfo) → TSTInfo.genTime"""
    try:
        ci = _der_cocuklar(v, b, e)
        sd = _der_cocuklar(v, ci[1][1], ci[1][2])[0]
        enc = _der_cocuklar(v, sd[1], sd[2])[2]
        enc_c = _der_cocuklar(v, enc[1], enc[2])
        oktet = _der_cocuklar(v, enc_c[1][1], enc_c[1][2])[0]
        tst = _der_cocuklar(v, oktet[1], oktet[2])[0]
        gen = _der_cocuklar(v, tst[1], tst[2])[4]
        return _der_zaman(gen[0], v[gen[1]:gen[2]])
    except Exception:
        return None


def _kisi(imzaci):
    """Adı aynı olan iki kişi tek kişi sayılmasın"""
    return imzaci["ad"], imzaci["tc"]


def pkcs7_imzalayanlari_coz(v: bytes) -> list:
    """Veri içindeki tüm PKCS#7/CAdES SignedData yapılarını bulur; zaman damgası jetonlarını atlar.
    [{'ad', 'tc', 'saglayici', 'imza_zamani', 'zaman_damgasi', 'zaman_damgasi_saati'}] döndürür."""
    sonuc = []
    desen = b"\x06" + bytes([len(_OID_SIGNED_DATA)]) + _OID_SIGNED_DATA
    konum = v.find(desen)
    while konum != -1:
        try:
            i = konum + len(desen)
            etiket, b, e, _ = _der_oku(v, i)
            if etiket == 0xA0:
                sd = _der_cocuklar(v, b, e)[0]
                c = _der_cocuklar(v, sd[1], sd[2])
                enc = _der_cocuklar(v, c[2][1], c[2][2])
                if v[enc[0][1]:enc[0][2]] != _OID_TSTINFO:      # zaman damgası jetonu değil
                    sertifikalar, imzacilar = [], []
                    for et, cb, ce in c[3:]:
                        if et == 0xA0:
                            for kt, kb, ke in _der_cocuklar(v, cb, ce):
                                if kt == 0x30:
                                    try:
                                        sertifikalar.append(_der_sertifika(v, kb, ke))
                                    except Exception:
                                        pass
                        elif et == 0x31:
                            imzacilar = _der_cocuklar(v, cb, ce)
                    sonuc.extend(_imzacilari_eslestir(v, sertifikalar, imzacilar))
        except Exception:
            pass
        konum = v.find(desen, konum + 1)
    # Aynı kişi birden çok kez (ör. paralel imza kopyaları) çıkmasın
    tekil, gorulen = [], set()
    for s in sonuc:
        if s["ad"] and _kisi(s) not in gorulen:
            gorulen.add(_kisi(s))
            tekil.append(s)
    return tekil


def _imzacilari_eslestir(v, sertifikalar, imzacilar):
    sonuc = []
    for _, sb, se in imzacilar:
        si = _der_cocuklar(v, sb, se)
        sertifika = None
        sid = si[1]
        if sid[0] == 0x30:      # issuerAndSerialNumber
            ic = _der_cocuklar(v, sid[1], sid[2])
            yayinci, seri = v[ic[0][1]:ic[0][2]], v[ic[1][1]:ic[1][2]]
            sertifika = next((s for s in sertifikalar if s["yayinci_ham"] == yayinci and s["seri"] == seri), None)
        if sertifika is None:
            # Eşleşmezse: başka bir sertifikayı yayınlamamış (son kullanıcı) sertifikayı al
            adaylar =[s for s in sertifikalar if s["konu"].get("CN") not in {x["yayinci"].get("CN") for x in sertifikalar}]
            sertifika = (adaylar or sertifikalar or [None])[0]
        imza_zamani, damga, damga_saati = None, False, None
        for et, ab, ae in si[3:]:
            if et in (0xA0, 0xA1):
                for _, xb, xe in _der_cocuklar(v, ab, ae):
                    at = _der_cocuklar(v, xb, xe)
                    oid = v[at[0][1]:at[0][2]]
                    degerler = _der_cocuklar(v, at[1][1], at[1][2])
                    if oid == _OID_IMZA_ZAMANI and degerler:
                        imza_zamani = _der_zaman(degerler[0][0], v[degerler[0][1]:degerler[0][2]])
                    elif oid == _OID_ZAMAN_DAMGASI and degerler:
                        damga = True
                        damga_saati = _der_zaman_damgasi_saati(v, degerler[0][1], degerler[0][2])
        if sertifika:
            konu = sertifika["konu"]
            ad = konu.get("CN") or " ".join(x for x in (konu.get("ad"), konu.get("soyad")) if x)
            sonuc.append({"ad": ad, "tc": konu.get("seri"), "unvan": konu.get("unvan"),
                          "saglayici": sertifika["yayinci"].get("CN") or sertifika["yayinci"].get("O"),
                          "imza_zamani": imza_zamani, "zaman_damgasi": damga, "zaman_damgasi_saati": damga_saati})
    return sonuc


def _xades_sertifikalari(metin: bytes) -> list:
    """XML (XAdES) imzalardaki <X509Certificate> içinden son kullanıcı sertifikasını çıkarır."""
    sertifikalar = []
    for blob in re.findall(rb"<(?:\w+:)?X509Certificate(?:\s[^>]*)?>([^<]+)</", metin):
        try:
            der = base64.b64decode(re.sub(rb"\s+", b"", blob))
            _, b, e, _ = _der_oku(der, 0)
            sertifikalar.append(_der_sertifika(der, b, e))
        except Exception:
            pass
    cn_yayinci = {s["yayinci"].get("CN") for s in sertifikalar}
    sonuc = []
    for s in sertifikalar:
        if s["konu"].get("CN") not in cn_yayinci:
            sonuc.append({"ad": s["konu"].get("CN"), "tc": s["konu"].get("seri"), "unvan": s["konu"].get("unvan"),
                          "saglayici": s["yayinci"].get("CN") or s["yayinci"].get("O"),
                          "imza_zamani": None, "zaman_damgasi": False, "zaman_damgasi_saati": None})
    return sonuc


def imza_verisinden_imzalayanlar(ham: bytes) -> list:
    """Ham imza dosyası (DER, BER, Base64/PEM veya XML) → imzalayan listesi."""
    adaylar = [ham]
    if not ham[:1] == b"\x30":
        metin = re.sub(rb"-----[A-Z0-9 ]+-----", b"", ham)
        try:
            adaylar.append(base64.b64decode(re.sub(rb"\s+", b"", metin), validate=False))
        except Exception:
            pass
    for veri in adaylar:
        imzacilar = pkcs7_imzalayanlari_coz(veri)
        if imzacilar:
            return imzacilar
    return _xades_sertifikalari(ham)


def _imzalayan_metni(imzacilar):
    return "; ".join(i["ad"] for i in imzacilar if i.get("ad"))


def _imza_sonucuna_yaz(sonuc, imzacilar):
    sonuc["durum"] = "bulundu" if _imzalayan_metni(imzacilar) else "okunamadi"
    sonuc["imzalayanlar"] = imzacilar
    sonuc["imzalayan"] = _imzalayan_metni(imzacilar) or None
    saglayicilar = sorted({i["saglayici"] for i in imzacilar if i.get("saglayici")})
    sonuc["saglayici"] = ", ".join(saglayicilar) or None
    zamanlar = [i["imza_zamani"] for i in imzacilar if i.get("imza_zamani")]
    if zamanlar and not sonuc.get("tarih"):
        sonuc["tarih"] = zamanlar[0]
    if any(i.get("zaman_damgasi") for i in imzacilar):
        sonuc["zaman_damgasi"] = True
        sonuc["zaman_damgasi_saati"] = next((i["zaman_damgasi_saati"] for i in imzacilar if i.get("zaman_damgasi_saati")), None)


def eimza_bilgisi_al(dosya_yolu: str) -> dict:
    """durum: 'yok' (imza izi yok), 'bulundu' (imzalayan okundu), 'okunamadi' (iz var, imzalayan okunamadı).
    Hiçbir durum imzanın geçerli olduğu anlamına gelmez."""
    sonuc = {"durum": "yok", "imzalayan": None, "imzalayanlar": [], "saglayici": None,
             "zaman_damgasi": False, "zaman_damgasi_saati": None, "tarih": None}
    uz = os.path.splitext(dosya_yolu)[1].lower()
    try:
        if uz == ".udf":
            _udf_imzasi(dosya_yolu, sonuc)
        elif uz == ".pdf":
            _pdf_imzasi(dosya_yolu, sonuc)
    except (OSError, zipfile.BadZipFile, KeyError):
        sonuc["durum"] = "okunamadi"
    sonuc["aciklama"] = {
        "yok": "Bu belgede e-imza bulunamadı.",
        "bulundu": "e-İmza bulundu. Geçerliliği bu programda doğrulanmaz.",
        "okunamadi": "e-İmza izi var ama imzalayan okunamadı. Belge imzalı kabul edilmemelidir.",
    }[sonuc["durum"]]
    return sonuc


_IMZA_DOSYASI = re.compile(r"sign(?![^/]*\.(png|jpe?g|gif|bmp|css)$)[^/]*$|\.(sgn|p7s|sig)$", re.I)     # “design.png” imza değildir


def _udf_imzasi(yol, sonuc):
    with zipfile.ZipFile(yol) as zf:
        hamlar = [zf.read(ad) for ad in zf.namelist() if _IMZA_DOSYASI.search(ad)]
        if hamlar:
            imzacilar = []
            for ham in hamlar:
                imzacilar += [i for i in imza_verisinden_imzalayanlar(ham)
                              if _kisi(i) not in set(map(_kisi, imzacilar))]
        else:
            xml = zf.read("content.xml") if "content.xml" in zf.namelist() else b""
            if not re.search(rb"<(?:\w+:)?Signature[\s>]", xml):
                return
            imzacilar = _xades_sertifikalari(xml)
    _imza_sonucuna_yaz(sonuc, imzacilar)


def _pdf_imzasi(yol, sonuc):
    with open(yol, "rb") as f:
        veri = f.read()
    if b"/ByteRange" not in veri:
        return
    # PAdES: her imza sözlüğünün /Contents <hex> alanı bir PKCS#7/CAdES yapısıdır
    imzacilar = []
    for blok in re.findall(rb"/Contents\s*<([0-9A-Fa-f\s]{200,})>", veri):
        hex_metin = re.sub(rb"\s+", b"", blok).decode("ascii")
        der = bytes.fromhex(hex_metin[:len(hex_metin) // 2 * 2])
        imzacilar += [i for i in pkcs7_imzalayanlari_coz(der) if _kisi(i) not in set(map(_kisi, imzacilar))]
    _imza_sonucuna_yaz(sonuc, imzacilar)
    # Tarih imzanın kendi kaydından alınır; belgedeki bir notun tarihi imza tarihi sanılmasın
    m = next(filter(None, (re.search(rb"/M\s*\(D:([0-9]{14})", n) for n in re.split(rb"\bendobj\b", veri)
                           if b"/ByteRange" in n)), None)
    if m and not sonuc["tarih"]:
        try:
            sonuc["tarih"] = datetime.datetime.strptime(m.group(1).decode(), "%Y%m%d%H%M%S").strftime("%d.%m.%Y %H:%M:%S")
        except ValueError:
            pass
    if b"/ETSI.RFC3161" in veri:
        sonuc["zaman_damgasi"] = True
