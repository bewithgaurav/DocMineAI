"""
Document type detectors — fast keyword-based, with LLM fallback.

DocMine ships with only generic detectors (extension-based).
Domain-specific detectors are registered by plugins via the Registry.

Example plugin registration:
    from docmine.core import Registry, DocType

    def detect_invoice(doc):
        text = doc.text.lower()
        if "invoice" in text and "total" in text:
            return DocType("invoice"), 0.8
        return DocType.UNKNOWN, 0.0

    Registry.get().register_detector("invoice", detect_invoice, priority=10)
"""

from __future__ import annotations

import logging
from typing import Any

from ..core.pipeline import DocType, Document

logger = logging.getLogger(__name__)


def detect_by_extension(doc: Document) -> tuple[DocType, float]:
    """Fallback: classify by file extension alone."""
    ext_map = {
        "pdf": DocType.GENERIC_PDF,
        "docx": DocType.GENERIC_DOCX,
        "doc": DocType.GENERIC_DOCX,
        "png": DocType.GENERIC_IMAGE,
        "jpg": DocType.GENERIC_IMAGE,
        "jpeg": DocType.GENERIC_IMAGE,
    }
    doc_type = ext_map.get(doc.file_type, DocType.UNKNOWN)
    return doc_type, 0.3 if doc_type != DocType.UNKNOWN else 0.0


def detect(doc: Document) -> Document:
    """Run all registered detectors and pick the best match."""
    from ..core.registry import Registry

    registry = Registry.get()
    doc_type, confidence = registry.detect(doc)
    doc.doc_type = doc_type
    doc.doc_type_confidence = confidence
    return doc


def register_default_detectors():
    """Register built-in (generic) detectors with the global registry."""
    from ..core.registry import Registry

    registry = Registry.get()
    registry.register_detector("extension_fallback", detect_by_extension, priority=1000)
