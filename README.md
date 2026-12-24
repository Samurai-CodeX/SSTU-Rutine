# SSTU Prohor

Academic Data uses expandable department and batch rows, with semester editors
inside their batch. Search reveals matching records and their parent context;
the Detailed table view retains the full academic data table. Teachers, Courses,
Offerings and Rooms share searchable directories and Add/Edit dialogs. The shell,
dashboard, generator, saved routines, settings and Teacher Portal use the same
spacing, colors, outline icons and responsive Qt controls.

In **Teacher Portal → Profile Photo**, upload a JPEG or PNG, reposition the square
crop, adjust zoom, and save. Changes appear immediately in the profile, dashboard,
and sidebar. Remove restores the initials avatar; cancelling preserves the photo.

Images may be up to 5 MB, 8192 pixels per side, and 16 million pixels total.
The app applies image orientation and stores a fresh 512×512 PNG directly in the
SQLite `teacher_accounts.profile_image` BLOB. Original files are not required
after saving. Existing accounts migrate automatically, and database backups
include the photos.

See [verification instructions](tests/README.md) for tests using temporary databases.

Use the sidebar’s sun/moon button to switch between the original navy Dark mode
and a complementary Light mode based on the university logo’s green (`#016837`).
The button remains available with the sidebar collapsed and before signing in.
New installations start in Light mode by default.
Appearance is saved locally in `~/.sstu_routine/appearance.ini` for the next launch;
switching does not reload pages, change routine data, or recolor exported PDFs/photos.

Browse pages use catalog-style checkbox filters: a left sidebar in wide windows,
and a compact Filters drawer in smaller views, the dashboard, timetable and
offering shelf. Choose multiple values within a section, combine sections, search
long option lists, remove selected-filter chips, or use Clear All. Option counts
update immediately; filtering changes the view only, never scheduling/PDF scope.

PDF export measures the entire timetable and course/teacher legend before drawing
one vector page. Standard routines fit A4 landscape by adjusting surplus spacing.
Dense timetables use A3/A2 or a larger landscape sheet instead of reducing the
original fonts or dropping content. Preview and print use the actual paper size.
The logo sits beside the routine name; recovered space improves grid/legend row
spacing. The footer shows “Design and Developed by CodeNoir” to the left of Page 1.

Routine generation uses only the Course Offerings explicitly saved for the exact
Batch/Semester, including each offering's teacher and session requirements. It
never copies another batch's teachers or creates round-robin assignments. Grid,
dashboard, teacher/room views and PDF exports resolve teachers through offerings.
Lab offerings suggest two consecutive slots by default, but an explicit choice
of one to four slots is retained by saving, migrations, scheduling and export.
Editing a Draft offering adjusts its existing session blocks to the saved length
and pushes following classes later when necessary. If the new requirements cannot
fit safely, that offering's affected placements become pending and the save
message explains why. Other courses are preserved; manual unscheduling is not
required. Moving an offering to another semester clears its old-semester
placements, and reducing weekly requirements removes complete excess sessions.
Changing an offering's teacher updates valid Draft placements atomically, with
conflicting placements reported as pending; Published routines must first return
to Draft.
Legacy mismatches are shown using the offering teacher and flagged in the builder.
Use **Sync teachers** in Draft to persist the correction without moving classes;
conflicting assignments are blocked rather than silently moved or overwritten.

Weekly conflict checks compare actual times and teacher/room IDs across other
batches, even when their admission sessions differ. Other plans of the current
batch are alternative layouts; the open plan enforces its own one-class-per-slot
rule. Generation uses available matching rooms, leaves infeasible sessions
pending, and prefers fewer idle periods for the batch and its teachers. Filling
remaining sessions preserves existing placements and weekly requirements.

Grid swaps between different session lengths shift following classes later on
the same day when needed. Complete labs stay together across consecutive teaching
slots; lunch may separate their parts, with no class scheduled during lunch. All shifted
teachers and rooms are revalidated against other batches before one transaction
saves the layout. A conflict or insufficient time before day end leaves every
original class unchanged.

Manual drops from the right Course Offerings shelf follow a teacher/batch-only
conflict policy. Occupied cells accept insertion or relocation/swap with following
classes reflowed on the same day; room-only overlap does not reject this manual
action. A free suitable room is preferred, otherwise the existing room or an
unassigned room is retained. Saved session lengths stay intact and are fitted
across lunch when needed and within the same day. Rejections appear in the routine status, without
modal error popups. Generation, publication and grid-to-grid moves keep their
existing room checks.

Lab offerings may use shared Classrooms (including rooms 401/402) or dedicated
Lab rooms. Automatic generation allocates a real available room for the entire
session, including both sides of lunch, and prefers a dedicated Lab when feasible.
Missing compatible rooms and other unplaced requirements are reported per course;
partial generation is labelled as pending rather than complete.

The Generator also has **Department Auto-Schedule…** for administrators. Choose
the running batches, each batch's current semester, and either a new Draft or
an existing Draft to re-optimize. The choices and academic session are remembered.
No current semester is inferred from admission year or semester number.

All checked batches use one joint OR-Tools model, sharing teachers and rooms
while keeping separate batch grids. The existing working days, explicit offering
requirements, lab lengths, lunch pauses, room eligibility and distribution rules
still apply. Teachers can teach across departments; other departments' active
bookings remain reservations. Only a complete department result is committed:
new/existing Drafts, entries and running selections save in one transaction.
If it cannot fit, all original records and selections are preserved.

After a successful department run, the checked batches and chosen routines form
that department's current scope for conflict checks. Older and unchecked routines
remain accessible as history, including Published records, and are never rewritten
unless an existing Draft was explicitly selected for re-optimization. Teacher
dashboards and teacher-only PDF exports use current Published schedules; admin
history navigation/export remains available. Departments that have never used this
option retain their previous reservation behavior. Publishing a different manually
created Draft makes that routine current for its batch in a configured department,
so the existing individual routine workflow continues to work. Generation runs in a Qt worker
so the dialog remains responsive, then refreshes the routine list, grid, offering
counts, saved routines and dashboard. On success the dialog closes and opens the
generated routine grid. For multiple batches, use the **Generated routine** dropdown
above the grid to switch between their routines. Publish each resulting Draft
through the existing controls when ready.

Academic Data save/delete actions immediately refresh dependent dropdowns,
filters, dashboard counts, the open routine grid/shelf and saved-routine views.
The existing pages are reused, preserving unsaved inputs and valid browsing
state. Refresh waits for an active native drag to finish; a deleted form choice
must be selected again rather than silently replaced with another record.
Academic commits also increment a SQLite revision. Committed app transactions
now notify open windows through queued events, including worker-thread saves.
A native file watcher detects external database commits, WAL writes and file
replacement; a 250 ms read-only check provides a fallback if file notifications
are unavailable. Repeated notifications are combined, unsaved inputs are retained,
and refresh still waits for a native drag to finish. Watchers respect roles and
stop on close. This synchronizes instances sharing the same local database;
cross-device sync still requires a shared backend and client integration. See
[live-sync status](docs/live-sync.md).
`sync_database.py --database PATH` previews tracking installation on a
temporary copy; `--apply` creates a timestamped backup and verifies that every
existing record remains unchanged before committing tracking metadata.
