"""Verified auction-house bidding pages for individual Calendar lots."""

import json
import re
from datetime import date, datetime
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo


_CALENDAR_ZONE = ZoneInfo("America/Los_Angeles")
_DATA = Path(__file__).with_name("data")
_SALES = {
    "Abell Auction": (date(2026, 12, 11), "abell_lot_url", "1hiw9q4v0t", "abell_holiday_20261211.json"),
    "Weschler's": (date(2026, 12, 11), "weschlers_lot_url", "0i6jx7v1xm", "weschlers_capital_20261211.json"),
    "Link Auction Galleries": (date(2026, 12, 12), "link_lot_url", "313vih2ka1", "link_gallery_20261212.json"),
    "New Orleans Auction Galleries": (date(2026, 12, 13), "nola_lot_url", "y5kjxuuc74", "new_orleans_20261213.json"),
}


# The Jan 28, 2027 Toronto and Calgary catalogs at https://www.heffel.com/online
# use two adjacent plus signs in these public links. The imported URLs lost one.
_HEFFEL_LINKS = {
    ("1366418", "227"): (
        datetime.fromisoformat("2027-01-28T20:00:00Z"),
        "https://www.heffel.com/online/LotDetails_E.aspx?Request=iZTDNdl2DfJc8jRi4pFzNF4FyYcqe80krsL77dDV"
        "7HAEK2A4Npj%2FoLw%2FEYz3yRood+LZCBNWR1s6sdGDk7jws7PQojloPfrMCuKYmjy4heMzIo44b4XcPJTEW3ASvggdBBE1"
        "hP1QEang1q+wAWAfGULv4mZkx5OvYvv3IqieUJShYpx+HN+9fp7x7ZcYX1LeKD0Z6Wa45I1y9xcow4kcSSQNdNCQd9G++Div"
        "MVIqea8%3D",
    ),
    ("1369067", "418"): (
        datetime.fromisoformat("2027-01-28T22:00:00Z"),
        "https://www.heffel.com/online/LotDetails_E.aspx?Request=iZTDNdl2DfJc8jRi4pFzNF4FyYcqe80krsL77dDV"
        "7HAEK2A4Npj%2FoLw%2FEYz3yRood+LZCBNWR1vJHOMIrQSMIYoLgvJ1tC2%2FMWIApv6xgKhvG4QeaSyLHMoIZ3gVWfyLRy"
        "FR3XjU+DyjkmURR%2FwABwwlU6TxdTZ%2FGLIxNOOOjQltpdVYtvHDyqJcq7o0d0l+7LGDpORmyHKKSzD0zxdP++6viauHJg"
        "O5UcT4Lr9yId4%3D",
    ),
}


def verified_heffel_lot_url(lot):
    """Match only the two damaged URLs, leaving fresh links and stored records alone."""
    if lot.source != "Heffel" or lot.auction_house != "Heffel" or lot.sale_url != "https://www.heffel.com/online":
        return ""
    entry = _HEFFEL_LINKS.get((lot.source_lot_id, lot.lot_number))
    if entry and lot.event_at == entry[0] and lot.lot_url == entry[1].replace("++", "+"):
        return entry[1]
    return ""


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
    sale_day, field, catalog_id, manifest = sale
    if lot.event_at.astimezone(_CALENDAR_ZONE).date() != sale_day:
        return {}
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
