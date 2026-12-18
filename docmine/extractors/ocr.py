"""Page-level OCR fallback for PDFs with missing or sparse embedded text."""

from __future__ import annotations

import csv
import io
import logging
import re
import subprocess
import tempfile
from pathlib import Path

from ..core.pipeline import Document

logger = logging.getLogger(__name__)


def _normalize_languages(languages: list[str] | None) -> list[str]:
    values = languages or ["eng"]
    normalized = [part.strip() for value in values for part in value.split("+") if part.strip()]
    if not normalized or any(not re.fullmatch(r"[A-Za-z0-9_]+", language) for language in normalized):
        raise ValueError("OCR languages must be Tesseract language codes such as ['eng', 'mar']")
    return normalized


def _available_languages() -> set[str]:
    result = subprocess.run(
        ["tesseract", "--list-langs"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Tesseract could not list installed languages")
    return {line.strip() for line in result.stdout.splitlines()[1:] if line.strip()}


def _ocr_page_tesseract(
    raw_bytes: bytes,
    page_num: int,
    dpi: int,
    languages: list[str],
) -> tuple[str, float | None]:
    """OCR one PDF page and return its text and mean word confidence."""
    try:
        import pymupdf
    except ImportError as e:
        raise ImportError(
            "PyMuPDF is required for scanned-PDF OCR. "
            "Install with: pip install 'docmine[ocr]'"
        ) from e

    with pymupdf.open(stream=raw_bytes, filetype="pdf") as pdf:
        if page_num >= len(pdf):
            raise IndexError(f"PDF page {page_num + 1} does not exist")
        image_bytes = pdf[page_num].get_pixmap(dpi=dpi, alpha=False).tobytes("png")

    with tempfile.TemporaryDirectory(prefix="docmine-ocr-") as temp_dir:
        image_path = Path(temp_dir) / "page.png"
        image_path.write_bytes(image_bytes)
        result = subprocess.run(
            [
                "tesseract",
                str(image_path),
                "stdout",
                "--oem",
                "1",
                "--psm",
                "6",
                "-l",
                "+".join(languages),
                "tsv",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )

    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "Tesseract returned a non-zero exit code")

    lines: dict[tuple[str, str, str], list[str]] = {}
    confidences = []
    for row in csv.DictReader(io.StringIO(result.stdout), delimiter="\t"):
        text = row.get("text", "").strip()
        if not text:
            continue
        key = (row.get("block_num", ""), row.get("par_num", ""), row.get("line_num", ""))
        lines.setdefault(key, []).append(text)
        try:
            confidence = float(row.get("conf", ""))
        except ValueError:
            continue
        if confidence >= 0:
            confidences.append(confidence / 100)

    text = "\n".join(" ".join(words) for words in lines.values())
    mean_confidence = sum(confidences) / len(confidences) if confidences else None
    return text, mean_confidence


def ocr_extract(
    doc: Document,
    *,
    languages: list[str] | None = None,
    min_text_chars: int = 100,
    confidence_threshold: float = 0.6,
    dpi: int = 300,
) -> Document:
    """OCR only PDF pages whose embedded text is shorter than the configured minimum."""
    if doc.file_type != "pdf":
        return doc

    if min_text_chars < 1:
        raise ValueError("min_text_chars must be at least 1")
    if not 0 <= confidence_threshold <= 1:
        raise ValueError("confidence_threshold must be between 0 and 1")
    if dpi < 1:
        raise ValueError("dpi must be at least 1")

    requested_languages = _normalize_languages(languages)
    if len(doc.page_extraction) != len(doc.pages):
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
            for i, text in enumerate(doc.pages)
        ]

    pages_to_ocr = [
        i for i, text in enumerate(doc.pages)
        if len(text.strip()) < min_text_chars
    ]
    if not pages_to_ocr:
        return doc

    doc.metadata["ocr_languages_requested"] = requested_languages
    doc.metadata["ocr_min_text_chars"] = min_text_chars

    try:
        available_languages = _available_languages()
    except (FileNotFoundError, subprocess.TimeoutExpired, RuntimeError) as e:
        message = f"Tesseract unavailable — cannot OCR {len(pages_to_ocr)} PDF page(s): {e}"
        logger.warning(message)
        doc.errors.append(message)
        for i in pages_to_ocr:
            doc.page_extraction[i]["needs_review"] = True
            doc.page_extraction[i]["review_reasons"] = ["ocr_unavailable"]
        return doc

    missing_languages = sorted(set(requested_languages) - available_languages)
    if missing_languages:
        message = (
            "Tesseract language data missing for "
            f"{', '.join(missing_languages)}; install the matching traineddata before OCR"
        )
        logger.warning(message)
        doc.errors.append(message)
        for i in pages_to_ocr:
            doc.page_extraction[i]["needs_review"] = True
            doc.page_extraction[i]["review_reasons"] = ["ocr_language_unavailable"]
        return doc

    logger.info("Running Tesseract OCR on %d of %d PDF pages", len(pages_to_ocr), len(doc.pages))
    for i in pages_to_ocr:
        report = doc.page_extraction[i]
        try:
            text, confidence = _ocr_page_tesseract(doc.raw_bytes, i, dpi, requested_languages)
        except Exception as e:
            message = f"OCR failed on page {i + 1}: {e}"
            logger.warning(message)
            doc.errors.append(message)
            report.update({
                "needs_review": True,
                "review_reasons": ["insufficient_embedded_text", "ocr_failed"],
                "ocr_languages": requested_languages,
            })
            continue

        report["ocr_confidence"] = confidence
        report["ocr_languages"] = requested_languages
        reasons = []
        if text.strip():
            doc.pages[i] = text
            report["source"] = "tesseract"
            report["text_chars"] = len(text.strip())
            doc.metadata["ocr"] = True
            doc.metadata["ocr_engine"] = "tesseract"
            if confidence is None:
                reasons.append("ocr_confidence_unavailable")
            elif confidence < confidence_threshold:
                reasons.append("low_ocr_confidence")
        else:
            reasons.extend(["insufficient_embedded_text", "no_ocr_text"])

        report["needs_review"] = bool(reasons)
        report["review_reasons"] = reasons

    doc.metadata["ocr_confidence_threshold"] = confidence_threshold
    doc.metadata["ocr_dpi"] = dpi
    from . import _refresh_document_text
    _refresh_document_text(doc)

    return doc
