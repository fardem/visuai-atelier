"""Static files carry the version in their URL, so a caching proxy (NPMplus) serves the new file after an update."""

import re
from pathlib import Path

from visuai_atelier import __version__

TEMPLATES = Path(__file__).parent.parent / "src" / "visuai_atelier" / "web" / "templates"


def test_templates_link_static_files_only_through_the_helper():
    for template in TEMPLATES.glob("*.html"):
        assert "/static/" not in template.read_text("utf-8"), template.name


def test_page_links_static_files_with_version(client):
    html = client.get("/").text
    links = re.findall(r'(?:href|src)="(/static/[^"]+)"', html)
    assert f"/static/app.css?v={__version__}" in links
    assert f"/static/htmx.min.js?v={__version__}" in links
    assert f"/static/confirm.js?v={__version__}" in links
    assert all(link.endswith(f"?v={__version__}") for link in links), links


def test_versioned_static_file_is_served(client):
    response = client.get(f"/static/app.css?v={__version__}")
    assert response.status_code == 200
    assert "tile-tools" in response.text
