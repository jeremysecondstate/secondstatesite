"""Auctioneer schedules for direct listings, without changing source observations."""

import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from .calendar_sessions_2026 import drouot_url_matches

UTC = timezone.utc

_DURAN = "https://fernandoduran.com/es/auctions/current-upcoming-auctions/subasta-de-ocasion-127.html"
_TIROCHE = "https://www.tiroche.co.il/auction/369-israeli-international-art-en/part/2"
# Session 1 in each compact catalog is consecutive. The proxy cutoff is
# ten minutes before the live session, never the start for an estimate.
# https://fineart.ha.com/c/catalog-print.zx?compact=1&saleNo=16247
# https://fineart.ha.com/c/catalog-print.zx?compact=1&saleNo=15279
_HERITAGE = {
    "https://fineart.ha.com/c/search.zx?saleNo=16247": (datetime(2027, 1, 12, 17, tzinfo=UTC), 42001, 42123, 77),
    "https://fineart.ha.com/c/search.zx?saleNo=15279": (datetime(2027, 1, 20, 18, tzinfo=UTC), 18001, 18193, 70),
}


def direct_estimate(lot):
    """Only count through verified consecutive parts of these catalogs."""
    source = getattr(lot, "source", "")
    if source not in {"Fernando Durán", "Tiroche Auction House", "Heritage"}:
        return None
    event = lot.event_at
    printed = str(lot.lot_number)
    if not re.fullmatch(r"[1-9][0-9]{2,4}", printed):
        return None
    number = int(printed)
    pace = 60
    if source == "Fernando Durán":
        # Madrid, 11:00 CET. The first break in the numbered order is 2165.
        start = datetime(2026, 12, 23, 10, tzinfo=UTC)
        if (lot.auction_house != "Fernando Duran" or lot.sale_url != _DURAN
                or lot.is_all_day or event != start or not 2000 <= number <= 2164):
            return None
        first, evidence = 2000, _DURAN
    elif source == "Tiroche Auction House":
        # Part B begins at 19:00 in Herzliya, one week after Part A.
        # https://www.tiroche.co.il/upcoming-auctions-eng/
        # https://www.tiroche.co.il/auction/369-israeli-international-art-en/page/7/
        # The house catalog includes lot 381 even though Bidspirit skips it.
        start = datetime(2027, 1, 3, 17, tzinfo=UTC)
        if (lot.auction_house != source or lot.sale_url != _TIROCHE
                or event != (start.replace(hour=8) if lot.is_all_day else start)
                or not 300 <= number <= 542):
            return None
        first = 300
        evidence = "https://www.liveauctioneers.com/catalog/442189_israeli-and-international-art-auction-part-b/"
    else:
        session = _HERITAGE.get(lot.sale_url)
        if not session or lot.auction_house != "Heritage Auctions" or lot.is_all_day:
            return None
        start, first, last, pace = session
        if event != start or not first <= number <= last:
            return None
        evidence = lot.sale_url.replace("/search.zx", "/auction-home.zx")
    return {
        "kind": "catalog_estimate", "session_start_at": start.isoformat(),
        "first_lot": str(first), "lot_number": printed, "preceding_lots": number - first,
        "lots_per_hour": pace, "source_url": evidence,
        "basis": (f"One minute per lot from lot {first}." if pace == 60
                  else f"Heritage estimates {pace} lots per hour from lot {first}."),
    }


# Sale 378 gives an individual "Voraussichtliche Aufrufzeit" per lot. These
# times jump between days and are not a sequence to extrapolate from lot 1001.
# Convert the house's CET clocks to UTC once. Keep any further schedule
# revisions from being overridden by an older timetable.
_CUXHAVEN = "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html"
_CUXHAVEN_CALLS = {
    3009: (29, 1110), 3031: (29, 1442),
    15557: (30, 1235), 15570: (30, 1303), 15571: (30, 1304),
}
for _number, _clock in enumerate((
    1157, 1157, 1158, 1158, 1158, 1159, 1159, 1200, 1200, 1200,
    1201, 1201, 1202, 1106, 1106, 1106, 1114, 1120, 1121, 1121,
    1122, 1130, 1122, 1130, 1123, 1124, 1510, 1132, 1132, 1132,
    1133, 1134, 1134, 1134, 1134, 1135, 1136, 1136, 1515, 1515,
    1516, 1516, 1516, 1517, 1517, 1518, 1518, 1519, 1519, 1519,
    1520, 1520, 1521, 1526, 1526, 1527, 1527, 1527, 1528, 1528,
    1529, 1529, 1529, 1530, 1530, 1531, 1535, 1535,
), start=5001):
    _CUXHAVEN_CALLS[_number] = (30 if _number <= 5013 else 29, _clock)
_DROUOT_189387_TIMES = {5022: 1122, 5024: 1123, 5027: 1000, 5028: 1000, 5032: 1133}


def _cuxhaven_call(lot, printed):
    if not re.fullmatch(r"[1-9][0-9]{3,4}", printed):
        return None
    number = int(printed)
    if number not in _CUXHAVEN_CALLS:
        return None
    day, clock = _CUXHAVEN_CALLS[number]
    at = datetime(2026, 12, day, *divmod(clock, 100), tzinfo=UTC)
    accepted = {at}
    if lot.source == "Drouot" and lot.sale_url == "https://drouot.com/en/v/189387":
        if number in _DROUOT_189387_TIMES:
            accepted.add(datetime(2026, 12, 29, *divmod(_DROUOT_189387_TIMES[number], 100), tzinfo=UTC))
    elif lot.source != "Auktionshalle Cuxhaven" or lot.sale_url != _CUXHAVEN:
        return None
    elif number in (5067, 5068):
        # The original listings said 16:33 CET. Both item pages and the
        # updated Grafik/Gerahmtes timetable now show 16:35 CET.
        # https://www.auktionshalle-cuxhaven.com/browse.php?order_by_sort=losnummer_asc&block=145&search_closed=n&search_category=116&page=2
        accepted.add(datetime(2026, 12, 29, 15, 33, tzinfo=UTC))
    if lot.event_at not in accepted:
        return None
    return {"kind": "house_call", "at": at.isoformat(), "source_url": _CUXHAVEN, "lot_number": printed}


# Franke Winterauktion, Nürnberg. The published category openings (CET)
# take precedence over estimates from a platform's partial running order.
# Drouot skips the entire 1121–1180 block and four further numbers on Friday.
_FRANKE_TIMETABLE = "https://www.auktionshaus-franke.de/de/Zeitplan"
_FRANKE_HISTORIKA = (
    "https://www.auktionshaus-franke.de/de/objekte/au-75/ac-103/winterauktion_2027/historika-militaria?Lstatus=1"
)
_FRANKE_BLOCKS = {
    15: ("189678", (
        (838, 845, 1000), (846, 895, 1010), (896, 942, 1025), (943, 948, 1040),
        (949, 955, 1045), (956, 1031, 1050), (1032, 1120, 1110), (1121, 1180, 1140),
        (1181, 1294, 1200), (1295, 1314, 1400), (1315, 1330, 1415),
        (1331, 1499, 1430), (1500, 1507, 1525),
    )),
    16: ("189679", (
        (1508, 1763, 1000), (1764, 1929, 1145), (1930, 1972, 1240), (1973, 2017, 1300),
        (2018, 2103, 1400), (2104, 2153, 1435), (2154, 2221, 1450), (2222, 2443, 1515),
        (2444, 2489, 1630), (2490, 2581, 1645), (2582, 2589, 1720),
    )),
}


def _franke_timetable(lot, printed):
    day = lot.event_at.astimezone(UTC).day
    if day not in _FRANKE_BLOCKS or not re.fullmatch(r"[1-9][0-9]{2,3}", printed):
        return None
    catalog, blocks = _FRANKE_BLOCKS[day]
    start = datetime(2027, 1, day, 9, tzinfo=UTC)
    number = int(printed)
    if lot.source == "Drouot":
        item = str(getattr(lot, "source_lot_id", ""))
        if (lot.event_at != start or not drouot_url_matches(lot.sale_url, "v", catalog)
                or not item.isdigit() or not drouot_url_matches(lot.lot_url, "l", item)):
            return None
    elif (lot.source != "Auktionshaus Franke" or lot.sale_url != _FRANKE_HISTORIKA
          or lot.event_at != datetime(2027, 1, 15, 10, 40, tzinfo=UTC) or not 1121 <= number <= 1180):
        return None
    for first, last, clock in blocks:
        if first <= number <= last:
            hour, minute = divmod(clock, 100)
            return {
                "kind": "published_timetable", "session_start_at": start.isoformat(),
                "at": start.replace(hour=hour - 1, minute=minute).isoformat(),
                "first_lot": first, "last_lot": last, "source_url": _FRANKE_TIMETABLE,
            }
    return None


# For timed auctions the provider already supplied the item clock, including
# seconds when available. Never use inventory IDs as offsets from those clocks.
_EBTH_DAYS = {
    sale: day for day, sales in (
        (24, (89787, 90832, 90865, 90127)),
        (25, (89934, 89852, 90769)),
        (26, (89788, 90062, 90128)),
        (27, (88199, 89789, 89935, 89853, 89999, 90129)),
        (28, (89997, 90981, 90752)),
        (29, (90000, 89790, 89936, 90975, 90852, 90130)),
        (30, (89791, 90803, 89937, 90131)),
    ) for sale in sales
}
_GARDNER_ENDS = {227: (11, 17), 250: (11, 19), 239: (18, 17), 253: (27, 17)}
# https://pristineauction.zendesk.com/hc/en-us/articles/22411572304919-Auction-Types
# https://www.pristineauction.com/default/index/auction-policy
_PRISTINE_DAYS = {
    "classic": 24, "daily": 24, "fine-art": 25, "pop-culture": 26, "showcase": 26,
    "elite": 28, "sports-gear": 29, "tristar": 30,
}
# https://goldin.co/auction-calendar and https://goldin.co/faq
_GOLDIN_EXTENDED = {
    "202603-0420-4318-1974c66e-efe2-4ff2-9c16-e0df44a37496": datetime(2026, 12, 29, 3, tzinfo=UTC),
    "202610-1514-1028-9edc45e5-d63c-4cb7-9cbd-269623158a8d": datetime(2027, 1, 4, 3, tzinfo=UTC),
    "202607-1314-4709-6d215873-2060-44ea-9dac-7eda96279dbf": datetime(2027, 1, 7, 3, tzinfo=UTC),
    "202603-0420-4511-f6f2a533-81c2-4087-a247-6652bb57dd86": datetime(2027, 1, 8, 3, tzinfo=UTC),
    "202607-2015-4741-82c5d32d-740d-4925-9de3-1ab7d036eefe": datetime(2027, 1, 10, 3, tzinfo=UTC),
}


def _timed_kind(lot, event, link):
    source, sale = lot.source, lot.sale_url
    if source == "Bukowskis":
        if lot.auction_house == "Bukowskis" and sale == "https://www.bukowskis.com/en/lots":
            if datetime(2026, 12, 23, tzinfo=UTC) <= event < datetime(2026, 12, 29, tzinfo=UTC):
                return "published_closing"
            if (event.date().isoformat() in {"2026-12-30", "2026-12-31"}
                    and re.fullmatch(r"[0-9]{7}", str(lot.lot_number))
                    and link.path.startswith(f"/en/lots/{lot.lot_number}-")):
                return "published_closing"
        elif lot.auction_house == "Bukowskis · themed online auctions":
            theme = re.fullmatch(r"https://www\.bukowskis\.com/en/auctions/online/(F947|E1420|F925)/lots", sale)
            if theme and event.date() == datetime(2026, 12, 29 if theme[1] == "F947" else 30).date():
                return "published_closing"
    elif source == "Dorotheum":
        if (lot.auction_house == "Dorotheum · online print auctions" and link.path.startswith("/en/l/")
                and (sale, event.date().isoformat()) in {
                    ("https://www.dorotheum.com/en/a/128185", "2027-01-05"),
                    ("https://www.dorotheum.com/en/a/127669", "2026-12-30"),
                }):
            return "published_closing"
    elif lot.auction_house != source:
        return None
    elif source == "Fuji Arts":
        if (sale == "https://www.fujiarts.com/japanese-print-auctions"
                and datetime(2026, 12, 23, 18, tzinfo=UTC) <= event <= datetime(2026, 12, 30, 19, 17, tzinfo=UTC)):
            return "published_closing"
    elif source == "Bruun Rasmussen":
        if (sale == "https://bruun-rasmussen.dk/m/auctions/1008845" and link.path.startswith("/m/lots/")
                and datetime(2027, 1, 5, 18, tzinfo=UTC) <= event < datetime(2027, 1, 5, 21, tzinfo=UTC)):
            return "published_closing"
    elif source == "Strauss & Co":
        if (sale == "https://www.straussart.co.za/auctions/details/552-11-jan-2027"
                and link.path.startswith("/auctions/lot/552-11-jan-2027/")
                and datetime(2027, 1, 12, 12, tzinfo=UTC) <= event < datetime(2027, 1, 12, 18, tzinfo=UTC)):
            return "published_closing"
    elif source == "EBTH":
        match = re.fullmatch(r"https://www\.ebth\.com/sales/([0-9]{5})-[a-z0-9-]+", sale)
        if (match and link.path.startswith("/items/") and (event.year, event.month) == (2026, 12)
                and _EBTH_DAYS.get(int(match[1])) == event.day):
            return "published_closing"
    elif source == "Gardner Galleries":
        match = re.fullmatch(r"https://www\.gardnergalleries\.com/auctions/([0-9]{3})-[a-z0-9-]+", sale)
        if match and link.path.startswith(f"/auctions/{match[1]}/lot/"):
            end = _GARDNER_ENDS.get(int(match[1]))
            if end and event == datetime(2027, 1, *end, tzinfo=UTC):
                return "scheduled_close"
    elif source == "Heffel":
        # https://www.heffel.com/Auctions_E lists hourly anticipated closes.
        if (sale == "https://www.heffel.com/online" and link.path.lower().startswith("/online/lotdetails_e")
                and datetime(2027, 1, 28, 18, tzinfo=UTC) <= event <= datetime(2027, 1, 29, tzinfo=UTC)
                and not (event.minute or event.second or event.microsecond)):
            return "scheduled_close"
    elif source == "Pristine Auction":
        match = re.fullmatch(r"https://www\.pristineauction\.com/auction/type/([a-z-]+)", sale)
        day = _PRISTINE_DAYS.get(match[1]) if match else None
        if day and event == datetime(2026, 12, day, 3, tzinfo=UTC) and re.match(r"/a[0-9]+-", link.path):
            return "scheduled_close"
    elif source == "Goldin":
        match = re.fullmatch(r"https://goldin\.co/buy\?Auctions=([a-f0-9-]+)", sale)
        if match and link.path.startswith("/item/") and _GOLDIN_EXTENDED.get(match[1]) == event:
            return "extended_bidding"
    return None


def direct_schedule(lot):
    """Return a house call or a timed deadline, never a second offset."""
    event = getattr(lot, "event_at", None)
    if not event or event.utcoffset() is None or lot.is_all_day:
        return None
    printed = str(lot.lot_number)
    if lot.auction_house == "Auktionshalle Cuxhaven":
        return _cuxhaven_call(lot, printed)
    if lot.auction_house == "Auktionshaus Franke":
        return _franke_timetable(lot, printed)
    if lot.source not in {"Bukowskis", "Dorotheum", "Fuji Arts", "Bruun Rasmussen", "Strauss & Co", "EBTH",
                          "Gardner Galleries", "Heffel", "Pristine Auction", "Goldin"}:
        return None
    try:
        link = urlsplit(lot.lot_url or "")
        sale = urlsplit(lot.sale_url or "")
    except ValueError:
        return None
    if link.scheme != "https" or link.netloc != sale.netloc or not link.path.strip("/"):
        return None
    event = event.astimezone(UTC)
    if kind := _timed_kind(lot, event, link):
        return {"kind": kind, "at": event.isoformat(), "lot_number": printed, "source_url": lot.lot_url}
    return None
