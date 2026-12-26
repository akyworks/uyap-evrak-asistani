"""Kullanıcıya açılan pencereler: dosya ve klasör seçimi, uyarı, onay."""
import os
import subprocess
import sys

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QMessageBox

from ..cekirdek.ortak import DESTEKLENEN_UZANTILAR, GORSEL_UZANTILARI


def dosya_sec(ust) -> list:
    def f(uzantilar):
        return " ".join("*" + u for u in uzantilar)
    suzgec = ";;".join((f"Desteklenen evraklar ({f(DESTEKLENEN_UZANTILAR)})", "PDF (*.pdf)", "UDF (*.udf)",
                        "Word (*.docx)", f"Görsel ve TIFF ({f(GORSEL_UZANTILARI)})"))
    return QFileDialog.getOpenFileNames(ust, "Evrak seçin", "", suzgec)[0]


def kaydet_yeri(ust, baslik, onerilen, tur) -> str:
    """tur: ('PDF', '.pdf'). Vazgeçilirse boş döner."""
    yol = QFileDialog.getSaveFileName(ust, baslik, onerilen, f"{tur[0]} (*{tur[1]})")[0]
    if yol and not yol.lower().endswith(tur[1]):
        yol += tur[1]
        # Uzantı sonradan eklendiği için pencerenin "üzerine yaz" sorusu bu adı görmedi
        if os.path.exists(yol) and not onayla(ust, "Dosya zaten var", f"“{os.path.basename(yol)}” zaten var.",
                                              "Üzerine yaz"):
            return ""
    return yol


def klasor_sec(ust, baslik, onerilen) -> str:
    return QFileDialog.getExistingDirectory(ust, baslik, onerilen)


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
