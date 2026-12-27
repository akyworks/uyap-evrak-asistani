"""2.x'in yapay zekâ özeti için indirdiği model dosyaları. 3.0 bunları kullanmaz; Ayarlar'dan silinebilir."""
import os

from .ayarlar import AYAR_DOSYA_YOLU

_ADLAR = ("gemma-4-E2B-it-Q4_K_M.gguf", "Qwen2.5-1.5B-Instruct-Q4_K_M.gguf")


def dosyalar() -> list:
    """[(yol, bayt)]: varsayılan klasördeki ve 2.x'te seçilen klasördeki modeller, yarım indirmeler dahil"""
    ayar = os.path.dirname(AYAR_DOSYA_YOLU)
    klasorler = [os.path.join(ayar, "models")]
    try:
        with open(os.path.join(ayar, "model_klasoru.txt"), encoding="utf-8") as f:
            secilen = os.path.expanduser(f.read().strip())
        if os.path.isabs(secilen):
            klasorler.append(secilen)
    except (OSError, ValueError):
        pass
    sonuc = {}
    for yol in (os.path.join(k, ad + ek) for k in klasorler for ad in _ADLAR for ek in ("", ".part")):
        try:
            if os.path.isfile(yol):
                sonuc.setdefault(os.path.realpath(yol), (yol, os.path.getsize(yol)))
        except OSError:
            pass
    return list(sonuc.values())
