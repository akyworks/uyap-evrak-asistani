"""Windows: program açıkken “Birlikte aç” ile seçilen evrak yeni pencere yerine açık pencereye gider.
macOS bunu kendisi yapar; orada kullanılmaz (Mac paketinde QtNetwork yoktur)."""
import hashlib
import json
import os
import sys
import tempfile
import time

from PySide6.QtCore import QLockFile, QObject
from PySide6.QtNetwork import QLocalServer, QLocalSocket

_TAMAM = b"tamam"


class TekPencere(QObject):
    """İlk açılan program evrakları dinler. Birlikte seçilen evraklar için Windows aynı anda birkaç program
    başlatabildiğinden ilk olanı kilit dosyası belirler."""

    def __init__(self, ust, alinca, klasor=None):
        super().__init__(ust)
        yol = os.path.join(klasor or tempfile.gettempdir(), "uyap-evrak-asistani.lock")
        self._ad = "UyapEvrakAsistani-" + hashlib.sha256(os.path.normcase(yol).encode()).hexdigest()[:16]
        self._alinca = alinca
        self._kilit = QLockFile(yol)
        self._kilit.setStaleLockTime(0)         # uzun süre açık kalan programın kilidi eskimiş sayılmaz
        self._sunucu = None

    def dinle(self) -> bool:
        """Başka program dinlemiyorsa dinlemeye başlar."""
        if not self._kilit.tryLock(0):
            return False
        self._sunucu = QLocalServer(self)
        self._sunucu.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self._sunucu.newConnection.connect(self._baglanti)
        QLocalServer.removeServer(self._ad)
        if not self._sunucu.listen(self._ad):
            self.kapat()                        # dinleyemeyen program sırayı tutmasın
            return False
        return True

    def aktar(self, yollar, sure=8.0) -> bool:
        """Evrakları açık programa verir. Verilemezse False döner, bu program evrakları kendisi açar."""
        son = time.monotonic() + sure           # öteki program daha açılıyor olabilir
        while time.monotonic() < son:
            if self.dinle():                    # öteki program bu sırada kapandı
                return False
            s = QLocalSocket()
            s.connectToServer(self._ad)
            if s.waitForConnected(500):
                _one_gecme_izni()
                s.write(json.dumps([os.path.abspath(y) for y in yollar], ensure_ascii=False).encode("utf-8", "surrogatepass") + b"\n")
                while s.bytesToWrite() and time.monotonic() < son and s.waitForBytesWritten(500):
                    pass
                while time.monotonic() < son and s.state() == QLocalSocket.LocalSocketState.ConnectedState:
                    if s.waitForReadyRead(500) and _TAMAM in bytes(s.peek(len(_TAMAM))):
                        return True
                s.abort()                       # öteki program sonradan okuyup evrakı ikinci kez açmasın
            time.sleep(0.1)                     # kapandıysa döngünün başında bu program dinlemeye geçer
        return False

    def kapat(self):
        if self._sunucu:
            self._sunucu.close()
            self._sunucu = None
        self._kilit.unlock()

    def _baglanti(self):
        while self._sunucu and (s := self._sunucu.nextPendingConnection()):
            s.readyRead.connect(lambda s=s: self._oku(s))
            s.disconnected.connect(s.deleteLater)
            self._oku(s)                        # yazı bağlantıdan önce gelmiş olabilir

    def _oku(self, s):
        if not s.canReadLine():
            return
        try:
            yollar = json.loads(bytes(s.readLine()).decode("utf-8", "surrogatepass"))
        except ValueError:
            yollar = None
        if not (isinstance(yollar, list) and all(isinstance(y, str) for y in yollar)):
            s.abort()
            return
        if s.state() != QLocalSocket.LocalSocketState.ConnectedState:
            return                              # gönderen vazgeçti, evrakları kendisi açtı
        s.write(_TAMAM)
        s.flush()
        self._alinca(yollar)


def _one_gecme_izni():
    """Windows, arka plandaki pencerenin öne geçmesine ancak öndeki program izin verirse razı olur."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
