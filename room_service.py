from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database import SessionLocal
from models import Department, Room
from teacher_auth import require_admin


ROOM_TYPES = {
    "Classroom",
    "Lab",
    "Seminar Room",
}


def room_supports_course(room, category):
    """Labs can use the shared classrooms as well as dedicated Lab rooms."""
    if category == 'Lab':
        return room.room_type in {'Lab', 'Classroom'}
    return room.room_type != 'Lab'


def clean_room_values(
    building_name: str,
    room_name: str,
    room_type: str,
) -> tuple[str, str, str]:
    clean_building_name = building_name.strip()
    clean_room_name = room_name.strip()
    clean_room_type = room_type.strip()

    if not clean_building_name:
        raise ValueError(
            "Building name is required."
        )

    if not clean_room_name:
        raise ValueError(
            "Room name is required."
        )

    if clean_room_type not in ROOM_TYPES:
        raise ValueError(
            "Room type must be Classroom, "
            "Lab, or Seminar Room."
        )

    return (
        clean_building_name,
        clean_room_name,
        clean_room_type,
    )


def validate_department(
    session,
    department_id: int | None,
) -> None:
    if department_id is None:
        return

    department = session.get(
        Department,
        department_id,
    )

    if department is None:
        raise ValueError(
            f"Department ID {department_id} "
            "was not found."
        )


def create_room(
    department_id: int | None,
    building_name: str,
    room_name: str,
    room_type: str,
) -> int:
    require_admin()
    (
        clean_building_name,
        clean_room_name,
        clean_room_type,
    ) = clean_room_values(
        building_name,
        room_name,
        room_type,
    )

    with SessionLocal() as session:
        validate_department(
            session,
            department_id,
        )

        room = Room(
            department_id=department_id,
            building_name=clean_building_name,
            room_name=clean_room_name,
            room_type=clean_room_type,
        )

        try:
            session.add(room)
            session.commit()
            session.refresh(room)

            return room.id

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Room '{clean_room_name}' already "
                f"exists in '{clean_building_name}'."
            ) from error


def get_rooms() -> list[Room]:
    with SessionLocal() as session:
        statement = select(Room).order_by(
            Room.building_name,
            Room.room_name,
        )

        rooms = session.scalars(
            statement
        ).all()

        return list(rooms)


def update_room(
    room_id: int,
    department_id: int | None,
    building_name: str,
    room_name: str,
    room_type: str,
) -> None:
    require_admin()
    (
        clean_building_name,
        clean_room_name,
        clean_room_type,
    ) = clean_room_values(
        building_name,
        room_name,
        room_type,
    )

    with SessionLocal() as session:
        room = session.get(Room, room_id)

        if room is None:
            raise ValueError(
                f"Room ID {room_id} was not found."
            )

        validate_department(
            session,
            department_id,
        )

        room.department_id = department_id
        room.building_name = clean_building_name
        room.room_name = clean_room_name
        room.room_type = clean_room_type

        try:
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                f"Room '{clean_room_name}' already "
                f"exists in '{clean_building_name}'."
            ) from error


def delete_room(
    room_id: int,
) -> None:
    require_admin()
    with SessionLocal() as session:
        room = session.get(Room, room_id)

        if room is None:
            raise ValueError(
                f"Room ID {room_id} was not found."
            )

        try:
            session.delete(room)
            session.commit()

        except IntegrityError as error:
            session.rollback()
            raise ValueError(
                "This room is being used by other "
                "records and cannot be deleted."
            ) from error
