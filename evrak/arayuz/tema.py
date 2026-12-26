"""Renkler ve genel görünüm (açık / koyu)."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

ACIK = dict(zemin="#F4F6F9", yuzey="#FFFFFF", yuzey2="#EEF1F5", cizgi="#DCE1E8", yazi="#0F172A", soluk="#5B6779",
            pasif="#9AA5B4", vurgu="#2563EB", vurgu_koyu="#1D4ED8", vurgu_yazi="#FFFFFF", secim="#E3ECFD",
            iyi="#166534", iyi_zemin="#DCFCE7", uyari="#92400E", uyari_zemin="#FEF3C7")
KOYU = dict(zemin="#0F172A", yuzey="#182235", yuzey2="#233047", cizgi="#2F3E57", yazi="#F1F5F9", soluk="#A3B1C6",
            pasif="#66758C", vurgu="#3B82F6", vurgu_koyu="#2563EB", vurgu_yazi="#FFFFFF", secim="#1E3A6B",
            iyi="#86EFAC", iyi_zemin="#14432A", uyari="#FCD34D", uyari_zemin="#4A3410")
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
QWidget#ust { background: %(yuzey)s; border-bottom: 1px solid %(cizgi)s; }
QWidget#alt { background: %(yuzey)s; border-top: 1px solid %(cizgi)s; }
QLabel#marka { font-size: 16px; font-weight: 600; }
QLabel#baslik { font-size: 15px; font-weight: 600; }
QLabel#soluk { color: %(soluk)s; }
QLabel#rozet { color: %(uyari)s; background: %(uyari_zemin)s; border-radius: 4px; padding: 2px 8px; }
QFrame#kart { background: %(yuzey)s; border: 1px solid %(cizgi)s; border-radius: 8px; }
QFrame#ayrac { background: %(cizgi)s; border: none; max-height: 1px; min-height: 1px; }
QScrollArea, QScrollArea > QWidget > QWidget#govde { background: transparent; border: none; }

QPushButton { background: %(yuzey)s; border: 1px solid %(cizgi)s; border-radius: 6px; padding: 6px 14px; min-height: 18px; }
QPushButton:hover { background: %(yuzey2)s; }
QPushButton:pressed { background: %(cizgi)s; }
QPushButton:focus { border-color: %(vurgu)s; }
QPushButton:disabled { color: %(pasif)s; background: transparent; }
QPushButton#ana { background: %(vurgu)s; color: %(vurgu_yazi)s; border-color: %(vurgu)s; font-weight: 600; }
QPushButton#ana:hover { background: %(vurgu_koyu)s; }
QPushButton#ana:disabled { background: %(yuzey2)s; color: %(pasif)s; border-color: %(cizgi)s; }

QLineEdit, QDoubleSpinBox, QComboBox { background: %(yuzey)s; border: 1px solid %(cizgi)s; border-radius: 6px;
    padding: 5px 8px; min-height: 18px; selection-background-color: %(vurgu)s; }
QLineEdit:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: %(vurgu)s; }
QLineEdit:disabled, QComboBox:disabled { color: %(pasif)s; background: %(yuzey2)s; }

QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: url("%(simge)s/%(ok)s.svg"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: %(yuzey)s; border: 1px solid %(cizgi)s; outline: none; padding: 4px; }
QCheckBox, QRadioButton { spacing: 8px; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px; border: 1px solid %(pasif)s;
    background: %(yuzey)s; }
QCheckBox::indicator { border-radius: 4px; }
QRadioButton::indicator { border-radius: 9px; }
QCheckBox::indicator:hover, QRadioButton::indicator:hover, QCheckBox::indicator:focus,
QRadioButton::indicator:focus { border-color: %(vurgu)s; }
QCheckBox::indicator:checked { background: %(vurgu)s; border-color: %(vurgu)s; image: url("%(simge)s/onay.svg"); }
QRadioButton::indicator:checked { background: %(vurgu)s; border-color: %(vurgu)s; image: url("%(simge)s/nokta.svg"); }

QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: %(pasif)s; border-radius: 3px; min-height: 36px; margin: 3px; }
QScrollBar::handle:vertical:hover { background: %(soluk)s; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QTabWidget::pane { border: none; border-top: 1px solid %(cizgi)s; }
QTabBar { qproperty-drawBase: 0; }
QTabBar::tab { background: transparent; color: %(soluk)s; padding: 11px 18px; border: none;
    border-bottom: 2px solid transparent; font-size: 14px; }
QTabBar::tab:hover { color: %(yazi)s; }
QTabBar::tab:selected { color: %(yazi)s; font-weight: 600; border-bottom-color: %(vurgu)s; }
QTabBar::tab:focus { color: %(vurgu)s; }

QListWidget#evraklar { background: %(yuzey)s; border: 1px solid %(cizgi)s; border-radius: 8px; outline: none; }
QProgressBar { background: %(yuzey2)s; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: %(vurgu)s; border-radius: 3px; }
QSplitter::handle { background: transparent; }
"""
