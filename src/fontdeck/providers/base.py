"""Base provider interface and GitHub / Google Fonts lazy resolution helpers."""

from __future__ import annotations

import re
import urllib.parse
from abc import ABC, abstractmethod
from dataclasses import replace
from pathlib import Path
from typing import Any

from fontdeck.cache import CatalogCache
from fontdeck.config import FONT_EXTENSIONS, HAS_LZMA, NetworkError, http_get_json
from fontdeck.models import ArchiveType, FontAsset, FontSource

GITHUB_RELEASE_TTL = 3600  # 1 hour
GOOGLE_DOWNLOAD_LIST_BASE = "https://fonts.google.com/download/list?family="
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https://github\.com/[^)\s]+)\)")


def github_sha256(item: dict) -> str:
    digest = item.get("digest") or ""
    if not isinstance(digest, str) or not digest.lower().startswith("sha256:"):
        return ""
    if not re.fullmatch(r"[a-fA-F0-9]{64}", digest[7:]):
        raise NetworkError("Invalid SHA-256 digest in GitHub release.")
    return digest[7:]


def _detect_archive_type(filename: str) -> ArchiveType | None:
    lower = filename.lower()
    if lower.endswith(".tar.xz"):
        return ArchiveType.TAR_XZ
    if lower.endswith(".tar.gz") or lower.endswith(".tgz"):
        return ArchiveType.TAR_GZ
    if lower.endswith(".zip"):
        return ArchiveType.ZIP
    if lower.endswith(".ttf"):
        return ArchiveType.TTF
    if lower.endswith(".otf"):
        return ArchiveType.OTF
    if lower.endswith(".ttc"):
        return ArchiveType.TTC
    return None


def _format_priority(archive_type: ArchiveType) -> int:
    """Lower value means higher preference when multiple archive formats match."""
    order = {
        ArchiveType.TAR_XZ: 0 if HAS_LZMA else 99,
        ArchiveType.TAR_GZ: 1,
        ArchiveType.ZIP: 2,
        ArchiveType.OTF: 3,
        ArchiveType.TTF: 4,
        ArchiveType.TTC: 5,
    }
    return order.get(archive_type, 50)


def fetch_github_latest_release(
    repo: str,
    cache: CatalogCache,
    *,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Fetch latest GitHub release JSON for owner/repo with local caching & stale fallback."""
    cache_key = f"gh_release_{repo.replace('/', '_')}"
    if not force_refresh:
        cached = cache.get(cache_key, GITHUB_RELEASE_TTL)
        if isinstance(cached, dict):
            return cached

    url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        data = http_get_json(url, github=True)
        if not isinstance(data, dict):
            raise NetworkError(f"Unexpected GitHub release payload for {repo}.")
        cache.set(cache_key, data)
        return data
    except NetworkError:
        stale = cache.get(cache_key, GITHUB_RELEASE_TTL, allow_stale=True)
        if isinstance(stale, dict):
            return stale
        raise


def _extract_body_assets(body: str) -> list[dict[str, Any]]:
    """Extract GitHub-hosted release download links embedded in release notes."""
    parsed: list[dict[str, Any]] = []
    for label, link in _MD_LINK_RE.findall(body or ""):
        name = Path(link.split("?", 1)[0]).name or label.strip()
        parsed.append({"name": name, "browser_download_url": link, "size": 0})
    return parsed


def resolve_github_asset(
    font: FontAsset,
    cache: CatalogCache,
    *,
    force_refresh: bool = False,
) -> FontAsset:
    """Resolve the latest release download URL for a GitHub-backed FontAsset."""
    if not font.repo:
        return font

    data = fetch_github_latest_release(font.repo, cache, force_refresh=force_refresh)
    tag = str(data.get("tag_name", ""))
    assets = data.get("assets", [])
    if not isinstance(assets, list):
        assets = []
    if not assets:
        assets = _extract_body_assets(str(data.get("body", "")))
    if not assets:
        raise NetworkError(f"No release assets found in GitHub repo '{font.repo}'.")

    pattern = re.compile(font.asset_pattern, re.IGNORECASE) if font.asset_pattern else None

    def collect_candidates(use_pattern: bool) -> list[tuple[int, str, ArchiveType, int, dict]]:
        found: list[tuple[int, str, ArchiveType, int, dict]] = []
        for item in assets:
            name = str(item.get("name", ""))
            url = str(item.get("browser_download_url", ""))
            size = int(item.get("size", 0) or 0)
            if not name or not url:
                continue
            archive_type = _detect_archive_type(name)
            if archive_type is None:
                continue
            if archive_type == ArchiveType.TAR_XZ and not HAS_LZMA:
                continue
            if use_pattern and pattern is not None and not pattern.search(name):
                continue
            if not use_pattern:
                lower = name.lower()
                # Avoid web-only / checksum / patcher bundles on generic fallback
                if any(skip in lower for skip in ("woff", "web", "sha256", "patcher", "-src.")):
                    continue
            found.append((_format_priority(archive_type), url, archive_type, size, item))
        found.sort(key=lambda entry: (entry[0], entry[3]))
        return found

    candidates = collect_candidates(use_pattern=True)
    if not candidates and pattern is not None:
        candidates = collect_candidates(use_pattern=False)

    if not candidates:
        raise NetworkError(
            f"Could not find a compatible font archive in latest release of '{font.repo}' ({tag})."
        )

    _, url, archive_type, size, selected = candidates[0]
    return replace(
        font,
        url=url,
        archive_type=archive_type,
        size_bytes=size,
        version=tag,
        sha256=font.sha256 or github_sha256(selected),
    )


def resolve_google_font_files(font: FontAsset) -> FontAsset:
    """Resolve official font file URLs from Google Fonts download manifest."""
    if not font.google_family:
        return font

    manifest_url = f"{GOOGLE_DOWNLOAD_LIST_BASE}{urllib.parse.quote(font.google_family)}"
    data = http_get_json(manifest_url, strip_xssi_prefix=True, timeout=20)
    refs = data.get("manifest", {}).get("fileRefs", []) if isinstance(data, dict) else []
    if not isinstance(refs, list) or not refs:
        raise NetworkError(f"No downloadable font files returned by Google Fonts for '{font.google_family}'.")

    root_files: list[tuple[str, str]] = []
    all_files: list[tuple[str, str]] = []

    for ref in refs:
        if not isinstance(ref, dict):
            continue
        rel_name = str(ref.get("filename", "")).strip()
        url = str(ref.get("url", "")).strip()
        if not rel_name or not url:
            continue
        if not rel_name.lower().endswith(FONT_EXTENSIONS):
            continue
        base_name = Path(rel_name).name
        all_files.append((base_name, url))
        if "/" not in rel_name and "\\" not in rel_name:
            root_files.append((base_name, url))

    # Prefer top-level files (variable TTFs or full static set) to avoid conflicting
    # duplicate static + variable weights side-by-side and keep downloads fast.
    chosen = root_files if root_files else all_files
    if not chosen:
        raise NetworkError(f"No .ttf/.otf font files found in Google Fonts manifest for '{font.google_family}'.")

    first_ext = Path(chosen[0][0]).suffix.lower()
    archive_type = ArchiveType.OTF if first_ext == ".otf" else ArchiveType.TTF
    return replace(
        font,
        named_urls=tuple(chosen),
        archive_type=archive_type,
    )


class BaseProvider(ABC):
    """Abstract base class for all FontDeck catalog providers."""

    source: FontSource

    def __init__(self, cache: CatalogCache | None = None) -> None:
        self.cache = cache or CatalogCache()

    @abstractmethod
    def list_fonts(self, *, force_refresh: bool = False) -> tuple[str, list[FontAsset]]:
        """Return (catalog_subtitle, list_of_fonts)."""

    def resolve_asset(self, font: FontAsset, *, force_refresh: bool = False) -> FontAsset:
        """Resolve any lazy download metadata right before installation."""
        if font.google_family and not font.named_urls:
            return resolve_google_font_files(font)
        if font.repo and not font.url and not font.urls:
            return resolve_github_asset(font, self.cache, force_refresh=force_refresh)
        return font
