"""App users, login sessions and the two-factor sign-in.

Passwords are hashed with scrypt; of a session token and a recovery code only the SHA-256 is stored, so a copy
of the database cannot be used to log in. `python -m visuai_atelier.users reset-password <name>` sets a new
password, `disable-2fa <name>` switches the two-factor sign-in off.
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

from . import totp
from .clock import Clock
from .config import load_settings
from .db import Database
from .errors import UserError

MIN_PASSWORD_LENGTH = 10
MAX_USERNAME_LENGTH = 64
RECOVERY_CODES = 10
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I: setup and recovery codes are typed by hand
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


def readable_code() -> str:
    """Eight random characters of CODE_ALPHABET, shown as XXXX-XXXX."""
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


def normalize_code(value: str) -> str:
    """Spaces, hyphens and case do not matter in a readable code."""
    return value.replace(" ", "").replace("-", "").upper()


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


@dataclass(frozen=True)
class TwoFactor:
    enabled_at: str | None
    pending: str | None  # the key of a setup that is not confirmed yet
    recovery_left: int

    @property
    def enabled(self) -> bool:
        return self.enabled_at is not None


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
            with self.db.connect() as conn:  # a password set in the meantime stays
                conn.execute(
                    "UPDATE users SET password_hash = ? WHERE id = ? AND password_hash = ?",
                    (hash_password(password), row["id"], row["password_hash"]),
                )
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

    def two_factor(self, user_id: int) -> TwoFactor:
        with self.db.connect() as conn:
            row = conn.execute("SELECT totp_enabled_at, totp_pending FROM users WHERE id = ?", (user_id,)).fetchone()
            left = conn.execute("SELECT COUNT(*) FROM recovery_codes WHERE user_id = ?", (user_id,)).fetchone()[0]
        return TwoFactor(row["totp_enabled_at"], row["totp_pending"], left)

    def has_two_factor(self, user_id: int) -> bool:
        return self.two_factor(user_id).enabled

    def start_two_factor(self, user_id: int) -> str:
        """A new key, kept as pending until enable_two_factor confirms it."""
        secret = totp.new_secret()
        with self.db.connect() as conn:
            conn.execute("UPDATE users SET totp_pending = ? WHERE id = ?", (secret, user_id))
        return secret

    def cancel_two_factor_setup(self, user_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute("UPDATE users SET totp_pending = NULL WHERE id = ?", (user_id,))

    def enable_two_factor(self, user_id: int, code: str) -> list[str] | None:
        """Switch on with the pending key if `code` matches it; returns the new recovery codes."""
        with self.db.connect() as conn:
            pending = conn.execute("SELECT totp_pending FROM users WHERE id = ?", (user_id,)).fetchone()[0]
        step = totp.matching_step(pending, code, self.clock(), after_step=0) if pending else None
        if step is None:
            return None
        with self.db.connect() as conn:  # only the key the code was checked against, if no new setup replaced it
            switched_on = conn.execute(
                "UPDATE users SET totp_secret = ?, totp_pending = NULL, totp_last_step = ?, totp_enabled_at = ? "
                "WHERE id = ? AND totp_pending = ?",
                (pending, step, self.clock().isoformat(), user_id, pending),
            ).rowcount == 1
        return self.new_recovery_codes(user_id) if switched_on else None

    def new_recovery_codes(self, user_id: int) -> list[str]:
        """RECOVERY_CODES new codes; the earlier ones stop working."""
        codes = [readable_code() for _ in range(RECOVERY_CODES)]
        with self.db.connect() as conn:
            conn.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))
            conn.executemany(
                "INSERT INTO recovery_codes (user_id, code_hash) VALUES (?, ?)",
                [(user_id, _hash_token(normalize_code(code))) for code in codes],
            )
        return codes

    def disable_two_factor(self, user_id: int) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE users SET totp_secret = NULL, totp_pending = NULL, totp_last_step = 0, totp_enabled_at = NULL "
                "WHERE id = ?",
                (user_id,),
            )
            conn.execute("DELETE FROM recovery_codes WHERE user_id = ?", (user_id,))

    def check_second_factor(self, user_id: int, code: str) -> bool:
        """True for a code from the app not used before, or for a recovery code, which is used up by this."""
        with self.db.connect() as conn:
            row = conn.execute("SELECT totp_secret, totp_last_step FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None or row["totp_secret"] is None:
                return False
            step = totp.matching_step(row["totp_secret"], code, self.clock(), row["totp_last_step"])
            if step is not None:
                # the condition makes two requests with the same code count once
                return conn.execute(
                    "UPDATE users SET totp_last_step = ? WHERE id = ? AND totp_last_step < ?", (step, user_id, step)
                ).rowcount == 1
            return conn.execute(
                "DELETE FROM recovery_codes WHERE user_id = ? AND code_hash = ?",
                (user_id, _hash_token(normalize_code(code))),
            ).rowcount == 1


def main(argv: list[str] | None = None, ask: Callable[[str], str] = getpass.getpass) -> int:
    parser = argparse.ArgumentParser(prog="python -m visuai_atelier.users")
    sub = parser.add_subparsers(dest="command", required=True)
    reset = sub.add_parser("reset-password", help="set a new password and end all sessions of a user")
    reset.add_argument("username")
    disable = sub.add_parser("disable-2fa", help="switch off the two-factor sign-in of a user")
    disable.add_argument("username")
    args = parser.parse_args(argv)

    from .clock import utcnow

    db = Database(load_settings().data_dir / "atelier.db")
    db.migrate()
    store = UserStore(db, utcnow)
    user = store.find_user(args.username)
    if user is None:
        print(f"unknown user: {args.username}", file=sys.stderr)
        return 1
    if args.command == "disable-2fa":
        store.disable_two_factor(user.id)
        print(f"two-factor sign-in of {user.username} switched off")
        return 0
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
