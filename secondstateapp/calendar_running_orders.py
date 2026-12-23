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


@lru_cache(maxsize=1)
def _rules():
    index = defaultdict(list)
    for source in ("Invaluable", "Drouot"):
        path = Path(__file__).with_name("data") / f"{source.lower()}_running_orders.json"
        for row in json.loads(path.read_text(encoding="utf-8")):
            numbers = list(_numbers(row.get("order", "")))
            positions = {}
            for position, number in enumerate(numbers):
                # Do not assign either position when a catalog reuses a number.
                positions[number] = position if number not in positions else None
            start = datetime.fromisoformat(row["start"])
            index[source, row["house"]].append((row, start, positions))
    return dict(index)


def _matches(lot, rule):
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
            or getattr(lot, "source", "") not in ("Invaluable", "Drouot")):
        return None
    for rule, start, positions in _rules().get((lot.source, lot.auction_house), ()):
        if bool(rule.get("timed")) != timed:
            continue
        if timed:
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
