"""Interactive curses Terminal UI for FontDeck."""

from __future__ import annotations

import curses
import os
import textwrap
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from fontdeck import __version__
from fontdeck.cache import CatalogCache
from fontdeck.config import NetworkError
from fontdeck.installer import detect_installed_fonts
from fontdeck.models import FontAsset, FontSource, InstalledFont, InstallScope
from fontdeck.platform_os import get_fonts_root, get_privilege_tool, supports_global
from fontdeck.providers import get_all_providers

TabKey = Literal["nerd", "google", "microsoft", "popular", "installed"]
TABS: tuple[tuple[TabKey, str], ...] = (
    ("nerd", "Nerd Fonts"),
    ("google", "Google Fonts"),
    ("microsoft", "Microsoft"),
    ("popular", "Popular Dev"),
    ("installed", "Installed"),
)


@dataclass
class TUIAction:
    """Result returned by the TUI to the caller."""

    kind: Literal["install", "uninstall", "update", "cancel"]
    fonts: list[FontAsset]
    installed_targets: list[InstalledFont]
    scope: InstallScope = InstallScope.USER


@lru_cache(maxsize=16384)
def _normalize_search(text: str) -> str:
    """Case- and space-insensitive normalization for effortless search."""
    return "".join(ch for ch in text.casefold() if not ch.isspace())


def _matches_query(query: str, *fields: str) -> bool:
    if not query:
        return True
    norm_q = _normalize_search(query)
    if not norm_q:
        return True
    raw_q = query.casefold()
    for field in fields:
        if not field:
            continue
        if raw_q in field.casefold() or norm_q in _normalize_search(field):
            return True
    return False


def _init_colors() -> None:
    if not curses.has_colors():
        return
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_CYAN, -1)  # Header / accents
    curses.init_pair(2, curses.COLOR_BLACK, curses.COLOR_CYAN)  # Highlighted row
    curses.init_pair(3, curses.COLOR_GREEN, -1)  # Selected / installed
    curses.init_pair(4, curses.COLOR_YELLOW, -1)  # Search / warnings / EULA
    curses.init_pair(5, curses.COLOR_WHITE, -1)  # Normal text
    curses.init_pair(6, curses.COLOR_RED, -1)  # Errors / uninstall
    curses.init_pair(7, curses.COLOR_BLACK, curses.COLOR_WHITE)  # Active tab


def _safe_addstr(win: curses.window, y: int, x: int, text: str, attr: int = 0) -> None:
    max_y, max_x = win.getmaxyx()
    if y < 0 or y >= max_y or x < 0 or x >= max_x:
        return
    available = max_x - x - 1
    if available <= 0:
        return
    try:
        win.addnstr(y, x, text, available, attr)
    except curses.error:
        pass


def _installed_lookup(installed: list[InstalledFont]) -> dict[tuple[FontSource, str], set[InstallScope]]:
    lookup: dict[tuple[FontSource, str], set[InstallScope]] = {}
    for item in installed:
        keys = {
            item.name.casefold(),
            item.effective_id.casefold(),
            item.display_name.casefold(),
        }
        for key in keys:
            lookup.setdefault((item.source, key), set()).add(item.scope)
    return lookup


def _badge_for_font(
    font: FontAsset,
    lookup: dict[tuple[FontSource, str], set[InstallScope]],
) -> str:
    scopes = (
        lookup.get((font.source, font.install_dirname.casefold()))
        or lookup.get((font.source, font.id.casefold()))
        or lookup.get((font.source, font.name.casefold()))
    )
    if not scopes:
        return ""
    if InstallScope.USER in scopes and InstallScope.GLOBAL in scopes:
        return "[user+global]"
    if InstallScope.GLOBAL in scopes:
        return "[global]"
    return "[user]"


class FontDeckTUI:
    """Stateful multi-tab curses TUI preserving selections across navigation."""

    def __init__(
        self,
        initial_source: FontSource = FontSource.NERD,
        cache: CatalogCache | None = None,
        *,
        force_refresh: bool = False,
    ) -> None:
        self.cache = cache or CatalogCache()
        self.providers = get_all_providers(self.cache)
        self.force_refresh = force_refresh

        self.tab_idx = next(
            (i for i, (key, _) in enumerate(TABS) if key == initial_source.value),
            0,
        )
        self.catalogs: dict[FontSource, tuple[str, list[FontAsset]]] = {}
        self.load_errors: dict[FontSource, str] = {}

        self.selected_assets: dict[str, FontAsset] = {}
        self.selected_installed: dict[str, InstalledFont] = {}
        self.installed_list: list[InstalledFont] = detect_installed_fonts()
        self.installed_map = _installed_lookup(self.installed_list)

        self.queries: dict[TabKey, str] = {key: "" for key, _ in TABS}
        self.cursors: dict[TabKey, int] = {key: 0 for key, _ in TABS}
        self.scrolls: dict[TabKey, int] = {key: 0 for key, _ in TABS}
        self.status_msg = ""

    @property
    def active_tab(self) -> TabKey:
        return TABS[self.tab_idx][0]

    def _draw_loading(self, stdscr: curses.window, label: str) -> None:
        max_y, max_x = stdscr.getmaxyx()
        stdscr.erase()
        _safe_addstr(
            stdscr,
            0,
            0,
            f" FontDeck v{__version__} ".ljust(max(1, max_x - 1)),
            curses.color_pair(1) | curses.A_BOLD,
        )
        msg = f"Loading {label} catalog..."
        _safe_addstr(stdscr, max(2, max_y // 2), max(2, (max_x - len(msg)) // 2), msg, curses.color_pair(4) | curses.A_BOLD)
        stdscr.refresh()

    def _ensure_catalog(self, stdscr: curses.window, source: FontSource, *, refresh: bool = False) -> None:
        if source in self.catalogs and not refresh:
            return
        self._draw_loading(stdscr, source.display_name)
        try:
            subtitle, fonts = self.providers[source].list_fonts(force_refresh=refresh or self.force_refresh)
            self.catalogs[source] = (subtitle, fonts)
            self.load_errors.pop(source, None)
            self.status_msg = ""
        except NetworkError as exc:
            self.load_errors[source] = str(exc)
            self.catalogs.setdefault(source, ("Offline / error", []))

    def _refresh_installed(self) -> None:
        self.installed_list = detect_installed_fonts()
        self.installed_map = _installed_lookup(self.installed_list)

    def _confirm_eula_screen(self, stdscr: curses.window, eula_fonts: list[FontAsset]) -> bool:
        notice = eula_fonts[0].eula_notice or (
            "One or more selected fonts require accepting their upstream End-User License Agreement (EULA)."
        )
        names = ", ".join(f.name for f in eula_fonts[:5])
        if len(eula_fonts) > 5:
            names += f" (+{len(eula_fonts) - 5} more)"

        while True:
            max_y, max_x = stdscr.getmaxyx()
            stdscr.erase()
            _safe_addstr(
                stdscr,
                0,
                0,
                " License / EULA Confirmation ".ljust(max(1, max_x - 1)),
                curses.color_pair(4) | curses.A_BOLD,
            )
            _safe_addstr(stdscr, 2, 2, f"Affected package(s): {names}", curses.A_BOLD)

            wrap_width = max(30, max_x - 6)
            wrapped = textwrap.wrap(notice, width=wrap_width)
            for idx, line in enumerate(wrapped):
                _safe_addstr(stdscr, 4 + idx, 2, line)

            prompt_y = min(max_y - 4, 6 + len(wrapped))
            _safe_addstr(
                stdscr,
                prompt_y,
                2,
                "Do you accept these license terms and wish to proceed?",
                curses.color_pair(3) | curses.A_BOLD,
            )
            _safe_addstr(stdscr, max_y - 2, 0, "-" * max(0, max_x - 1), curses.A_DIM)
            _safe_addstr(
                stdscr,
                max_y - 1,
                0,
                " [y / Enter] Accept & Continue   [n / Esc] Back",
                curses.color_pair(1),
            )
            stdscr.refresh()

            ch = stdscr.getch()
            if ch in (ord("y"), ord("Y"), 10, 13, curses.KEY_ENTER):
                return True
            if ch in (ord("n"), ord("N"), 27, ord("b"), ord("q")):
                return False

    def _select_scope_screen(
        self,
        stdscr: curses.window,
        selected_fonts: list[FontAsset],
    ) -> InstallScope | None:
        if not supports_global():
            return InstallScope.USER
        priv = get_privilege_tool()
        priv_hint = f"Requires {priv}" if priv else "Requires root privileges"
        options = [
            (
                InstallScope.USER,
                "Current User Only",
                str(get_fonts_root(InstallScope.USER)),
                "No admin privileges required; available only to your account.",
            ),
            (
                InstallScope.GLOBAL,
                "Global (All Users)",
                str(get_fonts_root(InstallScope.GLOBAL)),
                f"{priv_hint}; available system-wide for every user.",
            ),
        ]
        cursor = 0

        while True:
            max_y, max_x = stdscr.getmaxyx()
            stdscr.erase()
            _safe_addstr(
                stdscr,
                0,
                0,
                " Installation Scope ".ljust(max(1, max_x - 1)),
                curses.color_pair(1) | curses.A_BOLD,
            )
            preview = ", ".join(f.name for f in selected_fonts[:4])
            if len(selected_fonts) > 4:
                preview += f" (+{len(selected_fonts) - 4} more)"
            _safe_addstr(
                stdscr,
                2,
                2,
                f"Fonts to install ({len(selected_fonts)}): {preview}",
                curses.color_pair(3) | curses.A_BOLD,
            )
            _safe_addstr(stdscr, 4, 2, "Choose installation target:", curses.A_BOLD)

            for idx, (_, label, path, desc) in enumerate(options):
                y = 6 + idx * 4
                is_cur = idx == cursor
                bullet = "(*)" if is_cur else "( )"
                attr = curses.color_pair(2) | curses.A_BOLD if is_cur else curses.A_NORMAL
                _safe_addstr(stdscr, y, 3, f" {bullet} {label} ", attr)
                _safe_addstr(stdscr, y + 1, 8, f"Root: {path}", curses.color_pair(4))
                _safe_addstr(stdscr, y + 2, 8, desc, curses.A_DIM)

            _safe_addstr(stdscr, max_y - 2, 0, "-" * max(0, max_x - 1), curses.A_DIM)
            _safe_addstr(
                stdscr,
                max_y - 1,
                0,
                " [Up/Down] Choose   [Enter] Install   [Esc/b] Back to Picker",
                curses.color_pair(1),
            )
            stdscr.refresh()

            ch = stdscr.getch()
            if ch in (curses.KEY_UP, curses.KEY_DOWN, ord("j"), ord("k")):
                cursor = 1 - cursor
            elif ch in (10, 13, curses.KEY_ENTER):
                return options[cursor][0]
            elif ch in (27, ord("b"), ord("q")):
                return None

    def _installed_action_screen(
        self,
        stdscr: curses.window,
        targets: list[InstalledFont],
    ) -> Literal["uninstall", "update"] | None:
        options: list[tuple[Literal["uninstall", "update"], str, str]] = [
            ("update", "Update Selected", "Download the latest upstream version for each selected font."),
            ("uninstall", "Uninstall Selected", "Remove the selected font directories and refresh the font cache."),
        ]
        cursor = 0

        while True:
            max_y, max_x = stdscr.getmaxyx()
            stdscr.erase()
            _safe_addstr(
                stdscr,
                0,
                0,
                " Manage Installed Fonts ".ljust(max(1, max_x - 1)),
                curses.color_pair(1) | curses.A_BOLD,
            )
            preview = ", ".join(f"{t.display_name} ({t.scope.value})" for t in targets[:3])
            if len(targets) > 3:
                preview += f" (+{len(targets) - 3} more)"
            _safe_addstr(stdscr, 2, 2, f"Selected ({len(targets)}): {preview}", curses.color_pair(4) | curses.A_BOLD)

            for idx, (act, label, desc) in enumerate(options):
                y = 5 + idx * 3
                is_cur = idx == cursor
                bullet = "(*)" if is_cur else "( )"
                if is_cur:
                    attr = curses.color_pair(2) | curses.A_BOLD
                elif act == "uninstall":
                    attr = curses.color_pair(6) | curses.A_BOLD
                else:
                    attr = curses.color_pair(3) | curses.A_BOLD
                _safe_addstr(stdscr, y, 3, f" {bullet} {label} ", attr)
                _safe_addstr(stdscr, y + 1, 8, desc, curses.A_DIM)

            _safe_addstr(stdscr, max_y - 2, 0, "-" * max(0, max_x - 1), curses.A_DIM)
            _safe_addstr(
                stdscr,
                max_y - 1,
                0,
                " [Up/Down] Choose   [Enter] Confirm   [Esc/b] Back",
                curses.color_pair(1),
            )
            stdscr.refresh()

            ch = stdscr.getch()
            if ch in (curses.KEY_UP, curses.KEY_DOWN, ord("j"), ord("k")):
                cursor = 1 - cursor
            elif ch in (10, 13, curses.KEY_ENTER):
                return options[cursor][0]
            elif ch in (27, ord("b"), ord("q")):
                return None

    def _draw_tabs(self, stdscr: curses.window, max_x: int) -> None:
        x = 1
        for idx, (key, label) in enumerate(TABS):
            count_suffix = f" ({len(self.installed_list)})" if key == "installed" else ""
            chip = f" {idx + 1}:{label}{count_suffix} "
            attr = (
                curses.color_pair(7) | curses.A_BOLD
                if idx == self.tab_idx
                else curses.color_pair(1)
            )
            _safe_addstr(stdscr, 1, x, chip, attr)
            x += len(chip) + 1
            if x >= max_x - 2:
                break

    def _run_loop(self, stdscr: curses.window) -> TUIAction:
        curses.curs_set(0)
        stdscr.keypad(True)
        _init_colors()

        last_filter = None
        while True:
            tab = self.active_tab
            is_installed_tab = tab == "installed"
            source = None if is_installed_tab else FontSource(tab)

            if source is not None:
                self._ensure_catalog(stdscr, source)
                subtitle, all_fonts = self.catalogs.get(source, ("", []))
                error_msg = self.load_errors.get(source, "")
            else:
                subtitle = f"{len(self.installed_list)} font(s) managed by FontDeck"
                all_fonts = []
                error_msg = ""

            query = self.queries[tab]
            rows = self.installed_list if is_installed_tab else all_fonts
            # Navigation and selection do not change the filtered rows.
            if last_filter is None or last_filter[0] is not rows or last_filter[1] != query:
                last_filter = (rows, query)
                if is_installed_tab:
                    filtered_installed = [
                        item
                        for item in self.installed_list
                        if _matches_query(query, item.display_name, item.name, item.source.display_name, item.scope.value)
                    ]
                    filtered_count = len(filtered_installed)
                    filtered_fonts: list[FontAsset] = []
                else:
                    filtered_fonts = [
                        f
                        for f in all_fonts
                        if _matches_query(query, f.name, f.id, f.category, f.description)
                    ]
                    filtered_count = len(filtered_fonts)
                    filtered_installed = []

            max_y, max_x = stdscr.getmaxyx()
            cursor = max(0, min(self.cursors[tab], max(0, filtered_count - 1)))
            self.cursors[tab] = cursor

            list_top = 6
            list_height = max(1, max_y - list_top - 4)
            scroll = self.scrolls[tab]
            if cursor < scroll:
                scroll = cursor
            elif cursor >= scroll + list_height:
                scroll = cursor - list_height + 1
            self.scrolls[tab] = scroll

            stdscr.erase()

            # Top header bar
            sel_count = len(self.selected_installed) if is_installed_tab else len(self.selected_assets)
            header_left = f" FontDeck v{__version__} — {subtitle}"
            header_right = f" Selected: {sel_count} "
            pad = max(1, max_x - 1 - len(header_left) - len(header_right))
            header_line = f"{header_left}{' ' * pad}{header_right}"
            _safe_addstr(stdscr, 0, 0, header_line, curses.color_pair(1) | curses.A_BOLD)

            # Tabs bar
            self._draw_tabs(stdscr, max_x)

            # Search bar
            _safe_addstr(stdscr, 3, 1, "Search: ", curses.color_pair(4) | curses.A_BOLD)
            _safe_addstr(stdscr, 3, 9, query + "_", curses.A_NORMAL)
            _safe_addstr(stdscr, 4, 0, "-" * max(0, max_x - 1), curses.A_DIM)

            # Dynamic column widths
            usable_w = max(40, max_x - 4)
            name_w = max(20, min(36, usable_w - 38))
            cat_w = 18

            if is_installed_tab:
                col_hdr = f"     {'FONT NAME':<{name_w}} {'SOURCE':<14} {'SCOPE':<8} {'FILES':>5} {'SIZE':>8}"
            else:
                col_hdr = f"     {'FONT NAME':<{name_w}} {'CATEGORY':<{cat_w}} {'SIZE':>8}  {'STATUS'}"
            _safe_addstr(stdscr, 5, 1, col_hdr, curses.A_BOLD | curses.A_DIM)

            detail_text = ""

            if error_msg and filtered_count == 0:
                _safe_addstr(stdscr, list_top + 1, 3, f"Error: {error_msg}", curses.color_pair(6) | curses.A_BOLD)
                _safe_addstr(stdscr, list_top + 2, 3, "Press Ctrl+R to retry or switch tabs with Tab.", curses.A_DIM)
            elif filtered_count == 0:
                empty_msg = "No installed fonts found yet." if is_installed_tab and not query else "No fonts match your filter."
                _safe_addstr(stdscr, list_top + 1, 3, empty_msg, curses.color_pair(4))
            elif is_installed_tab:
                visible_inst = filtered_installed[scroll : scroll + list_height]
                for idx, item in enumerate(visible_inst):
                    real_idx = scroll + idx
                    y = list_top + idx
                    is_cur = real_idx == cursor
                    item_key = str(item.path)
                    is_sel = item_key in self.selected_installed
                    mark = "[x]" if is_sel else "[ ]"
                    name_col = item.display_name[:name_w]
                    line = (
                        f" {mark} {name_col:<{name_w}} {item.source.display_name:<14} "
                        f"{item.scope.value:<8} {item.file_count:>5} {item.size_human:>8}"
                    )
                    if is_cur:
                        _safe_addstr(stdscr, y, 1, line.ljust(max(0, max_x - 3)), curses.color_pair(2) | curses.A_BOLD)
                        ver = f"  Version: {item.version}" if item.version else ""
                        detail_text = f"Path: {item.path}{ver}"
                    elif is_sel:
                        _safe_addstr(stdscr, y, 1, line, curses.color_pair(6) | curses.A_BOLD)
                    else:
                        _safe_addstr(stdscr, y, 1, line)
            else:
                visible_fonts = filtered_fonts[scroll : scroll + list_height]
                for idx, font in enumerate(visible_fonts):
                    real_idx = scroll + idx
                    y = list_top + idx
                    is_cur = real_idx == cursor
                    is_sel = font.unique_key in self.selected_assets
                    mark = "[x]" if is_sel else "[ ]"
                    badge = _badge_for_font(font, self.installed_map)
                    if font.requires_eula and not badge:
                        badge = "[EULA]"
                    name_col = font.name[:name_w]
                    cat_col = font.category[:cat_w]
                    line = f" {mark} {name_col:<{name_w}} {cat_col:<{cat_w}} {font.size_human:>8}  {badge}"
                    if is_cur:
                        _safe_addstr(stdscr, y, 1, line.ljust(max(0, max_x - 3)), curses.color_pair(2) | curses.A_BOLD)
                        detail_text = font.description or f"{font.source.display_name} ({font.archive_type.value})"
                    elif is_sel:
                        _safe_addstr(stdscr, y, 1, line, curses.color_pair(3) | curses.A_BOLD)
                    elif badge.startswith("[user") or badge.startswith("[global"):
                        _safe_addstr(stdscr, y, 1, line, curses.color_pair(3))
                    else:
                        _safe_addstr(stdscr, y, 1, line)

            # Detail & footer bar
            _safe_addstr(stdscr, max_y - 3, 0, "-" * max(0, max_x - 1), curses.A_DIM)
            footer_info = self.status_msg or detail_text
            _safe_addstr(stdscr, max_y - 2, 1, footer_info, curses.A_DIM)
            if is_installed_tab:
                help_text = " [Tab/Left/Right] Source  [Space] Select  [Enter] Update/Uninstall  [Ctrl+R] Reload  [Esc] Quit"
            else:
                help_text = " [Tab/Left/Right] Source  [Space] Toggle  [Type] Search  [Enter] Install  [Ctrl+R] Refresh  [Esc] Quit"
            _safe_addstr(stdscr, max_y - 1, 0, help_text, curses.color_pair(1))

            stdscr.refresh()
            ch = stdscr.getch()
            self.status_msg = ""

            if ch == curses.KEY_RESIZE:
                continue
            if ch == 9 or ch == curses.KEY_RIGHT:  # Tab or Right
                self.tab_idx = (self.tab_idx + 1) % len(TABS)
            elif ch in (curses.KEY_BTAB, curses.KEY_LEFT):  # Shift-Tab or Left
                self.tab_idx = (self.tab_idx - 1) % len(TABS)
            elif not query and ord("1") <= ch <= ord(str(len(TABS))):
                self.tab_idx = ch - ord("1")
            elif ch in (curses.KEY_UP, 16):  # Up / Ctrl+P
                self.cursors[tab] = max(0, cursor - 1)
            elif ch in (curses.KEY_DOWN, 14):  # Down / Ctrl+N
                self.cursors[tab] = min(max(0, filtered_count - 1), cursor + 1)
            elif ch == curses.KEY_PPAGE:
                self.cursors[tab] = max(0, cursor - list_height)
            elif ch == curses.KEY_NPAGE:
                self.cursors[tab] = min(max(0, filtered_count - 1), cursor + list_height)
            elif ch == curses.KEY_HOME:
                self.cursors[tab] = 0
            elif ch == curses.KEY_END:
                self.cursors[tab] = max(0, filtered_count - 1)
            elif ch == 18:  # Ctrl+R refresh
                if is_installed_tab:
                    self._refresh_installed()
                    self.status_msg = "Rescanned installed fonts."
                elif source is not None:
                    self._ensure_catalog(stdscr, source, refresh=True)
                    self.status_msg = f"Refreshed {source.display_name} catalog."
            elif ch == 24:  # Ctrl+X clear selection
                if is_installed_tab:
                    self.selected_installed.clear()
                else:
                    self.selected_assets.clear()
                self.status_msg = "Selection cleared."
            elif ch == 1:  # Ctrl+A select visible (capped safely at 50)
                if is_installed_tab:
                    for item in filtered_installed:
                        self.selected_installed[str(item.path)] = item
                elif filtered_count <= 50:
                    for font in filtered_fonts:
                        self.selected_assets[font.unique_key] = font
                else:
                    self.status_msg = "Filter to 50 or fewer fonts to use Ctrl+A."
            elif ch == ord(" "):
                if is_installed_tab and filtered_installed:
                    item = filtered_installed[cursor]
                    key = str(item.path)
                    if key in self.selected_installed:
                        del self.selected_installed[key]
                    else:
                        self.selected_installed[key] = item
                elif not is_installed_tab and filtered_fonts:
                    font = filtered_fonts[cursor]
                    if font.unique_key in self.selected_assets:
                        del self.selected_assets[font.unique_key]
                    else:
                        self.selected_assets[font.unique_key] = font
            elif ch in (10, 13, curses.KEY_ENTER):
                if is_installed_tab:
                    targets = list(self.selected_installed.values())
                    if not targets and filtered_installed:
                        targets = [filtered_installed[cursor]]
                    if not targets:
                        continue
                    action = self._installed_action_screen(stdscr, targets)
                    if action is not None:
                        return TUIAction(kind=action, fonts=[], installed_targets=targets)
                else:
                    chosen = list(self.selected_assets.values())
                    if not chosen and filtered_fonts:
                        chosen = [filtered_fonts[cursor]]
                    if not chosen:
                        continue
                    eula_fonts = [f for f in chosen if f.requires_eula]
                    if eula_fonts and not self._confirm_eula_screen(stdscr, eula_fonts):
                        continue
                    scope = self._select_scope_screen(stdscr, chosen)
                    if scope is not None:
                        return TUIAction(kind="install", fonts=chosen, installed_targets=[], scope=scope)
            elif ch == 27:  # Esc
                if query:
                    self.queries[tab] = ""
                    self.cursors[tab] = 0
                    self.scrolls[tab] = 0
                else:
                    return TUIAction(kind="cancel", fonts=[], installed_targets=[])
            elif ch in (curses.KEY_BACKSPACE, 127, 8):
                if query:
                    self.queries[tab] = query[:-1]
                    self.cursors[tab] = 0
                    self.scrolls[tab] = 0
            elif 33 <= ch <= 126:
                self.queries[tab] = query + chr(ch)
                self.cursors[tab] = 0
                self.scrolls[tab] = 0

    def run(self) -> TUIAction:
        """Launch the curses interface and return the user's chosen action."""
        os.environ.setdefault("ESCDELAY", "25")
        try:
            return curses.wrapper(self._run_loop)
        except KeyboardInterrupt:
            return TUIAction(kind="cancel", fonts=[], installed_targets=[])
