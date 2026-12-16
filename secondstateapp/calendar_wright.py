"""Verified Wright sale and lot links for December 16, 2026."""

from datetime import datetime, timezone


START = datetime(2026, 12, 16, 17, tzinfo=timezone.utc)
TITLE = "Editions & Works on Paper"
URL = "https://www.wright20.com/auctions/2026/12/editions-works-on-paper"
INVALUABLE = "https://www.invaluable.com/catalog/ZSDKYGJLP1"
FIRST_LOT = 100

# Each of the 208 objectID / printed number pairs was checked against both
# published catalogs. Some artist-search imports omit the catalog URL.
_NUMBERS = {
    str(identity): str(number)
    for number, identity in enumerate(range(208014212, 208014420), start=FIRST_LOT)
}
_CATALOG_URLS = ("", INVALUABLE, INVALUABLE + "/")


def matches(lot):
    return (
        lot.event_at == START and lot.source == "Invaluable" and lot.auction_house == "Wright"
        and lot.sale_url in _CATALOG_URLS and lot.source_lot_id in _NUMBERS
        and _NUMBERS[lot.source_lot_id] == lot.lot_number
    )


def sale_for(lot):
    if matches(lot):
        return {"identity": URL, "catalog_url": URL, "title": TITLE}
    return None
