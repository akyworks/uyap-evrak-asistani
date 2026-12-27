"""Sayfa görünümünde açık belge: bir ya da birkaç dosyadan gelen sayfaların sırası ve yönü.
Kaynak dosyalar değişmez; değişiklikler yalnızca kaydedilince yeni dosyaya yazılır."""
import itertools
import os
from dataclasses import dataclass, field

from . import goruntu
from .gecici import GeciciKlasor
from .ortak import uzanti
from .udf_pdf import udf_den_pdf

_sayac = itertools.count(1)


@dataclass(eq=False)
class Sayfa:
    kaynak: str
    kare: int
    donus: int = 0          # saat yönünde 0/90/180/270
    isaretler: tuple = ()   # isaret.Isaret
    kimlik: int = field(default_factory=lambda: next(_sayac))
    asil: str = ""          # kullanıcının açtığı dosya; UDF'de kaynak geçici PDF'tir
    asil_kare: int = -1     # fotoğrafı düzeltilen sayfanın asıl dosyadaki sırası
    gecici: object = None   # geçici klasör; onu kullanan son sayfayla birlikte silinir

    @property
    def asil_no(self) -> int:
        """Kullanıcının açtığı dosyadaki sayfa numarası"""
        return (self.kare if self.asil_kare < 0 else self.asil_kare) + 1


class Belge:
    GERI_AL_SINIRI = 50

    def __init__(self):
        self.sayfalar, self.dosyalar, self.degisti = [], [], False
        self._gecmis = []
        self._ilk = None        # yalnızca ilk dosya, olduğu gibi: sayfaların kimlikleri

    @classmethod
    def kurulu(cls, yol, sayfalar):
        """Dava dosyasından gelen, daha önce düzenlenmiş belge"""
        b = cls()
        b.sayfalar, b.dosyalar = list(sayfalar), [yol]
        return b

    def ozet(self) -> tuple:
        """Sayfaların sırası, yönü ve işaretleri; iki an arasında değişiklik var mı diye karşılaştırılır"""
        return tuple((s.kimlik, s.donus, s.isaretler) for s in self.sayfalar)

    def islenmis(self) -> bool:
        """Açılan dosyadan farklı mı? Yeni dosyaya kaydedilmiş olsa da farklıdır."""
        return self.ozet() != self._ilk

    def ekle(self, yol) -> int:
        yol = os.path.abspath(yol)
        kaynak, gecici = yol, None
        if uzanti(yol) == ".udf":
            gecici = GeciciKlasor("evrak-udf-")
            kaynak = os.path.join(gecici.name, "belge.pdf")
            with goruntu._kilit:
                udf_den_pdf(yol, kaynak)
        n = goruntu.sayfa_sayisi(kaynak)
        if self.sayfalar:
            self._sakla()
        self.sayfalar = self.sayfalar + [Sayfa(kaynak, i, asil=yol, gecici=gecici) for i in range(n)]
        self.dosyalar.append(yol)
        if len(self.dosyalar) == 1:
            self._ilk = self.ozet()
        return n

    def _sakla(self):
        self._gecmis.append((self.degisti, [(s, s.donus, s.isaretler) for s in self.sayfalar]))
        del self._gecmis[:-self.GERI_AL_SINIRI]
        self.degisti = True

    def geri_alinabilir(self) -> bool:
        return bool(self._gecmis)

    def geri_al(self) -> None:
        if self._gecmis:
            self.degisti, durum = self._gecmis.pop()
            for s, donus, isaretler in durum:
                s.donus, s.isaretler = donus, isaretler
            self.sayfalar = [s for s, *_ in durum]

    def kaydedildi(self) -> None:
        self.degisti = False
        # Geri alınan her durum artık kayıttakinden farklıdır
        self._gecmis = [(True, d) for _, d in self._gecmis]

    def sira(self, kimlik) -> int:
        return next((i for i, s in enumerate(self.sayfalar) if s.kimlik == kimlik), -1)

    def dondur(self, dereceler: dict) -> None:
        """{sayfa sırası: derece}"""
        self._sakla()
        for i, derece in dereceler.items():
            self.sayfalar[i].donus = (self.sayfalar[i].donus + derece) % 360

    def isaretle(self, isaretler: dict) -> None:
        """{sayfa sırası: yeni işaretler}"""
        self._sakla()
        for i, yeni in isaretler.items():
            self.sayfalar[i].isaretler = tuple(yeni)

    def degistir(self, goruntuler: dict) -> list:
        """{sayfa sırası: (görüntü, dpi)}; sayfaların yerine düzeltilmiş görüntüleri koyar, yeni sayfaları döndürür."""
        gecici = GeciciKlasor("evrak-foto-")
        yeni = {}
        for i, (img, dpi) in goruntuler.items():
            yol = os.path.join(gecici.name, f"{i}.png")
            img.save(yol, dpi=(dpi, dpi), compress_level=1)
            yeni[i] = Sayfa(yol, 0, asil=self.sayfalar[i].asil, asil_kare=self.sayfalar[i].asil_no - 1,
                            gecici=gecici)
        self._sakla()
        self.sayfalar = [yeni.get(i, s) for i, s in enumerate(self.sayfalar)]
        return list(yeni.values())

    def sayfayi_yenile(self, i, yol, gecici, isaretler) -> Sayfa:
        """Yazısı değiştirilen sayfanın yerine yol'daki tek sayfalık PDF'i koyar; yönü ve asıl dosyadaki yeri aynı kalır"""
        s = self.sayfalar[i]
        yeni = Sayfa(yol, 0, s.donus, tuple(isaretler), asil=s.asil, asil_kare=s.asil_no - 1, gecici=gecici)
        self._sakla()
        self.sayfalar = [yeni if x is s else x for x in self.sayfalar]
        return yeni

    def sil(self, siralar) -> None:
        self._sakla()
        self.sayfalar = [s for i, s in enumerate(self.sayfalar) if i not in set(siralar)]

    def sirala(self, kimlikler) -> None:
        yeni = sorted(self.sayfalar, key=lambda s: kimlikler.index(s.kimlik))
        if yeni != self.sayfalar:
            self._sakla()
            self.sayfalar = yeni
