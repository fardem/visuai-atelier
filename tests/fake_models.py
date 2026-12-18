"""Fake model families for tests: one with few references and a short prompt, one without references."""

from typing import Any

from visuai_atelier import models
from visuai_atelier.models import Capabilities, GenerationSpec, Setting, checked_options


class SmallAdapter:
    family = "test-small"
    variants = ("",)
    channels = ("standard",)
    max_reference_bytes = 1024 * 1024
    reference_formats = None
    max_reference_pixels = None

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants or channel not in self.channels:
            raise ValueError("unknown variant or channel")
        return self.family

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=2, max_prompt_chars=40, max_count=2,
                            settings=(Setting("style", ("plain", "fancy"), "plain"),))

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        return [{"model": self.model_id(spec.variant, spec.channel), "prompt": spec.prompt, **options}]


class NoReferenceAdapter(SmallAdapter):
    """Takes no references; one setting has a hint, the other none."""

    family = "test-norefs"

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=0, max_prompt_chars=40, max_count=2, settings=(
            Setting("thinking_mode", ("on", "off"), "on", hint="generate.thinking_hint"),
            Setting("style", ("plain", "fancy"), "plain")))


def _offer(monkeypatch, adapter: type, label: str) -> None:
    from visuai_atelier.models import catalog

    monkeypatch.setitem(models.ADAPTERS, adapter.family, adapter)
    model = catalog.CatalogModel(adapter.family, label, adapter.family, "")
    monkeypatch.setattr(catalog, "PROVIDERS", (*catalog.PROVIDERS, catalog.Provider("test", "Test Lab", (model,))))


def use_small_model(monkeypatch) -> None:
    """Register SmallAdapter and a provider "Test Lab" offering it as model "Small"."""
    _offer(monkeypatch, SmallAdapter, "Small")


def use_no_reference_model(monkeypatch) -> None:
    """Register NoReferenceAdapter and a provider "Test Lab" offering it as model "No refs"."""
    _offer(monkeypatch, NoReferenceAdapter, "No refs")
