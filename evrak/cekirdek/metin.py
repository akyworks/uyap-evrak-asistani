"""PDF, Word ve UDF belgelerinden düz metin çıkarır."""
import xml.etree.ElementTree as ET
import zipfile
import zlib

import docx
from docx.oxml.ns import qn
from docx.table import Table

from .docx_numara import numaralari_yaz
from .ortak import IslemHatasi, ilerleme_yok, pdf_ac, uzanti


def udf_xml(yol):
    """UDF dosyasının content.xml kökü"""
    try:
        with zipfile.ZipFile(yol) as z:
            return ET.fromstring(z.read("content.xml"))
    except (OSError, KeyError, zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError, ET.ParseError):
        raise IslemHatasi("UDF dosyası okunamadı. Dosya bozuk olabilir.")


def sarmali_ac(kok, etiketler) -> None:
    """Yazıyı saran öğeyi kaldırır, içindekileri yerinde bırakır"""
    for e in list(kok.iter(*map(qn, etiketler))):
        ic = e.find(qn("w:sdtContent")) if e.tag == qn("w:sdt") else e
        ust, yer = e.getparent(), e.getparent().index(e)
        ust[yer:yer + 1] = [c for c in ic if not str(c.tag).endswith("Pr")] if ic is not None else []


def docx_ac(yol):
    """Form alanı, birleştirme alanı ve izlenen değişiklikle eklenen yazılar paragrafın kendi yazısı olur.
    python-docx bunları atlar. Silinmiş olarak izlenen yazı dışarıda kalır."""
    try:
        d = docx.Document(yol)
        sarmali_ac(d.element.body, ("w:sdt", "w:smartTag", "w:customXml", "w:fldSimple", "w:ins", "w:moveTo"))
        return d
    except Exception:
        raise IslemHatasi("Word belgesi okunamadı. Dosya bozuk, şifreli ya da eski biçimde (.doc) olabilir.")


def _docx_satirlari(yer) -> list:
    """Paragraflar ve tablolar belgedeki sırayla; tablonun içindeki tablolar dahil"""
    satirlar = []
    for oge in yer.iter_inner_content():
        if isinstance(oge, Table):
            gorulen = set()                     # birleştirilmiş hücre her satır ve sütunda yeniden gelir
            for satir in oge.rows:
                hucreler = []
                for h in satir.cells:
                    if h._tc not in gorulen:
                        gorulen.add(h._tc)
                        hucreler.append("\n".join(_docx_satirlari(h)).strip())
                if any(hucreler):
                    satirlar.append(" | ".join(filter(None, hucreler)))
        elif oge.text.strip():
            satirlar.append(oge.text)
    return satirlar


def belge_metni_cikar(yol: str, sayfa_basliklari: bool = False) -> str:
    """Görsellerde ve taranmış belgelerde boş döner."""
    uz = uzanti(yol)
    if uz == ".pdf":
        with pdf_ac(yol) as doc:
            metinler = [s.get_text() for s in doc]
        if sayfa_basliklari:
            return "\n".join(f"--- [ Sayfa {i} ] ---\n{m}" for i, m in enumerate(metinler, 1) if m.strip())
        return "\n".join(metinler)
    if uz == ".docx":
        d = docx_ac(yol)
        numaralari_yaz(d)
        return "\n".join(_docx_satirlari(d))
    if uz == ".udf":
        kok = udf_xml(yol)
        c = kok.find("content")
        metin = c.text if c is not None and c.text else "".join(kok.itertext())
        return metin.replace("\u200b", "")
    return ""


def belge_oku(yol: str, ilerleme=ilerleme_yok) -> dict:
    """Evraktaki yazı; taranmış sayfalar yazı tanımayla okunur.
    {'sayfalar': [metin], 'taninan': yazı tanımayla okunan sayfa sayısı, 'okunamayan': [sayfa no]}"""
    from . import goruntu, yazi_tanima
    from .belge import Sayfa
    sonuc = {"sayfalar": [], "taninan": 0, "okunamayan": []}
    uz = uzanti(yol)
    if uz in (".udf", ".docx"):
        sonuc["sayfalar"] = [belge_metni_cikar(yol)]
        return sonuc
    if uz == ".pdf":
        with goruntu._kilit, pdf_ac(yol) as doc:
            metinler = [s.get_text() for s in doc]
    else:
        metinler = [""] * goruntu.sayfa_sayisi(yol)
    for i, m in enumerate(metinler):
        ilerleme(i, len(metinler))
        if not m.strip():
            kelimeler = yazi_tanima.sayfa_kelimeleri(Sayfa(yol, i), 0)
            if kelimeler is None:
                sonuc["okunamayan"].append(i + 1)
            elif kelimeler:
                m = yazi_tanima.kutudaki_metin(kelimeler, (float("-inf"),) * 2 + (float("inf"),) * 2)
                sonuc["taninan"] += 1
        sonuc["sayfalar"].append(m.strip())
    return sonuc
