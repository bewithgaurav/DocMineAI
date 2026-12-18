"""
Deterministic PDF extraction — text, tables, metadata.
No LLM involved. This is the workhorse.
"""

from __future__ import annotations

import io
import logging

from ..core.pipeline import Document

logger = logging.getLogger(__name__)


def extract_pdf(doc: Document) -> Document:
    """Extract text, tables, and metadata from a PDF document."""
    try:
        import pdfplumber
    except ImportError:
        doc.errors.append("pdfplumber not installed: pip install pdfplumber")
        return doc

    pages_text = []
    all_tables = []

    try:
        with pdfplumber.open(io.BytesIO(doc.raw_bytes)) as pdf:
            for i, page in enumerate(pdf.pages):
                text = page.extract_text() or ""
                pages_text.append(text)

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

            meta = pdf.metadata or {}
            doc.metadata = {
                "pages": len(pdf.pages),
                "title": meta.get("Title", ""),
                "author": meta.get("Author", ""),
                "creator": meta.get("Creator", ""),
                "producer": meta.get("Producer", ""),
                "creation_date": str(meta.get("CreationDate", "")),
            }
    except Exception as e:
        doc.errors.append(f"Failed to extract PDF: {e}")
        return doc

    doc.pages = pages_text
    doc.page_extraction = [
        {
            "page": i + 1,
            "source": "pdf_text",
            "embedded_text_chars": len(text.strip()),
            "text_chars": len(text.strip()),
            "ocr_confidence": None,
            "needs_review": False,
            "review_reasons": [],
        }
        for i, text in enumerate(pages_text)
    ]
    _refresh_document_text(doc)
    doc.tables = all_tables

    return doc


def _refresh_document_text(doc: Document) -> None:
    doc.text = "\n\n".join(
        f"--- Page {i + 1} ---\n{text}"
        for i, text in enumerate(doc.pages)
        if text.strip()
    )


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


def extract(
    doc: Document,
    *,
    ocr_languages: list[str] | None = None,
    ocr_min_text_chars: int = 100,
    ocr_confidence_threshold: float = 0.6,
    ocr_dpi: int = 300,
) -> Document:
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

    if doc.file_type == "pdf":
        from .ocr import ocr_extract
        doc = ocr_extract(
            doc,
            languages=ocr_languages,
            min_text_chars=ocr_min_text_chars,
            confidence_threshold=ocr_confidence_threshold,
            dpi=ocr_dpi,
        )

    return doc
