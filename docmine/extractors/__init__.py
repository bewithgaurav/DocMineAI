"""
Deterministic PDF extraction — text, tables, metadata.
No LLM involved. This is the workhorse.
"""

from __future__ import annotations

import io
import logging
from typing import Any, Optional

from ..core.pipeline import Document

logger = logging.getLogger(__name__)

# Vision extractor (lazy import)
_vision_extractor: Optional[Any] = None


def extract_pdf(doc: Document) -> Document:
    """Extract text, tables, and metadata from a PDF document."""
    try:
        import pdfplumber
    except ImportError:
        doc.errors.append("pdfplumber not installed: pip install pdfplumber")
        return doc

    try:
        pdf = pdfplumber.open(io.BytesIO(doc.raw_bytes))
    except Exception as e:
        doc.errors.append(f"Failed to open PDF: {e}")
        return doc

    pages_text = []
    all_tables = []

    for i, page in enumerate(pdf.pages):
        # Text
        text = page.extract_text() or ""
        pages_text.append(text)

        # Tables
        try:
            tables = page.extract_tables()
            for table in tables:
                if table:
                    all_tables.append({
                        "page": i + 1,
                        "rows": table,
                    })
        except Exception as e:
            logger.debug("Table extraction failed on page %d: %s", i + 1, e)

    doc.pages = pages_text
    doc.text = "\n\n".join(f"--- Page {i+1} ---\n{p}" for i, p in enumerate(pages_text) if p)
    doc.tables = all_tables

    # Metadata
    meta = pdf.metadata or {}
    doc.metadata = {
        "pages": len(pdf.pages),
        "title": meta.get("Title", ""),
        "author": meta.get("Author", ""),
        "creator": meta.get("Creator", ""),
        "producer": meta.get("Producer", ""),
        "creation_date": str(meta.get("CreationDate", "")),
    }

    pdf.close()
    return doc


def extract_text_file(doc: Document) -> Document:
    """Extract from plain text files."""
    try:
        doc.text = doc.raw_bytes.decode("utf-8")
        doc.pages = [doc.text]
    except UnicodeDecodeError:
        doc.text = doc.raw_bytes.decode("latin-1")
        doc.pages = [doc.text]
    return doc


def extract_docx(doc: Document) -> Document:
    """Extract text from DOCX files."""
    try:
        from docx import Document as DocxDocument
    except ImportError:
        doc.errors.append("python-docx not installed: pip install python-docx")
        return doc

    try:
        docx_doc = DocxDocument(io.BytesIO(doc.raw_bytes))
        paragraphs = [p.text for p in docx_doc.paragraphs if p.text.strip()]
        doc.text = "\n".join(paragraphs)
        doc.pages = [doc.text]  # DOCX doesn't have pages
    except Exception as e:
        doc.errors.append(f"DOCX extraction failed: {e}")
    return doc


def extract(doc: Document) -> Document:
    """Route to the appropriate extractor based on file type."""
    extractors = {
        "pdf": extract_pdf,
        "txt": extract_text_file,
        "docx": extract_docx,
        "doc": extract_docx,
    }
    fn = extractors.get(doc.file_type)
    if fn:
        doc = fn(doc)
    else:
        doc.errors.append(f"No extractor for file type: {doc.file_type}")
        return doc

    # OCR fallback for scanned PDFs
    if doc.file_type == "pdf" and not doc.text.strip():
        from .ocr import ocr_extract
        doc = ocr_extract(doc)

    return doc
