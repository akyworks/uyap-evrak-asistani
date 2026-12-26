"""PDF, Word ve UDF belgelerinden düz metin çıkarır."""
import xml.etree.ElementTree as ET
import zipfile

import docx
from docx.table import Table

from .ortak import IslemHatasi, pdf_ac, uzanti


def udf_xml(yol):
    """UDF dosyasının content.xml kökü"""
    try:
        with zipfile.ZipFile(yol) as z:
            return ET.fromstring(z.read("content.xml"))
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError):
        raise IslemHatasi("UDF dosyası okunamadı. Dosya bozuk olabilir.")


def docx_ac(yol):
    try:
        return docx.Document(yol)
    except Exception:
        raise IslemHatasi("Word belgesi okunamadı. Dosya bozuk, şifreli ya da eski biçimde (.doc) olabilir.")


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
        parcalar = []
        for oge in docx_ac(yol).iter_inner_content():      # paragraflar ve tablolar belgedeki sırayla
            if isinstance(oge, Table):
                for satir in oge.rows:
                    hucreler = []
                    for h in satir.cells:
                        if h.text.strip() and (not hucreler or hucreler[-1] != h.text.strip()):
                            hucreler.append(h.text.strip())
                    if hucreler:
                        parcalar.append(" | ".join(hucreler))
            elif oge.text.strip():
                parcalar.append(oge.text)
        return "\n".join(parcalar)
    if uz == ".udf":
        kok = udf_xml(yol)
        c = kok.find("content")
        metin = c.text if c is not None and c.text else "".join(kok.itertext())
        return metin.replace("\u200b", "")
    return ""
