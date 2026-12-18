"""Backend-independent extraction results with evidence and audit metadata."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class ExtractionSource(str, Enum):
    NATIVE_TEXT = "native_text"
    OCR = "ocr"
    TEXT_LLM = "text_llm"
    VISION_LLM = "vision_llm"


@dataclass(frozen=True)
class BoundingBox:
    left: float
    top: float
    right: float
    bottom: float

    def __post_init__(self) -> None:
        if self.right < self.left or self.bottom < self.top:
            raise ValueError("Bounding box coordinates are inverted")


@dataclass(frozen=True)
class Evidence:
    page: int
    text: str
    source: ExtractionSource
    bounding_box: BoundingBox | None = None

    def __post_init__(self) -> None:
        if self.page < 1:
            raise ValueError("Evidence page numbers are one-based")
        if not self.text.strip():
            raise ValueError("Evidence text cannot be empty")


@dataclass(frozen=True)
class AIUsage:
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost: float = 0.0
    reason: str = ""

    def __post_init__(self) -> None:
        if self.input_tokens < 0 or self.output_tokens < 0:
            raise ValueError("Token counts cannot be negative")
        if self.estimated_cost < 0:
            raise ValueError("Estimated cost cannot be negative")


@dataclass
class ExtractedField:
    value: Any
    confidence: float
    evidence: list[Evidence] = field(default_factory=list)
    validated_by: list[str] = field(default_factory=list)
    review_reasons: list[str] = field(default_factory=list)
    ai_usage: AIUsage | None = None

    def __post_init__(self) -> None:
        if not 0 <= self.confidence <= 1:
            raise ValueError("Field confidence must be between 0 and 1")

    @property
    def needs_review(self) -> bool:
        return bool(self.review_reasons)


@dataclass
class ExtractionResult:
    fields: dict[str, ExtractedField] = field(default_factory=dict)
    schema_name: str = ""
    backend: str = ""
    errors: list[str] = field(default_factory=list)

    @property
    def ai_used(self) -> bool:
        return any(item.ai_usage is not None for item in self.fields.values())

    @property
    def estimated_cost(self) -> float:
        return sum(
            item.ai_usage.estimated_cost
            for item in self.fields.values()
            if item.ai_usage is not None
        )

    @property
    def needs_review(self) -> bool:
        return bool(self.errors) or any(item.needs_review for item in self.fields.values())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
