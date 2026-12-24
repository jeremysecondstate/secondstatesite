"""Verified session order for live auctions and scheduled closes for timed sales."""

from collections import defaultdict
from datetime import datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from .calendar_linked_sales import invaluable_catalog_matches
from .calendar_sessions_2026 import drouot_url_matches


_PACIFIC = ZoneInfo("America/Los_Angeles")


def _numbers(order):
    """Expand consecutive runs in place. Preserve skips, inserts and non-numeric order."""
    for item in order.split():
        if ".." in item:
            first, last = map(int, item.split(".."))
            yield from map(str, range(first, last + 1))
        else:
            yield item.upper()


# The final day restarts at 6000. The five-day catalog includes four earlier
# sessions, so the position in the combined catalog is not an arrival offset.
_HANNAMS = ("https://www.easyliveauction.com/catalogue/30d3e9373825d7faf3989a782288fc37/"
            "0af8d24542e81eb9357e7ef448a6646f/fine-antiques-oriental-works-of-art-auction")
_DOYLE = "https://doyle.com/auction/search?au=9281"
_DIRECT = (
    ("Easy Live Auction", {"house": "Hannam's Auctioneers", "catalog": _HANNAMS,
                           "start": "2027-01-08T09:30:00Z", "url": _HANNAMS + "/?currentPage=66",
                           "order": "6000..6999"}),
    ("Doyle", {"house": "Doyle", "catalog": _DOYLE, "start": "2027-01-13T15:00:00Z",
               "url": "https://doyle.com/auction/search/?au=9281", "order": "1..120 122..315 315A 316..339"}),
)


def _catalogs():
    for source in ("Invaluable", "Drouot"):
        path = Path(__file__).with_name("data") / f"{source.lower()}_running_orders.json"
        for row in json.loads(path.read_text(encoding="utf-8")):
            if block := row.get("resumption"):
                # Giraudeau also lists the afternoon lots under the morning opening.
                yield source, {**row, **block, "listed_at": row["start"]}
            yield source, row
    yield from _DIRECT


@lru_cache(maxsize=1)
def _rules():
    index = defaultdict(list)
    for source, row in _catalogs():
        positions = {}
        for position, number in enumerate(_numbers(row.get("order", ""))):
            # Do not assign either position when a catalog reuses a number.
            positions[number] = position if number not in positions else None
        # Drouot ONLINE items with a bidEndDate already have a published
        # close. A UTC calendar day only bounds the match, never an offset.
        if "closing_day_utc" in row:
            if source != "Drouot" or not row.get("timed") or positions or "start" in row:
                raise ValueError("A closing day alone requires individual Drouot item clocks")
            start = datetime.fromisoformat(row["closing_day_utc"] + "T00:00:00Z")
        else:
            start = datetime.fromisoformat(row["start"])
        index[source, row["house"]].append((row, start, positions))
    return dict(index)


def _matches(lot, rule):
    if lot.source in ("Doyle", "Easy Live Auction"):
        return lot.sale_url.rstrip("/") == rule["catalog"]
    if lot.source == "Drouot":
        return (drouot_url_matches(lot.sale_url, "v", rule["catalog"])
                and str(lot.source_lot_id).isdigit()
                and drouot_url_matches(lot.lot_url, "l", str(lot.source_lot_id)))
    return (invaluable_catalog_matches(lot, catalog_ref=rule["catalog"], photo_prefix=rule["photo_prefix"])
            and re.fullmatch(r"https://(?:www\.)?invaluable\.com/auction-lot/[^/]+-"
                             + re.escape(str(lot.lot_number)) + r"-c-[a-f0-9]{10}/?", lot.lot_url, re.I))


def _session(lot, *, timed):
    event = lot.event_at
    if (lot.is_all_day or not event or event.utcoffset() is None
            or getattr(lot, "source", "") not in ("Invaluable", "Drouot", "Easy Live Auction", "Doyle")):
        return None
    for rule, start, positions in _rules().get((lot.source, lot.auction_house), ()):
        if bool(rule.get("timed")) != timed:
            continue
        if "listed_at" in rule:
            if (str(lot.lot_number).upper() not in positions
                    or event not in (start, datetime.fromisoformat(rule["listed_at"]))):
                continue
        elif timed:
            if not start <= event < start + timedelta(days=1):
                continue
        elif event != start:
            # Four older Nadeau observations have a different listing time.
            # The same catalog photos and numbered links confirm the 10 AM EST session.
            if not (rule["catalog"] == "TSTJXGRUOM" and not lot.sale_url and event == start + timedelta(hours=2)):
                continue
        if _matches(lot, rule):
            return rule, start, positions
    return None


def running_order_estimate(lot):
    session = _session(lot, timed=False)
    if not session:
        return None
    rule, start, positions = session
    number = str(lot.lot_number)
    index = positions.get(number.upper())
    if index is None or str(lot.source_lot_id) in rule.get("exclude_ids", ()):
        return {"kind": "unavailable"}
    first = next(iter(positions))
    pace = rule.get("pace", 60)
    speed = f"{pace} lots per hour" if "pace" in rule else "one minute per lot"
    window = {}
    if "pace_min" in rule:
        window = {"min_lots_per_hour": rule["pace_min"], "max_lots_per_hour": rule["pace_max"]}
        speed = f"{rule['pace_min']}–{rule['pace_max']} lots per hour"
    return {
        "kind": "catalog_estimate", "session_start_at": start.isoformat(), "lot_number": number,
        "first_lot": first, "preceding_lots": index, "lots_per_hour": pace, **window,
        "source_url": rule["url"],
        "basis": f"Lot {index + 1} in the session starting with lot {first}, at {speed}. Actual pace varies.",
    }


def scheduled_catalog_close(lot):
    session = _session(lot, timed=True)
    if not session:
        return None
    rule, start, positions = session
    number = str(lot.lot_number)
    at = lot.event_at
    # A withdrawn listing can retain its original clock even after the
    # auctioneer has removed it from a timed sale.
    if str(lot.source_lot_id) in rule.get("exclude_ids", ()):
        return {"kind": "unavailable"}
    if positions:
        index = positions.get(number.upper())
        if index is None:
            return {"kind": "unavailable"}
        # A timed catalog can be re-sequenced when entries are withdrawn.
        # Only a verified full sequence supplies a time in place of an older
        # listing. Never add an offset to the saved lot clock.
        close = start + timedelta(seconds=rule["interval_seconds"] * index)
        if at != close and (rule["catalog"] == "7RK6166K95" or at == start):
            at = close
        if at.astimezone(_PACIFIC).date() != lot.event_at.astimezone(_PACIFIC).date():
            return None
    return {"kind": "published_closing", "at": at.isoformat(),
            "lot_number": number, "source_url": lot.lot_url}
