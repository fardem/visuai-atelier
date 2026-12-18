"""A small fake model family for tests: few references, short prompt, one channel, one setting."""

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
        return "test-small"

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=2, max_prompt_chars=40, max_count=2,
                            settings=(Setting("style", ("plain", "fancy"), "plain"),))

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        return [{"model": self.model_id(spec.variant, spec.channel), "prompt": spec.prompt, **options}]


def use_small_model(monkeypatch) -> None:
    """Register SmallAdapter and a provider "Test Lab" offering it as model "Small"."""
    from visuai_atelier.models import catalog

    monkeypatch.setitem(models.ADAPTERS, SmallAdapter.family, SmallAdapter)
    small = catalog.Provider("test", "Test Lab", (catalog.CatalogModel("test-small", "Small", "test-small", ""),))
    monkeypatch.setattr(catalog, "PROVIDERS", (*catalog.PROVIDERS, small))
