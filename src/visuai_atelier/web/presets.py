"""Presets and snippets as JSON for the Generate page, and the chip rows with the values of a preset."""

import json
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..models.video import EXTEND
from ..presets import KINDS, EntryError, Preset, Presets, Snippet, Snippets, find_model, gone, not_from_the_page
from ..services import service_label
from .deps import TEMPLATES, decimal, render
from .entry_view import Text, entries_json, shown_value, translate, value_label
from .generate import defaults_of, model_fields_context
from .pages import project_or_404

router = APIRouter()
STATUS_BY_REASON = {"name_taken": 409, "changed": 409, "gone": 404}
MAX_ID_DIGITS = 18  # SQLite holds numbers below 2^63

Store = Presets | Snippets
Action = Callable[[Store, str, dict[str, Any]], Preset | Snippet | None]


def entry_store(request: Request) -> Store:
    """The table that the address names."""
    state = request.app.state
    return state.snippets if request.scope["route"].path.split("/")[3] == "snippets" else state.presets


def id_number(entry_id: str) -> int:
    """The id in the address; 0, which no entry has, for anything else."""
    return decimal(entry_id, MAX_ID_DIGITS) or 0


def json_object(raw: bytes) -> dict[str, Any]:
    try:
        body = json.loads(raw)
        json.dumps(body, ensure_ascii=False).encode()  # half an emoji is valid JSON, but SQLite does not store it
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        raise not_from_the_page()
    return body


def refusal(request: Request, project: str, store: Store, kind: str, error: EntryError,
            status_code: int | None = None) -> JSONResponse:
    text = translate(request)(error.key, **error.params)
    return JSONResponse({"error": text, "reason": error.reason,
                         "entries": entries_json(request, store.listed(project, kind))},
                        status_code or STATUS_BY_REASON.get(error.reason, 400))


def _answer(request: Request, project: str, raw: bytes, action: Action, entry_id: str | None,
            status_code: int) -> JSONResponse:
    project_or_404(request, project)
    store = entry_store(request)
    own = store.kind_of(id_number(entry_id)) if entry_id is not None else ""
    kind = own or store.checked_kind(KINDS[0])  # the list to show when the request does not name one
    try:
        body = json_object(raw)
        named = body.pop("kind", None)
        if entry_id is None or named is not None:
            kind = store.checked_kind(named)
        if entry_id is not None and kind != own:
            raise gone()
        entry = action(store, kind, body)
    except EntryError as exc:
        return refusal(request, project, store, kind, exc)
    content = {} if entry is None else {"entry": entries_json(request, [entry])[0]}
    return JSONResponse(content | {"entries": entries_json(request, store.listed(project, kind))}, status_code)


async def answer(request: Request, project: str, action: Action, entry_id: str | None = None,
                 status_code: int = 200) -> JSONResponse:
    """What `action(store, kind, body)` returns and the list after it; a refusal brings the list too."""
    raw = await request.body()
    return await run_in_threadpool(_answer, request, project, raw, action, entry_id, status_code)


@router.get("/projects/{name}/presets")
@router.get("/projects/{name}/snippets")
def entries(request: Request, name: str, kind: str = "") -> JSONResponse:
    project_or_404(request, name)
    store = entry_store(request)
    kind = store.checked_kind(kind if kind in KINDS else KINDS[0])
    return JSONResponse({"entries": entries_json(request, store.listed(name, kind))})


@router.post("/projects/{name}/presets")
@router.post("/projects/{name}/snippets")
async def create(request: Request, name: str) -> JSONResponse:
    return await answer(request, name, lambda store, kind, body: store.create(kind, body), status_code=201)


# before the routes with {entry_id}, which match "order" too
@router.post("/projects/{name}/presets/order")
@router.post("/projects/{name}/snippets/order")
async def sort(request: Request, name: str) -> JSONResponse:
    def action(store: Store, kind: str, body: dict[str, Any]) -> None:
        ids = body.get("ids")
        if not isinstance(ids, list) or any(type(entry_id) is not int for entry_id in ids):
            raise not_from_the_page()
        store.sort(kind, ids)

    return await answer(request, name, action)


@router.post("/projects/{name}/presets/{entry_id}")
@router.post("/projects/{name}/snippets/{entry_id}")
async def update(request: Request, name: str, entry_id: str) -> JSONResponse:
    def action(store: Store, kind: str, body: dict[str, Any]) -> Preset | Snippet:
        version = body.pop("version", "")
        if version is not None and type(version) is not int:
            raise not_from_the_page()
        return store.update(id_number(entry_id), version, body)

    return await answer(request, name, action, entry_id)


@router.post("/projects/{name}/presets/{entry_id}/delete")
@router.post("/projects/{name}/snippets/{entry_id}/delete")
async def delete(request: Request, name: str, entry_id: str) -> JSONResponse:
    def action(store: Store, kind: str, body: dict[str, Any]) -> Preset | Snippet:
        entry = store.get(id_number(entry_id))
        store.delete(entry.id)
        return entry

    return await answer(request, name, action, entry_id)


@router.post("/projects/{name}/presets/{entry_id}/restore")
@router.post("/projects/{name}/snippets/{entry_id}/restore")
async def restore(request: Request, name: str, entry_id: str) -> JSONResponse:
    return await answer(request, name, lambda store, kind, body: store.restore(id_number(entry_id)), entry_id)


def replaced_values(t: Text, preset: Preset, context: dict[str, Any]) -> list[dict[str, str]]:
    """The values that the shown service does not offer. The length is missing here: it depends on the texts, too."""
    values = context["values"]
    offered = {"channel", "inputs", "aspect", "tier", "count",
               *(setting.name for setting in context["choice"].capabilities.settings)}
    return [{"key": name, "label": value_label(t, preset.kind, name), "wanted": shown_value(t, name, wanted),
             "set": shown_value(t, name, values[name])}
            for name, wanted in preset.values.items() if name in offered and wanted and wanted != values[name]]


@router.get("/projects/{name}/presets/{entry_id}/fields")
def preset_fields(request: Request, name: str, entry_id: str, images: str = "", service: str = "",
                  service_for: str = "", service_from: str = "", kind: str = "", inputs: str = "") -> JSONResponse:
    """Both chip rows with the values of the preset; a value that it lacks is the default, not that of the form.

    `inputs` is EXTEND while the form holds a clip to extend, which no preset replaces."""
    project_or_404(request, name)
    store = request.app.state.presets
    try:
        preset = store.get(id_number(entry_id))
    except EntryError as exc:
        shown = store.kind_of(id_number(entry_id)) or (kind if kind in KINDS else KINDS[0])
        return refusal(request, name, store, shown, exc)
    model = find_model(preset.values["model"], preset.kind)
    if model is None:
        error = EntryError("model", "preset.model_gone", model=preset.values["model"])
        return refusal(request, name, store, preset.kind, error, 409)
    values = defaults_of(preset.kind) | {"provider": ""} | preset.values
    if inputs == EXTEND:
        values["inputs"] = inputs
    if preset.service:
        values["fixed_service"] = f"{model.group}:{preset.service}"
    elif service_from == "hand" and service_for == model.group:
        values |= {"service": service, "service_for": service_for, "service_from": service_from}
    context = model_fields_context(request.app, values, decimal(images, 3) or 0)
    row = render(request, "_model_row.html", project=name, **context)
    output = "_video_row.html" if preset.kind == "video" else "_image_row.html"
    rows = row.body.decode() + TEMPLATES.get_template(output).render(row.context | {"oob": True})
    used = context["service"]
    return JSONResponse({
        "rows": rows,
        "entry": entries_json(request, [preset])[0],
        "replaced": replaced_values(translate(request), preset, context),
        "service": {"fixed": service_label(preset.service), "used": service_label(used)}
        if preset.service not in ("", used) else None,
    })
