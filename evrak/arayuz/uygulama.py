"""QApplication: Türkçe düğmeler, macOS dosya açma olayı, beklenmeyen hatalar."""
import sys
import traceback

from PySide6.QtCore import QEvent, QLibraryInfo, QLocale, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .. import __version__
from ..cekirdek.ayarlar import ayarlari_yukle
from ..cekirdek.ortak import kaynak_yolu
from . import sor, tema
from .pencere import Pencere


class Uygulama(QApplication):
    def __init__(self, argv):
        super().__init__(argv)
        self.setStyle("Fusion")
        self.setApplicationName("UYAP Evrak Asistanı")
        self.setOrganizationName("AKY Works")
        self.setApplicationVersion(__version__)
        QLocale.setDefault(QLocale(QLocale.Language.Turkish, QLocale.Country.Turkey))
        self._ceviri = QTranslator(self)
        if self._ceviri.load(QLocale(QLocale.Language.Turkish), "qtbase", "_",
                             QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
            self.installTranslator(self._ceviri)
        self.pencere = None
        self._bekleyen = []

    def event(self, e):
        # macOS: Finder'dan "Birlikte Aç" ya da Dock'a sürükleme
        if e.type() == QEvent.Type.FileOpen and e.file():
            if self.pencere:
                self.pencere.dosyalari_ekle([e.file()])
            else:
                self._bekleyen.append(e.file())
            return True
        return super().event(e)


def _hata_yakala(tur, hata, iz):
    metin = "".join(traceback.format_exception(tur, hata, iz))
    if sys.stderr:
        sys.stderr.write(metin)
    if QApplication.instance():
        sor.uyar(None, "Beklenmeyen bir hata oluştu", str(hata), metin)


def calistir(argv):
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AKYWorks.UyapEvrakAsistani")
    app = Uygulama(argv)
    sys.excepthook = _hata_yakala
    if sys.platform != "darwin":
        app.setWindowIcon(QIcon(kaynak_yolu("logo.ico")))
    tema.tema_sec(ayarlari_yukle()["tema"])
    app.pencere = Pencere()
    app.pencere.show()
    app.pencere.dosyalari_ekle([a for a in argv[1:] if not a.startswith("-")] + app._bekleyen)
    return app.exec()
