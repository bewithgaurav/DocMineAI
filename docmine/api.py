"""
DocMine AI — high-level API.

Usage:
    from docmine import DocMine
    
    dm = DocMine()
    result = dm.process("path/to/document.pdf")
    print(result.parsed)        # structured data (no LLM)
    print(result.analysis)      # LLM insights (optional)
    
    # Batch
    results = dm.process_dir("path/to/docs/")
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from .core import Pipeline, Document, DocType, Registry, Cache, ingest
from .extractors import extract
from .detectors import detect, register_default_detectors
from .analyzers import analyze
from .llm import LLMRouter

logger = logging.getLogger(__name__)


class DocMine:
    """Main entry point for document processing."""

    def __init__(
        self,
        cache_dir: str | Path | None = None,
        llm_router: LLMRouter | None = None,
        auto_llm: bool = False,
        plugins: list[callable] | None = None,
        ocr_languages: list[str] | None = None,
        ocr_min_text_chars: int = 100,
        ocr_confidence_threshold: float = 0.6,
        ocr_dpi: int = 300,
    ):
        """Initialize DocMine.
        
        Args:
            cache_dir: Directory for content-hash cache. None = no caching.
            llm_router: Pre-configured LLM router. None = extraction only.
            auto_llm: Auto-detect and configure available LLMs.
            plugins: List of plugin registration functions to call.
                     Each should accept no args and register detectors/parsers
                     with the global Registry.
            ocr_languages: Tesseract languages to use for scanned PDF pages.
            ocr_min_text_chars: OCR pages with fewer embedded text characters.
            ocr_confidence_threshold: Minimum mean Tesseract word confidence.
            ocr_dpi: Resolution for rendering pages before OCR.
        """
        self._cache = Cache(Path(cache_dir)) if cache_dir else None
        self._router = llm_router or (LLMRouter.auto_configure() if auto_llm else None)
        self._ocr_options = {
            "ocr_languages": ocr_languages,
            "ocr_min_text_chars": ocr_min_text_chars,
            "ocr_confidence_threshold": ocr_confidence_threshold,
            "ocr_dpi": ocr_dpi,
        }

        # Register default (generic) detectors
        register_default_detectors()

        # Register domain plugins
        if plugins:
            for plugin_fn in plugins:
                plugin_fn()

        self._registry = Registry.get()

    def process(self, path: str | Path, skip_analysis: bool = False) -> Document:
        """Process a single document through the full pipeline."""
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Document not found: {path}")

        # Stage 1: Ingest
        doc = ingest(path)

        # Check cache
        if self._cache:
            cached = self._cache.get(doc.content_hash, "parsed")
            if cached:
                logger.info("Cache hit for %s", path.name)
                doc.parsed = cached
                doc.stages_completed.append("cache_hit")
                if not skip_analysis and self._router:
                    doc = analyze(doc, self._router)
                return doc

        # Stage 2: Extract (deterministic)
        doc = extract(doc, **self._ocr_options)

        # Stage 3: Detect document type
        doc = detect(doc)
        logger.info("Detected %s as %s (confidence=%.2f)",
                     path.name, doc.doc_type.value, doc.doc_type_confidence)

        # Stage 4: Parse (type-specific)
        parser = self._registry.get_parser(doc.doc_type)
        if parser:
            try:
                doc.parsed = parser(doc)
                doc.stages_completed.append("parse")
            except Exception as e:
                logger.error("Parser failed: %s", e)
                doc.parse_errors.append(str(e))
        else:
            logger.info("No parser registered for %s", doc.doc_type.value)

        # Cache parsed output
        if self._cache and doc.parsed:
            self._cache.set(doc.content_hash, "parsed", doc.parsed)

        # Stage 5: Analyze (LLM, optional)
        if not skip_analysis and self._router:
            doc = analyze(doc, self._router)
            doc.stages_completed.append("analyze")

        return doc

    def process_dir(self, dir_path: str | Path, extensions: list[str] | None = None,
                    skip_analysis: bool = False) -> list[Document]:
        """Process all documents in a directory."""
        dir_path = Path(dir_path)
        extensions = extensions or [".pdf", ".docx", ".txt"]

        files = [f for f in dir_path.rglob("*") if f.suffix.lower() in extensions]
        logger.info("Found %d documents in %s", len(files), dir_path)

        results = []
        for f in sorted(files):
            try:
                doc = self.process(f, skip_analysis=skip_analysis)
                results.append(doc)
            except Exception as e:
                logger.error("Failed to process %s: %s", f.name, e)

        return results

    def to_json(self, doc: Document) -> dict[str, Any]:
        """Export document results as JSON-serializable dict."""
        return {
            "file": str(doc.path),
            "content_hash": doc.content_hash,
            "file_type": doc.file_type,
            "doc_type": doc.doc_type.value,
            "doc_type_confidence": doc.doc_type_confidence,
            "text_length": len(doc.text),
            "page_extraction": doc.page_extraction,
            "tables_found": len(doc.tables),
            "pages": len(doc.pages),
            "parsed": doc.parsed,
            "analysis": doc.analysis,
            "analysis_model": doc.analysis_model,
            "stages": doc.stages_completed,
            "timings": doc.timings,
            "errors": doc.errors,
        }
