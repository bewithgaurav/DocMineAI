"""
DocMine CLI — process documents from the command line.

Usage:
    docmine process document.pdf
    docmine process ./docs/ --analyze
    docmine process ./docs/ --output results.json
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(
        prog="docmine",
        description="DocMine AI — Extract structured intelligence from documents",
    )
    sub = parser.add_subparsers(dest="command")

    # --- process ---
    proc = sub.add_parser("process", help="Process documents")
    proc.add_argument("path", help="File or directory to process")
    proc.add_argument("--analyze", action="store_true", help="Enable LLM analysis (auto-detects models)")
    proc.add_argument("--output", "-o", help="Output JSON file")
    proc.add_argument("--cache-dir", default=".docmine_cache", help="Cache directory")
    proc.add_argument("--no-cache", action="store_true", help="Disable caching")
    proc.add_argument(
        "--ocr-languages",
        default="eng",
        help="Tesseract language codes joined by '+', for example eng+mar (default: eng)",
    )
    proc.add_argument(
        "--ocr-min-text-chars",
        type=int,
        default=100,
        help="OCR PDF pages with fewer embedded text characters (default: 100)",
    )
    proc.add_argument(
        "--ocr-confidence-threshold",
        type=float,
        default=0.6,
        help="Flag OCR pages for review below this mean confidence (default: 0.6)",
    )
    proc.add_argument(
        "--ocr-dpi",
        type=int,
        default=300,
        help="Resolution used to render PDF pages for OCR (default: 300)",
    )
    proc.add_argument("--verbose", "-v", action="store_true")

    args = parser.parse_args()

    if args.command is None:
        parser.print_help()
        return

    if args.verbose:
        logging.basicConfig(level=logging.DEBUG, format="%(asctime)s %(levelname)-8s %(message)s")
    else:
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(message)s")

    from .api import DocMine

    dm = DocMine(
        cache_dir=None if args.no_cache else args.cache_dir,
        auto_llm=args.analyze,
        ocr_languages=args.ocr_languages.split("+"),
        ocr_min_text_chars=args.ocr_min_text_chars,
        ocr_confidence_threshold=args.ocr_confidence_threshold,
        ocr_dpi=args.ocr_dpi,
    )

    target = Path(args.path)
    if target.is_file():
        doc = dm.process(target, skip_analysis=not args.analyze)
        results = [dm.to_json(doc)]
    elif target.is_dir():
        docs = dm.process_dir(target, skip_analysis=not args.analyze)
        results = [dm.to_json(d) for d in docs]
    else:
        print(f"Error: {target} not found", file=sys.stderr)
        sys.exit(1)

    output = json.dumps(results, indent=2, ensure_ascii=False, default=str)

    if args.output:
        Path(args.output).write_text(output)
        print(f"✅ Results saved to {args.output}")
    else:
        print(output)

    # Summary
    total = len(results)
    parsed = sum(1 for r in results if r.get("parsed"))
    analyzed = sum(1 for r in results if r.get("analysis"))
    print(f"\n📊 {total} docs processed | {parsed} parsed | {analyzed} analyzed", file=sys.stderr)


if __name__ == "__main__":
    main()
