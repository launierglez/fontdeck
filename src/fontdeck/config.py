"""Configuration, paths, and resilient HTTP utilities for FontDeck."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from fontdeck import APP_NAME, __version__
from fontdeck.models import FontSource, InstallScope
from fontdeck.platform_os import get_fonts_root

USER_AGENT = f"{APP_NAME}/{__version__} (+https://github.com/launierglez/fontdeck)"
FONT_EXTENSIONS = (".ttf", ".otf", ".ttc")
METADATA_FILENAME = ".fontdeck.json"
MAX_EXTRACTED_BYTES = 512 * 1024 * 1024  # 512 MiB per download and per extracted family

try:
    import lzma  # noqa: F401

    HAS_LZMA = True
except ImportError:
    HAS_LZMA = False


class NetworkError(RuntimeError):
    """Raised when an HTTP request fails after retries."""


class RateLimitError(NetworkError):
    """Raised when an API (such as GitHub) returns HTTP 403/429 rate limit."""


def get_source_dir(scope: InstallScope, source: FontSource) -> Path:
    """Return the managed target directory for a specific scope and provider."""
    return get_fonts_root(scope) / source.folder_name


def get_cache_dir() -> Path:
    """Return the cache directory (respects XDG_CACHE_HOME)."""
    xdg_cache = os.environ.get("XDG_CACHE_HOME")
    if xdg_cache:
        return Path(xdg_cache) / APP_NAME
    return Path.home() / ".cache" / APP_NAME


def get_github_token() -> str | None:
    """Return a GitHub token from standard environment variables if present."""
    for env_var in ("GITHUB_TOKEN", "GH_TOKEN"):
        token = os.environ.get(env_var, "").strip()
        if token:
            return token
    return None


def build_headers(extra: dict[str, str] | None = None, *, github: bool = False) -> dict[str, str]:
    """Build standard HTTP request headers."""
    headers: dict[str, str] = {"User-Agent": USER_AGENT}
    if github:
        headers["Accept"] = "application/vnd.github+json"
        token = get_github_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"
    if extra:
        headers.update(extra)
    return headers


def http_get_bytes(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    github: bool = False,
    timeout: int = 20,
    retries: int = 2,
) -> bytes:
    """Fetch bytes over HTTP(S) with retries and rate-limit detection."""
    req_headers = build_headers(headers, github=github)
    last_exc: Exception | None = None

    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=req_headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code in (403, 429):
                remaining = exc.headers.get("X-RateLimit-Remaining")
                if exc.code == 429 or remaining == "0":
                    raise RateLimitError(
                        "GitHub API rate limit exceeded. Set GITHUB_TOKEN or wait before retrying."
                    ) from exc
            if exc.code in (500, 502, 503, 504) and attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise NetworkError(f"HTTP {exc.code} while requesting {url}: {exc.reason}") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt < retries:
                time.sleep(0.8 * (attempt + 1))
                continue
            raise NetworkError(f"Network error while requesting {url}: {exc}") from exc

    raise NetworkError(f"Failed to fetch {url}: {last_exc}")


def http_get_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    github: bool = False,
    timeout: int = 20,
    retries: int = 2,
    strip_xssi_prefix: bool = False,
) -> Any:
    """Fetch and parse a JSON payload over HTTP(S)."""
    raw = http_get_bytes(
        url,
        headers=headers,
        github=github,
        timeout=timeout,
        retries=retries,
    )
    text = raw.decode("utf-8")
    if strip_xssi_prefix and text.startswith(")]}'"):
        newline_idx = text.find("\n")
        if newline_idx != -1:
            text = text[newline_idx + 1 :]
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise NetworkError(f"Invalid JSON response from {url}: {exc}") from exc
