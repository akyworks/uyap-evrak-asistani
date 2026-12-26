"""Uzun işlemleri arka planda çalıştırır; pencere donmaz, işlem iptal edilebilir. Aynı anda tek iş yürür."""
import threading
import traceback

from PySide6.QtCore import QObject, Signal, Slot

from ..cekirdek.ortak import IptalEdildi, IslemHatasi


class IsYonetici(QObject):
    basladi = Signal(str)
    ilerledi = Signal(int, int)
    bitti = Signal()
    hata = Signal(str, str)          # kullanıcıya gösterilecek metin, teknik ayrıntı
    iptal_edildi = Signal()
    _sonuc = Signal(str, object)     # arka plandan ana iş parçacığına

    def __init__(self, ust=None):
        super().__init__(ust)
        self._iptal = threading.Event()
        self._is = None
        self._tamam = None
        self._sonuc.connect(self._al)

    @property
    def calisiyor(self) -> bool:
        return self._is is not None

    def baslat(self, ad, islev, tamam) -> bool:
        """islev(ilerleme) arka planda, tamam(sonuç) ana iş parçacığında çağrılır."""
        if self._is is not None:
            return False
        self._iptal.clear()
        self._tamam = tamam

        def ilerleme(yapilan, toplam):
            if self._iptal.is_set():
                raise IptalEdildi
            self.ilerledi.emit(yapilan, toplam)

        def calis():
            try:
                self._sonuc.emit("tamam", islev(ilerleme))
            except IptalEdildi:
                self._sonuc.emit("iptal", None)
            except IslemHatasi as e:
                self._sonuc.emit("hata", (str(e), ""))
            except MemoryError:
                self._sonuc.emit("hata", ("Bellek yetmedi. Açık programları kapatıp yeniden deneyin.", ""))
            except Exception as e:
                self._sonuc.emit("hata", (f"Beklenmeyen bir hata oluştu: {e}", traceback.format_exc()))

        self._is = threading.Thread(target=calis, daemon=True)
        self.basladi.emit(ad)
        self._is.start()
        return True

    def iptal_et(self) -> None:
        self._iptal.set()

    def bekle(self, saniye) -> bool:
        """Program kapanırken işin durmasını bekler; durduysa True."""
        if self._is is not None:
            self._is.join(saniye)
            return not self._is.is_alive()
        return True

    @Slot(str, object)
    def _al(self, durum, deger):
        self._is, tamam = None, self._tamam
        self.bitti.emit()
        if durum == "tamam":
            tamam(deger)
        elif durum == "iptal":
            self.iptal_edildi.emit()
        else:
            self.hata.emit(*deger)
