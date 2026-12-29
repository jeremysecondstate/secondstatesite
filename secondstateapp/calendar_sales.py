"""Verified sale times and catalog identities for the Calendar."""

import json
import re
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .calendar_closing_times_2026 import corrected_lot_close
from . import calendar_cuxhaven_378 as cuxhaven
from . import calendar_hess_jubilee as jubilee
from .calendar_linked_sales import _drouot_catalog
from .calendar_sessions_2026 import SESSION_TIMES, corrected_session_time, drouot_url_matches


# Invaluable search captures for all 196 watched lots in catalog 821739
# agree on dateTimeUTCUnix=1794164400 (2026-11-08 19:00 UTC). Their
# different endTimeUTCUnix values were imported as event_at. Without this
# sale identity, each closing time becomes a separate Calendar auction.
# Scope this evidence to the verified house, catalog and day; do not infer
# that arbitrary same-house lots or reused photographs belong to one sale.
_ALYES_START = datetime(2026, 11, 8, 19, tzinfo=timezone.utc)
_ALYES_IMAGE = re.compile(r"/housePhotos/Alyes/39/821739/H21147-[A-Za-z0-9_-]+\.jpg")


def _load_timed_catalogs():
    rules = defaultdict(list)
    path = Path(__file__).with_name("data") / "timed_auction_catalogs.json"
    for row in json.loads(path.read_text(encoding="utf-8")):
        start = datetime.fromisoformat(row["first_closing"])
        day = start.astimezone(ZoneInfo("America/Los_Angeles")).date()
        rules[(row["auction_house"].casefold(), day)].append({
            **row, "starts_at": start, "identity": "sale:" + row["catalog_url"],
        })
    return dict(rules)


_TIMED_CATALOGS = _load_timed_catalogs()


def verified_timed_catalog(lot):
    """Match the house and Pacific sale day plus a provider catalog or catalog photo."""
    event = getattr(lot, "event_at", None)
    if (getattr(lot, "source", "") != "Invaluable" or not isinstance(event, datetime)
            or event.utcoffset() is None or getattr(lot, "is_all_day", False)):
        return None
    house = " ".join(lot.auction_house.split()).casefold()
    candidates = _TIMED_CATALOGS.get((house, event.astimezone(ZoneInfo("America/Los_Angeles")).date()))
    if not candidates:
        return None
    number = str(getattr(lot, "lot_number", ""))
    if not re.fullmatch(r"[0-9]+[A-Za-z]?", number):
        return None
    try:
        link = urlsplit(getattr(lot, "lot_url", "") or "")
        if (link.scheme != "https" or link.netloc not in {"www.invaluable.com", "invaluable.com"}
                or not re.fullmatch(rf"/auction-lot/[^/]+-(?i:{number})-c-[a-fA-F0-9]{{10}}/?", link.path)):
            return None
        sale_url = getattr(lot, "sale_url", "")
        if sale_url:
            sale = urlsplit(sale_url)
            if sale.scheme != "https" or sale.netloc not in {"www.invaluable.com", "invaluable.com"}:
                return None
            ref = re.fullmatch(r"/(?:catalog/|auction-catalog/[^/]+_)([a-zA-Z0-9]{10})/?", sale.path)
            if ref:
                return next((c for c in candidates if c["catalog_url"].endswith("/" + ref[1].lower())), None)
        else:
            photo = urlsplit(getattr(lot, "image_url", "") or "")
            if photo.scheme == "https" and photo.netloc == "image.invaluable.com":
                for catalog in candidates:
                    if re.fullmatch(re.escape(catalog["photo_prefix"]) + r"-[A-Za-z0-9_-]+\.(?i:jpg)", photo.path):
                        return catalog
    except ValueError:
        return None
    return None


def calendar_event_at(event_at, *, source, auction_house, sale_url, is_all_day, source_lot_id="", lot_number="",
                      lot_url="", image_url="", observed_at=None):
    if source == auction_house == cuxhaven.HOUSE and sale_url == cuxhaven.SALE and not is_all_day:
        times = cuxhaven.listing_times(source_lot_id, lot_number, lot_url)
        if times and event_at == times[0]:
            return times[1]
    # A refresh of the original listing must not undo the verified postponement.
    if (event_at == jubilee.ORIGINAL and not is_all_day and source == "Invaluable"
            and auction_house == "Hess Fine Art" and sale_url == jubilee.CATALOG
            and jubilee.matches_listing(source_lot_id, lot_number, lot_url)):
        return jubilee.RESCHEDULED
    # Drouot catalog 188631 supplied 03:00 CET. Templum publishes 15:00
    # in Barcelona for this live sale, also confirmed by the Invaluable lots.
    # https://templumauctions.com/auction/312-gran-subasta-de-es/
    if (
        event_at == datetime(2026, 12, 3, 2, tzinfo=timezone.utc)
        and not is_all_day
        and source == "Drouot"
        and auction_house == "Templum Fine art Auction"
        and drouot_url_matches(sale_url, "v", "188631")
    ):
        return datetime(2026, 12, 3, 14, tzinfo=timezone.utc)
    event_at = corrected_lot_close(
        event_at, source=source, auction_house=auction_house, sale_url=sale_url, is_all_day=is_all_day,
        source_lot_id=source_lot_id, lot_number=lot_number, lot_url=lot_url, image_url=image_url, observed_at=observed_at,
    )
    return corrected_session_time(
        event_at, source=source, auction_house=auction_house, sale_url=sale_url,
        is_all_day=is_all_day, source_lot_id=source_lot_id, lot_number=lot_number,
        lot_url=lot_url, image_url=image_url,
    )


_COMBINED_STARTS = {
    (rule.house, rule.drouot_catalog): {rule.reported, rule.published}
    for rule in SESSION_TIMES if rule.reported_by == "Drouot" and rule.lot_numbers is not None
}
# The catalogs list a 09:30 opening and a 14:00 resumption in France.
# https://drouot.com/fr/v/188620
# https://drouot.com/fr/v/188560
_COMBINED_STARTS.update({
    ("Prado Falque Enchères", "188620"): {
        datetime(2026, 12, 6, 8, 30, tzinfo=timezone.utc), datetime(2026, 12, 6, 13, tzinfo=timezone.utc),
    },
    ("Martinie Enchères", "188560"): {
        datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc), datetime(2026, 12, 10, 13, tzinfo=timezone.utc),
    },
})


def combined_catalog_starts(lots):
    """Return both represented starts when one Drouot catalog covers two sessions."""
    first = lots[0]
    if first.source != "Drouot" or not first.sale_url or len(lots) < 2:
        return ()
    starts = _COMBINED_STARTS.get((first.auction_house, _drouot_catalog(first)))
    if starts and all(not lot.is_all_day and lot.source == first.source and lot.auction_house == first.auction_house
                      for lot in lots):
        by_time = {lot.event_at: lot for lot in lots}
        if by_time.keys() == starts:
            return tuple(by_time[start] for start in sorted(by_time))
    return ()


def verified_sale(lot):
    """Return presentation metadata only for a corroborated catalog."""
    timed_catalog = verified_timed_catalog(lot)
    if timed_catalog:
        return timed_catalog
    if (lot.sale_url or lot.source != "Invaluable"
            or " ".join(lot.auction_house.split()).casefold() != "alyes auctions"
            or not lot.event_at or lot.event_at.tzinfo is None or lot.is_all_day):
        return None
    if lot.event_at.astimezone(ZoneInfo("America/Los_Angeles")).date() != date(2026, 11, 8):
        return None
    try:
        image = urlsplit(lot.image_url)
        link = urlsplit(lot.lot_url)
        if (image.scheme != "https" or image.netloc != "image.invaluable.com"
                or not _ALYES_IMAGE.fullmatch(image.path)
                or link.scheme != "https" or link.netloc not in {"www.invaluable.com", "invaluable.com"}
                or not re.fullmatch(r"/auction-lot/[^/]+-\d+-c-[a-f0-9]+/?", link.path)):
            return None
    except ValueError:
        return None
    return {"identity": "invaluable:821739", "starts_at": _ALYES_START}
