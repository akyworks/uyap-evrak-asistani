"""Word dönüştürmeleri: UDF'den Word'e ve Word'den PDF'e."""
import base64
import binascii
import io
import os
import subprocess
import sys

import docx
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt
from docx.table import _Cell

from .metin import udf_xml
from .ortak import IS_MAC, IslemHatasi, dosyaya_yaz, hedefi_denetle, uzanti
from .udf import _XML_GECERSIZ

_HIZA = {"0": WD_ALIGN_PARAGRAPH.LEFT, "1": WD_ALIGN_PARAGRAPH.CENTER,
         "2": WD_ALIGN_PARAGRAPH.RIGHT, "3": WD_ALIGN_PARAGRAPH.JUSTIFY}
YAZI_TIPI = "Times New Roman"


# ------------------------------------------------------------------ UDF → Word

class _UdfOkuyucu:
    def __init__(self, kok):
        c = kok.find("content")
        self.metin = (c.text or "") if c is not None else ""
        self._utf16 = self.metin.encode("utf-16-le", "surrogatepass")     # UYAP konumları UTF-16 birimiyle sayar
        self.okunan = []
        self.resim = self.atlanan = 0

    def _parca(self, e):
        try:
            bas, uzunluk = int(e.get("startOffset")), int(e.get("length"))
        except (TypeError, ValueError):
            return ""
        return self._utf16[2 * bas:2 * (bas + uzunluk)].decode("utf-16-le", "replace")

    def paragraf(self, e, p):
        p.alignment = _HIZA.get(e.get("Alignment"), WD_ALIGN_PARAGRAPH.LEFT)
        p.paragraph_format.space_after = Pt(0)
        for o in e:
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
            metin = _XML_GECERSIZ.sub("", parca.replace("\u200b", "")).rstrip("\n")
            if metin:
                r = p.add_run(metin)
                r.bold, r.italic, r.underline = (o.get(a) == "true" for a in ("bold", "italic", "underline"))
                r.font.name = o.get("family") or e.get("family") or YAZI_TIPI
                try:
                    r.font.size = Pt(float(o.get("size") or e.get("size") or 12))
                except ValueError:
                    r.font.size = Pt(12)

    def tablo(self, e, yer):
        satirlar = e.findall("row")
        yerlesim, dolu, sutun = [], set(), 0
        for i, satir in enumerate(satirlar):
            j = 0
            for hucre in satir.findall("cell"):
                while (i, j) in dolu:
                    j += 1
                en, boy = (max(1, int(hucre.get(a) or 1)) for a in ("colSpan", "rowSpan"))
                boy = min(boy, len(satirlar) - i)
                dolu |= {(i + a, j + b) for a in range(boy) for b in range(en)}
                yerlesim.append((hucre, i, j, boy, en))
                j += en
                sutun = max(sutun, j)
        if not yerlesim:
            return
        if isinstance(yer, _Cell):
            t = yer.add_table(len(satirlar), sutun)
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

    def tamam_mi(self):
        """Biçimli okuma metnin tamamını kapsadı mı? Kapsamadıysa düz metne dönülür, yazı kaybolmaz."""
        def say(m):
            return sum(not c.isspace() for c in m)
        return say("".join(self.okunan)) >= say(self.metin)


def _bos_word():
    d = docx.Document()
    d.styles["Normal"].font.name = YAZI_TIPI
    d.styles["Normal"].font.size = Pt(12)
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
                elif o.tag == "paragraph":
                    okuyucu.paragraf(o, d.add_paragraph())
                elif o.tag == "table":
                    okuyucu.tablo(o, d)
            bicimli = bool(okuyucu.okunan) and okuyucu.tamam_mi()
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


# ------------------------------------------------------------------ Word → PDF

def word_den_pdf(kaynak, hedef) -> None:
    """Microsoft Word ile çevirir. Kullanıcının açık Word pencereleri kapatılmaz."""
    hedefi_denetle(hedef, [kaynak])
    if uzanti(kaynak) != ".docx":
        raise IslemHatasi("Yalnızca .docx uzantılı Word belgeleri çevrilebilir.")
    kaynak, hedef = os.path.abspath(kaynak), os.path.abspath(hedef)
    if os.name == "nt":
        _windows_word(kaynak, hedef)
    elif IS_MAC:
        _mac_word(kaynak, hedef)
    else:
        raise IslemHatasi("Bu dönüştürme Microsoft Word gerektirir.")


def _windows_word(kaynak, hedef):
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    word = belge = None
    try:
        try:
            # DispatchEx her zaman yeni bir Word başlatır; Dispatch kullanıcının açık Word'üne bağlanabiliyordu
            word = win32com.client.DispatchEx("Word.Application")
        except pythoncom.com_error:
            raise IslemHatasi("Microsoft Word bulunamadı. Bu dönüştürme için bilgisayarda Word kurulu olmalı.")
        try:
            word.Visible = False
            word.DisplayAlerts = 0
            word.AutomationSecurity = 3      # belgedeki makrolar çalışmasın
            belge = word.Documents.Open(kaynak, ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False)
            dosyaya_yaz(hedef, lambda gecici: belge.SaveAs(gecici, FileFormat=17))
        except pythoncom.com_error:
            raise IslemHatasi("Word belgeyi PDF'e çeviremedi. Belgeyi Word'de açıp hata verip vermediğine bakın.")
    finally:
        for kapat in (lambda: belge and belge.Close(SaveChanges=0), lambda: word and word.Quit(SaveChanges=0)):
            try:
                kapat()
            except Exception:
                pass
        belge = word = None
        pythoncom.CoUninitialize()


def _mac_word(kaynak, hedef):
    from docx2pdf import convert
    acikti = subprocess.run(["pgrep", "-x", "Microsoft Word"], capture_output=True).returncode == 0
    onceki = os.stat(hedef).st_mtime_ns if os.path.exists(hedef) else None
    stderr, sys.stderr = sys.stderr, sys.stderr or io.StringIO()       # paketlenmiş programda stderr yoktur
    try:
        convert(kaynak, hedef, keep_active=acikti)      # Word açıksa açık kalır
    except SystemExit:       # docx2pdf hata olunca programı kapatmaya çalışıyor
        pass
    finally:
        sys.stderr = stderr
    if not os.path.exists(hedef) or os.stat(hedef).st_mtime_ns == onceki:
        raise IslemHatasi(
            "Microsoft Word PDF'i oluşturamadı. Mac'inizde Word kurulu olmalı ve ilk kullanımda sorulan izin "
            "verilmelidir (Sistem Ayarları › Gizlilik ve Güvenlik › Otomasyon). Word klasör izni isterse belgenin "
            "bulunduğu klasörü seçip yeniden deneyin.")
