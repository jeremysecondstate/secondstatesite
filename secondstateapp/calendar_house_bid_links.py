"""Verified house bidding links for Invaluable lots on December 11, 2026."""

import json
import re
from datetime import date
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


_SALE_DAY = date(2026, 12, 11)
_CALENDAR_ZONE = ZoneInfo("America/Los_Angeles")
_DATA = Path(__file__).with_name("data")
_SALES = {
    "Abell Auction": ("abell_lot_url", "1hiw9q4v0t", "abell_holiday_20261211.json"),
    "Weschler's": ("weschlers_lot_url", "0i6jx7v1xm", "weschlers_capital_20261211.json"),
}


@cache
def _lot_links(manifest):
    rows = json.loads((_DATA / manifest).read_text(encoding="utf-8"))
    return {row["source_lot_id"]: row for row in rows}


def _invaluable_path(url):
    try:
        parsed = urlsplit(url)
    except ValueError:
        return ""
    if parsed.scheme == "https" and parsed.netloc in {"invaluable.com", "www.invaluable.com"}:
        return parsed.path.rstrip("/").casefold()
    return ""


def verified_house_bid_links(lot):
    """Find the exact public house lot independently of the imported start time."""
    sale = _SALES.get(lot.auction_house)
    if not sale or lot.source != "Invaluable" or not lot.event_at:
        return {}
    if lot.event_at.astimezone(_CALENDAR_ZONE).date() != _SALE_DAY:
        return {}
    field, catalog_id, manifest = sale
    if lot.sale_url and _invaluable_path(lot.sale_url) != f"/catalog/{catalog_id}":
        return {}
    entry = _lot_links(manifest).get(lot.source_lot_id)
    if not entry or lot.lot_number != entry["lot_number"]:
        return {}
    official_url = entry["lot_url"]
    # The house's bidding site and Invaluable publish the same lot token.
    token = official_url.rsplit("_", 1)[1]
    expected_path = rf"/auction-lot/[^/]+-{lot.lot_number}-c-{token}"
    return {field: official_url} if re.fullmatch(expected_path, _invaluable_path(lot.lot_url)) else {}
