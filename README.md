# FontDeck

[![CI](https://github.com/launierglez/fontdeck/actions/workflows/ci.yml/badge.svg)](https://github.com/launierglez/fontdeck/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

**English** · [Español](README.es.md)

Browse, install, update and remove font families from **Nerd Fonts**, **Google Fonts**, **Microsoft** and a curated developer catalog. Use the interactive terminal menu or script the same operations with the CLI.

## Quick start

[Download fontdeck.pyz for v1.1.0](https://github.com/launierglez/fontdeck/releases/download/v1.1.0/fontdeck.pyz). You need Python 3.8 or newer and internet access for font downloads. The single file contains the application. The CLI uses only the Python standard library.

From your download folder on Linux, macOS or BSD, run

```sh
python3 fontdeck.pyz --list --source popular --filter mono
python3 fontdeck.pyz --install Inter --source popular
python3 fontdeck.pyz --installed
```

On Windows, open PowerShell and run

```powershell
py fontdeck.pyz --list --source popular --filter mono
py fontdeck.pyz --install Inter --source popular
py fontdeck.pyz --installed
```

Run the file without arguments to open the menu. The interactive interface requires `curses`. On Windows, install the optional package with `py -m pip install windows-curses`.

## What's new in v1.1.0

Updates now back up legacy installations, check file ownership and skip matching known versions. This release also adds parallel downloads, faster menu filtering, portable folders and experimental Windows support.

## Platform support

| Platform | Installation and requirements |
| --- | --- |
| Linux and BSD | User or system fonts. Uses `fc-cache` when available. |
| macOS | User or system Library font directories. |
| Windows 10/11 (experimental) | Current user only. Sign out and back in to apply registry changes. |
| Other Python environments | Use `--font-dir` to download files without OS registration. |

Global installations require root privileges, `sudo` or `doas`. Classic Microsoft Core Fonts require `cabextract` and license acceptance. If you hit GitHub rate limits, set `GITHUB_TOKEN` or `GH_TOKEN`.

## Portable folder

Use the same folder for each operation. Import the files into your application or use the host font installer. FontDeck cannot remove copies you import elsewhere.

```sh
python3 fontdeck.pyz --font-dir ./collection --install Inter --source popular
python3 fontdeck.pyz --font-dir ./collection --installed
python3 fontdeck.pyz --font-dir ./collection --uninstall Inter
```

## Install the fontdeck command

For the examples below, install the command with `pipx` or replace `fontdeck` with `python3 fontdeck.pyz` or `py fontdeck.pyz`.

```sh
pipx install https://github.com/launierglez/fontdeck/releases/download/v1.1.0/fontdeck-1.1.0-py3-none-any.whl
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
| `Ctrl+A` / `Ctrl+X` | Select all matches (catalog limit of 50) / Clear selection |
| `Ctrl+R` | Force-refresh current catalog (bypass cache) |
| `Enter` | Install (choose scope where available) or update/remove on **Installed** |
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

## Updates and file ownership

* `--update` skips matching known versions. Use `--install` to reinstall a family. Missing requested fonts and declined CLI license prompts return a nonzero exit code.
* FontDeck stages the new family before replacing the old one. It checks `.fontdeck.json` before removal or replacement. New installations record filenames and unexpected files block the operation.
* v1.0 metadata has no file inventory. On the first replacement or removal, FontDeck keeps the original directory in a hidden sibling folder named `.backup-<id>` and prints its location. Recover any manually added files before deleting the backup.
* Downloads are limited to 512 MiB each and extracted fonts to 512 MiB per family. FontDeck checks GitHub SHA-256 digests when supplied and downloads up to three files per family concurrently.

## 📁 Installation Paths

| Platform | User Scope | Global Scope |
| --- | --- | --- |
| **Linux / BSD (Fontconfig)** | `~/.local/share/fonts/<Provider>/<Font>/` *(or `$XDG_DATA_HOME/fonts/...`)* | `/usr/local/share/fonts/<Provider>/<Font>/` (`sudo` / `doas`, `0644`) |
| **Windows (experimental)** | `%LOCALAPPDATA%\Microsoft\Windows\Fonts\FontDeck\<Provider>\<Font>` | Unsupported |
| **macOS** | `~/Library/Fonts/<Provider>/<Font>/` | `/Library/Fonts/<Provider>/<Font>/` (`sudo`, `0644`) |

Providers map to clean subdirectories: `NerdFonts`, `GoogleFonts`, `MicrosoftFonts`, and `PopularFonts`.

## 🧪 Running Tests

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 build_portable.py
python3 dist/fontdeck.pyz --version
```

## 🙏 Credits & Upstream Sources

* [Nerd Fonts](https://github.com/ryanoasis/nerd-fonts) (`ryanoasis/nerd-fonts`)
* [Google Fonts](https://fonts.google.com/)
* [Microsoft Cascadia Code](https://github.com/microsoft/cascadia-code), [Selawik](https://github.com/microsoft/Selawik), [Liberation Fonts](https://github.com/liberationfonts/liberation-fonts), and Microsoft Core Fonts (`corefonts.sourceforge.net`)
* Upstream open-source authors of JetBrains Mono, Fira Code, Inter, GitHub Monaspace, Vercel Geist, IBM Plex, Hack, Maple Mono, Victor Mono, Adobe Source Fonts, Ubuntu Fonts, Iosevka, Commit Mono, Recursive, and Noto Color Emoji.

## 📄 License

Released under the [MIT License](LICENSE). Individual fonts remain subject to their respective upstream open-source or EULA licenses.
