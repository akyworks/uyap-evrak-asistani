"""Windows: programı evrakların “Birlikte aç” listesine, istenirse TIFF'lerin sağ tık menüsüne ekler.
Kayıt yalnızca geçerli kullanıcıya yazılır, yönetici izni gerekmez. Varsayılan programı Windows'ta kullanıcı seçer."""
import os
import subprocess
import sys

from .dava import UZANTI as DAVA_UZANTISI
from .ortak import EKLENEN_UZANTILAR, TIFF_UZANTILARI, kaynak_yolu, uygulama_komutu

KIMLIK = "AKYWorks.UyapEvrakAsistani"
AD = "UYAP Evrak Asistanı"
METIN = f"{AD} ile aç"
ACILANLAR = EKLENEN_UZANTILAR + (DAVA_UZANTISI,)
_KOK = r"Software\Classes"
_TUR_ADI = {".pdf": "PDF belgesi", ".tif": "TIFF belgesi", ".tiff": "TIFF belgesi", ".udf": "UYAP belgesi",
            ".docx": "Word belgesi", ".doc": "Word belgesi", DAVA_UZANTISI: "Dava dosyası"}


def _menu(uz):
    return rf"{_KOK}\SystemFileAssociations\{uz}\shell\{KIMLIK}"


def _tur(uz):
    return KIMLIK + uz


def _komut():
    return subprocess.list2cmdline(uygulama_komutu()) + ' "%1"'


def _simge():
    return f'"{sys.executable}",0' if getattr(sys, "frozen", False) else kaynak_yolu("logo.ico")


def _oku(yol, ad=None):
    """Kayıt yoksa None"""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, yol) as k:
            return winreg.QueryValueEx(k, ad)[0]
    except OSError:
        return None


def _yaz(yol, ad, deger):
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, yol, 0, winreg.KEY_WRITE) as k:
        winreg.SetValueEx(k, ad, 0, winreg.REG_SZ, deger)


def _sil(yol):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, yol, 0, winreg.KEY_ALL_ACCESS) as k:
            altlar = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
        for alt in altlar:
            _sil(yol + "\\" + alt)
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, yol)
    except FileNotFoundError:
        pass                                    # zaten yok; izin hatası ise kullanıcıya söylenir


# ------------------------------------------------------------------ “Birlikte aç” listesi

def birlikte_kayitli() -> bool:
    """Program taşındıysa kayıt eskidir, False döner."""
    return all(_oku(rf"{_KOK}\{_tur(uz)}\shell\open\command") == _komut()
               and _oku(rf"{_KOK}\{uz}\OpenWithProgids", _tur(uz)) is not None for uz in ACILANLAR)


def birlikte_ekle() -> None:
    for uz in ACILANLAR:
        tur = rf"{_KOK}\{_tur(uz)}"
        _yaz(tur, None, _TUR_ADI.get(uz, "Görsel"))
        _yaz(tur + r"\Application", "ApplicationName", AD)
        _yaz(tur + r"\Application", "ApplicationIcon", _simge())
        _yaz(tur + r"\DefaultIcon", None, _simge())
        _yaz(tur + r"\shell\open\command", None, _komut())
        _yaz(rf"{_KOK}\{uz}\OpenWithProgids", _tur(uz), "")
    _bildir()


def birlikte_kaldir() -> None:
    """Yalnızca bu programın yazdığı kayıtları siler."""
    import winreg
    for uz in ACILANLAR:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"{_KOK}\{uz}\OpenWithProgids", 0,
                                winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, _tur(uz))
        except FileNotFoundError:
            pass
        _sil(rf"{_KOK}\{_tur(uz)}")
    _bildir()


# ------------------------------------------------------------------ TIFF sağ tık menüsü

def menude() -> bool:
    return any(_oku(_menu(uz) + r"\command") is not None for uz in TIFF_UZANTILARI)


def menuye_ekle() -> None:
    for uz in TIFF_UZANTILARI:
        _yaz(_menu(uz), None, METIN)
        _yaz(_menu(uz), "Icon", _simge())
        _yaz(_menu(uz) + r"\command", None, _komut())
    _bildir()


def menuden_kaldir() -> None:
    for uz in TIFF_UZANTILARI:
        _sil(_menu(uz))
    _bildir()


# ------------------------------------------------------------------

def acilista_yenile(birlikte: bool) -> None:
    """Listeye ilk açılışta ekler; program başka klasöre taşındıysa kayıtları yeni yere çevirir."""
    if not getattr(sys, "frozen", False):
        return                                  # kaynak koddan çalışırken Windows'a kayıt yazılmaz
    try:
        if birlikte and not birlikte_kayitli():
            birlikte_ekle()
        if menude() and any(_oku(_menu(uz) + r"\command") != _komut() for uz in TIFF_UZANTILARI):
            menuye_ekle()
    except OSError:
        pass                                    # kayıt yazılamasa da program açılır


def _bildir():
    import ctypes
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)


def varsayilan_ayarlari_ac() -> None:
    os.startfile("ms-settings:defaultapps")
