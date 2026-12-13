"""Local JSON disk cache with TTL and atomic writes."""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from fontdeck.config import get_cache_dir


class CatalogCache:
    """Simple file-backed JSON cache for provider catalogs."""

    def __init__(self, cache_dir: Path | None = None) -> None:
        self.cache_dir = cache_dir or get_cache_dir()

    def _path_for(self, key: str) -> Path:
        safe_key = "".join(c if c.isalnum() or c in "-_" else "_" for c in key)
        return self.cache_dir / f"{safe_key}.json"

    def get(self, key: str, ttl_seconds: int, *, allow_stale: bool = False) -> Any | None:
        """Return cached payload if present and within TTL (or stale if allowed)."""
        path = self._path_for(key)
        if not path.is_file():
            return None
        try:
            with open(path, "r", encoding="utf-8") as fh:
                envelope = json.load(fh)
            if not isinstance(envelope, dict):
                return None
            fetched_at = float(envelope.get("fetched_at", 0.0))
            age = time.time() - fetched_at
            if allow_stale or age <= ttl_seconds:
                return envelope.get("payload")
        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            return None
        return None

    def set(self, key: str, payload: Any) -> None:
        """Atomically persist payload with the current timestamp."""
        try:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
            target = self._path_for(key)
            envelope = {"fetched_at": time.time(), "payload": payload}
            fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=str(self.cache_dir))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(envelope, fh, separators=(",", ":"))
                os.replace(tmp_name, target)
            except Exception:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise
        except OSError:
            # Caching is best-effort and must never crash installation.
            pass

    def clear(self) -> int:
        """Remove all cached catalog files. Returns number of removed files."""
        if not self.cache_dir.is_dir():
            return 0
        removed = 0
        for item in self.cache_dir.glob("*.json"):
            try:
                item.unlink()
                removed += 1
            except OSError:
                pass
        return removed
