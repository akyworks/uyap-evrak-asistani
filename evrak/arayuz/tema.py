"""Renkler ve genel görünüm (açık / koyu)."""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication

# Sekiz haneli renklerde ilk iki hane saydamlıktır (#AARRGGBB)
ACIK = dict(zemin="#F0F1F3", yuzey="#FFFFFF", panel="#FFFFFF", kenar="#DFE1E6", yan_zemin="#FFFFFF", serit="#E5E6E9",
            mercek="#F2FFFFFF", yuzey2="#0F1F2937", cizgi="#1F1F2937", yazi="#1F2126", soluk="#5A5E68", pasif="#7C899B",
            vurgu="#2559C7", vurgu_yazi="#FFFFFF", secim="#332559C7", secili="#E5EDFC", iyi="#14582F", uyari="#92400E",
            ipucu="#4F5B6E", ana="#2559C7", ana_koyu="#1D479F")
KOYU = dict(zemin="#17181B", yuzey="#2C2E33", panel="#26282C", kenar="#3A3D44", yan_zemin="#222428", serit="#121315",
            mercek="#2EFFFFFF", yuzey2="#14FFFFFF", cizgi="#24FFFFFF", yazi="#ECEDF0", soluk="#AEB1BA", pasif="#66758C",
            vurgu="#3B82F6", vurgu_yazi="#FFFFFF", secim="#4D3B82F6", secili="#263A5E", iyi="#86EFAC", uyari="#FCD34D",
            ipucu="#A3B0C4", ana="#2563EB", ana_koyu="#1D4ED8")
# Simgelerin rengi: benzer işler aynı renkte. (açık tema, koyu tema)
_MAVI, _MOR, _YESIL = ("#1F62D6", "#7FB0FF"), ("#7C3AED", "#B79CFF"), ("#15803D", "#6FD48F")
_KIRMIZI, _TURUNCU, _TURKUAZ = ("#D12F2F", "#FF8F8A"), ("#B45309", "#F5B454"), ("#0F766E", "#5CCFC3")
_SIMGE = {**dict.fromkeys(("birlestir", "donustur", "belge_p", "belge_u", "belge_w", "metin", "metin_duzenle"), _MAVI),
          **dict.fromkeys(("kalem", "imza", "filigran", "kase", "iyilestir"), _MOR),
          **dict.fromkeys(("sikistir", "bol", "tek_tek", "aralik", "kirp"), _YESIL),
          **dict.fromkeys(("karart", "bos_sayfa", "temizle"), _KIRMIZI),
          **dict.fromkeys(("ayni", "takvim"), _TURUNCU), **dict.fromkeys(("kilit", "kilit_acik", "dava"), _TURKUAZ)}
TURLER = {".pdf": ("PDF", "#C2410C"), ".udf": ("UDF", "#6D28D9"), ".docx": ("DOC", "#1D4ED8"),
          ".tif": ("TIF", "#0F766E"), ".tiff": ("TIF", "#0F766E")}

_SEMA = {"Light": Qt.ColorScheme.Light, "Dark": Qt.ColorScheme.Dark, "System": Qt.ColorScheme.Unknown}

_secim = "System"


def koyu_mu() -> bool:
    if _secim != "System":
        return _secim == "Dark"
    return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def simge_rengi(simge: str) -> QColor:
    r = _SIMGE.get(simge)
    return QColor(r[koyu_mu()]) if r else renk("soluk")


def tur_rengi(renk_kodu: str) -> QColor:
    """TURLER'deki rengin o anki temada okunan hali"""
    r = QColor(renk_kodu)
    if koyu_mu():
        r = r.lighter(210) if r.lightness() < 110 else r.lighter(150)
    return r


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
                    (QPalette.ColorRole.ButtonText, "yazi"), (QPalette.ColorRole.PlaceholderText, "ipucu"),
                    (QPalette.ColorRole.Highlight, "ana"), (QPalette.ColorRole.HighlightedText, "vurgu_yazi"),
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
QLabel#sayfa_basligi { font-size: 20px; font-weight: 600; }
QLabel#soluk { color: %(soluk)s; }
QLabel#grup_adi { color: %(soluk)s; font-size: 11px; font-weight: 600; }
QLabel#uyari { color: %(uyari)s; }
QFrame#kart { background: %(panel)s; border: 1px solid %(kenar)s; border-radius: 12px; }
QFrame#dik_cizgi { background: %(kenar)s; border: none; }
QFrame#ara_kutusu { background: %(yuzey)s; border: 1px solid %(kenar)s; border-radius: 12px; }
QFrame#serit { background: %(secili)s; border: none; border-bottom: 1px solid %(kenar)s; }
QFrame#izgara_cubugu { background: %(yan_zemin)s; border: none; border-bottom: 1px solid %(kenar)s; }
QScrollArea, QScrollArea > QWidget > QWidget#govde { background: transparent; border: none; }

QPushButton { background: %(yuzey2)s; border: 1px solid transparent; border-radius: 8px; padding: 6px 16px;
    min-height: 20px; }
QPushButton:hover { background: %(cizgi)s; }
QPushButton:focus { border-color: %(vurgu)s; }
QPushButton:disabled { color: %(pasif)s; }
QPushButton#ana { background: %(ana)s; color: %(vurgu_yazi)s; font-weight: 600; }
QPushButton#ana:hover, QPushButton#ana:pressed { background: %(ana_koyu)s; }
QPushButton#ana:focus { border-color: %(yazi)s; }
QPushButton#ana:disabled { background: %(yuzey2)s; color: %(pasif)s; }
QPushButton#yalin { background: transparent; color: %(soluk)s; padding: 4px 8px; }
QPushButton#yalin:hover { color: %(yazi)s; }
QPushButton#yalin:disabled { color: %(pasif)s; }
QPushButton#secenek, QPushButton#secenek:hover, QPushButton#secenek:disabled { background: transparent; color: transparent; }
QFrame#serit QPushButton { background: %(yuzey)s; border: 1px solid %(pasif)s; border-radius: 13px; padding: 2px 14px; }
QFrame#serit QPushButton:hover, QFrame#serit QPushButton:focus { border-color: %(vurgu)s; }
QTabBar#belgeler QToolButton { background: %(serit)s; border: none; }
QTabBar#belgeler::scroller { width: 44px; }

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox { background: %(yuzey2)s; border: 1px solid transparent; border-radius: 8px;
    padding: 6px 10px; min-height: 18px; selection-background-color: %(ana)s; }
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus { border-color: %(vurgu)s; }
QLineEdit#ara_alani { background: transparent; border: none; font-size: 15px; padding: 8px 6px; }

QPlainTextEdit { background: %(yuzey2)s; border: 1px solid transparent; border-radius: 10px; padding: 8px;
    selection-background-color: %(ana)s; }

QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: url("%(simge)s/%(ok)s.svg"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: %(yuzey)s; border: 1px solid %(cizgi)s; outline: none; padding: 4px; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
QScrollBar::handle:vertical { background: %(cizgi)s; border-radius: 2px; min-height: 36px; margin: 4px; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 0; }
QScrollBar::handle:horizontal { background: %(cizgi)s; border-radius: 2px; min-width: 36px; margin: 4px; }
QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover { background: %(pasif)s; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QTableWidget#bulgular { background: %(yuzey2)s; border: none; border-radius: 10px; outline: none;
    selection-background-color: %(secim)s; selection-color: %(yazi)s; }
QTableWidget#bulgular::item { padding: 0 8px; border: none; }
QHeaderView { background: transparent; }
QHeaderView::section { background: transparent; color: %(soluk)s; border: none; border-bottom: 1px solid %(cizgi)s;
    padding: 7px 8px; }
QListWidget#evraklar { background: transparent; border: none; outline: none; }
QProgressBar { background: %(yuzey2)s; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: %(vurgu)s; border-radius: 3px; }
QGraphicsView#sayfa_alani { background: transparent; border: none; }
QSlider:horizontal { min-height: 22px; }
QSlider::groove:horizontal { background: %(cizgi)s; height: 4px; border-radius: 2px; }
QSlider::sub-page:horizontal { background: %(vurgu)s; border-radius: 2px; }
QSlider::handle:horizontal { background: %(vurgu)s; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }
QMenu { background: %(yuzey)s; border: 1px solid %(cizgi)s; padding: 6px; }
QMenu::item { padding: 6px 22px 6px 24px; border-radius: 7px; }
QMenu::item:selected { background: %(ana)s; color: %(vurgu_yazi)s; }
QMenu::item:disabled { color: %(pasif)s; background: transparent; }
QMenu::separator { height: 1px; background: %(cizgi)s; margin: 5px 8px; }
QAbstractScrollArea::corner { background: transparent; border: none; }
QSplitter::handle { background: transparent; }
"""
