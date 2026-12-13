from pathlib import Path
import os
import re
import sys

root = Path(SPECPATH)
init_text = (root / 'reader_app' / '__init__.py').read_text(encoding='utf-8')
version_match = re.search(r'^VERSION\s*=\s*"([^"]+)"', init_text, re.M)
app_version = version_match.group(1) if version_match else '2.0.0'

EXCLUDES = [
    'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebEngineQuick',
    'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuickWidgets', 'PySide6.QtPdf',
    'PySide6.QtPdfWidgets', 'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.QtDesigner',
    'PySide6.QtTest', 'tkinter', 'unittest', 'pytest',
]

datas = []
png_icon = root / 'assets' / 'reader.png'
if png_icon.is_file():
    datas.append((str(png_icon), 'assets'))

a = Analysis(
    [str(root / 'desktop_main.py')],
    pathex=[str(root)],
    binaries=[],
    datas=datas,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
)

if sys.platform == 'win32':
    # Windows 11 Qt uses the OS ICU. A developer PATH can expose an unrelated
    # unversioned ICU from another application, which must never enter this bundle.
    runtime_names = {'vcruntime140.dll', 'vcruntime140_1.dll'}
    unused_plugin_names = {
        'qt6virtualkeyboard.dll', 'qtvirtualkeyboardplugin.dll',
        'qt6pdf.dll', 'qpdf.dll', 'qopensslbackend.dll',
    }
    a.binaries = [item for item in a.binaries if not (
        Path(item[0]).name.lower() in runtime_names | unused_plugin_names | {'icuuc.dll', 'icuin.dll', 'ucrtbase.dll'}
        or Path(item[0]).name.lower().startswith(('icudt', 'api-ms-', 'ext-ms-'))
    )]
    import PySide6
    qt_directory = Path(PySide6.__file__).parent
    for name in sorted(runtime_names):
        a.binaries.append((name, str(qt_directory / name), 'BINARY'))
    pyz = PYZ(a.pure)
    exe = EXE(
        pyz, a.scripts, [], exclude_binaries=True, name='FishVoiceReader',
        debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=False,
        icon=str(root / 'assets' / 'reader.ico'),
    )
    if os.environ.get('FISH_BUILD_DEBUG') == '1':
        diagnostic = EXE(
            pyz, a.scripts, [], exclude_binaries=True, name='FishVoiceReaderDebug',
            debug=False, strip=False, upx=False, console=True,
        )
    else:
        coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='FishVoiceReader')

elif sys.platform == 'darwin':
    icns_icon = root / 'assets' / 'reader.icns'
    pyz = PYZ(a.pure)
    exe = EXE(
        pyz, a.scripts, [], exclude_binaries=True, name='MoeVoiceReader',
        debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=False,
    )
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='MoeVoiceReader')
    app = BUNDLE(
        coll,
        name='MoeVoiceReader.app',
        icon=str(icns_icon) if icns_icon.is_file() else None,
        bundle_identifier='io.github.liu111111520.moevoicereader',
        info_plist={
            'CFBundleName': 'Moe Voice Reader',
            'CFBundleDisplayName': '萌音朗读',
            'CFBundleShortVersionString': app_version,
            'CFBundleVersion': app_version,
            'NSHighResolutionCapable': True,
        },
    )

else:
    pyz = PYZ(a.pure)
    exe = EXE(
        pyz, a.scripts, [], exclude_binaries=True, name='MoeVoiceReader',
        debug=False, bootloader_ignore_signals=False, strip=False, upx=False, console=False,
    )
    coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='MoeVoiceReader')
