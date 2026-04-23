"""
Content-hash based cache to avoid reprocessing identical documents.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)


class Cache:
    """Simple file-based cache keyed by content hash."""

    def __init__(self, cache_dir: Path):
        self._dir = cache_dir
        self._dir.mkdir(parents=True, exist_ok=True)

    def _path(self, content_hash: str, stage: str) -> Path:
        return self._dir / f"{content_hash}.{stage}.json"

    def get(self, content_hash: str, stage: str) -> Optional[dict[str, Any]]:
        p = self._path(content_hash, stage)
        if p.exists():
            try:
                return json.loads(p.read_text())
            except Exception:
                return None
        return None

    def set(self, content_hash: str, stage: str, data: dict[str, Any]):
        p = self._path(content_hash, stage)
        try:
            p.write_text(json.dumps(data, ensure_ascii=False, default=str))
        except Exception as e:
            logger.warning("Cache write failed: %s", e)

    def has(self, content_hash: str, stage: str) -> bool:
        return self._path(content_hash, stage).exists()

    def clear(self):
        for p in self._dir.glob("*.json"):
            p.unlink()
