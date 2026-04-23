"""
OCR extraction for scanned/image-based PDFs.
Falls back to Tesseract when pdfplumber finds no text.
"""

from __future__ import annotations

import logging
import os
import subprocess
import tempfile
from typing import Any

from ..core.pipeline import Document

logger = logging.getLogger(__name__)


def _has_text(doc: Document) -> bool:
    """Check if the document already has usable text."""
    return bool(doc.text and len(doc.text.strip()) > 100)


def _ocr_page_tesseract(raw_bytes: bytes, page_num: int, dpi: int = 300) -> str:
    """OCR a single page using pymupdf → PIL → Tesseract."""
    try:
        import pymupdf
        from PIL import Image
    except ImportError:
        logger.warning("pymupdf or Pillow not installed — OCR unavailable")
        return ""

    try:
        pdf = pymupdf.open(stream=raw_bytes, filetype="pdf")
        if page_num >= len(pdf):
            return ""
        
        page = pdf[page_num]
        pix = page.get_pixmap(dpi=dpi)
        img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        pdf.close()

        # Save as TIFF for Tesseract
        with tempfile.NamedTemporaryFile(suffix=".tiff", delete=False) as f:
            tiff_path = f.name
        img.save(tiff_path, "TIFF")

        try:
            result = subprocess.run(
                ["tesseract", tiff_path, "stdout", "--oem", "1", "--psm", "6"],
                capture_output=True, text=True, timeout=60,
            )
            return result.stdout
        finally:
            os.unlink(tiff_path)

    except Exception as e:
        logger.warning("OCR failed on page %d: %s", page_num + 1, e)
        return ""


def ocr_extract(doc: Document) -> Document:
    """OCR fallback: extract text via Tesseract when PDF has no embedded text.
    
    Only runs if the document has < 100 chars of text (likely scanned).
    Replaces doc.text and doc.pages with OCR output.
    """
    if _has_text(doc):
        logger.debug("Skipping OCR — document already has text")
        return doc

    if doc.file_type != "pdf":
        return doc

    # Check tesseract availability
    try:
        subprocess.run(["tesseract", "--version"], capture_output=True, timeout=5)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        doc.errors.append("Tesseract not found — cannot OCR scanned PDF")
        return doc

    try:
        import pymupdf
        pdf = pymupdf.open(stream=doc.raw_bytes, filetype="pdf")
        num_pages = len(pdf)
        pdf.close()
    except Exception as e:
        doc.errors.append(f"Failed to open PDF for OCR: {e}")
        return doc

    logger.info("Running OCR on %d pages (scanned PDF detected)", num_pages)

    pages_text = []
    for i in range(num_pages):
        text = _ocr_page_tesseract(doc.raw_bytes, i)
        pages_text.append(text)
        if text:
            logger.debug("Page %d: %d chars via OCR", i + 1, len(text))

    doc.pages = pages_text
    doc.text = "\n\n".join(f"--- Page {i+1} ---\n{p}" for i, p in enumerate(pages_text) if p)
    doc.metadata["ocr"] = True
    doc.metadata["ocr_engine"] = "tesseract"

    return doc
