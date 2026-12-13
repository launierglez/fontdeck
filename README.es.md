# FontDeck

[![CI](https://github.com/launierglez/fontdeck/actions/workflows/ci.yml/badge.svg)](https://github.com/launierglez/fontdeck/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

[English](README.md) · **Español**

Busca, instala, actualiza y elimina familias de **Nerd Fonts**, **Google Fonts**, **Microsoft** y una selección de fuentes para desarrollo. Usa el menú interactivo o los comandos CLI.

## Inicio rápido

[Descarga fontdeck.pyz para la versión 1.1.0](https://github.com/launierglez/fontdeck/releases/download/v1.1.0/fontdeck.pyz). Necesitas Python 3.8 o posterior y conexión a Internet para descargar fuentes. El archivo incluye la aplicación. La CLI usa solo la biblioteca estándar.

Desde la carpeta de descarga en Linux, macOS o BSD, ejecuta

```sh
python3 fontdeck.pyz --list --source popular --filter mono
python3 fontdeck.pyz --install Inter --source popular
python3 fontdeck.pyz --installed
```

En Windows, usa PowerShell

```powershell
py fontdeck.pyz --list --source popular --filter mono
py fontdeck.pyz --install Inter --source popular
py fontdeck.pyz --installed
```

Para abrir el menú, ejecuta el archivo sin argumentos. La interfaz requiere `curses`. En Windows, instala el complemento con `py -m pip install windows-curses`.

## Novedades de la versión 1.1.0

La actualización conserva una copia de las instalaciones antiguas, comprueba los archivos administrados y omite versiones conocidas que ya están instaladas. Esta versión también incorpora descargas en paralelo, búsquedas más rápidas, carpetas portátiles y compatibilidad experimental con Windows.

## Compatibilidad

| Sistema | Instalación y requisitos |
| --- | --- |
| Linux y BSD | Usuario o sistema. Se usa `fc-cache` si está disponible. |
| macOS | Usuario o sistema en las carpetas de fuentes de la biblioteca. |
| Windows 10/11 (experimental) | Solo usuario actual. Cierra la sesión y vuelve a iniciarla para aplicar los cambios de registro. |
| Otros entornos con Python | Usa `--font-dir` para obtener los archivos sin registrarlos en el sistema. |

Las instalaciones globales requieren permisos de administrador mediante `sudo`, `doas` o una sesión de administrador. Las fuentes clásicas de Microsoft requieren `cabextract` y la aceptación de su licencia. Si alcanzas el límite de GitHub, configura `GITHUB_TOKEN` o `GH_TOKEN`.

## Carpeta portátil

Usa la misma carpeta en cada operación. Importa los archivos en tu aplicación o instala las fuentes con las herramientas del sistema. FontDeck no elimina las copias importadas en otros lugares.

```sh
python3 fontdeck.pyz --font-dir ./collection --install Inter --source popular
python3 fontdeck.pyz --font-dir ./collection --installed
python3 fontdeck.pyz --font-dir ./collection --uninstall Inter
```

## Instalar el comando fontdeck

Para los ejemplos siguientes, instala el comando con `pipx` o sustituye `fontdeck` por `python3 fontdeck.pyz` o `py fontdeck.pyz`.

```sh
pipx install https://github.com/launierglez/fontdeck/releases/download/v1.1.0/fontdeck-1.1.0-py3-none-any.whl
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
| `Ctrl+A` / `Ctrl+X` | Seleccionar coincidencias (máx. 50 en catálogos) / Limpiar selección |
| `Ctrl+R` | Recargar catálogo actual ignorando caché |
| `Enter` | Instalar (elegir ámbito si está disponible) o actualizar/desinstalar en **Installed** |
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

## Actualizaciones y archivos administrados

* `--update` omite las versiones conocidas que coinciden. Para reinstalar una familia, usa `--install`. Si falta una fuente solicitada o se rechaza la licencia en la CLI, el comando devuelve un código distinto de cero.
* FontDeck prepara la nueva familia antes de reemplazar la anterior y comprueba `.fontdeck.json` antes de eliminarla o reemplazarla. Las instalaciones nuevas registran los nombres de archivo y bloquean la operación si encuentran archivos adicionales.
* La versión 1.0 no registraba los archivos. Al reemplazar o eliminar una instalación antigua, FontDeck conserva el directorio original en una carpeta oculta `.backup-<id>` junto a la original e indica su ubicación. Recupera los archivos añadidos manualmente antes de borrar la copia.
* El límite es de 512 MiB por descarga y 512 MiB por familia extraída. FontDeck verifica las sumas SHA-256 que proporciona GitHub y descarga hasta tres archivos por familia en paralelo.

## 📁 Rutas de Instalación

| Plataforma | Ámbito Usuario | Ámbito Global |
| --- | --- | --- |
| **Linux / BSD (Fontconfig)** | `~/.local/share/fonts/<Proveedor>/<Fuente>/` *(o `$XDG_DATA_HOME/fonts/...`)* | `/usr/local/share/fonts/<Proveedor>/<Fuente>/` (`sudo` / `doas`, `0644`) |
| **Windows (experimental)** | `%LOCALAPPDATA%\Microsoft\Windows\Fonts\FontDeck\<Proveedor>\<Fuente>` | No disponible |
| **macOS** | `~/Library/Fonts/<Proveedor>/<Fuente>/` | `/Library/Fonts/<Proveedor>/<Fuente>/` (`sudo`, `0644`) |

Cada proveedor se organiza en su subdirectorio: `NerdFonts`, `GoogleFonts`, `MicrosoftFonts` y `PopularFonts`.

## 🧪 Ejecutar Pruebas

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
python3 build_portable.py
python3 dist/fontdeck.pyz --version
```

## 🙏 Créditos y Fuentes Oficiales

* [Nerd Fonts](https://github.com/ryanoasis/nerd-fonts) (`ryanoasis/nerd-fonts`)
* [Google Fonts](https://fonts.google.com/)
* [Microsoft Cascadia Code](https://github.com/microsoft/cascadia-code), [Selawik](https://github.com/microsoft/Selawik), [Liberation Fonts](https://github.com/liberationfonts/liberation-fonts) y Microsoft Core Fonts (`corefonts.sourceforge.net`)
* Autores open-source de JetBrains Mono, Fira Code, Inter, GitHub Monaspace, Vercel Geist, IBM Plex, Hack, Maple Mono, Victor Mono, Adobe Source Fonts, Ubuntu Fonts, Iosevka, Commit Mono, Recursive y Noto Color Emoji.

## 📄 Licencia

Distribuido bajo la [Licencia MIT](LICENSE). Cada fuente tipográfica conserva su propia licencia oficial (open-source o EULA).
