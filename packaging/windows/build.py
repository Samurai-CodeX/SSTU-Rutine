"""Prepare immutable build inputs and archive the portable Windows distribution."""
import argparse
import ast
import hashlib
from importlib.metadata import distributions
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
PREPARED = ROOT / '.packaging-build/windows'
RELEASE = ROOT / 'windows-release'


def version():
    tree = ast.parse((ROOT / 'app_metadata.py').read_text(encoding='utf-8'))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'APP_VERSION' for t in node.targets):
            value = ast.literal_eval(node.value)
            if isinstance(value, str) and re.fullmatch(r'\d+(?:\.\d+){0,3}', value):
                return value
    raise ValueError('APP_VERSION must be an explicit numeric version in app_metadata.py.')


def prepare():
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64'):
        raise RuntimeError('Build with 64-bit Python on Windows.')
    PREPARED.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    from PySide6.QtSvg import QSvgRenderer
    from PIL import Image
    app = QGuiApplication.instance() or QGuiApplication([])
    image = QImage(256, 256, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    renderer = QSvgRenderer(str(ROOT / 'assets/SSTU_Prohor_light_mode.svg'))
    if not renderer.isValid():
        raise RuntimeError('The existing application logo could not be loaded.')
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    png = PREPARED / 'icon.png'
    if not image.save(str(png)):
        raise RuntimeError('Could not render the application icon.')
    with Image.open(png) as icon:
        icon.save(PREPARED / 'SSTU-Prohor.ico', format='ICO', sizes=[(n,n) for n in (16,24,32,48,64,128,256)])
    app.quit()
    app_version = version()
    numbers = tuple(int(n) for n in app_version.split('.'))
    numbers += (0,) * (4 - len(numbers))
    strings = {'CompanyName':'CodeNoir', 'FileDescription':'SSTU Prohor',
               'FileVersion':app_version, 'InternalName':'SSTU-Prohor',
               'OriginalFilename':'SSTU-Prohor.exe', 'ProductName':'SSTU Prohor',
               'ProductVersion':app_version}
    entries = ',\n'.join(f'StringStruct({key!r}, {value!r})' for key,value in strings.items())
    resource = f'''VSVersionInfo(ffi=FixedFileInfo(filevers={numbers!r}, prodvers={numbers!r},
mask=0x3f, flags=0, OS=0x40004, fileType=0x1, subtype=0, date=(0,0)),
kids=[StringFileInfo([StringTable('040904B0', [{entries}])]),
VarFileInfo([VarStruct('Translation', [1033,1200])])])'''
    (PREPARED / 'version-info.txt').write_text(resource, encoding='utf-8')
    manifest = {'version':app_version, 'entrypoint':'firstWindow.py', 'python':sys.version,
                'architecture':platform.machine(), 'platform':platform.platform(),
                'commit':subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip(),
                'source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(ROOT.glob('*.py'))},
                'dependencies':dict(sorted((d.metadata['Name'],d.version) for d in distributions()))}
    (PREPARED / 'build-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps({'version':app_version,'commit':manifest['commit']}))


def archive():
    app_version = version()
    bundle = ROOT / 'dist/SSTU-Prohor'
    if not (bundle / 'SSTU-Prohor.exe').is_file():
        raise RuntimeError('Build the Windows executable first.')
    forbidden = [p for p in bundle.rglob('*') if p.is_file() and
                 (p.suffix.lower() in ('.db','.sqlite','.sqlite3','.token') or
                  p.name in ('appearance.ini', '.env', 'session.token'))]
    if forbidden:
        raise RuntimeError(f'Private data must not be shipped: {forbidden}')
    RELEASE.mkdir(exist_ok=True)
    instructions = f'''SSTU Prohor v{app_version} - Windows x64 portable\n\n
1. Extract the entire ZIP to a folder. Do not run the EXE inside the ZIP.
2. Open SSTU-Prohor and double-click SSTU-Prohor.exe.
3. Keep the _internal directory beside the EXE. Python is included.

Targets: Windows 10 (1809+) and Windows 11, 64-bit Intel/AMD.
The existing app creates its database at %USERPROFILE%\\.sstu_routine\\routine.db.
No accounts, development database, session tokens or preferences are included.
Existing user data is reused by the unchanged app; back it up before trying a release.
This portable release is not code-signed. Check the publisher and SHA-256 checksum.
The app's UI, business logic and database architecture have not been modified.
'''
    (bundle / 'README-Windows.txt').write_text(instructions,encoding='utf-8')
    name = f'SSTU-Prohor-v{app_version}-Windows-x64'
    path = Path(shutil.make_archive(str(RELEASE / name),'zip',root_dir=bundle.parent,base_dir=bundle.name))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (RELEASE / f'{name}.zip.sha256').write_text(f'{digest}  {path.name}\n',encoding='utf-8')
    shutil.copy2(PREPARED / 'build-manifest.json',RELEASE / 'build-manifest.json')
    notes = f'''SSTU Prohor v{app_version} — Windows x64 portable

Download `{path.name}`, extract the complete archive, then run `SSTU-Prohor.exe`.
Keep `_internal` beside the executable. A separate Python installation is not required.

- Targets Windows 10 (1809+) and Windows 11 x64.
- Native launch and dependency probes must pass on GitHub-hosted Windows Server 2022 and 2025 before this draft is created. These are not direct Windows 10/11 desktop tests.
- Existing UI, business logic and database architecture are unchanged.
- Data remains in `%USERPROFILE%\\.sstu_routine`. No development database is included.
- Includes build provenance, SHA-256 checksum, and smoke-test reports/screenshots.
- Unsigned portable executable; no installer or automatic update is added.

Built from feature/windows-release. Review the attached verification reports before publishing.
'''
    (RELEASE / 'release-notes.md').write_text(notes,encoding='utf-8')
    print(path)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('command',choices=('prepare','archive','version'))
    command = parser.parse_args().command
    if command == 'version':
        print(version())
    elif command == 'prepare':
        prepare()
    else:
        archive()
