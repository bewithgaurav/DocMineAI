"""
Core pipeline — the backbone of DocMine.

Pipeline stages:
  1. Ingest    — load document bytes, compute content hash
  2. Detect    — classify document type (keyword → LLM fallback)
  3. Extract   — deterministic extraction (text, tables, metadata) — NO LLM
  4. Parse     — type-specific structured extraction (schema-driven)
  5. Validate  — JSON Schema validation on parsed output
  6. Analyze   — LLM-powered intelligence (optional, tiered)
  7. Output    — structured JSON/YAML

Each stage is a callable that receives a Document and returns it enriched.
Stages can be skipped, reordered, or extended via the registry.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


class DocType(str, Enum):
    """Known document types. Extend via register_type() for domain-specific types."""
    UNKNOWN = "unknown"
    GENERIC_PDF = "generic_pdf"
    GENERIC_DOCX = "generic_docx"
    GENERIC_IMAGE = "generic_image"

    @classmethod
    def _missing_(cls, value):
        """Allow dynamic types registered by plugins."""
        obj = str.__new__(cls, value)
        obj._value_ = value
        obj._name_ = value.upper().replace("-", "_")
        return obj


@dataclass
class Document:
    """Central document object that flows through the pipeline.
    
    Each stage enriches it with more data. Immutable inputs (path, raw_bytes,
    content_hash) are set at ingest; everything else accumulates.
    """
    # --- Ingest ---
    path: Path
    raw_bytes: bytes = field(repr=False, default=b"")
    content_hash: str = ""
    file_type: str = ""           # extension-based: pdf, docx, png, ...
    size_bytes: int = 0

    # --- Detect ---
    doc_type: DocType = DocType.UNKNOWN
    doc_type_confidence: float = 0.0

    # --- Extract (deterministic) ---
    text: str = ""                # full extracted text
    pages: list[str] = field(default_factory=list)   # per-page text
    page_extraction: list[dict[str, Any]] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)  # raw tables
    metadata: dict[str, Any] = field(default_factory=dict)

    # --- Parse (structured) ---
    parsed: dict[str, Any] = field(default_factory=dict)  # schema-validated output
    parse_errors: list[str] = field(default_factory=list)

    # --- Analyze (LLM) ---
    analysis: dict[str, Any] = field(default_factory=dict)
    analysis_model: str = ""
    analysis_cost: float = 0.0

    # --- Pipeline metadata ---
    stages_completed: list[str] = field(default_factory=list)
    timings: dict[str, float] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


class Pipeline:
    """Orchestrates document processing through registered stages."""

    def __init__(self):
        self._stages: list[tuple[str, callable]] = []

    def add_stage(self, name: str, fn: callable) -> "Pipeline":
        """Register a processing stage."""
        self._stages.append((name, fn))
        return self

    def process(self, doc: Document) -> Document:
        """Run all stages sequentially."""
        for name, fn in self._stages:
            t0 = time.perf_counter()
            try:
                doc = fn(doc)
                doc.stages_completed.append(name)
            except Exception as e:
                logger.error("Stage '%s' failed: %s", name, e)
                doc.errors.append(f"{name}: {e}")
            doc.timings[name] = round(time.perf_counter() - t0, 4)
        return doc

    def process_batch(self, docs: list[Document]) -> list[Document]:
        """Process multiple documents."""
        return [self.process(doc) for doc in docs]


def ingest(path: str | Path) -> Document:
    """Stage 1: Load file and compute content hash."""
    path = Path(path)
    raw = path.read_bytes()
    content_hash = hashlib.sha256(raw).hexdigest()
    return Document(
        path=path,
        raw_bytes=raw,
        content_hash=content_hash,
        file_type=path.suffix.lower().lstrip("."),
        size_bytes=len(raw),
    )
