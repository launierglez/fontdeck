"""OS and platform abstraction for Linux, BSD/Unix, macOS, and Windows (POSIX)."""

from __future__ import annotations

from contextvars import ContextVar
import os
import shutil
import sys
from enum import Enum
from pathlib import Path

from fontdeck.models import InstallScope


portable_root = ContextVar("portable_root", default=None)


class PlatformKind(str, Enum):
    """Supported POSIX operating system families."""

    WINDOWS = "windows"
    LINUX = "linux"
    MACOS = "macos"
    BSD = "bsd"
    OTHER = "other"


def detect_platform(sys_platform: str | None = None) -> PlatformKind:
    """Detect the current OS family."""
    plat = (sys_platform or sys.platform).lower()
    if plat == "win32":
        return PlatformKind.WINDOWS
    if plat.startswith("linux"):
        return PlatformKind.LINUX
    if plat == "darwin":
        return PlatformKind.MACOS
    if any(plat.startswith(prefix) for prefix in ("freebsd", "openbsd", "netbsd", "dragonfly")):
        return PlatformKind.BSD
    return PlatformKind.OTHER


def is_root() -> bool:
    """Return True if running with root privileges (UID 0)."""
    geteuid = getattr(os, "geteuid", None)
    return bool(geteuid is not None and geteuid() == 0)


def supports_global() -> bool:
    return portable_root.get() is None and detect_platform() != PlatformKind.WINDOWS


def windows_registration() -> bool:
    return portable_root.get() is None and detect_platform() == PlatformKind.WINDOWS


def get_fonts_root(scope: InstallScope, *, platform: PlatformKind | None = None) -> Path:
    """Return the system or user fonts directory for the current OS."""
    plat = platform or detect_platform()
    if portable_root.get() is not None:
        if scope == InstallScope.GLOBAL:
            raise ValueError("Portable mode supports user scope only.")
        return portable_root.get()
    if plat == PlatformKind.WINDOWS:
        if scope == InstallScope.GLOBAL:
            raise ValueError("Windows supports user scope only.")
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return local / "Microsoft" / "Windows" / "Fonts" / "FontDeck"
    if plat == PlatformKind.MACOS:
        if scope == InstallScope.GLOBAL:
            return Path("/Library/Fonts")
        return Path.home() / "Library" / "Fonts"

    # Linux, BSD, and other POSIX systems using Fontconfig / XDG
    if scope == InstallScope.GLOBAL:
        return Path("/usr/local/share/fonts")
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        return Path(xdg_data) / "fonts"
    return Path.home() / ".local" / "share" / "fonts"


def needs_font_cache(platform: PlatformKind | None = None) -> bool:
    """Return True if the platform uses fontconfig (fc-cache)."""
    plat = platform or detect_platform()
    return portable_root.get() is None and plat not in (PlatformKind.MACOS, PlatformKind.WINDOWS)


def get_privilege_tool() -> str | None:
    """Return an available privilege escalation tool ('sudo' or 'doas'), or None if root/unavailable."""
    if is_root():
        return None
    for candidate in ("sudo", "doas"):
        if shutil.which(candidate):
            return candidate
    return None


def privilege_validate_cmd(priv_tool: str) -> list[str]:
    """Return a non-destructive command to validate credentials upfront."""
    if priv_tool == "sudo":
        return ["sudo", "-v"]
    return [priv_tool, "true"]


def suggest_install_cmd(tool: str) -> str:
    """Return a distro/OS-appropriate package install hint for an optional CLI tool."""
    managers = (
        ("apt-get", f"sudo apt install {tool}"),
        ("dnf", f"sudo dnf install {tool}"),
        ("pacman", f"sudo pacman -S {tool}"),
        ("zypper", f"sudo zypper install {tool}"),
        ("apk", f"doas apk add {tool}"),
        ("brew", f"brew install {tool}"),
        ("pkg", f"sudo pkg install {tool}"),
        ("pkg_add", f"doas pkg_add {tool}"),
        ("xbps-install", f"sudo xbps-install {tool}"),
        ("emerge", f"sudo emerge {tool}"),
    )
    for binary, command in managers:
        if shutil.which(binary):
            return command
    return f"install '{tool}' using your system package manager"
