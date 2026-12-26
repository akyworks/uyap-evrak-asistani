"""Evrak özetini bilgisayarda çıkaran yapay zekâ modeli: indirme yeri, belge türü, ekran kartı seçimi."""
import json
import os
import re
import sys
import threading

from .ayarlar import AYAR_DOSYA_YOLU, ayar_kaydet, ayarlari_yukle
from .ortak import IS_MAC, kaynak_yolu, uygulama_komutu


# Google Gemma 4 E2B (Apache 2.0 lisanslı; ticari kullanım serbest)
AI_MODEL_ADI = "Gemma 4 E2B"
AI_MODEL_DOSYA_ADI = "gemma-4-E2B-it-Q4_K_M.gguf"
AI_MODEL_URL = "https://huggingface.co/unsloth/gemma-4-E2B-it-GGUF/resolve/main/gemma-4-E2B-it-Q4_K_M.gguf"
AI_MODEL_BOYUT_METNI = "3,1 GB"
# Önceki sürümlerin indirdiği, artık kullanılmayan modeller (açılışta silinir)
AI_ESKI_MODEL_DOSYALARI = ("Qwen2.5-1.5B-Instruct-Q4_K_M.gguf",)
AI_BAGLAM_TOKEN = 16384          # n_ctx: ~15-20 A4 sayfa
AI_CIKTI_TOKEN = 1024            # özet için ayrılan azami token
AI_TEK_PARCA_SINIR = 30000       # bu uzunluğa kadar metin olduğu gibi verilir
AI_GIRIS_KARAKTER = 10000
AI_ORTA_KARAKTER = 5000
AI_SONUC_KARAKTER = 15000


_AI_MODEL_KLASORU_DOSYASI = os.path.join(os.path.dirname(AYAR_DOSYA_YOLU), "model_klasoru.txt")


def ai_varsayilan_model_klasoru() -> str:
    return os.path.join(os.path.dirname(AYAR_DOSYA_YOLU), "models")


def ai_secili_model_klasoru() -> str:
    """Kullanıcının Ayarlar'dan seçtiği klasör ("" = varsayılan). Ulaşılabilir olması gerekmez."""
    try:
        with open(_AI_MODEL_KLASORU_DOSYASI, encoding="utf-8") as f:
            return os.path.expanduser(f.read().strip())
    except OSError:
        return ""


def ai_model_klasoru_ayarla(klasor: str):
    """Seçilen klasörü kaydeder; boş ya da varsayılanla aynıysa seçim kaldırılır."""
    if not klasor or os.path.normpath(klasor) == os.path.normpath(ai_varsayilan_model_klasoru()):
        try:
            os.remove(_AI_MODEL_KLASORU_DOSYASI)
        except OSError:
            pass
        return
    with open(_AI_MODEL_KLASORU_DOSYASI, "w", encoding="utf-8") as f:
        f.write(klasor + "\n")


def ai_model_klasoru() -> str:
    """Modelin bulunduğu klasör.

    Ayarlar'dan bir klasör seçildiyse (model_klasoru.txt) ve o klasör varsa
    (ör. takılı harici disk) model oradan okunur ve oraya indirilir; yoksa
    ayar klasörünün altındaki "models" kullanılır.
    """
    ozel = ai_secili_model_klasoru()
    if ozel and os.path.isdir(ozel):
        return ozel
    klasor = ai_varsayilan_model_klasoru()
    os.makedirs(klasor, exist_ok=True)
    return klasor


def ai_model_yolu() -> str:
    return os.path.join(ai_model_klasoru(), AI_MODEL_DOSYA_ADI)


def ai_eski_modelleri_temizle() -> int:
    """Model değiştiğinde eski sürümün dosyalarını (ve yarım indirmelerini) siler. Kazanılan MB'yi döndürür."""
    kazanilan = 0
    klasor = ai_model_klasoru()
    for ad in AI_ESKI_MODEL_DOSYALARI:
        for yol in (os.path.join(klasor, ad), os.path.join(klasor, ad + ".part")):
            try:
                if os.path.exists(yol):
                    boyut = os.path.getsize(yol)
                    os.remove(yol)
                    kazanilan += boyut
            except OSError:
                pass
    return kazanilan // (1024 * 1024)


def ai_model_indirildi() -> bool:
    yol = ai_model_yolu()
    try:
        if os.path.getsize(yol) < 100 * 1024 * 1024:
            return False
        with open(yol, "rb") as f:
            return f.read(4) == b"GGUF"
    except OSError:
        return False


def ai_kutuphane_mevcut() -> bool:
    import importlib.util
    return importlib.util.find_spec("llama_cpp") is not None


def ai_metni_hazirla(metin: str):
    """Token stratejisi: ≤30.000 karakter tek parça; daha uzunsa
    giriş (ilk 10.000) + gelişme (ortadan 5.000) + sonuç/hüküm (son 15.000).
    (hazir_metin, kirpildi_mi) döndürür."""
    metin = re.sub(r"[ \t ]+", " ", metin)
    metin = re.sub(r" *\n *", "\n", metin)
    metin = re.sub(r"\n{3,}", "\n\n", metin).strip()

    if len(metin) <= AI_TEK_PARCA_SINIR:
        return metin, False

    giris = metin[:AI_GIRIS_KARAKTER]
    sonuc = metin[-AI_SONUC_KARAKTER:]
    # Gelişme bölümü giriş ile sonuç arasındaki boşluğun tam ortasından alınır (çakışma olmaz)
    bosluk_bas, bosluk_son = AI_GIRIS_KARAKTER, len(metin) - AI_SONUC_KARAKTER
    bosluk = bosluk_son - bosluk_bas
    orta_bas = bosluk_bas + max(0, (bosluk - AI_ORTA_KARAKTER) // 2)
    orta = metin[orta_bas:min(bosluk_son, orta_bas + AI_ORTA_KARAKTER)]

    ayrac = "\n\n[... belgenin bu kısmı uzunluk nedeniyle atlanmıştır ...]\n\n"
    return giris + ayrac + orta + ayrac + sonuc, True


AI_SISTEM_MESAJI = (
    "Sen Türk hukukunda deneyimli bir avukat asistanısın. Görevin hukuki evrakı Türkçe, kısa ve doğru özetlemektir. "
    "Yalnızca belgede yazan bilgileri kullan; isim, tarih ve tutarları belgede yazdığı gibi aynen aktar, hiçbir bilgi uydurma. "
    "Belgede olmayan bilgi için 'Belirtilmemiş' yaz."
)

_DAVA_DISI = "- Bu evrak bir dava belgesi DEĞİLDİR: 'davacı', 'davalı', 'mahkeme', 'hüküm' veya 'karar verilmiştir' ifadelerini kullanma.\n"

# Her belge türü için: görünen ad, türe özel kurallar, özet biçimi
AI_BELGE_TURLERI = {
    "sozlesme": {
        "ad": "Sözleşme",
        "kurallar": _DAVA_DISI +
            "- Tarafları sözleşmedeki sıfatlarıyla yaz (kiraya veren / kiracı, satıcı / alıcı, işveren / işçi, "
            "yüklenici / iş sahibi, hizmet veren / hizmet alan vb.). Adres, kimlik ve vergi numarası yazma.\n"
            "- Sözleşme maddelerini aynen kopyalama; her bilgiyi en fazla 20 kelimelik kendi cümlenle özetle. "
            "Bir bilgiyi yalnızca bir başlık altında yaz, tekrar etme.\n"
            "- Sözleşmenin konusu, neyin karşılığında ne yapıldığıdır (örn. 'X adresindeki taşınmazın büro olarak kiralanması').\n"
            "- Bedel başlığında sözleşmedeki ana tutarı (kira bedeli, satış bedeli, hizmet bedeli) mutlaka yaz.\n",
        "bicim":
            "BELGE TÜRÜ: <sözleşmenin adı, örn. Kira Sözleşmesi>\n"
            "TARAFLAR:\n• <sıfatı>: <ad / unvan>\n• <sıfatı>: <ad / unvan>\n"
            "SÖZLEŞMENİN KONUSU: <tek cümle>\n"
            "SÜRE VE ÖNEMLİ TARİHLER:\n• <başlangıç, bitiş, yenileme, teslim tarihleri>\n"
            "BEDEL VE ÖDEME KOŞULLARI:\n• <ana tutar, ödeme günü, artış, depozito/teminat>\n"
            "TARAFLARIN TEMEL YÜKÜMLÜLÜKLERİ:\n• <en fazla 4 kısa madde>\n"
            "CEZAİ ŞART, FESİH VE UYUŞMAZLIK:\n• <cezai şart, fesih koşulları, yetkili mahkeme/icra dairesi veya tahkim>\n"
            "DİKKAT EDİLMESİ GEREKEN HUSUSLAR:\n• <en fazla 3 kısa madde>",
    },
    "dilekce": {
        "ad": "Dilekçe (Dava / Cevap / Beyan)",
        "kurallar":
            "- Davacı davayı açan kişi veya şirkettir; vekil onun avukatıdır. Bunları karıştırma.\n"
            "- Dilekçedeki talepler henüz karara bağlanmamıştır: 'talep edilmiştir' de, 'karar verilmiştir' deme.\n",
        "bicim":
            "BELGE TÜRÜ: <dava dilekçesi, cevap dilekçesi, beyan dilekçesi vb.>\n"
            "MAHKEME / DOSYA NO: <varsa>\n"
            "TARAFLAR:\n• Davacı: <ad>\n• Davalı: <ad>\n• Vekiller: <avukat adları>\n"
            "DAVA KONUSU: <tek cümle>\n"
            "ÖNEMLİ TARİHLER VE TUTARLAR:\n• <tarih veya tutar ve neyle ilgili olduğu>\n"
            "İDDİALAR / AÇIKLAMALAR:\n• <en fazla 6 kısa madde>\n"
            "DELİLLER: <kısaca>\n"
            "TALEP SONUCU: <dilekçede istenen>",
    },
    "karar": {
        "ad": "Mahkeme Kararı",
        "kurallar":
            "- Davacı davayı açan taraftır; vekiller tarafların avukatlarıdır. Davacı ile davacı vekilini karıştırma.\n"
            "- Hüküm bölümünü belgede yazdığı gibi, madde madde aktar.\n",
        "bicim":
            "BELGE TÜRÜ: <gerekçeli karar, ara karar vb.>\n"
            "MAHKEME / ESAS NO / KARAR NO: <varsa>\n"
            "TARAFLAR:\n• Davacı: <ad>\n• Davalı: <ad>\n• Vekiller: <avukat adları>\n"
            "DAVA KONUSU: <tek cümle>\n"
            "TARAFLARIN İDDİA VE SAVUNMALARI:\n• <kısaca>\n"
            "MAHKEMENİN GEREKÇESİ:\n• <en fazla 4 kısa madde>\n"
            "HÜKÜM:\n• <hüküm maddeleri>\n"
            "KANUN YOLU VE SÜRE: <istinaf/temyiz ve süresi>",
    },
    "ihtarname": {
        "ad": "İhtarname",
        "kurallar": _DAVA_DISI +
            "- İhtarnamede taraflar 'ihtar eden (keşideci)' ve 'muhatap'tır.\n",
        "bicim":
            "BELGE TÜRÜ: İhtarname\n"
            "İHTAR EDEN: <ad>\nMUHATAP: <ad>\nNOTERLİK / YEVMİYE NO: <varsa>\n"
            "İHTARIN KONUSU: <tek cümle>\n"
            "TALEP EDİLEN: <ödeme, tahliye, ifa vb.; tutar varsa yaz>\n"
            "VERİLEN SÜRE: <gün>\n"
            "AKSİ HALDE: <ihtar edenin başvuracağı yollar>",
    },
    "bilirkisi": {
        "ad": "Bilirkişi Raporu",
        "kurallar": "- Bilirkişinin tespitlerini ve vardığı sonucu belgede yazdığı gibi aktar; kendi yorumunu ekleme.\n",
        "bicim":
            "BELGE TÜRÜ: Bilirkişi Raporu\n"
            "MAHKEME / DOSYA NO: <varsa>\nBİLİRKİŞİ: <ad, uzmanlık>\n"
            "İNCELEME KONUSU: <tek cümle>\n"
            "YAPILAN İNCELEMELER:\n• <kısaca>\n"
            "TESPİTLER:\n• <en fazla 6 kısa madde, tutarlarla>\n"
            "SONUÇ VE KANAAT: <bilirkişinin vardığı sonuç>",
    },
    "icra": {
        "ad": "İcra Belgesi",
        "kurallar": "- İcra belgelerinde taraflar 'alacaklı' ve 'borçlu'dur; 'davacı' veya 'davalı' kullanma.\n",
        "bicim":
            "BELGE TÜRÜ: <ödeme emri, takip talebi, haciz tutanağı vb.>\n"
            "İCRA DAİRESİ / DOSYA NO: <varsa>\n"
            "ALACAKLI: <ad>\nBORÇLU: <ad>\nVEKİLLER: <varsa>\n"
            "TAKİP TÜRÜ: <ilamsız, ilamlı, kambiyo vb.>\n"
            "ALACAK KALEMLERİ:\n• <asıl alacak, faiz, masraf ve tutarları>\n"
            "SÜRELER VE UYARILAR:\n• <ödeme/itiraz süreleri>\n"
            "ÖZET: <kısaca>",
    },
    "genel": {
        "ad": "Diğer / Genel Belge",
        "kurallar": "- Belge bir dava belgesi değilse 'davacı' ve 'davalı' kelimelerini kullanma; kişileri belgedeki sıfatlarıyla yaz.\n",
        "bicim":
            "BELGE TÜRÜ: <belgenin ne olduğu>\n"
            "İLGİLİ KİŞİ VE KURUMLAR:\n• <sıfatı>: <ad / unvan>\n"
            "KONU: <tek cümle>\n"
            "ÖNEMLİ TARİHLER VE TUTARLAR:\n• <tarih veya tutar ve neyle ilgili olduğu>\n"
            "ÖZET:\n• <en fazla 6 kısa madde>\n"
            "SONUÇ / İSTENEN İŞLEM: <varsa>",
    },
}


def _tr_kucuk(metin: str) -> str:
    return metin.replace("İ", "i").replace("I", "ı").lower()


# (tür, desen, başlıkta bulunursa puan, gövdede bulunursa puan) — başlık: ilk 400 karakter
_TUR_IPUCLARI = [
    ("karar", r"gerekçeli karar", 7, 3),
    ("karar", r"\bhüküm\s*:", 4, 4),
    ("karar", r"karar no\s*:", 4, 2),
    ("karar", r"karar tarihi", 3, 2),
    ("karar", r"açıkça okunup usulen anlatıldı|oy birliği(yle)? karar verildi|oybirliğiyle karar", 4, 4),
    ("karar", r"(istinaf|temyiz) yolu açık", 2, 2),
    ("dilekce", r"hakimliğine|başkanlığına|mahkemesi'?ne\b", 5, 1),
    ("dilekce", r"(dava|cevap|beyan|itiraz) dilekçesi", 4, 1),
    ("dilekce", r"sonuç ve (istem|talep)", 3, 3),
    ("dilekce", r"arz ve talep ederi[mz]|talep ederi[mz]|arz ederi[mz]", 2, 3),
    ("dilekce", r"açıklamalar\s*:", 2, 2),
    ("sozlesme", r"sözleşme(si)?\b", 5, 0),
    ("sozlesme", r"işbu sözleşme", 3, 4),
    ("sozlesme", r"\bmadde\s*\d+\b|\b\d+\.\s*madde\b", 2, 3),
    ("sozlesme", r"kiraya veren|\bkiracı|\bsatıcı|\balıcı|\bişveren|\byüklenici|iş sahibi|hizmet (veren|alan)", 2, 2),
    ("sozlesme", r"imza altına alınmıştır|nüsha olarak|taraflarca (okunarak )?imza", 2, 3),
    ("ihtarname", r"ihtarname", 7, 2),
    ("ihtarname", r"ihtar eden|keşideci", 3, 3),
    ("ihtarname", r"\bmuhatap", 2, 2),
    ("bilirkisi", r"bilirkişi (kurulu )?raporu", 7, 2),
    ("bilirkisi", r"sonuç ve kanaat|kanaatimizdir|kanaatindeyim|takdiri sayın mahkemeye", 3, 3),
    ("bilirkisi", r"(inceleme|görev) konusu", 2, 2),
    ("icra", r"ödeme emri", 7, 3),
    ("icra", r"icra (müdürlüğü|dairesi)", 3, 2),
    ("icra", r"takip talebi|ilamsız takip|ilamlı takip|takip türü", 3, 2),
    ("icra", r"\balacaklı\s*:|\bborçlu\s*:", 2, 2),
]


def belge_turu_tespit(metin: str) -> str:
    """Anahtar kelime puanlamasıyla belge türünü belirler (küçük modele bırakmaktan daha güvenilir)."""
    govde = _tr_kucuk(metin[:60000])
    baslik = govde[:400]
    puan = {}
    for tur, desen, baslik_puani, govde_puani in _TUR_IPUCLARI:
        if re.search(desen, baslik):
            puan[tur] = puan.get(tur, 0) + baslik_puani
        elif re.search(desen, govde):
            puan[tur] = puan.get(tur, 0) + govde_puani
    if not puan:
        return "genel"
    en_iyi = max(puan, key=puan.get)
    return en_iyi if puan[en_iyi] >= 4 else "genel"


def ai_kullanici_mesaji(metin: str, tur: str) -> str:
    # Talimatlar metinden SONRA verilir: küçük modeller en son okuduklarına daha iyi uyar
    t = AI_BELGE_TURLERI.get(tur, AI_BELGE_TURLERI["genel"])
    return (
        f"=== EVRAK BAŞLANGICI ===\n{metin}\n=== EVRAK SONU ===\n\n"
        f"Bu evrakın türü: {t['ad'].upper()}.\n"
        "Yukarıdaki evrakı özetle. Dikkat edilecek kurallar:\n"
        f"{t['kurallar']}"
        "- İsim, tarih ve tutarları belgede yazdığı gibi aynen aktar.\n"
        "- Düz metin yaz; Markdown, ** veya # kullanma.\n\n"
        f"Özeti tam olarak şu biçimde yaz:\n{t['bicim']}"
    )


# ----------------------------------------------------------------------------
# AI İŞLEM BİRİMİ: İŞLEMCİ (CPU) / EKRAN KARTI (GPU, Vulkan)
# 'ai_motor' klasörü (ai_motor_hazirla.py ile üretilir) varsa resmi llama.cpp Vulkan
# DLL'leri kullanılır; yoksa llama-cpp-python'un yerleşik CPU kütüphanesine düşülür.
# Ekran kartı seçimi süreç başına bir kez yapılabildiği için kart algılama ve ilk
# doğrulama ayrı alt süreçte yapılır: bozuk bir sürücü çökerse ana uygulama etkilenmez.
# ----------------------------------------------------------------------------
AI_ISLEM_BIRIMLERI = {"otomatik": "Otomatik", "cpu": "İşlemci", "gpu": "Ekran Kartı"}
AI_GPU_ASGARI_BELLEK_MB = 3800      # Otomatik modda harici kartın modeli tamamen taşıyabilmesi için
_AI_MOTOR_DURUMU = None             # Bu süreçte hazırlanan motor: {"motor": "vulkan"|"yerlesik", "vk": int|None}
_AI_GPU_ONBELLEK = None             # Algılanan ekran kartları (süreç başına bir kez)
_GGML_TUR = {1: "harici", 2: "dahili"}   # ggml_backend_dev_type: 0=CPU, 1=GPU, 2=IGPU


def ai_motor_klasoru():
    yol = kaynak_yolu("ai_motor")
    gerekli = ("llama.dll", "ggml.dll", "ggml-base.dll", "ggml-vulkan.dll")
    return yol if all(os.path.isfile(os.path.join(yol, f)) for f in gerekli) else None


def _ggml_kutuphaneleri(motor):
    import ctypes
    reg = ctypes.CDLL(os.path.join(motor, "ggml.dll"))
    base = ctypes.CDLL(os.path.join(motor, "ggml-base.dll"))

    def fn(ad, restype, argtypes):
        for lib in (reg, base):
            try:
                f = getattr(lib, ad)
            except AttributeError:
                continue
            f.restype, f.argtypes = restype, argtypes
            return f
        raise AttributeError(ad)
    return fn


def _ai_motoru_hazirla(vk):
    """Arka uçları yükler. vk: görünür Vulkan cihazı (None = yalnızca işlemci). Süreç başına bir kez çalışır."""
    global _AI_MOTOR_DURUMU
    if _AI_MOTOR_DURUMU is not None:
        return _AI_MOTOR_DURUMU
    motor = ai_motor_klasoru()
    # llama_cpp önceden içe aktarıldıysa yerleşik DLL'leri yüklemiştir; farklı sürüm DLL'leri karıştırılmamalı
    if not motor or "llama_cpp.llama_cpp" in sys.modules:
        _AI_MOTOR_DURUMU = {"motor": "yerlesik", "vk": None}
        return _AI_MOTOR_DURUMU
    import ctypes
    os.environ["GGML_VK_VISIBLE_DEVICES"] = str(vk) if vk is not None else "-1"
    os.environ["LLAMA_CPP_LIB_PATH"] = motor
    os.add_dll_directory(motor)
    fn = _ggml_kutuphaneleri(motor)
    fn("ggml_backend_load_all_from_path", None, [ctypes.c_char_p])(motor.encode("mbcs"))
    _AI_MOTOR_DURUMU = {"motor": "vulkan", "vk": vk}
    return _AI_MOTOR_DURUMU


def _ai_alt_surec(argumanlar, zaman_asimi):
    """Uygulamanın kendisini alt süreç olarak çalıştırır; JSON sonucunu döndürür (çökme/zaman aşımında None)."""
    import subprocess, tempfile
    fd, cikti = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    try:
        subprocess.run(uygulama_komutu() + list(argumanlar) + [cikti], timeout=zaman_asimi, cwd=kaynak_yolu(""),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                       creationflags=0x08000000 if os.name == "nt" else 0)   # CREATE_NO_WINDOW
        if os.path.getsize(cikti) > 0:
            with open(cikti, encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    finally:
        try:
            os.remove(cikti)
        except OSError:
            pass
    return None


def ai_gpu_listele():
    """Ekran kartlarını alt süreçte algılar: [{'vk', 'ad', 'tur': 'harici'|'dahili', 'bellek_mb'}]."""
    global _AI_GPU_ONBELLEK
    if _AI_GPU_ONBELLEK is None:
        if not ai_motor_klasoru():
            _AI_GPU_ONBELLEK = []
        else:
            sonuc = _ai_alt_surec(["--ai-cihazlar"], 60) or []
            _AI_GPU_ONBELLEK = [
                {"vk": int(c["ad"][6:]), "ad": c["aciklama"], "tur": _GGML_TUR[c["tur"]], "bellek_mb": c["toplam_mb"]}
                for c in sonuc if c.get("tur") in _GGML_TUR and c.get("ad", "").startswith("Vulkan")
            ]
    return _AI_GPU_ONBELLEK


def ai_cihaz_sec(mod, gpular):
    """Ayara ve donanıma göre cihaz seçer: (vulkan_no veya None, açıklama)."""
    harici = sorted((g for g in gpular if g["tur"] == "harici"), key=lambda g: -g["bellek_mb"])
    dahili = [g for g in gpular if g["tur"] == "dahili"]
    if mod == "cpu":
        return None, "İşlemci (CPU)"
    if mod == "otomatik":
        # Dahili kartlar (Intel Iris Xe vb.) genelde işlemciden yavaştır; otomatikte atlanır
        if harici and harici[0]["bellek_mb"] >= AI_GPU_ASGARI_BELLEK_MB:
            return harici[0]["vk"], harici[0]["ad"]
        return None, "İşlemci (CPU)"
    aday = (harici or dahili or [None])[0]
    if aday is None:
        return None, "İşlemci (CPU) — ekran kartı bulunamadı"
    return aday["vk"], aday["ad"]


def ai_metal_destekli() -> bool:
    """macOS: kurulu llama-cpp-python Metal (ekran kartı) desteğiyle derlenmiş mi?"""
    if not IS_MAC:
        return False
    try:
        import llama_cpp
        return bool(llama_cpp.llama_supports_gpu_offload())
    except Exception:
        return False


def _ai_cihazlari_yaz(cikti):
    """Alt süreç: tüm Vulkan cihazlarını listeler."""
    import ctypes
    sonuc = []
    motor = ai_motor_klasoru()
    if motor:
        os.add_dll_directory(motor)
        fn = _ggml_kutuphaneleri(motor)
        fn("ggml_backend_load_all_from_path", None, [ctypes.c_char_p])(motor.encode("mbcs"))
        dev_get = fn("ggml_backend_dev_get", ctypes.c_void_p, [ctypes.c_size_t])
        ad = fn("ggml_backend_dev_name", ctypes.c_char_p, [ctypes.c_void_p])
        aciklama = fn("ggml_backend_dev_description", ctypes.c_char_p, [ctypes.c_void_p])
        tur = fn("ggml_backend_dev_type", ctypes.c_int, [ctypes.c_void_p])
        bellek = fn("ggml_backend_dev_memory", None, [ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)])
        for i in range(fn("ggml_backend_dev_count", ctypes.c_size_t, [])()):
            d = dev_get(i)
            bos, toplam = ctypes.c_size_t(), ctypes.c_size_t()
            bellek(d, ctypes.byref(bos), ctypes.byref(toplam))
            sonuc.append({"ad": ad(d).decode(errors="replace"), "aciklama": aciklama(d).decode(errors="replace"),
                          "tur": tur(d), "toplam_mb": toplam.value // 1048576})
    with open(cikti, "w", encoding="utf-8") as f:
        json.dump(sonuc, f, ensure_ascii=False)


def _ai_gpu_dogrula_yaz(vk, cikti):
    """Alt süreç: modeli verilen ekran kartında yükleyip kısa bir cevap üretir."""
    sonuc = {"basarili": False}
    try:
        _ai_motoru_hazirla(int(vk))
        from llama_cpp import Llama, LLAMA_SPLIT_MODE_NONE
        llm = Llama(model_path=ai_model_yolu(), n_ctx=2048, n_gpu_layers=-1, split_mode=LLAMA_SPLIT_MODE_NONE,
                    main_gpu=0, verbose=False)
        r = llm.create_chat_completion(messages=[{"role": "user", "content": "1+1 kaçtır? Yalnızca sayıyla cevap ver."}],
                                       max_tokens=4, temperature=0)
        sonuc = {"basarili": bool(r["choices"][0]["message"]["content"].strip())}
    except Exception as e:
        sonuc = {"basarili": False, "hata": f"{type(e).__name__}: {e}"[:300]}
    with open(cikti, "w", encoding="utf-8") as f:
        json.dump(sonuc, f, ensure_ascii=False)


class AiOzetMotoru:
    """llama-cpp-python modelini tek sefer yükler ve süreç içinde paylaşır."""
    _llm = None
    _kilit = threading.Lock()
    cihaz_aciklama = ""

    @classmethod
    def yuklu_mu(cls):
        return cls._llm is not None

    @classmethod
    def _cihaz_belirle(cls, durum_bildir=None):
        """(vulkan_no veya None, açıklama). Seçilen kart ilk kez kullanılacaksa alt süreçte doğrulanır."""
        ayarlar = ayarlari_yukle()
        mod = ayarlar.get("ai_islem_birimi", "otomatik")
        if IS_MAC:
            # Apple Silicon: llama.cpp Metal ile ekran kartını doğrudan kullanır (ayrı motor/doğrulama gerekmez)
            if mod != "cpu" and ai_metal_destekli():
                return "metal", "Apple ekran kartı (Metal)"
            return None, "İşlemci (CPU)"
        if mod == "cpu" or not ai_motor_klasoru():
            return None, "İşlemci (CPU)"
        if durum_bildir:
            durum_bildir("algiliyor")
        vk, aciklama = ai_cihaz_sec(mod, ai_gpu_listele())
        if vk is None:
            return None, aciklama
        dogrulama = dict(ayarlar.get("ai_gpu_dogrulama", {}))
        if aciklama not in dogrulama:
            if durum_bildir:
                durum_bildir("dogruluyor")
            sonuc = _ai_alt_surec(["--ai-gpu-dogrula", str(vk)], 240) or {"basarili": False}
            dogrulama[aciklama] = bool(sonuc.get("basarili"))
            ayar_kaydet("ai_gpu_dogrulama", dogrulama)
        if not dogrulama[aciklama]:
            return None, f"İşlemci (CPU) — {aciklama} doğrulanamadı"
        return vk, aciklama

    @classmethod
    def yukle(cls, durum_bildir=None):
        if cls._llm is None:
            vk, aciklama = cls._cihaz_belirle(durum_bildir)
            hazir = _ai_motoru_hazirla(None if vk == "metal" else vk)
            if vk is not None and vk != "metal" and hazir["vk"] != vk:
                # Arka uçlar bu oturumda başka ayarla yüklendi; kart değişikliği yeniden başlatınca geçerli olur
                vk, aciklama = None, "İşlemci (CPU) — kart değişikliği için uygulamayı yeniden başlatın"
            if durum_bildir:
                durum_bildir("yukleniyor")
            from llama_cpp import Llama, LLAMA_SPLIT_MODE_NONE
            cekirdek = os.cpu_count() or 4
            ortak = dict(
                model_path=ai_model_yolu(),
                n_ctx=AI_BAGLAM_TOKEN,
                n_threads=max(1, cekirdek // 2),     # üretim: fiziksel çekirdek sayısı civarı
                n_threads_batch=max(1, cekirdek),   # belge okuma (prefill): tüm çekirdekler
                n_batch=512,
                verbose=False,
            )
            if vk is not None:
                try:
                    cls._llm = Llama(n_gpu_layers=-1, split_mode=LLAMA_SPLIT_MODE_NONE, main_gpu=0, **ortak)
                except Exception as e:
                    # Ekran kartı belleği yetmedi vb. → işlemciye dön
                    cls._llm = None
                    aciklama = f"İşlemci (CPU) — ekran kartında hata: {str(e)[:80]}"
            if cls._llm is None:
                cls._llm = Llama(n_gpu_layers=0, **ortak)
            cls.cihaz_aciklama = aciklama
        return cls._llm

    @classmethod
    def bosalt(cls):
        """Modeli bellekten çıkarır (dosya kilidini bırakmak için silmeden önce gerekli)."""
        if cls._llm is not None:
            try:
                cls._llm.close()
            except Exception:
                pass
            cls._llm = None
            import gc
            gc.collect()

    @classmethod
    def mesajlari_hazirla(cls, llm, metin, tur="genel"):
        """Bağlam penceresine sığmayan metni orantılı kısaltır."""
        sinir = AI_BAGLAM_TOKEN - AI_CIKTI_TOKEN - 128
        for _ in range(6):
            mesajlar = [
                {"role": "system", "content": AI_SISTEM_MESAJI},
                {"role": "user", "content": ai_kullanici_mesaji(metin, tur)},
            ]
            kaba = "\n".join(m["content"] for m in mesajlar)
            token_sayisi = len(llm.tokenize(kaba.encode("utf-8"), add_bos=False)) + 32
            if token_sayisi <= sinir:
                return mesajlar, token_sayisi
            oran = sinir / token_sayisi * 0.95
            kes = int(len(metin) * oran)
            # Baştan ve sondan koru, ortadan kırp (hüküm kısmı sondadır)
            bas = int(kes * 0.4)
            metin = metin[:bas] + "\n\n[... kısaltıldı ...]\n\n" + metin[-(kes - bas):]
        return mesajlar, token_sayisi
