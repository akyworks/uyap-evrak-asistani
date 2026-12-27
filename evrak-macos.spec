# -*- mode: python ; coding: utf-8 -*-
# macOS .app paketi.
# Derleme:         python -m PyInstaller --noconfirm evrak-macos.spec
#                  Homebrew Python'u yalnızca derlenen macOS'ta çalışır; uv ya da python.org Python'u kullanılır.
# Deneme sürümü:   EVRAK_DENEME=1 ile; adı ve kimliği ayrıdır, kurulu sürümün yanında durur.
import os
import re
import subprocess

from PyInstaller.utils.hooks import copy_metadata

with open('evrak/__init__.py', encoding='utf-8') as _f:
    SURUM = re.search(r'^__version__\s*=\s*"([^"]+)"', _f.read(), re.M).group(1)
DENEME = os.environ.get('EVRAK_DENEME') == '1'
AD = 'UYAP Evrak Asistanı' + (' 3.0' if DENEME else '')
KIMLIK = 'com.tolunayakay.uyapevrakasistani' + ('.deneme' if DENEME else '')
DAVA = 'com.akyworks.dava'
EN_ESKI_MACOS = '14.4'      # Qt 6.12'nin istediği sürüm

LISANSLAR = [d for p in ('pymupdf', 'pillow', 'python-docx', 'lxml', 'truststore', 'dxpdf', 'msdoc2docx', 'typing_extensions')
             for d in copy_metadata(p)]          # lisans metinleri paketle birlikte gider

a = Analysis(
    ['evrak/__main__.py'],
    pathex=['.'],
    datas=[('logo.png', '.'), ('LICENSE', '.'), ('tessdata', 'tessdata'), ('evrak/arayuz/simgeler', 'evrak/arayuz/simgeler')] + LISANSLAR,
    hiddenimports=[],
    excludes=['tkinter', 'numpy', 'pytest', 'pygments', 'jinja2', 'PySide6.QtNetwork', 'PySide6.QtQml', 'PySide6.QtQuick'],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=AD, console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name=AD, upx=False)


def tur(ad, turler, rutbe='Alternate'):
    # Alternate: “Birlikte Aç”ta görünür, kullanıcının varsayılan programını değiştirmez
    return {'CFBundleTypeName': ad, 'CFBundleTypeRole': 'Editor', 'LSHandlerRank': rutbe, **turler}


app = BUNDLE(
    coll,
    name=AD + '.app',
    icon='logo.icns',
    bundle_identifier=KIMLIK,
    version=SURUM,
    info_plist={
        'CFBundleDisplayName': AD,
        'CFBundleShortVersionString': SURUM,
        'CFBundleVersion': SURUM,
        'CFBundleDevelopmentRegion': 'tr',
        'CFBundleLocalizations': ['tr'],
        'LSMinimumSystemVersion': EN_ESKI_MACOS,
        'NSHighResolutionCapable': True,
        'NSHumanReadableCopyright': 'AKY Works',
        'UTExportedTypeDeclarations': [{
            'UTTypeIdentifier': DAVA,
            'UTTypeDescription': 'Dava dosyası',
            'UTTypeConformsTo': ['public.data'],
            'UTTypeTagSpecification': {'public.filename-extension': ['dava']},
        }],
        'CFBundleDocumentTypes': [
            tur('Dava dosyası', {'LSItemContentTypes': [DAVA]}, 'Owner'),
            tur('PDF belgesi', {'LSItemContentTypes': ['com.adobe.pdf']}),
            tur('Görsel', {'LSItemContentTypes': ['public.tiff', 'public.jpeg', 'public.png', 'com.microsoft.bmp',
                                                 'org.webmproject.webp']}),
            tur('Word belgesi', {'LSItemContentTypes': ['org.openxmlformats.wordprocessingml.document',
                                                       'com.microsoft.word.doc']}),
            tur('UYAP belgesi', {'CFBundleTypeExtensions': ['udf']}),
        ],
    },
)


# Paketteki bir dosya daha yeni macOS için derlendiyse uygulama eski sürümde açılmayabilir; derleme durdurulur.
# PySide6 6.12.1'in bağlayıcıları hazır pakette 26.0 etiketiyle gelir; yeni libc++ işlevi kullanmıyorlar, eski macOS'ta denenmedi.
PYSIDE = re.compile(r'lib(pyside6|shiboken6)\..*\.dylib|Qt\w+\.abi3\.so|Shiboken\.abi3\.so')


def surum(s):
    return tuple(int(x) for x in s.split('.'))


yeni = []
for klasor, _, dosyalar in os.walk(os.path.join(DISTPATH, AD + '.app', 'Contents')):
    for ad in dosyalar:
        yol = os.path.join(klasor, ad)
        if PYSIDE.fullmatch(ad):
            continue
        with open(yol, 'rb') as _f:
            if _f.read(4) not in (b'\xcf\xfa\xed\xfe', b'\xca\xfe\xba\xbe'):
                continue
        cikti = subprocess.run(['vtool', '-show-build', yol], capture_output=True, text=True, check=True).stdout
        istenen = re.findall(r'(?:minos|MIN_MACOSX\s+cmdsize \d+\s+version) (\d+\.\d+)', cikti)
        if not istenen or max(map(surum, istenen)) > surum(EN_ESKI_MACOS):
            yeni.append(f'{ad} {istenen}')
if yeni:
    raise SystemExit(f'macOS {EN_ESKI_MACOS} ile çalışmayan {len(yeni)} dosya var: ' + ', '.join(yeni[:5]))
