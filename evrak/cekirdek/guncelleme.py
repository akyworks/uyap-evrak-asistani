"""Yeni sürüm denetimi. Hiçbir şey indirilmez ya da kurulmaz; yalnızca sürüm sayfası gösterilir."""
import json
import re
import ssl
import urllib.request

import truststore

from evrak import __version__

from .ortak import IslemHatasi

DEPO = "akyworks/uyap-evrak-asistani"


def surum_sayilari(surum: str) -> tuple:
    return tuple(int(x) for x in re.findall(r"\d+", surum)[:3])


def yeni_surum():
    """Yeni sürüm varsa {'surum', 'url'}, güncelse None. Ulaşılamazsa IslemHatasi."""
    istek = urllib.request.Request(f"https://api.github.com/repos/{DEPO}/releases/latest",
                                   headers={"Accept": "application/vnd.github+json",
                                            "User-Agent": f"UyapEvrakAsistani/{__version__}"})
    try:
        # İşletim sisteminin sertifikaları kullanılır (kurumsal ağlarda da çalışır)
        baglam = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        with urllib.request.urlopen(istek, timeout=8, context=baglam) as yanit:
            veri = json.load(yanit)
        surum, url = veri["tag_name"].lstrip("vV"), veri["html_url"]
    except (OSError, ValueError, KeyError):
        raise IslemHatasi("Güncelleme denetlenemedi. İnternet bağlantınızı kontrol edip yeniden deneyin.")
    return {"surum": surum, "url": url} if surum_sayilari(surum) > surum_sayilari(__version__) else None
