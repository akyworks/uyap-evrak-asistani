"""Sekme merceğinin yaylanması. Bilgisayarda “hareketi azalt” açıksa oynamaz."""
import math

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

_SONUM, _HIZ = 7.0, 9.0


def yay(t: float) -> float:
    """0'dan 1'e giden, hedefi az aşıp geri oturan sönümlü yay; t: 0..1"""
    if t >= 1:
        return 1.0
    return 1 - math.exp(-_SONUM * t) * (math.cos(_HIZ * t) + _SONUM / _HIZ * math.sin(_HIZ * t))


def yay_hizi(t: float) -> float:
    """yay() değişim hızı; en yüksek yerinde 1"""
    if not 0 < t < 1:
        return 0.0
    tepe = math.atan2(_HIZ, _SONUM) / _HIZ
    return max(0.0, math.exp(-_SONUM * (t - tepe)) * math.sin(_HIZ * t) / math.sin(_HIZ * tepe))


def azalt() -> bool:
    """Kullanıcı bilgisayarında hareketlerin azaltılmasını istemiş mi?"""
    ipuclari = QGuiApplication.styleHints()         # adı tutulmazsa Qt altındaki nesneyi siliyor
    return ipuclari.accessibility().motionPreference() == Qt.MotionPreference.ReducedMotion
