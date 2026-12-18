"""Auditable cost-aware escalation policy independent of extraction backends."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class EscalationStage(str, Enum):
    ACCEPT = "accept"
    OCR = "ocr"
    TEXT_LLM = "text_llm"
    VISION_LLM = "vision_llm"
    MANUAL_REVIEW = "manual_review"


class PolicyMode(str, Enum):
    OFFLINE = "offline"
    BUDGET = "budget"
    BALANCED = "balanced"
    MAXIMUM_ACCURACY = "maximum_accuracy"


@dataclass(frozen=True)
class ExtractionAssessment:
    """Signals used to decide the cheapest next processing stage."""

    text_available: bool
    native_text: bool
    ocr_attempted: bool = False
    ocr_confidence: float | None = None
    semantic_confidence: float | None = None
    layout_confidence: float | None = None
    validation_passed: bool = False

    def __post_init__(self) -> None:
        for name in ("ocr_confidence", "semantic_confidence", "layout_confidence"):
            value = getattr(self, name)
            if value is not None and not 0 <= value <= 1:
                raise ValueError(f"{name} must be between 0 and 1")

    @classmethod
    def from_page_report(cls, report: dict[str, Any]) -> "ExtractionAssessment":
        source = report.get("source")
        return cls(
            text_available=bool(report.get("text_chars", 0)),
            native_text=source == "pdf_text",
            ocr_attempted=source == "tesseract" or report.get("ocr_confidence") is not None,
            ocr_confidence=report.get("ocr_confidence"),
            validation_passed=not report.get("needs_review", False),
        )


@dataclass(frozen=True)
class EscalationDecision:
    stage: EscalationStage
    reasons: tuple[str, ...]
    requires_credentials: bool
    cost_tier: str


@dataclass(frozen=True)
class EscalationPolicy:
    mode: PolicyMode = PolicyMode.BALANCED
    semantic_accept_threshold: float = 0.85
    ocr_accept_threshold: float = 0.60
    layout_accept_threshold: float = 0.70

    def __post_init__(self) -> None:
        for name in (
            "semantic_accept_threshold",
            "ocr_accept_threshold",
            "layout_accept_threshold",
        ):
            if not 0 <= getattr(self, name) <= 1:
                raise ValueError(f"{name} must be between 0 and 1")

    @property
    def allows_text_llm(self) -> bool:
        return self.mode is not PolicyMode.OFFLINE

    @property
    def allows_vision_llm(self) -> bool:
        return self.mode in {PolicyMode.BALANCED, PolicyMode.MAXIMUM_ACCURACY}

    def decide(self, assessment: ExtractionAssessment) -> EscalationDecision:
        semantic_ok = (
            assessment.semantic_confidence is not None
            and assessment.semantic_confidence >= self.semantic_accept_threshold
        )
        if assessment.validation_passed and (
            assessment.semantic_confidence is None or semantic_ok
        ):
            return EscalationDecision(
                EscalationStage.ACCEPT,
                ("validation_passed",),
                requires_credentials=False,
                cost_tier="none",
            )

        if not assessment.native_text and not assessment.ocr_attempted:
            return EscalationDecision(
                EscalationStage.OCR,
                ("native_text_unavailable",),
                requires_credentials=False,
                cost_tier="local",
            )

        ocr_is_weak = (
            assessment.ocr_attempted
            and (
                not assessment.text_available
                or assessment.ocr_confidence is None
                or assessment.ocr_confidence < self.ocr_accept_threshold
            )
        )
        layout_is_weak = (
            assessment.layout_confidence is not None
            and assessment.layout_confidence < self.layout_accept_threshold
        )
        if (ocr_is_weak or layout_is_weak) and self.allows_vision_llm:
            reasons = []
            if ocr_is_weak:
                reasons.append("ocr_quality_insufficient")
            if layout_is_weak:
                reasons.append("layout_quality_insufficient")
            return EscalationDecision(
                EscalationStage.VISION_LLM,
                tuple(reasons),
                requires_credentials=True,
                cost_tier="expensive",
            )

        if assessment.text_available and self.allows_text_llm:
            reason = (
                "semantic_confidence_insufficient"
                if assessment.semantic_confidence is not None
                else "semantic_mapping_required"
            )
            return EscalationDecision(
                EscalationStage.TEXT_LLM,
                (reason,),
                requires_credentials=True,
                cost_tier="cheap",
            )

        reasons = []
        if ocr_is_weak:
            reasons.append("ocr_quality_insufficient")
        if layout_is_weak:
            reasons.append("layout_quality_insufficient")
        if not assessment.text_available:
            reasons.append("text_unavailable")
        if self.mode is PolicyMode.OFFLINE:
            reasons.append("ai_disabled")
        elif not self.allows_vision_llm:
            reasons.append("vision_ai_disabled")
        return EscalationDecision(
            EscalationStage.MANUAL_REVIEW,
            tuple(reasons) or ("validation_failed",),
            requires_credentials=False,
            cost_tier="none",
        )
