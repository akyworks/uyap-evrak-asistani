"""Kullanıcıya açılan pencereler: dosya ve klasör seçimi, uyarı, onay."""
import os
import subprocess
import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..cekirdek.ortak import EKLENEN_UZANTILAR, GORSEL_UZANTILARI


def dosya_sec(ust) -> list:
    def f(uzantilar):
        return " ".join("*" + u for u in uzantilar)
    suzgec = ";;".join((f"Desteklenen evraklar ({f(EKLENEN_UZANTILAR)})", "PDF (*.pdf)", "UDF (*.udf)",
                        "Word (*.docx *.doc)", f"Görsel ve TIFF ({f(GORSEL_UZANTILARI)})"))
    return QFileDialog.getOpenFileNames(ust, "Evrak seçin", _baslangic(), suzgec)[0]


_son_klasor = ""


def son_klasoru_ver(yol) -> None:
    """Dosya seçme pencereleri en son evrak alınan klasörden başlar"""
    global _son_klasor
    _son_klasor = os.path.dirname(os.path.abspath(kalici(yol)))


def _baslangic() -> str:
    return _son_klasor if os.path.isdir(_son_klasor) else os.path.expanduser("~")


def dava_sec(ust) -> str:
    return QFileDialog.getOpenFileName(ust, "Dava dosyası aç", _baslangic(), "Dava dosyası (*.dava)")[0]


_dava_yeri = "", ""         # (açık dava dosyasının geçici klasörü, dava dosyasının klasörü)


def dava_yerini_ver(gecici="", klasor="") -> None:
    global _dava_yeri
    _dava_yeri = gecici, klasor


_kopya_yerleri = {}         # eski Word dosyasının geçici klasörü → asıl dosyanın klasörü


def kopya_yeri_ver(gecici, klasor) -> None:
    _kopya_yerleri[gecici] = klasor


def kalici(yol) -> str:
    """Dava dosyasından açılan evrak ve eski Word dosyasının kopyası geçici klasördedir; yeni dosya oraya değil
    dava dosyasının ya da asıl evrakın yanına önerilir."""
    tam = os.path.abspath(yol)
    for gecici, klasor in (_dava_yeri, *_kopya_yerleri.items()):
        if gecici and (tam + os.sep).startswith(gecici + os.sep):
            return os.path.join(klasor, os.path.basename(yol)) if os.path.splitext(yol)[1] else klasor
    return yol


def kaydet_yeri(ust, baslik, onerilen, tur) -> str:
    """tur: ('PDF', '.pdf'). Vazgeçilirse boş döner."""
    onerilen = kalici(onerilen)
    yol = QFileDialog.getSaveFileName(ust, baslik, onerilen, f"{tur[0]} (*{tur[1]})")[0]
    if yol and not yol.lower().endswith(tur[1]):
        yol += tur[1]
        # Uzantı sonradan eklendiği için pencerenin "üzerine yaz" sorusu bu adı görmedi
        if os.path.exists(yol) and not onayla(ust, "Dosya zaten var", f"“{os.path.basename(yol)}” zaten var.",
                                              "Üzerine yaz"):
            return ""
    return yol


def klasor_sec(ust, baslik, onerilen) -> str:
    return QFileDialog.getExistingDirectory(ust, baslik, kalici(onerilen))


def uyar(ust, baslik, metin, ayrinti="") -> None:
    k = QMessageBox(QMessageBox.Icon.Warning, baslik, baslik, parent=ust)
    k.setInformativeText(metin)
    if ayrinti:
        k.setDetailedText(ayrinti)
    k.addButton("Tamam", QMessageBox.ButtonRole.AcceptRole)
    k.exec()


def onayla(ust, baslik, metin, evet, hayir="Vazgeç") -> bool:
    k = QMessageBox(QMessageBox.Icon.Question, baslik, baslik, parent=ust)
    k.setInformativeText(metin)
    e = k.addButton(evet, QMessageBox.ButtonRole.AcceptRole)
    k.setDefaultButton(e)
    k.setEscapeButton(k.addButton(hayir, QMessageBox.ButtonRole.RejectRole))
    k.exec()
    return k.clickedButton() is e


def kaydet_sor(ust, baslik, metin) -> str:
    """“kaydet”, “birak” ya da vazgeçilirse boş"""
    k = QMessageBox(QMessageBox.Icon.Question, baslik, baslik, parent=ust)
    k.setInformativeText(metin)
    e = k.addButton("Dava dosyasına kaydet", QMessageBox.ButtonRole.AcceptRole)
    b = k.addButton("Kaydetme", QMessageBox.ButtonRole.DestructiveRole)
    k.setDefaultButton(e)
    k.setEscapeButton(k.addButton("Vazgeç", QMessageBox.ButtonRole.RejectRole))
    k.exec()
    return "kaydet" if k.clickedButton() is e else "birak" if k.clickedButton() is b else ""


def ac(yol) -> None:
    QDesktopServices.openUrl(QUrl.fromLocalFile(yol))


def klasorde_goster(yol) -> None:
    if os.path.isdir(yol):
        ac(yol)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", yol])
    elif os.name == "nt":
        subprocess.Popen(f'explorer /select,"{os.path.normpath(yol)}"')
    else:
        ac(os.path.dirname(yol))
