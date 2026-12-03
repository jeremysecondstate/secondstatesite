"""Verified source identities and official links for the complete Prints Unlimited sale."""

import json
from collections import defaultdict
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from django.db.models import Q


SALE_START = datetime(2026, 12, 3, 16, tzinfo=timezone.utc)
SALE_URL = "https://www.ragoarts.com/auctions/2026/12/prints-unlimited"
MANIFEST = Path(__file__).with_name("data") / "rago_prints_unlimited_20261203.json"


@lru_cache(maxsize=1)
def _lots():
    records = json.loads(MANIFEST.read_text(encoding="utf-8"))
    return {(row["source"], row["source_lot_id"]): row for row in records}


def rago_lot(source, source_lot_id, event_at):
    if event_at == SALE_START:
        return _lots().get((source, source_lot_id))
    return None


def rago_catalog_filter():
    by_source = defaultdict(list)
    for source, identity in _lots():
        by_source[source].append(identity)
    matches = Q(pk__in=[])
    for source, identities in by_source.items():
        matches |= Q(source=source, source_lot_id__in=identities)
    return Q(event_at=SALE_START) & matches


def rago_sale(lot):
    if rago_lot(lot.source, lot.source_lot_id, lot.event_at):
        return {"identity": SALE_URL, "catalog_url": SALE_URL, "title": "Prints Unlimited"}
    return None
