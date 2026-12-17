"""User interface pages (behind Authelia)."""

from urllib.parse import urlsplit

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..i18n import SUPPORTED_LANGUAGES
from .deps import render

router = APIRouter()


def safe_back_url(request: Request) -> str:
    """Path of the same-origin Referer, else '/'. Never an absolute or protocol-relative URL."""
    referer = request.headers.get("referer")
    if referer:
        parts = urlsplit(referer)
        if parts.netloc == request.url.netloc and parts.path.startswith("/") and not parts.path.startswith("//"):
            return parts.path + (f"?{parts.query}" if parts.query else "")
    return "/"


@router.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    return render(request, "home.html")


@router.post("/language")
def set_language(request: Request, lang: str = Form(...)) -> RedirectResponse:
    if lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail="unsupported language")
    request.app.state.db.set_setting("ui.language", lang)
    return RedirectResponse(safe_back_url(request), status_code=303)
