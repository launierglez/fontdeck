"""Isolated regression tests for download, replacement and removal."""
import io
import json
import shutil
import tempfile
from struct import pack
import unittest
from contextlib import redirect_stdout, redirect_stderr
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch, Mock, MagicMock

from fontdeck import installer, cli
from fontdeck.platform_os import portable_root
from fontdeck.models import ArchiveType, FontAsset, FontSource, InstallScope
from fontdeck.providers.base import resolve_github_asset


class TestUpdates(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.addCleanup(portable_root.reset, portable_root.set(self.root))
        for target, kwargs in [
            ("get_source_dir", {"return_value": self.root}),
            ("refresh_font_cache", {"return_value": True}),
            ("download_file", {"side_effect": self.download}),
        ]:
            context = patch.object(installer, target, **kwargs)
            context.start()
            self.addCleanup(context.stop)
        self.asset = FontAsset("Demo", "Demo", FontSource.NERD, url="https://example.org/a.ttf",
                               archive_type=ArchiveType.TTF, version="v1")
        self.folder = self.root / "Demo"

    @staticmethod
    def download(url, dest, label, **kwargs):
        dest.write_bytes(b"demo")

    def install(self, **kwargs):
        return installer.install_font_batch([replace(self.asset, **kwargs)], InstallScope.USER, quiet=True)[0]

    def detect(self):
        return installer.detect_installed_fonts(InstallScope.USER)

    def test_manual_directory_preserved(self):
        self.folder.mkdir()
        manual = self.folder / "manual.ttf"
        manual.touch()
        self.assertEqual(self.detect(), [])
        self.assertFalse(self.install().success)
        self.assertTrue(manual.exists())

    def test_replacement_removes_obsolete_files(self):
        self.assertTrue(self.install().success)
        self.assertTrue(self.install(url="https://example.org/b.ttf", version="v2").success)
        self.assertFalse((self.folder / "a.ttf").exists())
        self.assertEqual(self.detect()[0].version, "v2")

    def test_unexpected_files_block_removal_and_replacement(self):
        self.assertTrue(self.install().success)
        targets = self.detect()
        manual = self.folder / "manual.ttf"
        manual.touch()
        self.assertFalse(installer.uninstall_fonts(targets, quiet=True)[0][1])
        self.assertFalse(self.install().success)
        self.assertTrue(manual.exists())

    def test_recheck_metadata_before_removal(self):
        self.install()
        targets = self.detect()
        (self.folder / installer.METADATA_FILENAME).write_text("[]")
        self.assertFalse(installer.uninstall_fonts(targets, quiet=True)[0][1])
        self.assertEqual(self.detect(), [])

    def test_legacy_backup_preserves_manual_fonts(self):
        self.install()
        marker = self.folder / installer.METADATA_FILENAME
        marker.write_text(json.dumps(self.asset.to_metadata_dict()))
        (self.folder / "extra.ttf").write_bytes(b"manual")
        with redirect_stderr(io.StringIO()):
            self.assertTrue(self.install(version="v2").success)
            marker.write_text(json.dumps(self.asset.to_metadata_dict()))
            self.assertTrue(installer.uninstall_fonts(self.detect(), quiet=True)[0][1])
        self.assertEqual(self.detect(), [])
        self.assertEqual(len(list(self.root.glob(".backup-*"))), 2)
        self.assertEqual(next(self.root.glob(".backup-*/extra.ttf")).read_bytes(), b"manual")

    def test_rollback_after_rename_failure(self):
        self.install()
        original = Path.rename

        def fail_stage(path, target):
            if path.name.startswith(".stage-"):
                raise OSError("fixture failure")
            return original(path, target)

        with patch.object(Path, "rename", fail_stage):
            self.assertFalse(self.install(version="v2").success)
        self.assertEqual(self.detect()[0].version, "v1")
        self.assertEqual(list(self.root.iterdir()), [self.folder])

    def test_release_checksum_mismatch(self):
        release = {"assets": [{"name": "demo.ttf", "browser_download_url": self.asset.url,
                               "digest": "sha256:" + "0" * 64}]}
        with patch("fontdeck.providers.base.fetch_github_latest_release", return_value=release):
            resolved = resolve_github_asset(replace(self.asset, repo="org/demo", url=""), Mock())
        self.assertEqual(resolved.sha256, "0" * 64)
        self.assertFalse(self.install(sha256=resolved.sha256).success)
        self.assertFalse(self.folder.exists())

    def test_shared_extraction_budget_and_duplicate_names(self):
        items = (("a.ttf", "url1"), ("a.ttf", "url2"))
        with patch.object(installer, "MAX_EXTRACTED_BYTES", 7):
            self.assertFalse(self.install(named_urls=items).success)
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.install(named_urls=items).files_installed, 2)

    def test_current_version_skipped(self):
        self.install()
        provider = Mock()
        provider.list_fonts.return_value = ("demo", [self.asset])
        with patch.object(cli, "get_all_providers", return_value={self.asset.source: provider}), \
             patch.object(cli, "install_font_batch") as batch, redirect_stdout(io.StringIO()):
            self.assertEqual(cli._run_update_targets(self.detect(), Mock()), 0)
            batch.assert_not_called()

    def test_missing_update_fails(self):
        with patch.object(cli, "detect_installed_fonts", return_value=[]), \
             redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["--update", "missing"]), 1)


class TestLimits(unittest.TestCase):
    def test_oversize_download_never_published(self):
        response = io.BytesIO(b"12345")
        response.headers = {}
        with tempfile.TemporaryDirectory() as tmp, patch.object(installer, "MAX_EXTRACTED_BYTES", 4), \
             patch("urllib.request.urlopen", return_value=response):
            with self.assertRaises(installer.ExtractionError):
                installer.download_file("https://example.org/file", Path(tmp) / "a", "a", quiet=True)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_cab_stream_limit(self):
        process = MagicMock()
        process.__enter__.return_value.stdout = io.BytesIO(b"12345")
        with tempfile.TemporaryDirectory() as tmp, patch("shutil.which", return_value="cabextract"), \
             patch("subprocess.run", return_value=Mock(stdout="4 | date | font.ttf")), \
             patch("subprocess.Popen", return_value=process):
            with self.assertRaises(installer.ExtractionError):
                installer.extract_font_files(Path("demo.exe"), ArchiveType.CAB_EXE, Path(tmp), 4)

    @unittest.skipUnless(shutil.which("cabextract"), "requires cabextract")
    def test_real_cab_stream(self):
        # One uncompressed folder containing a single synthetic font file.
        entry = pack("<IIHHHH", 4, 0, 0, 0x5021, 0, 32) + b"Demo.TTF\0"
        offset = 44 + len(entry)
        header = pack("<4sIIIIIBBHHHHH", b"MSCF", 0, offset + 12, 0, 44, 0, 3, 1, 1, 1, 0, 0, 0)
        with tempfile.TemporaryDirectory() as tmp:
            cabinet = Path(tmp) / "test.cab"
            cabinet.write_bytes(header + pack("<IHH", offset, 1, 0) + entry + pack("<IHH", 0, 4, 4) + b"test")
            files = installer.extract_font_files(cabinet, ArchiveType.CAB_EXE, Path(tmp) / "out")
            self.assertEqual([p.read_bytes() for p in files], [b"test"])
