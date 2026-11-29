# 🔤 FontDeck

**Interactive Terminal UI (TUI) & CLI Font Installer for Linux, BSD/Unix, and macOS.**

[![CI](https://github.com/launierglez/fontdeck/actions/workflows/ci.yml/badge.svg)](https://github.com/launierglez/fontdeck/actions/workflows/ci.yml)
[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen.svg)](#requirements)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

🌐 **English** | [🇪🇸 Español](README.es.md)

---

**FontDeck** lets you browse, search, install, update, and uninstall fonts from **Nerd Fonts**, **Google Fonts**, **Microsoft Fonts** (Open-Source, Office metric-compatible, and Classic Core Fonts), and **Popular Developer & UI Fonts** — all from a fast, zero-dependency Python `curses` TUI or scriptable CLI.

## ✨ Features

* 📚 **4 Built-in Font Catalogs (2,000+ Families):**
  * **Nerd Fonts:** Always up-to-date catalog from `ryanoasis/nerd-fonts` GitHub Releases (prefers `.tar.xz` when `lzma` is available).
  * **Google Fonts:** Full official catalog (~1,900+ families, ranked by popularity) with **no API key required**.
  * **Microsoft Fonts:**
    * *Microsoft Open-Source:* Cascadia Code & Selawik (Segoe UI metric-compatible).
    * *Office Metric-Compatible (Free / OFL):* Liberation Fonts, Carlito (Calibri), Caladea (Cambria), Arimo (Arial), Tinos (Times New Roman), Cousine (Courier New).
    * *Classic MS Core Fonts (EULA + `cabextract`):* Arial, Times New Roman, Verdana, Georgia, Courier New, Trebuchet MS, Comic Sans MS, Impact, Andale Mono, Webdings (individual or full bundle).
  * **Popular Dev & UI Fonts:** Curated upstream GitHub Releases resolved lazily (JetBrains Mono, Fira Code, Inter, GitHub Monaspace, Vercel Geist, IBM Plex, Hack, Maple Mono, Victor Mono, Source Code/Sans/Serif, Ubuntu Sans/Mono, Iosevka, Commit Mono, Recursive, Noto Color Emoji).
* 🖥️ **Multi-Tab Interactive TUI (`curses`):**
  * Switch seamlessly between providers and your **Installed** fonts tab.
  * Cross-tab multi-selection preserved when navigating back.
  * Instant live search (case- and space-insensitive: `opensans` matches `Open Sans`).
  * Shows `[user]` / `[global]` installed badges and EULA confirmation prompts.
* ⚙️ **Scriptable Non-Interactive CLI:** `--list`, `--install`, `--installed`, `--uninstall`, `--update`, `--filter`, `--scope`, `--refresh`, `--yes`.
* 🌍 **Universal POSIX Support (Zero External Dependencies):**
  * Works on **all Linux distributions** (Debian/Ubuntu, Arch, Fedora, openSUSE, Alpine, Void, Gentoo, etc.), **BSD/Unix** (FreeBSD, OpenBSD, NetBSD), and **macOS**.
  * Auto-detects `sudo` or `doas` for global installs and runs `fc-cache` on Fontconfig systems (automatic on macOS).
* ⚡ **Smart Caching & Safety:**
  * Local JSON catalog cache (`~/.cache/fontdeck/`) with TTL and offline/rate-limit fallback.
  * Automatic `GITHUB_TOKEN` / `GH_TOKEN` support to avoid GitHub API rate limits.
  * Safe extraction: blocks path traversal, strips `__MACOSX` / `._*` junk files, enforces extraction size limits, and uses atomic downloads with retries.

## 📋 Requirements

* **OS:** Linux, BSD/Unix, or macOS
* **Python:** Python 3.8+ (standard library only — zero `pip` dependencies)
* **Optional:**
  * `fontconfig` (`fc-cache`) on Linux/BSD for automatic font cache refresh
  * `sudo` or `doas` for **Global (All Users)** installs
  * `cabextract` **only** if installing classic Microsoft Core Fonts (`Arial`, `Times New Roman`, etc.)

## ⚡ Quick Start

### 1. Run Immediately (One-Liner — No Clone Needed)

Works in **Bash, Zsh, Fish, Dash, Ash (Alpine), macOS `sh`, and BSD `sh`**:

```sh
curl -fsSL https://raw.githubusercontent.com/launierglez/fontdeck/main/install.sh | sh
```

### 2. Install Permanently to `~/.local/bin/fontdeck`

```sh
curl -fsSL https://raw.githubusercontent.com/launierglez/fontdeck/main/install.sh | sh -s -- --install-bin
```

### 3. Install via `pipx` or `uv`

```sh
pipx install git+https://github.com/launierglez/fontdeck.git
# or run without installing:
uvx --from git+https://github.com/launierglez/fontdeck.git fontdeck
```

### 4. Run from a Local Clone

```sh
git clone https://github.com/launierglez/fontdeck.git
cd fontdeck
./fontdeck
```

## ⌨️ Interactive TUI Controls

| Key | Action |
| --- | --- |
| `Tab` / `Shift+Tab` or `←` / `→` | Switch between **Nerd Fonts**, **Google Fonts**, **Microsoft**, **Popular Dev**, and **Installed** |
| `1` – `5` *(when search is empty)* | Jump directly to a tab |
| `↑` / `↓` or `Ctrl+P` / `Ctrl+N` | Move cursor up / down |
| `PgUp` / `PgDn` / `Home` / `End` | Fast list navigation |
| `Space` | Toggle selection (`[x]`) on highlighted font |
| `Type any characters` | Live filter by name, category, or description |
| `Ctrl+A` / `Ctrl+X` | Select visible (up to 50) / Clear all selections |
| `Ctrl+R` | Force-refresh current catalog (bypass cache) |
| `Enter` | Proceed to scope selection (or Update/Uninstall on the **Installed** tab) |
| `Esc` | Clear search filter, go back, or quit |

## 🛠️ CLI Usage Examples

```sh
# Launch interactive TUI (optionally starting on a specific tab)
fontdeck
fontdeck --source google

# Browse and filter catalogs
fontdeck --list --source nerd --filter mono
fontdeck --list --source google --filter sans
fontdeck --list --source microsoft
fontdeck --list --source popular

# Install fonts non-interactively (user or global scope)
fontdeck --install JetBrainsMono FiraCode --source nerd --scope user
fontdeck --install "Open Sans" Inter --source google --scope user
fontdeck --install "Cascadia Code" Carlito --source microsoft --scope global
fontdeck --install "MS Core Fonts Bundle (All 10)" --source microsoft --yes

# Manage installed fonts
fontdeck --installed
fontdeck --update
fontdeck --uninstall JetBrainsMono --scope user

# Clear local catalog cache
fontdeck --clear-cache
```

> 💡 **Tip:** If you hit GitHub's unauthenticated rate limit (60 req/hr), export `GITHUB_TOKEN` or `GH_TOKEN` in your shell — FontDeck picks it up automatically.

## 📁 Installation Paths

| Platform | User Scope | Global Scope |
| --- | --- | --- |
| **Linux / BSD (Fontconfig)** | `~/.local/share/fonts/<Provider>/<Font>/` *(or `$XDG_DATA_HOME/fonts/...`)* | `/usr/local/share/fonts/<Provider>/<Font>/` (`sudo` / `doas`, `0644`) |
| **macOS** | `~/Library/Fonts/<Provider>/<Font>/` | `/Library/Fonts/<Provider>/<Font>/` (`sudo`, `0644`) |

Providers map to clean subdirectories: `NerdFonts`, `GoogleFonts`, `MicrosoftFonts`, and `PopularFonts`.

## 🧪 Running Tests

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## 🙏 Credits & Upstream Sources

* [Nerd Fonts](https://github.com/ryanoasis/nerd-fonts) (`ryanoasis/nerd-fonts`)
* [Google Fonts](https://fonts.google.com/)
* [Microsoft Cascadia Code](https://github.com/microsoft/cascadia-code), [Selawik](https://github.com/microsoft/Selawik), [Liberation Fonts](https://github.com/liberationfonts/liberation-fonts), and Microsoft Core Fonts (`corefonts.sourceforge.net`)
* Upstream open-source authors of JetBrains Mono, Fira Code, Inter, GitHub Monaspace, Vercel Geist, IBM Plex, Hack, Maple Mono, Victor Mono, Adobe Source Fonts, Ubuntu Fonts, Iosevka, Commit Mono, Recursive, and Noto Color Emoji.

## 📄 License

Released under the [MIT License](LICENSE). Individual fonts remain subject to their respective upstream open-source or EULA licenses.
