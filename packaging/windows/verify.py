"""Test the final ZIP, including ordinary startup, without Python on the app's PATH."""
import argparse
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import time
import zipfile


def verify(archive, output):
    output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='SSTU Prohor portable test ') as temporary:
        root = Path(temporary)
        with zipfile.ZipFile(archive) as zipped:
            for item in zipped.infolist():
                assert not item.is_dir() or not item.filename.startswith('/')
                assert '..' not in Path(item.filename).parts
                assert Path(item.filename).suffix.lower() not in ('.db','.sqlite','.sqlite3','.token')
            zipped.extractall(root)
        bundle = root / 'SSTU-Prohor'
        executable = bundle / 'SSTU-Prohor.exe'
        assert executable.is_file()
        import pefile
        pe = pefile.PE(str(executable))
        assert pe.FILE_HEADER.Machine == 0x8664, 'Expected Windows x64.'
        assert pe.OPTIONAL_HEADER.Subsystem == 2, 'Expected a GUI executable without a console.'
        assert pe.DIRECTORY_ENTRY_RESOURCE, 'Expected embedded icon and version information.'
        assert any(entry.id == 14 for entry in pe.DIRECTORY_ENTRY_RESOURCE.entries), 'Missing application icon.'
        manifest = json.loads((bundle / '_internal/build-manifest.json').read_text(encoding='utf-8'))
        versions = {}
        for group in pe.FileInfo:
            for entry in group:
                for table in getattr(entry,'StringTable',[]):
                    versions.update({key.decode():value.decode() for key,value in table.entries.items()})
        assert versions['ProductVersion'] == manifest['version']
        pe.close()
        assert list(bundle.rglob('qwindows.dll')), 'Missing native Qt platform plugin.'
        assert list(bundle.rglob('qsvg.dll')), 'Missing Qt SVG image plugin.'
        profile = root / 'Clean User Profile'
        profile.mkdir()
        env = os.environ.copy()
        env.update(USERPROFILE=str(profile), HOME=str(profile),
                   HOMEDRIVE=profile.drive, HOMEPATH=str(profile)[len(profile.drive):],
                   SSTU_SMOKE_HOME=str(profile),
                   PATH=str(Path(os.environ['SystemRoot']) / 'System32'))
        for key in ('PYTHONHOME','PYTHONPATH','QT_PLUGIN_PATH','QT_QPA_PLATFORM_PLUGIN_PATH','QT_QPA_PLATFORM'):
            env.pop(key,None)
        report = output / 'frozen-smoke.json'
        result = subprocess.run([str(executable),'--packaging-smoke-test',str(report.resolve())],
                                cwd=root,env=env,capture_output=True,timeout=120)
        if not report.is_file():
            raise RuntimeError(f'Frozen smoke produced no report; exit={result.returncode}; stderr={result.stderr!r}')
        details = json.loads(report.read_text(encoding='utf-8'))
        assert result.returncode == 0 and details['success'], details
        # Check ordinary startup too, so the smoke-specific entry path cannot mask a startup failure.
        process = subprocess.Popen([str(executable)],cwd=root,env=env,
                                   stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        user32 = ctypes.WinDLL('user32',use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL,wintypes.HWND,wintypes.LPARAM)
        user32.PostMessageW.argtypes = (wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM)
        user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND,ctypes.POINTER(wintypes.DWORD))
        user32.IsWindowVisible.argtypes = (wintypes.HWND,)
        user32.GetWindowTextW.argtypes = (wintypes.HWND,wintypes.LPWSTR,ctypes.c_int)
        user32.EnumWindows.argtypes = (callback_type,wintypes.LPARAM)
        found = []

        @callback_type
        def inspect_window(handle, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(handle,ctypes.byref(pid))
            if pid.value == process.pid and user32.IsWindowVisible(handle):
                title = ctypes.create_unicode_buffer(1024)
                user32.GetWindowTextW(handle,title,len(title))
                if title.value == 'SSTU Prohor':
                    found.append(handle)
            return True

        try:
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline and process.poll() is None and not found:
                user32.EnumWindows(inspect_window,0)
                time.sleep(.2)
            assert found, f'Normal startup did not show the application window; exit={process.poll()}'
            time.sleep(2)
            assert process.poll() is None, 'The app exited immediately after opening.'
            assert user32.PostMessageW(found[0],0x0010,0,0), 'Could not close the app normally.'
            assert process.wait(timeout=20) == 0
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        record = {'success':True,'normal_startup':True,'visible_window':'SSTU Prohor',
                  'console':False,'architecture':'x64','version':manifest['version'],
                  'platform':platform.platform(),'app_path_contains_spaces':True,
                  'python_on_app_path':False,'source_commit':manifest['commit']}
        (output / 'native-launch.json').write_text(json.dumps(record,indent=2),encoding='utf-8')
        print(json.dumps(record,indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('archive',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    verify(args.archive.resolve(),args.output.resolve())
