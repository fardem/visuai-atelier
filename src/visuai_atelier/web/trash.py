"""The trash of a project: deleted gallery images, restore or delete for good. Changes are POSTs."""

from urllib.parse import quote, urlencode

from fastapi import APIRouter, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..errors import UserError
from ..fileops import discard_trashed, list_trash, restore_trashed
from ..projects import NotFound
from .deps import render
from .gallery_actions import file_system_error
from .pages import not_found, project_or_404

router = APIRouter()
NOTICES = frozenset({"restore", "discard"})


def trash_response(request: Request, name: str, status_code: int = 200,
                   error: UserError | None = None) -> HTMLResponse:
    project_or_404(request, name)
    state = request.app.state
    query = request.query_params
    notice = None
    if error is None and query.get("done") in NOTICES:
        notice = {"done": query["done"], "item": query.get("item", ""), "folder": query.get("folder", "")}
    return render(request, "trash.html", status_code=status_code, project=name,
                  items=list_trash(state.settings, state.db, name, state.clock()),
                  trash_days=state.settings.trash_days, trash_folder=state.settings.folder_trash,
                  notice=notice, error=error)


def back_to_trash(name: str, **notice: str) -> RedirectResponse:
    return RedirectResponse(f"/projects/{quote(name, safe='')}/trash?{urlencode(notice, quote_via=quote)}",
                            status_code=303)


@router.get("/projects/{name}/trash", response_class=HTMLResponse)
def trash_page(request: Request, name: str) -> HTMLResponse:
    return trash_response(request, name)


@router.post("/projects/{name}/trash/{trash_id}/restore", response_model=None)
async def restore(request: Request, name: str, trash_id: int) -> Response:
    project_or_404(request, name)
    state = request.app.state
    try:
        restored = await run_in_threadpool(restore_trashed, state.settings, state.db, name, trash_id)
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return trash_response(request, name, 409 if exc.key == "error.trash_gone" else 400, exc)
    except OSError as exc:
        return trash_response(request, name, 500, file_system_error(exc))
    finally:
        state.overview.forget(name)
    folder = restored.rsplit("/", 1)[0] if "/" in restored else ""
    return back_to_trash(name, done="restore", item=restored, folder=folder)


@router.post("/projects/{name}/trash/{trash_id}/discard", response_model=None)
async def discard(request: Request, name: str, trash_id: int) -> Response:
    project_or_404(request, name)
    state = request.app.state
    try:
        gone = await run_in_threadpool(discard_trashed, state.settings, state.db, name, trash_id)
    except NotFound:
        raise not_found() from None
    except OSError as exc:
        return trash_response(request, name, 500, file_system_error(exc))
    return back_to_trash(name, done="discard", item=gone)
