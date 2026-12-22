"""One artist rule for Calendar summaries, day views and worker receipts."""

from contextvars import ContextVar
from functools import lru_cache

from django.db.models import Q

from catalogapp.calendar_credit_evidence import SHORT_CREDITS
from catalogapp.tracked_artists import calendar_artist_keys, is_calendar_artist
from .models import AuctionWatchLot


_request_roster = ContextVar("calendar_roster", default=None)


def calendar_roster_scope(get_response):
    """Share one lazy roster snapshot across filtering, labels and counts."""
    def middleware(request):
        if not request.path_info.startswith("/calendar/"):
            return get_response(request)
        token = _request_roster.set(lru_cache(maxsize=1)(calendar_artist_keys))
        try:
            return get_response(request)
        finally:
            _request_roster.reset(token)
    return middleware


def calendar_roster_keys():
    """Only the published Markdown roster determines placement, including after Track artist."""
    return (_request_roster.get() or calendar_artist_keys)()


def calendar_tracked_credit():
    roster = calendar_roster_keys()

    @lru_cache(maxsize=None)
    def tracked(credit, watch="", *, source="", source_lot_id=""):
        return is_calendar_artist(credit, watch, roster, source=source, source_lot_id=source_lot_id)

    return tracked


def is_regular_catalog_lot(lot, tracked):
    return bool(lot.superseded_by_id is None and lot.event_at
                and tracked(lot.artist, lot.artist_watchlist_name, source=lot.source, source_lot_id=lot.source_lot_id))


def calendar_survivors(day_bounds=None):
    lots = AuctionWatchLot.objects.filter(superseded_by__isnull=True, event_at__isnull=False)
    if day_bounds:
        lots = lots.filter(event_at__gte=day_bounds[0], event_at__lt=day_bounds[1])
    return lots


def regular_catalog_artist_filter(request, *, day_bounds=None):
    if hasattr(request, "_calendar_artist_filter"):
        return request._calendar_artist_filter
    # Match distinct credits once. A verified abbreviated collaboration needs
    # its exact pair, so a stale label on a different row cannot qualify it.
    pairs = calendar_survivors(day_bounds).order_by().values_list("artist", "artist_watchlist_name").distinct()
    tracked = calendar_tracked_credit()
    direct = set()
    qualified = []
    unmatched = set()
    for credit, watch in pairs:
        if tracked(credit):
            direct.add(credit)
        elif watch and tracked(credit, watch):
            qualified.append((credit, watch))
        else:
            unmatched.add(credit)
    result = Q(artist__in=direct)
    for credit, watch in qualified:
        result |= Q(artist=credit, artist_watchlist_name=watch)
    # Never add the surname to the global set of eligible credits.
    for source, credit, artist, identities in SHORT_CREDITS:
        if credit in unmatched and tracked(artist):
            result |= Q(source=source, source_lot_id__in=identities, artist=credit)
    if not day_bounds:
        request._calendar_artist_filter = result
    return result


def clear_regular_random_flags(regular_ids):
    """Retire saved membership on these physical lots, including merged source copies."""
    affected = set(regular_ids)
    pending = affected
    while pending:
        children = AuctionWatchLot.objects.filter(superseded_by_id__in=pending).order_by().values_list("pk", flat=True)
        pending = set(children) - affected
        affected.update(pending)
    if affected:
        AuctionWatchLot.objects.filter(pk__in=affected, random_lot=True).update(random_lot=False)
