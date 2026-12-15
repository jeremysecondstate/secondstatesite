"""Verified December 15 session order and individual times for Calendar display."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import re
from urllib.parse import urlsplit

from .calendar_linked_sales import invaluable_catalog_ref
from .calendar_sessions_2026 import drouot_url_matches


def _start(hour, minute=0):
    return datetime(2026, 12, 15, hour, minute, tzinfo=timezone.utc)


def _order(first, last, *, skipped=(), inserts=(), suffix=""):
    """Index the published sequence, including lots absent from the Calendar."""
    numbers = []
    for n in range(first, last + 1):
        if n not in skipped:
            numbers.append(str(n))
        if n in inserts:
            numbers.append(f"{n}-{suffix}")
    return {number: i for i, number in enumerate(numbers)}


@dataclass(frozen=True)
class Session:
    start: datetime
    order: dict[str, int]
    evidence: str
    drouot: str = ""
    invaluable: str = ""
    photo: str = ""
    duration_minutes: int | None = None


# The house lists a live online session, 416 consecutive lots. Some imports
# already contain per-lot times. These must never become the session start.
_MORAN = Session(
    _start(18), _order(2001, 2416), "https://www.johnmoran.com/auction/no359a/",
    invaluable="jniubtxxnu", photo="/housePhotos/johnmoran/71/823371/H0045",
)
# Leonard publishes individual estimates on its own lot pages. Offsets below
# are from 10:00 AM Central. Its rate changes during the auction.
_LEONARD = Session(
    _start(16), {}, "https://leonardauction.com/auction/329-december-online-auction/",
    invaluable="y84614msxg", photo="/housePhotos/LeonardAuction/53/823353/H21444",
)
_LEONARD_TIMES = {
    "112": (13, "michael-mazur"), "115": (16, "dawoud-bey"), "116": (17, "attributed-to-3"),
    "117": (18, "william-john"), "118": (19, "larry-k"), "121": (22, "after-frank"),
    "134": (35, "james-swann"), "135": (36, "paul-jacoulet"), "136": (37, "maurice-realier"),
    "143": (44, "romain-de"), "144": (45, "romain-de"), "145": (46, "romain-de"),
    "146": (47, "romain-de"), "147": (48, "after-henri"), "148": (49, "alexander-calder"),
    "149": (50, "leroy-neiman"), "252": (133, "decorative-framed"), "255": (136, "decorative-wall"),
    "256": (136, "desk-accessory"), "269": (147, "kinzig-design"), "311": (185, "buffalo-bills"),
    "312": (186, "faber-and"), "313": (187, "architecture-design"), "315": (189, "leather-bound"),
    "316": (190, "baedekers-guide"), "317": (191, "book-assortment"), "338": (212, "richard-avedon"),
    "349": (223, "star-wars"), "350": (224, "hollywood-movie"), "358": (231, "john-strype"),
    "359": (232, "homann-heirs"), "361": (234, "18th-and-2"), "362": (235, "richard-seale"),
    "363": (235, "robert-morden"), "364": (236, "english-maps"), "365": (237, "real-photo"),
    "367": (239, "ephemera-assortment"), "392": (264, "19th-century"), "393": (265, "albumen-cabinet"),
}
_SESSIONS = {
    "John Moran Auctioneers": _MORAN,
    "Leonard Auction": _LEONARD,
    # https://www.liveauctioneers.com/catalog/441125_holiday-auction/
    "Clark's Fine Art & Auctioneers Inc.": Session(
        _start(19), _order(1, 137), "https://www.estatesales.net/CA/Tarzana/91356/5183412",
        invaluable="tt1m1ggg05", photo="/housePhotos/Cierlak/30/823830/H0344", duration_minutes=180,
    ),
    "Colasanti Casa d'Aste": Session(
        _start(9, 30), _order(1, 166),
        "https://www.arsvalue.com/it/aste/8390/arte-moderna-e-contemporanea-web-live", drouot="189414",
    ),
    "Gregory's Casa d'Aste": Session(
        _start(14), _order(1, 177),
        "https://www.arsvalue.com/it/aste/8381/asta-99-arte-moderna-e-contemporanea", drouot="189275",
    ),
    "Crait + Müller": Session(
        _start(12, 30), _order(1, 350, skipped=(42, 200, 319), inserts=(29, 117), suffix="bis"),
        "https://www.crait-muller.com/catalogue/182425-tableaux-mobilier-and-objets-dart", drouot="182425",
    ),
    "Mirabaud - Mercier": Session(
        _start(13), _order(1, 321, skipped=(305,), inserts=(105, 136, 218, 232, 236, 239, 252, 302), suffix="1"),
        "https://mirabaud-mercier.com/catalogue/189612-bijoux-vetements-and-costumes-anciens-tableaux-and-mobilier",
        drouot="189612",
    ),
    "Vermot et Associés": Session(
        _start(13), _order(1, 245, skipped=(28, 29, 48, 49, 77, 80, *range(83, 89), 151, 167, 213)),
        "https://www.vermotetassocies.com/catalogue/181430-art-moderne-et-contemporain", drouot="181430",
    ),
    "Pasarel": Session(
        _start(17), _order(1, 343, skipped=(60, 342)),
        "https://il.bidspirit.com/ui/catalog/auction/pasarel/84629?lang=en",
        drouot="189716", invaluable="lpmt8dnttd", photo="/housePhotos/pasarel/12/823812/H19097",
    ),
    # Auction 181, painting session. Both the house and Drouot list 492 lots.
    "Subastas Segre": Session(
        _start(16), _order(1, 698, skipped=(19, *range(156, 300), 373, 404, 484, *range(539, 600)),
                           inserts=(47, 125, 463), suffix="A"),
        "https://www.subastassegre.es/es/subasta/subasta-181_00000181-001?category=1&page=12",
        drouot="189419", photo="/housePhotos/Segre/95/823895/H21834",
    ),
}


def _matches(lot, session, number):
    sale = lot.sale_url or ""
    if "?" in sale or "#" in sale:
        return False
    if lot.source == "Drouot":
        return (session.drouot and drouot_url_matches(sale, "v", session.drouot)
                and re.fullmatch(r"\d+", lot.source_lot_id or "")
                and drouot_url_matches(lot.lot_url, "l", lot.source_lot_id))
    if lot.source != "Invaluable" or not session.photo:
        return False
    try:
        link = urlsplit(lot.lot_url or "")
        if (link.scheme != "https" or link.netloc not in {"www.invaluable.com", "invaluable.com"}
                or not re.fullmatch(rf"/auction-lot/[^/]+-{re.escape(number)}-c-[a-f0-9]{{10}}/?", link.path)):
            return False
        if sale:
            return session.invaluable and invaluable_catalog_ref(sale) == session.invaluable
        photo = urlsplit(getattr(lot, "image_url", "") or "")
        return (photo.scheme == "https" and photo.netloc == "image.invaluable.com"
                and re.fullmatch(re.escape(session.photo) + r"-[A-Za-z0-9_-]+\.(?i:jpg)", photo.path))
    except ValueError:
        return False


def catalog_estimate(lot):
    session = _SESSIONS.get(lot.auction_house)
    if not session or lot.is_all_day or not lot.event_at or lot.event_at.utcoffset() is None:
        return None
    number = str(lot.lot_number)
    if session is _MORAN:
        if not session.start <= lot.event_at < session.start + timedelta(minutes=len(session.order)):
            return None
    elif lot.event_at != session.start:
        return None
    if not _matches(lot, session, number):
        return None
    source = session.evidence
    if session is _LEONARD:
        if number not in _LEONARD_TIMES:
            return None
        minutes, slug = _LEONARD_TIMES[number]
        source += f"lot-{number}-{slug}/"
        basis = "Leonard Auction’s estimated sale time for this lot."
    else:
        preceding = session.order.get(number)
        if preceding is None:
            return None
        if session.duration_minutes:
            minutes = round(preceding * session.duration_minutes / len(session.order))
            basis = (f"Lot {preceding + 1} of {len(session.order)}. Assumes an even pace over the "
                     f"auctioneer’s estimated {session.duration_minutes} minutes.")
        else:
            minutes = preceding
            basis = (f"Lot {preceding + 1} of {len(session.order)}, starting with #{next(iter(session.order))}. "
                     "Assumes one minute per preceding lot.")
    return {
        "kind": "catalog_estimate", "lot_number": number, "session_start_at": session.start.isoformat(),
        "minutes": minutes, "source_url": source, "basis": basis + " Actual pace varies.",
    }


def kanerz_closing(lot):
    # Drouot Classic IV publishes bidEndDate separately for each of 509 lots.
    # https://drouot.com/en/v/188675
    if (lot.source != "Drouot" or lot.auction_house != "Kanerz Art Luxembourg" or lot.is_all_day
            or not re.fullmatch(r"[1-9]\d{0,2}", str(lot.lot_number))):
        return None
    number = int(lot.lot_number)
    if (number <= 509 and lot.source_lot_id == str(36436213 + number)
            and lot.event_at == _start(13) + timedelta(seconds=30 * number)
            and drouot_url_matches(lot.sale_url, "v", "188675")
            and drouot_url_matches(lot.lot_url, "l", lot.source_lot_id)):
        return {"kind": "published_closing", "at": lot.event_at.astimezone(timezone.utc).isoformat(),
                "source_url": lot.lot_url}
    return None
