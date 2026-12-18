from types import SimpleNamespace

import pymupdf

from docmine.core.pipeline import ingest
from docmine.extractors import extract
from docmine.extractors import ocr


def _make_mixed_pdf(tmp_path):
    pdf = pymupdf.open()
    text_page = pdf.new_page()
    text_page.insert_textbox(
        pymupdf.Rect(50, 50, 550, 750),
        "Embedded English text " * 20,
        fontsize=12,
    )
    pdf.new_page()
    path = tmp_path / "mixed.pdf"
    path.write_bytes(pdf.tobytes())
    pdf.close()
    return ingest(path)


def _mock_languages(monkeypatch, languages):
    monkeypatch.setattr(
        ocr.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(
            returncode=0,
            stdout="List of available languages in \"/tessdata/\" (2):\n" + "\n".join(languages),
            stderr="",
        ),
    )


def test_ocr_only_runs_for_pages_with_sparse_embedded_text(tmp_path, monkeypatch):
    document = _make_mixed_pdf(tmp_path)
    _mock_languages(monkeypatch, ["eng", "mar"])
    calls = []

    def fake_ocr(raw_bytes, page_num, dpi, languages):
        calls.append((page_num, dpi, languages))
        return "Marathi OCR content", 0.91

    monkeypatch.setattr(ocr, "_ocr_page_tesseract", fake_ocr)

    extract(document, ocr_languages=["eng", "mar"])

    assert calls == [(1, 300, ["eng", "mar"])]
    assert document.page_extraction[0]["source"] == "pdf_text"
    assert document.page_extraction[0]["needs_review"] is False
    assert document.page_extraction[1]["source"] == "tesseract"
    assert document.page_extraction[1]["ocr_confidence"] == 0.91
    assert "Marathi OCR content" in document.text


def test_low_ocr_confidence_marks_page_for_review(tmp_path, monkeypatch):
    document = _make_mixed_pdf(tmp_path)
    _mock_languages(monkeypatch, ["eng"])
    monkeypatch.setattr(
        ocr,
        "_ocr_page_tesseract",
        lambda *args: ("uncertain OCR", 0.24),
    )

    extract(document, ocr_confidence_threshold=0.6)

    page = document.page_extraction[1]
    assert page["source"] == "tesseract"
    assert page["needs_review"] is True
    assert "low_ocr_confidence" in page["review_reasons"]


def test_missing_language_data_is_reported_without_running_ocr(tmp_path, monkeypatch):
    document = _make_mixed_pdf(tmp_path)
    _mock_languages(monkeypatch, ["eng"])
    monkeypatch.setattr(
        ocr,
        "_ocr_page_tesseract",
        lambda *args: (_ for _ in ()).throw(AssertionError("OCR must not run")),
    )

    extract(document, ocr_languages=["eng", "mar"])

    assert any("mar" in error for error in document.errors)
    assert document.page_extraction[1]["needs_review"] is True
    assert document.page_extraction[1]["review_reasons"] == ["ocr_language_unavailable"]


def test_tesseract_tsv_parsing_returns_text_and_mean_word_confidence(tmp_path, monkeypatch):
    document = _make_mixed_pdf(tmp_path)
    tsv = (
        "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        "5\t1\t1\t1\t1\t1\t0\t0\t20\t10\t90.000000\tfirst\n"
        "5\t1\t1\t1\t1\t2\t25\t0\t20\t10\t70.000000\tline\n"
        "5\t1\t1\t1\t2\t1\t0\t20\t20\t10\t100.000000\tsecond\n"
    )
    monkeypatch.setattr(
        ocr.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout=tsv, stderr=""),
    )

    text, confidence = ocr._ocr_page_tesseract(
        document.raw_bytes,
        page_num=1,
        dpi=100,
        languages=["eng"],
    )

    assert text == "first line\nsecond"
    assert round(confidence, 6) == 0.866667
