"""
Registry — pluggable document type detection and parser routing.

Domain packages (e.g. docmine.parsers.rera) register their detectors
and parsers here so the pipeline can discover them automatically.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from .pipeline import DocType, Document

logger = logging.getLogger(__name__)


# Type aliases
Detector = Callable[[Document], tuple[DocType, float]]  # returns (type, confidence)
Parser = Callable[[Document], dict[str, Any]]            # returns structured data


class Registry:
    """Global registry for document detectors and parsers."""

    _instance: Optional["Registry"] = None

    def __init__(self):
        self._detectors: list[tuple[str, Detector, int]] = []  # (name, fn, priority)
        self._parsers: dict[DocType, tuple[str, Parser]] = {}  # type → (name, fn)

    @classmethod
    def get(cls) -> "Registry":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    @classmethod
    def reset(cls):
        """Reset for testing."""
        cls._instance = None

    # --- Detectors ---

    def register_detector(self, name: str, fn: Detector, priority: int = 100):
        """Register a document type detector. Lower priority = runs first."""
        self._detectors.append((name, fn, priority))
        self._detectors.sort(key=lambda x: x[2])
        logger.debug("Registered detector '%s' (priority=%d)", name, priority)

    def detect(self, doc: Document) -> tuple[DocType, float]:
        """Run detectors in priority order. First high-confidence match wins."""
        best_type = DocType.UNKNOWN
        best_conf = 0.0

        for name, fn, _ in self._detectors:
            try:
                doc_type, confidence = fn(doc)
                if confidence > best_conf:
                    best_type = doc_type
                    best_conf = confidence
                if confidence >= 0.9:
                    break  # High confidence — no need to keep checking
            except Exception as e:
                logger.warning("Detector '%s' failed: %s", name, e)

        return best_type, best_conf

    # --- Parsers ---

    def register_parser(self, doc_type: DocType, name: str, fn: Parser):
        """Register a parser for a document type."""
        self._parsers[doc_type] = (name, fn)
        logger.debug("Registered parser '%s' for %s", name, doc_type.value)

    def get_parser(self, doc_type: DocType) -> Optional[Parser]:
        """Get the parser for a document type."""
        entry = self._parsers.get(doc_type)
        return entry[1] if entry else None

    @property
    def registered_types(self) -> list[DocType]:
        return list(self._parsers.keys())
