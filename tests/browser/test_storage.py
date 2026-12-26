"""Storage folders in the gallery."""

import pytest
from playwright.sync_api import expect

from ..test_gallery_actions import listing
from .test_upload import DROP

pytestmark = pytest.mark.browser


def test_dropped_audio_lands_in_the_open_storage_folder(page, studio, problems):
    studio.app.state.db.set_setting("ui.storage_folders", {"Extras": ["audio"]})
    (studio.project / "Extras" / "Ton").mkdir(parents=True)
    page.goto("/projects/Film/gallery?path=Extras/Ton")
    page.evaluate(DROP, ["Take 1.wav", list(b"RIFF")])
    expect(page.locator("body")).to_contain_text("Files uploaded: 1.")
    assert listing(studio.project / "Extras" / "Ton") == ["Take 1.wav"]
    page.evaluate(DROP, ["notes.txt", list(b"x")])
    expect(page.locator("body")).to_contain_text("notes.txt does not fit into this folder. It takes: Audio.")
    assert any("400" in problem for problem in problems)
    problems.clear()
    assert listing(studio.project / "Extras" / "Ton") == ["Take 1.wav"]
