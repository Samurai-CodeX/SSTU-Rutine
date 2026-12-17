Run the regression suite from the project root:

```sh
QT_QPA_PLATFORM=offscreen .venv/bin/python -B -c 'import tests.isolated_db; import unittest; result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover("tests")); raise SystemExit(not result.wasSuccessful())'
```

Importing `tests.isolated_db` first redirects the database, session tokens, and
storage probe to temporary directories before UI modules are imported. The real
database is never used by these checks.

For a virtual desktop large enough to check all four requested window sizes at
2× display scaling, use the same command with:

```sh
QT_QPA_PLATFORM=offscreen:configfile=tests/qt-screen.json QT_SCALE_FACTOR=2 .venv/bin/python -B -c 'import tests.isolated_db; import unittest; result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover("tests")); raise SystemExit(not result.wasSuccessful())'
```

The responsive suite checks 800×600, 1024×768, 1280×720 and 1440×900, 150% fonts,
sidebar toggling, long text, dialog bounds, PDF fit mode, and preservation of
inputs, selections, scroll position and drag state. Native OS window decorations,
printer dialogs and physical drag gestures still benefit from a manual check.

`test_profile_photos.py` also checks account migrations and reruns, authenticated
photo ownership, normal queries excluding BLOBs, JPEG orientation, PNG metadata
removal, byte/dimension limits, crop controls, upload/change/remove, cancellation,
remembered sessions, corrupt-photo fallback, and backup/restore with stored images.
These checks use generated Qt images and temporary databases only.

`test_expandable_design.py` exercises the department/batch/semester hierarchy,
descendant search, expansion and detailed-table state, contextual inline editors,
duplicate validation, and directory Add/Edit/Cancel/Delete workflows. It checks
teacher, course, room and offering forms against the existing services, including
empty directories, filtered selections and unsaved input during window resizing.
