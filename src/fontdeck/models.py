"""Core domain models for FontDeck."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class FontSource(str, Enum):
    """Supported font catalog providers."""

    NERD = "nerd"
    GOOGLE = "google"
    MICROSOFT = "microsoft"
    POPULAR = "popular"

    @property
    def display_name(self) -> str:
        labels = {
            FontSource.NERD: "Nerd Fonts",
            FontSource.GOOGLE: "Google Fonts",
            FontSource.MICROSOFT: "Microsoft",
            FontSource.POPULAR: "Popular Dev",
        }
        return labels[self]

    @property
    def folder_name(self) -> str:
        folders = {
            FontSource.NERD: "NerdFonts",
            FontSource.GOOGLE: "GoogleFonts",
            FontSource.MICROSOFT: "MicrosoftFonts",
            FontSource.POPULAR: "PopularFonts",
        }
        return folders[self]


class InstallScope(str, Enum):
    """Installation target scope on Linux."""

    USER = "user"
    GLOBAL = "global"


class ArchiveType(str, Enum):
    """Supported download archive or direct font formats."""

    TAR_XZ = "tar.xz"
    TAR_GZ = "tar.gz"
    ZIP = "zip"
    CAB_EXE = "exe"
    TTF = "ttf"
    OTF = "otf"
    TTC = "ttc"


_UNSAFE_DIRNAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")


def sanitize_dirname(name: str) -> str:
    """Return a safe single directory component derived from a font name."""
    cleaned = _UNSAFE_DIRNAME_RE.sub("_", name.strip())
    cleaned = cleaned.strip(" ._-")
    if not cleaned or cleaned in {".", ".."}:
        return "Font"
    return cleaned


@dataclass(frozen=True)
class FontAsset:
    """Represents a downloadable font or font family from a provider."""

    id: str
    name: str
    source: FontSource
    url: str = ""
    archive_type: ArchiveType = ArchiveType.ZIP
    size_bytes: int = 0
    category: str = ""
    description: str = ""
    version: str = ""
    requires_eula: bool = False
    eula_notice: str = ""
    requires_tool: str = ""
    sha256: str = ""
    urls: tuple[str, ...] = ()
    named_urls: tuple[tuple[str, str], ...] = ()
    google_family: str = ""
    repo: str = ""
    asset_pattern: str = ""
    extra_sha256: tuple[tuple[str, str], ...] = ()

    @property
    def size_human(self) -> str:
        if self.size_bytes <= 0:
            return "—"
        if self.size_bytes < 1024 * 1024:
            kb = self.size_bytes / 1024
            return f"{kb:.0f} KB"
        mb = self.size_bytes / (1024 * 1024)
        return f"{mb:.1f} MB"

    @property
    def install_dirname(self) -> str:
        return sanitize_dirname(self.id)

    @property
    def unique_key(self) -> str:
        return f"{self.source.value}:{self.id}"

    def to_metadata_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "source": self.source.value,
            "version": self.version,
            "category": self.category,
            "repo": self.repo,
        }


@dataclass
class InstalledFont:
    """Represents a font directory currently installed on the system."""

    source: FontSource
    name: str
    scope: InstallScope
    path: Path
    file_count: int = 0
    size_bytes: int = 0
    version: str = ""
    font_id: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def display_name(self) -> str:
        meta_name = self.metadata.get("name")
        if isinstance(meta_name, str) and meta_name.strip():
            return meta_name
        return self.name

    @property
    def effective_id(self) -> str:
        if self.font_id:
            return self.font_id
        meta_id = self.metadata.get("id")
        if isinstance(meta_id, str) and meta_id.strip():
            return meta_id
        return self.name

    @property
    def size_human(self) -> str:
        if self.size_bytes <= 0:
            return "0 KB"
        if self.size_bytes < 1024 * 1024:
            return f"{self.size_bytes / 1024:.0f} KB"
        return f"{self.size_bytes / (1024 * 1024):.1f} MB"


@dataclass
class InstallResult:
    """Outcome of installing a single FontAsset."""

    font: FontAsset
    success: bool
    dest_dir: Path | None = None
    files_installed: int = 0
    error: str = ""
