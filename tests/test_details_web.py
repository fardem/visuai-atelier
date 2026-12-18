import pytest

from .test_generate_web import form, generate, png_bytes, wait_final, web  # noqa: F401


def test_details_of_a_result_show_prompt_and_actions(web):
    job_id = generate(web, prompt="F1 at the harbour")
    wait_final(web.app, job_id)
    [inbox] = [p for p in (web.project / "Inbox").iterdir() if p.suffix == ".png"]
    response = web.client.get("/projects/Film/details", params={"path": f"Inbox/{inbox.name}"})
    assert response.status_code == 200
    assert "F1 at the harbour" in response.text
    assert "gpt-image-2.6" in response.text
    assert f"/projects/Film/generate?from={job_id}" in response.text
    assert f'data-use-reference="Inbox/{inbox.name}"' in response.text
    assert f"/projects/Film/generate?ref=Inbox/{inbox.name}" in response.text
    assert "<html" not in response.text


def test_details_of_an_upload_have_no_job_link(web):
    response = web.client.get("/projects/Film/details", params={"path": "References/sheet.png"})
    assert response.status_code == 200
    assert "?from=" not in response.text
    assert "16 × 16" in response.text
    assert 'data-use-reference="References/sheet.png"' in response.text


@pytest.mark.parametrize("path", ["../x.png", "_meta/a.json", "_meta/a.png", "References/../../x.png",
                                  "References/missing.png", "References/sheet.txt", "", "/etc/passwd"])
def test_details_refuse_paths_outside(web, path):
    (web.project / "_meta").mkdir(exist_ok=True)
    (web.project / "_meta" / "a.png").write_bytes(png_bytes())
    assert web.client.get("/projects/Film/details", params={"path": path}).status_code == 404


def test_details_unknown_project(web):
    assert web.client.get("/projects/Nope/details", params={"path": "a.png"}).status_code == 404
