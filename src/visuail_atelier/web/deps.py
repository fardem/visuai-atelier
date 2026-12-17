"""Shared helpers for web routes: current language and page rendering."""

from functools import partial
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from ..i18n import SUPPORTED_LANGUAGES
from ..projects import NotFound, list_projects, project_dir

TEMPLATES = Jinja2Templates(directory=Path(__file__).parent / "templates")
STATIC_DIR = Path(__file__).parent / "static"
LANGUAGE_NAMES = {"en": "English", "de": "Deutsch", "tr": "Türkçe"}


def current_language(request: Request) -> str:
    lang = request.app.state.db.get_setting("ui.language")
    return lang if lang in SUPPORTED_LANGUAGES else request.app.state.settings.default_language


def current_project(request: Request) -> str | None:
    """The selected project, if its folder still exists."""
    name = request.app.state.db.get_setting("ui.current_project")
    if not name:
        return None
    try:
        project_dir(request.app.state.settings, name)
    except NotFound:
        return None
    return name


def render(request: Request, template: str, status_code: int = 200, **context: Any) -> HTMLResponse:
    lang = current_language(request)
    base_context = {
        "lang": lang,
        "t": partial(request.app.state.translator.t, lang),
        "language_names": LANGUAGE_NAMES,
        "projects": list_projects(request.app.state.settings),
        "current_project": current_project(request),
    }
    return TEMPLATES.TemplateResponse(request, template, base_context | context, status_code=status_code)
