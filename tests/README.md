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

`test_themes.py` checks the public keyboard-accessible Light/Dark button, temporary
QSettings persistence across a new process, readable color contrast, table/status
color restoration, selected-tab icons, unchanged photo pixels and routine/database
state, and all pages at the four window sizes with larger fonts.

`test_filtering.py` also verifies checkbox multi-selection (OR within a facet, AND
across facets), contextual counts, parent/child cascades, removable chips, option
search/Show more, keyboard focus, responsive sidebar/drawer transitions, and
unchanged database, selected rows, drag/drop and export scope.

`test_pdf_single_page.py` checks one-page A4 output for the ten-course example,
empty and dense seven-day grids, long titles/teacher names, larger page fallback,
complete extracted text, inline logo/title placement, balanced row spacing, footer credit, preview paper
labels and printing.
PDFs are rendered and read using the existing Qt PDF dependency; no real database
or extra PDF library is needed. Large print renders have a bounded pixel budget.

`test_offering_teacher_integrity.py` verifies the Java/AHW versus MNA regression:
no inferred/copied offerings, exact teacher and session ownership, atomic Draft
reassignment, Published locks, canonical legacy reads without database writes,
teacher account isolation, PDF/room/filter/grid agreement, conflict rejection,
explicit legacy sync, complete lab blocks, migration reruns and database guards.
All fixtures and deliberate legacy corruption use temporary SQLite files only.
Offering edits also cover live shrinking/growing of placed sessions, cascading
following classes, multiple Draft plans, whole-session weekly reductions,
course/semester changes, pending reports for infeasible placements, immediate
grid/shelf refresh and rollback of both metadata and layouts on write failure.

`test_multi_batch_scheduling.py` exercises three batches sharing three rooms and
teachers across different admission sessions. It checks room-backed generation,
actual-time conflicts, independent course ownership, alternative layouts of the
same batch, both swap destinations, atomic rejection, saved manual placements,
remaining-session generation, persistence, room exhaustion, and compact teacher
times. Other batches' saved Draft and Published routines reserve resources;
same-batch alternative plans do not reserve extra resources against the open plan.

`test_academic_sync.py` verifies committed structure/teacher/course/offering/room
and schedule changes across the existing pages, including creation/deletion,
form/filter/selection preservation, deleted choices, failed-save behavior,
role boundaries and refresh deferred until a native drag ends.
It also verifies external SQLite commits without UI signals, revision migration
reruns, unchanged records/backups, local-save coalescing, file replacement with
the same revision number, and external changes after logout.
Routine edits, moves and publication also refresh other pages without polling;
two open windows receive saves while retaining unsaved form inputs.

`test_live_sync.py` disables fallback polling to verify commit notifications,
GUI-thread delivery from workers, external processes, WAL writes before checkpoint,
department-scope changes, notification coalescing and watcher cleanup. Rollbacks,
uncommitted writes, read-only commits and changes to other databases do not refresh
views. Native file-event tests require the operating system to permit filesystem
watching; a restricted macOS sandbox may block those notifications.

`test_shelf_drag_drop.py` also covers the manual teacher/batch-only policy:
pending insertion into occupied cells, fully scheduled shelf swaps, complete
displaced labs, room-only overlap, roomless manual placement, last-slot fitting,
accurate target highlights, batch-capacity/teacher rejection without popups, and
commit-time revalidation when a target changes after preview.
Lunch-edge drops retain their starting teaching slot: a two-slot session at
slot 4 continues in slot 5 after lunch. The fragmented-day regression checks
placement/relocation, native highlights on both sides of lunch, second-half
teacher conflicts, unchanged surrounding classes, IDs and persistence.

`test_schedule_timing_sync.py` covers atomic global timing changes, whole adjacent
lab sessions, shelf/grid swaps after a clock change, removed slots and lunch
pauses, Published locks, new resource clashes, rollback on SQL failure,
verified mixed old/new timestamp repair with backup, unknown-clock rejection,
and idempotent reruns. Repairs preserve every session ID, offering, teacher,
room, day and slot. The Schedule Settings UI integration also checks matching
stored end times and grid headers immediately after saving.
Lunch-spanning sessions are also checked as one picker option and one atomic
move/swap/delete, including post-lunch resource conflicts, forced automatic
generation into slots 4–5, publication/reopening, and a visible PDF lunch column
without joining a half-session to the next lab session.
Lab allocation also covers shared classrooms without dedicated labs, free-room
fallback when a dedicated lab is occupied, full-block room conflicts, manual
classroom selection and offering growth, clear missing-room reasons, and filling
pending sessions after configuring a suitable classroom.

`test_department_scheduling.py` covers the joint multi-batch solver, a case that
cannot be solved by placing the most flexible batch first, offering/teacher
ownership, shared classrooms, lunch-spanning labs, external department bookings
by actual time, explicit and persisted current semesters, new versus existing
Drafts, Published locks, atomic infeasibility/write-failure rollback, backups,
migration reruns, opt-in current/history conflict scope, existing single-batch
scheduling after a joint run, current Published teacher exports, native worker
completion/refresh, Cancel without writes, and narrow dialogs with enlarged fonts.
