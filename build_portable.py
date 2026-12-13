"""Build a self-contained Python application without external build tools."""
from pathlib import Path
from zipfile import ZipFile

root = Path(__file__).resolve().parent
output = root / "dist" / "fontdeck.pyz"
output.parent.mkdir(exist_ok=True)
with ZipFile(output, "w") as app:
    for path in sorted((root / "src" / "fontdeck").rglob("*.py")):
        app.write(path, path.relative_to(root / "src").as_posix())
    app.write(root / "LICENSE", "LICENSE")
    app.writestr("__main__.py", "from fontdeck.cli import main\nraise SystemExit(main())\n")
print(output)
