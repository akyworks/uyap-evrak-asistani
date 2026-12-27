"""Dava dosyası (.dava): evrakların kopyaları, sıraları, üzerlerindeki işaretler ve birleştirme seçenekleri tek dosyada.

Dosya bir ZIP'tir: dava.json ve evraklar/ klasörü. Açılınca evraklar geçici klasöre çıkarılır; PDF şifreleri kaydedilmez."""
import json
import os
import re
import shutil
import stat
import zipfile

from .belge import Belge, Sayfa
from .isaret import SIRA, Isaret
from .gecici import GeciciKlasor
from .ortak import DESTEKLENEN_UZANTILAR, IslemHatasi, dosyaya_yaz, ilerleme_yok, uzanti

UZANTI, SURUM = ".dava", 1
_ACILAMADI = "Dava dosyası açılamadı. Dosya bozuk ya da eksik olabilir."


def _isaret_yaz(i) -> dict:
    return dict(tur=i.tur, kutu=list(i.kutu), metin=i.metin, renk=list(i.renk), aci=i.aci, punto=i.punto)


def _isaret_oku(d) -> Isaret:
    if d["tur"] not in SIRA:
        raise ValueError(d["tur"])
    (x0, y0, x1, y1), (r, g, b) = map(float, d["kutu"]), map(int, d["renk"])
    return Isaret(d["tur"], (x0, y0, x1, y1), str(d["metin"]), (r, g, b), int(d["aci"]) % 360, float(d["punto"]))


def kaydet(hedef, evraklar, calismalar, ayarlar, ilerleme=ilerleme_yok) -> None:
    """evraklar: listedeki yollar, sırasıyla. calismalar: {yol: düzenlenmiş sayfalar}. Değişmeyen evrakta yer almaz."""
    dosyalar = {}               # yol → sıra

    def no(yol):
        return dosyalar.setdefault(os.path.abspath(yol), len(dosyalar))
    veri = {"surum": SURUM, "ayarlar": ayarlar, "evraklar": [no(y) for y in evraklar], "calismalar": [
        {"evrak": no(yol), "sayfalar": [
            dict(kaynak=no(s.kaynak), kare=s.kare, donus=s.donus, asil=no(s.asil or s.kaynak), asil_kare=s.asil_kare,
                 isaretler=[_isaret_yaz(i) for i in s.isaretler]) for s in sayfalar]}
        for yol, sayfalar in calismalar.items() if sayfalar]}
    eksik = [os.path.basename(y) for y in dosyalar if not os.path.isfile(y)]
    if eksik:
        raise IslemHatasi("Şu evraklar bulunamadı; taşınmış ya da silinmiş olabilir:\n" + "\n".join("• " + a for a in eksik)
                          + "\n\nListeden kaldırıp yeniden ekleyin. Dava dosyası kaydedilmedi.")
    veri["dosyalar"] = [os.path.basename(y) for y in dosyalar]

    def yaz(gecici):
        with zipfile.ZipFile(gecici, "w") as z:
            z.writestr("dava.json", json.dumps(veri, ensure_ascii=False), zipfile.ZIP_DEFLATED)
            for yol, n in dosyalar.items():
                ilerleme(n, len(dosyalar))
                bilgi = zipfile.ZipInfo(_ic_ad(n, yol))
                bilgi.compress_type = (zipfile.ZIP_DEFLATED if uzanti(yol) in (".tif", ".tiff", ".bmp")
                                       else zipfile.ZIP_STORED)         # ötekiler zaten sıkıştırılmış
                with open(yol, "rb") as k, z.open(bilgi, "w", force_zip64=True) as h:
                    shutil.copyfileobj(k, h, 1024 * 1024)
            ilerleme(1, 1)
    try:
        dosyaya_yaz(hedef, yaz)
    except OSError as e:
        raise IslemHatasi(f"Dava dosyası kaydedilemedi. Diskte yer kalmamış ya da bir evrak okunamıyor olabilir.\n{e}")


def _ic_ad(n, ad) -> str:
    return f"evraklar/{n:04d}{uzanti(ad)}"


def _guvenli_ad(ad) -> str:
    """Dosyadan gelen ad klasör dışına çıkamaz; Windows'ta geçersiz harfler değişir."""
    kok, uz = os.path.splitext(re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(ad)).strip(" ."))
    if uz.lower() not in DESTEKLENEN_UZANTILAR:
        raise ValueError(ad)
    kok = kok[:150].strip(" .") or "evrak"
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", kok, re.I):         # Windows'un kendine ayırdığı adlar
        kok = "_" + kok
    return kok + uz


def ac(yol, ilerleme=ilerleme_yok) -> dict:
    """{'evraklar': [yol], 'calismalar': {yol: Belge}, 'ayarlar': {}, 'klasor': geçici klasör}"""
    klasor = GeciciKlasor("evrak-dava-")
    try:
        with zipfile.ZipFile(yol) as z:
            veri = json.loads(z.read("dava.json"))
            if int(veri["surum"]) > SURUM:
                raise IslemHatasi("Bu dava dosyası programın daha yeni bir sürümüyle kaydedilmiş. Programı güncelleyin.")
            yollar = []
            for n, ad in enumerate(veri["dosyalar"]):
                ilerleme(n, len(veri["dosyalar"]))
                alt = os.path.join(klasor.name, str(n))         # aynı adlı evraklar karışmasın
                os.mkdir(alt)
                yollar.append(os.path.join(alt, _guvenli_ad(ad)))
                with z.open(_ic_ad(n, ad)) as k, open(yollar[-1], "wb") as h:
                    shutil.copyfileobj(k, h, 1024 * 1024)
                os.chmod(yollar[-1], stat.S_IREAD)              # Word'de açılan kopyaya yazılıp emek kaybolmasın

        def bul(n):
            if not 0 <= int(n) < len(yollar):
                raise ValueError(n)
            return yollar[int(n)]

        def sayfa_yeri(s):
            kare, donus = int(s["kare"]), int(s["donus"])
            if kare < 0 or donus % 90:
                raise ValueError(s)
            return kare, donus % 360
        calismalar = {}
        for c in veri["calismalar"]:
            sayfalar = [Sayfa(bul(s["kaynak"]), *sayfa_yeri(s),
                              tuple(map(_isaret_oku, s["isaretler"])), asil=bul(s["asil"]), asil_kare=int(s["asil_kare"]),
                              gecici=klasor) for s in c["sayfalar"]]
            if not sayfalar:
                raise ValueError("sayfa yok")
            calismalar[bul(c["evrak"])] = Belge.kurulu(bul(c["evrak"]), sayfalar)
        return {"evraklar": [bul(n) for n in veri["evraklar"]], "calismalar": calismalar,
                "ayarlar": dict(veri["ayarlar"]), "klasor": klasor}
    except (OSError, KeyError, ValueError, TypeError, AttributeError, zipfile.BadZipFile, RuntimeError,
            NotImplementedError, EOFError) as e:
        klasor.cleanup()
        if isinstance(e, OSError) and e.errno == 28:
            raise IslemHatasi("Dava dosyasını açmak için diskte yeterli yer yok.")
        raise IslemHatasi(_ACILAMADI)
    except BaseException:
        klasor.cleanup()
        raise
