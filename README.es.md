# 🔤 FontDeck

**Instalador interactivo de fuentes tipográficas (TUI y CLI) para Linux, BSD/Unix y macOS.**

[![CI](https://github.com/launierglez/fontdeck/actions/workflows/ci.yml/badge.svg)](https://github.com/launierglez/fontdeck/actions/workflows/ci.yml)
[![Python 3.8+](https://img.shields.io/badge/python-3.8%2B-blue.svg)](https://www.python.org/)
[![Cero Dependencias](https://img.shields.io/badge/dependencias-cero-brightgreen.svg)](#requisitos)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-yellow.svg)](LICENSE)

[🇺🇸 English](README.md) | 🌐 **Español**

---

**FontDeck** permite explorar, buscar, instalar, actualizar y desinstalar fuentes desde **Nerd Fonts**, **Google Fonts**, **Microsoft Fonts** (Open-Source, compatibles con Office y Core Fonts clásicas) y **Popular Dev & UI Fonts**, todo desde una interfaz de terminal rápida (`curses`) o desde línea de comandos (CLI) con **cero dependencias externas de Python**.

## ✨ Características

* 📚 **4 Catálogos Integrados (+2,000 familias):**
  * **Nerd Fonts:** Catálogo siempre actualizado desde GitHub Releases (`ryanoasis/nerd-fonts`), priorizando `.tar.xz` cuando `lzma` está disponible.
  * **Google Fonts:** Catálogo oficial completo (~1,900+ familias ordenadas por popularidad) **sin necesidad de API key**.
  * **Microsoft Fonts:**
    * *Microsoft Open-Source:* Cascadia Code y Selawik (métricamente compatible con Segoe UI).
    * *Compatibles con Office (Libres / OFL):* Liberation Fonts, Carlito (Calibri), Caladea (Cambria), Arimo (Arial), Tinos (Times New Roman) y Cousine (Courier New).
    * *Microsoft Core Fonts clásicas (EULA + `cabextract`):* Arial, Times New Roman, Verdana, Georgia, Courier New, Trebuchet MS, Comic Sans MS, Impact, Andale Mono y Webdings (individuales o paquete completo).
  * **Popular Dev & UI Fonts:** Lanzamientos oficiales de GitHub resueltos bajo demanda (JetBrains Mono, Fira Code, Inter, GitHub Monaspace, Vercel Geist, IBM Plex, Hack, Maple Mono, Victor Mono, Source Code/Sans/Serif, Ubuntu Sans/Mono, Iosevka, Commit Mono, Recursive y Noto Color Emoji).
* 🖥️ **TUI Interactiva con Pestañas (`curses`):**
  * Cambia al instante entre proveedores y la pestaña **Installed** (fuentes instaladas).
  * Selección múltiple entre pestañas preservada al volver atrás.
  * Búsqueda en vivo insensible a mayúsculas y espacios (`opensans` encuentra `Open Sans`).
  * Indicadores `[user]` / `[global]` para fuentes instaladas y pantalla de confirmación EULA cuando corresponde.
* ⚙️ **Modo CLI No Interactivo:** `--list`, `--install`, `--installed`, `--uninstall`, `--update`, `--filter`, `--scope`, `--refresh`, `--yes`.
* 🌍 **Compatible con Linux, BSD/Unix y macOS (Cero Dependencias):**
  * Funciona en **todas las distros Linux** (Debian/Ubuntu, Arch, Fedora, openSUSE, Alpine, Void, Gentoo, etc.), **BSD/Unix** (FreeBSD, OpenBSD, NetBSD) y **macOS**.
  * Detecta automáticamente `sudo` o `doas` para instalaciones globales y actualiza `fc-cache` en sistemas Fontconfig (automático en macOS).
* ⚡ **Caché Inteligente y Seguridad:**
  * Caché JSON local (`~/.cache/fontdeck/`) con TTL y respaldo offline ante límites de API.
  * Soporte automático para `GITHUB_TOKEN` / `GH_TOKEN`.
  * Extracción segura: protege contra path traversal, descarta basura `__MACOSX` / `._*`, aplica límite máximo de extracción y usa descargas atómicas con reintentos.

## 📋 Requisitos

* **Sistema Operativo:** Linux, BSD/Unix o macOS
* **Python:** Python 3.8+ (solo librería estándar, sin paquetes externos)
* **Opcionales:**
  * `fontconfig` (`fc-cache`) en Linux/BSD para refrescar la caché tipográfica automáticamente
  * `sudo` o `doas` si instalas en modo **Global (Todos los usuarios)**
  * `cabextract` **únicamente** si deseas instalar las Microsoft Core Fonts clásicas (`Arial`, `Times New Roman`, etc.)

## ⚡ Inicio Rápido

### 1. Ejecutar al instante (One-Liner — sin clonar el repositorio)

Funciona en **Bash, Zsh, Fish, Dash, Ash (Alpine), macOS `sh` y BSD `sh`**:

```sh
curl -fsSL https://raw.githubusercontent.com/launierglez/fontdeck/main/install.sh | sh
```

### 2. Instalar permanentemente en `~/.local/bin/fontdeck`

```sh
curl -fsSL https://raw.githubusercontent.com/launierglez/fontdeck/main/install.sh | sh -s -- --install-bin
```

### 3. Instalar con `pipx` o `uv`

```sh
pipx install git+https://github.com/launierglez/fontdeck.git
# o ejecutar sin instalar:
uvx --from git+https://github.com/launierglez/fontdeck.git fontdeck
```

### 4. Ejecutar desde un clon local

```sh
git clone https://github.com/launierglez/fontdeck.git
cd fontdeck
./fontdeck
```

## ⌨️ Controles de la TUI

| Tecla | Acción |
| --- | --- |
| `Tab` / `Shift+Tab` o `←` / `→` | Cambiar entre **Nerd Fonts**, **Google Fonts**, **Microsoft**, **Popular Dev** e **Installed** |
| `1` – `5` *(con filtro vacío)* | Saltar directamente a una pestaña |
| `↑` / `↓` o `Ctrl+P` / `Ctrl+N` | Mover cursor arriba / abajo |
| `PgUp` / `PgDn` / `Home` / `End` | Desplazamiento rápido |
| `Space` | Marcar / desmarcar (`[x]`) la fuente seleccionada |
| `Escribir texto` | Filtrar en vivo por nombre, categoría o descripción |
| `Ctrl+A` / `Ctrl+X` | Seleccionar visibles (máx. 50) / Limpiar selección |
| `Ctrl+R` | Recargar catálogo actual ignorando caché |
| `Enter` | Elegir ámbito de instalación (o Actualizar/Desinstalar en **Installed**) |
| `Esc` | Limpiar búsqueda, volver atrás o salir |

## 🛠️ Ejemplos de Uso en CLI

```sh
# Abrir la TUI interactiva (opcionalmente en una pestaña concreta)
fontdeck
fontdeck --source google

# Listar y filtrar catálogos
fontdeck --list --source nerd --filter mono
fontdeck --list --source google --filter sans
fontdeck --list --source microsoft
fontdeck --list --source popular

# Instalar fuentes sin interacción (usuario o global)
fontdeck --install JetBrainsMono FiraCode --source nerd --scope user
fontdeck --install "Open Sans" Inter --source google --scope user
fontdeck --install "Cascadia Code" Carlito --source microsoft --scope global
fontdeck --install "MS Core Fonts Bundle (All 10)" --source microsoft --yes

# Gestionar fuentes instaladas
fontdeck --installed
fontdeck --update
fontdeck --uninstall JetBrainsMono --scope user

# Limpiar la caché local de catálogos
fontdeck --clear-cache
```

> 💡 **Consejo:** Si alcanzas el límite anónimo de la API de GitHub (60 peticiones/hora), exporta `GITHUB_TOKEN` o `GH_TOKEN` en tu shell; FontDeck lo usará automáticamente.

## 📁 Rutas de Instalación

| Plataforma | Ámbito Usuario | Ámbito Global |
| --- | --- | --- |
| **Linux / BSD (Fontconfig)** | `~/.local/share/fonts/<Proveedor>/<Fuente>/` *(o `$XDG_DATA_HOME/fonts/...`)* | `/usr/local/share/fonts/<Proveedor>/<Fuente>/` (`sudo` / `doas`, `0644`) |
| **macOS** | `~/Library/Fonts/<Proveedor>/<Fuente>/` | `/Library/Fonts/<Proveedor>/<Fuente>/` (`sudo`, `0644`) |

Cada proveedor se organiza en su subdirectorio: `NerdFonts`, `GoogleFonts`, `MicrosoftFonts` y `PopularFonts`.

## 🧪 Ejecutar Pruebas

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## 🙏 Créditos y Fuentes Oficiales

* [Nerd Fonts](https://github.com/ryanoasis/nerd-fonts) (`ryanoasis/nerd-fonts`)
* [Google Fonts](https://fonts.google.com/)
* [Microsoft Cascadia Code](https://github.com/microsoft/cascadia-code), [Selawik](https://github.com/microsoft/Selawik), [Liberation Fonts](https://github.com/liberationfonts/liberation-fonts) y Microsoft Core Fonts (`corefonts.sourceforge.net`)
* Autores open-source de JetBrains Mono, Fira Code, Inter, GitHub Monaspace, Vercel Geist, IBM Plex, Hack, Maple Mono, Victor Mono, Adobe Source Fonts, Ubuntu Fonts, Iosevka, Commit Mono, Recursive y Noto Color Emoji.

## 📄 Licencia

Distribuido bajo la [Licencia MIT](LICENSE). Cada fuente tipográfica conserva su propia licencia oficial (open-source o EULA).
