"""Command-line interface and main entry point for FontDeck."""

from __future__ import annotations

import argparse
import difflib
import subprocess
import sys
from typing import Sequence
from concurrent.futures import ThreadPoolExecutor

from fontdeck import APP_NAME, __version__
from fontdeck.cache import CatalogCache
from fontdeck.config import NetworkError
from fontdeck.installer import detect_installed_fonts, install_font_batch, uninstall_fonts
from fontdeck.models import FontAsset, FontSource, InstalledFont, InstallScope
from fontdeck.providers import get_all_providers, resolve_font_asset
from pathlib import Path
from fontdeck.platform_os import portable_root, supports_global


def _norm(value: str) -> str:
    return "".join(ch for ch in value.casefold() if ch.isalnum())


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=APP_NAME,
        description=(
            "Interactive Terminal UI & CLI font installer for Linux, BSD/Unix, macOS, and Windows "
            "(Nerd Fonts, Google Fonts, Microsoft Fonts, and Popular Dev Fonts)."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"{APP_NAME} {__version__}",
    )
    parser.add_argument(
        "-s",
        "--source",
        choices=["nerd", "google", "microsoft", "popular", "all"],
        default=None,
        help="Font provider to open or query (default: nerd in TUI, all in CLI lookup).",
    )
    parser.add_argument(
        "--scope",
        choices=["user", "global"],
        default=None,
        help="Installation or removal scope for CLI actions (default: user for --install, both for --installed/--uninstall/--update).",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        dest="list_catalog",
        help="List available fonts from the selected source(s).",
    )
    parser.add_argument(
        "--filter",
        default="",
        help="Filter fonts by substring when using --list.",
    )
    parser.add_argument(
        "-i",
        "--install",
        nargs="+",
        metavar="FONT",
        help="Install one or more fonts non-interactively by name or ID.",
    )
    parser.add_argument(
        "--installed",
        action="store_true",
        help="List fonts currently installed and managed by FontDeck.",
    )
    parser.add_argument(
        "-u",
        "--uninstall",
        nargs="+",
        metavar="FONT",
        help="Uninstall one or more FontDeck-managed fonts by name.",
    )
    parser.add_argument(
        "--update",
        nargs="*",
        metavar="FONT",
        help="Update installed fonts (all installed if no names are provided).",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="Automatically accept EULA and confirmation prompts in CLI mode.",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Bypass local catalog cache and fetch fresh upstream metadata.",
    )
    parser.add_argument(
        "--clear-cache",
        action="store_true",
        help="Delete locally cached font catalogs and exit.",
    )
    parser.add_argument("--font-dir", type=Path, metavar="DIR",
                        help="Manage a portable folder without system registration or font cache changes.")
    return parser


def _sources_from_arg(source_arg: str | None, *, default_all: bool = False) -> list[FontSource]:
    if source_arg == "all" or (source_arg is None and default_all):
        return [FontSource.NERD, FontSource.POPULAR, FontSource.MICROSOFT, FontSource.GOOGLE]
    if source_arg is None:
        return [FontSource.NERD]
    return [FontSource(source_arg)]


def _match_font(query: str, catalog: list[FontAsset]) -> FontAsset | None:
    q_low = query.strip().casefold()
    q_norm = _norm(query)
    # 1. Exact ID or display name
    for font in catalog:
        if font.id.casefold() == q_low or font.name.casefold() == q_low:
            return font
    # 2. Space/punctuation-insensitive exact match
    for font in catalog:
        if _norm(font.id) == q_norm or _norm(font.name) == q_norm:
            return font
    return None


def _confirm_eula_cli(eula_fonts: list[FontAsset], assume_yes: bool) -> bool:
    if assume_yes:
        return True
    notice = eula_fonts[0].eula_notice
    names = ", ".join(f.name for f in eula_fonts)
    print(f"\nLicense / EULA Notice for: {names}")
    print(f"  {notice}\n")
    if not sys.stdin.isatty():
        print("Error: EULA acceptance required. Re-run with --yes to accept non-interactively.", file=sys.stderr)
        return False
    try:
        answer = input("Accept license terms and proceed? [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in ("y", "yes")


def _catalogs(providers, sources, refresh):
    # Resolve in parallel but preserve source priority for ambiguous font names.
    with ThreadPoolExecutor(max_workers=min(4, len(sources))) as pool:
        pending = {
            source: pool.submit(providers[source].list_fonts, force_refresh=refresh)
            for source in sources
        }
        for source, future in pending.items():
            yield source, future


def _cmd_list(args: argparse.Namespace, cache: CatalogCache) -> int:
    sources = _sources_from_arg(args.source, default_all=False)
    providers = get_all_providers(cache)
    query_norm = _norm(args.filter)
    total = 0

    for source, future in _catalogs(providers, sources, args.refresh):
        try:
            subtitle, fonts = future.result()
        except NetworkError as exc:
            print(f"[{source.display_name}] Error: {exc}", file=sys.stderr)
            return 1

        if query_norm:
            fonts = [
                f
                for f in fonts
                if query_norm in _norm(f.name)
                or query_norm in _norm(f.id)
                or query_norm in _norm(f.category)
            ]

        print(f"\n=== {source.display_name} ({subtitle}) — {len(fonts)} match(es) ===")
        for font in fonts:
            size_col = font.size_human if font.size_bytes > 0 else "—"
            eula = " [EULA]" if font.requires_eula else ""
            print(f"  {font.name:<34} {font.category:<18} {size_col:>8}{eula}")
        total += len(fonts)

    print(f"\nTotal: {total} font(s).")
    return 0


def _cmd_installed(args: argparse.Namespace) -> int:
    scope_filter = InstallScope(args.scope) if args.scope else None
    installed = detect_installed_fonts(scope=scope_filter)
    if not installed:
        print("No FontDeck-managed fonts are currently installed.")
        return 0

    print(f"{'FONT':<30} {'SOURCE':<14} {'SCOPE':<8} {'FILES':>5} {'SIZE':>8}  PATH")
    print("-" * 92)
    for item in installed:
        print(
            f"{item.display_name:<30} {item.source.display_name:<14} "
            f"{item.scope.value:<8} {item.file_count:>5} {item.size_human:>8}  {item.path}"
        )
    print(f"\nTotal installed: {len(installed)}")
    return 0


def _cmd_install(args: argparse.Namespace, cache: CatalogCache) -> int:
    sources = _sources_from_arg(args.source, default_all=True)
    providers = get_all_providers(cache)

    loaded_catalogs: list[FontAsset] = []
    for source, future in _catalogs(providers, sources, args.refresh):
        try:
            _, fonts = future.result()
            loaded_catalogs.extend(fonts)
        except NetworkError as exc:
            print(f"Warning: Could not load {source.display_name}: {exc}", file=sys.stderr)

    if not loaded_catalogs:
        print("Error: Could not load any font catalog.", file=sys.stderr)
        return 1

    to_install: list[FontAsset] = []
    missing: list[str] = []

    for requested in args.install:
        match = _match_font(requested, loaded_catalogs)
        if match is not None:
            to_install.append(match)
        else:
            missing.append(requested)

    if missing:
        all_names = [f.name for f in loaded_catalogs]
        for item in missing:
            suggestions = difflib.get_close_matches(item, all_names, n=3, cutoff=0.5)
            hint = f" (did you mean: {', '.join(suggestions)}?)" if suggestions else ""
            print(f"Error: Font not found: '{item}'{hint}", file=sys.stderr)
        if not to_install:
            return 1

    eula_fonts = [f for f in to_install if f.requires_eula]
    if eula_fonts and not _confirm_eula_cli(eula_fonts, assume_yes=args.yes):
        print("Cancelled.")
        return 1

    scope = InstallScope(args.scope or "user")
    try:
        results = install_font_batch(
            to_install,
            scope,
            resolve_fn=lambda f: resolve_font_asset(f, cache, force_refresh=args.refresh),
        )
    except (PermissionError, subprocess.CalledProcessError) as exc:
        print(f"Installation aborted: {exc}", file=sys.stderr)
        return 1

    succeeded = [r for r in results if r.success]
    failed = [r for r in results if not r.success]
    print(f"\nSummary: {len(succeeded)} installed, {len(failed)} failed.")
    return 0 if not failed and not missing else 1


def _match_installed(names: list[str], installed: list[InstalledFont]) -> tuple[list[InstalledFont], list[str]]:
    matched: list[InstalledFont] = []
    missing: list[str] = []
    for name in names:
        q_norm = _norm(name)
        hits = [
            item
            for item in installed
            if _norm(item.name) == q_norm
            or _norm(item.display_name) == q_norm
            or _norm(item.effective_id) == q_norm
        ]
        if hits:
            for h in hits:
                if h not in matched:
                    matched.append(h)
        else:
            missing.append(name)
    return matched, missing


def _cmd_uninstall(args: argparse.Namespace) -> int:
    scope_filter = InstallScope(args.scope) if args.scope else None
    installed = detect_installed_fonts(scope=scope_filter)
    targets, missing = _match_installed(args.uninstall, installed)

    for item in missing:
        print(f"Warning: Installed font not found: '{item}'", file=sys.stderr)
    if not targets:
        print("Nothing to uninstall.", file=sys.stderr)
        return 1

    try:
        outcomes = uninstall_fonts(targets)
    except (PermissionError, subprocess.CalledProcessError) as exc:
        print(f"Uninstallation aborted: {exc}", file=sys.stderr)
        return 1

    ok = sum(1 for _, success, _ in outcomes if success)
    fail = len(outcomes) - ok
    print(f"\nSummary: {ok} removed, {fail} failed.")
    return 0 if fail == 0 and not missing else 1


def _run_update_targets(
    targets: list[InstalledFont],
    cache: CatalogCache,
    *,
    force_refresh: bool = True,
    assume_yes: bool = False,
) -> int:
    if not targets:
        print("No installed fonts to update.")
        return 0

    by_scope: dict[InstallScope, list[FontAsset]] = {InstallScope.USER: [], InstallScope.GLOBAL: []}
    providers = get_all_providers(cache)
    catalog_cache: dict[FontSource, list[FontAsset]] = {}

    failed = 0
    current = 0
    for item in targets:
        if item.source not in catalog_cache:
            try:
                _, fonts = providers[item.source].list_fonts(force_refresh=force_refresh)
                catalog_cache[item.source] = fonts
            except NetworkError as exc:
                print(f"Warning: Could not refresh {item.source.display_name}: {exc}", file=sys.stderr)
                catalog_cache[item.source] = []

        catalog = catalog_cache[item.source]
        asset = _match_font(item.effective_id, catalog) or _match_font(item.display_name, catalog)
        if asset is None:
            print(f"Warning: Could not find upstream entry for '{item.display_name}' ({item.source.value}); skipping.", file=sys.stderr)
            failed += 1
            continue
        if asset.repo and not asset.url:
            try:
                asset = resolve_font_asset(asset, cache, force_refresh=force_refresh)
            except NetworkError as exc:
                print(f"Cannot resolve {asset.name}: {exc}", file=sys.stderr)
                failed += 1
                continue
        if asset.version and asset.version != "latest" and item.version == asset.version:
            current += 1
            continue
        by_scope[item.scope].append(asset)

    all_assets = by_scope[InstallScope.USER] + by_scope[InstallScope.GLOBAL]
    if current:
        print(f"{current} already up to date.")
    if not all_assets:
        return int(bool(failed))

    eula_fonts = [f for f in all_assets if f.requires_eula]
    if eula_fonts and not _confirm_eula_cli(eula_fonts, assume_yes=assume_yes):
        print("Cancelled.")
        return 1

    total_ok = 0
    total_fail = failed
    for scope, assets in by_scope.items():
        if not assets:
            continue
        try:
            results = install_font_batch(
                assets,
                scope,
                resolve_fn=lambda f: resolve_font_asset(f, cache, force_refresh=force_refresh),
            )
        except (PermissionError, subprocess.CalledProcessError) as exc:
            print(f"Update aborted for {scope.value} scope: {exc}", file=sys.stderr)
            return 1
        total_ok += sum(1 for r in results if r.success)
        total_fail += sum(1 for r in results if not r.success)

    print(f"\nUpdate summary: {total_ok} updated, {total_fail} failed.")
    return 0 if total_fail == 0 else 1


def _cmd_update(args: argparse.Namespace, cache: CatalogCache) -> int:
    scope_filter = InstallScope(args.scope) if args.scope else None
    installed = detect_installed_fonts(scope=scope_filter)
    missing = []
    if args.update:
        targets, missing = _match_installed(args.update, installed)
        for item in missing:
            print(f"Warning: Installed font not found: '{item}'", file=sys.stderr)
    else:
        targets = installed

    status = _run_update_targets(targets, cache, force_refresh=True, assume_yes=args.yes)
    return status or int(bool(missing))


def _run_interactive(args: argparse.Namespace, cache: CatalogCache) -> int:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print(
            "Error: Interactive TUI requires a terminal (TTY). "
            "Use CLI flags like --list or --install for non-interactive mode.",
            file=sys.stderr,
        )
        return 1

    try:
        from fontdeck.tui import FontDeckTUI
    except ImportError as exc:
        print(f"Interactive mode requires curses ({exc}). On Windows install windows-curses "
              "or use --list, --install or --installed.", file=sys.stderr)
        return 1

    initial_source = FontSource(args.source) if args.source and args.source != "all" else FontSource.NERD
    tui = FontDeckTUI(initial_source=initial_source, cache=cache, force_refresh=args.refresh)
    action = tui.run()

    if action.kind == "cancel":
        print("Cancelled.")
        return 0

    if action.kind == "install":
        try:
            results = install_font_batch(
                action.fonts,
                action.scope,
                resolve_fn=lambda f: resolve_font_asset(f, cache, force_refresh=args.refresh),
            )
        except (PermissionError, subprocess.CalledProcessError) as exc:
            print(f"\nInstallation failed: {exc}", file=sys.stderr)
            return 1
        ok = sum(1 for r in results if r.success)
        fail = len(results) - ok
        print(f"\nDone! {ok} font(s) installed, {fail} failed.")
        return 0 if fail == 0 else 1

    if action.kind == "uninstall":
        try:
            outcomes = uninstall_fonts(action.installed_targets)
        except (PermissionError, subprocess.CalledProcessError) as exc:
            print(f"\nUninstallation failed: {exc}", file=sys.stderr)
            return 1
        ok = sum(1 for _, success, _ in outcomes if success)
        fail = len(outcomes) - ok
        print(f"\nDone! {ok} font(s) removed, {fail} failed.")
        return 0 if fail == 0 else 1

    if action.kind == "update":
        return _run_update_targets(action.installed_targets, cache, force_refresh=True, assume_yes=True)

    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    folder = args.font_dir.expanduser().resolve() if args.font_dir else None
    token = portable_root.set(folder)
    try:
        if args.scope == "global" and not supports_global():
            print("Global scope is unavailable on Windows or in portable mode.", file=sys.stderr)
            return 1
        cache = CatalogCache()
        if args.clear_cache:
            removed = cache.clear()
            print(f"Cleared {removed} cached catalog file(s) from {cache.cache_dir}.")
            return 0
        if args.list_catalog:
            return _cmd_list(args, cache)
        if args.installed:
            return _cmd_installed(args)
        if args.install:
            return _cmd_install(args, cache)
        if args.uninstall:
            return _cmd_uninstall(args)
        if args.update is not None:
            return _cmd_update(args, cache)
        return _run_interactive(args, cache)
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
    finally:
        portable_root.reset(token)
