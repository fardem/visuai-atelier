"""Shared helpers for web routes: current language and page rendering."""

from functools import partial
from pathlib import Path
from typing import Any

from urllib.parse import urlsplit

from fastapi import Request, Response
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .. import __version__
from ..i18n import SUPPORTED_LANGUAGES
from ..projects import NotFound, list_projects, project_dir

TEMPLATES = Jinja2Templates(directory=Path(__file__).parent / "templates")
USD_PER_CREDIT = 0.001  # reAPI: 1 credit = 0.001 USD (docs/concept.md §7)


def usd(credits: int, digits: int = 3) -> str:
    return f"${credits * USD_PER_CREDIT:.{digits}f}"


TEMPLATES.env.filters["usd"] = usd


def static_url(path: str) -> str:
    """URL of a file in static/, with the version: after an update a caching proxy (e.g. NPMplus) sees a new URL."""
    return f"/static/{path}?v={__version__}"


TEMPLATES.env.globals["static"] = static_url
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
        "version": __version__,
        "user": getattr(request.state, "user", None),
    }
    return TEMPLATES.TemplateResponse(request, template, base_context | context, status_code=status_code)


SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


async def same_origin_middleware(request: Request, call_next):
    """Refuse state-changing requests that a browser sent from another site.

    The session cookie (SameSite=Lax) already blocks most of them; this also
    covers sibling subdomains, which count as the same site for cookies.
    Generating costs money, so every POST must come from the Atelier's own pages.
    """
    if request.method not in SAFE_METHODS:
        fetch_site = request.headers.get("sec-fetch-site")
        origin = request.headers.get("origin")
        own = {_origin(request.app.state.settings.public_base_url), f"{request.url.scheme}://{request.url.netloc}"}
        if (fetch_site is not None and fetch_site not in ("same-origin", "none")) or (
            origin is not None and origin not in own
        ):
            return Response(status_code=403, content=b"cross-site request refused", media_type="text/plain")
    return await call_next(request)
