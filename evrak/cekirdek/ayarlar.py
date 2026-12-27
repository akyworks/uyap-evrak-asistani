"""Kullanıcı ayarları. Dosyanın yeri ve adları 2.x ile aynıdır; eski tercihler korunur."""
import json
import os

from .ortak import IS_MAC, dosyaya_yaz

VARSAYILAN = {
    "tema": "Light",
    "avukat_bilgisi": "",
    "kase_baslik": "ASLI GİBİDİR",
    "kase_konum": "Sağ Alt",
    "kase_renk": "kirmizi",
    "filigran_metin": "TASLAKTIR",
    "filigran_renk": "Gri",
    "filigran_opaklik": 0.25,
    "filigran_arkada": True,
    "fihrist_aktif": False,
    "fihrist_baslik": "EK LİSTESİ",
    "fihrist_konum": "Başa",
    "ek_kapagi": False,
    "delil_listesi": False,
    "delil_turu": "UDF",
    "otomatik_guncelleme_kontrol": True,
    "birlikte_ac": True,
}


def _ayar_dosya_yolu() -> str:
    if os.name == "nt":
        klasor = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "UyapAsistani")
    elif IS_MAC:
        klasor = os.path.expanduser("~/Library/Application Support/UyapAsistani")
    else:
        klasor = os.path.expanduser("~/.config/uyap_asistani")
    try:
        os.makedirs(klasor, exist_ok=True)
    except OSError:
        klasor = os.path.expanduser("~")
    return os.path.join(klasor, "app_settings.dat")


AYAR_DOSYA_YOLU = _ayar_dosya_yolu()


def ayarlari_yukle() -> dict:
    ayarlar = dict(VARSAYILAN)
    try:
        with open(AYAR_DOSYA_YOLU, encoding="utf-8") as f:
            ayarlar.update(json.load(f))
    except (OSError, ValueError, TypeError):
        pass     # dosya yok ya da bozuk: varsayılanlarla devam
    return ayarlar


def ayar_kaydet(anahtar: str, deger) -> bool:
    """Kaydedilemezse False döner; program çalışmaya devam eder."""
    ayarlar = ayarlari_yukle()
    if os.path.exists(AYAR_DOSYA_YOLU):
        try:
            with open(AYAR_DOSYA_YOLU, "rb"):
                pass
        except OSError:
            return False            # okunamayan ayarların üzerine varsayılanlar yazılmasın
    ayarlar[anahtar] = deger

    def yaz(gecici):
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump(ayarlar, f, ensure_ascii=False, indent=2)
    try:
        dosyaya_yaz(AYAR_DOSYA_YOLU, yaz)
        return True
    except Exception:
        return False
