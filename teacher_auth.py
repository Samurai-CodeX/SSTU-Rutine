"""Pure-Python login and registration module for teachers.

Core authentication uses the Python standard library. Profile-photo updates
load the app's existing Qt image APIs lazily for validation and normalization.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional


DEFAULT_DB_PATH = Path.home() / ".sstu_routine" / "routine.db"
DEFAULT_TOKEN_PATH = Path.home() / ".sstu_routine" / "session.token"
PBKDF2_ITERATIONS = 200_000
SALT_BYTES = 16
SESSION_TOKEN_BYTES = 32

_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
_CODE_RE = re.compile(r"^[A-Z0-9_-]{2,20}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,128}$")


class AuthError(Exception):
    """Base exception for teacher authentication and registration errors."""


class ValidationError(AuthError):
    """Raised when registration or login input fails validation."""


ROLE_TEACHER = "Teacher"
ROLE_ADMIN = "Admin"
VALID_ROLES = frozenset({ROLE_TEACHER, ROLE_ADMIN})

# Explicit projections keep image BLOBs out of authentication/profile traffic.
ACCOUNT_FIELDS = (
    "id", "teacher_code", "name", "email", "department_code", "designation",
    "is_active", "created_at", "last_login_at", "teacher_id", "role",
)
ACCOUNT_COLUMNS = ", ".join(ACCOUNT_FIELDS)
SESSION_ACCOUNT_COLUMNS = ", ".join(f"a.{field}" for field in ACCOUNT_FIELDS)


class RegistrationError(AuthError):
    """Raised when a teacher account cannot be registered (e.g., duplicate)."""


class AuthenticationError(AuthError):
    """Raised when login credentials or password verification fail."""


class AuthorizationError(AuthError, PermissionError):
    """Raised when the current user lacks permission for an operation."""


@dataclass(frozen=True)
class TeacherAccount:
    """Public representation of a registered teacher account (no password hash)."""

    id: int
    teacher_code: str
    name: str
    email: str
    department_code: str
    designation: str
    is_active: bool
    created_at: str
    last_login_at: Optional[str]
    teacher_id: Optional[int] = None
    role: str = ROLE_TEACHER


@dataclass(frozen=True)
class AuthSession:
    """Authenticated session returned upon successful login."""

    token: str
    teacher: TeacherAccount
    created_at: str
    expires_at: str


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str, salt: Optional[str] = None) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random salt."""
    if not password:
        raise ValidationError("Password cannot be empty.")
    salt_hex = salt if salt is not None else secrets.token_hex(SALT_BYTES)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_hex.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_hex}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    if not password or not stored_hash:
        return False
    try:
        algorithm, iter_str, salt_hex, expected_digest = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
    except ValueError:
        return False

    computed_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_hex.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(computed_digest, expected_digest)


def validate_email(email: str) -> str:
    """Normalize and validate an email address."""
    cleaned = email.strip().lower()
    if not cleaned or not _EMAIL_RE.match(cleaned):
        raise ValidationError("Enter a valid email address.")
    return cleaned


def validate_teacher_code(teacher_code: str) -> str:
    """Normalize and validate a teacher code (e.g., RA, CSE-01)."""
    cleaned = teacher_code.strip().upper()
    if not cleaned or not _CODE_RE.match(cleaned):
        raise ValidationError(
            "Teacher code must be 2-20 characters (letters, digits, '-' or '_')."
        )
    return cleaned


def validate_password_strength(password: str) -> None:
    """Ensure password meets minimum length and complexity requirements."""
    if len(password) < 8:
        raise ValidationError("Password must be at least 8 characters long.")
    if not any(ch.isalpha() for ch in password):
        raise ValidationError("Password must contain at least one letter.")
    if not any(ch.isdigit() for ch in password):
        raise ValidationError("Password must contain at least one digit.")


class TeacherAuthManager:
    """Pure-Python SQLite-backed registration and login manager for teachers."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        self._is_memory = str(db_path) == ":memory:"
        self.db_path = str(db_path) if self._is_memory else str(Path(db_path))
        if not self._is_memory:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        # Keep a persistent connection when using :memory: so tables persist.
        self._memory_conn: Optional[sqlite3.Connection] = (
            sqlite3.connect(":memory:") if self._is_memory else None
        )
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        if self._memory_conn is not None:
            conn = self._memory_conn
        else:
            conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        conn = self._connect()
        try:
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS teacher_accounts (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        teacher_code TEXT NOT NULL UNIQUE,
                        name TEXT NOT NULL,
                        email TEXT NOT NULL UNIQUE,
                        department_code TEXT NOT NULL DEFAULT '',
                        designation TEXT NOT NULL DEFAULT '',
                        password_hash TEXT NOT NULL,
                        is_active INTEGER NOT NULL DEFAULT 1,
                        created_at TEXT NOT NULL,
                        last_login_at TEXT,
                        teacher_id INTEGER,
                        role TEXT NOT NULL DEFAULT 'Teacher',
                        profile_image BLOB
                    )
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS teacher_sessions (
                        token TEXT PRIMARY KEY,
                        teacher_id INTEGER NOT NULL,
                        created_at TEXT NOT NULL,
                        expires_at TEXT NOT NULL,
                        FOREIGN KEY (teacher_id) REFERENCES teacher_accounts(id)
                            ON DELETE CASCADE
                    )
                    """
                )
                self._migrate_teacher_accounts(conn)
        finally:
            if self._memory_conn is None:
                conn.close()

    @staticmethod
    def _teachers_table_exists(conn: sqlite3.Connection) -> bool:
        row = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'teachers'"
        ).fetchone()
        return row is not None

    @classmethod
    def _find_unambiguous_teacher_id(
        cls,
        conn: sqlite3.Connection,
        teacher_code: str,
        email: str,
        already_claimed_ids: set[int],
    ) -> Optional[int]:
        """Return a unique academic teacher ID only if code/email match unambiguously."""
        if not cls._teachers_table_exists(conn):
            return None

        rows = conn.execute("SELECT id, code, email FROM teachers").fetchall()
        norm_code = teacher_code.strip().upper()
        norm_email = email.strip().lower()

        code_matches = [
            r[0]
            for r in rows
            if r[1] and r[1].strip().upper() == norm_code
        ]
        email_matches = [
            r[0]
            for r in rows
            if norm_email and r[2] and r[2].strip().lower() == norm_email
        ]

        # Any multiple match on either key is ambiguous.
        if len(code_matches) > 1 or len(email_matches) > 1:
            return None

        if len(code_matches) == 1 and len(email_matches) == 1:
            if code_matches[0] != email_matches[0]:
                return None  # Conflicting code vs email targets
            candidate = code_matches[0]
        elif len(code_matches) == 1:
            candidate = code_matches[0]
        elif len(email_matches) == 1:
            candidate = email_matches[0]
        else:
            return None

        if candidate in already_claimed_ids:
            return None
        return candidate

    @classmethod
    def _migrate_teacher_accounts(cls, conn: sqlite3.Connection) -> None:
        """Idempotently add account columns and backfill unique teacher matches."""
        cols = {
            row[1]
            for row in conn.execute("PRAGMA table_info(teacher_accounts)").fetchall()
        }
        if "teacher_id" not in cols:
            conn.execute(
                "ALTER TABLE teacher_accounts ADD COLUMN teacher_id INTEGER"
            )
        if "role" not in cols:
            conn.execute(
                "ALTER TABLE teacher_accounts ADD COLUMN role TEXT NOT NULL DEFAULT 'Teacher'"
            )
        if "profile_image" not in cols:
            conn.execute("ALTER TABLE teacher_accounts ADD COLUMN profile_image BLOB")

        if not cls._teachers_table_exists(conn):
            return

        claimed_rows = conn.execute(
            "SELECT teacher_id FROM teacher_accounts WHERE teacher_id IS NOT NULL"
        ).fetchall()
        claimed_ids = {r[0] for r in claimed_rows}

        unlinked = conn.execute(
            "SELECT id, teacher_code, email FROM teacher_accounts WHERE teacher_id IS NULL"
        ).fetchall()

        # Compute candidates first so two accounts targeting the same teacher are both left unlinked.
        candidates: list[tuple[int, Optional[int]]] = []
        target_counts: dict[int, int] = {}
        for acc_id, acc_code, acc_email in unlinked:
            cand = cls._find_unambiguous_teacher_id(
                conn, acc_code, acc_email, claimed_ids
            )
            candidates.append((acc_id, cand))
            if cand is not None:
                target_counts[cand] = target_counts.get(cand, 0) + 1

        for acc_id, cand in candidates:
            if cand is not None and target_counts.get(cand, 0) == 1:
                conn.execute(
                    "UPDATE teacher_accounts SET teacher_id = ? WHERE id = ?",
                    (cand, acc_id),
                )
                claimed_ids.add(cand)

    @staticmethod
    def _row_to_account(row: sqlite3.Row) -> TeacherAccount:
        return TeacherAccount(
            id=row["id"],
            teacher_code=row["teacher_code"],
            name=row["name"],
            email=row["email"],
            department_code=row["department_code"],
            designation=row["designation"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
            last_login_at=row["last_login_at"],
            teacher_id=row["teacher_id"] if "teacher_id" in row.keys() else None,
            role=row["role"] if "role" in row.keys() and row["role"] in VALID_ROLES else ROLE_TEACHER,
        )

    def _create_account(
        self,
        teacher_code: str,
        name: str,
        email: str,
        password: str,
        department_code: str = "",
        designation: str = "",
        teacher_id: Optional[int] = None,
        role: str = ROLE_TEACHER,
    ) -> TeacherAccount:
        if role not in VALID_ROLES:
            raise ValidationError(f"Invalid role: {role}")
        clean_code = validate_teacher_code(teacher_code)
        clean_name = name.strip()
        if not clean_name:
            raise ValidationError("Teacher name is required.")
        clean_email = validate_email(email)
        validate_password_strength(password)
        clean_dept = department_code.strip().upper()
        clean_desig = designation.strip()

        pw_hash = hash_password(password)
        now_iso = _utc_now().isoformat()

        conn = self._connect()
        try:
            resolved_teacher_id = teacher_id
            if resolved_teacher_id is None:
                claimed_ids = {
                    r[0]
                    for r in conn.execute(
                        "SELECT teacher_id FROM teacher_accounts WHERE teacher_id IS NOT NULL"
                    ).fetchall()
                }
                resolved_teacher_id = self._find_unambiguous_teacher_id(
                    conn, clean_code, clean_email, claimed_ids
                )

            with conn:
                cursor = conn.execute(
                    """
                    INSERT INTO teacher_accounts (
                        teacher_code, name, email, department_code,
                        designation, password_hash, is_active, created_at, teacher_id, role
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                    """,
                    (
                        clean_code,
                        clean_name,
                        clean_email,
                        clean_dept,
                        clean_desig,
                        pw_hash,
                        now_iso,
                        resolved_teacher_id,
                        role,
                    ),
                )
                account_id = cursor.lastrowid
            row = conn.execute(
                f"SELECT {ACCOUNT_COLUMNS} FROM teacher_accounts WHERE id = ?",
                (account_id,),
            ).fetchone()
            return self._row_to_account(row)
        except sqlite3.IntegrityError as exc:
            raise RegistrationError(
                "A teacher with this teacher code or email is already registered."
            ) from exc
        finally:
            if self._memory_conn is None:
                conn.close()

    def register(
        self,
        teacher_code: str,
        name: str,
        email: str,
        password: str,
        department_code: str = "",
        designation: str = "",
        teacher_id: Optional[int] = None,
    ) -> TeacherAccount:
        """Public registration always creates a Teacher account."""
        return self._create_account(
            teacher_code=teacher_code,
            name=name,
            email=email,
            password=password,
            department_code=department_code,
            designation=designation,
            teacher_id=teacher_id,
            role=ROLE_TEACHER,
        )

    def has_admin(self) -> bool:
        """Return True if at least one Admin account exists."""
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT 1 FROM teacher_accounts WHERE role = ? LIMIT 1",
                (ROLE_ADMIN,),
            ).fetchone()
            return row is not None
        finally:
            if self._memory_conn is None:
                conn.close()

    def setup_first_admin(
        self,
        teacher_code: str,
        name: str,
        email: str,
        password: str,
        department_code: str = "",
        designation: str = "",
    ) -> TeacherAccount:
        """One-time local first-admin setup; forbidden once any admin exists."""
        if self.has_admin():
            raise AuthorizationError(
                "An administrator account already exists. First-time admin setup is locked."
            )
        return self._create_account(
            teacher_code=teacher_code,
            name=name,
            email=email,
            password=password,
            department_code=department_code,
            designation=designation,
            role=ROLE_ADMIN,
        )

    def login(
        self,
        identifier: str,
        password: str,
        session_hours: int = 24,
    ) -> AuthSession:
        """Authenticate a teacher by email or teacher code and issue a session token."""
        clean_id = identifier.strip()
        if not clean_id or not password:
            raise AuthenticationError("Identifier and password are required.")

        conn = self._connect()
        try:
            row = conn.execute(
                f"""
                SELECT {ACCOUNT_COLUMNS}, password_hash FROM teacher_accounts
                WHERE email = ? OR teacher_code = ?
                """,
                (clean_id.lower(), clean_id.upper()),
            ).fetchone()

            if row is None or not verify_password(password, row["password_hash"]):
                raise AuthenticationError("Invalid teacher code/email or password.")

            if not row["is_active"]:
                raise AuthenticationError("This teacher account is deactivated.")

            now = _utc_now()
            now_iso = now.isoformat()
            expires_iso = (now + timedelta(hours=session_hours)).isoformat()
            token = secrets.token_urlsafe(SESSION_TOKEN_BYTES)

            with conn:
                conn.execute(
                    "UPDATE teacher_accounts SET last_login_at = ? WHERE id = ?",
                    (now_iso, row["id"]),
                )
                conn.execute(
                    """
                    INSERT INTO teacher_sessions (token, teacher_id, created_at, expires_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (token, row["id"], now_iso, expires_iso),
                )

            updated_row = conn.execute(
                f"SELECT {ACCOUNT_COLUMNS} FROM teacher_accounts WHERE id = ?",
                (row["id"],),
            ).fetchone()

            return AuthSession(
                token=token,
                teacher=self._row_to_account(updated_row),
                created_at=now_iso,
                expires_at=expires_iso,
            )
        finally:
            if self._memory_conn is None:
                conn.close()

    def get_session(self, token: str) -> Optional[AuthSession]:
        """Return the AuthSession for a valid, non-expired, active token, else None."""
        if not isinstance(token, str) or not _TOKEN_RE.match(token.strip()):
            return None
        clean_token = token.strip()

        conn = self._connect()
        try:
            row = conn.execute(
                f"""
                SELECT s.created_at AS session_created_at, s.expires_at, {SESSION_ACCOUNT_COLUMNS}
                FROM teacher_sessions s
                JOIN teacher_accounts a ON a.id = s.teacher_id
                WHERE s.token = ?
                """,
                (clean_token,),
            ).fetchone()

            if row is None:
                return None

            try:
                expires_at = datetime.fromisoformat(row["expires_at"])
            except (TypeError, ValueError):
                with conn:
                    conn.execute(
                        "DELETE FROM teacher_sessions WHERE token = ?",
                        (clean_token,),
                    )
                return None

            if _utc_now() >= expires_at or not row["is_active"]:
                with conn:
                    conn.execute(
                        "DELETE FROM teacher_sessions WHERE token = ?",
                        (clean_token,),
                    )
                return None

            return AuthSession(
                token=clean_token,
                teacher=self._row_to_account(row),
                created_at=row["session_created_at"],
                expires_at=row["expires_at"],
            )
        finally:
            if self._memory_conn is None:
                conn.close()

    def verify_session(self, token: str) -> Optional[TeacherAccount]:
        """Return the TeacherAccount for a valid, non-expired session token, else None."""
        session = self.get_session(token)
        return session.teacher if session is not None else None

    def logout(self, token: str) -> bool:
        """Invalidate a session token. Returns True if a session was removed."""
        if not token:
            return False
        conn = self._connect()
        try:
            with conn:
                cursor = conn.execute(
                    "DELETE FROM teacher_sessions WHERE token = ?",
                    (token,),
                )
                return cursor.rowcount > 0
        finally:
            if self._memory_conn is None:
                conn.close()

    def change_password(
        self,
        teacher_id: int,
        old_password: str,
        new_password: str,
    ) -> None:
        """Verify the current password and update to a new password."""
        validate_password_strength(new_password)
        conn = self._connect()
        try:
            row = conn.execute(
                "SELECT id, password_hash FROM teacher_accounts WHERE id = ?",
                (teacher_id,),
            ).fetchone()
            if row is None:
                raise AuthenticationError("Teacher account not found.")
            if not verify_password(old_password, row["password_hash"]):
                raise AuthenticationError("Current password is incorrect.")

            new_hash = hash_password(new_password)
            with conn:
                conn.execute(
                    "UPDATE teacher_accounts SET password_hash = ? WHERE id = ?",
                    (new_hash, teacher_id),
                )
                # Revoke existing sessions on password change
                conn.execute(
                    "DELETE FROM teacher_sessions WHERE teacher_id = ?",
                    (teacher_id,),
                )
        finally:
            if self._memory_conn is None:
                conn.close()

    def get_teacher(self, teacher_id: int) -> Optional[TeacherAccount]:
        """Fetch a teacher account by ID."""
        conn = self._connect()
        try:
            row = conn.execute(
                f"SELECT {ACCOUNT_COLUMNS} FROM teacher_accounts WHERE id = ?",
                (teacher_id,),
            ).fetchone()
            return self._row_to_account(row) if row is not None else None
        finally:
            if self._memory_conn is None:
                conn.close()

    def update_profile(
        self,
        teacher_id: int,
        teacher_code: str,
        name: str,
        email: str,
        department_code: str = "",
        designation: str = "",
    ) -> TeacherAccount:
        """Update all editable profile fields for a teacher account."""
        clean_code = validate_teacher_code(teacher_code)
        clean_name = name.strip()
        if not clean_name:
            raise ValidationError("Teacher name is required.")
        clean_email = validate_email(email)
        clean_dept = department_code.strip().upper()
        clean_desig = designation.strip()

        conn = self._connect()
        try:
            existing = conn.execute(
                "SELECT id FROM teacher_accounts WHERE id = ?",
                (teacher_id,),
            ).fetchone()
            if existing is None:
                raise AuthenticationError("Teacher account not found.")

            with conn:
                conn.execute(
                    """
                    UPDATE teacher_accounts
                    SET teacher_code = ?, name = ?, email = ?,
                        department_code = ?, designation = ?
                    WHERE id = ?
                    """,
                    (
                        clean_code,
                        clean_name,
                        clean_email,
                        clean_dept,
                        clean_desig,
                        teacher_id,
                    ),
                )
            row = conn.execute(
                f"SELECT {ACCOUNT_COLUMNS} FROM teacher_accounts WHERE id = ?",
                (teacher_id,),
            ).fetchone()
            return self._row_to_account(row)
        except sqlite3.IntegrityError as exc:
            raise RegistrationError(
                "Another teacher account already uses this teacher code or email."
            ) from exc
        finally:
            if self._memory_conn is None:
                conn.close()

    @staticmethod
    def _picture_owner(conn: sqlite3.Connection, token: str) -> int:
        """Resolve ownership from a live session, never from a supplied account ID."""
        if not isinstance(token, str) or not _TOKEN_RE.fullmatch(token):
            raise AuthenticationError("Sign in again to manage your profile photo.")
        row = conn.execute(
            """SELECT a.id, s.expires_at FROM teacher_sessions s
               JOIN teacher_accounts a ON a.id = s.teacher_id
               WHERE s.token = ? AND a.is_active = 1""",
            (token,),
        ).fetchone()
        try:
            valid = row is not None and datetime.fromisoformat(row["expires_at"]) > _utc_now()
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise AuthenticationError("Your session has expired. Sign in again to manage your photo.")
        return row["id"]

    def get_profile_image(self, token: str) -> Optional[bytes]:
        """Fetch only the authenticated account's photo, separately from its profile."""
        conn = self._connect()
        try:
            with conn:
                # One read snapshot keeps session validation and image access together.
                conn.execute("BEGIN")
                owner = self._picture_owner(conn, token)
                value = conn.execute(
                    "SELECT profile_image FROM teacher_accounts WHERE id = ?", (owner,)
                ).fetchone()[0]
                if value is None:
                    return None
                return bytes(value) if isinstance(value, (bytes, bytearray, memoryview)) else b""
        finally:
            if self._memory_conn is None:
                conn.close()

    def update_profile_image(self, token: str, image_data: bytes) -> None:
        """Validate and normalize the image before atomically replacing the owner's BLOB."""
        conn = self._connect()
        try:
            self._picture_owner(conn, token)
        finally:
            if self._memory_conn is None:
                conn.close()
        # Lazy import keeps ordinary authentication independent of Qt/image loading.
        from profile_images import ImageValidationError, normalize_profile_image

        try:
            normalized = normalize_profile_image(image_data)
        except ImageValidationError as error:
            raise ValidationError(str(error)) from error
        self._write_profile_image(token, normalized)

    def remove_profile_image(self, token: str) -> None:
        self._write_profile_image(token, None)

    def _write_profile_image(self, token: str, data: Optional[bytes]) -> None:
        conn = self._connect()
        try:
            with conn:
                # Recheck under the write lock: expiry/revocation during decoding
                # cannot authorize a later write or a different account's picture.
                conn.execute("BEGIN IMMEDIATE")
                owner = self._picture_owner(conn, token)
                conn.execute(
                    "UPDATE teacher_accounts SET profile_image = ? WHERE id = ?",
                    (sqlite3.Binary(data) if data is not None else None, owner),
                )
        finally:
            if self._memory_conn is None:
                conn.close()

    def deactivate_account(self, teacher_id: int) -> bool:
        """Deactivate a teacher account and revoke all its active sessions."""
        conn = self._connect()
        try:
            with conn:
                cursor = conn.execute(
                    "UPDATE teacher_accounts SET is_active = 0 WHERE id = ?",
                    (teacher_id,),
                )
                conn.execute(
                    "DELETE FROM teacher_sessions WHERE teacher_id = ?",
                    (teacher_id,),
                )
                return cursor.rowcount > 0
        finally:
            if self._memory_conn is None:
                conn.close()

    def close(self) -> None:
        """Close persistent in-memory database connection if open."""
        if self._memory_conn is not None:
            self._memory_conn.close()
            self._memory_conn = None


# ── Process-wide active auth context & permission guards ──────────────────
_ACTIVE_ACCOUNT: Optional[TeacherAccount] = None


def set_active_account(account: Optional[TeacherAccount]) -> None:
    """Set the active authenticated account for service/UI permission checks."""
    global _ACTIVE_ACCOUNT
    _ACTIVE_ACCOUNT = account


def get_active_account() -> Optional[TeacherAccount]:
    """Return the currently authenticated account, or None."""
    return _ACTIVE_ACCOUNT


def require_authenticated(account: Optional[TeacherAccount] = None) -> TeacherAccount:
    """Ensure an active, authenticated account is present."""
    acc = account if account is not None else _ACTIVE_ACCOUNT
    if acc is None or not acc.is_active:
        raise AuthorizationError("Authentication is required for this action.")
    return acc


def require_admin(account: Optional[TeacherAccount] = None) -> TeacherAccount:
    """Ensure the active account has the Admin role."""
    acc = require_authenticated(account)
    if acc.role != ROLE_ADMIN:
        raise AuthorizationError("Administrator privileges are required for this action.")
    return acc


def require_teacher_timetable_access(
    teacher_id: int,
    account: Optional[TeacherAccount] = None,
) -> TeacherAccount:
    """Allow Admins or a Teacher exporting their own linked timetable."""
    acc = require_authenticated(account)
    if acc.role == ROLE_ADMIN:
        return acc
    if acc.teacher_id is None or acc.teacher_id != teacher_id:
        raise AuthorizationError("Teachers may only export their own timetable.")
    return acc


# ── Opaque Remember-Me Token Storage (0600 file permissions) ──────────────
def save_remembered_token(
    token: str,
    token_path: str | Path = DEFAULT_TOKEN_PATH,
) -> None:
    """Persist only an opaque session token with 0600 owner-only permissions."""
    clean_token = token.strip()
    if not _TOKEN_RE.match(clean_token):
        raise ValidationError("Invalid session token format.")

    path = Path(token_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, clean_token.encode("utf-8"))
    finally:
        os.close(fd)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def load_remembered_token(
    token_path: str | Path = DEFAULT_TOKEN_PATH,
) -> Optional[str]:
    """Load and validate an opaque session token from disk; return None if missing/malformed."""
    path = Path(token_path)
    if not path.exists() or not path.is_file():
        return None
    try:
        if path.stat().st_size > 256:
            return None
        raw = path.read_text(encoding="utf-8", errors="strict").strip()
    except OSError:
        return None
    if not _TOKEN_RE.match(raw):
        return None
    return raw


def clear_remembered_token(
    token_path: str | Path = DEFAULT_TOKEN_PATH,
) -> None:
    """Remove any persisted remembered session token."""
    path = Path(token_path)
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
