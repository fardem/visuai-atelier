"""Inbox page: results grouped by job; save them in the project or discard them into the trash."""

import logging
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..errors import UserError
from ..folders import folder_order
from ..gallery import is_media_name
from ..inbox import (FileGone, NotInInbox, discard_result, file_extension, get_result, save_folders, save_form,
                     save_result, suggest_name)
from ..project_rename import former_names
from ..project_use import project_in_use, refuse_former_name
from .deps import age_parts, current_language, decimal, json_error, render, service_and_channel, wants_json
from .gallery_actions import SELECTION_FIELDS, UNDO_IDS
from .pages import not_found, project_or_404

logger = logging.getLogger("visuai_atelier.inbox")

router = APIRouter()
NOTICES = frozenset({"save", "discard", "restore"})


@dataclass(frozen=True)
class JobGroup:
    """The inbox results of one job and what its head shows."""

    job_id: str
    model_id: str
    service: str  # as deps.service_and_channel
    format: str
    prompt: str  # as typed, without roles and the texts around it
    age: tuple[str, int]  # translation key and number, see deps.age_parts
    results: list[dict[str, Any]]


def format_text(job: dict[str, Any], second: str) -> str:
    """`16:9 · 2K`, for a clip `16:9 · 480p · 5 s`; without a ratio if the clip follows its start frame.

    `second`: the unit in the language of the page.
    """
    return " · ".join(filter(None, (job["aspect"], job["tier"], job["duration"] and f"{job['duration']} {second}")))


def job_groups(request: Request, name: str) -> list[JobGroup]:
    """Results waiting in the inbox, one group per job, newest job first."""
    with request.app.state.db.connect() as conn:
        rows = [
            dict(row) | {"extension": file_extension(row["inbox_path"])}
            for row in conn.execute(
                """SELECT results.*, COALESCE(jobs.typed_prompt, jobs.prompt) AS prompt, jobs.model_id,
                          jobs.service, jobs.channel, jobs.aspect, jobs.tier, jobs.duration,
                          jobs.created_at AS job_created_at
                   FROM results JOIN jobs ON jobs.id = results.job_id
                   WHERE jobs.project = ? AND results.status = 'inbox'
                   ORDER BY jobs.created_at DESC, jobs.id, results.idx""",
                (name,),
            )
        ]
    now = request.app.state.clock()
    second = request.app.state.translator.t(current_language(request), "unit.seconds")
    groups = []
    for job_id, members in groupby(rows, key=lambda row: row["job_id"]):
        results = list(members)
        job = results[0]
        groups.append(JobGroup(job_id, job["model_id"], service_and_channel(job["service"], job["channel"]),
                               format_text(job, second), job["prompt"],
                               age_parts(now, datetime.fromisoformat(job["job_created_at"])), results))
    return groups


def _notice(request: Request) -> dict[str, Any] | None:
    """What the last action did, from the query of the redirect after it."""
    query = request.query_params
    if query.get("done") not in NOTICES:
        return None
    count = query.get("count", "")
    return {
        "done": query["done"],
        "count": decimal(count, 9) or 0,
        "item": query.get("item", ""),
        "undo": [value for value in query.getlist("undo") if value.isdecimal()],
    }


def inbox_page(request: Request, name: str, status_code: int = 200, error: str | None = None,
               error_params: dict[str, object] | None = None) -> HTMLResponse:
    project = project_or_404(request, name)
    state = request.app.state
    groups = job_groups(request, name)
    extensions = {result["extension"] for group in groups for result in group.results}
    return render(
        request,
        "inbox.html",
        status_code=status_code,
        project=name,
        former=former_names(state.settings, state.db, name),
        groups=groups,
        folders=save_folders(state.settings, project, folder_order(state.db, state.settings).key),
        keeps={extension: save_form(state.settings, state.db, project, extension) for extension in extensions},
        notice=_notice(request) if error is None else None,
        error=error,
        error_params=error_params or {},
    )


def back_to_inbox(name: str, **notice: object) -> RedirectResponse:
    """303 to the inbox; the notice travels in the query."""
    query = urlencode(notice, doseq=True, quote_via=quote)
    return RedirectResponse(f"/projects/{quote(name, safe='')}/inbox?{query}", status_code=303)


def from_htmx(request: Request) -> bool:
    return request.headers.get("hx-request") == "true"


def toast(request: Request, status_code: int, text_key: str, error: bool = False, project: str = "",
          undo: list[int] | None = None, **params: Any) -> HTMLResponse:
    """A message for #toasts, the answer to a Save or Discard form sent by htmx; `undo` adds Undo."""
    return render(request, "_toast.html", status_code=status_code, text_key=text_key, params=params, error=error,
                  project=project, undo=undo or [])


@router.get("/projects/{name}/inbox", response_class=HTMLResponse)
def inbox(request: Request, name: str) -> HTMLResponse:
    response = inbox_page(request, name)
    response.headers["Cache-Control"] = "no-store"  # Back would show images again that inbox.js has removed
    return response


@router.get("/projects/{name}/suggest")
def suggest(request: Request, name: str, target: str = "", extension: str = "png", like: str = "") -> JSONResponse:
    """The next free file name (without extension) in the folder `target`, after the last saved or after `like`."""
    project = project_or_404(request, name)
    if not is_media_name(f"file.{extension}"):
        extension = "png"
    return JSONResponse({"name": suggest_name(request.app.state.db, project, target, extension, like)})


def _result_or_404(request: Request, result_id: str) -> dict:
    result = get_result(request.app.state.db, result_id)
    if result is None:
        raise not_found()
    return result


def _refused(request: Request, result_id: str, status_code: int, error: str,
             error_params: dict[str, object] | None = None) -> HTMLResponse:
    """The inbox page with the reason; the project can have a new name since the request came."""
    return inbox_page(request, _result_or_404(request, result_id)["project"], status_code, error, error_params)


@router.post("/results/{result_id}/save", response_model=None)
def save(
    request: Request,
    result_id: str,
    target: str = Form(...),
    filename: str = Form(...),
) -> Response:
    result = _result_or_404(request, result_id)
    project = result["project"]
    htmx = from_htmx(request)
    try:
        save_result(request.app.state.settings, request.app.state.db, result_id, target, filename)
    except LookupError:
        raise not_found() from None
    except FileExistsError:
        if htmx:
            return toast(request, 409, "inbox.error.exists", error=True)
        return _refused(request, result_id, 409, error="inbox.error.exists")
    except UserError as exc:
        if htmx:
            return toast(request, 400, exc.key, error=True, **exc.params)
        return _refused(request, result_id, 400, error=exc.key, error_params=exc.params)
    except NotInInbox as exc:
        status, key = (410, "inbox.error.missing") if isinstance(exc, FileGone) else (400, "inbox.error.gone")
        if htmx:
            return toast(request, status, key, error=True)
        return _refused(request, result_id, status, error=key)
    except OSError as exc:
        logger.warning("saving result %s failed: %s", result_id, exc)
        if htmx:
            return toast(request, 500, "error.file_system", error=True)
        return _refused(request, result_id, 500, error="error.file_system")
    finally:
        request.app.state.overview.forget(project)
    saved = get_result(request.app.state.db, result_id)["saved_path"]
    if htmx:
        return toast(request, 200, "inbox.done.save", path=saved)
    return back_to_inbox(project, done="save", item=saved)


@router.post("/results/{result_id}/discard", response_model=None)
def discard(request: Request, result_id: str) -> Response:
    """Into the trash. The lightbox wants JSON with the trash id, htmx a message with Undo, a form the inbox page."""
    result = _result_or_404(request, result_id)
    project = result["project"]
    state = request.app.state
    try:
        trash_id = discard_result(state.settings, state.db, result_id, state.clock())
    except LookupError:
        raise not_found() from None
    except ValueError:
        if wants_json(request):
            return json_error(request, 400, "inbox.error.gone")
        if from_htmx(request):
            return toast(request, 400, "inbox.error.gone", error=True)
        return _refused(request, result_id, 400, error="inbox.error.gone")
    except OSError as exc:
        logger.warning("discarding result %s failed: %s", result_id, exc)
        if wants_json(request):
            return json_error(request, 500, "error.file_system")
        if from_htmx(request):
            return toast(request, 500, "error.file_system", error=True)
        return _refused(request, result_id, 500, error="error.file_system")
    finally:
        state.overview.forget(project)
    undo = [] if trash_id is None else [trash_id]
    if wants_json(request):
        return JSONResponse({"undo": undo})
    if from_htmx(request):
        return toast(request, 200, "inbox.done.discard", project=project, undo=undo,
                     name=PurePosixPath(result["inbox_path"]).name)
    return back_to_inbox(project, done="discard", count=1, undo=undo)


@project_in_use()
def _discard_several(request: Request, name: str, result_ids: list[str]) -> tuple[int, list[int]]:
    """discard_result for each result; returns how many were discarded and their trash ids.

    LookupError before anything moves if an id names no result of this project.
    """
    state = request.app.state
    refuse_former_name(state.settings, state.db, name)
    results = [get_result(state.db, result_id) for result_id in dict.fromkeys(result_ids)]
    if any(result is None or result["project"] != name for result in results):
        raise LookupError(",".join(result_ids))
    count, trash_ids = 0, []
    for result in results:
        try:
            trash_id = discard_result(state.settings, state.db, result["id"], state.clock())
        except ValueError:
            continue  # already saved or discarded, e.g. in another tab
        count += 1
        if trash_id is not None:
            trash_ids.append(trash_id)
    return count, trash_ids


@router.post("/projects/{name}/inbox/discard", response_model=None, dependencies=[Depends(project_or_404)])
async def discard_several(request: Request, name: str) -> Response:
    """The ticked results into the trash; the notice on the inbox page offers Undo for all of them."""
    result_ids = [str(value) for value in (await request.form(max_fields=SELECTION_FIELDS)).getlist("ids")]
    if not result_ids:
        return await run_in_threadpool(inbox_page, request, name, 400, error="error.nothing_selected")
    try:
        count, trash_ids = await run_in_threadpool(_discard_several, request, name, result_ids)
    except LookupError:
        raise not_found() from None
    except OSError as exc:
        logger.warning("discarding results failed: %s", exc)
        return await run_in_threadpool(inbox_page, request, name, 500, error="error.file_system")
    finally:
        request.app.state.overview.forget(name)
    return back_to_inbox(name, done="discard", count=count, undo=trash_ids if len(trash_ids) <= UNDO_IDS else [])
