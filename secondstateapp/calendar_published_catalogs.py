"""Published catalog identities for Calendar lots with incomplete sale links."""

from dataclasses import dataclass
from datetime import datetime, timezone
import re

from .calendar_linked_sales import _drouot_catalog, _invaluable_catalog, published_invaluable_link
from .calendar_running_orders import scheduled_catalog_close
from .calendar_sessions_2026 import drouot_url_matches


@dataclass(frozen=True)
class PublishedCatalog:
    title: str
    drouot_house: str
    drouot_id: str
    invaluable_house: str
    photo_prefix: str
    numbers: range
    starts_at: datetime | None = None


# The published fine-art session in Essen starts at 17:30 CET. The provider
# catalog switches from Emil Orlik to jewelry at lot 122.
# https://wettmann.com/auktion/moderne-zeitgenoessische-kunst-6/
# https://www.invaluable.com/catalog/DIQJ6FZMFB
_WETTMANN_ART = PublishedCatalog(
    "Moderne & Zeitgenössische Kunst", "Wettmann | Auktionshaus an der Ruhr", "188213",
    "Wettmann", "/housePhotos/Ruhr/86/822586/H19890", range(1, 122),
    starts_at=datetime(2026, 12, 10, 16, 30, tzinfo=timezone.utc),
)


# The house catalog and matching numbered listings on both platforms establish
# each pairing. The three Invaluable source captures did not provide catalog URLs.
_CATALOGS = {
    datetime(2026, 12, 10, 16, tzinfo=timezone.utc): _WETTMANN_ART,
    _WETTMANN_ART.starts_at: _WETTMANN_ART,
    # Auction 812, session I. Both catalogs include Calder 282 and Warhol 288.
    # https://www.ponteonline.com/en/lot-list/auction/812
    datetime(2026, 11, 25, 14, tzinfo=timezone.utc): PublishedCatalog(
        "Prints and Multiples · Session I", "Il Ponte", "188002",
        "Il Ponte Auction House", "/housePhotos/ilPonte/86/822386/H0611", range(202, 292),
    ),
    # The house lists Warhol 35 and Bourgeois 65 in this 67-lot sale.
    # https://www.piasa.fr/en/auctions/post-warbr-abstraction-international-figurative-art
    datetime(2026, 12, 2, 17, tzinfo=timezone.utc): PublishedCatalog(
        "Postwar Art · International Abstraction & Figuration", "Piasa", "188158",
        "Piasa", "/housePhotos/Piasa/91/818591/H0837", range(1, 68),
    ),
    # Both platforms include Vasarely 291 and Hirst 350/351 in one catalog.
    # The house publishes consecutive sections with one advertised start.
    # https://www.accademiafineart.com/auctions/2026/art/
    # https://www.accademiafineart.com/auctions/2026/13-design-moderne/
    datetime(2026, 12, 11, 15, tzinfo=timezone.utc): PublishedCatalog(
        "Art Moderne et Contemporain, followed by Design et Moderne", "Accademia Fine Art", "188578",
        "Accademia Fine Art", "/housePhotos/Accademia/60/823060/H4638", range(251, 401),
    ),
}


# Soulis publishes separate catalogs for the 11:00 and 12:30 Central sessions.
# Invaluable lot pages link each catalog to its own photo directory.
# https://soulisauctions.com/auctions/the-21st-annual-winter-art-auction/
_SOULIS_SESSIONS = {
    datetime(2026, 12, 6, 17, tzinfo=timezone.utc): (
        "/housePhotos/soulis/89/822689/H1081", "https://www.invaluable.com/catalog/P2E3A4896Q",
        "The MutualArt x Soulis Inaugural Fine Art Auction",
    ),
    datetime(2026, 12, 6, 18, 30, tzinfo=timezone.utc): (
        "/housePhotos/soulis/92/822692/H1081", "https://www.invaluable.com/catalog/PV1TQ5N75E",
        "The 21st Annual Winter Art Auction",
    ),
}


def published_catalog(lot):
    """Resolve a source observation only within its published sale and session."""
    if lot.is_all_day or "?" in lot.sale_url or "#" in lot.sale_url:
        return None
    # The house lists the first close for this timed sale. Use the same
    # verified start on the month grid and cards, retaining Drouot’s links.
    if lot.source == "Drouot" and lot.auction_house == "COLLECTive Hudson":
        schedule = scheduled_catalog_close(lot)
        if schedule and schedule["kind"] == "closing_start":
            return {"identity": f"drouot-catalog:{_drouot_catalog(lot)}",
                    "catalog_url": lot.sale_url, "starts_at": datetime.fromisoformat(schedule["at"])}

    # Roland's December catalog identifies these two lots even without photo paths.
    # https://www.invaluable.com/catalog/ABC4DWZRQP?page=1
    if (lot.source == "Invaluable" and lot.auction_house == "Roland Auctions NY"
            and lot.event_at == datetime(2026, 12, 12, 15, tzinfo=timezone.utc)
            and not lot.sale_url and lot.sale_title in ("", "December 12, 2026 Estates Sale")):
        token = {("207750236", "261"): "611237e5d8", ("207750243", "268"): "4f9dfecbc1"}.get(
            (lot.source_lot_id, lot.lot_number)
        )
        if token and re.fullmatch(
            rf"https://(?:www\.)?invaluable\.com/auction-lot/[^/?#]+-{lot.lot_number}-c-(?i:{token})/?", lot.lot_url or ""
        ):
            url = "https://www.invaluable.com/catalog/ABC4DWZRQP"
            return {"identity": "sale:" + url, "catalog_url": url,
                    "session_title": "December 12, 2026 Estates Sale", "starts_at": lot.event_at}

    session = _SOULIS_SESSIONS.get(lot.event_at)
    if session and lot.source == "Invaluable" and lot.auction_house == "Soulis Auctions" and not lot.sale_url:
        prefix, url, title = session
        if lot.sale_title in ("", title) and _invaluable_catalog(lot) == ((lot.auction_house, lot.event_at, prefix), ""):
            return {"identity": "sale:" + url, "catalog_url": url, "session_title": title, "starts_at": lot.event_at}

    catalog = _CATALOGS.get(lot.event_at)
    if not catalog or not re.fullmatch(r"[0-9]{1,4}", lot.lot_number or ""):
        return None
    if int(lot.lot_number) not in catalog.numbers:
        return None
    if lot.source == "Drouot":
        if (lot.auction_house != catalog.drouot_house or _drouot_catalog(lot) != catalog.drouot_id
                or not re.fullmatch(r"[0-9]+", lot.source_lot_id or "")
                or not drouot_url_matches(lot.lot_url, "l", lot.source_lot_id)):
            return None
    elif lot.source == "Invaluable":
        evidence = _invaluable_catalog(lot)
        if not evidence or evidence[0] != (catalog.invaluable_house, lot.event_at, catalog.photo_prefix):
            return None
        if evidence[1] and not published_invaluable_link(lot, evidence):
            return None
    else:
        return None
    url = f"https://drouot.com/en/v/{catalog.drouot_id}"
    return {"identity": "linked:" + url, "catalog_url": url,
            "session_title": catalog.title, "starts_at": catalog.starts_at or lot.event_at}
