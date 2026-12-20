"""App users and login sessions.

Passwords are hashed with scrypt; of a session token only its SHA-256 is stored, so a copy of the database
cannot be used to log in. `python -m visuai_atelier.users reset-password <name>` sets a new password.
"""

import argparse
import base64
import getpass
import hashlib
import hmac
import secrets
import sqlite3
import sys
import threading
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from .clock import Clock
from .config import load_settings
from .db import Database
from .errors import UserError

MIN_PASSWORD_LENGTH = 10
MAX_USERNAME_LENGTH = 64
SESSION_LIFETIME = timedelta(days=30)
TOUCH_EVERY = timedelta(minutes=5)

SCRYPT_N = 2**16  # 128 · r · N bytes: 64 MiB per hash
_SCRYPT_R, _SCRYPT_P, _DKLEN = 8, 1, 32
_SCRYPT_MAXMEM = 256 * 1024 * 1024  # room for N = 2^17; a hash asking for more fails to verify
_SCRYPT_SLOTS = threading.BoundedSemaphore(2)  # a burst of logins must not fill the server's memory


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    with _SCRYPT_SLOTS:
        return hashlib.scrypt(
            unicodedata.normalize("NFC", password).encode(), salt=salt, n=n, r=r, p=p, dklen=_DKLEN,
            maxmem=_SCRYPT_MAXMEM,
        )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, SCRYPT_N, _SCRYPT_R, _SCRYPT_P)
    b64 = lambda raw: base64.b64encode(raw).decode()  # noqa: E731
    return f"scrypt${SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${b64(salt)}${b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest, validate=True)
        actual = _scrypt(password, base64.b64decode(salt, validate=True), int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


def needs_rehash(stored: str) -> bool:
    """True if `stored` was not made with the current scrypt parameters."""
    return stored.split("$")[:4] != ["scrypt", str(SCRYPT_N), str(_SCRYPT_R), str(_SCRYPT_P)]


# Checked for unknown names so that the response time does not reveal which names exist.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


@dataclass(frozen=True)
class User:
    id: int
    username: str


@dataclass(frozen=True)
class SessionCheck:
    user: User
    renewed: bool


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _check_password_length(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise UserError(
            f"password must have at least {MIN_PASSWORD_LENGTH} characters",
            "account.error.password_short",
            min=MIN_PASSWORD_LENGTH,
        )


class UserStore:
    def __init__(self, db: Database, clock: Clock) -> None:
        self.db = db
        self.clock = clock

    def has_users(self) -> bool:
        with self.db.connect() as conn:
            return conn.execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None

    def find_user(self, username: str) -> User | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT id, username FROM users WHERE username = ?", (username,)).fetchone()
        return User(row["id"], row["username"]) if row else None

    def create_user(self, username: str, password: str) -> User:
        name = username.strip()
        if (
            not 1 <= len(name) <= MAX_USERNAME_LENGTH
            or any(ch.isspace() or unicodedata.category(ch).startswith("C") for ch in name)
        ):
            raise UserError("invalid username", "account.error.username")
        _check_password_length(password)
        now = self.clock().isoformat()
        password_hash = hash_password(password)
        try:
            with self.db.connect() as conn:
                cursor = conn.execute(
                    "INSERT INTO users (username, password_hash, created_at, password_changed_at) VALUES (?, ?, ?, ?)",
                    (name, password_hash, now, now),
                )
        except sqlite3.IntegrityError:
            raise UserError("username already taken", "account.error.username_taken") from None
        return User(cursor.lastrowid, name)

    def authenticate(self, username: str, password: str) -> User | None:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT id, username, password_hash FROM users WHERE username = ?", (username.strip(),)
            ).fetchone()
        if row is None:
            verify_password(password, _DUMMY_HASH)
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        if needs_rehash(row["password_hash"]):
            with self.db.connect() as conn:
                conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hash_password(password), row["id"]))
        return User(row["id"], row["username"])

    def set_password(self, user_id: int, password: str, keep_token: str | None = None) -> None:
        _check_password_length(password)
        password_hash = hash_password(password)
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ?, password_changed_at = ? WHERE id = ?",
                (password_hash, self.clock().isoformat(), user_id),
            )
        self.end_all_sessions(user_id, except_token=keep_token)

    def create_session(self, user_id: int, user_agent: str | None, ip: str | None) -> str:
        token = secrets.token_urlsafe(32)
        now = self.clock()
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, created_at, last_seen_at, expires_at, user_agent, ip) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    _hash_token(token),
                    user_id,
                    now.isoformat(),
                    now.isoformat(),
                    (now + SESSION_LIFETIME).isoformat(),
                    user_agent,
                    ip,
                ),
            )
        return token

    def check_session(self, token: str) -> SessionCheck | None:
        token_hash = _hash_token(token)
        now = self.clock()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT s.last_seen_at, s.expires_at, u.id, u.username FROM sessions s "
                "JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?",
                (token_hash,),
            ).fetchone()
            if row is None:
                return None
            if datetime.fromisoformat(row["expires_at"]) <= now:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
                return None
            renewed = now - datetime.fromisoformat(row["last_seen_at"]) > TOUCH_EVERY
            if renewed:
                conn.execute(
                    "UPDATE sessions SET last_seen_at = ?, expires_at = ? WHERE token_hash = ?",
                    (now.isoformat(), (now + SESSION_LIFETIME).isoformat(), token_hash),
                )
        return SessionCheck(User(row["id"], row["username"]), renewed)

    def end_session(self, token: str) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(token),))

    def end_all_sessions(self, user_id: int, except_token: str | None = None) -> int:
        keep = _hash_token(except_token) if except_token else ""
        with self.db.connect() as conn:
            return conn.execute(
                "DELETE FROM sessions WHERE user_id = ? AND token_hash != ?", (user_id, keep)
            ).rowcount

    def purge_expired_sessions(self, now: datetime) -> int:
        with self.db.connect() as conn:
            return conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now.isoformat(),)).rowcount


def main(argv: list[str] | None = None, ask: Callable[[str], str] = getpass.getpass) -> int:
    parser = argparse.ArgumentParser(prog="python -m visuai_atelier.users")
    sub = parser.add_subparsers(dest="command", required=True)
    reset = sub.add_parser("reset-password", help="set a new password and end all sessions of a user")
    reset.add_argument("username")
    args = parser.parse_args(argv)

    from .clock import utcnow

    db = Database(load_settings().data_dir / "atelier.db")
    db.migrate()
    store = UserStore(db, utcnow)
    user = store.find_user(args.username)
    if user is None:
        print(f"unknown user: {args.username}", file=sys.stderr)
        return 1
    password = ask("New password: ")
    if password != ask("Repeat new password: "):
        print("the passwords do not match", file=sys.stderr)
        return 1
    try:
        store.set_password(user.id, password)
    except UserError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print(f"password changed; all sessions of {user.username} ended")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
