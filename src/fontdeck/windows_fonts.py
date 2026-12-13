"""Per-user Windows registration. Changes take effect at the next sign-in."""

from __future__ import annotations

import hashlib
from pathlib import Path

from fontdeck.config import FONT_EXTENSIONS

FONT_KEY = r"Software\Microsoft\Windows NT\CurrentVersion\Fonts"


def _entries(folder: Path | None, destination: Path) -> dict[str, str]:
    if folder is None:
        return {}
    entries = {}
    for path in folder.iterdir():
        if path.is_file() and path.suffix.lower() in FONT_EXTENSIONS:
            target = str(destination / path.name)
            key = hashlib.sha256(target.casefold().encode("utf-8")).hexdigest()
            entries[f"FontDeck {key} (TrueType)"] = target
    return entries


def register_changes(destination: Path, previous: Path | None, *, removing: bool = False) -> None:
    """Change only FontDeck values and undo partial writes on error."""
    import winreg

    old = _entries(previous, destination)
    new = {} if removing else _entries(destination, destination)
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, FONT_KEY, 0,
                            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE) as key:
        undo = {}
        try:
            for name in sorted(old.keys() | new.keys()):
                try:
                    value, kind = winreg.QueryValueEx(key, name)
                except FileNotFoundError:
                    value = None
                else:
                    if kind != winreg.REG_SZ or value not in (old.get(name), new.get(name)):
                        raise PermissionError(f"Conflicting Windows font registration: {name}")
                if value == new.get(name):
                    continue
                if name in new:
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, new[name])
                else:
                    winreg.DeleteValue(key, name)
                undo[name] = value
        except BaseException:
            for name, value in undo.items():
                if value is None:
                    winreg.DeleteValue(key, name)
                else:
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
            raise
