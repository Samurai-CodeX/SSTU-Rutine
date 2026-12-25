# Windows portable release

This packaging path adds no changes to application source, UI, business logic,
authentication or SQLite architecture. The packaging launcher executes the actual
`firstWindow.py` entry point on ordinary startup. `APP_VERSION` is read from
`app_metadata.py`; do not maintain a second version number here.

Use Python 3.14 x64 on Windows and run from the repository root:

```powershell
python -m pip install -r packaging/windows/requirements.txt
python packaging/windows/build.py prepare
python -m PyInstaller --clean --noconfirm --distpath dist --workpath .packaging-build/pyinstaller packaging/windows/app.spec
python packaging/windows/build.py archive
python packaging/windows/verify.py windows-release/SSTU-Prohor-v0.1-Windows-x64.zip --output windows-release/verification
```

The existing SVG logo is converted into a multi-resolution ICO for Windows.
The existing version is embedded in the PE version resources. The build uses
PyInstaller's Qt hooks, explicitly includes Charts, SVG, PDF and print support,
collects OR-Tools native DLLs, includes ReportLab fonts and assets, and retains
SQLite/SQLAlchemy and Pillow image support. All application assets are bundled.
The Microsoft C++ runtime DLLs are collected app-locally where available.

The output is a GUI executable named `SSTU-Prohor.exe`, with its dependencies in
`_internal`. Extract the complete ZIP before launching; do not move only the EXE.
A separate Python installation is not needed. The distribution is unsigned.

The app already stores its database in `%USERPROFILE%\.sstu_routine\routine.db`.
The build includes only explicit assets/metadata and rejects databases, session
tokens and development preferences in the final portable folder.

## Automated verification and draft release

Pushing `feature/windows-release` runs `.github/workflows/windows-build.yml`:

1. Run the unchanged authentication/backup suite on Linux because its token-mode
   assertion requires POSIX `0600` mode bits, which Windows does not expose.
   Build on `windows-2022` with Python 3.14 x64 and run the isolated scheduling,
   GUI and navigation regressions natively on Windows. Both jobs gate the release.
2. Check the EXE's x64 architecture, GUI subsystem, embedded icon/version and Qt plugins.
3. Extract the final ZIP to a new path containing spaces. Run the frozen dependency
   probes and real MainWindow with Qt's native `windows` platform plugin, temporary
   user storage and no Python on the application's PATH. Save a screenshot/report.
4. Launch the ordinary EXE, confirm its visible window, then close it normally.
5. Repeat portable/native verification on `windows-2025` using the same ZIP.
6. Upload artifacts and prepare a **draft**, never a published release, tagged
   `v[APP_VERSION]-windows-x64`, targeting the feature-branch commit. An existing
   published release is never overwritten. Release permission is limited to this job.

The Windows 10 (1809+) and Windows 11 x64 targets follow the existing Qt 6.11 and
Python 3.14 runtime requirements. GitHub-hosted runners are Windows Server 2022/2025;
these smoke results do not claim direct testing on Windows 10/11 desktop machines.
Review the reports and perform a desktop acceptance test before publication.

On the repository's **Releases** page, open the draft, review its assets and notes,
then choose **Publish release** when ready. No merge into `main` is needed.
