"""Nerd Fonts provider (ryanoasis/nerd-fonts GitHub Releases)."""

from __future__ import annotations

from fontdeck.config import HAS_LZMA
from fontdeck.models import ArchiveType, FontAsset, FontSource
from fontdeck.providers.base import BaseProvider, fetch_github_latest_release, github_sha256

NERD_FONTS_REPO = "ryanoasis/nerd-fonts"
EXCLUDED_ASSETS = frozenset({"FontPatcher"})


class NerdFontsProvider(BaseProvider):
    """Fetches the latest patched font catalog from ryanoasis/nerd-fonts."""

    source = FontSource.NERD

    def list_fonts(self, *, force_refresh: bool = False) -> tuple[str, list[FontAsset]]:
        data = fetch_github_latest_release(
            NERD_FONTS_REPO,
            self.cache,
            force_refresh=force_refresh,
        )
        tag = str(data.get("tag_name", "latest"))
        assets_by_name: dict[str, dict[ArchiveType, FontAsset]] = {}

        for item in data.get("assets", []):
            filename = str(item.get("name", ""))
            url = str(item.get("browser_download_url", ""))
            size = int(item.get("size", 0) or 0)
            if not filename or not url:
                continue

            if filename.endswith(".tar.xz"):
                font_name = filename[: -len(".tar.xz")]
                archive_type = ArchiveType.TAR_XZ
            elif filename.endswith(".zip"):
                font_name = filename[: -len(".zip")]
                archive_type = ArchiveType.ZIP
            else:
                continue

            if font_name in EXCLUDED_ASSETS:
                continue

            assets_by_name.setdefault(font_name, {})[archive_type] = FontAsset(
                id=font_name,
                name=font_name,
                source=FontSource.NERD,
                url=url,
                archive_type=archive_type,
                size_bytes=size,
                category="Patched",
                description=f"Nerd Font patched release ({tag})",
                version=tag,
                sha256=github_sha256(item),
                repo=NERD_FONTS_REPO,
            )

        fonts: list[FontAsset] = []
        for font_name in sorted(assets_by_name.keys(), key=str.casefold):
            variants = assets_by_name[font_name]
            if HAS_LZMA and ArchiveType.TAR_XZ in variants:
                fonts.append(variants[ArchiveType.TAR_XZ])
            elif ArchiveType.ZIP in variants:
                fonts.append(variants[ArchiveType.ZIP])
            # Safely skip tar.xz-only entries when lzma is unavailable

        return f"Release {tag}", fonts
