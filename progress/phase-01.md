# Phase 1: Foundation & Application Shell — Verification Status

## Verified Phase 1 Checklist

- [x] **Project Structure & Module Separation**:
  - `config.py`: Centralized `APP_NAME = "SSTU ROUTINE"` and `DATA_FOLDER_ID = "sstu_routine"`.
  - `styles.py`: Shared QSS style definitions.
  - Page Modules: `overview_page.py`, `academic_data_page.py`, `generate_page.py`, `routines_page.py`.
  - Main Application: `firstWindow.py` with `MainWindow(QWidget)` OOP layout and entry point.
- [x] **Page Navigation & Selection**:
  - Implemented `QStackedWidget` controlled via `QButtonGroup`.
  - Exclusive sidebar button highlight styling (`QPushButton:checked`).
- [x] **Disabled Upcoming Feature Controls**:
  - "Generate — Upcoming" button disabled (`setEnabled(False)`).
- [x] **Stable Writable Per-User Storage Path**:
  - Resolved `Path.home() / .sstu_routine` using `DATA_FOLDER_ID`.
  - Verified path stability when `APP_NAME` is changed.
  - Verified temporary file write, read, and deletion in storage folder without modifying existing user files.
- [x] **Core Technical Dependency Probes**:
  - `ortools` (`v9.15.6755`): Minimal CP-SAT model creation, variable declaration, constraint solving (`OPTIMAL`), and value extraction verified.
  - `sqlalchemy` (`v2.0.54`): In-memory SQLite database connection and SQL execution (`SELECT 42`) verified.
  - `reportlab` (`v5.0.1`): In-memory PDF canvas document generation (`io.BytesIO`) verified.
  - Storage Writability Probe: Temporary file (`.write_test_probe.tmp`) write, content readback match, and clean deletion verified.
- [x] **macOS Application Packaging & Rebuild**:
  - Installed `ortools`, `sqlalchemy`, and `reportlab` in `.venv`.
  - Rebuilt macOS `.app` bundle at `dist/SSTU ROUTINE.app` incorporating all core technical dependencies.
  - Verified packaged app launch and execution of all 4 technical probes inside the `.app` bundle.

---

## Pending Items

- [ ] **Windows Executable Verification**: Pending (requires Windows environment test).

---

## Technical Dependency Versions Installed

| Package | Installed Version | Status |
| :--- | :--- | :--- |
| `PySide6` | `6.11.2` | Verified |
| `ortools` | `9.15.6755` | Verified |
| `sqlalchemy` | `2.0.54` | Verified |
| `reportlab` | `5.0.1` | Verified |
| `pyinstaller` | `6.22.3` | Verified |

---

## How to Launch the Application (macOS)

### Option A: Development Environment
```bash
.venv/bin/python firstWindow.py
```

### Option B: Packaged macOS Application
```bash
open "dist/SSTU ROUTINE.app"
```

---

## Platform Notes & Limitations

- **macOS**: Fully tested and verified on macOS ARM64 (Local `.venv` and packaged `.app` bundle).
- **Windows**: Windows build (`.exe`) verification is pending.
