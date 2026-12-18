"""DocMine AI — Extract structured intelligence from any document."""

from .api import DocMine
from .core import (
    AIUsage,
    BoundingBox,
    EscalationDecision,
    EscalationPolicy,
    EscalationStage,
    Evidence,
    ExtractedField,
    ExtractionAssessment,
    ExtractionResult,
    ExtractionSource,
    PolicyMode,
)

__version__ = "2.0.0-dev"

__all__ = [
    "AIUsage",
    "BoundingBox",
    "DocMine",
    "EscalationDecision",
    "EscalationPolicy",
    "EscalationStage",
    "Evidence",
    "ExtractedField",
    "ExtractionAssessment",
    "ExtractionResult",
    "ExtractionSource",
    "PolicyMode",
    "__version__",
]
