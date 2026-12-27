"""UDF'den Word'e dönüştürme"""
import base64
import binascii
import io
import re

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.shared import Pt
from docx.section import _BaseHeaderFooter
from docx.table import _Cell

from .metin import udf_xml
from .ortak import dosyaya_yaz, hedefi_denetle
from .udf import _XML_GECERSIZ
from .udf_pdf import SEKME, _sayi, madde

_HIZA = {"0": WD_ALIGN_PARAGRAPH.LEFT, "1": WD_ALIGN_PARAGRAPH.CENTER,
         "2": WD_ALIGN_PARAGRAPH.RIGHT, "3": WD_ALIGN_PARAGRAPH.JUSTIFY}
_SEKME = {"1": WD_TAB_ALIGNMENT.RIGHT, "2": WD_TAB_ALIGNMENT.CENTER, "4": WD_TAB_ALIGNMENT.DECIMAL}
YAZI_TIPI = "Times New Roman"


# ------------------------------------------------------------------ UDF → Word

class _UdfOkuyucu:
    def __init__(self, kok):
        c = kok.find("content")
        self.metin = (c.text or "") if c is not None else ""
        self._utf16 = self.metin.encode("utf-16-le", "surrogatepass")     # UYAP konumları UTF-16 birimiyle sayar
        self.okunan, self.sayaclar = [], {}
        self.resim = self.atlanan = 0

    def _parca(self, e):
        try:
            bas, uzunluk = int(e.get("startOffset")), int(e.get("length"))
        except (TypeError, ValueError):
            return ""
        return self._utf16[2 * bas:2 * (bas + uzunluk)].decode("utf-16-le", "replace") if bas >= 0 < uzunluk else ""

    def paragraf(self, e, p):
        p.alignment = _HIZA.get(e.get("Alignment"), WD_ALIGN_PARAGRAPH.LEFT)
        self._bicim(e, p.paragraph_format)
        isaret, yazilar = madde(e, self.sayaclar), [o for o in e if o.tag != "image"]
        if isaret:
            self._yaz(p, isaret + " ", yazilar[0] if yazilar else e, e, False)
        for o in e:
            if o.tag == "page-break":
                p.add_run().add_break(WD_BREAK.PAGE)
                continue
            parca = self._parca(o)
            self.okunan.append(parca)
            if o.tag == "image":
                try:
                    veri = io.BytesIO(base64.b64decode(o.get("imageData") or ""))
                    p.add_run().add_picture(veri, width=Pt(min(float(o.get("width") or 200), 480)))
                    self.resim += 1
                except (binascii.Error, ValueError, OSError, docx.image.exceptions.UnrecognizedImageError):
                    self.atlanan += 1
                continue
            metin = _XML_GECERSIZ.sub("", parca.replace("\u200b", ""))
            if o is e[-1]:                  # yalnızca paragrafın kendi sonu; aradaki satır sonları kalır
                metin = metin.rstrip("\n")
            if metin:
                self._yaz(p, metin, o, e)

    @staticmethod
    def _bicim(e, b):
        """Girinti, aralık ve sekme yerleri"""
        sol, sag = max(0, _sayi(e, "LeftIndent")), max(0, _sayi(e, "RightIndent"))
        ilk = max(-sol, _sayi(e, "FirstLineIndent"))
        if sol + sag + max(0, ilk) < 400:       # bozuk ölçü yazıyı sayfanın dışına atmasın
            b.left_indent, b.right_indent, b.first_line_indent = (Pt(v) if v else None for v in (sol, sag, ilk))
        b.space_before, b.space_after = (Pt(min(200, max(0, _sayi(e, a)))) for a in ("SpaceAbove", "SpaceBelow"))
        ek = min(3.0, max(0.0, _sayi(e, "LineSpacing")))
        if ek:
            b.line_spacing = 1 + ek
        for yer, hiza in re.findall(r"(?:^|,)\s*(-?\d+(?:\.\d+)?)(?::(\d))?", e.get("TabSet") or ""):
            if 0 < sol + float(yer) < 1500:
                b.tab_stops.add_tab_stop(Pt(sol + float(yer)), _SEKME.get(hiza, WD_TAB_ALIGNMENT.LEFT))

    @staticmethod
    def _yaz(p, metin, o, e, alti=True):
        r = p.add_run(metin)
        r.bold, r.italic = (o.get(a) == "true" for a in ("bold", "italic"))
        r.underline = alti and o.get("underline") == "true"
        r.font.name = o.get("family") or e.get("family") or YAZI_TIPI
        punto = _sayi(o, "size") or _sayi(e, "size")
        r.font.size = Pt(punto if 1 <= punto <= 400 else 12)

    def tablo(self, e, yer):
        satirlar = e.findall("row")
        yerlesim, dolu, sutun = [], set(), 0
        for i, satir in enumerate(satirlar):
            j = 0
            for hucre in satir.findall("cell"):
                while (i, j) in dolu:
                    j += 1
                en, boy = (min(200, max(1, int(_sayi(hucre, a, 1)))) for a in ("colSpan", "rowSpan"))
                boy = min(boy, len(satirlar) - i)
                dolu |= {(i + a, j + b) for a in range(boy) for b in range(en)}
                yerlesim.append((hucre, i, j, boy, en))
                j += en
                sutun = max(sutun, j)
        if not yerlesim:
            return
        if isinstance(yer, _BaseHeaderFooter):
            t = yer.add_table(len(satirlar), sutun, Pt(480))
        else:
            t = yer.add_table(len(satirlar), sutun)
        t.style = "Table Grid" if e.get("border") != "borderNone" else None
        for hucre, i, j, boy, en in yerlesim:
            h = t.cell(i, j)
            if boy > 1 or en > 1:
                h = h.merge(t.cell(i + boy - 1, j + en - 1))
            self.icerik(hucre, h, h.paragraphs[0])

    def icerik(self, e, yer, ilk=None):
        """ilk: hücre ya da üst bilgide hazır duran boş paragraf"""
        for o in e:
            if o.tag == "paragraph":
                self.paragraf(o, ilk or yer.add_paragraph())
                ilk = None
            elif o.tag == "table":
                self.tablo(o, yer)
            elif o.tag == "page-break":
                if not isinstance(yer, _Cell):
                    yer.add_page_break()
                self.icerik(o, yer)

    def tamam_mi(self):
        """Biçimli okuma metnin tamamını kapsadı mı? Kapsamadıysa düz metne dönülür, yazı kaybolmaz."""
        def say(m):
            return sum(not c.isspace() for c in m)
        return say("".join(self.okunan)) >= say(self.metin)


def _bos_word():
    d = docx.Document()
    d.styles["Normal"].font.name = YAZI_TIPI
    d.styles["Normal"].font.size = Pt(12)
    ayar = d.settings.element
    sekme = ayar.find(qn("w:defaultTabStop"))
    if sekme is not None:
        sekme.set(qn("w:val"), str(int(SEKME * 20)))        # UYAP Editör'deki aralık
    return d


def udf_den_docx(kaynak, hedef) -> dict:
    """Yazı biçimi, tablo ve resimleriyle aktarır. Beklenmedik yapıda bicimli=False ile düz metin yazar."""
    hedefi_denetle(hedef, [kaynak])
    kok = udf_xml(kaynak)
    okuyucu, bicimli = _UdfOkuyucu(kok), False
    d = _bos_word()
    elemanlar = kok.find("elements")
    if elemanlar is not None:
        try:
            for o in elemanlar:
                if o.tag in ("header", "footer"):
                    yer = getattr(d.sections[0], o.tag)
                    okuyucu.icerik(o, yer, yer.paragraphs[0])
                else:
                    okuyucu.icerik([o], d)
            bicimli = okuyucu.tamam_mi()        # boş belge de tamdır
        except Exception:
            bicimli = False
    if not bicimli:
        d = _bos_word()
        metin = okuyucu.metin or "".join(kok.itertext())
        for satir in _XML_GECERSIZ.sub("", metin.replace("\u200b", "")).splitlines():
            d.add_paragraph(satir)
    dosyaya_yaz(hedef, d.save)
    return {"bicimli": bicimli, "resim": okuyucu.resim if bicimli else 0,
            "atlanan": okuyucu.atlanan if bicimli else 0}
