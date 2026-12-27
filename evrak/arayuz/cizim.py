"""Sayfaları, küçük resimleri ve kelimeleri arka planda hazırlar; son kullanılanları bellekte tutar."""
import threading
from collections import OrderedDict, deque

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal
from PySide6.QtGui import QImage

from ..cekirdek import goruntu, yazi_tanima


def qresim(img) -> QImage:
    if img.mode == "1":
        img = img.convert("L")
    if img.mode == "L":
        return QImage(img.tobytes(), img.width, img.height, img.width, QImage.Format.Format_Grayscale8).copy()
    img = img.convert("RGB")
    return QImage(img.tobytes(), img.width, img.height, img.width * 3, QImage.Format.Format_RGB888).copy()


class _Gorev(QRunnable):
    def __init__(self, islev):
        super().__init__()
        self.islev = islev

    def run(self):
        try:
            self.islev()
        except RuntimeError:
            pass        # program kapanırken alıcı nesne silinmiş olabilir


class Cizim:
    def __init__(self, img, dpi):
        self.img, self.dpi, self.q = img, dpi, qresim(img)
        self._ters = None

    def goster(self, ters) -> QImage:
        if not ters:
            return self.q
        if self._ters is None:
            self._ters = self.q.copy()
            self._ters.invertPixels()
        return self._ters

    def bayt(self):
        return self.img.width * self.img.height * len(self.img.getbands()) + self.q.sizeInBytes()


class SayfaCizici(QObject):
    hazir = Signal(object)          # anahtar
    olmadi = Signal(object, str)
    SINIR = 350 * 1024 * 1024

    def __init__(self, ust):
        super().__init__(ust)
        self._bellek, self._bekleyen, self._kilit = OrderedDict(), set(), threading.Lock()
        self._havuz = QThreadPool(self)
        self._havuz.setMaxThreadCount(2)

    @staticmethod
    def anahtar(s, ayar):
        return s.kimlik, s.donus, ayar

    def al(self, s, ayar):
        a = self.anahtar(s, ayar)
        with self._kilit:
            if a in self._bellek:
                self._bellek.move_to_end(a)
            return self._bellek.get(a)

    def iste(self, s, ayar, oncelik=0):
        a = self.anahtar(s, ayar)
        with self._kilit:
            if a in self._bellek or a in self._bekleyen:
                return
            self._bekleyen.add(a)
        self._havuz.start(_Gorev(lambda: self._yap(a, s.kaynak, s.kare)), oncelik)

    def simdi(self, s, ayar):
        """Beklemeden çizer; sayfa hemen gösterilecekse"""
        a = self.anahtar(s, ayar)
        with self._kilit:
            self._bekleyen.add(a)
        self._yap(a, s.kaynak, s.kare)

    def bosalt(self):
        self._havuz.clear()
        with self._kilit:
            self._bellek.clear()
            self._bekleyen.clear()

    def _yap(self, a, kaynak, kare):
        kimlik, donus, ayar = a
        try:
            with self._kilit:       # sayfanın başka yöndeki hali varsa dosya yeniden okunmaz
                eski = next(((k[1], c) for k, c in self._bellek.items() if k[0] == kimlik and k[2] == ayar), None)
            if eski:
                c = Cizim(goruntu.dondur(eski[1].img, donus - eski[0]), eski[1].dpi)
            else:
                img, dpi = goruntu.sayfa_yukle(kaynak, kare)
                c = Cizim(goruntu.iyilestir(goruntu.dondur(img, donus), ayar), dpi)
        except Exception as e:
            with self._kilit:
                self._bekleyen.discard(a)
            self.olmadi.emit(a, str(e))
            return
        with self._kilit:
            if a not in self._bekleyen:
                return              # bu arada belge kapandı
            self._bekleyen.discard(a)
            self._bellek[a] = c
            toplam = sum(x.bayt() for x in self._bellek.values())
            while toplam > self.SINIR and len(self._bellek) > 2:
                toplam -= self._bellek.popitem(last=False)[1].bayt()
        self.hazir.emit(a)


class KucukResimci(QObject):
    """Küçük resimleri döndürülmemiş üretir; yön listede uygulanır."""
    hazir = Signal(int, QImage)

    def __init__(self, ust, en, boy):
        super().__init__(ust)
        self._boyut, self._bekleyen = (en, boy), set()
        self._havuz = QThreadPool(self)
        self._havuz.setMaxThreadCount(1)

    def iste(self, s):
        if s.kimlik not in self._bekleyen:
            self._bekleyen.add(s.kimlik)
            self._havuz.start(_Gorev(lambda: self._yap(s.kimlik, s.kaynak, s.kare)))

    def bosalt(self):
        self._havuz.clear()
        self._bekleyen.clear()

    def _yap(self, kimlik, kaynak, kare):
        try:
            q = qresim(goruntu.kucuk_resim(kaynak, kare, *self._boyut))
        except Exception:
            q = QImage()
        self.hazir.emit(kimlik, q)


class KelimeBulucu(QObject):
    """Arama açılınca bütün sayfaların kelimelerini sırayla bulur."""
    bulundu = Signal(int)

    def __init__(self, ust):
        super().__init__(ust)
        self._sonuc, self._sira, self._kosul = {}, deque(), threading.Condition()
        self._tur, self._acik, self._is = 0, True, None

    def kelimeler(self, s):
        """Sayfanın kelimeleri; henüz bakılmadıysa ya da okunamadıysa None"""
        r = self._sonuc.get(s.kimlik)
        return r[1] if r and r[0] == s.donus else None

    def bakildi(self, s) -> bool:
        r = self._sonuc.get(s.kimlik)
        return bool(r) and r[0] == s.donus

    def bak(self, sayfalar):
        with self._kosul:
            sirada = {(s.kimlik, d) for s, d in self._sira}
            self._sira.extend((s, s.donus) for s in sayfalar
                              if not self.bakildi(s) and (s.kimlik, s.donus) not in sirada)
            self._kosul.notify()
        if self._is is None:
            self._is = threading.Thread(target=self._calis, daemon=True)
            self._is.start()

    def birak(self, unut=False):
        with self._kosul:
            self._tur += 1
            self._sira.clear()
            if unut:
                self._sonuc.clear()

    def kapat(self):
        self.birak()
        with self._kosul:
            self._acik = False
            self._kosul.notify()

    def _calis(self):
        while True:
            with self._kosul:
                while self._acik and not self._sira:
                    self._kosul.wait()
                if not self._acik:
                    return
                (s, donus), tur = self._sira.popleft(), self._tur
            try:
                k = yazi_tanima.sayfa_kelimeleri(s, donus, lambda: self._tur != tur)
            except Exception:
                k = None
            if self._tur != tur:
                continue
            self._sonuc[s.kimlik] = donus, k
            try:
                self.bulundu.emit(s.kimlik)
            except RuntimeError:
                return
