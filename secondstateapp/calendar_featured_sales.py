"""Calendar sale selections backed by verified provider lot identities."""

import json
from collections import defaultdict
from datetime import datetime, timezone
from functools import cached_property
from pathlib import Path


class FeaturedSale:
    def __init__(self, start, title, url, manifest):
        self.start = start
        self.title = title
        self.url = url
        self.manifest = manifest

    @cached_property
    def lots(self):
        rows = json.loads(self.manifest.read_text(encoding="utf-8"))
        return {(row["source"], row["source_lot_id"]): row for row in rows}

    def lot(self, source, identity, event_at):
        if event_at == self.start:
            return self.lots.get((source, identity))
        return None

    def catalog_filter(self):
        from django.db.models import Q

        by_source = defaultdict(list)
        for source, identity in self.lots:
            by_source[source].append(identity)
        matches = Q(pk__in=[])
        for source, identities in by_source.items():
            matches |= Q(source=source, source_lot_id__in=identities)
        return Q(event_at=self.start) & matches

    def sale_for(self, lot, *, identity=None):
        if self.lot(lot.source, lot.source_lot_id, lot.event_at):
            return {"identity": identity or self.url, "catalog_url": self.url, "title": self.title}
        return None


# The December 5 selection includes the verified print lots in this mixed-media sale.
SOULIS = FeaturedSale(
    datetime(2026, 12, 5, 18, 30, tzinfo=timezone.utc),
    "Selections From the Estate of John Adair, Session Number Ten",
    "https://us.bidspirit.com/ui/catalog/auction/soulisauctions/83143/1?lang=en",
    Path(__file__).with_name("data") / "soulis_83143.json",
)

SIMPSON = FeaturedSale(
    datetime(2026, 12, 5, 15, tzinfo=timezone.utc),
    "Winter Auction",
    "https://www.simpsongalleries.com/auction-catalog/winter-auction_EFURDZI7JH",
    Path(__file__).with_name("data") / "simpson_winter_20261205.json",
)

CAZA = FeaturedSale(
    datetime(2026, 12, 8, 15, tzinfo=timezone.utc),
    "December 2026: Fine + Decorative Art",
    "https://www.invaluable.com/catalog/RBZ4P1G6CQ",
    Path(__file__).with_name("data") / "caza_prints_20261208.json",
)

JESCHKE = FeaturedSale(
    datetime(2026, 12, 12, 10, tzinfo=timezone.utc),
    "Modern and Contemporary Art - Auction 162",
    "https://www.invaluable.com/catalog/fr1ccb76vg",
    Path(__file__).with_name("data") / "jeschke_prints_20261212.json",
)
