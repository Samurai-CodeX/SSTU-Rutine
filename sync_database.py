"""Preview/apply schema finalization, change tracking or verified timing repair."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import tempfile


def backup_database(source, destination):
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if destination.exists():
        raise ValueError('The backup destination already exists; it will not be overwritten.')
    with sqlite3.connect(source.as_uri()+'?mode=ro',uri=True) as src:
        with sqlite3.connect(str(destination)) as dst:
            src.backup(dst)


def apply_tracking(path, *, backup=True, finalize_schema=False):
    from sqlalchemy import create_engine, inspect
    from sqlalchemy.engine import URL
    from database import migrate_academic_change_tracking
    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError('The existing database was not found.')
    backup_path = None
    if backup:
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        operation = 'finalize' if finalize_schema else 'sync'
        backup_path = path.with_name(f'{path.stem}_before_{operation}_{stamp}.db')
        backup_database(path,backup_path)
    engine = create_engine(URL.create('sqlite',database=str(path)),connect_args={'timeout':5})
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql('PRAGMA foreign_keys=ON')
            connection.exec_driver_sql('BEGIN IMMEDIATE')
            try:
                if connection.exec_driver_sql('PRAGMA quick_check').scalar() != 'ok':
                    raise ValueError('Database integrity check failed; no migration was applied.')
                if connection.exec_driver_sql('PRAGMA foreign_key_check').fetchall():
                    raise ValueError('Existing foreign-key errors must be resolved before migration.')
                tables = [row[0] for row in connection.exec_driver_sql(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name!='app_data_revision' ORDER BY name")]
                def snapshot():
                    # Values, including account hashes/photos, stay in memory;
                    # reports contain only counts and integrity results.
                    return {table:[tuple(row) for row in connection.exec_driver_sql(
                        'SELECT * FROM "'+table.replace('"','""')+'" ORDER BY rowid').fetchall()] for table in tables}
                original = snapshot()
                if finalize_schema:
                    from database import migrate_department_schedule_tables, migrate_routine_teacher_guards
                    from models import Base
                    migrate_department_schedule_tables(connection)
                    migrate_routine_teacher_guards(connection)
                    current = inspect(connection)
                    present = set(current.get_table_names())
                    for name,table in Base.metadata.tables.items():
                        if name not in present:
                            raise ValueError(f'Required table {name} is missing. Run the applicable legacy migration first.')
                        if set(table.columns.keys())-{column['name'] for column in current.get_columns(name)}:
                            raise ValueError(f'Required columns are missing from {name}. Run its legacy migration first.')
                    if 'teacher_accounts' in present:
                        photo = next((column for column in current.get_columns('teacher_accounts')
                                      if column['name']=='profile_image'),None)
                        if photo is None or str(photo['type']).upper()!='BLOB':
                            raise ValueError('The account profile-image migration is required before finalization.')
                migrate_academic_change_tracking(connection,inspect(connection))
                if snapshot() != original:
                    raise ValueError('Saved records changed unexpectedly. The migration was rolled back.')
                if connection.exec_driver_sql('PRAGMA foreign_key_check').fetchall():
                    raise ValueError('Migration validation failed; no changes were saved.')
                trigger_count = connection.exec_driver_sql(
                    "SELECT count(*) FROM sqlite_master WHERE type='trigger' AND name LIKE 'academic_revision_%'").scalar()
                revision = connection.exec_driver_sql('SELECT revision FROM app_data_revision WHERE id=1').scalar()
                connection.commit()
            except Exception:
                connection.rollback()
                raise
    finally:
        engine.dispose()
    result = {'database':str(path),'backup':str(backup_path) if backup_path else None,
              'integrity':'ok','saved_records_unchanged':True,'tracking_triggers':trigger_count,'revision':revision}
    if finalize_schema:
        result['schema_ready'] = True
        result['department_scheduling_ready'] = True
    return result


def repair_timing(path, previous_duration, previous_break, *, backup=True):
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL
    from sqlalchemy.orm import Session
    from models import ScheduleSettings
    from routine_entry_service import _timing
    from schedule_service import generate_slots, get_working_days, validate_working_day_change
    from schedule_timing_sync import synchronize_routine_times

    path = Path(path).resolve()
    if not path.is_file():
        raise ValueError('The existing database was not found.')
    backup_path = None
    if backup:
        stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
        backup_path = path.with_name(f'{path.stem}_before_timing_sync_{stamp}.db')
        backup_database(path, backup_path)
    engine = create_engine(URL.create('sqlite', database=str(path)), connect_args={'timeout': 5})
    try:
        with Session(engine, autoflush=False) as session:
            session.execute(text('PRAGMA foreign_keys=ON'))
            session.execute(text('BEGIN IMMEDIATE'))
            if session.execute(text('PRAGMA quick_check')).scalar() != 'ok':
                raise ValueError('Database integrity check failed; no changes were saved.')
            if session.execute(text('PRAGMA foreign_key_check')).all():
                raise ValueError('Foreign-key errors must be resolved before repair.')
            settings = session.get(ScheduleSettings, 1)
            if settings is None:
                raise ValueError('No saved timing settings exist to repair against.')
            slots, pause, lunch_start, lunch_end = _timing(session)
            source = generate_slots(settings.day_start, settings.day_end, previous_duration, previous_break,
                                    settings.lunch_start, settings.lunch_end)
            validate_working_day_change(get_working_days(session), session)
            # Assert that repair changes only routine timestamps, modification
            # dates and the normal revision counter, including on a live DB.
            tables = session.execute(text("SELECT name FROM sqlite_master WHERE type='table' "
                                          "AND name!='app_data_revision' ORDER BY name")).scalars().all()
            def snapshot():
                result = {}
                for table in tables:
                    columns = session.execute(text('PRAGMA table_info("'+table.replace('"','""')+'")')).all()
                    allowed = {'start_time', 'end_time'} if table == 'routine_entries' else {'updated_at'} if table == 'routine_plans' else set()
                    names = [row[1] for row in columns if row[1] not in allowed]
                    query = 'SELECT '+','.join('"'+name.replace('"','""')+'"' for name in names)
                    query += ' FROM "'+table.replace('"','""')+'" ORDER BY rowid'
                    result[table] = session.execute(text(query)).all()
                return result
            before = snapshot()
            count = synchronize_routine_times(
                session, slots, pause, lunch_start, lunch_end, previous_slots=source,
                previous_short_break=previous_break, previous_lunch_start=lunch_start, previous_lunch_end=lunch_end)
            session.flush()
            if snapshot() != before or session.execute(text('PRAGMA foreign_key_check')).all():
                raise ValueError('Repair changed unrelated records; all changes were rolled back.')
            session.commit()
    finally:
        engine.dispose()
    return {'database': str(path), 'backup': str(backup_path) if backup_path else None,
            'integrity': 'ok', 'retimed_entries': count, 'all_session_ids_and_positions_preserved': True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True,type=Path)
    parser.add_argument('--apply',action='store_true',help='Back up and migrate the specified existing database.')
    parser.add_argument('--repair-timing', action='store_true', help='Repair timestamps using verified previous class/break lengths.')
    parser.add_argument('--finalize-schema', action='store_true', help='Add department scheduling tables and verify the complete app schema, preserving all saved records.')
    parser.add_argument('--previous-class-duration', type=int)
    parser.add_argument('--previous-short-break', type=int)
    args = parser.parse_args()
    if args.repair_timing and (args.previous_class_duration is None or args.previous_short_break is None):
        parser.error('--repair-timing requires both verified previous timing lengths.')
    if args.repair_timing and args.finalize_schema:
        parser.error('Run timing repair and schema finalization separately so each change is reviewable.')
    def apply(path, backup=True):
        if args.repair_timing:
            return repair_timing(path, args.previous_class_duration, args.previous_short_break, backup=backup)
        return apply_tracking(path, backup=backup, finalize_schema=args.finalize_schema)
    if args.apply:
        result = apply(args.database)
    else:
        with tempfile.TemporaryDirectory(prefix='sstu_sync_preview_') as directory:
            clone = Path(directory)/'preview.db'
            backup_database(args.database,clone)
            result = apply(clone,backup=False)
            result.update(database=str(args.database.resolve()),mode='preview; original unchanged')
    print(json.dumps(result,indent=2))


if __name__ == '__main__':
    main()
