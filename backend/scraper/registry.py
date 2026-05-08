from __future__ import annotations

from urllib.parse import urlparse

from scraper.adapters.generic_adapter import generic_adapter
from scraper.adapters.mingxx_adapter import mingxx_adapter
from scraper.adapters.xbookcn_adapter import xbookcn_adapter
from scraper.contracts import ScraperAdapter

KNOWN_ADAPTERS: dict[str, ScraperAdapter] = {
    mingxx_adapter.name: mingxx_adapter,
    xbookcn_adapter.name: xbookcn_adapter,
    generic_adapter.name: generic_adapter,
}


def get_adapter_by_name(name: str) -> ScraperAdapter | None:
    key = (name or "").strip().lower()
    if not key:
        return None
    if key == "auto":
        return None
    return KNOWN_ADAPTERS.get(key)


def pick_adapter_for_url(target_url: str) -> ScraperAdapter:
    raw = target_url if "://" in target_url else f"https://{target_url}"
    parsed = urlparse(raw.strip())
    host = parsed.netloc.lower()
    path = (parsed.path or "/").lower()

    if host.endswith("xbookcn.net"):
        return xbookcn_adapter
    if "mingxx.cc" in host and path.startswith("/go"):
        return mingxx_adapter
    return generic_adapter
