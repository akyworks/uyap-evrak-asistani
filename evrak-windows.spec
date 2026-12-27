# -*- mode: python ; coding: utf-8 -*-
# Windows .exe. Tek dosyadır, kurulum gerektirmez.
# Derleme (yalnızca Windows'ta):  python -m PyInstaller --noconfirm evrak-windows.spec
# Deneme sürümü:                  EVRAK_DENEME=1 ile; dosya adına 3.0 eklenir.
import os
import re

from PyInstaller.utils.hooks import copy_metadata
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
                                                 VarStruct, VSVersionInfo)

with open('evrak/__init__.py', encoding='utf-8') as _f:
    SURUM = re.search(r'^__version__\s*=\s*"([^"]+)"', _f.read(), re.M).group(1)
AD = 'UYAP Evrak Asistanı' + (' 3.0' if os.environ.get('EVRAK_DENEME') == '1' else '')
_s = tuple(int(x) for x in SURUM.split('.')) + (0,)

LISANSLAR = [d for p in ('pymupdf', 'pillow', 'python-docx', 'lxml', 'truststore', 'dxpdf', 'msdoc2docx', 'typing_extensions')
             for d in copy_metadata(p)]          # lisans metinleri paketle birlikte gider

a = Analysis(
    ['evrak/__main__.py'],
    pathex=['.'],
    datas=[('logo.png', '.'), ('LICENSE', '.'), ('logo.ico', '.'), ('tessdata', 'tessdata'),
           ('evrak/arayuz/simgeler', 'evrak/arayuz/simgeler')] + LISANSLAR,
    # QtNetwork dışlanmaz: "Birlikte aç" evrakı açık pencereye onunla aktarır
    excludes=['tkinter', 'numpy', 'pytest', 'pygments', 'jinja2', 'PySide6.QtQml', 'PySide6.QtQuick'],
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name=AD, console=False, upx=False, icon=['logo.ico'],
    version=VSVersionInfo(
        ffi=FixedFileInfo(filevers=_s, prodvers=_s),
        kids=[
            StringFileInfo([StringTable('041F04B0', [       # Türkçe, Unicode
                StringStruct('ProductName', 'UYAP Evrak Asistanı'),
                StringStruct('FileDescription', AD),
                StringStruct('CompanyName', 'AKY Works'),
                StringStruct('LegalCopyright', 'AKY Works'),
                StringStruct('ProductVersion', SURUM),
                StringStruct('FileVersion', SURUM),
                StringStruct('OriginalFilename', AD + '.exe'),
            ])]),
            VarFileInfo([VarStruct('Translation', [0x041F, 1200])]),
        ],
    ),
)
