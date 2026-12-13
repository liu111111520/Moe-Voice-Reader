from pathlib import Path
import os
root = Path(SPECPATH)
a = Analysis([str(root / 'desktop_main.py')], pathex=[str(root)],
    binaries=[], datas=[], hiddenimports=[], hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['PySide6.QtWebEngineCore','PySide6.QtWebEngineWidgets','PySide6.QtWebEngineQuick',
              'PySide6.QtQml','PySide6.QtQuick','PySide6.QtQuickWidgets','PySide6.QtPdf',
              'PySide6.QtPdfWidgets','PySide6.Qt3DCore','PySide6.Qt3DRender','PySide6.QtDesigner',
              'PySide6.QtTest','tkinter','unittest','pytest'], noarchive=False)
# Windows 11 Qt uses the OS ICU. A developer PATH can expose an unrelated
# unversioned ICU from another application, which must never enter this bundle.
runtime_names = {'vcruntime140.dll','vcruntime140_1.dll'}
unused_plugin_names = {'qt6virtualkeyboard.dll','qtvirtualkeyboardplugin.dll','qt6pdf.dll','qpdf.dll','qopensslbackend.dll'}
a.binaries = [item for item in a.binaries if not (
    Path(item[0]).name.lower() in runtime_names | unused_plugin_names | {'icuuc.dll','icuin.dll','ucrtbase.dll'}
    or Path(item[0]).name.lower().startswith(('icudt','api-ms-','ext-ms-')))]
import PySide6
qt_directory = Path(PySide6.__file__).parent
for name in sorted(runtime_names):
    a.binaries.append((name,str(qt_directory/name),'BINARY'))
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='FishVoiceReader',
    debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=False,
    icon=str(root / 'assets' / 'reader.ico'))
if os.environ.get('FISH_BUILD_DEBUG') == '1':
    diagnostic = EXE(pyz, a.scripts, [], exclude_binaries=True, name='FishVoiceReaderDebug',
        debug=False, strip=False, upx=False, console=True)
else:
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='FishVoiceReader')
