"""Public route /webtemp/<token>/<file> (the only path that bypasses Authelia).

Serves exactly the requested file by GET or HEAD. Everything else under
/webtemp answers 404 with an empty body, uploads answer 405. Every request
under /webtemp is written to the access log.
"""

import logging

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse
from starlette.concurrency import run_in_threadpool

logger = logging.getLogger("visuail_atelier.webtemp")
router = APIRouter()

PREFIX = "/webtemp"
MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


def empty_404() -> Response:
    return Response(status_code=404, content=b"", headers=SECURITY_HEADERS)


@router.api_route(PREFIX + "/{token}/{filename}", methods=["GET", "HEAD"])
def webtemp_file(request: Request, token: str, filename: str) -> Response:
    path = request.app.state.handover.resolve(token, filename)
    if path is None:
        return empty_404()
    return FileResponse(path, media_type=MEDIA_TYPES[path.suffix.lstrip(".")], headers=SECURITY_HEADERS)


@router.api_route(PREFIX + "{rest:path}", methods=["GET", "HEAD"])
def webtemp_anything_else(rest: str) -> Response:
    return empty_404()


def is_webtemp_path(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + "/")


def log_access(db, ts: str, ip: str | None, path: str, status: int, user_agent: str) -> None:
    parts = path[len(PREFIX) :].strip("/").split("/", 1)
    token_prefix = parts[0][:8] if parts[0] else None
    filename = parts[1][:200] if len(parts) > 1 else None
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO webtemp_access (ts, ip, token_prefix, filename, status, user_agent) VALUES (?, ?, ?, ?, ?, ?)",
            (ts, ip, token_prefix, filename, status, user_agent[:200]),
        )
    logger.info("webtemp %s %s %s/%s", status, ip, token_prefix, filename)


async def access_log_middleware(request: Request, call_next):
    response = await call_next(request)
    if is_webtemp_path(request.url.path):
        await run_in_threadpool(
            log_access,
            request.app.state.db,
            request.app.state.clock().isoformat(),
            request.client.host if request.client else None,
            request.url.path,
            response.status_code,
            request.headers.get("user-agent", ""),
        )
    return response
