"""Shared helpers for web routes: current language, page rendering and JSON answers to scripts."""

import json
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from urllib.parse import urlsplit

from fastapi import Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from jinja2 import pass_context
from jinja2.runtime import Context
from markupsafe import Markup

from .. import __version__
from ..clips import clock_text
from ..fileops import rename_limit
from ..gallery import is_video_name, split_name
from ..i18n import SUPPORTED_LANGUAGES
from ..inbox import count_inbox
from ..jobs import ACTIVE, job_seconds
from ..paging import page_numbers
from ..projects import NotFound, check_share, list_projects, project_dir
from ..prompt_text import MAX_ROLE_CHARS, MAX_TEXT_CHARS
from ..service_choice import is_active
from ..services import MICROS_PER_USD, SERVICES, has_channels, service_label
from ..storage import opens_as

TEMPLATES = Jinja2Templates(directory=Path(__file__).parent / "templates")
TEMPLATES.env.policies["json.dumps_kwargs"] = {"sort_keys": False}  # entries.js shows the settings in their order


def usable_services(app) -> list[str]:
    """The services that take new jobs: switched on and with a key."""
    state = app.state
    return [key for key in SERVICES if state.jobs.clients.get(key) is not None and is_active(state.db, key)]


def usd(micros: int, digits: int = 3) -> str:
    """Micro-USD, the unit of the database, as dollars."""
    return f"${micros / MICROS_PER_USD:.{digits}f}"


def grouped(number: float) -> str:
    """Digits in groups of three with a narrow no-break space ("32 000"), the same in every language."""
    return f"{number:,}".replace(",", "\u202f")


def credit_count(credits: float) -> str:
    """At most two decimals, as kie.ai charges fractions of a credit."""
    return grouped(round(credits, 2)).removesuffix(".0")


DECIMAL_COMMA_LANGUAGES = frozenset({"de", "tr"})


def file_size(size: int, lang: str) -> str:
    """Bytes below 1 KB, else KB, MB or GB, 1024-based as in Windows Explorer, with one decimal; a no-break space keeps
    number and unit in one line."""
    if size < 1024:
        return f"{size}\u00a0B"
    value = float(size)
    for unit in ("KB", "MB", "GB"):
        value /= 1024
        if round(value, 1) < 1024:
            break
    text = f"{value:.1f}\u00a0{unit}"
    return text.replace(".", ",") if lang in DECIMAL_COMMA_LANGUAGES else text


def file_date(mtime: float) -> str:
    """Date and time of a file in UTC, to the minute."""
    return datetime.fromtimestamp(mtime, UTC).strftime("%Y-%m-%d %H:%M")


def seconds(value: float, lang: str) -> str:
    """Seconds with one decimal; for the length of a clip and a place in it."""
    text = f"{value:.1f}"
    return text.replace(".", ",") if lang in DECIMAL_COMMA_LANGUAGES else text


def frame_rate(value: float, lang: str) -> str:
    """Frames per second with at most three decimals: 24, 23.976, 29.97."""
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text.replace(".", ",") if lang in DECIMAL_COMMA_LANGUAGES else text


def option_text(t: Callable[..., str], name: str, value: object) -> str:
    """A model setting's value as the service names it; only the kind of input has a translation."""
    return t(f"generate.inputs_{value}") if name == "inputs" else str(value)


def duration_text(seconds: float) -> str:
    """How long a job took: 0:42, 12:05, from an hour on 1:02:03."""
    minutes, rest = divmod(max(int(seconds), 0), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}" if hours else f"{minutes}:{rest:02d}"


@pass_context
def job_time(context: Context, job: dict[str, Any]) -> str:
    """duration_text of a job row; "" if its end is unknown."""
    seconds = job_seconds(job, context["request"].app.state.clock())
    return "" if seconds is None else duration_text(seconds)


@pass_context
def job_time_text(context: Context, job: dict[str, Any]) -> str:
    """job_time as a phrase that fits the status: "took 2:53", "failed after 0:14"."""
    time = job_time(context, job)
    phase = "running" if job["status"] in ACTIVE else job["status"]
    return context["t"](f"job.time.{phase}", time=time) if time else ""


def own_texts(t: Callable[..., str], message_json: str | None) -> list[str]:
    """The sentences of jobs.own_message in the language of the page: the message, then what is behind it."""
    texts = []
    message = json.loads(message_json) if message_json else None
    while message:
        cause = message.pop("cause", None)
        texts.append(t(message.pop("key"), **message))
        message = cause
    return texts


@pass_context
def job_message(context: Context, job: dict[str, Any]) -> str:
    """All that is known about the end of a job row in one line; "" without a message."""
    return " · ".join(filter(None, (*own_texts(context["t"], job["message_json"]), job["error_message"])))


def service_and_channel(service: str, channel: str) -> str:
    """`kie.ai`, or `reAPI (adobe)`: the channel decides the price where a service has some."""
    label = service_label(service)
    return f"{label} ({channel})" if has_channels(service) else label


TEMPLATES.env.globals["job_message"] = job_message
TEMPLATES.env.globals["own_texts"] = own_texts
TEMPLATES.env.globals["job_time"] = job_time
TEMPLATES.env.globals["job_time_text"] = job_time_text
TEMPLATES.env.globals["service_and_channel"] = service_and_channel
TEMPLATES.env.filters["seconds"] = seconds
TEMPLATES.env.filters["frame_rate"] = frame_rate
TEMPLATES.env.globals["option_text"] = option_text
TEMPLATES.env.globals["has_channels"] = has_channels
TEMPLATES.env.globals["services"] = SERVICES
TEMPLATES.env.filters["usd"] = usd
TEMPLATES.env.filters["grouped"] = grouped
TEMPLATES.env.filters["credit_count"] = credit_count
TEMPLATES.env.filters["service_label"] = service_label
TEMPLATES.env.filters["file_size"] = file_size
TEMPLATES.env.filters["file_date"] = file_date
TEMPLATES.env.globals["split_name"] = split_name
TEMPLATES.env.globals["opens_as"] = opens_as


def static_url(path: str) -> str:
    """URL of a file in static/, with the version: after an update a caching proxy (e.g. NPMplus) sees a new URL."""
    return f"/static/{path}?v={__version__}"


TEMPLATES.env.globals["static"] = static_url
TEMPLATES.env.globals["page_numbers"] = page_numbers
TEMPLATES.env.globals["rename_limit"] = rename_limit
TEMPLATES.env.globals["max_role_chars"] = MAX_ROLE_CHARS
TEMPLATES.env.globals["max_text_chars"] = MAX_TEXT_CHARS
STATIC_DIR = Path(__file__).parent / "static"
LANGUAGE_NAMES = {"en": "English", "de": "Deutsch", "tr": "Türkçe"}


@pass_context
def clip_mark(context: Context, project: str, rel: str) -> str:
    """Play sign and length on the tile of a clip; nothing on an image."""
    if not is_video_name(rel):
        return ""
    state = context["request"].app.state
    facts = state.jobs.clips.facts(project_dir(state.settings, project) / rel)
    length = f" {clock_text(facts.duration)}" if facts else ""
    return Markup('<span class="clip-mark mono" aria-hidden="true">▶{}</span>').format(length)


TEMPLATES.env.globals["clip_mark"] = clip_mark


def current_language(request: Request) -> str:
    lang = request.app.state.db.get_setting("ui.language")
    return lang if lang in SUPPORTED_LANGUAGES else request.app.state.settings.default_language


def current_project(request: Request) -> str | None:
    """The selected project, if its folder exists."""
    name = request.app.state.db.get_setting("ui.current_project")
    if not name:
        return None
    try:
        project_dir(request.app.state.settings, name)
    except NotFound:
        return None
    return name


NAV_BY_PROJECT_PAGE = {"generate": "generate", "inbox": "inbox", "gallery": "gallery", "trash": "gallery",
                       "jobs": "jobs", "costs": "jobs"}


def active_nav(path: str) -> str | None:
    """The navigation point to mark as the current page, or None."""
    parts = path.strip("/").split("/")
    if parts == ["projects"]:
        return "projects"
    if parts[0] == "settings":
        return "settings"
    if parts[0] == "jobs" and len(parts) > 1 or parts == ["costs"]:
        return "jobs"
    if parts[0] == "projects" and len(parts) == 3:
        return NAV_BY_PROJECT_PAGE.get(parts[2])
    return None


def inbox_count(request: Request, project: str | None) -> int:
    """Results of the project waiting in the inbox; 0 without a project."""
    return 0 if project is None else count_inbox(request.app.state.db, project)


def chip_page(path: str) -> str:
    """The page that choosing another project in the project chip opens: the same kind of page, else Generate."""
    parts = path.strip("/").split("/")
    if len(parts) == 3 and parts[0] == "projects" and parts[2] in NAV_BY_PROJECT_PAGE:
        return parts[2]
    return "costs" if parts == ["costs"] else "generate"


def age_parts(now: datetime, then: datetime) -> tuple[str, int]:
    """Translation key and number for how long ago `then` was."""
    seconds = max(int((now - then).total_seconds()), 0)
    if seconds < 60:
        return "last_job.age_now", 0
    if seconds < 3600:
        return "last_job.age_minutes", seconds // 60
    if seconds < 86400:
        return "last_job.age_hours", seconds // 3600
    return "last_job.age_days", seconds // 86400


def page_context(request: Request, share: bool) -> dict[str, Any]:
    """What base.html shows around every page; without `share` it names no project and reads no folder."""
    project = current_project(request) if share else None
    projects = list_projects(request.app.state.settings) if share else []
    if share and not projects:
        check_share(request.app.state.settings)  # an empty mount point looks like a share without projects
    user = getattr(request.state, "user", None)
    if user is not None:
        request.app.state.service_check.start_due()
    return {
        "language_names": LANGUAGE_NAMES,
        "projects": projects,
        "current_project": project,
        "active_nav": active_nav(request.url.path),
        "inbox_count": inbox_count(request, project),
        "running_jobs": request.app.state.jobs.running_ids(),
        "chip_page": chip_page(request.url.path),
        "check_unread": request.app.state.service_check.unread(),
        "usable_labels": [service_label(key) for key in usable_services(request.app)],
        "version": __version__,
        "user": user,
    }


# These extend _auth_layout.html, which shows nothing of page_context: signing in works without the share.
AUTH_PAGES = frozenset({"login.html", "login_code.html", "setup.html"})


def render(request: Request, template: str, status_code: int = 200, share: bool = True, **context: Any) -> HTMLResponse:
    """A page, or a fragment (`_name.html`): it goes without page_context, which reads all project folders.

    share=False: a page that has to work while the share with the projects does not.
    """
    lang = current_language(request)
    base_context = {"lang": lang, "t": partial(request.app.state.translator.t, lang)}
    if not template.startswith("_") and template not in AUTH_PAGES:
        base_context |= page_context(request, share)
    return TEMPLATES.TemplateResponse(request, template, base_context | context, status_code=status_code)


def decimal(value: str | None, digits: int) -> int | None:
    """`value` as a number if it is 1 to `digits` decimal digits, else None; int() refuses more than 4300."""
    return int(value) if value and value.isdecimal() and len(value) <= digits else None


def wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def json_error(request: Request, status_code: int, key: str, **params: Any) -> JSONResponse:
    text = request.app.state.translator.t(current_language(request), key, **params)
    return JSONResponse({"error": text}, status_code=status_code)


PAGE_HEADERS = {"X-Frame-Options": "DENY", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "same-origin"}


async def page_headers_middleware(request: Request, call_next):
    """No framing by other pages, no content sniffing, no address sent to other sites; /webtemp keeps its own."""
    response = await call_next(request)
    for name, value in PAGE_HEADERS.items():
        response.headers.setdefault(name, value)
    return response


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
