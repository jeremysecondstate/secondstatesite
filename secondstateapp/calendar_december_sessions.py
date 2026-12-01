"""Published sessions within five December 2026 auction catalogs."""

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
import re

from .calendar_linked_sales import _invaluable_catalog
from .calendar_sessions_2026 import drouot_url_matches


@dataclass(frozen=True)
class Session:
    numbers: range
    utc_start: time
    title: str


@dataclass(frozen=True)
class Catalog:
    day: date
    ref: str
    photo_prefix: str
    title: str
    sessions: tuple[Session, ...]


_CATALOGS = {
    # https://www.finarte.it/asta/grafica-internazionale-e-multipli-d-autore-milano-2026-12-03?lang=it
    "Finarte": Catalog(
        date(2026, 12, 3), "HZCSAAUOOY", "/housePhotos/Finarte/55/823055/H0484", "Prints & Multiples",
        (Session(range(1, 190), time(9), "Prints & Multiples · Session I"),
         Session(range(190, 421), time(14), "Prints & Multiples · Session II")),
    ),
    # https://germannauktionen.ch/de?layout=list
    "Germann Auction House Ltd": Catalog(
        date(2026, 12, 2), "7ZTKL83YPA", "/housePhotos/Germann/88/821488/H0515",
        "Photography, Portfolios and Books & Editions",
        (Session(range(701, 792), time(17), "Photography"),
         Session(range(801, 837), time(18), "Portfolios and Books"),
         Session(range(901, 1069), time(18, 30), "Editions")),
    ),
    # https://www.arsvalue.com/en/auctions/8320/asta-621-grafica-moderna-fotografia-e-multipli-d-autore
    "Capitolium Art": Catalog(
        date(2026, 12, 9), "EIFXKDVSJ1", "/housePhotos/Capitolium/64/823264/H4007",
        "Asta 621 | GRAFICA MODERNA, FOTOGRAFIA E MULTIPLI D’AUTORE",
        (Session(range(1, 75), time(14), "Asta 621 · I Tornata"),
         Session(range(75, 150), time(16), "Asta 621 · II Tornata")),
    ),
    # https://www.ragoarts.com/auctions/2026/12/the-clara-diament-sujo-collection-of-latin-american-art
    # https://www.ragoarts.com/auctions/2026/12/facing-the-mirror-artist-self-portraits
    # https://www.ragoarts.com/auctions/2026/12/2021-art
    "Rago Arts and Auction Center": Catalog(
        date(2026, 12, 9), "0GM1IKAJKF", "/housePhotos/rago/68/823368/H0020", "",
        (Session(range(100, 145), time(16), "The Clara Diament Sujo Collection of Latin American Art"),
         Session(range(150, 193), time(17), "Facing the Mirror: Artist Self-Portraits"),
         Session(range(200, 378), time(17, 30), "20|21 Art")),
    ),
    # https://www.lehnerkunstauktionen.at/de/auktion
    "Lehner Kunstauktionen": Catalog(
        date(2026, 12, 10), "5E95TG7CD7", "/housePhotos/Lehner/93/823193/H20301",
        "Auktion 40 – Streichinstrumente, Kunst & Klassische Moderne",
        (Session(range(1, 28), time(15), "Streichinstrumente"),
         Session(range(100, 131), time(17), "Kunst & Klassische Moderne"),
         Session(range(200, 364), time(17), "Kunst & Klassische Moderne")),
    ),
}


def published_december_session(lot):
    """Identify the house's session by verified catalog, numbered lot and UTC day."""
    if lot.is_all_day or not lot.event_at or lot.event_at.utcoffset() is None:
        return None
    drouot_finarte = lot.source == "Drouot" and lot.auction_house == "Finarte Auction House"
    catalog = _CATALOGS.get("Finarte" if drouot_finarte else lot.auction_house)
    if not catalog or lot.event_at.astimezone(timezone.utc).date() != catalog.day:
        return None
    sale_url = lot.sale_url or ""
    if "?" in sale_url or "#" in sale_url:
        return None
    number = re.fullmatch(r"([0-9]{1,4})(?:[ -]?[a-zA-Z])?", lot.lot_number or "")
    if not number:
        return None
    if drouot_finarte:
        if (not drouot_url_matches(lot.sale_url, "v", "188582")
                or not re.fullmatch(r"[0-9]+", lot.source_lot_id or "")
                or not drouot_url_matches(lot.lot_url, "l", lot.source_lot_id)):
            return None
    elif lot.source == "Invaluable":
        evidence = _invaluable_catalog(lot)
        if not evidence or evidence[0][2] != catalog.photo_prefix or evidence[1] not in ("", catalog.ref.lower()):
            return None
    else:
        return None
    for session in catalog.sessions:
        if int(number[1]) in session.numbers and lot.sale_title in ("", catalog.title, session.title):
            start = datetime.combine(catalog.day, session.utc_start, tzinfo=timezone.utc)
            url = "https://www.invaluable.com/catalog/" + catalog.ref
            return {"identity": f"session:{catalog.ref}:{start.isoformat()}", "catalog_url": url,
                    "session_title": session.title, "starts_at": start}
    return None
