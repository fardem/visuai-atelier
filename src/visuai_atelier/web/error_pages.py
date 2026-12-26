"""What a request gets that ends in an error: a page for a browser, JSON for a script."""

import logging
from urllib.parse import quote

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from ..projects import ShareMissing, check_share
from .auth import safe_next
from .deps import PAGE_HEADERS, json_error, render

logger = logging.getLogger("visuai_atelier")


def _wants_page(request: Request) -> bool:
    """A page opened by a signed-in user; the header of the page names the projects, and /static/ is open to all."""
    return ("text/html" in request.headers.get("accept", "") and "hx-request" not in request.headers
            and getattr(request.state, "user", None) is not None)


def _address(request: Request) -> str:
    """Where to try again: the address asked for, after a form the project list."""
    if request.method not in ("GET", "HEAD"):
        return "/projects"
    return safe_next(quote(request.scope["path"]) + (f"?{request.url.query}" if request.url.query else ""))


def _missing_share(request: Request, exc: Exception) -> ShareMissing | None:
    if isinstance(exc, ShareMissing):
        return exc
    try:
        check_share(request.app.state.settings)
    except ShareMissing as missing:
        return missing
    return None


def _http_error(request: Request, exc: HTTPException) -> Response:
    # without the share no project is found
    if exc.status_code == 404 and request.url.path.startswith(("/projects/", "/results/", "/files/", "/thumbs/")):
        missing = _missing_share(request, exc)
        if missing is not None:
            return _file_error(request, missing)
    if not _wants_page(request):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
    key = "error_page.not_found" if exc.status_code in (404, 405) else "error.request_failed"
    try:
        response = render(request, "error.html", exc.status_code, text_key=key, status=exc.status_code)
    except OSError as error:
        return _file_error(request, error)
    response.headers.update(exc.headers or {})
    return response


def _file_error(request: Request, exc: OSError) -> Response:
    missing = _missing_share(request, exc)
    if missing is not None:
        logger.error("%s", missing)
        status, key, again = 503, "error_page.share", _address(request)
    else:
        logger.error("%s %s failed", request.method, request.url.path, exc_info=exc)
        status, key, again = 500, "error_page.server", None
    if not _wants_page(request):
        return json_error(request, status, key)
    return render(request, "error.html", status, share=False, text_key=key, again=again)


def _server_error(request: Request, exc: Exception) -> Response:
    """Starlette raises `exc` again after the answer, so uvicorn writes the traceback."""
    key = "error_page.server"
    try:
        if _wants_page(request):
            response = render(request, "error.html", 500, text_key=key)
        else:
            response = json_error(request, 500, key)
    except Exception:
        logger.exception("the page for an error could not be built")
        response = PlainTextResponse("Internal Server Error", status_code=500)
    response.headers.update(PAGE_HEADERS)  # this answer does not pass page_headers_middleware
    return response


async def _visitor_left(request: Request, exc: ClientDisconnect) -> Response:
    """Nobody reads it; FastAPI answers 400 too where it reads the body itself."""
    return Response(status_code=400)


def install(app: FastAPI) -> None:
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(OSError, _file_error)
    app.add_exception_handler(ClientDisconnect, _visitor_left)
    app.add_exception_handler(Exception, _server_error)
