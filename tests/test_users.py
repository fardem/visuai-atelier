import re
import threading
import time
from datetime import timedelta

import pytest

from visuai_atelier import totp, users
from visuai_atelier.db import Database
from visuai_atelier.errors import UserError
from visuai_atelier.users import (
    SessionCheck,
    UserStore,
    hash_password,
    main,
    needs_rehash,
    verify_password,
)

PW = "correct-horse-42"


@pytest.fixture
def db(tmp_path) -> Database:
    database = Database(tmp_path / "t.db")
    database.migrate()
    return database


@pytest.fixture
def store(db, clock) -> UserStore:
    return UserStore(db, clock)


@pytest.mark.real_scrypt
def test_hash_round_trip():
    stored = hash_password(PW)
    assert stored.startswith("scrypt$65536$8$1$") and verify_password(PW, stored)
    assert not verify_password("wrong-horse-42", stored) and not verify_password("x", "broken")


def test_needs_rehash():
    assert not needs_rehash(hash_password(PW))
    assert needs_rehash("scrypt$16384$8$1$c2FsdA==$ZGlnZXN0") and needs_rehash("broken")


def stored_hash(store, name):
    with store.db.connect() as conn:
        return conn.execute("SELECT password_hash, password_changed_at FROM users WHERE username = ?", (name,)).fetchone()


def test_login_rehashes_an_old_hash(store, monkeypatch):
    monkeypatch.setattr(users, "SCRYPT_N", 2**9)
    user = store.create_user("faruk", PW)
    monkeypatch.setattr(users, "SCRYPT_N", 2**10)
    token = store.create_session(user.id, None, None)
    before = stored_hash(store, "faruk")
    assert before["password_hash"].startswith("scrypt$512$")
    assert store.authenticate("faruk", "wrong-horse-42") is None
    assert stored_hash(store, "faruk")["password_hash"] == before["password_hash"]
    assert store.authenticate("faruk", PW) == user
    after = stored_hash(store, "faruk")
    assert after["password_hash"].startswith("scrypt$1024$") and verify_password(PW, after["password_hash"])
    assert after["password_changed_at"] == before["password_changed_at"] and store.check_session(token) is not None


def test_scrypt_runs_at_most_two_at_once(monkeypatch):
    running, most = 0, 0
    lock = threading.Lock()
    real = users.hashlib.scrypt

    def slow_scrypt(*args, **kwargs):
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        time.sleep(0.05)
        with lock:
            running -= 1
        return real(*args, **kwargs)

    stored = hash_password(PW)
    monkeypatch.setattr(users.hashlib, "scrypt", slow_scrypt)
    threads = [threading.Thread(target=verify_password, args=(PW, stored)) for _ in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == 2


def test_password_is_normalized():
    assert verify_password("Pa\u0308sswort-123", hash_password("P\u00e4sswort-123"))


def test_create_and_authenticate_ignores_case(store):
    user = store.create_user("Faruk", PW)
    assert store.has_users() and store.find_user("FARUK") == user
    assert store.authenticate("faruk", PW) == user
    assert store.authenticate("faruk", "nope-nope-nope") is None and store.authenticate("ghost", "x") is None


@pytest.mark.parametrize("name", ["", "   ", "a b", "x" * 65, "tab\there"])
def test_bad_usernames(store, name):
    with pytest.raises(UserError) as exc:
        store.create_user(name, PW)
    assert exc.value.key == "account.error.username"


def test_duplicate_username(store):
    store.create_user("faruk", PW)
    for name in ("faruk", "FARUK"):
        with pytest.raises(UserError) as exc:
            store.create_user(name, PW)
        assert exc.value.key == "account.error.username_taken"


def test_short_password(store):
    with pytest.raises(UserError) as exc:
        store.create_user("faruk", "short")
    assert exc.value.key == "account.error.password_short" and exc.value.params == {"min": 10}
    user = store.create_user("faruk", PW)
    with pytest.raises(UserError) as exc:
        store.set_password(user.id, "short")
    assert exc.value.key == "account.error.password_short"


def test_session_lifecycle(store, clock):
    user = store.create_user("faruk", PW)
    token = store.create_session(user.id, "UA", "1.2.3.4")
    assert store.check_session(token) == SessionCheck(user, False)
    clock.advance(minutes=6)
    assert store.check_session(token).renewed is True
    clock.advance(minutes=1)
    assert store.check_session(token).renewed is False
    clock.advance(days=31)
    assert store.check_session(token) is None
    with store.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0
    assert store.check_session("unknown") is None


def test_token_is_not_stored(store, db):
    user = store.create_user("faruk", PW)
    token = store.create_session(user.id, "UA", "1.2.3.4")
    with db.connect() as conn:
        for row in conn.execute("SELECT * FROM sessions"):
            assert all(token not in str(value) for value in tuple(row))
        assert conn.execute("SELECT token_hash FROM sessions").fetchone()[0] != token


def test_end_session(store):
    user = store.create_user("faruk", PW)
    token = store.create_session(user.id, None, None)
    store.end_session(token)
    assert store.check_session(token) is None


def test_set_password_keeps_only_given_session(store):
    user = store.create_user("faruk", PW)
    keep = store.create_session(user.id, None, None)
    other = store.create_session(user.id, None, None)
    store.set_password(user.id, "another-pass-99", keep_token=keep)
    assert store.check_session(keep) is not None and store.check_session(other) is None
    assert store.authenticate("faruk", "another-pass-99") == user and store.authenticate("faruk", PW) is None
    store.set_password(user.id, PW)
    assert store.check_session(keep) is None


def test_end_all_sessions(store):
    user = store.create_user("faruk", PW)
    first = store.create_session(user.id, None, None)
    store.create_session(user.id, None, None)
    store.create_session(user.id, None, None)
    assert store.end_all_sessions(user.id, except_token=first) == 2
    assert store.end_all_sessions(user.id) == 1


def test_purge_expired_sessions(store, clock):
    user = store.create_user("faruk", PW)
    old = store.create_session(user.id, None, None)
    clock.advance(days=31)
    fresh = store.create_session(user.id, None, None)
    assert store.purge_expired_sessions(clock()) == 1
    assert store.check_session(old) is None and store.check_session(fresh) is not None


@pytest.fixture
def cli(monkeypatch, settings, clock):
    monkeypatch.setattr(users, "load_settings", lambda: settings)
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    return UserStore(database, clock)


def answers(*values):
    queue = list(values)
    return lambda prompt: queue.pop(0)


def test_reset_command(cli, capsys):
    user = cli.create_user("faruk", PW)
    token = cli.create_session(user.id, None, None)
    assert main(["reset-password", "faruk"], ask=answers("brand-new-pass-1", "brand-new-pass-1")) == 0
    assert "password changed; all sessions of faruk ended" in capsys.readouterr().out
    assert cli.check_session(token) is None and cli.authenticate("faruk", "brand-new-pass-1") == user


@pytest.mark.parametrize(
    ("name", "first", "second"),
    [("faruk", "brand-new-pass-1", "different-pass-2"), ("faruk", "short", "short"), ("ghost", "brand-new-pass-1", "brand-new-pass-1")],
)
def test_reset_command_refuses_mismatch_short_unknown(cli, capsys, name, first, second):
    cli.create_user("faruk", PW)
    assert main(["reset-password", name], ask=answers(first, second)) == 1
    captured = capsys.readouterr()
    assert captured.err and first not in captured.err + captured.out
    assert cli.authenticate("faruk", PW) is not None


# --- two-factor sign-in ---------------------------------------------------------------

RECOVERY = re.compile(r"[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}")


def app_code(secret, clock, steps=0):
    return totp.code_at(secret, totp.step_of(clock()) + steps)


@pytest.fixture
def two_factor_user(store, clock):
    """A user with two-factor sign-in on; returns (user, secret, recovery codes)."""
    user = store.create_user("faruk", PW)
    secret = store.start_two_factor(user.id)
    codes = store.enable_two_factor(user.id, app_code(secret, clock))
    return user, secret, codes


def test_two_factor_setup_and_enable(store, clock):
    user = store.create_user("faruk", PW)
    assert store.two_factor(user.id) == users.TwoFactor(None, None, 0) and not store.has_two_factor(user.id)
    secret = store.start_two_factor(user.id)
    assert store.two_factor(user.id).pending == secret and not store.has_two_factor(user.id)
    assert store.enable_two_factor(user.id, "000000" if app_code(secret, clock) != "000000" else "111111") is None
    assert not store.has_two_factor(user.id)
    codes = store.enable_two_factor(user.id, app_code(secret, clock))
    assert len(codes) == 10 == len(set(codes)) and all(RECOVERY.fullmatch(code) for code in codes)
    assert store.two_factor(user.id) == users.TwoFactor(clock().isoformat(), None, 10)
    assert store.has_two_factor(user.id) and store.two_factor(user.id).enabled


def test_enable_without_setup_is_refused(store, clock):
    user = store.create_user("faruk", PW)
    assert store.enable_two_factor(user.id, "123456") is None


def test_new_setup_replaces_the_pending_key(store, clock):
    user = store.create_user("faruk", PW)
    first = store.start_two_factor(user.id)
    second = store.start_two_factor(user.id)
    assert first != second
    assert store.enable_two_factor(user.id, app_code(first, clock)) is None or app_code(first, clock) == app_code(second, clock)
    store.cancel_two_factor_setup(user.id)
    assert store.two_factor(user.id).pending is None
    assert store.enable_two_factor(user.id, app_code(second, clock)) is None


def test_app_code_works_once(store, clock, two_factor_user):
    user, secret, _ = two_factor_user
    assert not store.check_second_factor(user.id, app_code(secret, clock))  # used to switch it on
    clock.advance(seconds=30)
    assert store.check_second_factor(user.id, app_code(secret, clock))
    assert not store.check_second_factor(user.id, app_code(secret, clock))


def test_older_step_is_refused_after_a_newer_one(store, clock, two_factor_user):
    user, secret, _ = two_factor_user
    clock.advance(seconds=60)
    assert store.check_second_factor(user.id, app_code(secret, clock, steps=1))
    assert not store.check_second_factor(user.id, app_code(secret, clock))


def test_recovery_code_works_once(store, two_factor_user):
    user, _, codes = two_factor_user
    assert store.check_second_factor(user.id, codes[0])
    assert store.two_factor(user.id).recovery_left == 9
    assert not store.check_second_factor(user.id, codes[0])
    assert store.check_second_factor(user.id, f" {codes[1].replace('-', '').lower()} ")
    assert not store.check_second_factor(user.id, "ABCD-EFGH") and not store.check_second_factor(user.id, "")


def test_recovery_codes_are_not_stored(store, db, two_factor_user):
    _, _, codes = two_factor_user
    with db.connect() as conn:
        stored = [row["code_hash"] for row in conn.execute("SELECT code_hash FROM recovery_codes")]
    assert len(stored) == 10 and not any(code.replace("-", "") in value for value in stored for code in codes)


def test_new_recovery_codes_replace_the_old_ones(store, two_factor_user):
    user, _, old = two_factor_user
    new = store.new_recovery_codes(user.id)
    assert len(new) == 10 and not set(new) & set(old)
    assert not store.check_second_factor(user.id, old[0]) and store.check_second_factor(user.id, new[0])


def test_disable_two_factor(store, clock, two_factor_user):
    user, secret, codes = two_factor_user
    store.disable_two_factor(user.id)
    assert store.two_factor(user.id) == users.TwoFactor(None, None, 0) and not store.has_two_factor(user.id)
    clock.advance(seconds=30)
    assert not store.check_second_factor(user.id, app_code(secret, clock))
    assert not store.check_second_factor(user.id, codes[0])


def test_second_factor_without_two_factor_is_refused(store):
    user = store.create_user("faruk", PW)
    assert not store.check_second_factor(user.id, "123456")


def test_disable_2fa_command(cli, clock, capsys):
    user = cli.create_user("faruk", PW)
    secret = cli.start_two_factor(user.id)
    cli.enable_two_factor(user.id, app_code(secret, clock))
    assert main(["disable-2fa", "faruk"]) == 0
    assert "two-factor sign-in of faruk switched off" in capsys.readouterr().out
    assert not cli.has_two_factor(user.id)
    assert main(["disable-2fa", "ghost"]) == 1
    assert "unknown user: ghost" in capsys.readouterr().err


def test_enable_fails_if_the_setup_ends_meanwhile(store, clock, monkeypatch):
    user = store.create_user("faruk", PW)
    secret = store.start_two_factor(user.id)
    real = totp.matching_step

    def cancel_first(*args, **kwargs):
        store.cancel_two_factor_setup(user.id)
        return real(*args, **kwargs)

    monkeypatch.setattr(totp, "matching_step", cancel_first)
    assert store.enable_two_factor(user.id, app_code(secret, clock)) is None
    assert store.two_factor(user.id) == users.TwoFactor(None, None, 0)


def test_rehash_keeps_a_password_set_meanwhile(store, monkeypatch):
    monkeypatch.setattr(users, "SCRYPT_N", 2**9)
    user = store.create_user("faruk", PW)
    monkeypatch.setattr(users, "SCRYPT_N", 2**10)
    real = users.needs_rehash

    def change_first(stored):
        store.set_password(user.id, "another-pass-99")
        return real(stored)

    monkeypatch.setattr(users, "needs_rehash", change_first)
    store.authenticate("faruk", PW)
    monkeypatch.setattr(users, "needs_rehash", real)
    assert store.authenticate("faruk", "another-pass-99") == user and store.authenticate("faruk", PW) is None
