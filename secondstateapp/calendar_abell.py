"""Abell bidding links verified against its December 11, 2026 catalog."""

import json
import re
from datetime import date
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


_CATALOG_PATH = "/catalog/1hiw9q4v0t"
_SALE_DAY = date(2026, 12, 11)
_SALE_ZONE = ZoneInfo("America/Los_Angeles")
_MANIFEST = Path(__file__).with_name("data") / "abell_holiday_20261211.json"


@cache
def _lot_links():
    rows = json.loads(_MANIFEST.read_text(encoding="utf-8"))
    return {row["source_lot_id"]: row for row in rows}


def _invaluable_path(url):
    try:
        parsed = urlsplit(url)
    except ValueError:
        return ""
    if parsed.scheme == "https" and parsed.netloc in {"invaluable.com", "www.invaluable.com"}:
        return parsed.path.rstrip("/").casefold()
    return ""


def abell_lot_url(lot):
    """Find the exact public Abell lot independently of the imported start time."""
    if lot.source != "Invaluable" or lot.auction_house != "Abell Auction" or not lot.event_at:
        return ""
    if lot.event_at.astimezone(_SALE_ZONE).date() != _SALE_DAY:
        return ""
    entry = _lot_links().get(lot.source_lot_id)
    if not entry or lot.lot_number != entry["lot_number"]:
        return ""
    if lot.sale_url and _invaluable_path(lot.sale_url) != _CATALOG_PATH:
        return ""
    official_url = entry["lot_url"]
    # Abell's own bidding site and Invaluable publish the same lot token.
    token = official_url.rsplit("_", 1)[1]
    expected_path = rf"/auction-lot/[^/]+-{lot.lot_number}-c-{token}"
    return official_url if re.fullmatch(expected_path, _invaluable_path(lot.lot_url)) else ""
