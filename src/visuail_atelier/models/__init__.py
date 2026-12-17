"""Model adapters: one per model family, each turns a GenerationSpec into reAPI payloads."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from .sizes import SizeOption


@dataclass(frozen=True)
class GenerationSpec:
    family: str
    variant: str
    channel: str
    prompt: str
    reference_urls: tuple[str, ...]
    target: SizeOption
    options: Mapping[str, Any]
    count: int


class ModelAdapter(Protocol):
    family: str
    variants: tuple[str, ...]
    channels: tuple[str, ...]
    max_references: int
    max_reference_bytes: int

    def model_id(self, variant: str, channel: str) -> str: ...

    def default_options(self) -> dict[str, Any]: ...

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        """One entry per reAPI task."""
        ...


def get_adapter(family: str) -> ModelAdapter:
    from .gpt_image import GptImageAdapter

    adapters: dict[str, type] = {GptImageAdapter.family: GptImageAdapter}
    if family not in adapters:
        raise ValueError(f"unknown model family: {family}")
    return adapters[family]()
