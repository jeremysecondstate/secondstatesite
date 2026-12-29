from __future__ import annotations

import calendar as month_calendar
import hashlib
import json
import math
import os
import re
import secrets
import unicodedata
from collections import defaultdict
from copy import copy
from datetime import date, datetime, time, timedelta, timezone as datetime_timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import unquote, urlencode, urlparse
from zoneinfo import ZoneInfo

from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import RequestDataTooBig, ValidationError
from django.core.cache.backends.locmem import LocMemCache
from django.core.paginator import EmptyPage, Paginator
from django.core.validators import URLValidator
from django.db import connection, transaction
from django.db.models import Count, F, Max, Q
from django.db.models.functions import TruncDate
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.cache import never_cache
from django.views.decorators.gzip import gzip_page
from django.views.decorators.http import require_http_methods, require_POST

from catalogapp.artprice_artist_links import artist_identity_key
from catalogapp.bookmark_watchlist import DEFAULT_ALLOWED_DOMAINS
from catalogapp.calendar_credit_evidence import verified_artist
from catalogapp.tracked_artists import (
    CALENDAR_ROSTER, expand_calendar_credit, is_calendar_artist, is_tracked_credit,
    separate_after_credit, trackable_artist_name,
)

from .artprice_image_store import saved_artprice_image_url, store_saved_artprice_image
from .artprice_max_bid import (
    VISUAL_LOT_URL_PREFIX, ArtpriceAnalysisError, _artprice_image_url, _artprice_lot_url,
    analyze_artprice_comparables, artprice_html_comparables, artprice_sale_identity,
    is_saved_artprice_image_url, merge_artprice_sources,
)
from .artprice_research_links import artprice_research_links, group_visual_links
from .artprice_saved_page import (
    MAX_ARTPRICE_HTML_BYTES, _safe_member_name, read_artprice_companion_images, read_artprice_saved_page,
    visual_sales_without_photos,
)
from .artist_research_registry import ArtistResearchRegistry, artist_liveart_url, artist_research_urls
from .auction_email import (
    AuctionEmailConfigurationError,
    compose_auction_email,
    configuration_warnings,
    recipient_choices,
    sanitize_delivery_failure,
    send_auction_email,
    validate_sending_configuration,
)
from .bid_board_snapshot import saved_board_summary, uses_max_bid_label
from .calendar_arrival import published_lot_arrival, sale_arrival_estimate, sale_numbering_baseline
from .calendar_catalog_scope import (
    calendar_label_keys, calendar_roster_keys, calendar_survivors, calendar_tracked_credit,
    clear_regular_random_flags, is_regular_catalog_lot, regular_catalog_artist_filter,
)
from .calendar_december_sessions import published_december_session
from .calendar_discoveries import LIMITED_EDITION_MAX, PICK_ORDER, discovery_match
from . import calendar_wright
from .calendar_featured_sales import CAZA, JESCHKE, SIMPSON, SOULIS
from .calendar_house_bid_links import verified_heffel_lot_url, verified_house_bid_links
from .calendar_invaluable_photos import catalog_photo, replacement_photo
from .calendar_linked_sales import LinkedCatalogs, _drouot_catalog, published_invaluable_link
from .calendar_lot_numbers import calendar_lot_number
from .calendar_rago import RAGO
from .calendar_market_evidence import resale_auction_houses
from .calendar_market_review import (
    CATALOG_FIELDS, FIRST_REVIEW_DAY, market_review_fields, review_fingerprint, saved_review_details,
)
from .calendar_published_catalogs import published_catalog
from .calendar_sales import calendar_event_at, combined_catalog_starts, verified_sale, verified_timed_catalog
from .calendar_images import (
    RetiredPhoto,
    bukowskis_photo_matches,
    clipboard_png,
    is_saved_calendar_image_url,
    prepare_saved_calendar_image,
    read_auction_photo,
    store_saved_calendar_image,
)
from .currency import convert_to_usd
from .discovery_reviews import LABELS as DISCOVERY_LABELS, current_review, discovery_state, evidence_fingerprint
from .liveart_artist import liveart_artist_names_match, liveart_artist_search_name
from .liveart_client import LiveArtAPIError, LiveArtClient, LiveArtConfigurationError
from .liveart_manual import MAX_MANUAL_SALES, find_existing_sale, is_manual_web, normalize_manual_entry, retained_manual_candidates
from .liveart_resale import artwork_matches, artwork_search_title, build_scenarios_with_sources, is_prints_and_multiples, manual_review_eligible, normalize_candidate, resale_candidate_selectable, safe_artwork_reference
from .liveart_search import PRINTS_AND_MULTIPLES_CATEGORY_ID, PRINTS_AND_MULTIPLES_LABEL, merge_search_lots, parse_search_terms, search_query_limits
from .lot_presentation import artist_attribution_label, artist_display_name, artist_sort_key, clean_display_text
from .oliver_houses import is_oliver_house, oliver_house_names, oliver_lot_house
from .research_queue import selected_queue_state
from .resale_research import resale_summary
from .sale_geography import sale_geography
from .models import (
    AuctionEmailBatch,
    AuctionEmailBatchItem,
    AuctionLotMarketReview,
    AuctionMaxBidAnalysis,
    AuctionWatchArtist,
    AuctionWatchLot,
    LiveArtResaleAnalysis,
)


MAX_SYNC_LOTS = 1000
MAX_SYNC_BYTES = 2_000_000
RANDOM_LOTS_CREATE_MODE = "random_lots_create_only"
RANDOM_LOTS_BATCH = 100
DISCOVERY_FOCUSES = ("all", "picks", "mismatch", "limited", *DISCOVERY_LABELS)
UNKNOWN_ARTIST_LABELS = {
    "unknown", "unknown artist", "anonymous", "anonymous artist", "uncredited", "unidentified", "unidentified artist",
}
MAX_ARTPRICE_SOURCES = 10
MAX_ARTPRICE_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_SELECTED_RESALE_COMPS = 25
ARTPRICE_PRELOADED_STATE_MARKER = "window.__PRELOADED_STATE__"
ARTPRICE_REACT_STORE_MARKER = 'data-js-react-on-rails-store="artpriceStore"'
LIVEART_ARTIST_YEAR_MARKER = re.compile(
    r"\(\s*(?:c\.?\s*)?\d{4}(?:\s*[-\u2013\u2014]\s*\d{0,4})?\s*\)", re.IGNORECASE
)
# Heritage serves lot photographs separately from its bookmarked auction pages.
CALENDAR_IMAGE_DOMAINS = (*DEFAULT_ALLOWED_DOMAINS, "heritagestatic.com", "goauctiondoyle.blob.core.windows.net")
# Clars' own catalog stores lot covers under its Auction Mobility account.
CLARS_COVER = re.compile(
    r"https://images-cdn\.auctionmobility\.com/is3/auctionmobility-static/"
    r"[A-Za-z0-9]+-1-OJD2F/1-[A-Z0-9]+/[0-9]+_1\.jpg"
)
# Ald Fryslân uses Bidvise for lot photographs. Exclude generic site images and other buckets.
BIDVISE_LOT_PHOTO = re.compile(
    r"https://bidvise-production\.ams3\.cdn\.digitaloceanspaces\.com/"
    r"uploads/item_image/image/[0-9]+/fitted_[A-Za-z0-9_-]+\.(?:jpg|png)"
)
# Tiroche uses a shared Bidspirit CDN. Match its gallery and catalog covers only.
TIROCHE_LOT_PHOTO = re.compile(
    r"https://bidspirit-images\.global\.ssl\.fastly\.net/tiroche/cloned-images/"
    r"[0-9]+/([0-9]{3})/a_ignore_q_80_w_(?:1000_c_limit|400_h_400_c_fit)_\1\.(?:jpg|png)"
)
# The grid can paint without waiting for hundreds of detailed sidebar records.
CALENDAR_INLINE_SIDEBAR_LIMIT = 100


def _calendar_zone() -> ZoneInfo:
    return ZoneInfo(settings.CALENDAR_TIME_ZONE)


def _month_start(value: str | None, today: date) -> date:
    if value:
        try:
            parsed = date.fromisoformat(f"{value}-01")
            if 2000 <= parsed.year <= 2100:
                return parsed
        except (TypeError, ValueError):
            pass
    return today.replace(day=1)


def _next_month(value: date) -> date:
    return date(value.year + (value.month == 12), 1 if value.month == 12 else value.month + 1, 1)


def _previous_month(value: date) -> date:
    return date(value.year - (value.month == 1), 12 if value.month == 1 else value.month - 1, 1)


def _utc_bounds(start_date: date, end_date: date, zone: ZoneInfo) -> tuple[datetime, datetime]:
    start = datetime.combine(start_date, time.min, tzinfo=zone)
    end = datetime.combine(end_date, time.min, tzinfo=zone)
    return start.astimezone(datetime_timezone.utc), end.astimezone(datetime_timezone.utc)


def _artist_label(lot: AuctionWatchLot) -> str:
    if artist := verified_artist(lot.source, lot.source_lot_id, lot.artist):
        return artist
    # A saved search can name an unrelated creator. Never let it hide the
    # credited contributor that placed the lot in this collection.
    credit, watch = expand_calendar_credit(lot.artist), lot.artist_watchlist_name
    if watch and credit != watch:
        keys = calendar_label_keys()
        if is_calendar_artist(credit, watch, keys) != is_tracked_credit(watch, keys):
            return credit or "Unknown artist"
    return watch or credit or "Unknown artist"


def _lot_credit(lot: AuctionWatchLot) -> tuple[str, str]:
    artist = _artist_label(lot)
    credit = separate_after_credit(lot.artist) or lot.artist
    return artist, artist_attribution_label(credit, artist, title=lot.title)


def _calendar_house_label(lot: AuctionWatchLot) -> str:
    return clean_display_text(lot.auction_house) or clean_display_text(lot.source) or "Auction"


def _sale_identity(lot: AuctionWatchLot, sale_for=verified_sale) -> str:
    sale = sale_for(lot)
    if sale:
        return sale["identity"]
    if lot.sale_url:
        # Drouot serves the same numbered catalog under translated URLs.
        # Keep query- or fragment-qualified links available for separate sessions.
        if lot.source.casefold() == "drouot" and "?" not in lot.sale_url and "#" not in lot.sale_url:
            catalog = _drouot_catalog(lot)
            if catalog:
                return f"drouot-catalog:{catalog}"
        return f"sale:{lot.sale_url}"
    return "|".join(
        (
            lot.source,
            lot.auction_house,
            lot.sale_title,
            lot.event_at.isoformat() if lot.event_at else "",
        )
    )


def _money(value: Decimal | None) -> str:
    if value is None:
        return ""
    if value == value.to_integral_value():
        return f"{value:,.0f}"
    return f"{value:,.2f}"


def _estimate_label(lot: AuctionWatchLot) -> str:
    if lot.estimate_low is None and lot.estimate_high is None:
        return ""
    currency = (lot.currency or "").upper()
    prefix = {"USD": "$", "GBP": "£", "EUR": "€"}.get(currency, f"{currency} " if currency else "")
    if lot.estimate_low is not None and lot.estimate_high is not None:
        value = f"{_money(lot.estimate_low)}–{_money(lot.estimate_high)}"
    else:
        value = _money(lot.estimate_low if lot.estimate_low is not None else lot.estimate_high)
    return f"{prefix}{value} estimate"


def _sold_label(lot: AuctionWatchLot) -> str:
    if lot.sold_price is None or lot.sold_price <= 0:
        return ""
    currency = (lot.sold_currency or lot.currency or "").upper()
    prefix = {
        "USD": "$", "GBP": "£", "EUR": "€", "CAD": "C$", "AUD": "A$",
        "HKD": "HK$", "JPY": "¥", "CNY": "¥",
    }.get(currency, "")
    suffix = f" {currency}" if currency else ""
    return f"Sold: {prefix}{_money(lot.sold_price)}{suffix}"


def _bid_label(lot: AuctionWatchLot) -> str:
    sold_label = _sold_label(lot)
    if sold_label:
        return sold_label
    if not lot.active:
        return "Sale ended · Sold price unavailable"
    if lot.bid_count == 0:
        return "Current bid: No bids"
    if lot.current_bid is None:
        return "Current bid: N/A"
    currency = (lot.currency or "").upper()
    prefix = {"USD": "$", "GBP": "\u00a3", "EUR": "\u20ac"}.get(
        currency,
        f"{currency} " if currency else "",
    )
    label = f"Current bid: {prefix}{_money(lot.current_bid)}"
    if lot.bid_count is not None:
        noun = "bid" if lot.bid_count == 1 else "bids"
        label += f" \u00b7 {lot.bid_count} {noun}"
    return label


def _time_label(lot: AuctionWatchLot, zone: ZoneInfo, *, published_closing=False) -> str:
    if not lot.event_at or lot.is_all_day:
        return "Time TBA"
    local = timezone.localtime(lot.event_at, zone)
    pattern = "%I:%M:%S %p" if published_closing and local.second else "%I:%M %p"
    return local.strftime(pattern).lstrip("0")


def _group_lots(lots, zone: ZoneInfo, sale_for=verified_sale, *, include_artists=True) -> list[dict]:
    grouped = {}
    for lot in lots:
        grouped.setdefault(_sale_identity(lot, sale_for), []).append(lot)

    groups = []
    for sale_lots in grouped.values():
        first = sale_lots[0]
        sale = next((match for lot in sale_lots if (match := sale_for(lot))), None)
        display_time = first
        if sale and sale.get("starts_at"):
            display_time = SimpleNamespace(event_at=sale["starts_at"], is_all_day=first.is_all_day)
        if sale and sale.get("combined_starts"):
            by_time = {lot.event_at: lot for lot in sale_lots}
            starts = tuple(by_time[start] for start in sorted(by_time))
        else:
            starts = combined_catalog_starts(sale_lots) or (display_time,)
        auction_house = next((lot.auction_house for lot in sale_lots if lot.auction_house), first.source or "Auction")
        sale_title = next((lot.sale_title for lot in sale_lots if lot.sale_title), "")
        sale_url = first.sale_url
        if sale and sale.get("catalog_url"):
            sale_url = sale["catalog_url"]
            sale_title = sale.get("session_title") or sale_title or sale.get("title", "")
        artists = []
        if include_artists:
            names = {_artist_label(lot) for lot in sale_lots}
            artists = sorted({artist_display_name(name) for name in names}, key=artist_sort_key)
        groups.append(
            {
                "auction_house": clean_display_text(auction_house),
                "sale_title": clean_display_text(sale_title),
                "lot_count": len(sale_lots),
                "artists": "; ".join(artists[:3]),
                "additional_artists": max(0, len(artists) - 3),
                "time_label": " and ".join(_time_label(start, zone) for start in starts),
                "url": sale_url or first.lot_url,
                "sale_url": sale_url,
                "ended": all(not lot.active for lot in sale_lots),
                "sort_at": starts[0].event_at,
            }
        )
    return sorted(groups, key=lambda item: (item["sort_at"], item["auction_house"]))


def _sale_json(group: dict) -> dict:
    return {
        "auction_house": group["auction_house"],
        "sale_title": group["sale_title"],
        "lot_count": group["lot_count"],
        "time_label": group["time_label"],
        "sale_url": group["sale_url"],
    }


class _CatalogLinks:
    """Resolve shared links once per catalog response, respecting its URL prefix."""

    def __init__(self):
        self.artists = ArtistResearchRegistry()
        self._routes = {}

    def action(self, name, lot_id):
        # Each action takes just one <int:lot_id> path segment. Split from
        # the right so even a script prefix containing /0/ remains intact.
        if name not in self._routes:
            self._routes[name] = reverse(name, args=(0,)).rpartition("/0/")
        prefix, segment, suffix = self._routes[name]
        if not segment:
            return reverse(name, args=(lot_id,))
        return f"{prefix}/{lot_id}/{suffix}"


def _lot_json(lot: AuctionWatchLot, zone: ZoneInfo, selected_lot_ids: set[int] | None = None,
              research_queue_state: dict | None = None, *, links: _CatalogLinks | None = None) -> dict:
    def action_url(name):
        return links.action(name, lot.pk) if links else reverse(name, args=(lot.pk,))

    research_urls = links.artists.research_urls if links else artist_research_urls
    liveart_url = links.artists.liveart_url if links else artist_liveart_url
    selected_lot_ids = selected_lot_ids or set()
    image_url = _calendar_lot_image(lot)
    canonical_oliver_house = oliver_lot_house(lot)
    source_artist, attribution = _lot_credit(lot)
    official = RAGO.lot(lot.source, lot.source_lot_id, lot.event_at)
    soulis = SOULIS.lot(lot.source, lot.source_lot_id, lot.event_at)
    simpson = SIMPSON.lot(lot.source, lot.source_lot_id, lot.event_at)
    caza = CAZA.lot(lot.source, lot.source_lot_id, lot.event_at)
    jeschke = JESCHKE.lot(lot.source, lot.source_lot_id, lot.event_at)
    wright = calendar_wright.matches(lot)
    designs = [
        {**design, "url": research_urls(design["artist"], bookmarks_only=True)[0]}
        for design in (caza or {}).get("designs", ())
    ]
    artist_artprice_url, artist_invaluable_url = research_urls(source_artist)
    if not artist_artprice_url and source_artist == lot.artist:
        registry = links.artists if links else ArtistResearchRegistry()
        artist_artprice_url = registry.qualified_artprice_url(
            source_artist, source=lot.source, source_lot_id=lot.source_lot_id,
        )
    if (lot.watchlist_artist_id and lot.watchlist_artist.artprice_url
            and (not lot.artist_watchlist_name or source_artist == lot.artist_watchlist_name)):
        try:
            artist_artprice_url = _validated_artist_artprice_url(lot.watchlist_artist.artprice_url)
        except ValueError:
            pass
    if artist_artprice_url:
        # Saved artist links can predate the current print-history filters.
        artist_url = urlparse(artist_artprice_url)
        artist_artprice_url = artist_url._replace(
            path="/".join(artist_url.path.split("/")[:4]) + "/lots/pasts",
            params="", query="idcategory=2&p=1&sort=datesale_desc", fragment="",
        ).geturl()
    if official and official.get("artprice_artist_url"):
        artist_artprice_url = official["artprice_artist_url"]
    visual_credits = designs or (official or caza or {}).get("artprice_links", ())
    timed_catalog = verified_timed_catalog(lot)
    arrival_schedule = published_lot_arrival(lot)
    closed_early = bool(arrival_schedule and arrival_schedule.get("closed_early"))
    arrival_estimate = None if arrival_schedule else sale_arrival_estimate(lot)
    # A provider can import each lot's estimate as its event timestamp.
    # Show the verified auction start consistently while preserving event_at.
    display_time = lot
    if arrival_schedule and arrival_schedule.get("lot_number") and arrival_schedule.get("at"):
        display_time = SimpleNamespace(event_at=datetime.fromisoformat(arrival_schedule["at"]), is_all_day=False)
    if (arrival_schedule and arrival_schedule["kind"] == "published_timetable"
            and lot.auction_house == "Auktionshaus Franke"):
        # A source can list either the category clock or the session opening.
        display_time = SimpleNamespace(event_at=datetime.fromisoformat(arrival_schedule["session_start_at"]),
                                       is_all_day=False)
    if arrival_estimate and arrival_estimate.get("kind") == "catalog_estimate":
        display_time = SimpleNamespace(event_at=datetime.fromisoformat(arrival_estimate["session_start_at"]),
                                       is_all_day=False)
    numbering_baseline = 300 if soulis else sale_numbering_baseline(lot)
    if wright:
        numbering_baseline = calendar_wright.FIRST_LOT
    geography = sale_geography(lot)
    display_lot_number = calendar_lot_number(lot)
    lot_url = _url(lot.lot_url)
    if arrival_schedule and (heffel_url := verified_heffel_lot_url(lot)):
        lot_url = heffel_url
        arrival_schedule = {**arrival_schedule, "source_url": lot_url}
    sale_url = _url(lot.sale_url) or (timed_catalog["catalog_url"] if timed_catalog else "")
    featured_sale = next((sale for sale, entry in (
        (SOULIS, soulis), (RAGO, official), (CAZA, caza), (JESCHKE, jeschke),
    ) if entry), None)
    if not sale_url and featured_sale:
        sale_url = featured_sale.url
    if wright:
        sale_url = calendar_wright.URL
    if not lot_url and jeschke:
        lot_url = _url(jeschke["lot_url"])
    return {
        "id": lot.pk,
        "source": lot.source,
        "calendar_day": timezone.localdate(lot.event_at, zone).isoformat() if lot.event_at else "",
        **({"numbering_baseline": numbering_baseline} if numbering_baseline is not None else {}),
        **({"arrival_schedule": arrival_schedule} if arrival_schedule else {}),
        **({"arrival_estimate": arrival_estimate} if arrival_estimate else {}),
        "artist": "; ".join(design["artist"] for design in designs) or artist_display_name(source_artist) or "Unknown artist",
        **({"designs": designs} if designs else {}),
        "artist_source": source_artist,
        "attribution_label": attribution,
        "artist_sort_key": artist_sort_key(source_artist),
        "title": clean_display_text(lot.title, strip_lot_markers=True) or "Untitled lot",
        "auction_house": _calendar_house_label(lot),
        "oliver_house": bool(canonical_oliver_house),
        "oliver_house_name": canonical_oliver_house,
        "sale_title": clean_display_text(lot.sale_title or (calendar_wright.TITLE if wright else "")
                                         or (featured_sale.title if featured_sale else "")
                                         or (timed_catalog["title"] if timed_catalog else "")),
        "lot_number": display_lot_number,
        **({"arrival_lot_number": lot.lot_number} if display_lot_number != lot.lot_number else {}),
        "medium": clean_display_text(lot.medium),
        "location": clean_display_text(lot.location),
        "sale_region": geography["region"],
        "sale_country": geography["country_code"],
        "estimate": _estimate_label(lot),
        "bid": _bid_label(lot),
        "sold": _sold_label(lot),
        "time": "Closed early" if closed_early else _time_label(display_time, zone, published_closing=(
            arrival_schedule is not None and arrival_schedule["kind"] == "published_closing"
        )),
        "event_at": lot.event_at.isoformat() if lot.event_at and not lot.is_all_day else None,
        "url": lot_url or sale_url,
        "lot_url": lot_url,
        **({"wright_lot_url": f"{calendar_wright.URL}/{lot.lot_number}"} if wright else {}),
        **({"soulis_lot_url": soulis["lot_url"]} if soulis else {}),
        **verified_house_bid_links(lot),
        **({"simpson_lot_url": simpson["lot_url"]} if simpson else {}),
        **({"caza_lot_url": caza["lot_url"]} if caza else {}),
        **({"sale_artprice_links": caza["artprice_links"]} if caza and caza.get("artprice_links") else {}),
        **({"rago_lot_url": official["rago_url"], "sale_artprice_links": official.get("artprice_links", [])}
           if official else {}),
        "sale_url": sale_url,
        "images": [image_url] if image_url else [],
        "image_urls": [image_url] if image_url else [],
        **({"clipboard_image_url": action_url("auction_lot_clipboard_image") + "?v=" + _photo_version(image_url)}
           if image_url and not is_saved_calendar_image_url(image_url) else {}),
        "currency": lot.currency,
        "estimate_low": _decimal_json(lot.estimate_low),
        "estimate_high": _decimal_json(lot.estimate_high),
        "current_bid": _decimal_json(lot.current_bid),
        "bid_count": lot.bid_count,
        "sold_price": _decimal_json(lot.sold_price),
        "sold_currency": lot.sold_currency or (lot.currency if lot.sold_price else ""),
        "won_by_us": lot.won_by_us,
        "artist_artprice_url": artist_artprice_url,
        **({"artprice_visual_links": group_visual_links(visual_credits)} if visual_credits else {}),
        "artist_invaluable_url": artist_invaluable_url,
        "artist_liveart_url": liveart_url(source_artist),
        **artprice_research_links(source_artist, lot.title, artist_artprice_url),
        "artprice_url": lot.artprice_url,
        "artprice_update_url": action_url("auction_lot_artprice_link"),
        "artprice_analysis_url": action_url("auction_lot_artprice_analysis"),
        "liveart_research_url": action_url("auction_lot_liveart_research"),
        "liveart_analysis_url": action_url("auction_lot_liveart_analysis"),
        "bid_board_url": action_url("auction_lot_bid_board"),
        "max_bid_label": uses_max_bid_label(lot.event_at),
        "resale_research": resale_summary(lot),
        "resale_report_url": action_url("auction_lot_resale_report"),
        "saved_bid_board": saved_board_summary(getattr(lot, "bid_board_analysis", None)),
        "saved_bid_board_url": action_url("auction_lot_saved_bid_board"),
        "bid_board_email_url": action_url("auction_lot_bid_board_email"),
        "research_queue_selected": lot.pk in (research_queue_state or {}),
        "research_queue_status": (research_queue_state or {}).get(lot.pk, {}).get("status", ""),
        "research_queue_update_url": action_url("research_queue_selection"),
        "email_tray_selected": lot.pk in selected_lot_ids,
        "email_tray_update_url": action_url("auction_email_lot_selection"),
        "ended": closed_early or bool(arrival_schedule and arrival_schedule.get("ended")) or not lot.active,
    }


def _attach_superseded_attribution(calendar_data, *, include_source_links=False):
    """Attach direct children's credits and optional source links to their surviving lots."""
    survivors = {
        lot["id"]: lot for lots in calendar_data.values() for lot in lots
        if include_source_links or not lot["attribution_label"]
    }
    if not survivors:
        return
    labels = defaultdict(set)
    link_fields = ("source", "lot_url", "sale_url") if include_source_links else ()
    children = AuctionWatchLot.objects.filter(superseded_by_id__in=survivors).order_by("source", "id").values_list(
        "superseded_by_id", "artist", "title", *link_fields,
    )
    for survivor_id, artist, title, *links in children:
        survivor = survivors[survivor_id]
        if links:
            source, lot_url, sale_url = links
            source = source.strip()
            lot_url, sale_url = _url(lot_url), _url(sale_url)
            # A replacement on the same provider can supersede a withdrawn listing.
            if source and source.casefold() != survivor["source"].strip().casefold() and (lot_url or sale_url):
                survivor.setdefault("retained_sources", []).append({"source": source, "lot_url": lot_url, "sale_url": sale_url})
        if survivor["attribution_label"]:
            continue
        # The explicit replacement link establishes lot identity. Still require
        # the qualified credit to name the survivor's artist, not a title mention.
        survivor_artist = survivor["artist_source"]
        label = artist_attribution_label(survivor_artist, title=artist) or artist_attribution_label(
            survivor_artist, title=title,
        )
        if label:
            labels[survivor_id].add(label)
    for survivor_id, source_labels in labels.items():
        # Conflicting source qualifications need review, not an arbitrary choice.
        if len(source_labels) == 1:
            survivors[survivor_id]["attribution_label"] = next(iter(source_labels))


def _market_review_projections(lots):
    """Use the same source facts and qualifications for worker and Calendar review validity."""
    rows = []
    for lot in lots:
        row = {name: getattr(lot, name) for name in CATALOG_FIELDS}
        artist, attribution = _lot_credit(lot)
        geography = sale_geography(lot)
        row.update(
            artist_source=artist, attribution_label=attribution,
            sale_country=geography["country_code"], sale_region=geography["region"],
            active=lot.active, sold_price=lot.sold_price, sold_currency=lot.sold_currency,
        )
        rows.append(row)
    _attach_superseded_attribution({"lots": rows})
    for lot, row in zip(lots, rows):
        row["fingerprint"] = review_fingerprint(lot, row["attribution_label"], row["sale_country"], row["sale_region"])
    return rows


def _attach_retained_calendar_work(calendar_data, zone, selected_lot_ids, research_queue_state, request):
    """Link saved work on explicitly superseded listings without moving its owner."""
    visible = {lot["id"]: (day, lot) for day, lots in calendar_data.items() for lot in lots}
    if not visible:
        return None
    saved_children = AuctionWatchLot.objects.filter(superseded_by_id__in=visible).filter(
        Q(max_bid_analysis__isnull=False) | Q(liveart_resale_analysis__isnull=False) | Q(resale_research__isnull=False)
        | Q(bid_board_analysis__isnull=False) | Q(email_batch_items__isnull=False)
        | Q(research_queue_item__isnull=False) | Q(research_run_items__isnull=False)
        | ~Q(artprice_url="") | Q(won_by_us=True) | Q(sold_price__isnull=False) | Q(market_review__isnull=False)
    ).annotate(saved_market_review_id=F("market_review__pk")).select_related(
        "watchlist_artist", "bid_board_analysis", "resale_research",
    ).defer(
        "bid_board_analysis__evidence_snapshot", "bid_board_analysis__assumptions", "bid_board_analysis__selected_ids",
    ).distinct().order_by("source", "id")
    requested_id = request.GET.get("lot", "")
    retained = None
    for child in saved_children:
        day, canonical = visible[child.superseded_by_id]
        research_url = reverse("auction_calendar") + "?" + urlencode({
            "day": day, "view": "research", "lot": child.pk, "look": "workbench",
        })
        work = {
            "id": child.pk, "source": child.source, "research_url": research_url,
            **({"has_market_review": True} if child.saved_market_review_id is not None else {}),
            "title": clean_display_text(child.title, strip_lot_markers=True) or "Untitled lot",
            "artist": artist_display_name(_artist_label(child)),
            "auction_house": clean_display_text(child.auction_house or child.source or "Auction"),
            "lot_number": calendar_lot_number(child),
            "max_bid_label": uses_max_bid_label(child.event_at),
            "resale_research": resale_summary(child),
            "resale_report_url": reverse("auction_lot_resale_report", args=(child.pk,)),
            "saved_bid_board": saved_board_summary(getattr(child, "bid_board_analysis", None)),
            "saved_bid_board_url": reverse("auction_lot_saved_bid_board", args=(child.pk,)),
            "bid_board_email_url": reverse("auction_lot_bid_board_email", args=(child.pk,)),
            "email_tray_selected": child.pk in selected_lot_ids,
            "research_queue_selected": child.pk in research_queue_state,
        }
        canonical.setdefault("retained_saved_work", []).append(work)
        if (request.GET.get("view") == "research" and requested_id == str(child.pk)
                and request.GET.get("day") == day):
            # Display suppression does not mean the underlying auction ended.
            # Keep the historical source values and saved-work owner untouched.
            display_child = copy(child)
            display_child.active = not canonical["ended"]
            retained = _lot_json(display_child, zone, selected_lot_ids, research_queue_state)
            if child.saved_market_review_id is not None:
                # Read full evidence only for the requested owner, using the review worker's fingerprint.
                projection, = _market_review_projections([child])
                review = child.market_review
                retained["retained_market_review"] = {
                    **saved_review_details(child, review, projection["fingerprint"]),
                    "revision": review.revision, "reviewed_at": review.reviewed_at.isoformat(),
                    "resale_auction_houses": resale_auction_houses(review.sources),
                }
            retained["retained_listing"] = {
                "source": child.source, "canonical_id": canonical["id"],
                "canonical_url": reverse("auction_calendar") + "?" + urlencode({
                    "day": day, "view": "research", "lot": canonical["id"], "look": "workbench",
                }),
                "canonical_source_url": canonical["url"],
                "canonical_house": canonical["auction_house"],
            }
            retained["email_tray_update_url"] += "?" + urlencode({"retained_for": canonical["id"]})
    if retained is not None:
        retained["retained_saved_work"] = visible[retained["retained_listing"]["canonical_id"]][1]["retained_saved_work"]
    return retained


def _calendar_requested_date(day_value):
    try:
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day_value):
            selected_day = date.fromisoformat(day_value)
            if 2000 <= selected_day.year <= 2100:
                return selected_day
    except ValueError:
        pass
    return None


def _calendar_display_lots(request, *, day_bounds=None, random=False):
    """Partition dated survivors, regardless of import path or historical audit flags."""
    lots = calendar_survivors(day_bounds)
    artists = regular_catalog_artist_filter(request, day_bounds=day_bounds)
    return lots.exclude(artists) if random else lots.filter(artists)


def _with_catalog_details(lots):
    return lots.select_related("watchlist_artist", "bid_board_analysis", "resale_research", "market_review").defer(
        "bid_board_analysis__evidence_snapshot", "bid_board_analysis__assumptions", "bid_board_analysis__selected_ids",
    )


def _catalog_rows(request, lots, zone, selected_lot_ids, research_queue_state):
    links = _CatalogLinks()
    rows = [_lot_json(lot, zone, selected_lot_ids, research_queue_state, links=links) for lot in lots]
    calendar_data = defaultdict(list)
    for row in rows:
        calendar_data[row["calendar_day"]].append(row)
    _attach_superseded_attribution(calendar_data, include_source_links=True)
    for lot, row in zip(lots, rows):
        row.update(market_review_fields(lot, row))
    retained = _attach_retained_calendar_work(calendar_data, zone, selected_lot_ids, research_queue_state, request)
    return rows, retained


def _day_lot_data(request, selected_day, zone, selected_lot_ids, research_queue_state):
    day_start, day_end = _utc_bounds(selected_day, selected_day + timedelta(days=1), zone)
    lots = _calendar_display_lots(request, day_bounds=(day_start, day_end))
    lots = _with_catalog_details(lots).order_by("event_at", "auction_house", "artist", "id")
    rows, retained = _catalog_rows(request, lots, zone, selected_lot_ids, research_queue_state)
    requested = request.GET.get("lot", "")
    if (request.GET.get("view") == "research" and re.fullmatch(r"[1-9][0-9]{0,17}", requested)
            and retained is None and not any(row["id"] == int(requested) for row in rows)):
        # Old queue links may name an off-list lot or its saved predecessor.
        # Send just its dossier separately, never expand the main day's data.
        target = calendar_survivors((day_start, day_end)).filter(
            Q(pk=requested) | Q(superseded_lots__pk=requested)
        ).order_by().distinct()
        survivor = _with_catalog_details(target).first()
        if survivor and not is_regular_catalog_lot(survivor, calendar_tracked_credit()):
            cards, retained = _catalog_rows(request, [survivor], zone, selected_lot_ids, research_queue_state)
            if survivor.pk == int(requested):
                retained = cards[0]
            if retained:
                retained["random_research"] = True
                retained["calendar_day"] = selected_day.isoformat()
    return {"day": selected_day.isoformat(), "lots": rows, "retained_research_lot": retained}


@never_cache
@staff_member_required
@require_http_methods(["GET"])
@gzip_page
def auction_calendar_day_lots(request):
    selected_day = _calendar_requested_date(request.GET.get("day", ""))
    if selected_day is None:
        return JsonResponse({"error": "Choose a valid calendar day (YYYY-MM-DD)."}, status=400)
    selected_lot_ids = set(AuctionEmailBatchItem.objects.filter(batch__is_active=True).values_list("lot_id", flat=True))
    return JsonResponse(_day_lot_data(request, selected_day, _calendar_zone(), selected_lot_ids, selected_queue_state()))


@lru_cache(maxsize=1)
def _random_lot_manifest():
    path = Path(__file__).with_name("data") / "random_lots.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _calendar_lot_image(lot):
    image = catalog_photo(lot, _calendar_image_url(
        lot.image_url, source=lot.source, source_lot_id=lot.source_lot_id,
        lot_number=lot.lot_number, lot_url=lot.lot_url,
    ))
    if image or lot.auction_house != "Kiefer" or not re.fullmatch(r"[0-9]{4}", lot.lot_number):
        return image
    # Kiefer's sale 146 photographs are matched to verified provider IDs.
    # Check the house and printed number again when showing a fallback.
    images = _random_lot_manifest().get("image_urls", {}).get(lot.source, {})
    candidate = images.get(lot.source_lot_id, "")
    if candidate in (
        f"https://www.kiefer.de/Abbildungen/146/146-{lot.lot_number}-01.jpg",
        f"https://www.kiefer.de/Abbildungen/146/146-{lot.lot_number}-02.jpg",
    ):
        return candidate
    return ""


def _photo_version(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def _clipboard_photo(lot, url):
    try:
        return read_auction_photo(url)
    except RetiredPhoto:
        replacement = replacement_photo(lot, url)
        if not replacement:
            raise
        return read_auction_photo(replacement)


@never_cache
@staff_member_required
@require_http_methods(["GET"])
def auction_lot_clipboard_image(request, lot_id: int):
    """Supply a PNG when the displayed auction photo blocks browser pixel access."""
    lot = get_object_or_404(
        AuctionWatchLot.objects.only("image_url", "auction_house", "source", "source_lot_id", "lot_number",
                                     "lot_url", "sale_url"),
        pk=lot_id,
    )
    # Use only the stored card source. A sync may have changed it since the card was rendered.
    url = _calendar_lot_image(lot)
    if not url or is_saved_calendar_image_url(url) or request.GET.get("v") != _photo_version(url):
        return HttpResponse(status=404)
    try:
        content = clipboard_png(_clipboard_photo(lot, url))
    except (ValueError, OSError):
        return HttpResponse(status=502)
    return HttpResponse(content, content_type="image/png")


def _random_lots_by_day(zone, catalog_artist_filter):
    grouped = calendar_survivors().exclude(catalog_artist_filter).order_by().values(
        sale_day=TruncDate("event_at", tzinfo=zone),
    ).annotate(total=Count("pk"))
    return {row["sale_day"].isoformat(): row["total"] for row in grouped}


def _random_artist_order(label):
    artist = artist_sort_key(label)
    if artist in UNKNOWN_ARTIST_LABELS:
        artist = ""
    return not artist, artist


def _random_house_order(label):
    house = clean_display_text(label).casefold()
    house = "".join(c for c in unicodedata.normalize("NFKD", house) if not unicodedata.combining(c))
    if house in {"unknown", "house unknown", "unknown house", "unknown auction house"}:
        house = ""
    return not house, house


def _collection_credits(lots):
    """Match the Gallery card labels, including retained credits, before paging."""
    rows = []
    for lot in lots:
        artist, attribution = _lot_credit(lot)
        rows.append({"id": lot.pk, "artist_source": artist, "attribution_label": attribution})
    _attach_superseded_attribution({"lots": rows})
    return {row["id"]: row for row in rows}


def _discovery_matches(collection, lots, credits):
    if not lots:
        return {}
    # Check the same facts as the cards, only for potential positive matches.
    # Pending lots and reviewed passes don't need full records until their page.
    candidates = list(collection.filter(
        Q(market_review__status=AuctionLotMarketReview.Status.MISMATCH)
        | Q(market_review__sources__icontains='"edition_size"')
        | (Q(discovery_review__isnull=False) & ~Q(discovery_review__labels=[]))
    ).order_by().select_related("market_review", "discovery_review").only(
        *CATALOG_FIELDS, "image_url", "current_bid", "bid_count", "active", "sold_price", "sold_currency",
        "market_review", "discovery_review",
    ))
    matches = {}
    for lot in candidates:
        if lot.pk not in credits:
            continue
        geography = sale_geography(lot)
        row = {**credits[lot.pk], "sale_country": geography["country_code"], "sale_region": geography["region"]}
        row.update(market_review_fields(lot, row))
        review = getattr(lot, "discovery_review", None)
        matches[lot.pk] = discovery_match(
            lot, attribution=row["attribution_label"], mismatch=row["market_mismatch"],
            market_object_sources=row.get("market_object_sources", ()),
            review=current_review(review, evidence_fingerprint(lot, row)) if review else None,
        )
    for lot in lots:
        if lot.pk not in matches:
            matches[lot.pk] = discovery_match(lot, attribution=credits[lot.pk]["attribution_label"])
    return matches


@lru_cache(maxsize=1024)
def _collection_artist_label(credit):
    return artist_display_name(credit) or "Unknown artist"


def _explore_artists(catalog):
    """Take each artist's first lot, then each second lot, preserving catalog order within each round."""
    seen = defaultdict(int)
    rounds = []
    for lot in catalog:
        key = _collection_artist_label(_artist_label(lot)).lower()
        if key in UNKNOWN_ARTIST_LABELS:
            key = ""
        index = seen[key]
        if index == len(rounds):
            rounds.append([])
        rounds[index].append(lot)
        seen[key] += 1
    return [lot for group in rounds for lot in group]


def _filter_random_lots(lots, house, artist, include_facets, hidden_ids, focus, discoveries):
    houses, artists, matches = {}, {}, []
    counts = dict.fromkeys(DISCOVERY_FOCUSES, 0) if focus else None

    def count(options, key, label, matches_other, selected):
        # Keep a valid selection available to clear when the intersection is empty.
        if matches_other or key == selected:
            option = options.setdefault(key, {"key": key, "label": label, "count": 0})
            option["count"] += int(matches_other)

    for lot in lots:
        house_label = _calendar_house_label(lot) if house or include_facets else ""
        artist_label = _collection_artist_label(_artist_label(lot)) if artist or include_facets else ""
        # The Calendar artist picker groups the full displayed credit, including
        # attribution qualifiers. Its surname sorting key deliberately omits them.
        house_key, artist_key = house_label.lower(), artist_label.lower()
        visible = lot.pk not in hidden_ids
        matches_house = visible and (not house or house_key == house)
        matches_artist = visible and (not artist or artist_key == artist)
        in_focus = True
        if focus:
            discovery = discoveries[lot.pk]
            labels = [*discovery.signals, *discovery.labels]
            picked = discovery.rank is not None
            in_focus = focus == "all" or (focus == "picks" and picked) or focus in labels
            # Each picker counts its options with the other filters applied.
            if matches_house and matches_artist:
                counts["all"] += 1
                counts["picks"] += int(picked)
                for label in labels:
                    counts[label] += 1
        if matches_house and matches_artist and in_focus:
            matches.append(lot)
        if include_facets:
            count(houses, house_key, house_label, matches_artist and in_focus, house)
            count(artists, artist_key, artist_label, matches_house and in_focus, artist)

    facets = None
    if include_facets:
        facets = {
            "houses": sorted(houses.values(), key=lambda item: (_random_house_order(item["label"]), item["key"])),
            "artists": sorted(artists.values(), key=lambda item: (_random_artist_order(item["label"]), item["key"])),
        }
    return matches, facets, counts


@never_cache
@staff_member_required
@require_http_methods(["GET"])
@gzip_page
def auction_calendar_random_lots(request):
    zone = _calendar_zone()
    day_bounds = None
    if "day" in request.GET:
        selected_day = _calendar_requested_date(request.GET["day"])
        if selected_day is None:
            return JsonResponse({"error": "Choose a valid calendar day (YYYY-MM-DD)."}, status=400)
        day_bounds = _utc_bounds(selected_day, selected_day + timedelta(days=1), zone)
    page_number = request.GET.get("page", "1")
    if not re.fullmatch(r"[1-9][0-9]{0,8}", page_number):
        return JsonResponse({"error": "Choose a positive page number."}, status=400)

    sort = request.GET.get("sort", "catalog")
    estimate_sort = sort in ("estimate-desc", "estimate-asc")
    house = request.GET.get("collection_house", "")
    artist = request.GET.get("collection_artist", "")
    focus = request.GET.get("collection_focus")
    if focus is not None and focus not in DISCOVERY_FOCUSES:
        return JsonResponse({"error": "Choose a valid collection focus."}, status=400)
    hide_attributed = request.GET.get("collection_hide_attributed") == "1"
    prices_only = request.GET.get("prices") == "usd"
    include_facets = request.GET.get("facets") == "1" and not prices_only
    fields = ["event_at", "auction_house", "lot_number"]
    if sort in ("artist", "explore") or artist or include_facets or hide_attributed or focus:
        fields.extend(("artist", "artist_watchlist_name", "source", "source_lot_id"))
    elif house:
        fields.append("source")
    if hide_attributed or focus:
        fields.append("title")
    if focus:
        fields.append("medium")
    if estimate_sort:
        fields.extend(("currency", "estimate_low", "estimate_high"))
    collection = _calendar_display_lots(request, day_bounds=day_bounds, random=True)
    lots = list(collection.order_by().only(*fields))
    day_total = len(lots)
    credits = _collection_credits(lots) if hide_attributed or focus else {}
    hidden_ids = {pk for pk, row in credits.items()
                  if hide_attributed and row["attribution_label"] in ("After", "Attributed to")}
    discoveries = _discovery_matches(collection, lots, credits) if focus else {}
    facets = focus_counts = None
    if house or artist or include_facets or hidden_ids or focus:
        lots, facets, focus_counts = _filter_random_lots(
            lots, house, artist, include_facets, hidden_ids, focus, discoveries,
        )
    # Repeated estimates, including unavailable conversions, share a result
    # during this request. The USD response can reuse it for the selected page.
    convert = lru_cache(maxsize=1024)(convert_to_usd) if estimate_sort else convert_to_usd

    def collection_order(lot):
        day = timezone.localdate(lot.event_at, zone) if lot.event_at else date.max
        number = tuple(int(part) if i % 2 else part.casefold()
                       for i, part in enumerate(re.split(r"([0-9]+)", lot.lot_number)))
        catalog = (day, lot.auction_house.casefold(), number, lot.pk)
        if sort == "artist":
            return _random_artist_order(_artist_label(lot)), catalog
        if sort == "house":
            return _random_house_order(lot.auction_house), catalog
        if estimate_sort:
            estimate = lot.estimate_low
            if estimate is None or estimate <= 0:
                estimate = lot.estimate_high
            quote = convert(estimate, lot.currency) if estimate is not None and estimate > 0 else None
            if quote is None:
                return True, 0, catalog
            usd = Decimal(quote["usd_amount"])
            return False, -usd if sort == "estimate-desc" else usd, catalog
        if focus == "picks" and sort == "catalog":
            return discoveries[lot.pk].rank, catalog
        return catalog

    lots.sort(key=collection_order)
    if sort == "explore":
        lots = _explore_artists(lots)
    pages = Paginator(lots, 24)
    try:
        page = pages.page(int(page_number))
    except EmptyPage:
        return JsonResponse({"error": "This page is outside the collection."}, status=404)

    ids = [lot.pk for lot in page]
    page_lots = collection.filter(pk__in=ids)
    cards = []
    if prices_only:
        prices = {row["id"]: row for row in _catalog_usd_prices(page_lots, convert=convert)}
        cards = [prices[pk] for pk in ids if pk in prices]
    elif ids:
        details = _with_catalog_details(page_lots).select_related("discovery_review", "discovery_feedback").in_bulk()
        ordered_lots = [details[pk] for pk in ids if pk in details]
        selected_lot_ids = set(AuctionEmailBatchItem.objects.filter(batch__is_active=True).values_list("lot_id", flat=True))
        cards, _ = _catalog_rows(request, ordered_lots, zone, selected_lot_ids, selected_queue_state())
        for card in cards:
            lot = details[card["id"]]
            state = discovery_state(lot, card)
            review = state.pop("review") or {"labels": [], "reason": "", "cautions": "", "sources": [], "reviewed_at": None}
            card["discovery"] = {**review, **state, "track_artist": trackable_artist_name(lot.artist)}
            card["image_url"] = card["images"][0] if card["images"] else ""
            day = card["calendar_day"]
            params = {"view": "research", "day": day, "lot": card["id"], "look": "dossier", "collection": "random"}
            card["research_url"] = f"{reverse('auction_calendar')}?{urlencode(params)}" if day else ""
    payload = {"total": pages.count, "page": page.number, "pages": pages.num_pages, "lots": cards}
    if focus:
        payload["focus_counts"] = focus_counts
        for card in cards:
            discovery = discoveries[card["id"]]
            card["discovery_signals"] = discovery.signals
            if discovery.rank is not None:
                card["discovery_pick"] = PICK_ORDER[discovery.rank]
            if discovery.edition_size:
                card["discovery_edition_size"] = discovery.edition_size
    if facets is not None:
        payload.update(day_total=day_total, attribution_hidden=len(hidden_ids), facets=facets)
    if day_bounds:
        payload["day"] = selected_day.isoformat()
    return JsonResponse(payload)


def _catalog_usd_prices(lots, *, convert=None):
    if convert is None:
        convert = convert_to_usd
    source_lots = lots.order_by("id").values(
        "id", "currency", "sold_currency", "estimate_low", "estimate_high", "current_bid", "sold_price",
    )
    # convert_to_usd reuses cached currency quotes, including failed lookups,
    # so all amounts from the same currency share a quote without per-lot requests.
    return [
        {
            "id": lot["id"],
            "estimate_low": convert(lot["estimate_low"], lot["currency"]),
            "estimate_high": convert(lot["estimate_high"], lot["currency"]),
            "current_bid": convert(lot["current_bid"], lot["currency"]),
            "sold_price": convert(lot["sold_price"], lot["sold_currency"] or lot["currency"]),
        }
        for lot in source_lots
    ]


@never_cache
@staff_member_required
@require_http_methods(["GET"])
def auction_calendar_usd_prices(request):
    """Normalize one watched day after the Calendar's initial render."""
    day_value = request.GET.get("day", "")
    selected_day = _calendar_requested_date(day_value)
    if selected_day is None:
        return JsonResponse({"error": "Choose a valid calendar day (YYYY-MM-DD)."}, status=400)

    day_start, day_end = _utc_bounds(selected_day, selected_day + timedelta(days=1), _calendar_zone())
    if request.GET.get("collection") == "random" and request.GET.get("view") == "research":
        requested = request.GET.get("lot", "")
        if not re.fullmatch(r"[1-9][0-9]{0,17}", requested):
            return JsonResponse({"error": "Choose a lot for this dossier."}, status=400)
        survivors = _calendar_display_lots(request, day_bounds=(day_start, day_end), random=True)
        lots = AuctionWatchLot.objects.filter(pk=requested).filter(
            Q(pk__in=survivors) | Q(superseded_by__in=survivors)
        )
    else:
        lots = _calendar_display_lots(request, day_bounds=(day_start, day_end))
    return JsonResponse({"day": day_value, "lots": _catalog_usd_prices(lots)})


# Keep only a few small, staff-independent grids per worker. Never store a
# request, model instance, day payload, price or research selection here.
_month_overviews = LocMemCache("calendar-months", {"max_entries": 8, "timeout": 300})


def _calendar_revision():
    """Fingerprint visible Postgres row versions, including bulk syncs and deletes."""
    if connection.vendor != "postgresql" or not connection.get_autocommit():
        return None
    # Each committed change to a lot creates a new xmin, even when the writer
    # bypasses Django's save() and synced_at. Hash each version with its primary
    # key so rows changed by the same transaction don't cancel each other out.
    table = connection.ops.quote_name(AuctionWatchLot._meta.db_table)
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT count(*), bit_xor(hashint8extended(id, xmin::text::bigint)) FROM {table}")
        count, digest = cursor.fetchone()
    return f"{count}:{digest}"


def _calendar_overview(request, selected_month, month_weeks, now_local, zone, extra_day):
    revision = _calendar_revision()
    if revision is not None:
        roster = CALENDAR_ROSTER.stat()
        key = (f"{revision}:{roster.st_mtime_ns}:{roster.st_size}:{zone}:{now_local.date()}:"
               f"{selected_month}:{extra_day}:{hash(calendar_roster_keys())}")
        overview = _month_overviews.get(key)
        if overview is not None:
            return overview

    following_month = _next_month(selected_month)
    range_start, range_end = _utc_bounds(month_weeks[0][0], month_weeks[-1][-1] + timedelta(days=1), zone)
    today_start, upcoming_end = _utc_bounds(now_local.date(), now_local.date() + timedelta(days=181), zone)

    linked_catalogs = LinkedCatalogs(AuctionWatchLot.objects.filter(
        Q(event_at__gte=range_start, event_at__lt=range_end) | Q(event_at__gte=today_start, event_at__lt=upcoming_end),
        source="Drouot", active=False, is_all_day=False, superseded_by__source="Invaluable",
        superseded_by__superseded_by__isnull=True, superseded_by__is_all_day=False,
        event_at=F("superseded_by__event_at"),
    ).select_related("superseded_by").only(
        "auction_house", "sale_url", "lot_number", "lot_url", "source_lot_id",
        "superseded_by__auction_house", "superseded_by__event_at",
        "superseded_by__lot_number", "superseded_by__lot_url", "superseded_by__image_url", "superseded_by__sale_url",
    ).order_by())

    @lru_cache(maxsize=None)
    def sale_for(lot):
        return (
            SOULIS.sale_for(lot) or RAGO.sale_for(lot) or CAZA.sale_for(lot, identity="sale:" + CAZA.url)
            or JESCHKE.sale_for(lot, identity="sale:" + JESCHKE.url)
            or calendar_wright.sale_for(lot)
            or verified_sale(lot)
            or published_december_session(lot) or published_catalog(lot)
            or linked_catalogs.sale(lot) or published_invaluable_link(lot)
        )

    # Use lightweight rows for the grid and upcoming sales. Only the selected
    # day's detail needs model instances, prices, research and action URLs.
    summary_lots = _calendar_display_lots(request).values_list(
        "id", "event_at", "is_all_day", "active", "source", "source_lot_id", "sale_url", "sale_title",
        "auction_house", "artist", "artist_watchlist_name", "lot_number", "lot_url", "image_url",
        named=True,
    ).order_by("event_at", "auction_house", "artist", "id")
    month_lots = summary_lots.filter(
        event_at__gte=range_start, event_at__lt=range_end,
    )
    lots_by_day = defaultdict(list)
    for lot in month_lots:
        lots_by_day[timezone.localtime(lot.event_at, zone).date()].append(lot)

    calendar_sales_data = {}
    oliver_calendar_sales_data = {}
    calendar_day_counts = {}
    random_lots_by_day = _random_lots_by_day(zone, regular_catalog_artist_filter(request))

    def summarize_day(day, day_lots):
        # Only the final upcoming lists display artist names.
        groups = _group_lots(day_lots, zone, sale_for, include_artists=False)
        oliver_lots = [lot for lot in day_lots if oliver_lot_house(lot)]
        scoped_groups = groups if len(oliver_lots) == len(day_lots) else _group_lots(
            oliver_lots, zone, sale_for, include_artists=False,
        )
        if day_lots:
            iso = day.isoformat()
            calendar_day_counts[iso] = {"lots": len(day_lots), "oliver_lots": len(oliver_lots)}
            calendar_sales_data[iso] = [_sale_json(group) for group in groups]
            oliver_calendar_sales_data[iso] = [_sale_json(group) for group in scoped_groups]
        return groups, scoped_groups

    weeks = []
    for week in month_weeks:
        week_items = []
        for day in week:
            day_lots = lots_by_day.get(day, [])
            event_groups, oliver_event_groups = summarize_day(day, day_lots)
            week_items.append(
                {
                    "date": day,
                    "iso": day.isoformat(),
                    "day_number": day.day,
                    "in_month": day.month == selected_month.month,
                    "is_today": day == now_local.date(),
                    "event_groups": event_groups[:3],
                    "more_count": max(0, len(event_groups) - 3),
                    "sale_count": len(event_groups),
                    "lot_count": len(day_lots),
                    "random_lots_count": random_lots_by_day.get(day.isoformat(), 0),
                    "oliver_event_groups": oliver_event_groups[:3],
                    "oliver_more_count": max(0, len(oliver_event_groups) - 3),
                    "oliver_sale_count": len(oliver_event_groups),
                    "oliver_lot_count": sum(group["lot_count"] for group in oliver_event_groups),
                }
            )
        weeks.append(week_items)

    upcoming_query = summary_lots.filter(
        active=True, event_at__gte=today_start, event_at__lt=upcoming_end,
    )
    upcoming_lots = list(upcoming_query[:1000])
    # Previous/next must also reach days outside the displayed grid and
    # the capped Upcoming lists. Send dates only, keeping card loads lazy.
    oliver_names = [
        name for name in summary_lots.order_by().values_list("auction_house", flat=True).distinct()
        if is_oliver_house(name)
    ]
    oliver_filter = Q(auction_house__in=oliver_names) | SOULIS.catalog_filter() | CAZA.catalog_filter()
    oliver_upcoming_lots = list(upcoming_query.filter(oliver_filter)[:1000])
    navigation = {"catalog": [], "oliver": []}
    synced_lot_count = 0
    daily_counts = summary_lots.values(sale_day=TruncDate("event_at", tzinfo=zone)).annotate(
        total=Count("pk"), partners=Count("pk", filter=oliver_filter),
    ).order_by("sale_day")
    for row in daily_counts:
        iso = row["sale_day"].isoformat()
        navigation["catalog"].append(iso)
        if row["partners"]:
            navigation["oliver"].append(iso)
        synced_lot_count += row["total"]

    def upcoming_groups_for(lots, *, track_identity=False):
        upcoming_by_day_and_sale = {}
        for lot in lots:
            local_day = timezone.localtime(lot.event_at, zone).date()
            upcoming_by_day_and_sale.setdefault((local_day, _sale_identity(lot, sale_for)), []).append(lot)
        groups = []
        for (local_day, _identity), sale_lots in upcoming_by_day_and_sale.items():
            group = _group_lots(sale_lots, zone, sale_for, include_artists=False)[0]
            group["date_iso"] = local_day.isoformat()
            group["date_label"] = local_day.strftime("%a, %b %d").replace(" 0", " ")
            if track_identity:
                group["_calendar_sale_identity"] = _identity
            groups.append(group)
        groups.sort(key=lambda item: (item["date_iso"], item["sort_at"], item["auction_house"]))
        return groups[:10]

    visible_upcoming_groups = upcoming_groups_for(upcoming_lots, track_identity=True)
    oliver_upcoming_groups = upcoming_groups_for(oliver_upcoming_lots, track_identity=True)

    # The upcoming list is capped for display, but each date it can select must
    # include every lot even when the initial upcoming query stops at 1,000.
    upcoming_days = {group["date_iso"] for group in visible_upcoming_groups + oliver_upcoming_groups}
    if extra_day:
        # A saved gallery link can retain a different month in its return URL.
        upcoming_days.add(extra_day.isoformat())
        calendar_day_counts.setdefault(extra_day.isoformat(), {"lots": 0, "oliver_lots": 0})
    complete_day_lots = {day.isoformat(): lots for day, lots in lots_by_day.items()}
    for day_iso in sorted(upcoming_days):
        if day_iso in complete_day_lots:
            continue
        local_day = date.fromisoformat(day_iso)
        day_start, day_end = _utc_bounds(local_day, local_day + timedelta(days=1), zone)
        day_lots = list(summary_lots.filter(event_at__gte=day_start, event_at__lt=day_end))
        complete_day_lots[day_iso] = day_lots
        summarize_day(local_day, day_lots)

    # The capped queries choose each scope's ten sessions; complete day loads
    # supply counts and artists even if a session crossed the 1,000-lot boundary.
    for groups, oliver_only in ((visible_upcoming_groups, False), (oliver_upcoming_groups, True)):
        for group in groups:
            identity = group.pop("_calendar_sale_identity")
            sale_lots = [
                lot for lot in complete_day_lots[group["date_iso"]]
                if lot.active and (not oliver_only or oliver_lot_house(lot))
                and _sale_identity(lot, sale_for) == identity
            ]
            if sale_lots:
                group.update(_group_lots(sale_lots, zone, sale_for)[0])

    in_month_days = sorted(day for day in lots_by_day if selected_month <= day < following_month)
    if now_local.date() in in_month_days:
        initial_day = now_local.date().isoformat()
    elif in_month_days:
        initial_day = in_month_days[0].isoformat()
    elif random_days := sorted(day for day in random_lots_by_day if day.startswith(selected_month.isoformat()[:7])):
        initial_day = now_local.date().isoformat() if now_local.date().isoformat() in random_days else random_days[0]
    elif visible_upcoming_groups:
        initial_day = visible_upcoming_groups[0]["date_iso"]
    else:
        initial_day = next(iter(calendar_day_counts), "")
    oliver_in_month_days = [
        day for day in in_month_days
        if calendar_day_counts[day.isoformat()]["oliver_lots"]
    ]
    if now_local.date() in oliver_in_month_days:
        initial_oliver_day = now_local.date().isoformat()
    elif oliver_in_month_days:
        initial_oliver_day = oliver_in_month_days[0].isoformat()
    elif oliver_upcoming_groups:
        initial_oliver_day = oliver_upcoming_groups[0]["date_iso"]
    else:
        initial_oliver_day = initial_day

    overview = {
        "month_title": selected_month.strftime("%B %Y"),
        "month_value": selected_month.strftime("%Y-%m"),
        "previous_month": _previous_month(selected_month).strftime("%Y-%m"),
        "next_month": following_month.strftime("%Y-%m"),
        "weeks": weeks,
        "calendar_day_counts": calendar_day_counts,
        "calendar_sales_data": calendar_sales_data,
        "oliver_calendar_sales_data": oliver_calendar_sales_data,
        "initial_day": initial_day,
        "initial_oliver_day": initial_oliver_day,
        "upcoming_groups": visible_upcoming_groups,
        "oliver_upcoming_groups": oliver_upcoming_groups,
        "synced_lot_count": synced_lot_count,
        "catalog_navigation": navigation,
        "random_lots_by_day": random_lots_by_day,
    }
    if revision is not None:
        _month_overviews.set(key, overview)
    return overview


@never_cache
@staff_member_required
@gzip_page
def auction_calendar(request):
    zone = _calendar_zone()
    now_local = timezone.localtime(timezone.now(), zone)
    requested_date = _calendar_requested_date(request.GET.get("day", ""))
    # A shared research link can name its day without a separate month parameter.
    selected_month = _month_start(
        request.GET.get("month") or (request.GET.get("day") or "")[:7],
        now_local.date(),
    )
    month_weeks = month_calendar.Calendar(firstweekday=0).monthdatescalendar(selected_month.year, selected_month.month)
    extra_day = None
    if (requested_date and (request.GET.get("collection") == "random" or request.GET.get("view") == "research")
            and not month_weeks[0][0] <= requested_date <= month_weeks[-1][-1]):
        extra_day = requested_date
    overview = _calendar_overview(request, selected_month, month_weeks, now_local, zone, extra_day)
    calendar_day_counts = overview["calendar_day_counts"]
    active_email_batch = AuctionEmailBatch.objects.filter(is_active=True).first()
    selected_lot_ids = set(active_email_batch.items.values_list("lot_id", flat=True)) if active_email_batch else set()
    research_queue_state = selected_queue_state()

    view = request.GET.get("view")
    if requested_date and (month_weeks[0][0] <= requested_date <= month_weeks[-1][-1]
                           or requested_date.isoformat() in calendar_day_counts):
        starting_day = requested_date.isoformat()
    else:
        starting_day = overview["initial_oliver_day" if view == "oliver-calendar" else "initial_day"]
    calendar_data = {}
    retained_research_lot = None
    if starting_day:
        count = calendar_day_counts.get(starting_day, {}).get("lots", 0)
        if count == 0 and view != "research":
            calendar_data[starting_day] = []
        elif view in {"catalog", "research", "oliver"} or count <= CALENDAR_INLINE_SIDEBAR_LIMIT:
            detail = _day_lot_data(request, date.fromisoformat(starting_day), zone, selected_lot_ids, research_queue_state)
            calendar_data[starting_day] = detail["lots"]
            retained_research_lot = detail["retained_research_lot"]

    email_recipients = _email_recipient_choices(active_email_batch)

    context = {
        **overview,
        "calendar_data": calendar_data,
        "retained_research_lot": retained_research_lot,
        "timezone_label": settings.CALENDAR_TIME_ZONE.replace("_", " "),
        "calendar_timezone": str(zone),
        "market_review_start": FIRST_REVIEW_DAY.isoformat(),
        "oliver_house_count": len(oliver_house_names()),
        "oliver_house_names": list(oliver_house_names()),
        "random_lots_count": overview["random_lots_by_day"].get(starting_day, 0),
        "limited_edition_max": LIMITED_EDITION_MAX,
        "email_batch": active_email_batch,
        "email_selected_count": len(selected_lot_ids),
        "research_queue_count": len(research_queue_state),
        "email_recipient_choices": email_recipients,
        "email_configuration_warnings": configuration_warnings(),
    }
    return render(request, "calendar/calendar.html", context)


def _calendar_redirect(request):
    month_value = _month_start(request.POST.get("month"), _calendar_zone_today()).strftime("%Y-%m")
    return redirect(f"{reverse('auction_calendar')}?month={month_value}")


def _calendar_zone_today() -> date:
    return timezone.localtime(timezone.now(), _calendar_zone()).date()


def _validated_artprice_url(value: object) -> str:
    candidate = str(value or "").strip()
    if not candidate:
        return ""
    if len(candidate) > 2000:
        raise ValueError("The Artprice link is too long.")
    try:
        URLValidator(schemes=("https",))(candidate)
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except (ValidationError, ValueError):
        raise ValueError("Enter a valid secure artprice.com link.") from None
    if (
        parsed.scheme.lower() != "https"
        or not (host == "artprice.com" or host.endswith(".artprice.com"))
        or parsed.username
        or parsed.password
        or port not in (None, 443)
    ):
        raise ValueError("Enter a valid secure artprice.com link.")
    return candidate


def _validated_artist_artprice_url(value: object) -> str:
    """Validate an imported Artprice artist URL without rewriting its query."""

    candidate = str(value or "").strip()
    if not candidate:
        return ""
    if len(candidate) > 2000:
        raise ValueError("The imported Artprice artist link is too long.")
    try:
        URLValidator(schemes=("http", "https"))(candidate)
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except (ValidationError, ValueError):
        raise ValueError("Enter a valid Artprice artist link.") from None
    expected_ports = {None, 443} if parsed.scheme.lower() == "https" else {None, 80}
    if (
        parsed.scheme.lower() not in {"http", "https"}
        or host not in {"artprice.com", "www.artprice.com"}
        or parsed.username
        or parsed.password
        or port not in expected_ports
        or not re.match(r"^/artist/\d+/[^/?#]+(?:/|$)", parsed.path or "", re.IGNORECASE)
    ):
        raise ValueError("Enter a valid Artprice artist link.")
    return candidate


def _active_email_batch_for_update(*, create: bool = False) -> AuctionEmailBatch | None:
    batch = AuctionEmailBatch.objects.select_for_update().filter(is_active=True).first()
    if batch is None and create:
        batch, _created = AuctionEmailBatch.objects.get_or_create(
            is_active=True,
            defaults={"status": AuctionEmailBatch.Status.DRAFT},
        )
        batch = AuctionEmailBatch.objects.select_for_update().get(pk=batch.pk)
    return batch


def _batch_selected_count(batch: AuctionEmailBatch | None) -> int:
    return batch.items.count() if batch else 0


@staff_member_required
@require_POST
def update_auction_lot_artprice_link(request, lot_id: int):
    try:
        artprice_url = _validated_artprice_url(request.POST.get("artprice_url"))
    except ValueError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)

    with transaction.atomic():
        lot = get_object_or_404(AuctionWatchLot.objects.select_for_update(), pk=lot_id)
        batch = _active_email_batch_for_update()
        selected_item = (
            batch.items.filter(lot=lot).first()
            if batch
            else None
        )
        if (
            selected_item
            and batch.status == AuctionEmailBatch.Status.SENDING
            and lot.artprice_url != artprice_url
        ):
            return JsonResponse(
                {"ok": False, "error": "This lot cannot be changed while its email batch is sending."},
                status=409,
            )
        if lot.artprice_url != artprice_url:
            lot.artprice_url = artprice_url
            lot.save(update_fields=("artprice_url",))
        if not artprice_url and selected_item:
            selected_item.delete()
        selected = bool(artprice_url and selected_item)
        selected_count = _batch_selected_count(batch)

    return JsonResponse(
        {
            "ok": True,
            "artprice_url": artprice_url,
            "email_tray_selected": selected,
            "selected_count": selected_count,
            "message": "Artprice link saved." if artprice_url else "Artprice link removed.",
        }
    )


@staff_member_required
@require_POST
def update_auction_email_selection(request, lot_id: int):
    submitted = str(request.POST.get("selected", "")).strip().casefold()
    if submitted not in {"true", "false", "1", "0", "on", "off"}:
        return JsonResponse({"ok": False, "error": "Choose whether to include this lot."}, status=400)
    selected = submitted in {"true", "1", "on"}

    with transaction.atomic():
        lot = get_object_or_404(AuctionWatchLot.objects.select_for_update(), pk=lot_id)
        retained_context = (
            request.GET.get("retained_for") == str(lot.superseded_by_id)
            and lot.superseded_by_id is not None
            and AuctionWatchLot.objects.filter(pk=lot.superseded_by_id, superseded_by__isnull=True).exists()
        )
        if selected and lot.superseded_by_id is not None and not retained_context:
            return JsonResponse(
                {"ok": False, "error": "This listing was replaced. Reload the Calendar to select the current lot."},
                status=409,
            )
        batch = _active_email_batch_for_update(create=selected)
        if batch and batch.status == AuctionEmailBatch.Status.SENDING:
            return JsonResponse(
                {"ok": False, "error": "The Email Tray cannot be changed while it is sending."},
                status=409,
            )
        if selected:
            if not lot.artprice_url:
                return JsonResponse(
                    {"ok": False, "error": "Save an Artprice link before including this lot."},
                    status=400,
                )
            try:
                _validated_artprice_url(lot.artprice_url)
            except ValueError:
                return JsonResponse(
                    {"ok": False, "error": "This lot does not have a valid saved Artprice link."},
                    status=400,
                )
            AuctionEmailBatchItem.objects.get_or_create(
                batch=batch,
                lot=lot,
                defaults={"selected_by": request.user},
            )
        elif batch:
            batch.items.filter(lot=lot).delete()

        selected_count = _batch_selected_count(batch)

    return JsonResponse(
        {
            "ok": True,
            "selected": selected,
            "selected_count": selected_count,
            "message": "Lot added to the Email Tray." if selected else "Lot removed from the Email Tray.",
        }
    )


class _ArtpriceAnalysisRequestError(ValueError):
    def __init__(self, message: str, *, status: int = 400):
        super().__init__(message)
        self.status = status


def _analysis_options(post_data) -> dict:
    def submitted(name: str, default):
        value = post_data.get(name)
        if value is None:
            return default
        return value.strip() if isinstance(value, str) else value

    manual_resale_value = submitted("manual_resale_value", None)
    if manual_resale_value == "":
        manual_resale_value = None

    method = post_data.get("method")
    if method is None:
        method = post_data.get("resale_method")
    if method is None:
        method = "median"
    elif isinstance(method, str):
        method = method.strip()

    return {
        "method": method,
        "manual_resale_value": manual_resale_value,
        "recent_count": submitted("recent_count", 3),
        "inbound_shipping": submitted("inbound_shipping", 200),
        "target_profit": submitted("target_profit", 100),
        "seller_commission_pct": submitted("seller_commission_pct", 0),
        "outbound_shipping": submitted("outbound_shipping", 0),
        "other_resale_costs": submitted("other_resale_costs", 0),
        "premium_min": submitted("premium_min", 23),
        "premium_max": submitted("premium_max", 35),
    }


def _uploaded_artprice_html(request) -> tuple[str, str]:
    upload = request.FILES.get("artprice_html")
    if upload is None:
        raise _ArtpriceAnalysisRequestError("Choose a saved Artprice HTML file to analyze.")

    filename, html_text, _images = _read_artprice_upload(upload)
    return filename, html_text


def _read_artprice_upload(upload, companion_files=None) -> tuple[str, str, dict[str, bytes]]:
    source_filename = Path(str(upload.name or "")).name
    extension = Path(source_filename).suffix.casefold()
    images = {}
    if extension == ".zip":
        try:
            source_filename, raw_html, images = read_artprice_saved_page(upload)
        except ValueError as exc:
            raise _ArtpriceAnalysisRequestError(str(exc)) from None
    elif extension in {".html", ".htm"}:
        try:
            raw_html = upload.read(MAX_ARTPRICE_HTML_BYTES + 1)
        except (OSError, ValueError):
            raise _ArtpriceAnalysisRequestError("The uploaded Artprice HTML file could not be read.") from None
    else:
        raise _ArtpriceAnalysisRequestError("Choose a saved Artprice .html, .htm, or .zip file.")
    if len(raw_html) > MAX_ARTPRICE_HTML_BYTES:
        raise _ArtpriceAnalysisRequestError(
            "The Artprice HTML file must be 5 MB or smaller.",
            status=413,
        )

    html_text = raw_html.decode("utf-8", errors="replace")
    if not any(marker in html_text for marker in (ARTPRICE_PRELOADED_STATE_MARKER, ARTPRICE_REACT_STORE_MARKER)):
        raise _ArtpriceAnalysisRequestError(
            "The file does not contain Artprice preloaded or saved results data. Save the Artprice results page and try again."
        )
    if companion_files:
        try:
            images = read_artprice_companion_images(source_filename, html_text, companion_files)
        except ValueError as exc:
            raise _ArtpriceAnalysisRequestError(str(exc)) from None
    return source_filename[-255:], html_text, images


def _artprice_companions_by_page(uploads, paths, image_files):
    """Match each photo folder to exactly one HTML page, leaving ZIPs self-contained."""
    if len(paths) != len(image_files) or len(set(paths)) != len(paths):
        raise _ArtpriceAnalysisRequestError("Select the saved HTML page's matching _files folder.")

    pages_by_folder = defaultdict(list)
    for upload in uploads:
        page = Path(upload.name)
        if page.suffix.casefold() in {".html", ".htm"}:
            pages_by_folder[page.stem + "_files"].append(upload.name)

    companions = defaultdict(dict)
    for path, image in zip(paths, image_files):
        folder, _, relative = path.partition("/")
        pages = pages_by_folder.get(folder, [])
        if (
            len(pages) != 1 or not relative or not _safe_member_name(path)
            or relative.rsplit("/", 1)[-1] != image.name
        ):
            raise _ArtpriceAnalysisRequestError("Select the saved HTML page's matching _files folder.")
        companions[pages[0]][path] = image
    return companions


def _uploaded_artprice_sources(request) -> tuple[list[dict], dict[str, bytes], dict[str, bool]]:
    uploads = request.FILES.getlist("artprice_html")
    if not uploads:
        raise _ArtpriceAnalysisRequestError("Choose saved Artprice HTML files to analyze.")
    if len(uploads) > MAX_ARTPRICE_SOURCES:
        raise _ArtpriceAnalysisRequestError("Save up to 10 Artprice HTML files per lot.")
    image_files = request.FILES.getlist("artprice_companion_image")
    if sum(upload.size for upload in uploads + image_files) > MAX_ARTPRICE_UPLOAD_BYTES:
        raise _ArtpriceAnalysisRequestError("Upload at most 25 MB of Artprice files at a time.", status=413)
    companions = _artprice_companions_by_page(
        uploads, request.POST.getlist("artprice_companion_path"), image_files,
    )
    sources = []
    pending_images = {}
    visual_photo_expected = {}
    expanded_html_bytes = 0
    for upload in uploads:
        filename, html_text, images = _read_artprice_upload(upload, companions.get(upload.name))
        html_bytes = html_text.encode("utf-8")
        expanded_html_bytes += len(html_bytes)
        if expanded_html_bytes > MAX_ARTPRICE_UPLOAD_BYTES:
            raise _ArtpriceAnalysisRequestError("Upload at most 25 MB of Artprice HTML at a time.", status=413)
        try:
            currency, comparables = artprice_html_comparables(html_text)
        except ArtpriceAnalysisError as exc:
            raise _ArtpriceAnalysisRequestError(f"{filename}: {exc}") from None
        visual = (comparables[0].get("provider_url") or "").startswith(VISUAL_LOT_URL_PREFIX)
        placeholders = visual_sales_without_photos(html_text) if visual else set()
        for comparable in comparables:
            identifier = comparable.get("provider_id")
            if visual:
                # Overlapping pages may include a photo for a sale another page omitted.
                visual_photo_expected[identifier] = (
                    identifier not in placeholders or visual_photo_expected.get(identifier, False)
                )
            content = images.get(identifier)
            if content is not None:
                url = saved_artprice_image_url(content)
                comparable["image_url"] = url
                pending_images[url] = content
        if sum(map(len, pending_images.values())) > MAX_ARTPRICE_UPLOAD_BYTES:
            raise _ArtpriceAnalysisRequestError("Upload at most 25 MB of saved artwork at a time.", status=413)
        sources.append({
            "id": hashlib.sha256(html_bytes).hexdigest(),
            "filename": filename,
            "currency": currency,
            "visual_search": visual,
            "comparables": comparables,
            "uploaded_at": timezone.now().isoformat(),
        })
    return sources, pending_images, visual_photo_expected


def _visual_photo_status(expected, comparables):
    """Count each visible sale once, including photos already on the lot."""
    counts = {"saved": 0, "missing": 0, "unavailable": 0}
    for row in comparables:
        identifier = row.get("provider_id")
        if identifier in expected:
            if row.get("image_url"):
                counts["saved"] += 1
            else:
                counts["missing" if expected[identifier] else "unavailable"] += 1
    return counts


def _stored_artprice_sources(analysis: AuctionMaxBidAnalysis) -> list[dict]:
    if analysis.sources:
        return analysis.sources
    return [{
        "id": f"legacy-{analysis.pk}",
        "filename": analysis.source_filename,
        "currency": analysis.currency,
        "comparables": analysis.comparables,
        "uploaded_at": analysis.updated_at.isoformat(),
    }]


def _with_artprice_images(records: list[dict], fresh_records: list[dict]) -> list[dict]:
    """Enrich identical saved evidence without replacing its prices or identity."""
    def key(record):
        return ("id", str(record["provider_id"])) if record.get("provider_id") else artprice_sale_identity(record)

    images = {
        key(record): url for record in fresh_records
        if (url := _artprice_image_url(record.get("image_url")))
    }
    refreshed = []
    for record in records:
        image = images.get(key(record))
        current = _artprice_image_url(record.get("image_url"))
        if image and (not current or (is_saved_artprice_image_url(image) and not is_saved_artprice_image_url(current))):
            record = {**record, "image_url": image}
        refreshed.append(record)
    return refreshed


def _refresh_artprice_images_only(lot: AuctionWatchLot, analysis: AuctionMaxBidAnalysis, sources: list[dict]):
    """Same-file uploads recover thumbnails without recalculating saved bids."""
    analysis.sources = sources
    analysis.comparables = _with_artprice_images(analysis.comparables, merge_artprice_sources(sources))
    analysis.save(update_fields=("sources", "comparables"))
    saved = LiveArtResaleAnalysis.objects.select_for_update().filter(lot=lot).first()
    if saved is not None:
        images = {item["id"]: item["image_url"] for item in _artprice_candidates(lot) if item.get("image_url")}
        saved.candidates = [
            {**item, "image_url": images[str(item.get("id"))]}
            if item.get("provider") == "Artprice" and str(item.get("id")) in images else item
            for item in saved.candidates
        ]
        saved.save(update_fields=("candidates",))


def _source_descriptions(analysis: AuctionMaxBidAnalysis) -> list[dict]:
    return [{
        "id": source["id"], "filename": source["filename"],
        "currency": source["currency"], "sold_records_count": len(source["comparables"]),
        "uploaded_at": source["uploaded_at"],
    } for source in _stored_artprice_sources(analysis)]


def _saved_artprice_options(analysis: AuctionMaxBidAnalysis) -> dict:
    return {
        "method": analysis.resale_method,
        **{field: getattr(analysis, field) for field in (
            "manual_resale_value", "recent_count", "inbound_shipping", "target_profit",
            "seller_commission_pct", "outbound_shipping", "other_resale_costs", "premium_min", "premium_max",
        )},
    }


def _stored_decimal(value, *, nullable: bool = False) -> Decimal | None:
    if value is None and nullable:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise _ArtpriceAnalysisRequestError("The Artprice analysis produced an invalid normalized result.") from None
    if not result.is_finite():
        raise _ArtpriceAnalysisRequestError("The Artprice analysis produced an invalid normalized result.")
    return result.quantize(Decimal("0.01"))


def _analysis_model_defaults(result: dict, *, source_filename: str, created_by) -> dict:
    assumptions = result.get("assumptions")
    comparables = result.get("comparables")
    bid_rows = result.get("bid_rows")
    if (
        not isinstance(assumptions, dict)
        or not isinstance(comparables, list)
        or not isinstance(bid_rows, list)
    ):
        raise _ArtpriceAnalysisRequestError("The Artprice analysis produced an invalid normalized result.")

    try:
        return {
            "source_filename": source_filename,
            "currency": str(result["currency"]),
            "resale_method": str(result["method"]),
            "manual_resale_value": _stored_decimal(
                assumptions.get("manual_resale_value"),
                nullable=True,
            ),
            "recent_count": int(assumptions["recent_count"]),
            "expected_resale_hammer": _stored_decimal(result["expected_resale_hammer"]),
            "net_resale_proceeds": _stored_decimal(result["net_resale_proceeds"]),
            "inbound_shipping": _stored_decimal(assumptions["inbound_shipping"]),
            "target_profit": _stored_decimal(assumptions["target_profit"]),
            "seller_commission_pct": _stored_decimal(assumptions["seller_commission_pct"]),
            "outbound_shipping": _stored_decimal(assumptions["outbound_shipping"]),
            "other_resale_costs": _stored_decimal(assumptions["other_resale_costs"]),
            "premium_min": int(assumptions["premium_min"]),
            "premium_max": int(assumptions["premium_max"]),
            "sold_records_count": int(result["sold_records_count"]),
            "comparables": comparables,
            "bid_rows": bid_rows,
            "created_by": created_by,
        }
    except (KeyError, TypeError, ValueError, OverflowError):
        raise _ArtpriceAnalysisRequestError("The Artprice analysis produced an invalid normalized result.") from None


def _replace_artprice_analysis(
    lot: AuctionWatchLot,
    result: dict,
    *,
    source_filename: str,
    created_by,
    sources: list[dict] | None = None,
) -> AuctionMaxBidAnalysis:
    defaults = _analysis_model_defaults(
        result,
        source_filename=source_filename,
        created_by=created_by,
    )
    if sources is not None:
        defaults["sources"] = sources
    with transaction.atomic():
        analysis, _created = AuctionMaxBidAnalysis.objects.update_or_create(
            lot=lot,
            defaults=defaults,
        )
    return analysis


def _decimal_json(value: Decimal | None) -> str | None:
    if value is None:
        return None
    return f"{value.quantize(Decimal('0.01')):.2f}"


def _analysis_json(analysis: AuctionMaxBidAnalysis) -> dict:
    updated_at = analysis.updated_at.isoformat()
    sources = _source_descriptions(analysis)
    raw_count = sum(source["sold_records_count"] for source in sources)
    return {
        "source_filename": analysis.source_filename,
        "sources": sources,
        # The merged estimate fills missing descriptions from overlapping files.
        # Keep the ledger faithful to what each individual file actually said.
        "source_ledger": [
            {**description, "comparables": source["comparables"]}
            for description, source in zip(sources, _stored_artprice_sources(analysis))
        ],
        "source_count": len(sources),
        "raw_sold_records_count": raw_count,
        "duplicate_records_count": max(0, raw_count - analysis.sold_records_count),
        "currency": analysis.currency,
        "sold_records_count": analysis.sold_records_count,
        "method": analysis.resale_method,
        "expected_resale_hammer": _decimal_json(analysis.expected_resale_hammer),
        "net_resale_proceeds": _decimal_json(analysis.net_resale_proceeds),
        "assumptions": {
            "manual_resale_value": _decimal_json(analysis.manual_resale_value),
            "recent_count": analysis.recent_count,
            "inbound_shipping": _decimal_json(analysis.inbound_shipping),
            "target_profit": _decimal_json(analysis.target_profit),
            "seller_commission_pct": _decimal_json(analysis.seller_commission_pct),
            "outbound_shipping": _decimal_json(analysis.outbound_shipping),
            "other_resale_costs": _decimal_json(analysis.other_resale_costs),
            "premium_min": analysis.premium_min,
            "premium_max": analysis.premium_max,
        },
        "comparables": analysis.comparables,
        "bid_rows": analysis.bid_rows,
        "no_positive_bid": not bool(analysis.bid_rows),
        "created_at": analysis.created_at.isoformat(),
        "updated_at": updated_at,
        "last_analyzed_at": updated_at,
    }


def _artprice_candidates(lot: AuctionWatchLot) -> list[dict]:
    """Adapt the saved, normalized Artprice hammers for the resale comp review.

    The upload is already tied to this private Calendar lot.  Historical saved
    comparables have fewer descriptive fields than newer Artprice pages, so
    missing attributes stay visible. Selection is resolved against saved choices.
    """

    analysis = AuctionMaxBidAnalysis.objects.filter(lot=lot).first()
    if analysis is None:
        return []
    currency = str(analysis.currency or "").strip().upper()
    sources = _stored_artprice_sources(analysis)
    legacy_source = sources[0]
    visual_sources = {source["id"] for source in sources if source.get("visual_search")}
    candidates = []
    seen_ids = set()
    for comparable in analysis.comparables if isinstance(analysis.comparables, list) else []:
        if not isinstance(comparable, dict):
            continue
        provider_id = str(comparable.get("provider_id") or "").strip() or None
        identity = provider_id or hashlib.sha256(
            json.dumps(
                [comparable.get(key) for key in ("sale_date", "auction_house", "lot_number", "title", "hammer_price")],
                sort_keys=True,
                default=str,
            ).encode("utf-8")
        ).hexdigest()[:20]
        candidate_id = f"artprice:{identity}"
        if candidate_id in seen_ids:
            continue
        seen_ids.add(candidate_id)

        raw_hammer = comparable.get("hammer_price")
        try:
            hammer = Decimal(str(raw_hammer))
        except (InvalidOperation, TypeError, ValueError):
            hammer = None
        valid_hammer = bool(hammer is not None and hammer.is_finite() and 0 < hammer <= Decimal("1000000000000"))
        has_usd_hammer = bool(currency == "USD" and valid_hammer)
        artist = str(comparable.get("artist") or "").strip() or None
        calendar_artist = (lot.artist or lot.artist_watchlist_name or "").strip()
        # Uploaded comparables are the user's chosen evidence. Artist identity
        # is useful review context, never an eligibility requirement.
        artist_conflict = bool(
            artist and calendar_artist and not liveart_artist_names_match(artist, calendar_artist)
        )
        # A visual similarity search can return other artists and collaborations.
        # Keep them available for manual use. An overlapping standard search
        # still carries the user's original choice of evidence.
        source_ids = comparable.get("source_ids") or [legacy_source["id"]]
        requires_review = set(source_ids) <= visual_sources and (
            not artist or not calendar_artist or artist_conflict
        )
        source_url = _artprice_lot_url(comparable.get("provider_url"))

        medium = str(comparable.get("medium") or "").strip() or None
        edition = str(comparable.get("edition") or "").strip() or None
        size = str(comparable.get("size") or "").strip() or None
        signature = str(comparable.get("signature") or "").strip() or None
        condition = str(comparable.get("condition") or "").strip() or None
        location = str(comparable.get("location") or "").strip() or None
        differences = {}
        for field, subject, comp in (
            ("medium", lot.medium, medium),
            ("edition", None, edition),
            ("signature", None, signature),
            ("size", None, size),
            ("condition", None, condition),
        ):
            subject = str(subject or "").strip() or None
            differences[field] = {
                "subject": subject,
                "comp": comp,
                "status": (
                    "unknown" if not subject or not comp else
                    "same" if subject.casefold() == comp.casefold() else "different"
                ),
            }
        missing = [
            field for field, value in (
                ("provider_id", provider_id), ("provider_url", source_url),
                ("artist", artist), ("title", comparable.get("title")),
                ("auction_house", comparable.get("auction_house")),
                ("lot_number", comparable.get("lot_number")),
                ("sale_date", comparable.get("sale_date")),
                ("medium", medium), ("edition", edition),
                ("signature", signature), ("size", size), ("condition", condition),
                ("location", location),
            ) if not value
        ]
        if not valid_hammer:
            missing.append("verified_hammer")
        exclusions = []
        if currency != "USD":
            exclusions.append("Original currency is not USD; no verified USD hammer conversion is available")
        if not valid_hammer:
            exclusions.append("No positive numeric hammer price")
        notes = []
        if artist_conflict:
            notes.append("Artprice artist differs from this Calendar artist")
        if artist is None:
            notes.append("Artist is not recorded in this saved Artprice result; verify before selecting")
        candidates.append({
            "id": candidate_id,
            "sale_identity": json.dumps(artprice_sale_identity(comparable), separators=(",", ":")),
            "provider": "Artprice",
            "provider_id": provider_id,
            "provider_url": source_url,
            "source_id": provider_id,
            "source_url": source_url,
            "image_url": _artprice_image_url(comparable.get("image_url")),
            "source_filename": (comparable.get("source_filenames") or [analysis.source_filename])[0],
            "source_filenames": comparable.get("source_filenames") or [analysis.source_filename],
            "source_ids": source_ids,
            **({"requires_artist_review": True} if requires_review else {}),
            "match_type": "artprice_html",
            "status": "sold",
            "sale_date": str(comparable.get("sale_date") or ""),
            "auction_house": str(comparable.get("auction_house") or ""),
            "lot_number": str(comparable.get("lot_number") or ""),
            "artist": artist,
            "title": str(comparable.get("title") or ""),
            "hammer_usd": f"{hammer:.2f}" if has_usd_hammer else None,
            "original_hammer": f"{hammer:.2f}" if valid_hammer else None,
            "original_currency": currency or None,
            "medium": medium,
            "edition": edition,
            "signature": signature,
            "size": size,
            "condition": condition,
            "location": location,
            "differences": differences,
            "missing_data": missing,
            "credible": has_usd_hammer,
            "selectable": has_usd_hammer,
            "selected": False,
            "exclusion_reasons": exclusions,
            "match_notes": notes,
            "retrieved_at": analysis.updated_at.isoformat(),
        })
    return candidates


def _merged_resale_candidates(lot: AuctionWatchLot, candidates: object) -> list[dict]:
    liveart = [
        {**item, "manual_selectable": manual_review_eligible(item, lot)}
        for item in candidates if isinstance(item, dict) and item.get("provider") != "Artprice"
    ] if isinstance(candidates, list) else []
    return liveart + _artprice_candidates(lot)


def _selected_resale_ids(
    candidates: list[dict],
    selected_ids: list[str | int],
    *,
    previous_candidates: list[dict] | None = None,
    initialize_artprice: bool = False,
) -> list[str]:
    """Include eligible new Artprice sales while retaining explicit later choices."""

    allowed = {str(item.get("id")) for item in candidates if resale_candidate_selectable(item) and item.get("status") == "sold"}
    requested = {str(item) for item in selected_ids}
    previous_artprice_by_sale = {
        artprice_sale_identity({**item, "hammer_price": item.get("hammer_usd")}): str(item.get("id"))
        for item in previous_candidates or [] if item.get("provider") == "Artprice"
    }
    carried_ids = []
    retained_artprice_ids = set()
    for item in candidates:
        if item.get("provider") != "Artprice":
            continue
        previous_id = previous_artprice_by_sale.get(artprice_sale_identity({**item, "hammer_price": item.get("hammer_usd")}))
        if previous_id is not None:
            retained_artprice_ids.add(str(item.get("id")))
            if previous_id in requested:
                carried_ids.append(str(item.get("id")))
    selected = list(dict.fromkeys(str(item) for item in [*selected_ids, *carried_ids] if str(item) in allowed))[:MAX_SELECTED_RESALE_COMPS]
    previous_artprice_ids = {
        str(item.get("id")) for item in previous_candidates or [] if item.get("provider") == "Artprice"
    } | retained_artprice_ids
    for candidate in candidates:
        identifier = str(candidate.get("id"))
        if (
            candidate.get("provider") == "Artprice"
            and identifier in allowed
            and not candidate.get("requires_artist_review")
            and identifier not in selected
            and (initialize_artprice or identifier not in previous_artprice_ids)
            and len(selected) < MAX_SELECTED_RESALE_COMPS
        ):
            selected.append(identifier)
    return selected


def _candidates_with_selection(candidates: list[dict], selected_ids: list[str]) -> list[dict]:
    selected = set(selected_ids)
    return [{**candidate, "selected": str(candidate.get("id")) in selected} for candidate in candidates]


def _initialize_legacy_artprice(saved: LiveArtResaleAnalysis | None) -> bool:
    if saved is None:
        return True
    return not saved.source_summary and not any(
        str(item).startswith("artprice:") for item in saved.selected_ids
    ) and not any(
        isinstance(item, dict) and item.get("provider") == "Artprice"
        for item in saved.candidates
    )


def _lot_resale_scenarios(
    lot: AuctionWatchLot, candidates: list[dict], selected_ids: list[str], assumptions: dict,
    *, allow_unestimable: bool = False,
) -> tuple[dict, list[dict], dict]:
    artprice = AuctionMaxBidAnalysis.objects.filter(lot=lot).first()
    return build_scenarios_with_sources(
        candidates,
        selected_ids,
        assumptions,
        artprice_sold_count=artprice.sold_records_count if artprice is not None else 0,
        artprice_source_filename=artprice.source_filename if artprice is not None else None,
        artprice_sources=_source_descriptions(artprice) if artprice is not None else [],
        artprice_analysis_updated_at=artprice.updated_at.isoformat() if artprice is not None else None,
        allow_unestimable=allow_unestimable,
    )


def _refresh_saved_resale_from_artprice(lot: AuctionWatchLot) -> LiveArtResaleAnalysis | None:
    """Refresh the saved evidence and record any unavailable estimate."""

    saved = LiveArtResaleAnalysis.objects.filter(lot=lot).first()
    if saved is None:
        return None
    candidates = _merged_resale_candidates(lot, saved.candidates)
    selected_ids = _selected_resale_ids(
        candidates, saved.selected_ids,
        previous_candidates=saved.candidates,
        initialize_artprice=_initialize_legacy_artprice(saved),
    )
    candidates = _candidates_with_selection(candidates, selected_ids)
    assumptions, scenarios, source_summary = _lot_resale_scenarios(
        lot, candidates, selected_ids, saved.assumptions, allow_unestimable=True,
    )
    if (
        saved.candidates != candidates or saved.selected_ids != selected_ids
        or saved.assumptions != assumptions or saved.scenarios != scenarios
        or saved.source_summary != source_summary
    ):
        saved.candidates = candidates
        saved.selected_ids = selected_ids
        saved.assumptions = assumptions
        saved.scenarios = scenarios
        saved.source_summary = source_summary
        saved.save(update_fields=("candidates", "selected_ids", "assumptions", "scenarios", "source_summary", "updated_at"))
    return saved


@staff_member_required
@require_http_methods(["GET", "POST"])
def auction_lot_artprice_analysis(request, lot_id: int):
    lot = AuctionWatchLot.objects.filter(pk=lot_id).first()
    if lot is None:
        return JsonResponse({"ok": False, "error": "Auction lot not found."}, status=404)

    if request.method == "GET":
        analysis = AuctionMaxBidAnalysis.objects.filter(lot=lot).first()
        return JsonResponse(
            {
                "ok": True,
                "analysis": _analysis_json(analysis) if analysis is not None else None,
            }
        )

    action = str(request.POST.get("action") or "").strip().casefold()
    try:
        if action in {"analyze", "add_sources"}:
            uploaded_sources, pending_images, visual_photo_expected = _uploaded_artprice_sources(request)
            with transaction.atomic():
                # Serialize edits of this lot so simultaneous additions cannot lose a file.
                AuctionWatchLot.objects.select_for_update().get(pk=lot.pk)
                existing = AuctionMaxBidAnalysis.objects.filter(lot=lot).first()
                sources = _stored_artprice_sources(existing) if action == "add_sources" and existing else []
                existing_ids = {source["id"] for source in sources}
                sources = list(sources)
                images_only = bool(existing and sources and all(source["id"] in existing_ids for source in uploaded_sources))
                for source in uploaded_sources:
                    if source["id"] not in existing_ids:
                        sources.append(source)
                        existing_ids.add(source["id"])
                    else:
                        sources = [
                            {**saved, "comparables": _with_artprice_images(saved["comparables"], source["comparables"])}
                            if saved["id"] == source["id"] else saved for saved in sources
                        ]
                if len(sources) > MAX_ARTPRICE_SOURCES:
                    raise _ArtpriceAnalysisRequestError("Save up to 10 Artprice HTML files per lot. Remove a saved file before adding more.")
                if images_only:
                    analysis = existing
                    _refresh_artprice_images_only(lot, analysis, sources)
                else:
                    result = analyze_artprice_comparables(
                        merge_artprice_sources(sources), currency="USD",
                        allow_no_bid=True, **_analysis_options(request.POST),
                    )
                    analysis = _replace_artprice_analysis(
                        lot,
                        result,
                        source_filename=sources[0]["filename"],
                        created_by=request.user,
                        sources=sources,
                    )
                    _refresh_saved_resale_from_artprice(lot)
                try:
                    for content in pending_images.values():
                        store_saved_artprice_image(content)
                except OSError:
                    raise _ArtpriceAnalysisRequestError("The sale images could not be saved. Try the upload again.", status=503) from None
            return JsonResponse(
                {
                    "ok": True,
                    "analysis": _analysis_json(analysis),
                    "visual_photo_status": _visual_photo_status(visual_photo_expected, analysis.comparables),
                    "message": "Saved source images refreshed; bids and selections are unchanged." if images_only else "Artprice analysis saved.",
                }
            )

        if action == "recalculate":
            with transaction.atomic():
                AuctionWatchLot.objects.select_for_update().get(pk=lot.pk)
                existing = AuctionMaxBidAnalysis.objects.filter(lot=lot).first()
                if existing is None:
                    raise _ArtpriceAnalysisRequestError(
                        "Analyze a saved Artprice HTML page before recalculating."
                    )
                sources = _stored_artprice_sources(existing)
                result = analyze_artprice_comparables(
                    merge_artprice_sources(sources),
                    currency=existing.currency,
                    allow_no_bid=True,
                    **_analysis_options(request.POST),
                )
                analysis = _replace_artprice_analysis(
                    lot,
                    result,
                    source_filename=existing.source_filename,
                    created_by=request.user,
                    sources=sources,
                )
                _refresh_saved_resale_from_artprice(lot)
            return JsonResponse(
                {
                    "ok": True,
                    "analysis": _analysis_json(analysis),
                    "message": "Artprice analysis recalculated.",
                }
            )

        if action == "remove_source":
            source_id = str(request.POST.get("source_id") or "")
            with transaction.atomic():
                AuctionWatchLot.objects.select_for_update().get(pk=lot.pk)
                existing = AuctionMaxBidAnalysis.objects.filter(lot=lot).first()
                if existing is None:
                    raise _ArtpriceAnalysisRequestError("The saved Artprice file was not found.", status=404)
                sources = _stored_artprice_sources(existing)
                remaining = [source for source in sources if source["id"] != source_id]
                if len(remaining) == len(sources):
                    raise _ArtpriceAnalysisRequestError("The saved Artprice file was not found.", status=404)
                if remaining:
                    result = analyze_artprice_comparables(
                        merge_artprice_sources(remaining), currency=existing.currency,
                        allow_no_bid=True,
                        **_saved_artprice_options(existing),
                    )
                    analysis = _replace_artprice_analysis(
                        lot, result, source_filename=remaining[0]["filename"],
                        sources=remaining, created_by=request.user,
                    )
                else:
                    existing.delete()
                    analysis = None
                _refresh_saved_resale_from_artprice(lot)
            return JsonResponse({
                "ok": True, "analysis": _analysis_json(analysis) if analysis else None,
                "message": "Artprice HTML file removed.",
            })

        if action == "delete":
            with transaction.atomic():
                AuctionWatchLot.objects.select_for_update().get(pk=lot.pk)
                AuctionMaxBidAnalysis.objects.filter(lot=lot).delete()
                _refresh_saved_resale_from_artprice(lot)
            return JsonResponse(
                {
                    "ok": True,
                    "analysis": None,
                    "message": "Artprice analysis removed.",
                }
            )

        raise _ArtpriceAnalysisRequestError("Choose a valid Artprice analysis action.")
    except _ArtpriceAnalysisRequestError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=exc.status)
    except ArtpriceAnalysisError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)


def _liveart_search_context(research: dict) -> dict:
    return {key: research[key] for key in (
        "search_terms_used", "search_summary", "search_title_used", "search_category", "excluded_category_count",
    ) if key in research}


def _liveart_analysis_json(analysis: LiveArtResaleAnalysis) -> dict:
    analysis = _refresh_saved_resale_from_artprice(analysis.lot) or analysis
    return {
        "provider": "Resale",
        "saved": True,
        "subject_match": safe_artwork_reference(analysis.subject_match) if analysis.subject_match else None,
        "subject_matches": [safe_artwork_reference(item) for item in analysis.subject_matches if isinstance(item, dict)],
        "candidates": analysis.candidates,
        "selected_ids": analysis.selected_ids,
        "assumptions": analysis.assumptions,
        "scenarios": analysis.scenarios,
        "source_summary": analysis.source_summary,
        "no_credible_comps": not bool(analysis.scenarios),
        "retrieved_at": analysis.retrieved_at.isoformat(),
        "data_units_spent": float(analysis.data_units_spent) if analysis.data_units_spent is not None else None,
        "created_at": analysis.created_at.isoformat(),
        "updated_at": analysis.updated_at.isoformat(),
        "estimate_notice": "Resale values and maximum hammer bids are estimates, not guaranteed profit.",
        **_liveart_search_context(analysis.search_context or {}),
    }


def _artprice_resale_preview(lot: AuctionWatchLot) -> dict | None:
    candidates = _artprice_candidates(lot)
    if not candidates:
        return None
    selected_ids = _selected_resale_ids(candidates, [], initialize_artprice=True)
    candidates = _candidates_with_selection(candidates, selected_ids)
    assumptions, scenarios, source_summary = _lot_resale_scenarios(
        lot, candidates, selected_ids, {}, allow_unestimable=True,
    )
    source = AuctionMaxBidAnalysis.objects.get(lot=lot)
    return {
        "provider": "Resale",
        "saved": False,
        "subject_match": None,
        "subject_matches": [],
        "candidates": candidates,
        "selected_ids": selected_ids,
        "assumptions": assumptions,
        "scenarios": scenarios,
        "source_summary": source_summary,
        "no_credible_comps": not bool(scenarios),
        "retrieved_at": source.updated_at.isoformat(),
        "data_units_spent": None,
        "created_at": None,
        "updated_at": None,
        "estimate_notice": "Resale values and maximum hammer bids are estimates, not guaranteed profit.",
    }


def _liveart_du(page) -> float | None:
    """Keep the metered response's half-unit precision when it is provided."""

    value = getattr(page, "data_units", None)
    return float(value) if value is not None and value >= 0 else None


def _add_liveart_du(total: float | None, page) -> float | None:
    cost = _liveart_du(page)
    return total + cost if total is not None and cost is not None else None


def _research_liveart_terms(lot, client, *, artist_id, terms: tuple[str, ...], units: float | None) -> dict:
    raw_comps = []
    summary = []
    excluded_count = 0
    for term, limit in zip(terms, search_query_limits(len(terms))):
        page = client.list_lots(
            artist_id=artist_id, status="sold", search=term, sort="SALE_DATE_DESC", limit=limit,
            category_id=PRINTS_AND_MULTIPLES_CATEGORY_ID,
        )
        units = _add_liveart_du(units, page)
        returned_rows = page.items[:limit]
        rows = [item for item in returned_rows if is_prints_and_multiples(item)]
        excluded = len(returned_rows) - len(rows)
        excluded_count += excluded
        raw_comps.extend({**item, "_retrieved_at": page.retrieved_at, "_search_terms": [term]} for item in rows)
        result = {
            "term": term, "returned_count": len(rows),
            "has_more": bool(page.has_more or len(page.items) > limit),
        }
        if page.total_count is not None:
            result["total_count"] = page.total_count
        if excluded:
            result["excluded_count"] = excluded
        summary.append(result)
    candidates = []
    for raw in merge_search_lots(raw_comps):
        candidate = normalize_candidate(raw, None, lot)
        # A query discovers candidate sales, not verified artwork identities.
        # Every result needs an explicit selection even if its title matches.
        candidate["selected"] = False
        candidate["match_type"] = "related_work"
        candidate["search_terms"] = raw["_search_terms"]
        candidate["match_notes"] = [
            *(candidate.get("match_notes") or []),
            "Found by a search term; review the work before selecting this sale",
        ]
        candidates.append(candidate)
    candidates.sort(key=lambda item: str(item.get("sale_date") or ""), reverse=True)
    return {
        "subject_matches": [], "subject_match": None, "candidates": candidates,
        "selected_ids": [], "retrieved_at": timezone.now().isoformat(),
        "data_units_spent": units, "requires_subject_choice": False,
        "search_terms_used": list(terms), "search_summary": summary,
        "excluded_category_count": excluded_count,
        "message": (
            f"Found {len(candidates)} distinct Prints & Multiples sold results across {len(terms)} search terms; review and select sales to use."
            if candidates else "No confirmed Prints & Multiples sold results were returned for these search terms and this artist."
        ),
    }


def _research_liveart_lot(
    lot: AuctionWatchLot, *, subject_id: str = "", search_title: str = "", search_terms: tuple[str, ...] = (),
) -> dict:
    artist_name = (lot.artist or lot.artist_watchlist_name or "").strip()
    if not artist_name or not lot.title.strip():
        raise ValueError("This Calendar lot needs an artist and title for LiveArt research.")

    client = LiveArtClient()
    artist_query = " ".join(LIVEART_ARTIST_YEAR_MARKER.sub(" ", artist_name).split()) or artist_name
    artwork_title = artwork_search_title(lot.title, artist_name)
    title_query = search_title or artwork_title
    artist_page = client.list_artists(q=liveart_artist_search_name(artist_query)[:200], limit=3)
    units = _liveart_du(artist_page)
    artist = next(
        (
            item for item in artist_page.items
            if liveart_artist_names_match(artist_name, str(item.get("name") or ""))
            and item.get("id") is not None
        ),
        None,
    )
    retrieved_at = timezone.now().isoformat()
    if artist is None:
        return {
            "subject_matches": [],
            "subject_match": None,
            "candidates": [],
            "selected_ids": [],
            "retrieved_at": retrieved_at,
            "data_units_spent": units,
            "requires_subject_choice": False,
            "message": "No LiveArt artist matched this Calendar artist. No sold prices were used.",
            **({"search_terms_used": list(search_terms), "search_summary": []} if search_terms else {}),
        }

    artist_id = artist["id"]
    if search_terms:
        return _research_liveart_terms(lot, client, artist_id=artist_id, terms=search_terms, units=units)
    artwork_page = client.list_artworks(
        artist_id=artist_id, search=title_query[:200], limit=5, category_id=PRINTS_AND_MULTIPLES_CATEGORY_ID,
    )
    units = _add_liveart_du(units, artwork_page)
    print_artworks = [item for item in artwork_page.items if is_prints_and_multiples(item)]
    excluded_count = len(artwork_page.items) - len(print_artworks)
    matches = artwork_matches(
        lot, print_artworks, artist_id=artist_id, artist_name=str(artist.get("name") or artist_name),
        title_aliases=(search_title,) if search_title else (),
    )
    verified = [item for item in matches if item.get("verified")]
    selectable = [item for item in matches if item.get("can_choose")]
    chosen = None
    if subject_id:
        chosen = next((item for item in selectable if str(item.get("id")) == subject_id), None)
        if chosen is None:
            raise ValueError("The selected LiveArt artwork does not match this artist and searched title.")
        if not chosen.get("verified"):
            chosen = {**chosen, "chosen_manually": True}
    elif len(verified) == 1:
        chosen = verified[0]

    raw_comps: list[dict] = []
    if chosen is not None:
        history_page = client.list_lots(
            artwork_id=chosen["artwork_id"], status="sold", limit=10, category_id=PRINTS_AND_MULTIPLES_CATEGORY_ID,
        )
        units = _add_liveart_du(units, history_page)
        raw_comps.extend({**item, "_retrieved_at": history_page.retrieved_at} for item in history_page.items)

    # All fallback and related-work searches stay within Prints & Multiples,
    # including when no artwork reference was found.
    related_filters = {
        "artist_id": artist_id, "status": "sold", "sort": "SALE_DATE_DESC", "limit": 10,
        "category_id": PRINTS_AND_MULTIPLES_CATEGORY_ID,
    }
    related_page = client.list_lots(**related_filters)
    units = _add_liveart_du(units, related_page)
    raw_comps.extend({**item, "_retrieved_at": related_page.retrieved_at} for item in related_page.items)

    candidates = []
    seen_ids = set()
    seen_sales = set()
    for raw in raw_comps:
        if not is_prints_and_multiples(raw):
            excluded_count += 1
            continue
        candidate_id = str(raw.get("id") or "")
        if not candidate_id or candidate_id in seen_ids:
            continue
        sale_key = (str(raw.get("sale_id") or ""), str(raw.get("lot_num") or ""))
        if all(sale_key) and sale_key in seen_sales:
            continue
        seen_ids.add(candidate_id)
        if all(sale_key):
            seen_sales.add(sale_key)
        candidate = normalize_candidate(raw, chosen, lot)
        if chosen is not None and chosen.get("chosen_manually"):
            candidate["selected"] = False
            candidate["match_notes"] = [
                *(candidate.get("match_notes") or []),
                "Artwork title differs from the Calendar title; review this sale before selecting it",
            ]
        candidate["retrieved_at"] = raw.get("_retrieved_at") or timezone.now().isoformat()
        candidates.append(candidate)
    candidates.sort(key=lambda item: str(item.get("sale_date") or ""), reverse=True)
    candidates.sort(key=lambda item: item.get("match_type") != "exact_work")
    selected_ids = [str(item["id"]) for item in candidates if item.get("selected") and item.get("credible")]
    requires_choice = chosen is None and (len(verified) > 1 or bool(selectable and not verified))
    if requires_choice and verified:
        message = "Multiple LiveArt artwork references match. Choose one to search its sale history."
    elif requires_choice:
        message = "An artwork matched the supplied title variant, but its title differs from the Calendar title. Review and choose it to search its sale history."
    elif candidates:
        message = f"Found {len(candidates)} Prints & Multiples sold results for this work and related works; review each before saving."
    else:
        message = "No suitable Prints & Multiples sold results were returned for this artist and artwork search."
    return {
        "subject_matches": matches,
        "subject_match": chosen,
        "candidates": candidates,
        "selected_ids": selected_ids,
        "retrieved_at": timezone.now().isoformat(),
        "data_units_spent": units,
        "requires_subject_choice": requires_choice,
        "search_title_used": title_query,
        "excluded_category_count": excluded_count,
        "message": message,
    }


@never_cache
@staff_member_required
@require_http_methods(["GET", "POST"])
def auction_lot_liveart_research(request, lot_id: int):
    lot = AuctionWatchLot.objects.filter(pk=lot_id).first()
    if lot is None:
        return JsonResponse({"ok": False, "error": "Auction lot not found."}, status=404)
    if request.method == "GET":
        # Recover an already completed response without a new provider request,
        # rotating its ID, consuming it, or refreshing persisted analysis.
        pending = request.session.get(f"liveart_research_{lot.pk}")
        if not (
            isinstance(pending, dict)
            and isinstance(pending.get("research_id"), str)
            and pending["research_id"]
            and isinstance(pending.get("candidates"), list)
        ):
            return JsonResponse({
                "ok": True, "pending_found": False,
                "message": (
                    "No pending research is stored for this lot in this session. "
                    "This recovery check made no LiveArt API request; it does not establish "
                    "whether an earlier request consumed Data Units. Saved evidence is unchanged."
                ),
            })
        candidates = _merged_resale_candidates(lot, pending["candidates"])
        existing = LiveArtResaleAnalysis.objects.filter(lot=lot).first()
        selected_ids = list(pending.get("selected_ids") or [])
        if existing is not None:
            selected_ids.extend(str(item) for item in existing.selected_ids if str(item).startswith("artprice:"))
        selected_ids = _selected_resale_ids(
            candidates, selected_ids,
            previous_candidates=existing.candidates if existing is not None else None,
            initialize_artprice=_initialize_legacy_artprice(existing),
        )
        recovered = {key: pending[key] for key in (
            "research_id", "retrieved_at", "data_units_spent", "subject_match", "subject_matches",
            "requires_subject_choice",
        ) if key in pending}
        return JsonResponse({
            "ok": True, "pending_found": True,
            **recovered, **_liveart_search_context(pending),
            "candidates": _candidates_with_selection(candidates, selected_ids),
            "selected_ids": selected_ids,
            "message": (
                "Pending research recovered for review. No LiveArt API request was made. "
                "Saved evidence is unchanged; reconcile the recovered selections before saving."
            ),
        })
    if len(request.body) > 2_000:
        return JsonResponse({"ok": False, "error": "Research request is too large."}, status=413)
    try:
        payload = json.loads(request.body or b"{}")
        if not isinstance(payload, dict):
            raise ValueError("Research request must be a JSON object.")
        subject_id = str(payload.get("subject_id") or "").strip()
        if len(subject_id) > 80:
            raise ValueError("Invalid LiveArt artwork ID.")
        raw_search_title = payload.get("search_title") or ""
        if not isinstance(raw_search_title, str) or len(raw_search_title.strip()) > 200:
            raise ValueError("Invalid LiveArt title variant.")
        search_title = raw_search_title.strip()
        search_terms = parse_search_terms(payload.get("search_terms", ""))
        if search_terms and subject_id:
            raise ValueError("Select sales directly from term search results; an artwork reference cannot be chosen for this search.")
        research = _research_liveart_lot(lot, subject_id=subject_id, search_title=search_title, search_terms=search_terms)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "Research request must be valid JSON."}, status=400)
    except LiveArtConfigurationError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=503)
    except LiveArtAPIError as exc:
        response = JsonResponse(
            {"ok": False, "error": str(exc)},
            status=exc.status_code if exc.status_code == 429 else 503,
        )
        if exc.status_code == 429 and exc.retry_after is not None:
            response["Retry-After"] = str(math.ceil(exc.retry_after))
        return response
    except ValueError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)

    existing = LiveArtResaleAnalysis.objects.filter(lot=lot).first()
    previous = request.session.get(f"liveart_research_{lot.pk}")
    previous = previous if isinstance(previous, dict) else {}
    manual = retained_manual_candidates(
        existing.candidates if existing is not None else [], previous.get("candidates"),
    )
    removed_manual_ids = set(previous.get("removed_manual_ids") or [])
    manual = [item for item in manual if str(item.get("id")) not in removed_manual_ids]
    # Web transcriptions are independent evidence, not disposable API results.
    # Keep their IDs and explicit selections, including an unsaved draft.
    manual_ids = {str(item["id"]) for item in manual}
    pending_manual_ids = {str(item["id"]) for item in retained_manual_candidates(previous.get("candidates"))}
    research["candidates"] = [*research.get("candidates", []), *manual]
    research["selected_ids"] = list(dict.fromkeys([
        *research.get("selected_ids", []),
        *(str(item) for item in (existing.selected_ids if existing is not None else []) if str(item) in manual_ids and str(item) not in pending_manual_ids),
        *(str(item) for item in previous.get("selected_ids", []) if str(item) in manual_ids),
    ]))
    research["removed_manual_ids"] = sorted(removed_manual_ids)
    research["search_category"] = {"id": PRINTS_AND_MULTIPLES_CATEGORY_ID, "label": PRINTS_AND_MULTIPLES_LABEL}
    research.setdefault("excluded_category_count", 0)
    research["research_id"] = secrets.token_hex(16)
    request.session[f"liveart_research_{lot.pk}"] = research
    candidates = _merged_resale_candidates(lot, research.get("candidates"))
    selected_ids = list(research.get("selected_ids") or [])
    if existing is not None:
        selected_ids.extend(
            str(item) for item in existing.selected_ids if str(item).startswith("artprice:")
        )
    selected_ids = _selected_resale_ids(
        candidates, selected_ids,
        previous_candidates=existing.candidates if existing is not None else None,
        initialize_artprice=_initialize_legacy_artprice(existing),
    )
    response_research = {
        **research,
        "candidates": _candidates_with_selection(candidates, selected_ids),
        "selected_ids": selected_ids,
    }
    return JsonResponse({"ok": True, **response_research})


def _manual_liveart_research(request, lot: AuctionWatchLot, existing: LiveArtResaleAnalysis | None, payload: dict):
    """Stage staff-entered web evidence in the same opaque research session."""
    remove = payload.get("action") == "remove_manual"
    allowed_fields = {"action", "selected_ids", "research_id"} | ({"candidate_id"} if remove else {"entry", "confirmed"})
    if set(payload) - allowed_fields:
        return JsonResponse({"ok": False, "error": "Manual sale request contains unsupported fields."}, status=400)
    research_id = payload.get("research_id", "")
    if not isinstance(research_id, str) or len(research_id) > 80:
        return JsonResponse({"ok": False, "error": "Invalid research reference."}, status=400)
    pending = request.session.get(f"liveart_research_{lot.pk}")
    if research_id and (not isinstance(pending, dict) or pending.get("research_id") != research_id):
        return JsonResponse({"ok": False, "error": "This research was replaced in another tab. Reload saved research before adding a sale."}, status=409)
    if research_id:
        research = dict(pending)
    elif existing is not None:
        research = {
            "subject_match": existing.subject_match or None, "subject_matches": existing.subject_matches,
            "candidates": existing.candidates, "selected_ids": existing.selected_ids,
            "retrieved_at": existing.retrieved_at.isoformat(),
            "data_units_spent": float(existing.data_units_spent) if existing.data_units_spent is not None else None,
            **_liveart_search_context(existing.search_context or {}),
        }
    else:
        research = {"subject_match": None, "subject_matches": [], "candidates": [], "selected_ids": [],
                    "retrieved_at": timezone.now().isoformat(), "data_units_spent": None}
    try:
        candidates = _merged_resale_candidates(lot, research.get("candidates"))
        selected_ids = payload.get("selected_ids", research.get("selected_ids", []))
        if (not isinstance(selected_ids, list) or len(selected_ids) > MAX_SELECTED_RESALE_COMPS
                or any(isinstance(item, bool) or not isinstance(item, (str, int)) for item in selected_ids)):
            raise ValueError("Select up to 25 eligible sold USD hammer comparables.")
        selected_ids = list(dict.fromkeys(str(item) for item in selected_ids))
        allowed = {str(item.get("id")) for item in candidates if resale_candidate_selectable(item) and item.get("status") == "sold"}
        if any(item not in allowed for item in selected_ids):
            raise ValueError("Select only eligible sold USD hammer comparables.")
        removed_manual_ids = set(research.get("removed_manual_ids") or [])
        if remove:
            candidate_id = payload.get("candidate_id")
            if not isinstance(candidate_id, str) or not any(is_manual_web(item) and str(item.get("id")) == candidate_id for item in candidates):
                raise ValueError("Choose a manually entered sale to remove.")
            candidates = [item for item in candidates if str(item.get("id")) != candidate_id]
            selected_ids = [identifier for identifier in selected_ids if identifier != candidate_id]
            removed_manual_ids.add(candidate_id)
            result = {"removed_id": candidate_id}
            message = "Web sale removed from this draft. Save the evidence to keep the removal."
        else:
            candidate = normalize_manual_entry(payload.get("entry"), confirmed=payload.get("confirmed"), calendar_lot=lot, user_id=request.user.pk)
            candidate["entered_by_name"] = request.user.get_username()
            duplicate = find_existing_sale(candidates, candidate)
            if duplicate is None:
                if sum(is_manual_web(item) for item in candidates) >= MAX_MANUAL_SALES:
                    raise ValueError(f"Keep up to {MAX_MANUAL_SALES} manually entered sales per lot.")
                candidates.append(candidate)
                removed_manual_ids.discard(candidate["id"])
            result = {"added_id": str(duplicate["id"] if duplicate else candidate["id"]), "duplicate": duplicate is not None}
            message = "This sale is already present; its saved evidence was kept." if duplicate else "Web sale added for review. Select it and save the evidence to use it in the Bid Board."
    except ValueError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    research.update({
        "research_id": secrets.token_hex(16), "candidates": _candidates_with_selection(candidates, selected_ids),
        "selected_ids": selected_ids, "removed_manual_ids": sorted(removed_manual_ids), "message": message,
    })
    request.session[f"liveart_research_{lot.pk}"] = research
    return JsonResponse({"ok": True, **research, **result})


@never_cache
@staff_member_required
@require_http_methods(["GET", "POST"])
def auction_lot_liveart_analysis(request, lot_id: int):
    lot = AuctionWatchLot.objects.filter(pk=lot_id).first()
    if lot is None:
        return JsonResponse({"ok": False, "error": "Auction lot not found."}, status=404)
    existing = LiveArtResaleAnalysis.objects.filter(lot=lot).first()
    if request.method == "GET":
        return JsonResponse(
            {"ok": True, "analysis": _liveart_analysis_json(existing) if existing else _artprice_resale_preview(lot)}
        )
    if len(request.body) > 20_000:
        return JsonResponse({"ok": False, "error": "Analysis request is too large."}, status=413)
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "Analysis request must be valid JSON."}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"ok": False, "error": "Analysis request must be a JSON object."}, status=400)
    action = str(payload.get("action") or "save").strip().casefold()
    if action in {"add_manual", "remove_manual"}:
        return _manual_liveart_research(request, lot, existing, payload)
    if action == "delete":
        if existing:
            existing.delete()
        request.session.pop(f"liveart_research_{lot.pk}", None)
        return JsonResponse({"ok": True, "analysis": _artprice_resale_preview(lot), "message": "Resale bid analysis removed."})
    if action != "save":
        return JsonResponse({"ok": False, "error": "Choose a valid resale analysis action."}, status=400)
    research_id = str(payload.get("research_id") or "")
    research = request.session.get(f"liveart_research_{lot.pk}")
    if research_id and (not isinstance(research, dict) or research.get("research_id") != research_id):
        return JsonResponse(
            {"ok": False, "error": "This research was replaced in another tab. Find LiveArt comps again."}, status=409
        )
    if not research_id and existing is not None:
        research = {
            "subject_match": existing.subject_match or None,
            "subject_matches": existing.subject_matches,
            "candidates": existing.candidates,
            "retrieved_at": existing.retrieved_at.isoformat(),
            "data_units_spent": existing.data_units_spent,
            **_liveart_search_context(existing.search_context or {}),
        }
    if not research_id and not isinstance(research, dict) and AuctionMaxBidAnalysis.objects.filter(lot=lot).exists():
        research = {
            "subject_match": None,
            "subject_matches": [],
            "candidates": [],
            "retrieved_at": timezone.now().isoformat(),
            "data_units_spent": None,
        }
    if not isinstance(research, dict):
        return JsonResponse(
            {"ok": False, "error": "Find LiveArt comps or upload Artprice HTML before saving an analysis."}, status=400
        )
    candidates = _merged_resale_candidates(lot, research.get("candidates"))
    selected_ids = payload.get("selected_ids", [])
    assumptions = payload.get("assumptions", {})
    if not isinstance(candidates, list) or not isinstance(selected_ids, list) or not isinstance(assumptions, dict):
        return JsonResponse({"ok": False, "error": "Invalid resale analysis selections."}, status=400)
    if len(selected_ids) > MAX_SELECTED_RESALE_COMPS or any(not isinstance(item, (str, int)) for item in selected_ids):
        return JsonResponse({"ok": False, "error": "Invalid resale comp selection."}, status=400)
    selected_ids = list(dict.fromkeys(str(item) for item in selected_ids))
    allowed = {str(item.get("id")) for item in candidates if isinstance(item, dict) and resale_candidate_selectable(item) and item.get("status") == "sold"}
    if any(item not in allowed for item in selected_ids):
        return JsonResponse({"ok": False, "error": "Select only eligible sold USD hammer comps."}, status=400)
    candidates = _candidates_with_selection(candidates, selected_ids)
    try:
        normalized_assumptions, scenarios, source_summary = _lot_resale_scenarios(
            lot, candidates, selected_ids, assumptions
        )
    except ValueError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    retrieved_at = parse_datetime(str(research.get("retrieved_at") or "")) or timezone.now()
    if timezone.is_naive(retrieved_at):
        retrieved_at = timezone.make_aware(retrieved_at, datetime_timezone.utc)
    defaults = {
        "subject_match": research.get("subject_match") or {},
        "subject_matches": research.get("subject_matches") or [],
        "candidates": candidates,
        "selected_ids": selected_ids,
        "assumptions": normalized_assumptions,
        "scenarios": scenarios,
        "source_summary": source_summary,
        "search_context": _liveart_search_context(research),
        "retrieved_at": retrieved_at,
        "data_units_spent": research.get("data_units_spent"),
        "created_by": request.user,
    }
    analysis, _created = LiveArtResaleAnalysis.objects.update_or_create(lot=lot, defaults=defaults)
    request.session.pop(f"liveart_research_{lot.pk}", None)
    return JsonResponse(
        {"ok": True, "analysis": _liveart_analysis_json(analysis), "message": "Resale bid analysis saved."}
    )


def _email_item_sort_key(item: AuctionEmailBatchItem) -> tuple:
    lot = item.lot
    return (
        lot.event_at is None,
        lot.event_at or datetime.max.replace(tzinfo=datetime_timezone.utc),
        (lot.auction_house or lot.source or "Auction").casefold(),
        (_artist_label(lot)).casefold(),
        (lot.lot_number or lot.source_lot_id or str(lot.pk)).casefold(),
        lot.pk,
    )


def _email_tray_redirect():
    return redirect(reverse("auction_email_tray"))


def _email_recipient_choices(batch: AuctionEmailBatch | None) -> list[dict]:
    choices = recipient_choices()
    checked_keys = set(batch.recipient_keys) if batch and batch.status == AuctionEmailBatch.Status.FAILED else set()
    if not checked_keys:
        checked_keys = {choice["key"] for choice in choices if choice["configured"]}
    return [
        {**choice, "checked": choice["configured"] and choice["key"] in checked_keys}
        for choice in choices
    ]


def _email_scope_date(value: str) -> date:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Choose a valid calendar day before sending.")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Choose a valid calendar day before sending.") from exc


def _email_success_redirect(request):
    return_view = request.POST.get("return_view")
    if return_view in {"catalog", "oliver"}:
        try:
            selected_day = _email_scope_date(request.POST.get("day", ""))
        except ValueError:
            return _calendar_redirect(request)
        query = urlencode({
            "month": _month_start(request.POST.get("month"), selected_day).strftime("%Y-%m"),
            "day": selected_day.isoformat(),
            "view": return_view,
            "filter": "tray",
        })
        return redirect(f"{reverse('auction_calendar')}?{query}")
    return _calendar_redirect(request)


def _email_failure_redirect(request):
    if "scope_day" in request.POST and request.POST.get("return_view") in {"catalog", "oliver"}:
        return _email_success_redirect(request)
    return _email_tray_redirect()


@staff_member_required
def review_auction_email_tray(request):
    batch = (
        AuctionEmailBatch.objects.filter(is_active=True)
        .select_related("requested_by")
        .prefetch_related("items__lot__bid_board_analysis", "items__selected_by")
        .first()
    )
    items = sorted(list(batch.items.all()), key=_email_item_sort_key) if batch else []
    composition = compose_auction_email([item.lot for item in items]) if items else None
    choices = _email_recipient_choices(batch)
    return render(
        request,
        "calendar/email_tray.html",
        {
            "batch": batch,
            "items": items,
            "composition": composition,
            "email_last_sent_batch": AuctionEmailBatch.objects.filter(status=AuctionEmailBatch.Status.SENT, is_active=False)
                .select_related("requested_by").order_by("-sent_at", "-id").first(),
            "calendar_timezone": settings.CALENDAR_TIME_ZONE,
            "recipient_choices": choices,
            "configuration_warnings": configuration_warnings(),
            "timezone_label": settings.CALENDAR_TIME_ZONE.replace("_", " "),
        },
    )


@staff_member_required
@require_POST
def remove_auction_email_lot(request, lot_id: int):
    with transaction.atomic():
        batch = _active_email_batch_for_update()
        if not batch:
            messages.info(request, "The Email Tray is already empty.")
            return _email_tray_redirect()
        if batch.status == AuctionEmailBatch.Status.SENDING:
            messages.error(request, "The Email Tray cannot be changed while it is sending.")
            return _email_tray_redirect()
        deleted, _details = batch.items.filter(lot_id=lot_id).delete()
    if deleted:
        messages.success(request, "Lot removed from the Email Tray.")
    else:
        messages.info(request, "That lot is not in the Email Tray.")
    return _email_tray_redirect()


@staff_member_required
@require_POST
def clear_auction_email_tray(request):
    with transaction.atomic():
        batch = _active_email_batch_for_update()
        if not batch:
            messages.info(request, "The Email Tray is already empty.")
            return _email_tray_redirect()
        if batch.status == AuctionEmailBatch.Status.SENDING:
            messages.error(request, "The Email Tray cannot be cleared while it is sending.")
            return _email_tray_redirect()
        batch.items.all().delete()
        if batch.status == AuctionEmailBatch.Status.FAILED:
            batch.status = AuctionEmailBatch.Status.DRAFT
            batch.recipient_keys = []
            batch.recipient_snapshot = []
            batch.subject_snapshot = ""
            batch.html_body_snapshot = ""
            batch.text_body_snapshot = ""
            batch.gmail_message_id = ""
            batch.failure_summary = ""
            batch.save(
                update_fields=(
                    "status",
                    "recipient_keys",
                    "recipient_snapshot",
                    "subject_snapshot",
                    "html_body_snapshot",
                    "text_body_snapshot",
                    "gmail_message_id",
                    "failure_summary",
                    "updated_at",
                )
            )
    messages.success(request, "Email Tray cleared.")
    return _email_tray_redirect()


def _prepare_auction_email_dispatch(request, *, retry: bool):
    submitted_keys = request.POST.getlist("recipients")
    house_scopes = request.POST.getlist("scope_houses")
    house_scope = request.POST.get("scope_houses", "")
    if (
        len(house_scopes) > 1
        or house_scope not in {"", "oliver"}
        or (request.POST.get("return_view") == "oliver" and house_scope != "oliver")
        or (house_scope and "scope_day" not in request.POST)
    ):
        messages.error(request, "Choose a valid calendar house scope before sending.")
        return None
    scope_day = None
    if "scope_day" in request.POST:
        try:
            scope_day = _email_scope_date(request.POST["scope_day"])
        except ValueError as exc:
            messages.error(request, str(exc))
            return None
    with transaction.atomic():
        batch = _active_email_batch_for_update()
        if not batch or not batch.items.exists():
            messages.error(request, "The Email Tray is empty.")
            return None
        if batch.status == AuctionEmailBatch.Status.SENDING:
            messages.error(request, "This Email Tray batch is already sending.")
            return None
        if retry and batch.status != AuctionEmailBatch.Status.FAILED:
            messages.error(request, "Only a failed Email Tray batch can be retried.")
            return None
        if not retry and batch.status == AuctionEmailBatch.Status.FAILED:
            messages.error(request, "Use Retry Email to deliberately retry this failed batch.")
            return None
        if not retry and batch.status != AuctionEmailBatch.Status.DRAFT:
            messages.error(request, "This Email Tray batch cannot be sent from its current state.")
            return None

        try:
            recipients = validate_sending_configuration(submitted_keys)
        except AuctionEmailConfigurationError as exc:
            messages.error(request, str(exc))
            return None

        items = sorted(
            list(batch.items.select_related("lot__bid_board_analysis", "selected_by")),
            key=_email_item_sort_key,
        )
        if scope_day is not None:
            zone = _calendar_zone()
            items = [
                item for item in items
                if item.lot.event_at is not None and timezone.localtime(item.lot.event_at, zone).date() == scope_day
            ]
            if house_scope == "oliver":
                items = [item for item in items if oliver_lot_house(item.lot)]
            if not items:
                messages.error(request, "No selected lots remain for this calendar day.")
                return None
            expected_ids = request.POST.getlist("expected_lot_ids")
            if (
                not expected_ids
                or any(not re.fullmatch(r"[1-9][0-9]*", value) for value in expected_ids)
                or len(expected_ids) != len(set(expected_ids))
                or set(expected_ids) != {str(item.lot_id) for item in items}
            ):
                messages.error(request, "The selected lots for this day changed. Refresh the catalog and review them before sending.")
                return None
        invalid_lots = []
        for item in items:
            try:
                valid_url = _validated_artprice_url(item.lot.artprice_url)
            except ValueError:
                valid_url = ""
            if not valid_url:
                invalid_lots.append(item.lot.lot_number or item.lot.source_lot_id or str(item.lot_id))
        if invalid_lots:
            messages.error(
                request,
                "Every selected lot must have a valid saved Artprice link. Remove or repair: "
                + ", ".join(invalid_lots[:5]),
            )
            return None

        composition = compose_auction_email([item.lot for item in items])
        for item in items:
            item.lot_snapshot = composition.lot_snapshots[item.lot_id]
        AuctionEmailBatchItem.objects.bulk_update(items, ("lot_snapshot",))

        now = timezone.now()
        batch.status = AuctionEmailBatch.Status.SENDING
        batch.requested_by = request.user
        batch.recipient_keys = [recipient.key for recipient in recipients]
        batch.recipient_snapshot = [
            {"key": recipient.key, "name": recipient.name, "address": recipient.address}
            for recipient in recipients
        ]
        batch.subject_snapshot = composition.subject
        batch.html_body_snapshot = composition.html_body
        batch.text_body_snapshot = composition.text_body
        batch.gmail_message_id = ""
        batch.attempt_count += 1
        batch.attempted_at = now
        batch.failure_summary = ""
        batch.save(
            update_fields=(
                "status",
                "requested_by",
                "recipient_keys",
                "recipient_snapshot",
                "subject_snapshot",
                "html_body_snapshot",
                "text_body_snapshot",
                "gmail_message_id",
                "attempt_count",
                "attempted_at",
                "failure_summary",
                "updated_at",
            )
        )
    return batch, recipients, composition


def _dispatch_auction_email(request, *, retry: bool):
    prepared = _prepare_auction_email_dispatch(request, retry=retry)
    if prepared is None:
        return _email_failure_redirect(request)
    batch, recipients, composition = prepared
    try:
        message_id = send_auction_email(
            subject=composition.subject,
            text_body=composition.text_body,
            html_body=composition.html_body,
            recipients=[recipient.address for recipient in recipients],
        )
    except Exception as exc:
        failure_summary = sanitize_delivery_failure(exc)
        AuctionEmailBatch.objects.filter(
            pk=batch.pk,
            is_active=True,
            status=AuctionEmailBatch.Status.SENDING,
        ).update(
            status=AuctionEmailBatch.Status.FAILED,
            failure_summary=failure_summary,
            updated_at=timezone.now(),
        )
        messages.error(request, f"Email delivery failed. The tray is ready to retry. {failure_summary}")
        return _email_failure_redirect(request)

    with transaction.atomic():
        sending_batch = AuctionEmailBatch.objects.select_for_update().get(pk=batch.pk)
        if sending_batch.status != AuctionEmailBatch.Status.SENDING or not sending_batch.is_active:
            messages.error(request, "Gmail returned success, but the batch state changed unexpectedly.")
            return _email_failure_redirect(request)
        sending_batch.status = AuctionEmailBatch.Status.SENT
        sending_batch.is_active = False
        sending_batch.gmail_message_id = message_id
        sending_batch.sent_at = timezone.now()
        sending_batch.failure_summary = ""
        sending_batch.save(
            update_fields=(
                "status",
                "is_active",
                "gmail_message_id",
                "sent_at",
                "failure_summary",
                "updated_at",
            )
        )
        remaining_items = sending_batch.items.exclude(lot_id__in=composition.lot_snapshots)
        if remaining_items.exists():
            next_batch = AuctionEmailBatch.objects.create()
            remaining_items.update(batch=next_batch, lot_snapshot={})

    recipient_names = ", ".join(recipient.name for recipient in recipients)
    messages.success(
        request,
        f"Sent {composition.lot_count} selected auction lot{'s' if composition.lot_count != 1 else ''} to {recipient_names}.",
    )
    return _email_success_redirect(request)


@staff_member_required
@require_POST
def send_auction_email_batch(request):
    return _dispatch_auction_email(request, retry=False)


@staff_member_required
@require_POST
def retry_auction_email_batch(request):
    return _dispatch_auction_email(request, retry=True)


def _sync_authorized(request) -> bool:
    expected = os.environ.get("CATALOG_API_KEY", "").strip()
    provided = request.headers.get("X-API-KEY", "").strip()
    return bool(expected and provided and secrets.compare_digest(expected, provided))


def _random_lot_receipt(lot, zone, tracked):
    regular = is_regular_catalog_lot(lot, tracked)
    return {
        "id": lot.pk, "source": lot.source, "source_lot_id": lot.source_lot_id,
        "calendar_day": timezone.localdate(lot.event_at, zone).isoformat() if lot.event_at else "",
        "superseded_by_id": lot.superseded_by_id,
        "regular_catalog": regular,
        "random_lot": bool(lot.event_at and lot.superseded_by_id is None and not regular),
    }


@csrf_exempt
@never_cache
@require_http_methods(["GET", "POST"])
def auction_calendar_random_lot_membership(request):
    if not _sync_authorized(request):
        return JsonResponse({"ok": False, "error": "Unauthorized."}, status=401)
    if request.method == "GET":
        if not request.GET:
            return JsonResponse({"ok": True, "schema_version": 1, "max_batch": RANDOM_LOTS_BATCH,
                                 "create_mode": RANDOM_LOTS_CREATE_MODE, "exclusive_catalogs": True,
                                 "artist_roster": CALENDAR_ROSTER.name})
        records = [request.GET.dict()]
    else:
        try:
            body = request.body
        except RequestDataTooBig:
            return JsonResponse({"ok": False, "error": "Membership payload is too large."}, status=413)
        if len(body) > MAX_SYNC_BYTES:
            return JsonResponse({"ok": False, "error": "Membership payload is too large."}, status=413)
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({"ok": False, "error": "Request body must be valid JSON."}, status=400)
        if not isinstance(payload, dict) or not isinstance(payload.get("verify_only", False), bool):
            return JsonResponse({"ok": False, "error": "Expected a JSON object and boolean verify_only."}, status=400)
        records = payload.get("lots")
    if not isinstance(records, list) or not 1 <= len(records) <= RANDOM_LOTS_BATCH:
        return JsonResponse({"ok": False, "error": f"Supply between 1 and {RANDOM_LOTS_BATCH} lots."}, status=400)
    expected = {}
    for record in records:
        if not isinstance(record, dict) or not re.fullmatch(r"[1-9][0-9]{0,17}", str(record.get("id", ""))):
            return JsonResponse({"ok": False, "error": "Each lot requires a positive Calendar ID."}, status=400)
        pk = int(record["id"])
        if pk in expected or not all(isinstance(record.get(k), str) and record[k].strip()
                                     for k in ("source", "source_lot_id", "calendar_day")):
            return JsonResponse({"ok": False, "error": "Supply distinct IDs with source, source_lot_id and calendar_day."}, status=400)
        if _calendar_requested_date(record["calendar_day"]) is None:
            return JsonResponse({"ok": False, "error": "Choose a valid calendar day (YYYY-MM-DD)."}, status=400)
        expected[pk] = record
    zone = _calendar_zone()
    # Dated survivors already have exactly one destination. A legacy POST
    # verifies the whole batch without changing audit flags or saved work.
    by_id = AuctionWatchLot.objects.only(
        "pk", "source", "source_lot_id", "event_at", "superseded_by", "artist", "artist_watchlist_name",
    ).in_bulk(expected)
    receipts = []
    tracked = calendar_tracked_credit()
    for pk, record in expected.items():
        lot = by_id.get(pk)
        if lot is None:
            return JsonResponse({"ok": False, "error": "Calendar lot no longer exists.", "id": pk}, status=409)
        row = _random_lot_receipt(lot, zone, tracked)
        if lot.superseded_by_id or any(row[k] != record[k] for k in ("source", "source_lot_id", "calendar_day")):
            return JsonResponse({"ok": False, "error": "Recheck the current source, survivor and sale day.", "lot": row}, status=409)
        receipts.append({**row, "membership_added": False})
    return JsonResponse({"ok": True, "lots": receipts})


@never_cache
@require_http_methods(["GET"])
def auction_calendar_inventory(request):
    """Read saved artist/source counts for the desktop's selective sync table."""

    if not _sync_authorized(request):
        return JsonResponse({"ok": False, "error": "Unauthorized"}, status=401)
    zone = _calendar_zone()
    today_start = datetime.combine(timezone.localdate(timezone=zone), time.min, tzinfo=zone)
    artists = {
        artist_identity_key(row["name"]): row["name"]
        for row in AuctionWatchArtist.objects.values("name")
        if artist_identity_key(row["name"])
    }
    grouped = (
        AuctionWatchLot.objects.filter(superseded_by__isnull=True)
        .order_by()
        .values("watchlist_artist__name", "artist_watchlist_name", "artist", "source")
        .annotate(
            lot_count=Count("pk"),
            upcoming_count=Count("pk", filter=Q(active=True, event_at__gte=today_start)),
            last_synced_at=Max("synced_at"),
        )
    )
    inventory = {}
    for row in grouped:
        name = row["watchlist_artist__name"] or row["artist_watchlist_name"] or row["artist"]
        normalized_name = artist_identity_key(name)
        if not normalized_name:
            continue
        identity = (normalized_name, row["source"].casefold())
        entry = inventory.setdefault(identity, {
            "name": artists.get(normalized_name, name),
            "normalized_name": normalized_name,
            "source": row["source"],
            "lot_count": 0,
            "upcoming_count": 0,
            "last_synced_at": "",
        })
        entry["lot_count"] += row["lot_count"]
        entry["upcoming_count"] += row["upcoming_count"]
        synced_at = row["last_synced_at"].isoformat() if row["last_synced_at"] else ""
        entry["last_synced_at"] = max(entry["last_synced_at"], synced_at)
    represented_artists = {identity[0] for identity in inventory}
    for normalized_name, name in artists.items():
        if normalized_name not in represented_artists:
            inventory[(normalized_name, "")] = {
                "name": name, "normalized_name": normalized_name, "source": "",
                "lot_count": 0, "upcoming_count": 0, "last_synced_at": "",
            }
    return JsonResponse({
        "ok": True,
        "artists": sorted(inventory.values(), key=lambda row: (row["name"].casefold(), row["source"].casefold())),
    })


def _text(value, max_length: int) -> str:
    if value is None:
        return ""
    return str(value).strip()[:max_length]


def _url(value) -> str:
    candidate = _text(value, 2000)
    if any(ord(char) < 32 for char in candidate) or "\\" in candidate:
        return ""
    try:
        parsed = urlparse(candidate)
        if parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username and not parsed.password and parsed.port in (None, 80, 443):
            return candidate
    except ValueError:
        pass
    return ""


def _calendar_image_url(value, *, source="", source_lot_id="", lot_number="", lot_url="") -> str:
    """Allow saved artwork or HTTPS auction hosts and their CDNs."""

    if is_saved_calendar_image_url(value):
        return value
    candidate = _url(value)
    parsed = urlparse(candidate)
    host = (parsed.hostname or "").casefold()
    if parsed.scheme != "https":
        return ""
    if host == "d3tj81smxskx4e.cloudfront.net":
        return candidate if bukowskis_photo_matches(candidate, source, source_lot_id, lot_number, lot_url) else ""
    if host == "image.invaluable.com" and parsed.path.strip("/").casefold() == "housephotos":
        return ""
    if any(pattern.fullmatch(candidate) for pattern in (CLARS_COVER, BIDVISE_LOT_PHOTO, TIROCHE_LOT_PHOTO)):
        return candidate
    if host == "am-s3-bucket-assets.s3.eu-west-2.amazonaws.com":
        path = unquote(parsed.path)
        if (path.startswith("/forum/prod/lot_images/")
                and not any(segment in {".", ".."} for segment in path.split("/"))
                and "\\" not in path):
            return candidate
        return ""
    if any(host == domain or host.endswith(f".{domain}") for domain in CALENDAR_IMAGE_DOMAINS):
        return candidate
    return ""


def _decimal(value) -> Decimal | None:
    if value in (None, ""):
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError("must be a number") from exc
    limit = Decimal("10000000000000")
    if not result.is_finite() or result.copy_abs() >= limit:
        raise ValueError("is outside the supported range")
    try:
        rounded = result.quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise ValueError("must be a number with at most two decimal places") from exc
    if rounded.copy_abs() >= limit:
        raise ValueError("is outside the supported range")
    return rounded


def _nonnegative_integer(value) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise ValueError("must be a non-negative integer")
    try:
        result = int(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError("must be a non-negative integer") from exc
    if str(result) != str(value).strip() or result < 0 or result > 2_147_483_647:
        raise ValueError("must be a non-negative integer")
    return result


def _sold_price(value) -> Decimal | None:
    result = _decimal(value)
    if result is not None and result < 0:
        raise ValueError("sold_price must be a positive number")
    return result if result else None


def _source_datetime(value, zone: ZoneInfo) -> tuple[datetime | None, bool]:
    if value in (None, ""):
        return None, False
    raw = str(value).strip()
    try:
        if len(raw) == 10:
            parsed_date = parse_date(raw)
            if parsed_date is not None:
                return datetime.combine(parsed_date, time.min, tzinfo=zone), True
        parsed_datetime = parse_datetime(raw)
        if parsed_datetime is not None:
            if timezone.is_naive(parsed_datetime):
                parsed_datetime = timezone.make_aware(parsed_datetime, zone)
            return parsed_datetime, False
        parsed_date = parse_date(raw)
        if parsed_date is not None:
            return datetime.combine(parsed_date, time.min, tzinfo=zone), True
    except (TypeError, ValueError):
        pass
    raise ValueError("must be an ISO-8601 date or datetime")


def _fallback_lot_id(record: dict) -> str:
    seed = record.get("lot_url") or "|".join(
        str(record.get(key) or "")
        for key in ("sale_url", "auction_house", "artist", "title", "lot_number", "end_at", "start_at")
    )
    return f"generated-{hashlib.sha256(seed.encode('utf-8')).hexdigest()[:32]}"


@transaction.atomic
def _create_random_lots(prepared, zone):
    artist_keys = {artist_key for _, _, _, _, artist_key in prepared if artist_key}
    artists = AuctionWatchArtist.objects.filter(normalized_name__in=artist_keys).values_list("normalized_name", "pk")
    artist_ids = dict(artists)
    rows = []
    tracked = calendar_tracked_credit()
    for source, identity, defaults, _name, artist_key in prepared:
        # A concurrent sync can insert the source identity after the audit's
        # latest census. The unique constraint and get_or_create preserve that row.
        regular = tracked(defaults["artist"], defaults["artist_watchlist_name"], source=source, source_lot_id=identity)
        lot, created = AuctionWatchLot.objects.select_for_update().get_or_create(
            source=source, source_lot_id=identity,
            defaults={**defaults, "watchlist_artist_id": artist_ids.get(artist_key), "random_lot": not regular},
        )
        receipt = _random_lot_receipt(lot, zone, tracked)
        rows.append({**receipt, "created": created, "membership_added": created and receipt["random_lot"]})
    return JsonResponse({
        "ok": True, "mode": RANDOM_LOTS_CREATE_MODE, "received": len(rows),
        "created": sum(row["created"] for row in rows), "updated": 0, "lots": rows,
    })


def _save_calendar_photos(payload):
    """Cache photos for existing listings without replaying a full auction import."""
    records = payload["lots"]
    if set(payload) != {"mode", "lots"} or not 1 <= len(records) <= 32:
        return JsonResponse({"ok": False, "error": "Supply 1–32 photos without other changes."}, status=400)

    listing = ("source", "source_lot_id", "lot_number", "sale_url", "lot_url")
    # A blank image URL is an explicit precondition, never a wildcard.
    # Recheck it under the same row lock as a previously known CDN URL.
    identity = (*listing, "image_url")
    fields = {"id", "saved_image_base64", *identity}
    prepared = {}
    for index, row in enumerate(records):
        if (not isinstance(row, dict) or set(row) != fields
                or type(row["id"]) is not int or not 0 < row["id"] < 2**63 or row["id"] in prepared
                or not all(isinstance(row[key], str) and row[key].strip() for key in listing)
                or not isinstance(row["image_url"], str)
                or (row["image_url"] != "" and (
                    not row["image_url"].startswith("https://")
                    or _calendar_image_url(
                        row["image_url"], source=row["source"], source_lot_id=row["source_lot_id"],
                        lot_number=row["lot_number"], lot_url=row["lot_url"],
                    ) != row["image_url"]
                ))):
            return JsonResponse({"ok": False, "error": f"Invalid photo identity at lots[{index}]."}, status=400)
        try:
            prepared[row["id"]] = (row, prepare_saved_calendar_image(row["saved_image_base64"]))
        except ValueError as exc:
            return JsonResponse({"ok": False, "error": f"lots[{index}]: {exc}"}, status=400)

    # Lock in a stable order and verify the entire batch before writing any files.
    # A newer observation or an already saved photo must win over a stale upload.
    with transaction.atomic():
        lots = list(AuctionWatchLot.objects.select_for_update().filter(
            pk__in=prepared, active=True, superseded_by__isnull=True,
        ).only(*identity).order_by("pk"))
        if len(lots) != len(prepared) or any(
            getattr(lot, key) != prepared[lot.pk][0][key] for lot in lots for key in identity
        ):
            return JsonResponse({"ok": False, "error": "Lot or photo changed. Refresh the batch."}, status=409)
        for lot in lots:
            lot.image_url = store_saved_calendar_image(prepared[lot.pk][1])
        AuctionWatchLot.objects.bulk_update(lots, ["image_url"])
    return JsonResponse({"ok": True, "images_saved": len(lots)})


@csrf_exempt
@require_POST
def sync_auction_calendar(request):
    if not os.environ.get("CATALOG_API_KEY", "").strip():
        return JsonResponse({"ok": False, "error": "Calendar sync is not configured."}, status=503)
    if not _sync_authorized(request):
        return JsonResponse({"ok": False, "error": "Unauthorized."}, status=401)
    try:
        body = request.body
    except RequestDataTooBig:
        return JsonResponse({"ok": False, "error": "Sync payload is too large."}, status=413)
    if len(body) > MAX_SYNC_BYTES:
        return JsonResponse({"ok": False, "error": "Sync payload is too large."}, status=413)

    try:
        payload = json.loads(body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "Request body must be valid JSON."}, status=400)
    if not isinstance(payload, dict) or not isinstance(payload.get("lots"), list):
        return JsonResponse({"ok": False, "error": "Request must contain a lots array."}, status=400)
    if len(payload["lots"]) > MAX_SYNC_LOTS:
        return JsonResponse({"ok": False, "error": f"At most {MAX_SYNC_LOTS} lots may be synced at once."}, status=400)
    mode = payload.get("mode")
    if mode == "save_photos":
        return _save_calendar_photos(payload)
    if mode not in (None, RANDOM_LOTS_CREATE_MODE):
        return JsonResponse({"ok": False, "error": "Unknown sync mode."}, status=400)
    create_only = mode == RANDOM_LOTS_CREATE_MODE
    if create_only and (not 1 <= len(payload["lots"]) <= RANDOM_LOTS_BATCH or payload.get("artist_links")):
        return JsonResponse({"ok": False, "error": f"Supply 1–{RANDOM_LOTS_BATCH} lots without artist link changes."}, status=400)
    raw_artist_links = payload.get("artist_links", [])
    if not isinstance(raw_artist_links, list):
        return JsonResponse({"ok": False, "error": "artist_links must be an array."}, status=400)
    if len(raw_artist_links) > MAX_SYNC_LOTS:
        return JsonResponse(
            {"ok": False, "error": f"At most {MAX_SYNC_LOTS} artist links may be synced at once."},
            status=400,
        )

    zone = _calendar_zone()
    prepared = []
    prepared_images = []
    input_identities = set()
    prepared_artist_links: dict[str, tuple[str, str]] = {}
    try:
        for index, record in enumerate(raw_artist_links):
            if not isinstance(record, dict):
                raise ValueError(f"artist_links[{index}] must be an object")
            name = _text(record.get("name"), 255)
            if not name:
                raise ValueError(f"artist_links[{index}].name is required")
            normalized_name = artist_identity_key(name)[:255]
            if not normalized_name:
                raise ValueError(f"artist_links[{index}].name is invalid")
            artprice_url = _validated_artist_artprice_url(record.get("artprice_url"))
            if not artprice_url:
                raise ValueError(f"artist_links[{index}].artprice_url is required")
            existing = prepared_artist_links.get(normalized_name)
            if existing and existing[1] != artprice_url:
                raise ValueError(f"artist_links[{index}] conflicts with another link for {name}")
            if existing is None or name.casefold() < existing[0].casefold():
                prepared_artist_links[normalized_name] = (name, artprice_url)

        for index, record in enumerate(payload["lots"]):
            if not isinstance(record, dict):
                raise ValueError(f"lots[{index}] must be an object")
            source = _text(record.get("source"), 80)
            if not source:
                raise ValueError(f"lots[{index}].source is required")
            source_lot_id = _text(record.get("source_lot_id"), 255) or _fallback_lot_id(record)
            if create_only:
                key = (source, source_lot_id)
                if source != record.get("source") or source_lot_id != record.get("source_lot_id") or key in input_identities:
                    raise ValueError(f"lots[{index}] requires a distinct, exact source and source_lot_id")
                input_identities.add(key)
            event_value = record.get("end_at") or record.get("start_at") or record.get("event_at")
            event_at, is_all_day = _source_datetime(event_value, zone)
            is_all_day = bool(record.get("is_all_day")) or is_all_day
            auction_house = _text(record.get("auction_house"), 255)
            sale_url = _url(record.get("sale_url"))
            lot_number = _text(record.get("lot_number"), 80)
            lot_url = _url(record.get("lot_url"))
            image_url = _calendar_image_url(
                record.get("image_url"), source=source, source_lot_id=source_lot_id,
                lot_number=lot_number, lot_url=lot_url,
            )
            first_seen_at, _ = _source_datetime(record.get("first_seen_at"), zone)
            last_seen_at, _ = _source_datetime(record.get("last_seen_at"), zone)
            source_status = _text(record.get("status") or "unchanged", 24).lower()
            sold_price = _sold_price(record.get("sold_price"))
            active = sold_price is None and source_status != "ended" and record.get("active", True) is not False
            defaults = {
                "artist": _text(record.get("artist"), 255),
                "artist_watchlist_name": _text(record.get("artist_watchlist_name"), 255),
                "title": _text(record.get("title"), 500),
                "medium": _text(record.get("medium"), 500),
                "auction_house": auction_house,
                "sale_title": _text(record.get("sale_title"), 500),
                "lot_number": lot_number,
                "location": _text(record.get("location"), 255),
                "event_at": calendar_event_at(
                    event_at, source=source, auction_house=auction_house, sale_url=sale_url, is_all_day=is_all_day,
                    lot_number=lot_number, source_lot_id=source_lot_id, lot_url=lot_url, image_url=image_url,
                    observed_at=last_seen_at,
                ),
                "is_all_day": is_all_day,
                "estimate_low": _decimal(record.get("estimate_low")),
                "estimate_high": _decimal(record.get("estimate_high")),
                "currency": _text(record.get("currency"), 8).upper(),
                "current_bid": _decimal(record.get("current_bid")),
                "bid_count": _nonnegative_integer(record.get("bid_count")),
                "lot_url": lot_url,
                "sale_url": sale_url,
                "image_url": image_url,
                "source_status": source_status,
                "active": active,
                "source_first_seen_at": first_seen_at,
                "source_last_seen_at": last_seen_at,
            }
            if create_only:
                sale_day = record.get("calendar_day")
                if (not isinstance(sale_day, str) or _calendar_requested_date(sale_day) is None
                        or defaults["event_at"] is None or timezone.localdate(defaults["event_at"], zone).isoformat() != sale_day):
                    raise ValueError(f"lots[{index}].calendar_day must match the Calendar-local auction date")
            # Missing results on a legacy or partial refresh are not a retraction.
            if sold_price is not None:
                defaults["sold_price"] = sold_price
                defaults["sold_currency"] = _text(record.get("sold_currency"), 8).upper() or defaults["currency"]
            artist_name = defaults["artist_watchlist_name"] or defaults["artist"]
            normalized_artist_name = artist_identity_key(artist_name)[:255]
            saved_image = None
            if "saved_image_base64" in record:
                try:
                    saved_image = prepare_saved_calendar_image(record["saved_image_base64"])
                except ValueError as exc:
                    raise ValueError(f"lots[{index}].{exc}") from exc
            prepared_images.append(saved_image)
            prepared.append((source, source_lot_id, defaults, artist_name, normalized_artist_name))
    except ValueError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)

    created_count = 0
    updated_count = 0
    ended_count = 0
    stale_preserved_count = 0
    # Every record has passed validation before either files or database rows change.
    try:
        for prepared_lot, saved_image in zip(prepared, prepared_images):
            if saved_image is not None:
                prepared_lot[2]["image_url"] = store_saved_calendar_image(saved_image)
    except OSError:
        return JsonResponse({"ok": False, "error": "Calendar image storage is unavailable. Please retry."}, status=503)
    if create_only:
        return _create_random_lots(prepared, zone)
    tracked = calendar_tracked_credit()
    with transaction.atomic():
        regular_ids = set()
        artists_by_key: dict[str, AuctionWatchArtist] = {}
        for normalized_name, (name, artprice_url) in prepared_artist_links.items():
            artist, _created = AuctionWatchArtist.objects.update_or_create(
                normalized_name=normalized_name,
                defaults={"name": name, "artprice_url": artprice_url},
            )
            artists_by_key[normalized_name] = artist

        for (source, source_lot_id, defaults, artist_name, normalized_artist_name), saved_image in zip(prepared, prepared_images):
            if normalized_artist_name:
                artist = artists_by_key.get(normalized_artist_name)
                if artist is None:
                    artist, _created = AuctionWatchArtist.objects.get_or_create(
                        normalized_name=normalized_artist_name,
                        defaults={"name": artist_name},
                    )
                    artists_by_key[normalized_artist_name] = artist
                defaults["watchlist_artist"] = artist
            existing_lot = AuctionWatchLot.objects.select_for_update().filter(
                source=source, source_lot_id=source_lot_id,
            ).first()
            if existing_lot is not None:
                incoming_observed_at = defaults["source_last_seen_at"]
                if existing_lot.source_last_seen_at is not None and (
                    incoming_observed_at is None or incoming_observed_at < existing_lot.source_last_seen_at
                ):
                    # Another PC can upload retained cache after a source block.
                    # Receiving it must not roll back fresher public observations
                    # or make their original source/sync times appear newer.
                    stale_preserved_count += 1
                    ended_count += int(not existing_lot.active)
                    continue
                if existing_lot.superseded_by_id is not None:
                    defaults["active"] = False
                if source == "Doyle" and defaults["title"] == f"Lot {defaults['lot_number']}" and existing_lot.title:
                    defaults.pop("title")
                if saved_image is None and is_saved_calendar_image_url(existing_lot.image_url):
                    defaults.pop("image_url", None)
                elif (
                    not defaults["image_url"]
                    and (
                        (source == "Invaluable" and (
                            existing_lot.image_url.startswith("https://image.invaluable.com/housePhotos/")
                            or CLARS_COVER.fullmatch(existing_lot.image_url)
                        ))
                        or (source == "Ald Fryslân" and BIDVISE_LOT_PHOTO.fullmatch(existing_lot.image_url))
                        or (source == "Tiroche Auction House" and TIROCHE_LOT_PHOTO.fullmatch(existing_lot.image_url))
                        or (source == "Bukowskis" and bukowskis_photo_matches(
                            existing_lot.image_url, source, source_lot_id,
                            existing_lot.lot_number, existing_lot.lot_url,
                        ))
                    )
                    and existing_lot.lot_url and existing_lot.lot_url == defaults["lot_url"]
                    and existing_lot.lot_number == defaults["lot_number"]
                    and existing_lot.auction_house == defaults["auction_house"]
                    and (not existing_lot.sale_url or not defaults["sale_url"]
                         or existing_lot.sale_url == defaults["sale_url"])
                ):
                    # A partial refresh of this listing can omit the catalog photo.
                    defaults.pop("image_url")
                if existing_lot.sold_price is not None and existing_lot.sold_price > 0:
                    defaults["active"] = False
                    if "sold_price" not in defaults:
                        defaults["sold_currency"] = existing_lot.sold_currency or existing_lot.currency
                if "sold_price" in defaults and not defaults["sold_currency"]:
                    defaults["sold_currency"] = existing_lot.sold_currency or existing_lot.currency
            lot, created = AuctionWatchLot.objects.update_or_create(
                source=source,
                source_lot_id=source_lot_id,
                defaults=defaults,
            )
            if not created and (is_regular_catalog_lot(lot, tracked)
                                or (existing_lot is not None and is_regular_catalog_lot(existing_lot, tracked))):
                regular_ids.add(lot.pk)
            created_count += int(created)
            updated_count += int(not created)
            ended_count += int(not defaults["active"])
        clear_regular_random_flags(regular_ids)

    return JsonResponse(
        {
            "ok": True,
            "received": len(prepared),
            "created": created_count,
            "updated": updated_count,
            "ended": ended_count,
            "stale_preserved": stale_preserved_count,
            "artist_links": len(prepared_artist_links),
            "images_received": sum(image is not None for image in prepared_images),
            "sold_prices_received": sum("sold_price" in prepared_lot[2] for prepared_lot in prepared),
        }
    )
