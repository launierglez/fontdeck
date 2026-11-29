"""Allow running FontDeck via `python3 -m fontdeck`."""

from __future__ import annotations

from fontdeck.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
