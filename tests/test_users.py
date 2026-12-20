import threading
import time

import pytest

from visuai_atelier import users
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

