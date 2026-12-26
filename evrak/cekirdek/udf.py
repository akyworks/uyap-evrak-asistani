"""UYAP'ın UDF biçimi: belge oluşturma ve Word'den UDF'e çevirme."""
import base64
import io
import re
import xml.etree.ElementTree as ET
import zipfile

import docx
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from PIL import Image

from .ortak import dosyaya_yaz


_XML_GECERSIZ = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_NS_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_NS_V = "{urn:schemas-microsoft-com:vml}"
_NS_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


class UdfBelge:
    YAZI_TIPI = "Times New Roman"

    def __init__(self):
        self.paragraflar = []

    def paragraf_ekle(self, ogeler, hiza=0):
        self.paragraflar.append((hiza, list(ogeler)))

    def tablo_ekle(self, satirlar, genislikler):
        self.paragraflar.append(("TABLO", satirlar, list(genislikler)))

    @staticmethod
    def _temiz(metin):
        metin = _XML_GECERSIZ.sub("", metin).replace("\r", "").replace("\n", " ")
        return metin.replace("]]>", "] ]>")

    def xml_uret(self):
        icerik = []
        elemanlar = []
        durum = {"konum": 0}
        yazi = self.YAZI_TIPI

        def paragraf_xml(hiza, ogeler):
            konum = durum["konum"]
            temiz_ogeler = []
            for o in ogeler:
                if o[0] == "metin":
                    t = self._temiz(o[1])
                    if t:
                        temiz_ogeler.append(("metin", t, o[2] if len(o) > 2 and o[2] else {}))
                else:
                    temiz_ogeler.append(o)

            satirlar = ['<paragraph Alignment="%d">' % int(hiza)]
            if not temiz_ogeler:
                icerik.append("\n")
                satirlar.append('<content family="%s" size="12" startOffset="%d" length="1" />' % (yazi, konum))
                konum += 1
            else:
                for i, o in enumerate(temiz_ogeler):
                    son = (i == len(temiz_ogeler) - 1)
                    if o[0] == "metin":
                        t = o[1] + ("\n" if son else "")
                        b = o[2]
                        run_yazi = b.get("family") or self.YAZI_TIPI
                        boyut = int(b.get("size") or 12)
                        ek = ""
                        if b.get("bold"):
                            ek += 'bold="true" '
                        if b.get("italic"):
                            ek += 'italic="true" '
                        if b.get("underline"):
                            ek += 'underline="true" '
                        icerik.append(t)
                        satirlar.append('<content %sfamily="%s" size="%d" startOffset="%d" length="%d" />'
                                        % (ek, run_yazi, boyut, konum, len(t)))
                        konum += len(t)
                    else:
                        icerik.append("\u00b8")
                        satirlar.append('<image imageData="%s" width="%.1f" height="%.1f" '
                                        'startOffset="%d" length="1" />' % (o[1], o[2], o[3], konum))
                        konum += 1
                        if son:
                            icerik.append("\n")
                            satirlar.append('<content family="%s" size="12" startOffset="%d" length="1" />'
                                            % (yazi, konum))
                            konum += 1
            satirlar.append("</paragraph>")
            durum["konum"] = konum
            return "".join(satirlar)

        for oge in self.paragraflar:
            if oge[0] == "TABLO":
                _, satirlar, genislikler = oge
                parcalar = ['<table tableName="Sabit" columnCount="%d" columnSpans="%s" border="borderCell">'
                            % (len(genislikler), ",".join("%d" % max(1, round(g)) for g in genislikler))]
                for n, satir in enumerate(satirlar, 1):
                    parcalar.append('<row rowName="row%d" rowType="dataRow">' % n)
                    for hucre in satir:
                        ek = ""
                        if hucre.get("rowspan", 1) > 1:
                            ek += ' rowSpan="%d"' % hucre["rowspan"]
                        if hucre.get("colspan", 1) > 1:
                            ek += ' colSpan="%d"' % hucre["colspan"]
                        parcalar.append("<cell%s>" % ek)
                        pars = hucre["paragraflar"] or [(0, [])]
                        for h, og in pars:
                            parcalar.append(paragraf_xml(h, og))
                        parcalar.append("</cell>")
                    parcalar.append("</row>")
                parcalar.append("</table>")
                elemanlar.append("".join(parcalar))
            else:
                elemanlar.append(paragraf_xml(oge[0], oge[1]))

        return (
            '<?xml version="1.0" encoding="UTF-8" ?>\n'
            '<template format_id="1.8" >\n'
            '<content><![CDATA[' + "".join(icerik) + ']]></content>\n'
            '<properties><pageFormat mediaSizeName="1" leftMargin="42.525000000000006" '
            'rightMargin="42.525000000000006" topMargin="42.525000000000006" '
            'bottomMargin="42.525000000000006" paperOrientation="1" headerFOffset="20.0" '
            'footerFOffset="20.0" /></properties>\n'
            '<elements resolver="hvl-default">\n' + "\n".join(elemanlar) + '\n</elements>\n'
            '<styles><style name="default" description="Geçerli" family="Dialog" size="12" '
            'bold="false" italic="false" foreground="-13421773" />'
            '<style name="hvl-default" family="Times New Roman" size="12" description="Gövde" /></styles>\n'
            '</template>'
        )

    def kaydet(self, yol):
        xml = self.xml_uret().encode("utf-8")
        ET.fromstring(xml)       # bozuk dosya yazmaktansa burada hata versin

        def yaz(gecici):
            with zipfile.ZipFile(gecici, "w", zipfile.ZIP_DEFLATED) as zf:
                zf.writestr("content.xml", xml)
        dosyaya_yaz(yol, yaz)


def _resmi_hazirla_udf(blob, azami_piksel=1600, jpeg_zorla=False):
    try:
        img = Image.open(io.BytesIO(blob))
        img.load()
    except Exception:
        return None
    fmt = (img.format or "").upper()
    try:
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            img = img.convert("RGBA")
            zemin = Image.new("RGB", img.size, "white")
            zemin.paste(img, mask=img.split()[3])
            img = zemin
        elif img.mode != "RGB":
            img = img.convert("RGB")
        w, h = img.size
        if w > azami_piksel:
            img = img.resize((azami_piksel, max(1, round(h * azami_piksel / w))), Image.LANCZOS)
            w, h = img.size
        cikti = io.BytesIO()
        if jpeg_zorla or fmt in ("JPEG", "MPO"):
            img.save(cikti, "JPEG", quality=88, optimize=True)
            uzanti = "jpg"
        else:
            img.save(cikti, "PNG", optimize=True)
            uzanti = "png"
        return cikti.getvalue(), uzanti, w, h
    except Exception:
        return None


def _resim_ogesi_udf(blob, genislik_pt, max_pt, resimler, ist, jpeg_zorla=False):
    hazir = _resmi_hazirla_udf(blob, jpeg_zorla=jpeg_zorla)
    if hazir is None:
        ist["atlanan"] += 1
        return None
    veri, uzanti, pw, ph = hazir
    gen = float(genislik_pt) if genislik_pt else float(pw)
    gen = max(16.0, min(gen, float(max_pt)))
    yuk = gen * ph / pw
    resimler.append((veri, uzanti))
    ist["resim"] += 1
    return ("resim", base64.b64encode(veri).decode("ascii"), gen, yuk)


def _docx_hiza(p):
    a = p.alignment
    if a is None:
        try:
            a = p.style.paragraph_format.alignment
        except Exception:
            a = None
    if a is None:
        return 0
    ad = str(getattr(a, "name", a)).upper()
    if "CENTER" in ad:
        return 1
    if "RIGHT" in ad:
        return 2
    if "JUSTIFY" in ad or "DISTRIBUTE" in ad:
        return 3
    return 0


def _docx_stil_degeri(p, ozellik):
    try:
        s = p.style
    except Exception:
        return None
    while s is not None:
        try:
            v = getattr(s.font, ozellik)
        except Exception:
            v = None
        if v is not None:
            return v
        s = s.base_style
    return None


def _docx_medya(el, d):
    kok = el
    if el.tag == _NS_MC + "AlternateContent":
        secimler = [c for c in el if c.tag == _NS_MC + "Choice"] or \
                   [c for c in el if c.tag == _NS_MC + "Fallback"]
        if not secimler:
            return []
        kok = secimler[0]
    genislik_pt = None
    ext = next(kok.iter(_NS_WP + "extent"), None)
    if ext is not None:
        try:
            genislik_pt = int(ext.get("cx")) / 12700.0
        except (TypeError, ValueError):
            genislik_pt = None
    bulunan = []
    for blip in kok.iter(_NS_A + "blip"):
        rid = blip.get(_NS_R + "embed")
        if rid and rid in d.part.related_parts:
            bulunan.append((d.part.related_parts[rid].blob, genislik_pt))
    for im in kok.iter(_NS_V + "imagedata"):
        rid = im.get(_NS_R + "id")
        if rid and rid in d.part.related_parts:
            bulunan.append((d.part.related_parts[rid].blob, None))
    return bulunan


def _docx_paragraf_isle(p, d, max_px, resimler, ist):
    hiza = _docx_hiza(p)
    stil_kalin = _docx_stil_degeri(p, "bold")
    stil_italik = _docx_stil_degeri(p, "italic")
    stil_punto = _docx_stil_degeri(p, "size")
    sonuc = []
    mevcut = []

    def kapat():
        sonuc.append((hiza, list(mevcut)))
        del mevcut[:]

    runlar = p._p.xpath("./w:r | ./w:hyperlink/w:r | ./w:ins/w:r | ./w:smartTag/w:r")
    for r in runlar:
        run = Run(r, p)
        f = run.font
        kalin = f.bold if f.bold is not None else stil_kalin
        italik = f.italic if f.italic is not None else stil_italik
        punto = f.size if f.size is not None else stil_punto
        try:
            boyut = int(round(punto.pt)) if punto is not None else 12
        except Exception:
            boyut = 12
        bicim = {"bold": bool(kalin), "italic": bool(italik),
                 "underline": bool(f.underline), "size": max(6, min(boyut, 72))}
        metin = []

        def metni_bosalt():
            if metin:
                mevcut.append(("metin", "".join(metin), bicim))
                del metin[:]

        for el in r.iterchildren():
            etiket = el.tag
            if etiket == qn("w:t"):
                metin.append(el.text or "")
            elif etiket == qn("w:tab"):
                metin.append("\t")
            elif etiket == qn("w:noBreakHyphen"):
                metin.append("-")
            elif etiket == qn("w:br"):
                if el.get(qn("w:type")) == "page":
                    continue
                metni_bosalt()
                kapat()
            elif etiket in (qn("w:drawing"), qn("w:pict"), qn("w:object"), _NS_MC + "AlternateContent"):
                metni_bosalt()
                for blob, gen_pt in _docx_medya(el, d):
                    oge = _resim_ogesi_udf(blob, gen_pt, max_px, resimler, ist)
                    if oge:
                        mevcut.append(oge)
        metni_bosalt()
    kapat()
    return sonuc


def _docx_hucre_span(tc):
    gs = tc.xpath("./w:tcPr/w:gridSpan")
    try:
        return max(1, int(gs[0].get(qn("w:val")))) if gs else 1
    except (TypeError, ValueError):
        return 1


def _docx_tablo_duz_isle(t, d, belge, max_px, resimler, ist):
    for satir in t.rows:
        gorulen = set()
        ogeler = []
        resimli = []
        for hucre in satir.cells:
            if hucre._tc in gorulen:
                continue
            gorulen.add(hucre._tc)
            if ogeler:
                ogeler.append(("metin", "\t", {}))
            ilk_paragraf = True
            for hp in hucre.paragraphs:
                for _, og in _docx_paragraf_isle(hp, d, max_px, resimler, ist):
                    metinler = [o for o in og if o[0] != "resim"]
                    resimli.extend(o for o in og if o[0] == "resim")
                    if metinler:
                        if not ilk_paragraf:
                            ogeler.append(("metin", " ", {}))
                        ogeler.extend(metinler)
                        ilk_paragraf = False
        belge.paragraf_ekle(ogeler, 0)
        for o in resimli:
            belge.paragraf_ekle([o], 1)


def _docx_tablo_isle(t, d, belge, max_px, resimler, ist):
    tbl = t._tbl
    trler = tbl.xpath("./w:tr")
    if not trler:
        return
    izgara = []
    for gc in tbl.xpath("./w:tblGrid/w:gridCol"):
        try:
            izgara.append(int(gc.get(qn("w:w"))) / 20.0)
        except (TypeError, ValueError):
            izgara.append(0.0)
    sutun_say = max([len(izgara)] + [
        sum(_docx_hucre_span(tc) for tc in tr.xpath("./w:tc")) for tr in trler])
    if len(izgara) != sutun_say or sum(izgara) <= 0:
        izgara = [510.0 / sutun_say] * sutun_say
    toplam = sum(izgara)
    if toplam > 510.0:
        izgara = [g * 510.0 / toplam for g in izgara]

    satirlar = []
    for tr in trler:
        satir = []
        sutun = 0
        for tc in tr.xpath("./w:tc"):
            span = _docx_hucre_span(tc)
            gen = sum(izgara[sutun:sutun + span]) or izgara[0]
            sutun += span
            pars = []
            for cocuk in tc.iterchildren():
                if cocuk.tag == qn("w:p"):
                    pars.extend(_docx_paragraf_isle(Paragraph(cocuk, d), d, max(30, int(gen) - 12), resimler, ist))
                elif cocuk.tag == qn("w:tbl"):
                    alt = UdfBelge()
                    _docx_tablo_duz_isle(Table(cocuk, d), d, alt, max(30, int(gen) - 12), resimler, ist)
                    pars.extend(alt.paragraflar)
            satir.append({"paragraflar": pars, "colspan": span})
        satirlar.append(satir)
    belge.tablo_ekle(satirlar, izgara)


def docx_to_udf_cevir(kaynak_docx_yol, max_px=510):
    d = docx.Document(kaynak_docx_yol)
    belge = UdfBelge()
    resimler = []
    ist = {"resim": 0, "atlanan": 0}
    for cocuk in d.element.body.iterchildren():
        if cocuk.tag == qn("w:p"):
            for hiza, ogeler in _docx_paragraf_isle(Paragraph(cocuk, d), d, max_px, resimler, ist):
                belge.paragraf_ekle(ogeler, hiza)
        elif cocuk.tag == qn("w:tbl"):
            _docx_tablo_isle(Table(cocuk, d), d, belge, max_px, resimler, ist)
    ist["paragraf"] = len(belge.paragraflar)
    return belge, ist, resimler
