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
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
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
    sanitize_dirname,
)
from fontdeck.platform_os import (
    get_privilege_tool,
    is_root,
    needs_font_cache,
    privilege_validate_cmd,
    suggest_install_cmd,
    supports_global,
    windows_registration,
)

from fontdeck.windows_fonts import register_changes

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
    if os.name == "nt" and (":" in safe_name or Path(safe_name).is_reserved()):
        raise ExtractionError(f"Unsupported Windows font filename: {safe_name}")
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
                if total > MAX_EXTRACTED_BYTES:
                    raise ExtractionError("Download exceeds 512 MiB.")
                downloaded = 0
                while True:
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    downloaded += len(chunk)
                    if downloaded > MAX_EXTRACTED_BYTES:
                        raise ExtractionError("Download exceeds 512 MiB.")
                    out.write(chunk)
                    if progress_cb is not None:
                        progress_cb(downloaded, total)
                    elif not quiet:
                        _render_terminal_progress(label, downloaded, total)
                if total and downloaded != total:
                    raise OSError("Incomplete download")
            os.replace(part_file, dest)
            if progress_cb is None and not quiet:
                print()
            return
        except (ExtractionError, ValueError) as exc:
            part_file.unlink(missing_ok=True)
            raise ExtractionError(str(exc)) from exc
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
    budget: int | None = None,
) -> list[Path]:
    """Safely extract .ttf/.otf/.ttc files into extract_dir."""
    extract_dir.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []
    if budget is None:
        budget = MAX_EXTRACTED_BYTES

    if archive_type in (ArchiveType.TTF, ArchiveType.OTF, ArchiveType.TTC):
        target = _unique_target_path(extract_dir, archive_path.name)
        with archive_path.open("rb") as src, target.open("wb") as out:
            _copy_limited(src, out, budget)
        return [target]

    if archive_type == ArchiveType.CAB_EXE:
        cabextract = shutil.which("cabextract")
        if not cabextract:
            raise ExtractionError(
                "'cabextract' is required to extract Microsoft Core Fonts. "
                f"Install it first: {suggest_install_cmd('cabextract')}"
            )
        # Stream each Core Fonts member so cabextract cannot fill the staging disk.
        listing = subprocess.run(
            [cabextract, "-l", "--", str(archive_path)], capture_output=True, text=True, check=True
        )
        for line in listing.stdout.splitlines():
            fields = line.split("|", 2)
            if len(fields) != 3 or not fields[0].strip().isdigit():
                continue
            name = fields[2].strip()
            if not _is_valid_font_member(name) or any(c in name for c in "*?[]"):
                continue
            target = _unique_target_path(extract_dir, Path(name).name.lower())
            if int(fields[0]) > budget:
                raise ExtractionError("CAB exceeds remaining extraction limit.")
            with subprocess.Popen(
                [cabextract, "-q", "-p", "-F", name, "--", str(archive_path)],
                stdout=subprocess.PIPE,
            ) as proc, target.open("wb") as out:
                budget -= _copy_limited(proc.stdout, out, budget)
            if proc.returncode or target.stat().st_size != int(fields[0]):
                raise ExtractionError(f"Failed to extract {name}")
            extracted.append(target)
        return extracted

    if archive_type in (ArchiveType.TAR_XZ, ArchiveType.TAR_GZ):
        if archive_type == ArchiveType.TAR_XZ and not HAS_LZMA:
            raise ExtractionError("Python was built without lzma support; cannot extract .tar.xz.")
        mode = "r|xz" if archive_type == ArchiveType.TAR_XZ else "r|gz"
        try:
            with tarfile.open(archive_path, mode=mode) as tf:
                for member in tf:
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


def _metadata(directory: Path, source: FontSource) -> dict:
    marker = directory / METADATA_FILENAME
    if directory.is_symlink() or directory.parent.is_symlink() or marker.is_symlink() or not marker.is_file():
        return {}
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("source") != source.value:
        return {}
    identity = data.get("id")
    if not isinstance(identity, str) or not identity.strip() or sanitize_dirname(identity) != directory.name:
        return {}
    return data


def _check_contents(directory: Path, source: FontSource, identity: str) -> bool:
    """Validate ownership and return True for legacy installs without an inventory."""
    data = _metadata(directory, source)
    if not identity or data.get("id") != identity:
        raise PermissionError(f"Refusing to modify unmanaged directory: {directory}")
    # v1.0 had no inventory. Only accept its original metadata and font-only layout.
    names = data.get("files")
    legacy = "files" not in data
    if legacy and all(k in data for k in ("name", "repo", "version", "category")):
        names = [p.name for p in directory.iterdir() if p.name.lower().endswith(FONT_EXTENSIONS)]
    if not isinstance(names, list) or not names or not all(
        isinstance(n, str) and n.lower().endswith(FONT_EXTENSIONS) for n in names
    ):
        raise PermissionError(f"Invalid font inventory: {directory}")
    allowed = set(names) | {METADATA_FILENAME}
    for path in directory.iterdir():
        if path.name not in allowed or path.is_symlink() or not path.is_file():
            raise PermissionError(f"Unexpected file in font directory: {path}")
    return legacy


def _move_directory(src: Path, dst: Path, priv_tool: str | None) -> None:
    if priv_tool:
        subprocess.run([priv_tool, "mv", "--", str(src), str(dst)], check=True)
    else:
        src.rename(dst)


def _report_backup(path: Path) -> None:
    print(f"Legacy installation had no file inventory. Backup retained at {path}", file=sys.stderr)


def _replace_family(
    files: list[Path], marker: Path, destination: Path, font: FontAsset, priv_tool: str | None
) -> None:
    """Prepare a complete sibling directory before moving the old version aside."""
    parent = destination.parent
    if parent.is_symlink() or destination.is_symlink():
        raise PermissionError(f"Refusing linked destination: {destination}")
    token = uuid.uuid4().hex
    stage = parent / (".stage-" + token)
    backup = parent / (".backup-" + token)

    def remove(path):
        if priv_tool:
            subprocess.run([priv_tool, "rm", "-rf", "--", str(path)], check=True)
        else:
            shutil.rmtree(path)

    try:
        _install_files_to_dest(files, marker, stage, priv_tool=priv_tool)
        replacing = destination.exists()
        if replacing:
            legacy = _check_contents(destination, font.source, font.id)
            _move_directory(destination, backup, priv_tool)
        try:
            _move_directory(stage, destination, priv_tool)
            if windows_registration():
                try:
                    register_changes(destination, backup if replacing else None)
                except BaseException:
                    _move_directory(destination, stage, priv_tool)
                    raise
        except BaseException:
            if replacing:
                _move_directory(backup, destination, priv_tool)
            raise
        if replacing:
            if legacy:
                _report_backup(backup)
            else:
                remove(backup)
    finally:
        if stage.exists():
            remove(stage)


def detect_installed_fonts(scope: InstallScope | None = None) -> list[InstalledFont]:
    """Scan managed FontDeck directories and return currently installed fonts."""
    scopes = [scope] if scope is not None else [InstallScope.USER, InstallScope.GLOBAL]
    if not supports_global():
        scopes = [s for s in scopes if s == InstallScope.USER]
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
                metadata = _metadata(entry, source)
                if not metadata:
                    continue
                try:
                    font_files = [
                        p for p in entry.iterdir()
                        if p.name.lower().endswith(FONT_EXTENSIONS) and not p.is_symlink() and p.is_file()
                    ]
                    if not font_files:
                        continue
                    total_size = sum(p.stat().st_size for p in font_files)
                except OSError:
                    continue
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
    if windows_registration() and not quiet:
        print("Sign out and back in to apply Windows font changes.")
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
    if needs_elevation and not supports_global():
        raise PermissionError("Only user scope is available.")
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


def _download_archives(font: FontAsset, items: list[tuple[str, str]], work_dir: Path, quiet: bool):
    """Bound both pending transfers and temporary disk use. Extract in manifest order."""
    hashes = dict(font.extra_sha256)

    def fetch(index: int) -> Path:
        explicit, url = items[index]
        filename = Path(explicit or url.split("?", 1)[0]).name
        if font.archive_type not in (ArchiveType.TTF, ArchiveType.OTF, ArchiveType.TTC):
            filename = f"pkg_{index}.{font.archive_type.value}"
        elif not _is_valid_font_member(filename):
            raise ExtractionError(f"Invalid font filename: {filename}")
        folder = work_dir / str(index)
        folder.mkdir()
        archive = folder / filename
        download_file(url, archive, font.name, quiet=quiet or len(items) > 1)
        expected = hashes.get(url) or (font.sha256 if len(items) == 1 else "")
        if expected and not verify_sha256(archive, expected):
            raise ExtractionError(f"SHA-256 checksum mismatch for {filename}.")
        return archive

    if len(items) == 1:
        yield fetch(0)
        return
    workers = 3
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for start in range(0, len(items), workers):
            yield from pool.map(fetch, range(start, min(start + workers, len(items))))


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
            work_dir = tmp_path / f"item_{index}"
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

                extract_dir = work_dir / "extracted"
                work_dir.mkdir(parents=True, exist_ok=True)
                extract_dir.mkdir(parents=True, exist_ok=True)

                remaining = MAX_EXTRACTED_BYTES
                all_extracted: list[Path] = []
                for archive_file in _download_archives(font, download_items, work_dir, quiet):
                    extracted = extract_font_files(archive_file, font.archive_type, extract_dir, remaining)
                    remaining -= sum(path.stat().st_size for path in extracted)
                    archive_file.unlink()
                    all_extracted.extend(extracted)

                if not all_extracted:
                    raise ExtractionError(f"No .ttf/.otf/.ttc files found in {font.name}.")

                meta_file = work_dir / METADATA_FILENAME
                metadata = font.to_metadata_dict()
                metadata["files"] = sorted(path.name for path in all_extracted)
                meta_file.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

                source_dir = get_source_dir(scope, font.source)
                dest_dir = source_dir / font.install_dirname
                _replace_family(all_extracted, meta_file, dest_dir, font, priv_tool)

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
            finally:
                shutil.rmtree(work_dir, ignore_errors=True)

    if touched_source_dirs:
        refresh_font_cache(touched_source_dirs, priv_tool=priv_tool, quiet=quiet)

    return results


def _is_managed_font_dir(font: InstalledFont) -> bool:
    """Verify font.path is a direct child of a managed FontDeck source directory."""
    expected_parent = get_source_dir(font.scope, font.source)
    if font.path.parent != expected_parent or font.path.name != font.name:
        return False
    expected_parent = expected_parent.resolve()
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
            legacy = _check_contents(item.path, item.source, item.font_id)
            tool = priv_tool if item.scope == InstallScope.GLOBAL else None
            if legacy or windows_registration():
                backup = item.path.with_name(".backup-" + uuid.uuid4().hex)
                _move_directory(item.path, backup, tool)
                if windows_registration():
                    try:
                        register_changes(item.path, backup, removing=True)
                    except BaseException:
                        _move_directory(backup, item.path, tool)
                        raise
                if legacy:
                    _report_backup(backup)
                else:
                    shutil.rmtree(backup)
            elif tool:
                subprocess.run([tool, "rm", "-rf", "--", str(item.path)], check=True)
            else:
                shutil.rmtree(item.path)
            touched = touched_global if item.scope == InstallScope.GLOBAL else touched_user
            touched.append(get_source_dir(item.scope, item.source))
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
