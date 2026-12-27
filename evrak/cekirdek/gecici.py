"""Evrak kopyalarının durduğu geçici klasör. Kopyalar kişisel veri içerir; iş bitince diskte kalmamalı.

Windows açık dosyayı sildirmez: arka planda sayfa çizilirken klasör bırakılırsa ilk deneme başarısız olabilir.
Bu yüzden silinemeyen klasör, silinene kadar arka planda ve program kapanırken yeniden denenir."""
import atexit
import os
import shutil
import stat
import tempfile
import threading
import time
import weakref

_KAPANIS_SURESI = 5         # saniye; program kapanışı bundan uzun bekletilmez
_duranlar = set()           # henüz silinmemiş klasörler
_kilit = threading.RLock()  # çöp toplama, kilit tutulurken de araya girebilir


def _yine_dene(islev, yol, hata):
    """Windows salt okunur dosyayı silmez; önce izni açılır"""
    if isinstance(hata, FileNotFoundError):
        return
    try:
        os.chmod(yol, stat.S_IRWXU)
        islev(yol)
    except (OSError, TypeError):
        pass                # açık dosya: sonraki denemede silinir


def _sil(ad) -> bool:
    shutil.rmtree(ad, onexc=_yine_dene)
    if os.path.exists(ad):
        return False
    with _kilit:
        _duranlar.discard(ad)
    return True


def _silene_kadar(ad):
    bekleme = 0.1
    while not _sil(ad):
        time.sleep(bekleme)
        bekleme = min(bekleme * 1.5, 2)


def _birak(ad):
    if not _sil(ad):
        try:
            threading.Thread(target=_silene_kadar, args=(ad,), daemon=True).start()
        except RuntimeError:
            pass            # program kapanıyor: _kapanista siler


@atexit.register
def _kapanista():
    son = time.monotonic() + _KAPANIS_SURESI
    while True:
        with _kilit:
            kalan = list(_duranlar)
        if all([_sil(ad) for ad in kalan]) or time.monotonic() > son:
            return
        time.sleep(0.1)


class GeciciKlasor:
    """name: klasörün yolu. cleanup() ile ya da nesne bırakılınca silinir."""

    def __init__(self, on_ek):
        self.name = tempfile.mkdtemp(prefix=on_ek)
        with _kilit:
            _duranlar.add(self.name)
        self.cleanup = weakref.finalize(self, _birak, self.name)
        self.cleanup.atexit = False         # kapanışta _kapanista siler

    def __enter__(self):
        return self.name

    def __exit__(self, *_):
        self.cleanup()
