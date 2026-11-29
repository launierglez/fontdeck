"""Unit tests for providers and CLI commands."""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from fontdeck.cache import CatalogCache
from fontdeck.cli import main as cli_main
from fontdeck.config import NetworkError
from fontdeck.models import ArchiveType, FontAsset, FontSource
from fontdeck.providers.base import resolve_github_asset, resolve_google_font_files
from fontdeck.providers.google_fonts import GoogleFontsProvider
from fontdeck.providers.microsoft import MicrosoftFontsProvider
from fontdeck.providers.nerdfonts import NerdFontsProvider
from fontdeck.providers.popular import PopularFontsProvider


class TestProviders(unittest.TestCase):
    def test_nerd_fonts_prefers_tar_xz_and_skips_patcher(self) -> None:
        fake_release = {
            "tag_name": "v3.3.0",
            "assets": [
                {"name": "FiraCode.zip", "browser_download_url": "https://x/FiraCode.zip", "size": 50_000_000},
                {"name": "FiraCode.tar.xz", "browser_download_url": "https://x/FiraCode.tar.xz", "size": 5_000_000},
                {"name": "OnlyXz.tar.xz", "browser_download_url": "https://x/OnlyXz.tar.xz", "size": 2_000_000},
                {"name": "FontPatcher.zip", "browser_download_url": "https://x/FontPatcher.zip", "size": 1_000_000},
            ],
        }
        with tempfile.TemporaryDirectory() as tmp:
            cache = CatalogCache(Path(tmp))
            provider = NerdFontsProvider(cache)

            with mock.patch("fontdeck.providers.base.http_get_json", return_value=fake_release):
                subtitle, fonts = provider.list_fonts()
            self.assertEqual(subtitle, "Release v3.3.0")
            self.assertEqual([f.name for f in fonts], ["FiraCode", "OnlyXz"])
            self.assertEqual(fonts[0].archive_type, ArchiveType.TAR_XZ)

            # Without LZMA, OnlyXz must be safely omitted and FiraCode falls back to ZIP
            with mock.patch("fontdeck.providers.nerdfonts.HAS_LZMA", False):
                _, fonts_no_lzma = provider.list_fonts()
            self.assertEqual([f.name for f in fonts_no_lzma], ["FiraCode"])
            self.assertEqual(fonts_no_lzma[0].archive_type, ArchiveType.ZIP)

    def test_google_fonts_parses_and_ranks_by_popularity(self) -> None:
        fake_payload = {
            "familyMetadataList": [
                {"family": "Zebra", "category": "Display", "popularity": 500, "designer": "Alice"},
                {"family": "Open Sans", "category": "Sans Serif", "popularity": 2, "designer": "Steve"},
                {"family": "Roboto", "category": "Sans Serif", "popularity": 1, "designer": "Christian"},
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            cache = CatalogCache(Path(tmp))
            provider = GoogleFontsProvider(cache)
            with mock.patch("fontdeck.providers.google_fonts.http_get_json", return_value=fake_payload):
                _, fonts = provider.list_fonts()
            self.assertEqual([f.name for f in fonts], ["Roboto", "Open Sans", "Zebra"])
            self.assertEqual(fonts[1].google_family, "Open Sans")

            fake_manifest = {
                "manifest": {
                    "fileRefs": [
                        {"filename": "Roboto-VariableFont_wght.ttf", "url": "https://fonts.gstatic.com/a.ttf"},
                        {"filename": "static/Roboto-Regular.ttf", "url": "https://fonts.gstatic.com/b.ttf"},
                    ]
                }
            }
            with mock.patch("fontdeck.providers.base.http_get_json", return_value=fake_manifest):
                resolved = resolve_google_font_files(fonts[0])
            self.assertEqual(
                resolved.named_urls,
                (("Roboto-VariableFont_wght.ttf", "https://fonts.gstatic.com/a.ttf"),),
            )

            # Offline fallback uses cached metadata
            with mock.patch("fontdeck.providers.google_fonts.http_get_json", side_effect=NetworkError("offline")):
                _, cached_fonts = provider.list_fonts(force_refresh=True)
            self.assertEqual(len(cached_fonts), 3)

    def test_microsoft_and_popular_catalogs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = CatalogCache(Path(tmp))
            _, ms_fonts = MicrosoftFontsProvider(cache).list_fonts()
            self.assertGreaterEqual(len(ms_fonts), 18)
            core = [f for f in ms_fonts if f.requires_eula]
            self.assertGreaterEqual(len(core), 11)
            self.assertTrue(all(f.requires_tool == "cabextract" for f in core))

            _, pop_fonts = PopularFontsProvider(cache).list_fonts()
            self.assertGreaterEqual(len(pop_fonts), 15)

    def test_resolve_github_asset_pattern_and_fallback(self) -> None:
        fake_release = {
            "tag_name": "v2.0.0",
            "assets": [
                {"name": "MyFont-web-woff2.zip", "browser_download_url": "https://x/web.zip", "size": 100},
                {"name": "MyFont-v2.0.0-desktop.zip", "browser_download_url": "https://x/desktop.zip", "size": 500},
            ],
        }
        font = FontAsset(
            id="MyFont",
            name="MyFont",
            source=FontSource.POPULAR,
            repo="owner/myfont",
            asset_pattern=r"nonexistent-pattern\.zip$",
        )
        with tempfile.TemporaryDirectory() as tmp:
            cache = CatalogCache(Path(tmp))
            with mock.patch("fontdeck.providers.base.http_get_json", return_value=fake_release):
                resolved = resolve_github_asset(font, cache)
            # Fallback skips web/woff bundle and chooses desktop.zip
            self.assertEqual(resolved.url, "https://x/desktop.zip")
            self.assertEqual(resolved.version, "v2.0.0")

    def test_resolve_github_asset_from_release_body(self) -> None:
        fake_release = {
            "tag_name": "2.1.5",
            "assets": [],
            "body": "[liberation-fonts-ttf-2.1.5.tar.gz](https://github.com/liberationfonts/liberation-fonts/files/7261482/liberation-fonts-ttf-2.1.5.tar.gz)",
        }
        font = FontAsset(
            id="LiberationFonts",
            name="Liberation Fonts",
            source=FontSource.MICROSOFT,
            repo="liberationfonts/liberation-fonts",
            asset_pattern=r"liberation-fonts-ttf-.*\.tar\.gz$",
        )
        with tempfile.TemporaryDirectory() as tmp:
            cache = CatalogCache(Path(tmp))
            with mock.patch("fontdeck.providers.base.http_get_json", return_value=fake_release):
                resolved = resolve_github_asset(font, cache)
            self.assertEqual(resolved.archive_type, ArchiveType.TAR_GZ)
            self.assertIn("liberation-fonts-ttf-2.1.5.tar.gz", resolved.url)


class TestCLI(unittest.TestCase):
    def test_cli_list_microsoft_filtered(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli_main(["--list", "--source", "microsoft", "--filter", "arial"])
        self.assertEqual(code, 0)
        out = buf.getvalue()
        self.assertIn("Arial", out)

    def test_cli_eula_requires_yes_non_interactive(self) -> None:
        err = io.StringIO()
        out = io.StringIO()
        with mock.patch("sys.stdin.isatty", return_value=False), \
             redirect_stdout(out), \
             redirect_stderr(err):
            code = cli_main(["--install", "Arial", "--source", "microsoft"])
        self.assertEqual(code, 0)
        self.assertIn("--yes", err.getvalue())


if __name__ == "__main__":
    unittest.main()
