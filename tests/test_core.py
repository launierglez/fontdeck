"""Unit tests for models, platform abstraction, config, and catalog cache."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fontdeck.cache import CatalogCache
from fontdeck.models import ArchiveType, FontAsset, FontSource, InstallScope, sanitize_dirname
from fontdeck.platform_os import (
    PlatformKind,
    detect_platform,
    get_fonts_root,
    needs_font_cache,
    privilege_validate_cmd,
)


class TestModels(unittest.TestCase):
    def test_sanitize_dirname_handles_unsafe_inputs(self) -> None:
        self.assertEqual(sanitize_dirname("JetBrains Mono"), "JetBrains Mono")
        self.assertEqual(sanitize_dirname("../../etc/passwd"), "etc_passwd")
        self.assertEqual(sanitize_dirname("--leading-dash"), "leading-dash")
        self.assertEqual(sanitize_dirname("..."), "Font")
        self.assertEqual(sanitize_dirname("   "), "Font")

    def test_font_asset_properties(self) -> None:
        a_none = FontAsset(id="Inter", name="Inter", source=FontSource.GOOGLE, size_bytes=0)
        self.assertEqual(a_none.size_human, "—")
        self.assertEqual(a_none.unique_key, "google:Inter")

        a_kb = FontAsset(id="Hack", name="Hack", source=FontSource.POPULAR, size_bytes=512 * 1024)
        self.assertEqual(a_kb.size_human, "512 KB")

        a_mb = FontAsset(
            id="FiraCode",
            name="FiraCode",
            source=FontSource.NERD,
            archive_type=ArchiveType.TAR_XZ,
            size_bytes=5 * 1024 * 1024,
        )
        self.assertEqual(a_mb.size_human, "5.0 MB")


class TestPlatformOS(unittest.TestCase):
    def test_detect_platform(self) -> None:
        self.assertEqual(detect_platform("linux"), PlatformKind.LINUX)
        self.assertEqual(detect_platform("darwin"), PlatformKind.MACOS)
        self.assertEqual(detect_platform("freebsd14"), PlatformKind.BSD)
        self.assertEqual(detect_platform("openbsd7"), PlatformKind.BSD)
        self.assertEqual(detect_platform("netbsd10"), PlatformKind.BSD)

    def test_fonts_root_macos(self) -> None:
        self.assertEqual(
            get_fonts_root(InstallScope.GLOBAL, platform=PlatformKind.MACOS),
            Path("/Library/Fonts"),
        )
        self.assertEqual(
            get_fonts_root(InstallScope.USER, platform=PlatformKind.MACOS),
            Path.home() / "Library" / "Fonts",
        )
        self.assertFalse(needs_font_cache(PlatformKind.MACOS))

    def test_fonts_root_linux_and_xdg(self) -> None:
        self.assertEqual(
            get_fonts_root(InstallScope.GLOBAL, platform=PlatformKind.LINUX),
            Path("/usr/local/share/fonts"),
        )
        with mock.patch.dict(os.environ, {"XDG_DATA_HOME": "/custom/data"}, clear=False):
            self.assertEqual(
                get_fonts_root(InstallScope.USER, platform=PlatformKind.LINUX),
                Path("/custom/data/fonts"),
            )
        self.assertTrue(needs_font_cache(PlatformKind.LINUX))
        self.assertTrue(needs_font_cache(PlatformKind.BSD))

    def test_privilege_validate_cmd(self) -> None:
        self.assertEqual(privilege_validate_cmd("sudo"), ["sudo", "-v"])
        self.assertEqual(privilege_validate_cmd("doas"), ["doas", "true"])


class TestCatalogCache(unittest.TestCase):
    def test_set_get_expire_and_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache = CatalogCache(Path(tmp))
            cache.set("nerd_test", {"tag": "v3.3.0"})
            self.assertEqual(cache.get("nerd_test", ttl_seconds=60), {"tag": "v3.3.0"})

            # Simulate expired cache
            path = Path(tmp) / "nerd_test.json"
            old_payload = path.read_text(encoding="utf-8").replace(
                '"fetched_at":',
                '"fetched_at":0.0,"orig":',
            )
            path.write_text(old_payload, encoding="utf-8")

            self.assertIsNone(cache.get("nerd_test", ttl_seconds=60, allow_stale=False))
            self.assertEqual(cache.get("nerd_test", ttl_seconds=60, allow_stale=True), {"tag": "v3.3.0"})
            self.assertEqual(cache.clear(), 1)
            self.assertEqual(cache.clear(), 0)


if __name__ == "__main__":
    unittest.main()
