"""
Analyzers — LLM-powered intelligence on top of structured extracted data.

These operate on the *parsed* output (structured JSON), NOT raw text.
The LLM works with clean data, not messy PDFs — this keeps costs low
and lets even cheap/local models produce useful insights.

Domain-specific analyzers are registered by plugins. DocMine provides
the infrastructure (LLM routing, prompt management) but no domain logic.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Callable

from ..core.pipeline import Document, DocType
from ..llm import LLMRouter

logger = logging.getLogger(__name__)

# Registry of analyzers by doc type
_analyzers: dict[str, Callable] = {}


def register_analyzer(doc_type_value: str, fn: Callable):
    """Register an analyzer function for a document type."""
    _analyzers[doc_type_value] = fn
    logger.debug("Registered analyzer for %s", doc_type_value)


def analyze(doc: Document, router: LLMRouter | None = None) -> Document:
    """Run the appropriate analyzer based on document type."""
    if not router:
        return doc

    fn = _analyzers.get(doc.doc_type.value)
    if fn:
        try:
            doc.analysis = fn(doc, router)
            doc.analysis_model = doc.analysis.get("_model", "")
        except Exception as e:
            logger.error("Analysis failed: %s", e)
            doc.analysis = {"error": str(e)}
    return doc


def generic_summarize(doc: Document, router: LLMRouter) -> dict[str, Any]:
    """Generic summarizer — works on any document with parsed data."""
    if not doc.parsed:
        return {"skip_reason": "no parsed data"}

    data_str = json.dumps(doc.parsed, indent=2, default=str)[:4000]
    prompt = f"Summarize the key information from this extracted document data:\n\n{data_str}\n\nReturn JSON with: summary, key_facts (list), and data_quality (good/fair/poor)."

    try:
        response, model = router.route(prompt, complexity="low")
        try:
            result = json.loads(response)
        except json.JSONDecodeError:
            result = {"raw_analysis": response}
        result["_model"] = model
        return result
    except Exception as e:
        return {"error": str(e)}
