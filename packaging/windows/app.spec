# Build on Windows x64: python -m PyInstaller --clean --noconfirm packaging/windows/app.spec
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata

ROOT = Path(SPECPATH).resolve().parents[1]
PREPARED = ROOT / '.packaging-build' / 'windows'
if sys.platform != 'win32':
    raise SystemExit('Windows binaries must be built on Windows, not cross-compiled.')

# Qt's standard PyInstaller hooks collect the dependencies and plugins of these modules.
hiddenimports = [
    'firstWindow', 'frozen_smoke', 'PySide6.QtCharts', 'PySide6.QtSvg',
    'PySide6.QtSvgWidgets', 'PySide6.QtPdf', 'PySide6.QtPdfWidgets',
    'PySide6.QtPrintSupport', 'sqlalchemy.dialects.sqlite', 'sqlite3', '_sqlite3',
    'PIL.JpegImagePlugin', 'PIL.PngImagePlugin',
] + collect_submodules('ortools.sat')
datas = [
    (str(ROOT / 'assets'), 'assets'),
    (str(ROOT / 'release_history.json'), '.'),
    (str(PREPARED / 'build-manifest.json'), '.'),
] + collect_data_files('reportlab', includes=['fonts/**/*'])
for package in ('ortools', 'sqlalchemy', 'reportlab', 'Pillow', 'PySide6'):
    datas += copy_metadata(package)
binaries = collect_dynamic_libs('ortools')

# Ship the Microsoft C++ runtime app-locally, rather than requiring Python or a setup step.
import os
runtime_dirs = [Path(sys.base_prefix), Path(sys.base_prefix) / 'DLLs',
                Path(os.environ['SystemRoot']) / 'System32']
for name in ('vcruntime140.dll', 'vcruntime140_1.dll', 'msvcp140.dll',
             'msvcp140_1.dll', 'msvcp140_2.dll', 'concrt140.dll'):
    for directory in runtime_dirs:
        candidate = directory / name
        if candidate.is_file():
            binaries.append((str(candidate), '.'))
            break

a = Analysis(
    [str(ROOT / 'packaging/windows/launcher.py')],
    pathex=[str(ROOT), str(ROOT / 'packaging/windows')],
    binaries=binaries, datas=datas, hiddenimports=hiddenimports,
    hookspath=[], hooksconfig={}, runtime_hooks=[],
    excludes=['tkinter', 'PyQt5', 'PyQt6', 'PySide2', 'pytest', 'tests'],
    noarchive=False, optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name='SSTU-Prohor',
    console=False, debug=False, bootloader_ignore_signals=False,
    strip=False, upx=False, disable_windowed_traceback=False,
    icon=str(PREPARED / 'SSTU-Prohor.ico'),
    version=str(PREPARED / 'version-info.txt'),
    manifest=str(ROOT / 'packaging/windows/app.manifest'),
    contents_directory='_internal',
)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='SSTU-Prohor')
