import pytest

from docmine import (
    AIUsage,
    EscalationPolicy,
    EscalationStage,
    Evidence,
    ExtractedField,
    ExtractionAssessment,
    ExtractionResult,
    ExtractionSource,
    PolicyMode,
)


def test_validated_native_result_is_accepted_without_ai():
    decision = EscalationPolicy().decide(
        ExtractionAssessment(
            text_available=True,
            native_text=True,
            semantic_confidence=0.94,
            validation_passed=True,
        )
    )

    assert decision.stage is EscalationStage.ACCEPT
    assert decision.requires_credentials is False
    assert decision.cost_tier == "none"


def test_missing_native_text_uses_local_ocr_first():
    decision = EscalationPolicy().decide(
        ExtractionAssessment(text_available=False, native_text=False)
    )

    assert decision.stage is EscalationStage.OCR
    assert decision.requires_credentials is False


def test_readable_ocr_with_uncertain_semantics_uses_cheap_text_llm():
    decision = EscalationPolicy().decide(
        ExtractionAssessment(
            text_available=True,
            native_text=False,
            ocr_attempted=True,
            ocr_confidence=0.91,
            semantic_confidence=0.45,
        )
    )

    assert decision.stage is EscalationStage.TEXT_LLM
    assert decision.cost_tier == "cheap"


def test_weak_ocr_uses_vision_only_when_policy_allows_it():
    assessment = ExtractionAssessment(
        text_available=True,
        native_text=False,
        ocr_attempted=True,
        ocr_confidence=0.2,
    )

    assert EscalationPolicy().decide(assessment).stage is EscalationStage.VISION_LLM
    assert (
        EscalationPolicy(mode=PolicyMode.BUDGET).decide(assessment).stage
        is EscalationStage.TEXT_LLM
    )
    assert (
        EscalationPolicy(mode=PolicyMode.OFFLINE).decide(assessment).stage
        is EscalationStage.MANUAL_REVIEW
    )


def test_page_report_can_feed_policy_directly():
    assessment = ExtractionAssessment.from_page_report(
        {
            "source": "tesseract",
            "text_chars": 42,
            "ocr_confidence": 0.3,
            "needs_review": True,
        }
    )

    assert EscalationPolicy().decide(assessment).stage is EscalationStage.VISION_LLM


def test_result_tracks_evidence_ai_usage_cost_and_review_state():
    result = ExtractionResult(
        schema_name="catalogue-item",
        backend="xberg",
        fields={
            "sku": ExtractedField(
                value="TILE-42",
                confidence=0.88,
                evidence=[
                    Evidence(
                        page=2,
                        text="SKU: TILE-42",
                        source=ExtractionSource.OCR,
                    )
                ],
                validated_by=["non_empty"],
                ai_usage=AIUsage(
                    provider="openai-compatible",
                    model="cheap-text-model",
                    input_tokens=120,
                    output_tokens=20,
                    estimated_cost=0.001,
                    reason="semantic_mapping_required",
                ),
            ),
            "price": ExtractedField(
                value=None,
                confidence=0.2,
                review_reasons=["required_field_missing"],
            ),
        },
    )

    assert result.ai_used is True
    assert result.estimated_cost == 0.001
    assert result.needs_review is True
    assert result.to_dict()["fields"]["sku"]["evidence"][0]["page"] == 2


@pytest.mark.parametrize("confidence", [-0.1, 1.1])
def test_field_confidence_must_be_normalized(confidence):
    with pytest.raises(ValueError):
        ExtractedField(value="x", confidence=confidence)
