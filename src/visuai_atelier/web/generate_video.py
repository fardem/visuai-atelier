"""The video side of the Generate page: valid field values, what the row shows, and the job from the form."""

from typing import Any

from ..errors import UserError
from ..jobs import JobRequest
from ..models import get_adapter, services_with
from ..models.catalog import DEFAULT_VIDEO_MODEL, Choice, model_by_key
from ..models.video import EXTEND, FRAMES, REFERENCES, Lengths, VideoCapabilities, image_needed_key
from .deps import decimal

VIDEO_DEFAULTS = {
    "provider": "kuaishou",
    "model": DEFAULT_VIDEO_MODEL,
    "channel": "standard",
    "inputs": FRAMES,
    "aspect": "16:9",
    "tier": "480p",
    "duration": "5",
}
MAX_LENGTH_DIGITS = 3


def fit_video_values(values: dict[str, str], caps: VideoCapabilities, images: int) -> None:
    """Put the closest value that the model takes into every video field."""
    extends = caps.extends and images and values.get("inputs") == EXTEND
    if not extends and values.get("inputs") not in caps.inputs:
        values["inputs"] = caps.inputs[0] if caps.inputs else FRAMES
    values["tier"] = caps.closest_resolution(values.get("tier", ""), images)
    if caps.aspects and values.get("aspect") not in caps.aspects:
        values["aspect"] = caps.aspects[0]
    wanted = decimal(values.get("duration"), MAX_LENGTH_DIGITS) or int(VIDEO_DEFAULTS["duration"])
    values["duration"] = str(caps.lengths_for(values["inputs"], images).nearest(wanted))


def video_context(values: dict[str, str], choice: Choice, images: int) -> dict[str, Any]:
    """What _model_row.html and _video_row.html need besides the choice; corrects the values."""
    caps = choice.capabilities
    fit_video_values(values, caps, images)

    def span(lengths: Lengths) -> list[int]:
        return [lengths.first, lengths.last, lengths.step]

    return {
        "max_references": caps.max_images(values["inputs"]),
        "length": caps.lengths_for(values["inputs"], images),
        "aspect_applies": caps.aspect_applies(values["inputs"], images),
        "image_needed_key": image_needed_key(values["inputs"]),
        "possible_resolutions": caps.resolutions_for(images),
        # For generate_video.js: lengths, use of the ratio and blocked resolutions by number of chosen images
        "video_rules": {
            "lengths": [span(caps.lengths_for(values["inputs"], count)) for count in range(3)],
            "aspect": [caps.aspect_applies(values["inputs"], count) for count in range(2)],
            "blocked": [[level for level in caps.resolutions
                         if level not in caps.resolutions_for(count)] for count in range(3)],
            "hevc": list(caps.hevc),
        },
    }


def video_job_request(project: str, values: dict[str, str], references: list[str]) -> JobRequest:
    """The job exactly as the form names it; what the model does not offer is refused, not replaced."""
    model = model_by_key(values["model"], "video")
    service = values["service"]
    if service not in services_with(model.family, model.variant):
        raise UserError(f"{model.key} is not offered by {service!r}", "error.service")
    caps = get_adapter(model.family, service).capabilities(model.variant, values["channel"])
    inputs = values.get("inputs") or FRAMES
    if inputs not in (FRAMES, REFERENCES, EXTEND):
        raise UserError(f"unknown input: {inputs}", "error.form_incomplete")
    aspect = values.get("aspect", "") if caps.aspect_applies(inputs, len(references)) else ""
    options = {setting.name: values[setting.name] for setting in caps.settings if values.get(setting.name)}
    return JobRequest(
        project=project,
        family=model.family,
        variant=model.variant,
        channel=values["channel"],
        prompt=values["prompt"],
        references=references,
        aspect=aspect,
        tier=values.get("tier", ""),
        options={"inputs": inputs, **options},
        estimated_cost=decimal(values.get("estimated_cost", ""), 12),
        service=service,
        kind="video",
        duration=decimal(values.get("duration", ""), MAX_LENGTH_DIGITS) or 0,
    )
