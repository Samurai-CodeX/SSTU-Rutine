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
