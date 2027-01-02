"""Auctioneer schedules for direct listings, without changing source observations."""

import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from . import calendar_cuxhaven_378 as cuxhaven
from .calendar_lot_numbers import artbid_renumbered
from .calendar_sessions_2026 import drouot_url_matches

UTC = timezone.utc

_DURAN = "https://fernandoduran.com/es/auctions/current-upcoming-auctions/subasta-de-ocasion-127.html"
_TIROCHE = "https://www.tiroche.co.il/auction/369-israeli-international-art-en/part/2"
_ARTLAROSA_202 = "https://www.artlarosa.com/uk/auction-0202/modern-art.asp?action=reset"
_PATRIMONIA = "https://maison-vergeau.com/ventes/patrimonia-2"
_DIRECT_805706 = "https://directauction.hibid.com/catalog/805706/january-9th--2027-live-and-online-auction--high-end-and-more-"
# Session 1 in each compact catalog is consecutive. The proxy cutoff is
# ten minutes before the live session, never the start for an estimate.
# https://fineart.ha.com/c/catalog-print.zx?compact=1&saleNo=16247
# https://fineart.ha.com/c/catalog-print.zx?compact=1&saleNo=15279
# https://fineart.ha.com/c/catalog-print.zx?compact=1&saleNo=14244
# https://movieposters.ha.com/c/catalog-print.zx?compact=1&saleNo=42196
_HERITAGE = {
    "https://fineart.ha.com/c/search.zx?saleNo=16247": (datetime(2027, 1, 12, 17, tzinfo=UTC), 42001, 42123, 77),
    "https://fineart.ha.com/c/search.zx?saleNo=14244": (datetime(2027, 1, 13, 19, tzinfo=UTC), 38001, 38114, 99),
    "https://movieposters.ha.com/c/search.zx?saleNo=42196": (datetime(2027, 1, 16, 18, tzinfo=UTC), 8001, 8183, 94),
    "https://fineart.ha.com/c/search.zx?saleNo=15279": (datetime(2027, 1, 20, 18, tzinfo=UTC), 18001, 18193, 70),
}


def direct_estimate(lot):
    """Only count through verified consecutive parts of these catalogs."""
    source = getattr(lot, "source", "")
    if source not in {"Fernando Durán", "Tiroche Auction House", "Heritage", "ArtLaRosa", "HiBid", "Maison Vergeau"}:
        return None
    event = lot.event_at
    printed = str(lot.lot_number)
    if not re.fullmatch(r"[1-9][0-9]{0,4}", printed):
        return None
    number = int(printed)
    pace = 60
    if source == "HiBid":
        # https://www.directauction.com/upcmg.html confirms 11 AM CST. The
        # absentee catalog and live catalog list different subsets.
        # https://www.auctionzip.com/auction-catalog/lot_ZGE8S6C9H2
        if (lot.auction_house == "Direct Auction Galleries, Inc." and lot.sale_url == _DIRECT_805706
                and event == datetime(2027, 1, 9, 17, tzinfo=UTC) and not lot.is_all_day
                and {"206": "337662253", "231": "338140839", "403": "338048698",
                     "446": "338260108"}.get(printed) == lot.source_lot_id
                and lot.lot_url.startswith(f"https://directauction.hibid.com/lot/{lot.source_lot_id}/")):
            return {"kind": "unavailable"}
        return None
    if source == "Maison Vergeau":
        # PATRIMONIA I, Nice at 14:00 CET. The last page includes the
        # complete consecutive order: https://maison-vergeau.com/ventes/patrimonia-2?page=7
        start = datetime(2027, 1, 14, 13, tzinfo=UTC)
        if (lot.auction_house != source or lot.sale_url != _PATRIMONIA
                or lot.is_all_day or event != start or number > 153
                or lot.source_lot_id != f"patrimonia-2:{printed}"
                or lot.lot_url != f"{_PATRIMONIA}/lots/{printed}"):
            return None
        first, evidence = 1, _PATRIMONIA
    elif source == "ArtLaRosa":
        # Single live session at 17:00 CET. All five catalog pages run
        # consecutively, ending at 167. The item page countdown is for bids.
        # https://www.artlarosa.com/uk/auction-0202/modern-art.asp?pag=5
        start = datetime(2027, 1, 8, 16, tzinfo=UTC)
        if (lot.auction_house != source or lot.sale_url != _ARTLAROSA_202
                or lot.is_all_day or event != start or number > 167):
            return None
        link = re.fullmatch(r"https://www\.artlarosa\.com/uk/auction-0202/[a-z0-9-]+-([0-9]+)", lot.lot_url)
        if not link or link[1] != lot.source_lot_id:
            return None
        first, evidence = 1, _ARTLAROSA_202
    elif source == "Fernando Durán":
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
_CUXHAVEN = cuxhaven.SALE
_CUXHAVEN_CALLS = {
    # https://www.auktionshalle-cuxhaven.com/buecher--block-145-search_closed-n-search_category-115-browse.html
    3009: (29, 1433), 3028: (29, 1440), 3031: (29, 1442),
    # https://www.auktionshalle-cuxhaven.com/historika-militaria/foto-eines-marine-offiziers-in-uniform-mit-grosser-ordensspange-kaierreich-ordenspange-anbei--id-108472-item.html
    7003: (29, 1052),  # 11:52 CET, already an individual call time
    # https://www.auktionshalle-cuxhaven.com/uebersee-asiatike-afrika-suedamerika-etc--block-145-search_closed-n-search_category-140-browse.html
    15501: (30, 1134), 15511: (30, 1138), 15557: (30, 1235), 15570: (30, 1303), 15571: (30, 1304),
}
for _number, _clock in enumerate((
    1157, 1157, 1158, 1158, 1158, 1159, 1159, 1200, 1200, 1200,
    1201, 1201, 1202, 1106, 1106, 1106, 1114, 1120, 1121, 1121,
    1122, 1130, 1122, 1130, 1123, 1124, 1510, 1132, 1132, 1132,
    1133, 1134, 1134, 1134, 1134, 1135, 1136, 1136, 1515, 1515,
    1516, 1516, 1516, 1517, 1517, 1518, 1518, 1519, 1519, 1519,
    1520, 1520, 1521, 1526, 1526, 1527, 1527, 1527, 1528, 1528,
    1529, 1529, 1529, 1530, 1530, 1531, 1535, 1535, 1536,
), start=5001):
    _CUXHAVEN_CALLS[_number] = (30 if _number <= 5013 else 29, _clock)
_DROUOT_189387_TIMES = {3009: 1110, 5022: 1122, 5024: 1123, 5027: 1000, 5028: 1000, 5032: 1133}

# The sold item pages publish product:expiration_time in CET. Only replace
# those listings' provisional call times. Keep the original observations.
_CUXHAVEN_SOLD = {
    "109546": ("3031", "14:42", "14:17:42"),
    "109604": ("5067", "15:33", "15:07:24"),
    "108472": ("7003", "10:52", "15:41:44"),
}


def _cuxhaven_call(lot, printed):
    if lot.source == cuxhaven.HOUSE and lot.sale_url == _CUXHAVEN:
        item = getattr(lot, "source_lot_id", "")
        url = getattr(lot, "lot_url", "")
        if final := _CUXHAVEN_SOLD.get(item):
            number, original, closed = final
            if (printed == number and lot.event_at == datetime.fromisoformat(f"2026-12-29T{original}Z")
                    and url.startswith("https://www.auktionshalle-cuxhaven.com/")
                    and url.endswith(f"--id-{item}-item.html")):
                return {"kind": "house_call", "at": f"2026-12-29T{closed}+00:00", "source_url": _CUXHAVEN,
                        "lot_number": printed, "ended": True}
        times = cuxhaven.listing_times(item, printed, url)
        if times and lot.event_at == times[1]:
            if lot.event_at == cuxhaven.OPENING:
                return {"kind": "unavailable", "ended": True}
            return {"kind": "house_call", "at": lot.event_at.isoformat(), "source_url": _CUXHAVEN,
                    "lot_number": printed, "ended": True}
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
        if (not drouot_url_matches(lot.sale_url, "v", catalog)
                or not item.isdigit() or not drouot_url_matches(lot.lot_url, "l", item)):
            return None
    elif (lot.source != "Auktionshaus Franke" or lot.sale_url != _FRANKE_HISTORIKA
          or lot.event_at != datetime(2027, 1, 15, 10, 40, tzinfo=UTC) or not 1121 <= number <= 1180):
        return None
    for first, last, clock in blocks:
        if first <= number <= last:
            hour, minute = divmod(clock, 100)
            at = start.replace(hour=hour - 1, minute=minute)
            # Drouot 36554065 already carries the 14:00 CET category time.
            # Accept either published clock within this exact sale and block.
            if lot.event_at not in (start, at):
                return None
            return {
                "kind": "published_timetable", "session_start_at": start.isoformat(),
                "at": at.isoformat(),
                "first_lot": first, "last_lot": last, "source_url": _FRANKE_TIMETABLE,
            }
    return None


# Setdart publishes "Hora estimada" for each item, including the gaps
# in its sequence. These three timetables display the minute containing
# each 50-second slot. Do not extrapolate beyond the verified ranges.
_SETDART = {
    "189865": (datetime(2026, 12, 30, 15, tzinfo=UTC), 174, 6,
               "https://www.setdart.com/subasta/catalogo/objetos-de-arte-y-diseno-moderno-miercoles-30-de-diciembre/cm=2556/"),
    "189946": (datetime(2027, 1, 7, 14, tzinfo=UTC), 223, 218,
               "https://www.setdart.com/subasta/catalogo/contemporary-art-thursday-january-7/cm=2505/cmg=450/"),
    "190148": (datetime(2027, 1, 13, 11, 30, tzinfo=UTC), 444, None,
               "https://www.setdart.com/subasta/catalogo/objetos-singulares-para-coleccionistas-miercoles-13-de-enero/cm=2568/"),
}


def _setdart_call(lot, printed):
    if not re.fullmatch(r"[1-9][0-9]{0,2}", printed):
        return None
    number = int(printed)
    if lot.source == "Setdart.com":
        start, _, _, url = _SETDART["189865"]
        if (lot.sale_url != "https://www.setdart.com/subasta/catalogo/modern-art-and-design-objects-wednesday-december-30/cm=2556"
                or str(lot.source_lot_id) != "40039527" or number != 175 or lot.event_at != start):
            return None
    elif lot.source == "Drouot":
        item = str(lot.source_lot_id)
        if not item.isdigit() or not drouot_url_matches(lot.lot_url, "l", item):
            return None
        for catalog, (start, last, omitted, url) in _SETDART.items():
            if lot.event_at == start and drouot_url_matches(lot.sale_url, "v", catalog):
                if number > last or number == omitted:
                    return {"kind": "unavailable"}
                if catalog == "189946" and number <= 78:
                    url = "https://www.setdart.com/subasta/catalogo/contemporary-art-prints-and-photography-thursday-january-7/cm=2505/cmg=451/"
                break
        else:
            return None
    else:
        return None
    at = start + timedelta(minutes=(number - 1) * 50 // 60)
    return {"kind": "house_call", "at": at.isoformat(), "source_url": url, "lot_number": printed}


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
        (31, (90132, 90298)),
    ) for sale in sales
}
# The December 31 through January 2 evening sales close after midnight UTC.
# https://www.ebth.com/sales/90003-playtime-flashback
# https://www.ebth.com/sales/91049-wanderlust-finds
# https://www.ebth.com/sales/90983-estate-classics
# https://www.ebth.com/sales/90969-aqua-splash
# https://www.ebth.com/sales/91386-curated-modern
# https://www.ebth.com/sales/90753-january-premier-sale
_EBTH_JANUARY = {87928: 1, 89793: 1, 90003: 1, 90770: 1, 90969: 2, 90983: 2, 91049: 2, 91386: 3, 90753: 4}
# January 4 Pacific. The saleEndsAt field on each linked item includes
# seconds, even when two listings share the same imported minute.
# https://www.ebth.com/sales/91050-wanderlust-curio-wonders
# https://www.ebth.com/sales/91387-retro-grooves-modern-moves
_EBTH_JAN_5_UTC = {
    "14707355": ("91050-wanderlust-curio-wonders", "ITMGV76752", 31, 20),
    "14708941": ("91050-wanderlust-curio-wonders", "ITMA000OX8", 37, 40),
    "14700473": ("91050-wanderlust-curio-wonders", "ITMGV76555", 41, 40),
    "14701347": ("91050-wanderlust-curio-wonders", "ITMGV78006", 42, 0),
    "14708189": ("91387-retro-grooves-modern-moves", "ITMA000OV5", 50, 40),
    "14698933": ("91387-retro-grooves-modern-moves", "ITMGV78880", 54, 20),
    "14698937": ("91387-retro-grooves-modern-moves", "ITMGV78893", 54, 40),
}
# Gardner publishes a common scheduled close, including noon EDT in May.
# https://www.gardnergalleries.com/auctions/237-spring-2027-fine-art-auction
_GARDNER_ENDS = {
    227: (1, 11, 17), 250: (1, 11, 19), 239: (1, 18, 17), 253: (1, 27, 17),
    237: (5, 24, 16),
}
# Individual hammer clocks on https://www.fujiarts.com/japanese-print-auctions.
# The numbers are item IDs. Gaps in those IDs do not add waiting time.
# https://www.fujiarts.com/clearance-japanese-prints/2999/sadafusa/1232929-drastic-price-reduction-moved-to-clearance-act-fast
# https://www.fujiarts.com/edo-era-japanese-prints/kuniyoshi/1233081-oribe-yahei-kanamaru
_FUJI_DEC_31 = (
    # First and last verified item, first close (UTC hour and minute).
    (1232929, 1232942, 18, 0),
    (1232949, 1232949, 18, 14),
    (1232951, 1232961, 18, 15),
    (1232963, 1232988, 18, 26),
    (1232990, 1233006, 18, 52),
    (1233012, 1233081, 19, 9),
)

# Fuji Arts lists Auction End in EST for each Hiroshige print.
# https://www.fujiarts.com/clearance-japanese-prints/2999/hiroshige/1233104-drastic-price-reduction-moved-to-clearance-act-fast
# https://www.fujiarts.com/clearance-japanese-prints/2999/hiroshige/1233548-fine-old-reprint-clearance-a-fuji-arts-value
_FUJI_HIROSHIGE_CLOSES = {
    "1233104": datetime(2027, 1, 1, 18, 5, tzinfo=UTC),
    "1233109": datetime(2027, 1, 1, 18, 10, tzinfo=UTC),
    "1233188": datetime(2027, 1, 2, 18, 12, tzinfo=UTC),
    "1233193": datetime(2027, 1, 2, 18, 17, tzinfo=UTC),
    "1233548": datetime(2027, 1, 4, 19, 52, tzinfo=UTC),
}
# https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1233454-first-act-the-imperial-palace
# https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1233457-the-village-school
_FUJI_EDO_HIROSHIGE_CLOSES = {
    "1233454": datetime(2027, 1, 4, 18, 18, tzinfo=UTC),
    "1233455": datetime(2027, 1, 4, 18, 19, tzinfo=UTC),
    "1233456": datetime(2027, 1, 4, 18, 20, tzinfo=UTC),
    "1233457": datetime(2027, 1, 4, 18, 21, tzinfo=UTC),
    # https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1233697-lobster-and-shrimp
    "1233697": datetime(2027, 1, 5, 19, 31, tzinfo=UTC),
    # Individual Auction End clocks. Item 1233952 is not in this sequence.
    # https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1233946-hakone
    # https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1233953-kaga-province-the-eight-wonders-of-kanazawa-the-fishing-fires-on-lake-renko-1855
    **{str(item): datetime(2027, 1, 6, 20, minute, tzinfo=UTC)
       for minute, item in enumerate((
           1233946, 1233947, 1233948, 1233949, 1233950, 1233951,
           1233953, 1233954, 1233955, 1233956, 1233957, 1233958,
       ), start=34)},
    # https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1234130-mishima
    # https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1234145-hiratsuka
    **{str(item): datetime(2027, 1, 7, 20, minute, tzinfo=UTC)
       for item, minute in ((1234127, 15), (1234128, 16), (1234129, 17), (1234130, 18),
                            (1234145, 33), (1234146, 34))},
}

# https://www.fujiarts.com/fine-woodblock-reprints/hiroshige/1234114-benkei-moat-from-soto-sakurada-to-kojimachi
_FUJI_HIROSHIGE_REPRINT_CLOSES = {
    str(item): datetime(2027, 1, 7, 20, minute, tzinfo=UTC)
    for minute, item in enumerate((1234114, 1234115, 1234116, 1234117), start=2)
}

# https://www.fujiarts.com/edo-era-japanese-prints/hiroshige-and-kunisada/1233796-kuwana-ocean-whitebait-at-winters-end-1855
_FUJI_HIROSHIGE_KUNISADA_CLOSES = {
    "1233795": datetime(2027, 1, 6, 18, 18, tzinfo=UTC),
    "1233796": datetime(2027, 1, 6, 18, 19, tzinfo=UTC),
}

# Each Masao Ido listing gives its own Auction End in EST.
# https://www.fujiarts.com/contemporary-japanese-prints/masao-ido/1233763-hearth
# https://www.fujiarts.com/contemporary-japanese-prints/masao-ido/1233768-spring-sunshine-haru-no-hi
_FUJI_IDO_CLOSES = {
    "1233763": datetime(2027, 1, 5, 20, 33, tzinfo=UTC),
    "1233764": datetime(2027, 1, 5, 20, 34, tzinfo=UTC),
    "1233765": datetime(2027, 1, 5, 20, 35, tzinfo=UTC),
    "1233766": datetime(2027, 1, 5, 20, 36, tzinfo=UTC),
    "1233767": datetime(2027, 1, 5, 20, 37, tzinfo=UTC),
    "1233768": datetime(2027, 1, 5, 20, 38, tzinfo=UTC),
    # https://www.fujiarts.com/contemporary-japanese-prints/masao-ido/1234028-miyama
    # https://www.fujiarts.com/contemporary-japanese-prints/masao-ido/1234040-ine-no-funaya
    **{str(item): datetime(2027, 1, 7, 18, minute, tzinfo=UTC)
       for minute, item in enumerate(range(1234028, 1234041), start=36)},
}

# These Fuji Arts pages say “Item Closed” and confirm a purchase before
# the scheduled end. No final transaction timestamp is published.
_FUJI_CLOSED_EARLY = {
    "1232228": (
        datetime(2026, 12, 27, 18, 27, tzinfo=UTC),
        "https://www.fujiarts.com/meiji-era-japanese-prints/kiyochika/1232228-the-kanei-to-shoho-era",
    ),
    "1232538": (
        datetime(2026, 12, 28, 20, 18, tzinfo=UTC),
        "https://www.fujiarts.com/edo-era-japanese-prints/hirosada/1232538-ogura-no-shikishi-act-4-1852",
    ),
    "1232578": (
        datetime(2026, 12, 29, 18, 34, tzinfo=UTC),
        "https://www.fujiarts.com/meiji-era-japanese-prints/ikuhide/1232578-prints-of-monsters-for-magic-lanterns",
    ),
    "1232709": (
        datetime(2026, 12, 29, 20, 42, tzinfo=UTC),
        "https://www.fujiarts.com/shin-hanga-modern-japanese-prints/yamaguchi-ryoshu/1232709-ono-no-komachi",
    ),
    "1232710": (
        datetime(2026, 12, 29, 20, 43, tzinfo=UTC),
        "https://www.fujiarts.com/shin-hanga-modern-japanese-prints/yamaguchi-ryoshu/1232710-ghost-of-taira-no-tomomori",
    ),
    "1232840": (
        datetime(2026, 12, 30, 19, 52, tzinfo=UTC),
        "https://www.fujiarts.com/contemporary-japanese-prints/ikko-tanaka/1232840-rope-forest",
    ),
    "1232898": (
        datetime(2026, 12, 30, 20, 34, tzinfo=UTC),
        "https://www.fujiarts.com/edo-era-japanese-prints/kunisada/1232898-matsumoto-koshiro-as-banzuiin-chobei-and-onoe-kikugoro-as-shirai-gonpachi",
    ),
    "1232981": (
        datetime(2026, 12, 31, 18, 44, tzinfo=UTC),
        "https://www.fujiarts.com/edo-era-japanese-prints/yoshitora/1232981-picture-of-people-of-the-five-nations-drinking-and-eating-1861",
    ),
}

# January online sales give a separate hammer-time-datetime on each item.
_BRUUN_JANUARY = {
    "https://bruun-rasmussen.dk/m/auctions/1008843": 4,
    "https://bruun-rasmussen.dk/m/auctions/1008845": 5,
    "https://bruun-rasmussen.dk/m/auctions/1008918": 11,
    "https://bruun-rasmussen.dk/m/auctions/1008920": 12,
}
# Stamp auction 2652. Each item page publishes its own hammer time.
# https://bruun-rasmussen.dk/m/auctions/1008754
_BRUUN_STAMPS = {
    "C4F411164B1B": ("2652/4334", datetime(2026, 12, 27, 15, 51, 20, tzinfo=UTC)),
    "31EA979EFBDE": ("2652/4335", datetime(2026, 12, 27, 15, 51, 40, tzinfo=UTC)),
}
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


# The published saleEndsAt on these EBTH item pages includes seconds
# omitted from the imported minute. Match the original UTC minute too,
# so extensions and refreshed timestamps always win.
_EBTH_SECONDS = {
    # https://www.ebth.com/items/14707276-alexander-calder-double-page-color-lithograph-for-derriere-le-miroir-1973
    "14707276": (1799025900, 40),
    # https://www.ebth.com/items/14707357-after-picasso-offset-lithograph-bouquet-of-peace
    "14707357": (1798939080, 40),
    "14693968": (1798684860, 40),
    "14704009": (1798591800, 20), "14698814": (1798246560, 20), "14700659": (1798246560, 40),
    "14701341": (1798332540, 40), "14698683": (1798159560, 40), "14703979": (1798331640, 20),
    "14703190": (1798505100, 40), "14698617": (1798247580, 20), "14700539": (1798248240, 20),
    "14701653": (1798334820, 20), "14701654": (1798337400, 40), "14700662": (1798245180, 40),
    "14704006": (1798333860, 40), "14703997": (1798504560, 40), "14704012": (1798505100, 40),
    "14698525": (1798247760, 40), "14688981": (1798421280, 20), "14698616": (1798596000, 20),
    "14704005": (1798590600, 20), "14704013": (1798590900, 40),
    "14701338": (1798765440, 40), "14691516": (1798765560, 40), "14691517": (1798765620, 40),
    "14674905": (1798765740, 40), "14664602": (1798766460, 40), "14672659": (1798766580, 40),
    "14691520": (1798767720, 20), "14602868": (1798767900, 40), "14677203": (1798768320, 20),
    "14688861": (1798768320, 40), "14697225": (1798768440, 20), "14697230": (1798768440, 40),
    "14688855": (1798768620, 20), "14693953": (1798768980, 40), "14706863": (1798769040, 40),
    "14701336": (1798769100, 40), "14706877": (1798764480, 20), "14706864": (1798765200, 20),
    "14706853": (1798765740, 20), "14706892": (1798766460, 20), "14706898": (1798766520, 20),
    "14706882": (1798767060, 40), "14706885": (1798768320, 40), "14707285": (1798770600, 40),
    "14707277": (1798849800, 40), "14707278": (1798851060, 40),
    "14704884": (1798851600, 20), "14692757": (1798852800, 20),
}

# Final saleEndsAt values on https://www.ebth.com/items/<id> after bidding.
# Match the sale, item code and original UTC clock. A refreshed close wins.
_EBTH_DEC_26_UTC = {
    "14699953": ("89788-the-modern-mix", "ITMGV46219", "00:40:40", "00:43:10"),
    "14685508": ("89788-the-modern-mix", "ITMGV40989", "00:42:40", "00:47:04"),
    "14694381": ("89788-the-modern-mix", "ITMGV79064", "00:50:40", "00:51:28"),
    "14698618": ("90062-eclectic-atelier", "ITMGV78754", "01:11:40", "01:18:15"),
    "14700501": ("90062-eclectic-atelier", "ITMGV76567", "01:16:00", "01:16:12"),
    "14700679": ("90128-stately-living", "ITMGV76670", "01:20:20", "01:23:22"),
    "14700926": ("90128-stately-living", "ITMGV76618", "01:28:20", "01:29:53"),
    "14700794": ("90128-stately-living", "ITMGV76635", "01:34:40", "01:42:28"),
    "14700512": ("90128-stately-living", "ITMGV41426", "01:37:20", "01:39:36"),
    "14698210": ("90128-stately-living", "ITMGV36445", "01:43:00", "01:44:11"),
    "14698537": ("90128-stately-living", "ITMGV78779", "01:54:40", "01:56:10"),
    "14700935": ("90128-stately-living", "ITMGV76679", "01:55:20", "02:01:09"),
    "14700925": ("90128-stately-living", "ITMGV76631", "02:11:20", "02:34:26"),
    "14698523": ("90128-stately-living", "ITMGV78814", "02:12:00", "02:15:01"),
    "14677652": ("90128-stately-living", "ITMGV86054", "02:14:40", "02:14:59"),
    "14703978": ("90128-stately-living", "ITMGV76808", "02:19:20", "02:23:22"),
}
_EBTH_DEC_27_UTC = {
    "14198506": ("89789-modern-estate", "ITMGQ61201", "00:44:00", "00:46:42"),
    "14698611": ("89789-modern-estate", "ITMGV40669", "00:48:20", "00:57:46"),
    "14700361": ("89789-modern-estate", "ITMGV76628", "00:55:40", "01:05:28"),
    "14697219": ("89789-modern-estate", "ITMGV41068", "01:05:00", "01:07:59"),
    "14703583": ("89789-modern-estate", "ITMGV76613", "01:05:40", "01:10:15"),
    "14703576": ("89789-modern-estate", "ITMGV76636", "01:06:20", "01:17:07"),
    "14701047": ("89853-earthy-elegance", "ITMGV39424", "00:40:20", "00:46:24"),
    "14701042": ("89853-earthy-elegance", "ITMGV39428", "00:41:00", "01:05:03"),
    "14672864": ("89853-earthy-elegance", "ITMGV86302", "00:41:20", "00:44:25"),
    "14699581": ("89853-earthy-elegance", "ITMGV76533", "00:45:40", "00:49:51"),
    "14699584": ("89853-earthy-elegance", "ITMGV76548", "00:47:00", "00:50:30"),
    "14699582": ("89853-earthy-elegance", "ITMGV76545", "00:49:20", "00:52:03"),
    "14699577": ("89853-earthy-elegance", "ITMGV78700", "00:50:20", "00:54:21"),
    "14703577": ("89853-earthy-elegance", "ITMGV76625", "00:51:00", "00:53:54"),
    "14701039": ("89853-earthy-elegance", "ITMGV39429", "00:53:20", "01:07:38"),
    "14701074": ("89935-curated-world-masterpieces", "ITMGV78117", "00:33:00", "00:34:04"),
    "14703979": ("89935-curated-world-masterpieces", "ITMGV41682", "00:34:00", "00:34:32"),
    "14701048": ("89935-curated-world-masterpieces", "ITMGV78143", "00:45:40", "01:00:08"),
    "14703975": ("89935-curated-world-masterpieces", "ITMGV41679", "00:53:00", "00:53:51"),
    "14699976": ("89999-hobby-vault", "ITMGV46215", "00:53:00", "00:57:16"),
    "14691163": ("89999-hobby-vault", "ITMGT27005", "01:08:40", "01:27:28"),
    "14700496": ("90129-timeless-charm", "ITMGV76562", "01:24:20", "01:26:04"),
    "14701205": ("90129-timeless-charm", "ITMGV78187", "02:20:40", "02:23:16"),
    "14699571": ("90129-timeless-charm", "ITMGV78689", "02:22:20", "02:26:30"),
}
_EBTH_FINAL_BY_DAY = {
    "2026-12-26": _EBTH_DEC_26_UTC,
    "2026-12-27": _EBTH_DEC_27_UTC,
    "2026-12-28": {
        # https://www.ebth.com/items/14688981-zao-wou-ki-wood-engraving-from-oeuvre-poetique-by-saint-john-perse-1965
        "14688981": ("90752-landmark-encore", "ITMGV47543", "01:31:00", "01:31:12"),
    },
    "2026-12-29": {
        # https://www.ebth.com/items/14704012-pablo-picasso-linoleum-cut-the-broken-lance-1962
        # https://www.ebth.com/items/14703970-pablo-picasso-linoleum-cut-femme-couchee-et-guitariste-1962
        "14704012": ("89790-pop-art-retro-chic", "ITMGV41683", "00:50:00", "00:50:22"),
        "14703970": ("89790-pop-art-retro-chic", "ITMGV41676", "01:01:00", "01:01:57"),
    },
    "2026-12-30": {
        # https://www.ebth.com/items/14704008-joan-miro-color-lithograph-for-derriere-le-miroir-1965
        "14704008": ("89791-fine-modern-art", "ITMGV41672", "00:44:00", "00:44:32"),
    },
    "2026-12-31": {
        # https://www.ebth.com/items/14693972-after-rembrandt-heliogravure-self-portrait-with-plumed-cap-c-1883
        # https://www.ebth.com/items/14693956-after-rembrandt-heliogravure-bust-of-an-old-man-wearing-a-fur-cap-c-1883
        "14693972": ("90298-literary-grand-tour-signed-first-editions-with-global-accoutrements",
                     "ITMGV18937", "02:31:00", "02:32:05"),
        "14693956": ("90298-literary-grand-tour-signed-first-editions-with-global-accoutrements",
                     "ITMGV18935", "02:42:00", "02:42:37"),
    },
    "2027-01-01": {
        # Final saleEndsAt clocks on December 31 Pacific.
        # https://www.ebth.com/items/14664602-alexander-calder-lithograph-poker-players-from-derriere-le-miroir
        # https://www.ebth.com/items/14706877-joan-miro-color-lithograph-cover-for-derriere-le-miroir-1971
        # https://www.ebth.com/items/14706892-alexander-calder-color-lithograph-for-derriere-le-miroir-1973
        "14664602": ("87928-killer-mod", "ITMGV56936", "01:21:00", "01:25:47"),
        "14664605": ("87928-killer-mod", "ITMGV56945", "01:22:00", "01:23:53"),
        "14602868": ("87928-killer-mod", "ITMGU74357", "01:45:00", "01:50:37"),
        "14677203": ("87928-killer-mod", "ITMGV85910", "01:52:00", "01:55:53"),
        "14697225": ("87928-killer-mod", "ITMGV41069", "01:54:00", "01:55:54"),
        "14697230": ("87928-killer-mod", "ITMGV41070", "01:54:00", "01:56:49"),
        "14688855": ("87928-killer-mod", "ITMGV41039", "01:57:00", "02:01:36"),
        "14685100": ("87928-killer-mod", "ITMGV79881", "02:00:00", "02:04:07"),
        "14693953": ("87928-killer-mod", "ITMGV40663", "02:03:00", "02:10:39"),
        "14706877": ("89793-pop-portraits-big-sparkle", "ITMGV41699", "00:48:00", "00:53:45"),
        "14706892": ("90770-this-week-s-sensational-finds", "ITMGV41703", "01:21:00", "01:23:21"),
    },
}

# Bukowskis publishes individual CET closes. The seven-digit item IDs are
# not positions in a live session. Match the item page and closing day.
# https://www.bukowskis.com/en/lots/1764296-jim-davis-the-doctor-s-office
# https://www.bukowskis.com/en/lots/1764637-maya-eizin-oijer-i-begynnelsen-kattunge-med-slutna-ogon-ii
# https://www.bukowskis.com/en/lots/1739130-marc-chagall-daphnis-et-chloe
# https://www.bukowskis.com/en/lots/1764947-tony-landberg-playboy-rosella-armani-missoni
# https://www.bukowskis.com/en/lots/1760059-bengt-orup-composition-high-pressure-laminate-signed-in-the-print-1950s
# https://www.bukowskis.com/en/lots/1765479-james-rosenquist-miles
# https://www.bukowskis.com/en/lots/1739108-paul-klee-after-l-hiver
# https://www.bukowskis.com/en/lots/1760874-alexis-hubert-jaillot-carte-de-la-mer-de-dannemark
# https://www.bukowskis.com/en/lots/1763805-victor-vasarely-bi-hexa
_BUKOWSKIS_CLOSES = {
    "2027-01-02": {
        "1764296", "1764272", "1765254", "1762796", "1764637", "1760046",
        "1756797", "1755037", "1746424", "1746563", "1661287", "1553343", "1760059",
    },
    "2027-01-03": {
        "1756202", "1739130", "1739167", "1763580", "1765261",
        "1762811", "1765196", "1765257", "1764297", "1764947",
    },
    "2027-01-04": {
        "1765479", "1739108", "1764733", "1765178", "1763419",
        "1760874", "1765482", "1763381", "1762801", "1757941", "1756464", "1734305", "1763805",
    },
    # https://www.bukowskis.com/en/lots/1765476-antoni-tapies-pointilles
    "2027-01-05": {"1765476"},
    # https://www.bukowskis.com/en/lots/1757548-maps-3-pcs
    # https://www.bukowskis.com/en/lots/1758041-george-rodrigue-untitled
    # https://www.bukowskis.com/en/lots/1763073-lennart-jirlow-restauranginterior
    # https://www.bukowskis.com/en/lots/1763150-diederik-van-apple-the-godfather-signed-and-numbered-verso
    "2027-01-06": {
        "1757548", "1758041", "1742861", "1744381", "1761023", "1763070",
        "1763073", "1763074", "1763150", "1765033", "1765040", "1765081", "1765404",
    },
    # https://www.bukowskis.com/en/lots/1765738-kaj-stenvall-spanish-duke
    "2027-01-07": {"1765738"},
    # https://www.bukowskis.com/en/lots/1743659-carl-johan-de-geer-marie-louise-i-paris-1967
    # https://www.bukowskis.com/en/lots/1759541-marino-marini-acrobata-con-due-cavalli-1951
    # https://www.bukowskis.com/en/lots/1765077-oyvind-fahlstrom-minneslista-till-dr-schweitzers-sista-uppdrag
    "2027-01-08": {
        "1743659", "1739616", "1716213", "1759541", "1765258",
        "1764962", "1764963", "1765034", "1765082", "1765077",
    },
    # https://www.bukowskis.com/en/lots/1765490-per-bjurstrom-tekniker-inom-bildkonsten-1956-with-original-graphic-prints-by-among-others-olle-baertling
    "2027-01-09": {"1765490"},
}

# Neither listing remains in the January index. The Picasso page now
# describes a December 13 close and the Chagall page is unavailable.
_BUKOWSKIS_UNCONFIRMED = {
    "1756202": (
        "https://www.bukowskis.com/en/lots/1756202-pablo-picasso-after-la-danse-du-berger",
        datetime(2027, 1, 3, 16, 56, tzinfo=UTC),
    ),
    "1765196": (
        "https://www.bukowskis.com/en/lots/1765196-marc-chagall-daphnis-et-chloe",
        datetime(2027, 1, 3, 17, 56, tzinfo=UTC),
    ),
}

# The finished listings show extended closes after the original deadlines.
_BUKOWSKIS_FINAL = {
    "1763156": (
        "https://www.bukowskis.com/en/lots/1763156-lars-tunebo-the-lv-mystery",
        datetime(2026, 12, 28, 18, 42, tzinfo=UTC), datetime(2026, 12, 28, 18, 45, tzinfo=UTC),
    ),
    "1759282": (
        "https://www.bukowskis.com/en/lots/1759282-helene-schjerfbeck-helene-schjerfbeck-portfolio",
        datetime(2026, 12, 28, 19, 18, tzinfo=UTC), datetime(2026, 12, 28, 19, 27, tzinfo=UTC),
    ),
    "1761365": (
        "https://www.bukowskis.com/en/auctions/F947/lots/1761365-roland-svensson-two-colour-lithographs",
        datetime(2026, 12, 29, 20, 16, tzinfo=UTC), datetime(2026, 12, 29, 20, 19, tzinfo=UTC),
    ),
    "1761312": (
        "https://www.bukowskis.com/en/auctions/F947/lots/1761312-roland-svensson-baten-fran-staden-vastan",
        datetime(2026, 12, 29, 20, 40, tzinfo=UTC), datetime(2026, 12, 29, 20, 43, tzinfo=UTC),
    ),
    "1761335": (
        "https://www.bukowskis.com/en/auctions/F947/lots/1761335-roland-svensson-aktersalongen",
        datetime(2026, 12, 29, 20, 46, tzinfo=UTC), datetime(2026, 12, 29, 20, 55, tzinfo=UTC),
    ),
    "1761350": (
        "https://www.bukowskis.com/en/auctions/F947/lots/1761350-roland-svensson-four-colour-lithographs-dagar-i-skargarden",
        datetime(2026, 12, 29, 20, 48, tzinfo=UTC), datetime(2026, 12, 29, 20, 54, tzinfo=UTC),
    ),
    "1678718": (
        "https://www.bukowskis.com/en/lots/1678718-pablo-picasso-exhibition-poster-picasso-172-dessins-recents-1972",
        datetime(2026, 12, 30, 10, 0, tzinfo=UTC), datetime(2026, 12, 30, 10, 3, tzinfo=UTC),
    ),
    "1762393": (
        "https://www.bukowskis.com/en/auctions/E1420/lots/1762393-olle-baertling-optical-movement",
        datetime(2026, 12, 30, 11, 33, tzinfo=UTC), datetime(2026, 12, 30, 11, 36, tzinfo=UTC),
    ),
    "1758670": (
        "https://www.bukowskis.com/en/auctions/E1420/lots/1758670-reidar-sarestoniemi-untitled",
        datetime(2026, 12, 30, 11, 57, tzinfo=UTC), datetime(2026, 12, 30, 12, 3, tzinfo=UTC),
    ),
    "1745626": (
        "https://www.bukowskis.com/en/auctions/E1420/lots/1745626-erik-olson-en-sokares-vandring-folder-with-colour-lithographs-3-works-including-book-and-catalogue",
        datetime(2026, 12, 30, 16, 54, tzinfo=UTC), datetime(2026, 12, 30, 17, 15, tzinfo=UTC),
    ),
    "1750266": (
        "https://www.bukowskis.com/en/auctions/F925/lots/1750266-frans-toikkanen-kitten",
        datetime(2026, 12, 30, 19, 14, tzinfo=UTC), datetime(2026, 12, 30, 19, 17, tzinfo=UTC),
    ),
}

# Dorotheum reports final clocks in CET under Date on each completed lot.
# https://www.dorotheum.com/en/l/10469686/
# https://www.dorotheum.com/en/l/10469836/
# https://www.dorotheum.com/en/l/10469902/
_DOROTHEUM_127669_FINAL = {
    # Item ID, printed number and original minute at 16:xx UTC on December 30.
    ("10469686", "26", 8): 10,
    ("10469836", "76", 25): 27,
    ("10469902", "98", 32): 38,
}

# ArtBid lists a closing clock on each numbered item. Sale dates are UTC.
# https://artbid.pt/en/auction/5185/books starts closing at 23:00 UTC on Jan 4.
_ARTBID_DAYS = {
    5174: "2026-12-23", 5171: "2026-12-25", 5173: "2026-12-26", 5175: "2026-12-27",
    5176: "2026-12-28", 5177: "2026-12-29", 5178: "2026-12-29", 5180: "2027-01-01",
    5182: "2027-01-03", 5184: "2027-01-04", 5185: "2027-01-04",
    # https://artbid.pt/en/auction/5188/modern-contemporary-art
    5188: "2027-01-06",
    # https://artbid.pt/en/auction/5190/modern-contemporary-art
    5190: "2027-01-07",
}

# Use date_end_lot on each finished item. The sale preview can still show
# the original lot-finish after bidding extends on an individual item.
# https://artbid.pt/en/auction/5175/modern-contemporary-art
# Match the original minute and second so a later source refresh wins.
_ARTBID_FINAL = {
    "https://artbid.pt/en/auction/5175/modern-contemporary-art": {
        "270622": ("3", "23:01:00", "23:04:00"),
        "270630": ("7", "23:03:00", "23:06:00"),
        "270615": ("20", "23:09:30", "23:12:30"),
        "270623": ("23", "23:11:00", "23:14:00"),
        "270642": ("32", "23:15:30", "23:18:30"),
    },
    "https://artbid.pt/en/auction/5178/modern-contemporary-art": {
        # https://artbid.pt/en/lot/270941-jorge-martins-1940
        "270941": ("21", "23:10:00", "23:13:00"),
        # https://artbid.pt/en/lot/271178-vista-de-nuremberga
        "271178": ("58", "23:28:30", "23:31:30"),
    },
}


def _timed_kind(lot, event, link):
    source, sale = lot.source, lot.sale_url
    if source == "Bukowskis":
        if lot.auction_house == "Bukowskis" and sale == "https://www.bukowskis.com/en/lots":
            if datetime(2026, 12, 23, tzinfo=UTC) <= event < datetime(2026, 12, 29, tzinfo=UTC):
                return "published_closing"
            item = str(getattr(lot, "source_lot_id", "")).removeprefix(f"online-{event.date()}/")
            if (str(lot.lot_number) in _BUKOWSKIS_CLOSES.get(event.date().isoformat(), ())
                    and str(lot.lot_number) == item
                    and link.path.startswith(f"/en/lots/{lot.lot_number}-")):
                return "published_closing"
            if (event.date().isoformat() in {"2026-12-30", "2026-12-31", "2027-01-01"}
                    and re.fullmatch(r"[0-9]{7}", str(lot.lot_number))
                    and link.path.startswith(f"/en/lots/{lot.lot_number}-")):
                return "published_closing"
        elif lot.auction_house == "Bukowskis · themed online auctions":
            # Each item has its own clock in these online catalogs.
            # https://www.bukowskis.com/en/auctions/online/F914/lots
            # https://www.bukowskis.com/en/auctions/online/F959/lots
            # https://www.bukowskis.com/en/auctions/E1456/lots/1742880-emile-gilioli-composition-ii
            catalog = re.fullmatch(r"https://www\.bukowskis\.com/en/auctions/online/(F914|F959|E1456)/lots", sale)
            if (catalog and event.date() == datetime(2027, 1, 7 if catalog[1] == "E1456" else 6).date()
                    and re.fullmatch(r"[0-9]{7}", str(lot.lot_number))
                    and str(lot.lot_number) == str(getattr(lot, "source_lot_id", ""))
                    and link.path.startswith(f"/en/auctions/{catalog[1]}/lots/{lot.lot_number}-")):
                return "published_closing"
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
    elif source == "ArtBid":
        # The January 4 Books sale crosses midnight UTC. Each item's
        # date_end_lot already includes its position in the timed sale.
        if (sale, str(lot.source_lot_id), str(lot.lot_number), event, lot.lot_url) in {
            ("https://artbid.pt/en/auction/5185/books", "271581", "143", datetime(2027, 1, 5, 0, 11, tzinfo=UTC),
             "https://artbid.pt/en/lot/271581-guerreiro-e-monge-romance-historico"),
            ("https://artbid.pt/en/auction/5186/books", "271775", "1", datetime(2027, 1, 5, 22, tzinfo=UTC),
             "https://artbid.pt/en/lot/271775-mundo-portugues-imagens-de-uma-exposicao-historica-1940"),
            ("https://artbid.pt/en/auction/5186/books", "271811", "6", datetime(2027, 1, 5, 22, 2, 30, tzinfo=UTC),
             "https://artbid.pt/en/lot/271811-jose-de-guimaraes"),
            ("https://artbid.pt/en/auction/5186/books", "271719", "32", datetime(2027, 1, 5, 22, 15, 30, tzinfo=UTC),
             "https://artbid.pt/en/lot/271719-alvaro-cunhal-desenhos-da-prisao"),
            ("https://artbid.pt/en/auction/5186/books", "271795", "94", datetime(2027, 1, 5, 22, 46, 30, tzinfo=UTC),
             "https://artbid.pt/en/lot/271795-album-dos-desenhos-das-antiguidades"),
            ("https://artbid.pt/en/auction/5186/books", "271721", "111", datetime(2027, 1, 5, 22, 55, tzinfo=UTC),
             "https://artbid.pt/en/lot/271721-portas-ornamentadas"),
            ("https://artbid.pt/en/auction/5187/art-decoration", "271918", "65", datetime(2027, 1, 5, 23, 32, tzinfo=UTC),
             "https://artbid.pt/en/lot/271918-mapa-antigo-da-peninsula-iberica"),
            ("https://artbid.pt/en/auction/5187/art-decoration", "271943", "87", datetime(2027, 1, 5, 23, 43, tzinfo=UTC),
             "https://artbid.pt/en/lot/271943-mapa-de-portugal"),
            ("https://artbid.pt/en/auction/5189/art-decoration", "272085", "15", datetime(2027, 1, 6, 23, 7, tzinfo=UTC),
             "https://artbid.pt/en/lot/272085-cartaz-50-anos-de-carreira-de-amalia-rodrigues"),
        }:
            return "published_closing"
        match = re.fullmatch(r"https://artbid\.pt/en/auction/(\d+)/[a-z0-9-]+", sale)
        if (match and _ARTBID_DAYS.get(int(match[1])) == event.date().isoformat()
                and link.path.startswith(f"/en/lot/{lot.source_lot_id}-")):
            return "published_closing"
    elif source == "K Auction":
        # Premium 234 closes in five-minute blocks starting at 16:00 KST.
        if (sale == "https://www.k-auction.com/Auction/Premium/234"
                and link.path == f"/Auction/Premium/234/{lot.source_lot_id}"
                and datetime(2026, 12, 24, 7, tzinfo=UTC) <= event <= datetime(2026, 12, 24, 8, tzinfo=UTC)
                and not (event.minute % 5 or event.second or event.microsecond)):
            return "published_closing"
    elif source == "Fuji Arts":
        if sale != "https://www.fujiarts.com/japanese-print-auctions":
            return None
        if datetime(2026, 12, 23, 18, tzinfo=UTC) <= event <= datetime(2026, 12, 30, 19, 17, tzinfo=UTC):
            return "published_closing"
        printed = str(lot.lot_number)
        if lot.auction_house == "Fuji Arts" and str(getattr(lot, "source_lot_id", "")) == printed:
            if (_FUJI_HIROSHIGE_CLOSES.get(printed) == event
                    and link.path.startswith(f"/clearance-japanese-prints/2999/hiroshige/{printed}-")):
                return "published_closing"
            if (_FUJI_EDO_HIROSHIGE_CLOSES.get(printed) == event
                    and link.path.startswith(f"/edo-era-japanese-prints/hiroshige/{printed}-")):
                return "published_closing"
            if (_FUJI_HIROSHIGE_REPRINT_CLOSES.get(printed) == event
                    and link.path.startswith(f"/fine-woodblock-reprints/hiroshige/{printed}-")):
                return "published_closing"
            if (_FUJI_HIROSHIGE_KUNISADA_CLOSES.get(printed) == event
                    and link.path.startswith(f"/edo-era-japanese-prints/hiroshige-and-kunisada/{printed}-")):
                return "published_closing"
            if (_FUJI_IDO_CLOSES.get(printed) == event
                    and link.path.startswith(f"/contemporary-japanese-prints/masao-ido/{printed}-")):
                return "published_closing"
        # The later December 30 blocks use two different sequences of item IDs.
        if re.fullmatch(r"1232[89][0-9]{2}", printed) and f"/{printed}-" in link.path:
            item = int(printed)
            if 1232806 <= item <= 1232841 and event == datetime(2026, 12, 30, 19, 18, tzinfo=UTC) + timedelta(minutes=item - 1232806):
                return "published_closing"
            if 1232858 <= item <= 1232909 and event == datetime(2026, 12, 30, 19, 54, tzinfo=UTC) + timedelta(minutes=item - 1232858):
                return "published_closing"
        if re.fullmatch(r"123(?:29|30)[0-9]{2}", printed) and f"/{printed}-" in link.path:
            item = int(printed)
            for first, last, hour, minute in _FUJI_DEC_31:
                if first <= item <= last:
                    start = datetime(2026, 12, 31, hour, minute, tzinfo=UTC)
                    if event == start + timedelta(minutes=item - first):
                        return "published_closing"
    elif source == "Bruun Rasmussen":
        item = str(getattr(lot, "source_lot_id", ""))
        if (sale == "https://bruun-rasmussen.dk/m/auctions/1008754" and link.path == f"/m/lots/{item}"
                and _BRUUN_STAMPS.get(item) == (str(lot.lot_number), event)):
            return "published_closing"
        day = _BRUUN_JANUARY.get(sale)
        if (day and link.path.startswith("/m/lots/")
                and datetime(2027, 1, day, 18, tzinfo=UTC) <= event < datetime(2027, 1, day, 21, tzinfo=UTC)):
            return "published_closing"
    elif source == "Strauss & Co":
        if (sale == "https://www.straussart.co.za/auctions/details/552-11-jan-2027"
                and link.path.startswith("/auctions/lot/552-11-jan-2027/")
                and datetime(2027, 1, 12, 12, tzinfo=UTC) <= event < datetime(2027, 1, 12, 18, tzinfo=UTC)):
            return "published_closing"
    elif source == "EBTH":
        # Goldfish, January 7 at 7:46 PM EST. Preserve any later extension.
        if (sale == "https://www.ebth.com/sales/91054-passport-to-rare-finds"
                and str(lot.source_lot_id) == "14711698" and str(lot.lot_number) == "ITMGW21062"
                and lot.lot_url == "https://www.ebth.com/items/14711698-after-henri-matisse-offset-lithograph-goldfish"
                and event.date().isoformat() == "2027-01-08"):
            return "published_closing"
        # Artisan Wonders, January 6 at 7:33 PM EST. Keep a refreshed item clock if bidding extends.
        # https://www.ebth.com/items/14706894-alexander-calder-color-lithograph-for-derriere-le-miroir-1973
        if (sale == "https://www.ebth.com/sales/91052-artisan-wonders"
                and str(lot.source_lot_id) == "14706894" and str(lot.lot_number) == "ITMGV41702"
                and link.path.startswith("/items/14706894-") and event.date().isoformat() == "2027-01-07"):
            return "published_closing"
        match = re.fullmatch(r"https://www\.ebth\.com/sales/([0-9]{5})-[a-z0-9-]+", sale)
        if (match and (event.year, event.month) == (2027, 1) and _EBTH_JANUARY.get(int(match[1])) == event.day
                and link.path.startswith(f"/items/{getattr(lot, 'source_lot_id', '')}-")):
            return "published_closing"
        if (match and link.path.startswith("/items/") and (event.year, event.month) == (2026, 12)
                and _EBTH_DAYS.get(int(match[1])) == event.day):
            return "published_closing"
    elif source == "Gardner Galleries":
        match = re.fullmatch(r"https://www\.gardnergalleries\.com/auctions/([0-9]{3})-[a-z0-9-]+", sale)
        if match and link.path.startswith(f"/auctions/{match[1]}/lot/"):
            end = _GARDNER_ENDS.get(int(match[1]))
            if end and event == datetime(2027, *end, tzinfo=UTC):
                return "scheduled_close"
    elif source == "Heffel":
        # https://www.heffel.com/Auctions_E lists hourly anticipated closes.
        if (sale == "https://www.heffel.com/online" and link.path.lower().startswith("/online/lotdetails_e")
                and datetime(2027, 1, 28, 18, tzinfo=UTC) <= event <= datetime(2027, 1, 29, tzinfo=UTC)
                and not (event.minute or event.second or event.microsecond)):
            return "scheduled_close"
    elif source == "Clean Sweep Auctions":
        # https://cleansweepauctions.com/auction-rules — the item page's 12:45 AM EST
        # scheduled close can extend. The 8 PM initial-bid cutoff is not the close.
        session = {"Double Play Auction — Session 1": 7, "Double Play Auction — Session 2": 8}.get(
            getattr(lot, "sale_title", "")
        )
        if (session and event == datetime(2027, 1, session, 5, 45, tzinfo=UTC)
                and sale == "https://marketplace.cleansweepauctions.com/listview.cgi?listing_type=auction&sort_by=end"
                and re.fullmatch(r"/item-[0-9]+", link.path)
                and link.path == f"/item-{getattr(lot, 'source_lot_id', '')}"):
            return "scheduled_close"
    elif source == "Pristine Auction":
        match = re.fullmatch(r"https://www\.pristineauction\.com/auction/type/([a-z-]+)", sale)
        item = str(getattr(lot, "source_lot_id", ""))
        # Daily, December 29 at 8 PM MST. Bidding can extend past that time.
        # https://pristineauction.zendesk.com/hc/en-us/articles/22411572304919-Auction-Types
        if (match and match[1] == "daily" and event == datetime(2026, 12, 30, 3, tzinfo=UTC)
                and str(lot.lot_number) == item == "13735466" and link.path.startswith(f"/a{item}-")):
            return "scheduled_close"
        # Fine Art uses both plain and sale-qualified item IDs. The Thursday
        # soft close is 8 PM MST (03:00 UTC Friday). Item IDs are not positions.
        # https://pristineauction.zendesk.com/hc/en-us/articles/22411572304919-Auction-Types
        # https://www.pristineauction.com/a12427915-Still-Life-16x17-Custom-Framed-Lithograph-by-Marc-Chagall-Artova
        # https://www.pristineauction.com/a12257030-Nu-Bleu-I-LE-28x37-Custom-Framed-Lithograph-by-Henri-Matisse-Artova
        if match and match[1] == "fine-art":
            item = item.removeprefix(f"fine-art-{event - timedelta(days=1):%Y%m%d}/")
        # These auctions start their soft close at 8 PM MST on the prior local day.
        # https://www.pristineauction.com/auction/type/showcase
        if (match and (match[1], event) in {
                ("daily", datetime(2026, 12, 26, 3, tzinfo=UTC)),
                ("daily", datetime(2026, 12, 27, 3, tzinfo=UTC)),
                # https://www.pristineauction.com/a13302875-George-Rodrigue-Signed-Blue-Dog-975x12-Lithograph-PSA
                ("classic", datetime(2026, 12, 31, 3, tzinfo=UTC)),
                ("fine-art", datetime(2027, 1, 1, 3, tzinfo=UTC)),
                ("fine-art", datetime(2027, 1, 8, 3, tzinfo=UTC)),
                ("pop-culture", datetime(2027, 1, 2, 3, tzinfo=UTC)),
                ("showcase", datetime(2027, 1, 2, 3, tzinfo=UTC)),
                # https://www.pristineauction.com/auction/type/classic
                ("classic", datetime(2027, 1, 3, 3, tzinfo=UTC)),
        } and str(lot.lot_number).isdigit() and str(lot.lot_number) == item
                and link.path.startswith(f"/a{lot.lot_number}-")):
            return "scheduled_close"
        day = _PRISTINE_DAYS.get(match[1]) if match else None
        # Daily on Thursday and Classic on Saturday both close at 8 PM MST.
        if (match and (match[1], event.day) in {("daily", 25), ("classic", 27)}
                and str(lot.lot_number).isdigit() and link.path.startswith(f"/a{lot.lot_number}-")):
            day = event.day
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
    if lot.auction_house == "Setdart.com":
        return _setdart_call(lot, printed)
    if lot.auction_house == "Auktionshalle Cuxhaven":
        return _cuxhaven_call(lot, printed)
    if lot.auction_house == "Auktionshaus Franke":
        return _franke_timetable(lot, printed)
    if lot.source not in {"Bukowskis", "Dorotheum", "Fuji Arts", "Bruun Rasmussen", "Strauss & Co", "EBTH",
                          "Gardner Galleries", "Heffel", "Pristine Auction", "Goldin", "ArtBid", "K Auction",
                          "Clean Sweep Auctions"}:
        return None
    try:
        link = urlsplit(lot.lot_url or "")
        sale = urlsplit(lot.sale_url or "")
    except ValueError:
        return None
    if link.scheme != "https" or link.netloc != sale.netloc or not link.path.strip("/"):
        return None
    event = event.astimezone(UTC)
    if lot.source == lot.auction_house == "EBTH" and event.date() == datetime(2027, 1, 5).date():
        item = str(getattr(lot, "source_lot_id", ""))
        if (slot := _EBTH_JAN_5_UTC.get(item)) and link.path.startswith(f"/items/{item}-"):
            catalog, code, minute, second = slot
            if printed == code and lot.sale_url == f"https://www.ebth.com/sales/{catalog}":
                if event == datetime(2027, 1, 5, 0, minute, tzinfo=UTC):
                    event = event.replace(second=second)
                return {"kind": "published_closing", "at": event.isoformat(),
                        "lot_number": printed, "source_url": lot.lot_url}
    if (lot.source == "Fuji Arts" and lot.auction_house == "Fuji Arts"
            and lot.sale_url == "https://www.fujiarts.com/japanese-print-auctions"
            and str(getattr(lot, "source_lot_id", "")) == printed
            and _FUJI_CLOSED_EARLY.get(printed) == (event, lot.lot_url)):
        return {"kind": "unavailable", "closed_early": True}
    if kind := _timed_kind(lot, event, link):
        if lot.source == "Bukowskis" and printed == str(getattr(lot, "source_lot_id", "")):
            if (lot.sale_url == "https://www.bukowskis.com/en/lots"
                    and _BUKOWSKIS_UNCONFIRMED.get(printed) == (lot.lot_url, event)):
                return {"kind": "unavailable"}
            if final := _BUKOWSKIS_FINAL.get(printed):
                url, original, closed = final
                theme = re.search(r"/auctions/([A-Z][0-9]+)/lots/", url)
                sale = (f"https://www.bukowskis.com/en/auctions/online/{theme[1]}/lots"
                        if theme else "https://www.bukowskis.com/en/lots")
                if lot.sale_url == sale and lot.lot_url == url and event == original:
                    return {"kind": kind, "at": closed.isoformat(), "final_close": True,
                            "lot_number": printed, "source_url": url}
        if artbid_renumbered(lot):
            return {"kind": kind, "at": "2026-12-28T23:18:30+00:00", "final_close": True,
                    "lot_number": printed, "source_url": lot.lot_url}
        if (lot.source == "ArtBid"
                and (final := _ARTBID_FINAL.get(lot.sale_url, {}).get(str(lot.source_lot_id)))):
            number, original, closed = final
            # _timed_kind already checked the exact date for this catalog.
            if printed == number and event.time().isoformat() == original:
                return {"kind": kind, "at": f"{event.date()}T{closed}+00:00", "final_close": True,
                        "lot_number": printed, "source_url": lot.lot_url}
        if lot.source == "Dorotheum" and lot.sale_url == "https://www.dorotheum.com/en/a/127669":
            item = str(getattr(lot, "source_lot_id", ""))
            minute = _DOROTHEUM_127669_FINAL.get((item, printed, event.minute))
            if (minute is not None and event == datetime(2026, 12, 30, 16, event.minute, tzinfo=UTC)
                    and lot.lot_url.rstrip("/") == f"https://www.dorotheum.com/en/l/{item}"):
                return {"kind": kind, "at": event.replace(minute=minute).isoformat(), "final_close": True,
                        "lot_number": printed, "source_url": lot.lot_url}
        # The Linz print catalog lists staggered closes. Some observations
        # recorded the sale opening instead of the time on the item page.
        if (lot.source == "Dorotheum" and lot.sale_url == "https://www.dorotheum.com/en/a/128185"
                and event == datetime(2027, 1, 5, 13, tzinfo=UTC) and re.fullmatch(r"[1-9][0-9]{1,2}", printed)):
            number = int(printed)
            item = str(10453753 + 3 * number)
            if (15 <= number <= 133 and number != 121 and str(getattr(lot, "source_lot_id", "")) == item
                    and link.path.rstrip("/") == f"/en/l/{item}"):
                event += timedelta(minutes=number // 3)
        if lot.source == "EBTH":
            item = str(getattr(lot, "source_lot_id", ""))
            utc_day = event.date().isoformat()
            final = _EBTH_FINAL_BY_DAY.get(utc_day, {}).get(item)
            if final and link.path.startswith(f"/items/{item}-"):
                catalog, code, original, closed = final
                if (printed == code and lot.sale_url == f"https://www.ebth.com/sales/{catalog}"
                        and event.isoformat() == f"{utc_day}T{original}+00:00"):
                    return {"kind": kind, "at": f"{utc_day}T{closed}+00:00", "final_close": True,
                            "lot_number": printed, "source_url": lot.lot_url}
            slot = _EBTH_SECONDS.get(item)
            if slot and event.timestamp() == slot[0] and link.path.startswith(f"/items/{item}-"):
                event += timedelta(seconds=slot[1])
        return {"kind": kind, "at": event.isoformat(), "lot_number": printed, "source_url": lot.lot_url}
    return None
