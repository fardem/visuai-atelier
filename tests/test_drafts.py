"""Drafts of the Generate page: which save the server takes, and the routes for drafts.js."""

import json

import pytest

from visuai_atelier import drafts as drafts_module
from visuai_atelier import project_use
from visuai_atelier.drafts import MAX_DRAFT_CHARS, Draft, Drafts
from visuai_atelier.project_rename import PENDING

from .conftest import TEST_USER
from .test_file_access import access  # noqa: F401
from .test_generate_web import web  # noqa: F401

URL = "/projects/Film/drafts/image"


@pytest.fixture
def save(web):
    """save(text, base, **pages): the first page writes; returns whether it was taken, and what is stored then."""
    store = web.app.state.drafts
    user = web.app.state.users.find_user(TEST_USER).id

    def call(text: str, base: int, **pages: int) -> tuple[bool, int, str]:
        done, draft = store.save(user, "Film", "image", base, next(iter(pages)), pages, {"prompt": text})
        assert store.get(user, "Film", "image") == draft
        return done, draft.version, draft.content["prompt"]

    return call


def test_each_change_gets_the_next_version(save):
    assert save("a", 0, pc=1) == (True, 1, "a")
    assert save("ab", 1, pc=2) == (True, 2, "ab")
    assert save("abc", 2, phone=1) == (True, 3, "abc")


def test_a_change_of_an_older_version_is_refused(save):
    save("a", 0, pc=1)
    save("ab", 1, phone=1)
    assert save("a!", 1, pc=2) == (False, 2, "ab")
    assert save("new", 0, tablet=1) == (False, 2, "ab")


def test_the_same_text_is_no_conflict_and_no_new_version(save):
    save("a", 0, pc=1)
    assert save("a", 0, phone=1) == (True, 1, "a")
    assert save("ab", 1, pc=2) == (True, 2, "ab")


def test_a_page_goes_on_after_a_save_whose_answer_was_lost(save):
    save("a", 0, pc=1)
    assert save("ab", 0, pc=2) == (True, 2, "ab")


def test_a_page_goes_on_with_a_change_taken_over_from_another(save):
    save("a", 0, pc=2)
    assert save("ab", 0, reloaded=1, pc=1) == (False, 1, "a")  # the page has gone on since
    assert save("ab", 0, reloaded=1, pc=2) == (True, 2, "ab")


def test_a_save_that_arrives_after_a_later_one_is_refused(save):
    save("a", 0, pc=1)
    assert save("abc", 1, pc=3) == (True, 2, "abc")
    assert save("ab", 1, pc=2) == (False, 2, "abc")
    assert save("abc", 1, pc=4) == (True, 2, "abc")  # the text of version 2 again
    assert save("ab", 2, pc=2) == (False, 2, "abc")


def test_the_draft_names_the_changes_in_it(web, save):
    save("a", 0, old=1)
    save("ab", 1, pc=1, old=3)
    save("abc", 2, phone=1)
    assert web.client.get(URL).json() == {"version": 3, "draft": {"prompt": "abc"}, "page": "phone",
                                          "pages": {"old": 3, "pc": 1, "phone": 1}}


def test_the_oldest_pages_are_forgotten(web, save, monkeypatch):
    monkeypatch.setattr(drafts_module, "KEPT_PAGES", 2)
    save("a", 0, first=1)
    save("ab", 1, second=1)
    save("abc", 2, first=2)
    save("abcd", 3, third=1)
    assert list(web.client.get(URL).json()["pages"]) == ["first", "third"]


def test_each_user_project_and_kind_has_its_own_draft(db_drafts):
    store, (one, two) = db_drafts
    for number, key in enumerate([(one, "Film", "image"), (one, "Film", "video"), (one, "Other", "image"),
                                  (two, "Film", "image")]):
        assert store.get(*key) is None
        assert store.save(*key, 0, "pc", {"pc": 1}, {"prompt": str(number)})[0]
    assert store.get(one, "Film", "image") == Draft(1, {"prompt": "0"}, "pc", {"pc": 1})
    assert store.get(two, "Film", "image").content == {"prompt": "3"}


@pytest.fixture
def db_drafts(web):
    users = web.app.state.users
    return Drafts(web.app.state.db), (users.find_user(TEST_USER).id, users.create_user("second", "correct-horse-42").id)


def post(web, url=URL, **changes):
    return web.client.post(url, json={"page": "pc", "pages": {"pc": 1}, "base": 0, "draft": {"prompt": "a"}} | changes)


def test_the_routes(web):
    assert web.client.get(URL).json() is None
    assert post(web).json() == {"version": 1}
    assert web.client.get("/projects/Film/drafts/video").json() is None
    refused = post(web, page="phone", pages={"phone": 1}, draft={"prompt": "b"})
    assert refused.status_code == 409
    assert refused.json() == web.client.get(URL).json() == {
        "version": 1, "draft": {"prompt": "a"}, "page": "pc", "pages": {"pc": 1}}


def draft_data(web, project: str, mode: str = "image") -> dict:
    page = web.client.get(f"/projects/{project}/generate?mode={mode}").text
    start = page.index('id="draft-data">') + len('id="draft-data">')
    return json.loads(page[start:page.index("</script>", start)])


def test_the_draft_stands_in_the_page_of_its_kind(web):
    post(web, draft={"prompt": "</script> ümit"})
    user = web.app.state.users.find_user(TEST_USER).id
    assert draft_data(web, "Film") == {"user": user, "former": [], "stored": web.client.get(URL).json()}
    assert draft_data(web, "Film", "video") == {"user": user, "former": [], "stored": None}


@pytest.mark.parametrize("changes", [
    {"page": ""}, {"page": 1}, {"page": "x" * 41}, {"page": "phone"}, {"pages": {}}, {"pages": {"pc": "1"}},
    {"pages": {"pc": 1.5}}, {"base": None}, {"base": "0"}, {"draft": []}, {"draft": None}])
def test_a_save_that_does_not_come_from_the_page_is_refused(web, changes):
    assert post(web, **changes).status_code == 422
    assert web.client.get(URL).json() is None


def test_unknown_names_and_long_drafts_are_refused(web):
    assert web.client.post(URL, content=b"{").status_code == 422
    for url in ("/projects/Film/drafts/audio", "/projects/_meta/drafts/image"):
        assert web.client.get(url).status_code == post(web, url).status_code == 404
    assert post(web, draft={"prompt": "x" * MAX_DRAFT_CHARS}).status_code == 413
    assert post(web, draft={"prompt": "x" * 32_000}).status_code == 200


def test_half_an_emoji_is_kept(web):
    body = r'{"page": "pc", "pages": {"pc": 1}, "base": 0, "draft": {"prompt": "\ud83d"}}'
    headers = {"content-type": "application/json"}
    assert web.client.post(URL, content=body, headers=headers).status_code == 200
    assert web.client.get(URL).content.endswith(rb'"\ud83d"}, "page": "pc", "pages": {"pc": 1}}')
    assert web.client.get("/projects/Film/generate").status_code == 200


def test_an_open_page_saves_its_draft_under_the_new_name(web):
    post(web)
    web.client.post("/projects/Film/rename", data={"new_name": "Kino"})
    assert post(web, base=1, pages={"pc": 2}, draft={"prompt": "ab"}).json() == {"version": 2}
    assert web.client.get(URL).json() == web.client.get("/projects/Kino/drafts/image").json() == {
        "version": 2, "draft": {"prompt": "ab"}, "page": "pc", "pages": {"pc": 2}}
    with web.app.state.db.connect() as conn:
        assert [row["project"] for row in conn.execute("SELECT project FROM drafts")] == ["Kino"]


def test_the_page_names_the_former_names_for_the_drafts_in_the_browser(web):
    for old, new in (("Film", "Kino"), ("Kino", "Drama")):
        web.client.post(f"/projects/{old}/rename", data={"new_name": new})
    assert sorted(draft_data(web, "Drama")["former"]) == ["Film", "Kino"]
    (web.settings.base_dir / "Film").mkdir()  # its drafts are those of another project now
    assert draft_data(web, "Drama")["former"] == ["Kino"] and draft_data(web, "Film")["former"] == []


def test_a_draft_is_saved_before_or_after_a_rename(web, monkeypatch):
    save, held = web.app.state.drafts.save, []

    def watched(*args):
        held.append(project_use._running)
        return save(*args)

    monkeypatch.setattr(web.app.state.drafts, "save", watched)
    assert post(web).json() == {"version": 1} and held == [1]


def test_an_empty_mount_point_takes_no_draft_under_the_old_name(web, tmp_path):
    """The page keeps its copy in the browser until a save succeeds."""
    web.client.post("/projects/Film/rename", data={"new_name": "Kino"})
    base = web.settings.base_dir
    base.rename(tmp_path / "away")
    base.mkdir()
    assert post(web).status_code == 503
    base.rmdir()
    (tmp_path / "away").rename(base)
    with web.app.state.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM drafts").fetchone()[0] == 0
    assert post(web).json() == {"version": 1}


def test_no_draft_is_saved_while_a_rename_is_not_finished(web, monkeypatch):
    """The draft that the rename brings along would take its place."""
    db = web.app.state.db
    post(web, draft={"prompt": "Night."})
    db.set_setting(PENDING, ["Film", "Kino", "Kino-12345678"])
    web.project.rename(web.settings.base_dir / "Kino")
    monkeypatch.setattr(project_use, "WAIT_SECONDS", 0.05)
    kino = "/projects/Kino/drafts/image"
    with project_use.project_in_use():
        assert post(web, kino, page="phone", pages={"phone": 1}).status_code == 503
    refused = post(web, kino, page="phone", pages={"phone": 1})
    assert refused.status_code == 409 and refused.json()["draft"] == {"prompt": "Night."}


def test_signed_out_nothing_is_read_or_stored(web):
    web.client.cookies.clear()
    headers = {"accept": "application/json"}
    assert web.client.get(URL, headers=headers).status_code == 401
    assert web.client.post(URL, headers=headers, json={}).status_code == 401


def test_the_drafts_of_a_user_go_with_the_user(web):
    post(web)
    with web.app.state.db.connect() as conn:
        conn.execute("DELETE FROM users")
        assert conn.execute("SELECT COUNT(*) FROM drafts").fetchone()[0] == 0


def test_the_share_is_left_alone(access):
    assert access(URL).total() == 0
