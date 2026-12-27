"""QApplication: Türkçe düğmeler, macOS dosya açma olayı, beklenmeyen hatalar."""
import sys
import traceback

from PySide6.QtCore import QEvent, QLibraryInfo, QLocale, Qt, QTimer, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .. import __version__
from ..cekirdek import windows_menu
from ..cekirdek.ayarlar import ayarlari_yukle
from ..cekirdek.ortak import kaynak_yolu
from . import sor, tema
from .ortada_pencere import OrtadaPencere


class _TusAdlari(QTranslator):
    """Qt'nin Türkçe çevirisi Ctrl tuşuna “Kontrol” der; klavyede Ctrl yazar"""

    def translate(self, baglam, metin, *_):
        return "Ctrl" if baglam == "QShortcut" and metin == "Ctrl" else None      # None: öteki çeviriler sürsün

    def isEmpty(self):
        return False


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
        if sys.platform != "darwin":
            self._tuslar = _TusAdlari(self)
            self.installTranslator(self._tuslar)
        self.pencere = None
        self._bekleyen = []
        self._ac = QTimer(self, singleShot=True, interval=150)
        self._ac.timeout.connect(self._bekleyenleri_ac)

    def disaridan_ac(self, yollar):
        """Finder birlikte seçilen evrakları tek tek bildirir; hepsi gelince birlikte açılır."""
        self._bekleyen += yollar
        self._ac.start()

    def baska_programdan(self, yollar):
        """Windows: program açıkken yeniden başlatıldı; evraklar buraya gelir, pencere öne geçer."""
        self.disaridan_ac(yollar)
        if self.pencere:
            self.pencere.setWindowState(self.pencere.windowState() & ~Qt.WindowState.WindowMinimized)
            self.pencere.raise_()
            self.pencere.activateWindow()

    def _bekleyenleri_ac(self):
        if not self.pencere:            # açılınca calistir() yeniden çağırır; evraklar kaybolmasın
            return
        yollar, self._bekleyen = self._bekleyen, []
        if yollar:
            self.pencere.disaridan_ac(yollar)

    def event(self, e):
        # macOS: Finder'dan "Birlikte Aç" ya da Dock'a sürükleme
        if e.type() == QEvent.Type.FileOpen and e.file():
            self.disaridan_ac([e.file()])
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
    yollar = [a for a in argv[1:] if not a.startswith("-")]
    if sys.platform == "win32":
        from .tek_pencere import TekPencere
        tek = TekPencere(app, app.baska_programdan)
        app.aboutToQuit.connect(tek.kapat)      # kapanırken gelen evrak yeni açılan programa kalsın
        # Evraksız başlatma eskisi gibi yeni pencere açar
        if not tek.dinle() and yollar and tek.aktar(yollar):
            return 0
    if sys.platform != "darwin":
        app.setWindowIcon(QIcon(kaynak_yolu("logo.ico")))
    ayarlar = ayarlari_yukle()
    if sys.platform == "win32":
        windows_menu.acilista_yenile(ayarlar["birlikte_ac"])
    tema.tema_sec(ayarlar["tema"])
    app.pencere = OrtadaPencere()
    app.pencere.show()
    app.disaridan_ac(yollar)
    return app.exec()
