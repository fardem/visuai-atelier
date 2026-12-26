"""The draft of the Generate page as JSON, for drafts.js."""

import json
from typing import Any, Self

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, StrictInt, model_validator

from ..drafts import MAX_DRAFT_CHARS, Draft, paths_in, with_paths
from ..moved_files import current_paths
from ..presets import KINDS
from ..project_rename import finish_rename
from ..project_use import project_in_use
from ..projects import InvalidName, validate_name
from .deps import json_error
from .pages import follow_rename, not_found

router = APIRouter()


class DraftSave(BaseModel):
    """The arguments of Drafts.save."""

    base: StrictInt
    page: str = Field(max_length=40)
    pages: dict[str, StrictInt]
    draft: dict[str, Any]

    @model_validator(mode="after")
    def names_its_own_change(self) -> Self:
        if self.page not in self.pages:
            raise ValueError("the change of the page itself is missing")
        return self


def checked(request: Request, name: str, kind: str) -> None:
    """Without a look at the share, where each access takes milliseconds, unless a project had this name."""
    try:
        validate_name(name)
    except InvalidName:
        raise not_found() from None
    if kind not in KINDS:
        raise not_found()
    follow_rename(request, name)


def draft_json(draft: Draft | None, status_code: int = 200) -> Response:
    # Not JSONResponse: it cannot encode half an emoji, which a text field can contain.
    return Response(json.dumps(draft and draft.as_json()), status_code, media_type="application/json")


@router.get("/projects/{name}/drafts/{kind}")
def stored_draft(request: Request, name: str, kind: str) -> Response:
    checked(request, name, kind)
    return draft_json(request.app.state.drafts.get(request.state.user.id, name, kind))


@router.post("/projects/{name}/drafts/{kind}", response_model=None)
def save_draft(request: Request, name: str, kind: str, body: DraftSave) -> Response | dict[str, int]:
    """409 with the stored draft if another page has changed it."""
    if len(json.dumps(body.draft)) > MAX_DRAFT_CHARS:
        return json_error(request, 413, "error.form_incomplete")
    state = request.app.state
    if not finish_rename(state.settings, state.db):  # the draft that it brings along would replace this one
        raise HTTPException(status_code=503, detail="a rename of a project is not finished yet")
    with project_in_use():
        checked(request, name, kind)
        moved = current_paths(state.db, state.settings.base_dir / name, paths_in(body.draft))
        done, draft = state.drafts.save(request.state.user.id, name, kind, body.base, body.page, body.pages,
                                        with_paths(body.draft, moved))
    return {"version": draft.version} if done else draft_json(draft, 409)
