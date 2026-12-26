import logging

import pytest

from visuai_atelier.logs import start_logging
from visuai_atelier.main import create_app

OWN = logging.getLogger("visuai_atelier")
ACCESS = logging.getLogger("uvicorn.access")


@pytest.fixture(autouse=True)
def logging_as_before():
    """The handler would keep the stderr of this test."""
    level, handlers, filters = OWN.level, list(OWN.handlers), list(ACCESS.filters)
    yield
    OWN.setLevel(level)
    OWN.handlers[:], ACCESS.filters[:] = handlers, filters


def test_own_messages_reach_the_log(capsys):
    start_logging()
    logging.getLogger("visuai_atelier.jobs").info("job %s: submitted", "a1")
    logging.getLogger("visuai_atelier.auth").warning('login failed ip=%s user="%s"', "203.0.113.9", "admin")
    assert capsys.readouterr().err.splitlines() == ["job a1: submitted", 'login failed ip=203.0.113.9 user="admin"']


def test_healthz_is_left_out_of_the_access_log(caplog):
    start_logging()
    with caplog.at_level(logging.INFO, logger=ACCESS.name):
        for path in ("/healthz", "/projects", "/webtemp/abc/ref-01.png"):
            ACCESS.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", path, "1.1", 200)  # as uvicorn writes it
    assert [record.args[2] for record in caplog.records] == ["/projects", "/webtemp/abc/ref-01.png"]


def test_only_a_start_from_the_environment_sets_up_the_log(settings, clock, monkeypatch):
    create_app(settings, clock)
    assert OWN.handlers == []
    for name in ("base_dir", "data_dir", "public_base_url"):
        monkeypatch.setenv(name.upper(), str(getattr(settings, name)))
    create_app()
    assert len(OWN.handlers) == 1
