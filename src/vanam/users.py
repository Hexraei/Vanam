"""Local users: scrypt password hashes, failed-attempt lockout. No PIN-only accounts."""

from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from vanam.db.repo import audit, transaction
from vanam.project import Project
from vanam.timeutil import now_utc

ROLES = ("ranger", "range_officer", "protection", "admin")
MIN_PASSWORD_LENGTH = 8
MAX_FAILED_ATTEMPTS = 5          # [RECOMMENDED] lockout policy; revisit in M8
LOCKOUT = timedelta(minutes=15)
_N, _R, _P = 2**14, 8, 1


class UserError(Exception):
    pass


class AuthError(Exception):
    pass


class AccountLocked(AuthError):
    """Too many failed sign-ins. The web answers it like a wrong password (D-162)."""


def user_id_by_name(conn: sqlite3.Connection, name: str) -> int:
    """Resolve a user name to its id, or raise UserError."""
    row = conn.execute("SELECT id FROM app_user WHERE name=?", (name,)).fetchone()
    if row is None:
        raise UserError(f"user {name!r} not found")
    return int(row[0])


@dataclass(frozen=True)
class User:
    id: int
    name: str
    role: str


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r),
                         p=int(p), dklen=len(bytes.fromhex(digest)))
    return hmac.compare_digest(got.hex(), digest)


def add_user(project: Project, name: str, role: str, password: str, actor: str = "cli") -> int:
    if role not in ROLES:
        raise UserError(f"role must be one of {', '.join(ROLES)}")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise UserError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    with transaction(project.conn) as conn:
        try:
            uid = conn.execute("INSERT INTO app_user(name, role, password_hash, created_at) "
                               "VALUES (?, ?, ?, ?)",
                               (name, role, hash_password(password), now_utc())).lastrowid
        except sqlite3.IntegrityError as e:
            raise UserError(f"user {name!r} already exists") from e
        audit(conn, actor, "user_added", "app_user", uid, after={"name": name, "role": role})
    assert uid is not None
    return uid


def authenticate(project: Project, name: str, password: str) -> User:
    conn = project.conn
    row = conn.execute("SELECT * FROM app_user WHERE name=?", (name,)).fetchone()
    if row is None:
        check_password(password, hash_password("timing-equaliser"))
        raise AuthError("invalid user name or password")
    now = datetime.now(UTC)
    if row["locked_until"] and datetime.fromisoformat(row["locked_until"]) > now:
        check_password(password, hash_password("timing-equaliser"))  # same cost as a wrong one
        raise AccountLocked(f"account is locked until {row['locked_until']}")
    if not check_password(password, row["password_hash"]):
        failures = row["failed_attempts"] + 1
        locked = (now + LOCKOUT).isoformat(timespec="seconds") \
            if failures >= MAX_FAILED_ATTEMPTS else None
        with transaction(conn):
            conn.execute("UPDATE app_user SET failed_attempts=?, locked_until=? WHERE id=?",
                         (0 if locked else failures, locked, row["id"]))
            audit(conn, f"user:{name}", "login_failed", "app_user", row["id"],
                  after={"failed_attempts": failures, "locked_until": locked})
        raise AuthError("invalid user name or password")
    if row["failed_attempts"] or row["locked_until"]:
        conn.execute("UPDATE app_user SET failed_attempts=0, locked_until=NULL WHERE id=?",
                     (row["id"],))
    return User(id=row["id"], name=row["name"], role=row["role"])
