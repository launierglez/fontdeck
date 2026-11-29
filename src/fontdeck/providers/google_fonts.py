"""Google Fonts provider (official fonts.google.com metadata + ZIP download)."""

from __future__ import annotations

from fontdeck.config import NetworkError, http_get_json
from fontdeck.models import ArchiveType, FontAsset, FontSource
from fontdeck.providers.base import BaseProvider

GOOGLE_METADATA_URL = "https://fonts.google.com/metadata/fonts"
GOOGLE_CACHE_KEY = "google_fonts_metadata"
GOOGLE_CACHE_TTL = 86400  # 24 hours


class GoogleFontsProvider(BaseProvider):
    """Fetches the full Google Fonts catalog without requiring an API key."""

    source = FontSource.GOOGLE

    def list_fonts(self, *, force_refresh: bool = False) -> tuple[str, list[FontAsset]]:
        data = None
        if not force_refresh:
            data = self.cache.get(GOOGLE_CACHE_KEY, GOOGLE_CACHE_TTL)

        if not isinstance(data, dict):
            try:
                data = http_get_json(
                    GOOGLE_METADATA_URL,
                    strip_xssi_prefix=True,
                    timeout=25,
                )
                if not isinstance(data, dict) or "familyMetadataList" not in data:
                    raise NetworkError("Unexpected Google Fonts metadata format.")
                self.cache.set(GOOGLE_CACHE_KEY, data)
            except NetworkError:
                stale = self.cache.get(GOOGLE_CACHE_KEY, GOOGLE_CACHE_TTL, allow_stale=True)
                if isinstance(stale, dict):
                    data = stale
                else:
                    raise

        raw_families = data.get("familyMetadataList", [])
        ranked_fonts: list[tuple[int, str, FontAsset]] = []

        for entry in raw_families:
            if not isinstance(entry, dict):
                continue
            family = str(entry.get("family", "")).strip()
            if not family:
                continue
            category = str(entry.get("category", "")).strip() or "Font"
            designer = str(entry.get("designer", "")).strip()
            last_mod = str(entry.get("lastModified", "")).strip()
            popularity = int(entry.get("popularity", 99999) or 99999)

            desc = f"by {designer}" if designer else "Google Fonts family"
            asset = FontAsset(
                id=family,
                name=family,
                source=FontSource.GOOGLE,
                archive_type=ArchiveType.TTF,
                size_bytes=0,
                category=category,
                description=desc,
                version=last_mod,
                google_family=family,
            )
            ranked_fonts.append((popularity, family.casefold(), asset))

        ranked_fonts.sort(key=lambda item: (item[0], item[1]))
        fonts = [item[2] for item in ranked_fonts]
        return f"{len(fonts)} families (ranked by popularity)", fonts
