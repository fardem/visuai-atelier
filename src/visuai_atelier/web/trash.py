"""The trash of a project: deleted gallery images, restore or delete for good, one or several. Changes are POSTs."""

from functools import partial
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..config import Settings
from ..errors import UserError
from ..fileops import discard_several, discard_trashed, is_inbox, list_trash, restore_several, restore_trashed
from ..projects import NotFound
from .auth import safe_next
from .deps import decimal, json_error, render, wants_json
from .gallery_actions import SELECTION_FIELDS, file_system_error
from .pages import not_found, project_or_404, with_query

router = APIRouter()
NOTICES = frozenset({"restore", "discard"})


def place_url(settings: Settings, name: str, folder: str) -> str:
    """The page of the folder an image came from: the inbox page for the Inbox, else the gallery folder."""
    project_url = f"/projects/{quote(name, safe='')}"
    if is_inbox(settings, folder):
        return f"{project_url}/inbox"
    return f"{project_url}/gallery?path={quote(folder)}"


def trash_response(request: Request, name: str, status_code: int = 200,
                   error: UserError | None = None) -> HTMLResponse:
    project_or_404(request, name)
    state = request.app.state
    query = request.query_params
    notice = None
    if error is None and query.get("done") in NOTICES:
        notice = {"done": query["done"], "item": query.get("item", ""), "folder": query.get("folder", ""),
                  "count": decimal(query.get("count"), 9) or 0}
    return render(request, "trash.html", status_code=status_code, project=name,
                  items=list_trash(state.settings, state.db, name, state.clock()),
                  trash_days=state.settings.trash_days, trash_folder=state.settings.folder_trash,
                  original_folder=state.settings.folder_original,
                  place_url=partial(place_url, state.settings, name), notice=notice, error=error)


async def _refused(request: Request, name: str, status: int, error: UserError) -> HTMLResponse:
    """The trash page with the error; it reads the share."""
    return await run_in_threadpool(trash_response, request, name, status, error)


def back_to_trash(name: str, **notice: object) -> RedirectResponse:
    return RedirectResponse(f"/projects/{quote(name, safe='')}/trash?{urlencode(notice, quote_via=quote)}",
                            status_code=303)


@router.get("/projects/{name}/trash", response_class=HTMLResponse)
def trash_page(request: Request, name: str) -> HTMLResponse:
    return trash_response(request, name)


@router.post("/projects/{name}/trash/restore", response_model=None, dependencies=[Depends(project_or_404)])
async def restore_ids(request: Request, name: str) -> Response:
    """Several images back at once (Undo after deleting, selection in the trash), then to `next` or the first one's
    folder, with a notice."""
    form = await request.form(max_fields=SELECTION_FIELDS)
    ids = [str(value) for value in form.getlist("ids")]
    next_url = form.get("next")
    state = request.app.state
    try:
        if not ids or any(decimal(value, 9) is None for value in ids):
            raise NotFound(",".join(ids))
        restored = await run_in_threadpool(restore_several, state.settings, state.db, name, [int(v) for v in ids])
    except NotFound:
        if wants_json(request):
            return json_error(request, 404, "error.trash_gone")
        return await _refused(request, name, 404, UserError("no longer in the trash", "error.trash_gone"))
    except UserError as exc:  # gone from the trash between the check and the move
        if wants_json(request):
            return json_error(request, 409, exc.key, **exc.params)
        return await _refused(request, name, 409, exc)
    except OSError as exc:
        error = file_system_error(exc)
        if wants_json(request):
            return json_error(request, 500, error.key)
        return await _refused(request, name, 500, error)
    finally:
        state.overview.forget(name)
    if wants_json(request):
        return JSONResponse({"restored": len(restored), "names": [path.rpartition("/")[2] for path in restored]})
    if next_url:
        return RedirectResponse(with_query(safe_next(str(next_url)), done="restore", count=len(restored)),
                                status_code=303)
    folder = restored[0].rpartition("/")[0]
    return RedirectResponse(with_query(place_url(state.settings, name, folder), done="restore", count=len(restored)),
                            status_code=303)


@router.post("/projects/{name}/trash/discard", response_model=None, dependencies=[Depends(project_or_404)])
async def discard_ids(request: Request, name: str) -> Response:
    """The selected images are deleted for good."""
    ids = [decimal(str(value), 9) for value in (await request.form(max_fields=SELECTION_FIELDS)).getlist("ids")]
    if not ids:
        return await _refused(request, name, 400, UserError("nothing selected", "error.nothing_selected"))
    if None in ids:
        raise not_found()
    state = request.app.state
    try:
        count = await run_in_threadpool(discard_several, state.settings, state.db, name, ids)
    except OSError as exc:
        return await _refused(request, name, 500, file_system_error(exc))
    return back_to_trash(name, done="discard", count=count)


@router.post("/projects/{name}/trash/{trash_id}/restore", response_model=None, dependencies=[Depends(project_or_404)])
async def restore(request: Request, name: str, trash_id: int) -> Response:
    state = request.app.state
    try:
        restored = await run_in_threadpool(restore_trashed, state.settings, state.db, name, trash_id)
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return await _refused(request, name, 409 if exc.key == "error.trash_gone" else 400, exc)
    except OSError as exc:
        return await _refused(request, name, 500, file_system_error(exc))
    finally:
        state.overview.forget(name)
    folder = restored.rsplit("/", 1)[0] if "/" in restored else ""
    return back_to_trash(name, done="restore", item=restored, folder=folder)


@router.post("/projects/{name}/trash/{trash_id}/discard", response_model=None, dependencies=[Depends(project_or_404)])
async def discard(request: Request, name: str, trash_id: int) -> Response:
    state = request.app.state
    try:
        gone = await run_in_threadpool(discard_trashed, state.settings, state.db, name, trash_id)
    except NotFound:
        raise not_found() from None
    except OSError as exc:
        return await _refused(request, name, 500, file_system_error(exc))
    return back_to_trash(name, done="discard", item=gone)
