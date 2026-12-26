"""The lightbox saves a frame of a clip as PNG."""

from pathlib import PurePosixPath

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from ..clips import ClipError
from ..errors import UserError
from ..frames import save_frame
from ..gallery import is_video_name
from ..projects import InvalidName, NotFound, references_folder
from .deps import json_error
from .pages import media_or_404, not_found, project_or_404

router = APIRouter()


@router.post("/projects/{name}/frames", response_model=None)
async def save_clip_frame(request: Request, name: str, path: str = Form(...), seconds: str = Form(""),
                          use: str = Form("keep")) -> Response:
    """`seconds` empty: the last frame. `use=start` saves into the references folder, else into the images folder."""
    project = project_or_404(request, name)
    if not is_video_name(path) or any(part.startswith(".") for part in PurePosixPath(path).parts):
        raise not_found()
    media_or_404(request, name, path)
    state = request.app.state
    try:
        at = float(seconds) if seconds else None
        if at is not None and not 0 <= at < 1e6:  # also refuses nan
            raise ValueError(seconds)
    except ValueError:
        return json_error(request, 400, "error.frame_failed")
    folder = (references_folder(state.db, state.settings, project) if use == "start" else state.settings.folder_images)
    try:
        saved = await run_in_threadpool(save_frame, state.settings, project, path, at, folder, state.clock())
    except (ClipError, InvalidName, NotFound):  # before UserError, which InvalidName is too
        return json_error(request, 400, "error.frame_failed")
    except UserError as exc:
        return json_error(request, 400, exc.key, **exc.params)
    except OSError:
        return json_error(request, 500, "error.file_system")
    finally:
        state.overview.forget(name)
    return JSONResponse({"path": saved}, status_code=201)
