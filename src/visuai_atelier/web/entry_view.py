"""Presets and snippets as JSON for the Generate page, with their values in the language of the interface."""

from collections.abc import Callable, Iterable, Mapping
from functools import partial
from typing import Any

from fastapi import Request

from ..models import get_adapter, services_with
from ..presets import OUTPUT_VALUES, Preset, Snippet, find_model
from ..reference_roles import roles_of
from ..service_choice import group_services
from ..services import service_label
from .deps import current_language, decimal, option_text

Text = Callable[..., str]


def translate(request: Request) -> Text:
    return partial(request.app.state.translator.t, current_language(request))


def value_label(t: Text, kind: str, name: str) -> str:
    if name == "tier":
        return t("generate.resolution" if kind == "video" else "generate.size")
    return t("generate.length" if name == "duration" else f"generate.{name}")


def shown_value(t: Text, name: str, value: str) -> str:
    return f"{value} {t('unit.seconds')}" if name == "duration" else option_text(t, name, value)


def _preset_json(t: Text, preset: Preset, assigned: Mapping[str, str]) -> dict[str, Any]:
    """`assigned`: model group → service from Settings, which decides how the first channel is called."""
    values, model = preset.values, find_model(preset.values["model"], preset.kind)
    offered = services_with(model.family, model.variant) if model else []
    labels = {name: [value_label(t, preset.kind, name), shown_value(t, name, value)] for name, value in values.items()}
    labels["service"] = [t("generate.service"), service_label(preset.service) or t("preset.service_settings")]
    if model is not None:
        labels["model"][1] = model.label
        service = next(key for key in (preset.service, assigned.get(model.group), *offered) if key in offered)
        labels["channel"][1] = values["channel"] or get_adapter(model.family, service).channels[0]
    count = decimal(values.get("count"), 3) or 1
    output = [labels[name][1] for name in ("aspect", "tier", "inputs", "duration") if name in labels]
    others = {"model", "channel", *OUTPUT_VALUES[preset.kind]}
    settings = [" ".join(labels[name]) for name in values if name not in others]
    summary = (labels["model"][1], service_label(preset.service), values["channel"], *output,
               t("jobs.images", count=count) if count > 1 else "", *settings)
    return {"service": preset.service, "services": offered, "before": preset.before, "after": preset.after,
            "values": values, "gone": "" if model else t("preset.model_gone", model=values["model"]),
            "summary": " · ".join(filter(None, summary)), "labels": labels}


def entries_json(request: Request, entries: Iterable[Preset | Snippet]) -> list[dict[str, Any]]:
    t, assigned = translate(request), group_services(request.app.state.db)
    return [{"id": entry.id, "version": entry.version, "name": entry.name, "project": entry.project,
             "orphan": entry.orphan}
            | (_preset_json(t, entry, assigned) if isinstance(entry, Preset) else {"text": entry.text})
            for entry in entries]


def page_entries(request: Request, project: str, kind: str) -> dict[str, Any]:
    """The entries that the page of images or clips starts with, and the roles last sent with its references."""
    state = request.app.state
    return {"presets": entries_json(request, state.presets.listed(project, kind)),
            "snippets": entries_json(request, state.snippets.listed(project)),
            "roles": roles_of(state.db, project)}
