"""Microsoft Fonts provider: Open-Source, Office Metric-Compatible, and Classic Core Fonts."""

from __future__ import annotations

from fontdeck.models import ArchiveType, FontAsset, FontSource
from fontdeck.providers.base import BaseProvider

COREFONTS_BASE_URL = "https://downloads.sourceforge.net/project/corefonts/the%20fonts/final"

MS_CORE_EULA_NOTICE = (
    "Microsoft TrueType Core Fonts for the Web are distributed as original "
    "self-extracting packages subject to the Microsoft End-User License Agreement (EULA). "
    "They may be installed and used freely on your system, but may not be modified or "
    "redistributed in altered form. Extraction requires 'cabextract'."
)

_CORE_FONT_DEFS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("Arial", "Classic sans-serif (Regular, Bold, Italic, Black)", ("arial32.exe", "arialb32.exe")),
    ("Times New Roman", "Classic serif document font", ("times32.exe",)),
    ("Verdana", "Screen-optimized sans-serif", ("verdan32.exe",)),
    ("Georgia", "Screen-optimized serif", ("georgi32.exe",)),
    ("Courier New", "Classic monospace typewriter font", ("courie32.exe",)),
    ("Trebuchet MS", "Humanist sans-serif", ("trebuc32.exe",)),
    ("Comic Sans MS", "Casual script font", ("comic32.exe",)),
    ("Impact", "Bold condensed display font", ("impact32.exe",)),
    ("Andale Mono", "Clean monospace font", ("andale32.exe",)),
    ("Webdings", "Symbol & pictogram font", ("webdin32.exe",)),
)


def _core_url(filename: str) -> str:
    return f"{COREFONTS_BASE_URL}/{filename}"


class MicrosoftFontsProvider(BaseProvider):
    """Provides Microsoft open-source fonts, Office metric-compatible fonts, and Core Fonts."""

    source = FontSource.MICROSOFT

    def list_fonts(self, *, force_refresh: bool = False) -> tuple[str, list[FontAsset]]:
        del force_refresh  # Static catalog; GitHub assets resolve lazily on install.

        fonts: list[FontAsset] = [
            # 1. Microsoft Open-Source (GitHub Releases)
            FontAsset(
                id="CascadiaCode",
                name="Cascadia Code",
                source=FontSource.MICROSOFT,
                archive_type=ArchiveType.ZIP,
                category="MS Open-Source",
                description="Official Microsoft terminal & coding font (Code, Mono, PL)",
                repo="microsoft/cascadia-code",
                asset_pattern=r"CascadiaCode-.*\.zip$",
            ),
            FontAsset(
                id="Selawik",
                name="Selawik",
                source=FontSource.MICROSOFT,
                archive_type=ArchiveType.ZIP,
                category="MS Open-Source",
                description="Microsoft open-source metric-compatible Segoe UI replacement",
                repo="microsoft/Selawik",
                asset_pattern=r"Selawik.*\.zip$",
            ),
            # 2. Free Office Metric-Compatible Replacements (no EULA, ideal for LibreOffice)
            FontAsset(
                id="LiberationFonts",
                name="Liberation Fonts",
                source=FontSource.MICROSOFT,
                archive_type=ArchiveType.TAR_GZ,
                category="Office Compatible",
                description="Metric-compatible with Arial, Times New Roman & Courier New (OFL)",
                repo="liberationfonts/liberation-fonts",
                asset_pattern=r"liberation-fonts-ttf-.*\.(tar\.gz|zip)$",
            ),
            FontAsset(
                id="Carlito",
                name="Carlito (Calibri compat)",
                source=FontSource.MICROSOFT,
                archive_type=ArchiveType.TTF,
                category="Office Compatible",
                description="Metric-compatible open-source replacement for Calibri",
                google_family="Carlito",
            ),
            FontAsset(
                id="Caladea",
                name="Caladea (Cambria compat)",
                source=FontSource.MICROSOFT,
                archive_type=ArchiveType.TTF,
                category="Office Compatible",
                description="Metric-compatible open-source replacement for Cambria",
                google_family="Caladea",
            ),
            FontAsset(
                id="Arimo",
                name="Arimo (Arial compat)",
                source=FontSource.MICROSOFT,
                archive_type=ArchiveType.TTF,
                category="Office Compatible",
                description="Croscore metric-compatible replacement for Arial",
                google_family="Arimo",
            ),
            FontAsset(
                id="Tinos",
                name="Tinos (Times compat)",
                source=FontSource.MICROSOFT,
                archive_type=ArchiveType.TTF,
                category="Office Compatible",
                description="Croscore metric-compatible replacement for Times New Roman",
                google_family="Tinos",
            ),
            FontAsset(
                id="Cousine",
                name="Cousine (Courier compat)",
                source=FontSource.MICROSOFT,
                archive_type=ArchiveType.TTF,
                category="Office Compatible",
                description="Croscore metric-compatible replacement for Courier New",
                google_family="Cousine",
            ),
        ]

        # 3. Microsoft Classic Core Fonts Bundle (all 10 families)
        all_core_urls = tuple(_core_url(exe) for _, _, exes in _CORE_FONT_DEFS for exe in exes)
        fonts.append(
            FontAsset(
                id="MSCoreFontsBundle",
                name="MS Core Fonts Bundle (All 10)",
                source=FontSource.MICROSOFT,
                archive_type=ArchiveType.CAB_EXE,
                category="Core Fonts (EULA)",
                description="Arial, Times New Roman, Verdana, Georgia, Courier New & more",
                requires_eula=True,
                eula_notice=MS_CORE_EULA_NOTICE,
                requires_tool="cabextract",
                urls=all_core_urls,
            )
        )

        # Individual Microsoft Classic Core Fonts
        for name, desc, exe_files in _CORE_FONT_DEFS:
            urls = tuple(_core_url(exe) for exe in exe_files)
            fonts.append(
                FontAsset(
                    id=name.replace(" ", ""),
                    name=name,
                    source=FontSource.MICROSOFT,
                    archive_type=ArchiveType.CAB_EXE,
                    category="Core Fonts (EULA)",
                    description=desc,
                    requires_eula=True,
                    eula_notice=MS_CORE_EULA_NOTICE,
                    requires_tool="cabextract",
                    url=urls[0] if len(urls) == 1 else "",
                    urls=urls if len(urls) > 1 else (),
                )
            )

        return "Open-Source, Office Compatible & Core Fonts", fonts
