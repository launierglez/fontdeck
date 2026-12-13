"""Unit tests for safe extraction, SHA-256 verification, install, and uninstall."""

from __future__ import annotations

import hashlib
import io
import os
import shutil
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from fontdeck.platform_os import portable_root
from fontdeck.installer import (
    ExtractionError,
    detect_installed_fonts,
    extract_font_files,
    install_font_batch,
    uninstall_fonts,
    verify_sha256,
)
from fontdeck.models import ArchiveType, FontAsset, FontSource, InstalledFont, InstallScope


def _make_test_zip(dest: Path) -> None:
    with zipfile.ZipFile(dest, "w") as zf:
        zf.writestr("Roboto-Regular.ttf", b"TTF_REGULAR")
        zf.writestr("static/Roboto-Bold.ttf", b"TTF_BOLD")
        zf.writestr("static/Roboto-Regular.ttf", b"TTF_DUPLICATE_NAME")
        zf.writestr("__MACOSX/._Roboto-Regular.ttf", b"MAC_JUNK")
        zf.writestr(".hidden.ttf", b"HIDDEN_JUNK")
        zf.writestr("../../etc/evil.otf", b"TRAVERSAL_FLATTENED")
        zf.writestr("-dashfont.otf", b"LEADING_DASH")
        zf.writestr("README.txt", b"NOT_A_FONT")


def _make_test_tar_xz(dest: Path) -> None:
    with tarfile.open(dest, "w:xz") as tf:
        for name, data in (
            ("JetBrainsMono-Regular.ttf", b"JB_TTF"),
            ("__MACOSX/._JetBrainsMono-Regular.ttf", b"JUNK"),
            ("LICENSE.txt", b"OFL"),
        ):
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))


class TestExtractionAndVerify(unittest.TestCase):
    def test_extract_zip_filters_junk_and_flattens_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            archive = tmp_path / "sample.zip"
            _make_test_zip(archive)
            out_dir = tmp_path / "out"

            extracted = extract_font_files(archive, ArchiveType.ZIP, out_dir)
            names = sorted(p.name for p in extracted)
            self.assertEqual(names, ["Roboto-Bold.ttf", "Roboto-Regular.ttf", "dashfont.otf", "evil.otf"])
            # Root entry won over nested duplicate
            self.assertEqual((out_dir / "Roboto-Regular.ttf").read_bytes(), b"TTF_REGULAR")
            # No files escaped out_dir
            for f in extracted:
                self.assertEqual(f.parent.resolve(), out_dir.resolve())

    def test_extract_tar_xz(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            archive = tmp_path / "jb.tar.xz"
            _make_test_tar_xz(archive)
            out_dir = tmp_path / "out"

            extracted = extract_font_files(archive, ArchiveType.TAR_XZ, out_dir)
            self.assertEqual([p.name for p in extracted], ["JetBrainsMono-Regular.ttf"])

    def test_corrupted_zip_raises_extraction_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.zip"
            bad.write_bytes(b"not a zip file")
            with self.assertRaises(ExtractionError):
                extract_font_files(bad, ArchiveType.ZIP, Path(tmp) / "out")

    def test_verify_sha256(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fp = Path(tmp) / "f.bin"
            payload = b"hello fontdeck"
            fp.write_bytes(payload)
            expected = hashlib.sha256(payload).hexdigest()
            self.assertTrue(verify_sha256(fp, expected))
            self.assertFalse(verify_sha256(fp, "0" * 64))


class TestInstallAndUninstall(unittest.TestCase):
    def test_install_detect_and_uninstall_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            xdg_data = tmp_path / "xdg_data"
            self.addCleanup(portable_root.reset, portable_root.set(xdg_data))
            sample_zip = tmp_path / "sample.zip"
            _make_test_zip(sample_zip)

            good_font = FontAsset(
                id="Roboto",
                name="Roboto",
                source=FontSource.GOOGLE,
                url="https://example.invalid/roboto.zip",
                archive_type=ArchiveType.ZIP,
                category="Sans Serif",
                version="2026-01-01",
            )
            bad_font = FontAsset(
                id="BrokenFont",
                name="BrokenFont",
                source=FontSource.GOOGLE,
                url="",  # triggers failure without aborting batch
                archive_type=ArchiveType.ZIP,
            )

            def fake_download(url: str, dest: Path, label: str, **kwargs) -> None:
                del url, label, kwargs
                shutil.copy2(sample_zip, dest)

            with mock.patch.dict(os.environ, {"XDG_DATA_HOME": str(xdg_data)}, clear=False), \
                 mock.patch("fontdeck.installer.download_file", side_effect=fake_download), \
                 mock.patch("fontdeck.installer.refresh_font_cache", return_value=True) as mock_fc:
                results = install_font_batch([good_font, bad_font], InstallScope.USER, quiet=True)

                self.assertEqual(len(results), 2)
                self.assertTrue(results[0].success)
                self.assertEqual(results[0].files_installed, 4)
                self.assertFalse(results[1].success)
                mock_fc.assert_called_once()

                installed = detect_installed_fonts(scope=InstallScope.USER)
                self.assertEqual(len(installed), 1)
                self.assertEqual(installed[0].display_name, "Roboto")
                self.assertEqual(installed[0].version, "2026-01-01")
                self.assertEqual(installed[0].file_count, 4)

                # Refuse uninstalling unmanaged path
                rogue = InstalledFont(
                    source=FontSource.GOOGLE,
                    name="tmp",
                    scope=InstallScope.USER,
                    path=tmp_path,
                )
                rogue_out = uninstall_fonts([rogue], quiet=True)
                self.assertFalse(rogue_out[0][1])
                self.assertIn("unmanaged", rogue_out[0][2].lower())

                # Uninstall legitimate managed font
                outcomes = uninstall_fonts(installed, quiet=True)
                self.assertEqual(len(outcomes), 1)
                self.assertTrue(outcomes[0][1])
                self.assertEqual(detect_installed_fonts(scope=InstallScope.USER), [])


if __name__ == "__main__":
    unittest.main()
