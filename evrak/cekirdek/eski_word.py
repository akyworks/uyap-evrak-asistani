"""Eski Word dosyası (.doc): geçici klasörde .docx kopyasına çevrilir, işlemler kopyayla yapılır. Asıl dosyaya dokunulmaz."""
import os
import shutil
import stat

import docx
from doc2docx import convert
from doc2docx.errors import EncryptedDocumentError

from .gecici import GeciciKlasor
from .ortak import IslemHatasi

_ONERI = "Word'de açıp “Farklı Kaydet” ile .docx olarak kaydedin, sonra o dosyayı ekleyin."
# Çeviricinin bildirdiği kayıplar; ötekiler küçük biçim farklarıdır
_KAYIPLAR = (("PICTURE", "resimler"), ("OFFICEART", "çizimler"), ("TEXTBOX", "metin kutuları"),
             ("HEADER_FOOTER", "üst ve alt bilgi"), ("NUMBERING", "numaralar"))


def cevir(yol) -> tuple:
    """(geçici klasör, .docx kopyasının yolu, aktarılamamış olabilecekler). Klasör nesnesi bırakılınca kopya silinir."""
    ad = os.path.basename(yol)
    klasor = GeciciKlasor("evrak-word-")
    hedef = os.path.join(klasor.name, os.path.splitext(ad)[0] + ".docx")
    kayip = []
    try:
        with open(yol, "rb") as f:
            yeni_bicim = f.read(4) == b"PK\x03\x04"         # adı .doc, kendisi .docx; is_zipfile .doc'un içindeki ZIP'e aldanır
        if yeni_bicim:
            shutil.copyfile(yol, hedef)
        else:
            for u in convert(yol, hedef).report.diagnostics:
                if u.severity != "info" and u.code.endswith(("_DEFERRED", "_MALFORMED", "_OMITTED")):
                    kayip += [k for iz, k in _KAYIPLAR if iz in u.code and k not in kayip]
        docx.Document(hedef)
        os.chmod(hedef, stat.S_IREAD)           # Word'de açılan kopyaya yazılıp emek kaybolmasın
    except EncryptedDocumentError:
        klasor.cleanup()
        raise IslemHatasi(f"“{ad}” şifreli. Word'de şifresini kaldırıp .docx olarak kaydedin, sonra o dosyayı ekleyin.")
    except Exception:                           # bozuk dosyada çevirici her tür hatayı verebilir
        klasor.cleanup()
        raise IslemHatasi(f"“{ad}” açılamadı. {_ONERI}")
    return klasor, hedef, kayip
