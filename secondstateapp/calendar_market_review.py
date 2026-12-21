"""Market review evidence is valid for a specific set of catalog and venue facts."""

from datetime import date
from hashlib import sha256
import json
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.utils import timezone

from .calendar_market_evidence import has_sold_market, object_artist, resale_auction_houses
from .models import AuctionLotMarketReview


FIRST_REVIEW_DAY = date(2026, 11, 20)
RECHECK_START_DAY = date(2026, 11, 21)
CATALOG_FIELDS = (
    "id", "source", "source_lot_id", "artist", "artist_watchlist_name", "title", "medium",
    "auction_house", "location", "sale_title", "lot_number", "lot_url", "sale_url",
    "event_at", "is_all_day", "currency", "estimate_low", "estimate_high",
)


def review_fingerprint(lot, attribution, country, region):
    facts = [getattr(lot, name) for name in CATALOG_FIELDS]
    facts.extend((attribution, country, region))
    encoded = json.dumps(facts, cls=DjangoJSONEncoder, ensure_ascii=False, separators=(",", ":"))
    return sha256(encoded.encode("utf-8")).hexdigest()


def missing_mismatch_evidence(lot, status, sources):
    if status != AuctionLotMarketReview.Status.MISMATCH:
        return None
    zone = ZoneInfo(settings.CALENDAR_TIME_ZONE)
    today = timezone.localdate(timezone=zone)
    offered = lot.event_at.astimezone(zone).date() if lot.event_at else today
    if not isinstance(sources, list) or not has_sold_market(sources, min(today, offered)):
        return ("cited artist signature or historical exception and two distinct prior sold comparisons "
                "by that artist, including one in the proposed market")
    if offered >= RECHECK_START_DAY and not resale_auction_houses(sources):
        return "a cited resale venue labeled 'Resale auction house · House name · City, Country'"
    return None


def review_is_current(lot, review, fingerprint):
    return bool(review and review.fingerprint == fingerprint
                and not missing_mismatch_evidence(lot, review.status, review.sources))


def saved_review_details(lot, review, fingerprint):
    return {
        "current": review_is_current(lot, review, fingerprint), "status": review.status,
        "reason": review.reason, "sale_market": review.sale_market, "stronger_market": review.stronger_market,
        "sources": review.sources, "reviewed_at": review.reviewed_at,
    }


def market_review_fields(lot, row):
    review = getattr(lot, "market_review", None)
    if not review or not review_is_current(lot, review, review_fingerprint(
        lot, row["attribution_label"], row["sale_country"], row["sale_region"],
    )):
        return {"market_review_status": "unreviewed", "market_mismatch": None}
    finding = None
    if review.status == AuctionLotMarketReview.Status.MISMATCH:
        finding = {
            "sale_market": review.sale_market, "stronger_market": review.stronger_market,
            "reason": review.reason, "sources": review.sources, "reviewed_at": review.reviewed_at.isoformat(),
            "resale_auction_houses": resale_auction_houses(review.sources),
        }
    fields = {"market_review_status": review.status, "market_mismatch": finding}
    # A researched sheet can be a small signed edition even when the market case failed.
    if not finding:
        objects = [
            source for source in review.sources if isinstance(source, dict) and object_artist(source)
            and any("edition_size" in (source.get(key) or {}) for key in ("artist_signature", "historical_exception"))
        ]
        if objects:
            fields["market_object_sources"] = objects
    return fields
