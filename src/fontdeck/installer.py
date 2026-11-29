"""Download, safe extraction, installation, uninstallation, and cache refresh engine."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from fontdeck.config import (
    FONT_EXTENSIONS,
    HAS_LZMA,
    MAX_EXTRACTED_BYTES,
    METADATA_FILENAME,
    NetworkError,
    build_headers,
    get_source_dir,
)
from fontdeck.models import (
    ArchiveType,
    FontAsset,
    FontSource,
    InstalledFont,
    InstallResult,
    InstallScope,
)
from fontdeck.platform_os import (
    get_privilege_tool,
    is_root,
    needs_font_cache,
    privilege_validate_cmd,
    suggest_install_cmd,
)

ProgressCallback = Callable[[int, int], None]
ResolveCallback = Callable[[FontAsset], FontAsset]


class ExtractionError(RuntimeError):
    """Raised when an archive cannot be safely extracted."""


def verify_sha256(file_path: Path, expected_hex: str) -> bool:
    """Return True if the file's SHA-256 digest matches expected_hex."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest().lower() == expected_hex.strip().lower()


def _is_valid_font_member(member_path: str) -> bool:
    """Filter out macOS metadata forks, hidden files, and non-font entries."""
    parts = Path(member_path).parts
    if not parts:
        return False
    if "__MACOSX" in parts:
        return False
    filename = parts[-1]
    if not filename or filename in {".", ".."} or filename.startswith("._") or filename.startswith("."):
        return False
    return filename.lower().endswith(FONT_EXTENSIONS)


def _unique_target_path(extract_dir: Path, filename: str) -> Path:
    """Return a non-colliding target path inside extract_dir."""
    # Ensure safe filename (no leading dash to avoid CLI option ambiguity).
    safe_name = filename.lstrip("-") or f"font_{filename}"
    candidate = extract_dir / safe_name
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    counter = 1
    while True:
        alt = extract_dir / f"{stem}_{counter}{suffix}"
        if not alt.exists():
            return alt
        counter += 1


def _render_terminal_progress(label: str, downloaded: int, total: int) -> None:
    """Render a width-safe single-line progress indicator."""
    term_width = shutil.get_terminal_size((80, 24)).columns
    short_label = label[:28]
    if total > 0:
        pct = min(100, int(downloaded * 100 / total))
        bar_len = max(10, min(28, term_width - len(short_label) - 26))
        filled = int(bar_len * pct / 100)
        bar = "#" * filled + "-" * (bar_len - filled)
        line = f"\r  Downloading {short_label}: [{bar}] {pct:3d}%"
    else:
        mb = downloaded / (1024 * 1024)
        line = f"\r  Downloading {short_label}: {mb:.1f} MB"
    sys.stdout.write(line[: max(1, term_width - 1)].ljust(max(1, term_width - 1)))
    sys.stdout.flush()


def download_file(
    url: str,
    dest: Path,
    label: str,
    *,
    progress_cb: ProgressCallback | None = None,
    quiet: bool = False,
    timeout: int = 60,
    retries: int = 2,
) -> None:
    """Download a file atomically with retry support and optional progress reporting."""
    part_file = dest.with_name(dest.name + ".part")
    headers = build_headers()
    last_exc: Exception | None = None

    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp, open(part_file, "wb") as out:
                total = int(resp.headers.get("Content-Length", 0) or 0)
                downloaded = 0
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total)
                    elif not quiet:
                        _render_terminal_progress(label, downloaded, total)
            os.replace(part_file, dest)
            if progress_cb is None and not quiet:
                print()
            return
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if part_file.exists():
                try:
                    part_file.unlink()
                except OSError:
                    pass
            if attempt < retries:
                if not quiet and progress_cb is None:
                    print(f"\n  Retrying {label} ({attempt + 1}/{retries})...")
                time.sleep(1.0 * (attempt + 1))
                continue
            raise NetworkError(f"Download failed for {label}: {exc}") from exc

    raise NetworkError(f"Download failed for {label}: {last_exc}")


def _copy_limited(src, dst, remaining_budget: int) -> int:
    """Copy bytes from src to dst enforcing a maximum extraction size budget."""
    copied = 0
    while True:
        chunk = src.read(65536)
        if not chunk:
            break
        copied += len(chunk)
        if copied > remaining_budget:
            raise ExtractionError("Archive exceeds maximum allowed extracted size (512 MiB).")
        dst.write(chunk)
    return copied


def extract_font_files(
    archive_path: Path,
    archive_type: ArchiveType,
    extract_dir: Path,
) -> list[Path]:
    """Safely extract .ttf/.otf/.ttc files into extract_dir."""
    extract_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    budget = MAX_EXTRACTED_BYTES

    if archive_type in (ArchiveType.TTF, ArchiveType.OTF, ArchiveType.TTC):
        target = _unique_target_path(extract_dir, archive_path.name)
        shutil.copy2(archive_path, target)
        return [target]

    if archive_type == ArchiveType.CAB_EXE:
        cabextract = shutil.which("cabextract")
        if not cabextract:
            raise ExtractionError(
                "'cabextract' is required to extract Microsoft Core Fonts. "
                f"Install it first: {suggest_install_cmd('cabextract')}"
            )
        staging = extract_dir / "_cab_staging"
        staging.mkdir(parents=True, exist_ok=True)
        proc = subprocess.run(
            [cabextract, "-q", "-L", "-d", str(staging), "--", str(archive_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise ExtractionError(f"cabextract failed ({proc.returncode}): {proc.stderr.strip()}")
        for candidate in sorted(staging.rglob("*")):
            if candidate.is_file() and _is_valid_font_member(candidate.name):
                target = _unique_target_path(extract_dir, candidate.name)
                shutil.copy2(candidate, target)
                extracted.append(target)
        shutil.rmtree(staging, ignore_errors=True)
        return extracted

    if archive_type in (ArchiveType.TAR_XZ, ArchiveType.TAR_GZ):
        if archive_type == ArchiveType.TAR_XZ and not HAS_LZMA:
            raise ExtractionError("Python was built without lzma support; cannot extract .tar.xz.")
        mode = "r:xz" if archive_type == ArchiveType.TAR_XZ else "r:gz"
        try:
            with tarfile.open(archive_path, mode=mode) as tf:
                for member in tf.getmembers():
                    if not member.isfile():
                        continue
                    if not _is_valid_font_member(member.name):
                        continue
                    filename = Path(member.name).name
                    target = _unique_target_path(extract_dir, filename)
                    src = tf.extractfile(member)
                    if src is None:
                        continue
                    with src, open(target, "wb") as out:
                        written = _copy_limited(src, out, budget)
                        budget -= written
                    extracted.append(target)
        except (tarfile.TarError, EOFError, OSError) as exc:
            raise ExtractionError(f"Corrupted or unreadable tar archive: {exc}") from exc
        return extracted

    if archive_type == ArchiveType.ZIP:
        try:
            with zipfile.ZipFile(archive_path, "r") as zf:
                infos = [info for info in zf.infolist() if not info.is_dir() and _is_valid_font_member(info.filename)]
                # Google Fonts ZIPs often include both root variable TTFs and a static/ subfolder.
                # Keep all distinct filenames cleanly; process root entries first.
                infos.sort(key=lambda i: (len(Path(i.filename).parts), i.filename.lower()))
                seen_names: set[str] = set()
                for info in infos:
                    filename = Path(info.filename).name
                    key = filename.lower()
                    if key in seen_names:
                        continue
                    seen_names.add(key)
                    target = _unique_target_path(extract_dir, filename)
                    with zf.open(info) as src, open(target, "wb") as out:
                        written = _copy_limited(src, out, budget)
                        budget -= written
                    extracted.append(target)
        except (zipfile.BadZipFile, EOFError, OSError) as exc:
            raise ExtractionError(f"Corrupted or unreadable ZIP archive: {exc}") from exc
        return extracted

    raise ExtractionError(f"Unsupported archive format: {archive_type}")


def detect_installed_fonts(scope: InstallScope | None = None) -> list[InstalledFont]:
    """Scan managed FontDeck directories and return currently installed fonts."""
    scopes = [scope] if scope is not None else [InstallScope.USER, InstallScope.GLOBAL]
    found: list[InstalledFont] = []

    for current_scope in scopes:
        for source in FontSource:
            source_dir = get_source_dir(current_scope, source)
            if not source_dir.is_dir():
                continue
            try:
                children = sorted(source_dir.iterdir(), key=lambda p: p.name.casefold())
            except OSError:
                continue
            for entry in children:
                if not entry.is_dir() or entry.name.startswith("."):
                    continue
                font_files = [
                    p
                    for p in entry.iterdir()
                    if p.is_file() and p.name.lower().endswith(FONT_EXTENSIONS)
                ]
                if not font_files:
                    continue
                total_size = sum(p.stat().st_size for p in font_files if p.exists())
                metadata: dict = {}
                meta_path = entry / METADATA_FILENAME
                if meta_path.is_file():
                    try:
                        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        metadata = {}
                found.append(
                    InstalledFont(
                        source=source,
                        name=entry.name,
                        scope=current_scope,
                        path=entry,
                        file_count=len(font_files),
                        size_bytes=total_size,
                        version=str(metadata.get("version", "")),
                        font_id=str(metadata.get("id", "")),
                        metadata=metadata,
                    )
                )

    return found


def refresh_font_cache(target_dirs: list[Path], *, priv_tool: str | None = None, quiet: bool = False) -> bool:
    """Run fc-cache on Linux/BSD systems if fontconfig is available (no-op on macOS)."""
    if not needs_font_cache():
        return True

    fc_cache = shutil.which("fc-cache")
    if not fc_cache:
        if not quiet:
            print("\nNote: 'fc-cache' not found (install fontconfig if fonts do not appear immediately).")
        return False

    unique_dirs = sorted({str(d) for d in target_dirs})
    if not unique_dirs:
        return True

    if not quiet:
        print("\nRefreshing font cache (fc-cache -f)...")
    cmd = [priv_tool, fc_cache, "-f", *unique_dirs] if priv_tool else [fc_cache, "-f", *unique_dirs]
    proc = subprocess.run(cmd, check=False, capture_output=quiet, text=True)
    return proc.returncode == 0


def _resolve_privilege_tool(needs_elevation: bool, *, quiet: bool = False) -> str | None:
    if not needs_elevation or is_root():
        return None
    priv_tool = get_privilege_tool()
    if not priv_tool:
        raise PermissionError(
            "Global installation/removal requires root privileges, but neither 'sudo' nor 'doas' was found. "
            "Run as root or select user scope."
        )
    if not quiet:
        print(f"Global operation selected; you may be prompted for your {priv_tool} password.")
    subprocess.run(privilege_validate_cmd(priv_tool), check=True)
    return priv_tool


def _install_files_to_dest(
    font_files: list[Path],
    meta_file: Path,
    dest_dir: Path,
    *,
    priv_tool: str | None,
) -> None:
    all_files = [*font_files, meta_file]
    if priv_tool:
        subprocess.run([priv_tool, "mkdir", "-p", "--", str(dest_dir)], check=True)
        # Portable across GNU/Linux, macOS, and BSD: `install -m 644 -- <src...> <dest_dir>`
        chunk_size = 100
        for idx in range(0, len(all_files), chunk_size):
            batch = [str(f) for f in all_files[idx : idx + chunk_size]]
            subprocess.run(
                [priv_tool, "install", "-m", "644", "--", *batch, str(dest_dir)],
                check=True,
            )
    else:
        dest_dir.mkdir(parents=True, exist_ok=True)
        for src in all_files:
            shutil.copy2(src, dest_dir / src.name)


def install_font_batch(
    fonts: list[FontAsset],
    scope: InstallScope,
    *,
    resolve_fn: ResolveCallback | None = None,
    quiet: bool = False,
) -> list[InstallResult]:
    """Download, verify, extract, and install one or more FontAssets."""
    if not fonts:
        return []

    priv_tool = _resolve_privilege_tool(scope == InstallScope.GLOBAL, quiet=quiet)

    results: list[InstallResult] = []
    touched_source_dirs: list[Path] = []

    if not quiet:
        print(f"\nInstalling {len(fonts)} font(s) ({scope.value} scope)...")

    with tempfile.TemporaryDirectory(prefix="fontdeck_") as tmp:
        tmp_path = Path(tmp)

        for index, raw_font in enumerate(fonts, start=1):
            font = raw_font
            try:
                if resolve_fn is not None and not font.url and not font.urls and not font.named_urls:
                    if not quiet:
                        print(f"\n[{index}/{len(fonts)}] Resolving latest release for {font.name}...")
                    font = resolve_fn(font)

                if font.requires_tool and not shutil.which(font.requires_tool):
                    raise ExtractionError(
                        f"Missing required tool '{font.requires_tool}'. "
                        f"Install it first: {suggest_install_cmd(font.requires_tool)}"
                    )

                download_items: list[tuple[str, str]]
                if font.named_urls:
                    download_items = list(font.named_urls)
                elif font.urls:
                    download_items = [("", u) for u in font.urls]
                elif font.url:
                    download_items = [("", font.url)]
                else:
                    download_items = []

                if not download_items:
                    raise NetworkError(f"No download URL available for {font.name}.")

                if not quiet:
                    size_suffix = f" ({font.size_human})" if font.size_bytes > 0 else ""
                    print(f"\n[{index}/{len(fonts)}] ==> {font.name}{size_suffix}")

                work_dir = tmp_path / f"item_{index}"
                extract_dir = work_dir / "extracted"
                work_dir.mkdir(parents=True, exist_ok=True)
                extract_dir.mkdir(parents=True, exist_ok=True)

                sha_map = dict(font.extra_sha256)
                all_extracted: list[Path] = []

                for url_idx, (explicit_name, url) in enumerate(download_items, start=1):
                    url_basename = Path(url.split("?", 1)[0]).name
                    if explicit_name:
                        archive_name = Path(explicit_name).name
                    elif font.archive_type in (ArchiveType.TTF, ArchiveType.OTF, ArchiveType.TTC) and url_basename:
                        archive_name = url_basename
                    else:
                        archive_name = f"pkg_{url_idx}.{font.archive_type.value}"
                    archive_file = work_dir / archive_name

                    label = font.name if len(download_items) == 1 else f"{font.name} ({url_idx}/{len(download_items)})"
                    download_file(url, archive_file, label, quiet=quiet)

                    expected_sha = sha_map.get(url) or (font.sha256 if len(download_items) == 1 else "")
                    if expected_sha and not verify_sha256(archive_file, expected_sha):
                        raise ExtractionError(f"SHA-256 checksum mismatch for {label}.")

                    extracted = extract_font_files(archive_file, font.archive_type, extract_dir)
                    all_extracted.extend(extracted)

                if not all_extracted:
                    raise ExtractionError(f"No .ttf/.otf/.ttc files found in {font.name}.")

                meta_file = work_dir / METADATA_FILENAME
                meta_file.write_text(json.dumps(font.to_metadata_dict(), indent=2), encoding="utf-8")

                source_dir = get_source_dir(scope, font.source)
                dest_dir = source_dir / font.install_dirname
                _install_files_to_dest(all_extracted, meta_file, dest_dir, priv_tool=priv_tool)

                touched_source_dirs.append(source_dir)
                results.append(
                    InstallResult(
                        font=font,
                        success=True,
                        dest_dir=dest_dir,
                        files_installed=len(all_extracted),
                    )
                )
                if not quiet:
                    print(f"  Installed {len(all_extracted)} font file(s) -> {dest_dir}")

            except (NetworkError, ExtractionError, subprocess.CalledProcessError, OSError) as exc:
                results.append(InstallResult(font=font, success=False, error=str(exc)))
                if not quiet:
                    print(f"  Error installing {font.name}: {exc}", file=sys.stderr)

    if touched_source_dirs:
        refresh_font_cache(touched_source_dirs, priv_tool=priv_tool, quiet=quiet)

    return results


def _is_managed_font_dir(font: InstalledFont) -> bool:
    """Verify font.path is a direct child of a managed FontDeck source directory."""
    expected_parent = get_source_dir(font.scope, font.source).resolve()
    try:
        resolved = font.path.resolve()
    except OSError:
        return False
    return resolved.parent == expected_parent and resolved != expected_parent


def uninstall_fonts(
    installed_fonts: list[InstalledFont],
    *,
    quiet: bool = False,
) -> list[tuple[InstalledFont, bool, str]]:
    """Uninstall one or more FontDeck-managed font directories."""
    if not installed_fonts:
        return []

    needs_global = any(f.scope == InstallScope.GLOBAL for f in installed_fonts)
    priv_tool = _resolve_privilege_tool(needs_global, quiet=quiet)

    outcomes: list[tuple[InstalledFont, bool, str]] = []
    touched_user: list[Path] = []
    touched_global: list[Path] = []

    for item in installed_fonts:
        if not _is_managed_font_dir(item):
            outcomes.append((item, False, f"Refusing to remove unmanaged path: {item.path}"))
            continue
        if not item.path.exists():
            outcomes.append((item, False, f"Directory does not exist: {item.path}"))
            continue
        try:
            if item.scope == InstallScope.GLOBAL and priv_tool:
                subprocess.run([priv_tool, "rm", "-rf", "--", str(item.path)], check=True)
                touched_global.append(get_source_dir(item.scope, item.source))
            else:
                shutil.rmtree(item.path)
                if item.scope == InstallScope.GLOBAL:
                    touched_global.append(get_source_dir(item.scope, item.source))
                else:
                    touched_user.append(get_source_dir(item.scope, item.source))
            outcomes.append((item, True, ""))
            if not quiet:
                print(f"  Removed {item.display_name} ({item.path})")
        except (subprocess.CalledProcessError, OSError) as exc:
            outcomes.append((item, False, str(exc)))
            if not quiet:
                print(f"  Failed to remove {item.display_name}: {exc}", file=sys.stderr)

    if touched_user:
        refresh_font_cache(touched_user, priv_tool=None, quiet=quiet)
    if touched_global:
        refresh_font_cache(touched_global, priv_tool=priv_tool, quiet=quiet)

    return outcomes
