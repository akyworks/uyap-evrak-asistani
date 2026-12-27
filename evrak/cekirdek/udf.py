"""UYAP'ın UDF biçimi: belge oluşturma ve Word'den UDF'e çevirme."""
import base64
import contextlib
import io
import re
import xml.etree.ElementTree as ET
import zipfile

from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml.table import CT_Tc
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.text.run import Run
from PIL import Image

from .docx_numara import numaralari_yaz
from .metin import docx_ac
from .ortak import dosyaya_yaz


_XML_GECERSIZ = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_NS_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_NS_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_NS_V = "{urn:schemas-microsoft-com:vml}"
_NS_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_NS_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"


def _uzunluk(metin) -> int:
    """UYAP konumları UTF-16 birimiyle sayar; emoji gibi işaretler iki birimdir"""
    return len(metin.encode("utf-16-le", "surrogatepass")) // 2


def _dikey_birlesmeyi_ac(satirlar) -> list:
    """UYAP Editör rowSpan'i tanımaz, alttaki satırın hücrelerini sola kaydırır; birleşik yerin altına boş hücre konur"""
    sonuc, suren = [], {}           # sütun → (kalan satır, genişlik)
    for satir in satirlar:
        yeni, sutun, hucreler, yeni_suren = [], 0, list(satir), {}
        while hucreler or any(s >= sutun for s in suren):
            if sutun in suren:
                kalan, en = suren[sutun]
                yeni.append(_bos_hucre(en))
                if kalan > 1:
                    yeni_suren[sutun] = (kalan - 1, en)
            elif hucreler:
                h = hucreler.pop(0)
                en = h.get("colspan", 1)
                if h.get("rowspan", 1) > 1:
                    yeni_suren[sutun] = (h["rowspan"] - 1, en)
                yeni.append(h)
            else:                   # kısa satır: birleşik sütuna kadar olan yer boş kalır
                en = min(s for s in suren if s >= sutun) - sutun
                yeni.append(_bos_hucre(en))
            sutun += en
        suren = yeni_suren
        sonuc.append(yeni)
    return sonuc


def _bos_hucre(en):
    return {"paragraflar": [], "colspan": en, "rowspan": 1}


class Hiza(int):
    """Paragrafın hizası; varsa girinti, aralık ve sekme yerleriyle (UDF özellikleri, punto)"""
    def __new__(cls, hiza, **ozellik):
        h = super().__new__(cls, hiza)
        h.ozellik = {a: d for a, d in ozellik.items() if d}
        return h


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

            satirlar = ['<paragraph Alignment="%d"%s>' % (int(hiza), "".join(
                ' %s="%s"' % (a, d if isinstance(d, str) else round(d, 2)) for a, d in getattr(hiza, "ozellik", {}).items()))]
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
                                        % (ek, run_yazi, boyut, konum, _uzunluk(t)))
                        konum += _uzunluk(t)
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
                for n, satir in enumerate(_dikey_birlesmeyi_ac(satirlar), 1):
                    parcalar.append('<row rowName="row%d" rowType="dataRow">' % n)
                    for hucre in satir:
                        ek = ""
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
            # “]]>” iki ayrı biçimli parçanın birleştiği yerde de oluşabilir; metin değişmeden bölünür
            '<content><![CDATA[' + "".join(icerik).replace("]]>", "]]]]><![CDATA[>") + ']]></content>\n'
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
    a = None
    for b in [p, *(s.paragraph_format for s in _stil_zinciri(p))]:
        with contextlib.suppress(ValueError, KeyError):
            a = b.alignment
        if a is not None:
            break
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


def _stil_zinciri(p):
    """Paragrafın stili ve türediği stiller; bozuk belgede kendine dönen zincirde durur"""
    try:
        s, gorulen = p.style, set()
        while s is not None and s.style_id not in gorulen:
            gorulen.add(s.style_id)
            yield s
            s = s.base_style
    except (KeyError, ValueError, AttributeError):
        return


def _docx_paragraf_bicimi(p, d):
    """Girinti, paragraf ve satır aralığı, sekme yerleri: paragraf, stil zinciri, belge varsayılanı sırasıyla"""
    bicimler = [p.paragraph_format] + [s.paragraph_format for s in _stil_zinciri(p)]

    def deger(ad):
        for b in bicimler:
            with contextlib.suppress(ValueError, TypeError, KeyError):      # bozuk ölçü yalnızca kendisi atlanır
                v = getattr(b, ad)
                if v is not None:
                    return v

    def oku(e, ad, varsayilan):
        try:
            return float(e.get(qn(ad), varsayilan))
        except ValueError:
            return float(varsayilan)

    def punto(ad):
        v = deger(ad)
        return v.pt if v is not None else None
    ust, alt, satir = punto("space_before"), punto("space_after"), deger("line_spacing")
    if not isinstance(p._p.getparent(), CT_Tc):         # hücrede tablo stili geçerlidir; o da aralığı sıfırlar
        v = d.styles.element.find("/".join(qn(a) for a in ("w:docDefaults", "w:pPrDefault", "w:pPr", "w:spacing")))
        if v is not None:
            ust = oku(v, "w:before", 0) / 20 if ust is None else ust
            alt = oku(v, "w:after", 0) / 20 if alt is None else alt
            if satir is None and v.get(qn("w:lineRule"), "auto") == "auto":
                satir = oku(v, "w:line", 240) / 240
    kosul = next((b._element.pPr.find(qn("w:contextualSpacing")) for b in bicimler if b._element.pPr is not None
                  and b._element.pPr.find(qn("w:contextualSpacing")) is not None), None)
    if kosul is not None and kosul.get(qn("w:val")) not in ("0", "false", "off"):   # aynı stilde ardışık paragraflar bitişik
        def ayni(k):
            return k is not None and k.tag == qn("w:p") and Paragraph(k, p._parent).style.name == p.style.name
        ust = 0 if ayni(p._p.getprevious()) else ust
        alt = 0 if ayni(p._p.getnext()) else alt

    sol, sag, ilk = max(0, punto("left_indent") or 0), max(0, punto("right_indent") or 0), punto("first_line_indent") or 0
    if sol + sag + max(0, ilk) > 440:           # bozuk ölçü yazıyı sayfanın dışına atmasın
        sol = sag = ilk = 0
    ilk = max(ilk, -sol)
    sekmeler = {}
    for b in reversed(bicimler):
        for t in b.tab_stops:
            with contextlib.suppress(ValueError, TypeError, KeyError):
                if t.alignment == WD_TAB_ALIGNMENT.CLEAR:
                    sekmeler.pop(round(t.position.pt, 1), None)
                elif t.position > 0:
                    sekmeler[round(t.position.pt, 1)] = {WD_TAB_ALIGNMENT.RIGHT: 1, WD_TAB_ALIGNMENT.CENTER: 2,
                                                         WD_TAB_ALIGNMENT.DECIMAL: 4}.get(t.alignment, 0)
    if ilk < 0 and sol:
        sekmeler.setdefault(round(sol, 1), 0)           # asılı girintide numaradan sonraki sekme metnin başına gider
    if p._p.find(f".//{qn('w:r')}/{qn('w:tab')}") is not None:      # Word'ün kendi aralığı: Editör'ünki farklıdır, TabSet'ten sonra da yoktur
        e = d.settings.element.find(qn("w:defaultTabStop"))
        ara = max(18.0, oku(e, "w:val", 720) / 20 if e is not None else 36.0)
        son = max([sol + ilk, *sekmeler])
        sekmeler.update({round(ara * k, 1): 0 for k in range(1, int(510 / ara) + 1) if ara * k > son + 0.1})
    # UYAP Editör sekme yerini sol girintiden, Word kenar boşluğundan başlayarak sayar
    sekmeler = {round(y - sol, 1) + 0.0: h for y, h in sorted(sekmeler.items()) if y > sol + ilk}
    return dict(LeftIndent=sol, RightIndent=sag, FirstLineIndent=ilk,
                SpaceAbove=max(0, ust or 0), SpaceBelow=max(0, alt or 0),
                LineSpacing=min(3, max(0, satir - 1)) if isinstance(satir, float) else 0,
                TabSet=",".join(f"{y}:{h}:0" for y, h in sorted(sekmeler.items())))


def _docx_stil_degeri(p, ozellik):
    for s in _stil_zinciri(p):
        with contextlib.suppress(ValueError, TypeError, KeyError):
            v = getattr(s.font, ozellik)
            if v is not None:
                return v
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


def _docx_metin_kutulari(el):
    """Çizimin içindeki metin kutuları; aynı kutunun eski yazımı (Fallback) ikinci kez okunmaz"""
    if el.tag == _NS_MC + "AlternateContent":
        el = next((c for c in el if c.tag == _NS_MC + "Choice"), None)
        if el is None:
            return []
    return [k for k in el.iter(qn("w:txbxContent"))
            if not any(u.tag in (qn("w:txbxContent"), _NS_MC + "Fallback") for u in k.iterancestors() if u is not el
                       and el in u.iterancestors())]


def _docx_paragraf_isle(p, d, max_px, resimler, ist):
    hiza = _docx_hiza(p)
    stil_kalin = _docx_stil_degeri(p, "bold")
    stil_italik = _docx_stil_degeri(p, "italic")
    stil_punto = _docx_stil_degeri(p, "size")
    sonuc = []
    mevcut = []
    kutular = []            # metin kutusundaki yazılar paragrafın ardına gelir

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
            elif etiket in (qn("w:br"), qn("w:cr")):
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
                for kutu in _docx_metin_kutulari(el):
                    for cocuk in kutu:
                        if cocuk.tag == qn("w:p"):
                            kutular.extend(_docx_paragraf_isle(Paragraph(cocuk, d), d, max_px, resimler, ist))
                        elif cocuk.tag == qn("w:tbl"):
                            alt = UdfBelge()
                            _docx_tablo_duz_isle(Table(cocuk, d), d, alt, max_px, resimler, ist)
                            kutular.extend(alt.paragraflar)
        metni_bosalt()
    kapat()
    try:
        bicim = _docx_paragraf_bicimi(p, d)
    except Exception:           # bozuk ölçü yazının aktarılmasını engellemesin
        bicim = {}
    for n, (h, og) in enumerate(sonuc):         # elle bölünen satırlar ayrı paragraftır; aralık ve ilk satır bir kez uygulanır
        sonuc[n] = (Hiza(h, **{a: v for a, v in bicim.items() if not (
            n and a in ("SpaceAbove", "FirstLineIndent") or n < len(sonuc) - 1 and a == "SpaceBelow")}), og)
    sonuc += kutular
    return sonuc


def _docx_hucre_span(tc):
    gs = tc.xpath("./w:tcPr/w:gridSpan")
    try:
        return max(1, int(gs[0].get(qn("w:val")))) if gs else 1
    except (TypeError, ValueError):
        return 1


def _docx_satir_boslugu(tr):
    """Satırın başında ve sonunda hücresiz bırakılan sütun sayısı"""
    def say(ad):
        try:
            return min(63, max(0, int(tr.xpath(f"./w:trPr/{ad}/@w:val")[0])))
        except (IndexError, ValueError):
            return 0
    return say("w:gridBefore"), say("w:gridAfter")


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
        sum(_docx_hucre_span(tc) for tc in tr.xpath("./w:tc")) + sum(_docx_satir_boslugu(tr)) for tr in trler])
    if not sutun_say:
        return
    if len(izgara) != sutun_say or sum(izgara) <= 0:
        izgara = [510.0 / sutun_say] * sutun_say
    toplam = sum(izgara)
    if toplam > 510.0:
        izgara = [g * 510.0 / toplam for g in izgara]

    satirlar = []
    dikey = {}          # sütun → aşağı doğru birleştirilmiş hücre
    for tr in trler:
        sutun, sonda = _docx_satir_boslugu(tr)
        satir = [_bos_hucre(sutun)] if sutun else []
        for k in range(sutun):
            dikey.pop(k, None)
        for tc in tr.xpath("./w:tc"):
            span = _docx_hucre_span(tc)
            gen = sum(izgara[sutun:sutun + span]) or izgara[0]
            birlesme = tc.find(f"{qn('w:tcPr')}/{qn('w:vMerge')}")
            surer = birlesme is not None and birlesme.get(qn("w:val")) != "restart"
            ustteki = dikey.get(sutun) if surer else None
            yer = sutun
            sutun += span
            pars = []
            for cocuk in tc.iterchildren():
                if cocuk.tag == qn("w:p"):
                    pars.extend(_docx_paragraf_isle(Paragraph(cocuk, d), d, max(30, int(gen) - 12), resimler, ist))
                elif cocuk.tag == qn("w:tbl"):
                    alt = UdfBelge()
                    _docx_tablo_duz_isle(Table(cocuk, d), d, alt, max(30, int(gen) - 12), resimler, ist)
                    pars.extend(alt.paragraflar)
            if ustteki and ustteki["colspan"] == span:
                ustteki["rowspan"] += 1
                if any(og for _, og in pars):           # Word burada görünmeyen yazı tutabilir; kaybolmasın
                    ustteki["paragraflar"].extend(p for p in pars if p[1])
                continue
            hucre = {"paragraflar": pars, "colspan": span, "rowspan": 1}
            satir.append(hucre)
            for k in range(yer, sutun):         # geniş hücre altındaki bütün sütunların birleşmesini keser
                dikey.pop(k, None)
            if birlesme is not None:
                dikey[yer] = hucre
        if sonda:
            satir.append(_bos_hucre(sonda))
        satirlar.append(satir)
    belge.tablo_ekle(satirlar, izgara)


def _docx_disarida(d) -> list:
    """UDF'e aktarılmayan bölümlerden içinde yazı olanlar"""
    adlar = []
    for parca in d.part.package.iter_parts():
        m = re.search(r"/word/(header|footer|footnotes|endnotes)\d*\.xml$", str(parca.partname))
        if m and "".join(re.findall(r"<w:t(?:\s[^>]*)?>([^<]*)", parca.blob.decode("utf-8", "ignore"))).strip():
            adlar.append({"header": "üst bilgi", "footer": "alt bilgi"}.get(m[1], "dipnot"))
    return sorted(set(adlar), key=("üst bilgi", "alt bilgi", "dipnot").index)


def _yeni_adlari_cevir(kok):
    """Word'ün yeni yazımındaki start/end, okuyucunun bildiği left/right olur"""
    adlar = {"start": "left", "end": "right"}
    for e in kok.iter(qn("w:ind"), qn("w:jc"), qn("w:tab")):
        for yeni, eski in adlar.items():
            v = e.attrib.pop(qn("w:" + yeni), None)
            if v is not None and e.get(qn("w:" + eski)) is None:
                e.set(qn("w:" + eski), v)
        if e.get(qn("w:val")) in adlar:
            e.set(qn("w:val"), adlar[e.get(qn("w:val"))])


def docx_to_udf_cevir(kaynak_docx_yol, max_px=510):
    d = docx_ac(kaynak_docx_yol)
    for parca in (d.element, d.styles.element):
        _yeni_adlari_cevir(parca)
    with contextlib.suppress(KeyError, NotImplementedError):
        _yeni_adlari_cevir(d.part.numbering_part.element)
    numaralari_yaz(d, girinti=True)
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
    ist["disarida"] = _docx_disarida(d)
    return belge, ist, resimler
