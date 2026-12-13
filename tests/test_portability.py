"""Exercise platform behavior without changing host fonts or registry values."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import MagicMock, patch

from fontdeck import cli, installer, platform_os as platforms
from fontdeck.models import ArchiveType, FontAsset, FontSource, InstallScope
from fontdeck.windows_fonts import register_changes


class TestPortability(unittest.TestCase):
    def test_windows_paths(self):
        self.assertEqual(platforms.detect_platform("win32"), platforms.PlatformKind.WINDOWS)
        with patch.dict(os.environ, LOCALAPPDATA="Local"):
            root = platforms.get_fonts_root(InstallScope.USER, platform=platforms.PlatformKind.WINDOWS)
            self.assertEqual(root, Path("Local/Microsoft/Windows/Fonts/FontDeck"))
        self.assertFalse(platforms.needs_font_cache(platforms.PlatformKind.WINDOWS))

    def test_cli_without_curses(self):
        with patch.dict(sys.modules, {"curses": None, "fontdeck.tui": None}), redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["--list", "--source", "popular"]), 0)

    def test_portable_cli(self):
        def download(url, dest, *args, **kwargs):
            dest.write_bytes(b"fixture")

        asset = FontAsset("Demo", "Demo", FontSource.NERD, url="https://example.org/demo.ttf",
                          archive_type=ArchiveType.TTF)
        with tempfile.TemporaryDirectory() as folder, patch.object(platforms, "detect_platform",
                return_value=platforms.PlatformKind.WINDOWS), patch.object(installer, "download_file", download), \
                patch.object(installer, "register_changes") as register, patch("subprocess.run") as run, \
                patch("fontdeck.providers.nerdfonts.NerdFontsProvider.list_fonts", return_value=("demo", [asset])), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            args = ["--font-dir", folder]
            self.assertEqual(cli.main(args + ["--scope", "global", "--installed"]), 1)
            self.assertEqual(cli.main(args + ["--source", "nerd", "--install", "Demo"]), 0)
            font = Path(folder) / "NerdFonts/Demo/demo.ttf"
            self.assertTrue(font.exists())
            self.assertEqual(cli.main(args + ["--installed"]), 0)
            self.assertEqual(cli.main(args + ["--uninstall", "Demo"]), 0)
            self.assertFalse(font.exists())
            self.assertIsNone(platforms.portable_root.get())
            run.assert_not_called()
            register.assert_not_called()

    def test_windows_registry_roundtrip_and_rollback(self):
        registry = MagicMock()
        values = {}

        def read(key, name):
            if name not in values:
                raise FileNotFoundError
            return values[name], registry.REG_SZ

        def write(key, name, reserved, kind, value):
            values[name] = value

        registry.QueryValueEx.side_effect = read
        registry.SetValueEx.side_effect = write
        registry.DeleteValue.side_effect = lambda key, name: values.pop(name)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {"winreg": registry}):
            directory = Path(tmp)
            font = directory / "a.ttf"
            font.touch()
            register_changes(directory, None)
            self.assertEqual(list(values.values()), [str(font)])
            register_changes(directory, directory, removing=True)
            self.assertFalse(values)
            (directory / "b.otf").touch()
            registry.SetValueEx.side_effect = lambda *args: write(*args) if not values else self.fail_write()
            with self.assertRaises(PermissionError):
                register_changes(directory, None)
            self.assertFalse(values)

    @staticmethod
    def fail_write():
        raise PermissionError("simulated write failure")
