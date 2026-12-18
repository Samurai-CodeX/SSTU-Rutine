"""Browse snapshots derived from the existing services' complete model records.

No rendered table text, database writes, or scheduling scope is used here.
"""
from filter_toolbar import UNASSIGNED
from teacher_auth import ROLE_ADMIN, get_active_account

DEPARTMENT = ('department', 'Department', 'All departments')
BATCH = ('batch', 'Batch', 'All batches', ('department',))
SEMESTER = ('semester', 'Semester', 'All semesters', ('department', 'batch'))
TEACHER = ('teacher', 'Teacher', 'All teachers', ('department', 'batch', 'semester'))
TYPE = ('type', 'Course type', 'All types')
PLAN_FILTERS = (DEPARTMENT, BATCH, SEMESTER,
                ('session', 'Session', 'All sessions'), ('status', 'Status', 'All statuses'), TEACHER)
DIRECTORY_FILTERS = {
    'Teacher': (DEPARTMENT, ('designation', 'Designation', 'All designations')),
    'Course': (DEPARTMENT, TYPE, ('credits', 'Credits', 'All credits'),
               ('category', 'Category', 'All categories')),
    'Room': (DEPARTMENT, ('type', 'Room type', 'All room types'),
             ('building', 'Building', 'All buildings')),
    'Offering': (DEPARTMENT, BATCH, SEMESTER, TEACHER, TYPE),
}


def admin_browsing():
    account = get_active_account()
    return account is not None and account.is_active and account.role == ROLE_ADMIN


def term_code(semester):
    return f'{semester.year_number or (semester.number+1)//2}-{semester.semester_in_year or (semester.number-1)%2+1}'


def scope_labels(departments, batches=(), semesters=(), teachers=()):
    department_map = {d.id: d for d in departments}
    batch_map = {b.id: b for b in batches}
    return {
        'department': {**{d.id: f'{d.code} — {d.name}' for d in departments}, UNASSIGNED: 'Shared / University'},
        'batch': {**{b.id: f'{department_map[b.department_id].code if b.department_id in department_map else ""} · {b.name}' for b in batches}, UNASSIGNED: 'Unassigned'},
        'semester': {**{s.id: f'{batch_map[s.batch_id].name if s.batch_id in batch_map else ""} · {term_code(s)}' for s in semesters}, UNASSIGNED: 'Unassigned'},
        'teacher': {**{t.id: f'{t.code} — {t.name}' for t in teachers}, UNASSIGNED: 'Unassigned'},
    }


def catalog_records(kind, records, *, departments, batches=(), semesters=(), courses=(), teachers=()):
    if not admin_browsing():
        return [], {}
    departments, batches, semesters = list(departments), list(batches), list(semesters)
    teachers = list(teachers)
    dm = {d.id: d for d in departments}
    bm = {b.id: b for b in batches}
    sm = {s.id: s for s in semesters}
    cm = {c.id: c for c in courses}
    tm = {t.id: t for t in teachers}
    result = []
    for obj in records:
        row = {'id': obj.id}
        dept_id = getattr(obj, 'department_id', None)
        if kind == 'Teacher':
            row.update(designation=obj.designation, search=[obj.name, obj.code, obj.email, obj.affiliation])
        elif kind == 'Course':
            row.update(type=obj.course_category, category=obj.course_type, credits=float(obj.credits),
                       search=[obj.full_code, obj.display_code, obj.title, obj.short_name])
        elif kind == 'Room':
            row.update(type=obj.room_type, building=obj.building_name, search=[obj.room_name, obj.building_name])
        else:
            semester = sm.get(obj.semester_id)
            batch = bm.get(semester.batch_id) if semester else None
            course, teacher = cm.get(obj.course_id), tm.get(obj.teacher_id)
            if course is None or semester is None or batch is None:
                continue
            dept_id = batch.department_id
            row.update(batch=batch.id, semester=semester.id, teacher=obj.teacher_id,
                       type=course.course_category, search=[course.full_code, course.display_code, course.title,
                       course.short_name, teacher.name if teacher else '', teacher.code if teacher else '',
                       teacher.email if teacher else '', batch.name, term_code(semester)])
        row['department'] = dept_id
        dept = dm.get(dept_id)
        row['search'].extend([dept.code, dept.name] if dept else [])
        result.append(row)
    return result, scope_labels(departments, batches, semesters, teachers)


def structure_records(departments, batches, semesters):
    if not admin_browsing():
        return [], {}
    rows = []
    for dept in departments:
        children = [b for b in batches if b.department_id == dept.id]
        for batch in children or [None]:
            terms = [s for s in semesters if batch and s.batch_id == batch.id]
            for sem in terms or [None]:
                rows.append({'id': (dept.id, batch.id if batch else None, sem.id if sem else None),
                    'department': dept.id, 'batch': batch.id if batch else None,
                    'semester': sem.id if sem else None,
                    'session': (batch.session_start_year or batch.admission_year) if batch else None,
                    'year': (sem.year_number or (sem.number+1)//2) if sem else None,
                    'search': [dept.code, dept.name, batch.name if batch else '',
                               str(batch.admission_year) if batch else '',
                               str(batch.session_start_year) if batch else '',
                               sem.name if sem else '', term_code(sem) if sem else '']})
    labels = scope_labels(departments, batches, semesters)
    labels['session'] = {r['session']: f"{r['session']}–{r['session']+1}" for r in rows if r['session']}
    labels['year'] = {i: f'Year {i}' for i in range(1, 5)}
    return rows, labels


def plan_records(plans, departments, batches, semesters, teachers, plan_teachers):
    if not admin_browsing():
        return [], {}
    sm = {s.id: s for s in semesters}
    bm = {b.id: b for b in batches}
    dm = {d.id: d for d in departments}
    rows = []
    for plan in plans:
        semester = sm.get(plan.semester_id)
        batch = bm.get(semester.batch_id) if semester else None
        dept = dm.get(plan.department_id)
        rows.append({'id': plan.id, 'department': plan.department_id,
                     'batch': batch.id if batch else None, 'semester': plan.semester_id,
                     'session': plan.academic_session, 'status': plan.status,
                     'teacher': plan_teachers.get(plan.id, set()),
                     'search': [plan.name, dept.code if dept else '', dept.name if dept else '',
                                batch.name if batch else '', semester.name if semester else '', plan.academic_session]})
    labels = scope_labels(departments, batches, semesters, teachers)
    labels['teacher'][UNASSIGNED] = 'No scheduled teacher'
    return rows, labels
