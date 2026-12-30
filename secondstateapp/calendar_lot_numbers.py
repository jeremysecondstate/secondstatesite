"""Verified Calendar display numbers without changing imported lot identities."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from .calendar_sales import drouot_url_matches


_DROUOT_NUMBERS = {
    # https://drouot.com/fr/l/36007953
    "36007953": ("Quai des Enchères", "187811", date(2026, 11, 20), "97", "97-1"),
    # https://www.interencheres.com/art-decoration/tableaux-anciens-et-modernes-estampes-sculptures-et-tapis-693682/lot-89946549.html
    "36035570": ("Les Andelys Enchères", "188346", date(2026, 12, 12), "601", "601-1"),
    # Artcurial lists Jim Dine's Pinocchio as 75-b and James Turrell's aquatint as 75.
    # https://www.artcurial.com/en/sales/6573/lots/75-b
    # https://drouot.com/fr/v/187761-limited-edition
    "35815049": ("Artcurial", "187761", date(2026, 11, 24), "75", "75-b"),
    # Ivoire Troyes lists Picasso as 106,1 and Barrère as 106.
    # https://www.ivoire-troyes.com/fr/lot-5447-1632489-1061_pablo_picasso_1882_1979frederic_jol?p=177
    "35825863": ("Ivoire Troyes - Boisseau-Pomez", "187807", date(2026, 11, 26), "106", "106-1"),
    # Delon-Hoebanx lists the Ravello set at 248 and the lithograph after Picasso at 248 .1.
    # https://www.delon-hoebanx.com/en/catalog/182351?max=50&offset=250&search=
    # https://drouot.com/fr/l/36054380-pablo-picasso-1881-1973-dapres-latelier-de-cannes
    "36054380": ("Delon - Hoebanx", "182351", date(2026, 12, 2), "248", "248-1"),
}


# The Monthly Sports Elite catalog changed several numbers. Goldin still
# lists the Neiman print as 1262, but the Farley print is now 1261.
_GOLDIN_SPORTS_ELITE = "https://goldin.co/buy?Auctions=202607-2015-4741-82c5d32d-740d-4925-9de3-1ab7d036eefe"
_GOLDIN_NUMBERS = {
    "202611-1716-0122-04d2fd12-a7e2-4a19-aa93-69fca0befaef": (
        "1219", "1218", "https://goldin.co/item/1990s-michael-jordan-signed-space-poster-23-x-32-jsa-loap7qhf",
    ),
    "202608-2617-0352-563710a8-5ca1-4b0e-8327-f5da89a64f69": (
        "1257", "1256", "https://goldin.co/item/1973-nba-champions-new-york-knicks-team-signed-framed-display-14-signaaakcf",
    ),
    "202611-1718-4343-9e9c4078-24ba-45c3-8c93-ab8b0a376c98": (
        "1258", "1257", "https://goldin.co/item/david-cone-joe-girardi-dual-signed-perfect-game-lithograph-le-0089-1993ifdo",
    ),
    "202611-1820-0248-5c51713f-d8eb-4c91-88c3-e840b68de7a8": (
        "1259", "1258", "https://goldin.co/item/muhammad-ali-memorabilia-collection-includes-muhammad-ali-twice-signednlul4",
    ),
    "202611-1716-0122-5373dad8-20e0-4694-95da-c6169a8302fb": (
        "1260", "1259", "https://goldin.co/item/jerry-rice-signed-record-breaker-limited-edition-art-print-by-merv-corymy1z",
    ),
    "202611-2015-5544-50f7813b-d412-46ed-b90c-b31d756458b9": (
        "1261", "1260", "https://goldin.co/item/1978-fifa-world-cup-argentina-78-official-poster-pair-29-x-229oo0m",
    ),
    "202612-1416-2643-8f0f860b-f05f-407a-9705-7f6b9ca8c0b3": (
        "1262", "1261", "https://goldin.co/item/malcolm-farley-shaquille-o-neal-signed-return-to-la-hand-embellished-sfjnbp",
    ),
    "c24a3eb0-9a81-5f6e-a8fe-b060b83c07d3": (
        "1266", "1265", "https://goldin.co/item/2017-mercedes-amg-petronas-f1-team-signed-f1-w08-eq-power-technical-dr1o5h4",
    ),
    "4d3943ce-cde4-5f63-a94e-a129faee7f92": (
        "1267", "1266", "https://goldin.co/item/2021-mercedes-amg-petronas-f1-team-signed-f1-w12-e-performance-hybriddiwdb",
    ),
    "202608-2120-0300-f6334b23-e4f6-4cf9-8240-fd17f8ae86d2": (
        "1268", "1267", "https://goldin.co/item/the-old-ball-game-multi-signed-poster-73-26-x-18fbm7n",
    ),
}


def artbid_renumbered(lot):
    """ArtBid renumbered Herding Sheep in Snow before closing the sale."""
    return (lot.source == "ArtBid" and lot.auction_house == "ArtBid" and lot.source_lot_id == "270758"
            and lot.lot_number == "39" and lot.event_at == datetime.fromisoformat("2026-12-28T23:19:30Z")
            and lot.sale_url == "https://artbid.pt/en/auction/5176/furniture-decoration"
            and lot.lot_url == "https://artbid.pt/en/lot/270758-reproducao-promocional-de-herding-sheep-in-snow-c-1910")


def calendar_lot_number(lot):
    """Return a narrowly verified display correction, otherwise the raw number."""
    if artbid_renumbered(lot):
        return "38"
    if (lot.source == "Goldin" and lot.auction_house == "Goldin"
            and (entry := _GOLDIN_NUMBERS.get(lot.source_lot_id))
            and lot.event_at == datetime.fromisoformat("2027-01-10T03:00:00Z")
            and lot.sale_url == _GOLDIN_SPORTS_ELITE):
        original, display, item_url = entry
        if lot.lot_number == original and lot.lot_url == item_url:
            return display
    correction = _DROUOT_NUMBERS.get(lot.source_lot_id)
    if lot.source.casefold() != "drouot" or correction is None:
        return lot.lot_number
    house, sale_id, day, raw_number, display_number = correction
    event_at = lot.event_at
    if (
        lot.auction_house == house and lot.lot_number == raw_number
        and isinstance(event_at, datetime) and event_at.tzinfo is not None
        and event_at.astimezone(ZoneInfo("Europe/Paris")).date() == day
        and drouot_url_matches(lot.sale_url, "v", sale_id)
        and drouot_url_matches(lot.lot_url, "l", lot.source_lot_id)
    ):
        return display_number
    return lot.lot_number
