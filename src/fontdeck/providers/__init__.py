"""Provider registry for FontDeck."""

from __future__ import annotations

from fontdeck.cache import CatalogCache
from fontdeck.models import FontAsset, FontSource
from fontdeck.providers.base import BaseProvider
from fontdeck.providers.google_fonts import GoogleFontsProvider
from fontdeck.providers.microsoft import MicrosoftFontsProvider
from fontdeck.providers.nerdfonts import NerdFontsProvider
from fontdeck.providers.popular import PopularFontsProvider


def get_provider(source: FontSource, cache: CatalogCache | None = None) -> BaseProvider:
    """Instantiate the provider for a given FontSource."""
    shared_cache = cache or CatalogCache()
    mapping: dict[FontSource, type[BaseProvider]] = {
        FontSource.NERD: NerdFontsProvider,
        FontSource.GOOGLE: GoogleFontsProvider,
        FontSource.MICROSOFT: MicrosoftFontsProvider,
        FontSource.POPULAR: PopularFontsProvider,
    }
    return mapping[source](shared_cache)


def get_all_providers(cache: CatalogCache | None = None) -> dict[FontSource, BaseProvider]:
    """Return a dict mapping each FontSource to its provider instance."""
    shared_cache = cache or CatalogCache()
    return {source: get_provider(source, shared_cache) for source in FontSource}


def resolve_font_asset(
    font: FontAsset,
    cache: CatalogCache | None = None,
    *,
    force_refresh: bool = False,
) -> FontAsset:
    """Resolve lazy download metadata for a FontAsset using its provider."""
    provider = get_provider(font.source, cache)
    return provider.resolve_asset(font, force_refresh=force_refresh)
