"""Renkler ve genel görünüm (açık / koyu)."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

# Sekiz haneli renklerde ilk iki hane saydamlıktır (#AARRGGBB)
ACIK = dict(zemin="#DED6C9", yuzey="#F5F1EA", panel="#A6FCFAF5", yan="#85FCFAF5", kenar="#73FFFFFF",
            cam="#8CFBF8F2", mercek="#F2FFFFFF", yuzey2="#1A4A4438", cizgi="#304A4438", yazi="#1E1B18",
            soluk="#544E47", pasif="#8B857C", vurgu="#2559B8", vurgu_koyu="#1D4794", vurgu_yazi="#FFFFFF",
            secim="#332559B8", iyi="#14582F", uyari="#92400E")
KOYU = dict(zemin="#0B1220", yuzey="#172033", panel="#0FFFFFFF", yan="#0FFFFFFF", kenar="#00000000", cam="#8C1A2438", mercek="#2EFFFFFF",
            yuzey2="#14FFFFFF", cizgi="#24FFFFFF", yazi="#F1F5F9", soluk="#A9B6C9", pasif="#66758C",
            vurgu="#3B82F6", vurgu_koyu="#2563EB", vurgu_yazi="#FFFFFF", secim="#4D3B82F6",
            iyi="#86EFAC", uyari="#FCD34D")
TURLER = {".pdf": ("PDF", "#C2410C"), ".udf": ("UDF", "#6D28D9"), ".docx": ("DOC", "#1D4ED8"),
          ".tif": ("TIF", "#0F766E"), ".tiff": ("TIF", "#0F766E")}

_SEMA = {"Light": Qt.ColorScheme.Light, "Dark": Qt.ColorScheme.Dark, "System": Qt.ColorScheme.Unknown}

_secim = "System"


def koyu_mu() -> bool:
    if _secim != "System":
        return _secim == "Dark"
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def renk(ad: str) -> QColor:
    return QColor((KOYU if koyu_mu() else ACIK)[ad])


def tema_sec(ad: str) -> None:
    """ad: 'Light', 'Dark' ya da 'System' (2.x ayar dosyasındaki adlar)"""
    global _secim
    _secim = ad if ad in _SEMA else "Light"
    QGuiApplication.styleHints().setColorScheme(_SEMA[_secim])
    boya()


def boya() -> None:
    r = KOYU if koyu_mu() else ACIK
    p = QPalette()
    for rol, ad in ((QPalette.ColorRole.Window, "zemin"), (QPalette.ColorRole.Base, "yuzey"),
                    (QPalette.ColorRole.AlternateBase, "yuzey2"), (QPalette.ColorRole.Button, "yuzey"),
                    (QPalette.ColorRole.WindowText, "yazi"), (QPalette.ColorRole.Text, "yazi"),
                    (QPalette.ColorRole.ButtonText, "yazi"), (QPalette.ColorRole.PlaceholderText, "pasif"),
                    (QPalette.ColorRole.Highlight, "vurgu"), (QPalette.ColorRole.HighlightedText, "vurgu_yazi"),
                    (QPalette.ColorRole.Accent, "vurgu"), (QPalette.ColorRole.Mid, "pasif"),
                    (QPalette.ColorRole.ToolTipBase, "yuzey"), (QPalette.ColorRole.ToolTipText, "yazi")):
        p.setColor(rol, QColor(r[ad]))
    for rol in (QPalette.ColorRole.WindowText, QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        p.setColor(QPalette.ColorGroup.Disabled, rol, QColor(r["pasif"]))
    app = QApplication.instance()
    app.setPalette(p)
    simgeler = os.path.join(os.path.dirname(os.path.abspath(__file__)), "simgeler").replace(os.sep, "/")
    app.setStyleSheet(_QSS % {**r, "simge": simgeler, "ok": "ok_koyu" if koyu_mu() else "ok_acik"})


_QSS = """
QLabel#baslik { font-size: 15px; font-weight: 600; }
QLabel#soluk { color: %(soluk)s; }
QFrame#kart { background: %(panel)s; border: 1px solid %(kenar)s; border-radius: 20px; }
QFrame#kart[yan="true"] { background: %(yan)s; }
QScrollArea, QScrollArea > QWidget > QWidget#govde { background: transparent; border: none; }

QPushButton { background: %(yuzey2)s; border: 1px solid transparent; border-radius: 16px; padding: 6px 16px;
    min-height: 20px; }
QPushButton:hover { background: %(cizgi)s; }
QPushButton:focus { border-color: %(vurgu)s; }
QPushButton:disabled { color: %(pasif)s; }
QPushButton#ana { background: %(vurgu)s; color: %(vurgu_yazi)s; font-weight: 600; }
QPushButton#ana:hover, QPushButton#ana:pressed { background: %(vurgu_koyu)s; }
QPushButton#ana:focus { border-color: %(yazi)s; }
QPushButton#ana:disabled { background: %(yuzey2)s; color: %(pasif)s; }
QPushButton#yalin { background: transparent; color: %(soluk)s; padding: 4px 8px; }
QPushButton#yalin:hover { color: %(yazi)s; }
QPushButton#yalin:disabled { color: transparent; }
QPushButton#secenek { background: transparent; color: %(soluk)s; }
QPushButton#secenek:hover, QPushButton#secenek:checked { color: %(yazi)s; }

QLineEdit, QDoubleSpinBox, QComboBox { background: %(yuzey2)s; border: 1px solid transparent; border-radius: 10px;
    padding: 6px 10px; min-height: 18px; selection-background-color: %(vurgu)s; }
QLineEdit:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: %(vurgu)s; }

QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: url("%(simge)s/%(ok)s.svg"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: %(yuzey)s; border: 1px solid %(cizgi)s; outline: none; padding: 4px; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: %(pasif)s; border-radius: 3px; min-height: 36px; margin: 3px; }
QScrollBar::handle:vertical:hover { background: %(soluk)s; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QListWidget#evraklar { background: transparent; border: none; outline: none; }
QProgressBar { background: %(yuzey2)s; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: %(vurgu)s; border-radius: 3px; }
QSplitter::handle { background: transparent; }
"""
