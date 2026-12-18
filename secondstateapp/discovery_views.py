"""Read and publish Discovery reviews, independently of staff feedback and Calendar sync."""

from datetime import datetime, time
import json
import re

from django.contrib.admin.views.decorators import staff_member_required
from django.core.exceptions import RequestDataTooBig
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt, csrf_protect
from django.views.decorators.http import require_http_methods, require_POST

from .calendar_catalog_scope import calendar_survivors, calendar_tracked_credit, is_regular_catalog_lot
from .calendar_discoveries import catalog_signals
from .calendar_market_review import market_review_fields
from .calendar_views import _calendar_lot_image, _calendar_zone, _market_review_projections, _sync_authorized
from .discovery_reviews import discovery_state, evidence_fingerprint, public_url, recommendation, write_fingerprint
from .models import AuctionLotDiscoveryFeedback, AuctionLotDiscoveryReview


MAX_ID = 2**63 - 1
MAX_PAGE = 200
MAX_BATCH = 100


class StaleDiscovery(ValueError):
    pass


def _json(request, max_bytes):
    body = request.body
    if len(body) > max_bytes:
        raise RequestDataTooBig
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        raise ValueError("Provide valid JSON.") from None


def _identity(item):
    pk, fingerprint = item.get("id"), item.get("fingerprint")
    if type(pk) is not int or not 1 <= pk <= MAX_ID:
        raise ValueError("Provide a positive Calendar ID.")
    if not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
        raise ValueError("Supply the current Discovery fingerprint.")
    return pk, fingerprint


def _plan(payload):
    if not isinstance(payload, dict) or set(payload) != {"reviews"}:
        raise ValueError("Provide a reviews array.")
    reviews = payload["reviews"]
    if not isinstance(reviews, list) or not 1 <= len(reviews) <= MAX_BATCH:
        raise ValueError(f"Provide between 1 and {MAX_BATCH} reviews.")
    plan = {}
    for item in reviews:
        if not isinstance(item, dict) or set(item) - {"id", "fingerprint", "labels", "reason", "cautions", "sources"}:
            raise ValueError("Unexpected review fields.")
        pk, fingerprint = _identity(item)
        if pk in plan:
            raise ValueError("Provide one decision per lot.")
        plan[pk] = (fingerprint, recommendation(
            item.get("labels"), item.get("reason"), item.get("cautions", ""), item.get("sources", []),
        ))
    return plan


def _eligible():
    zone = _calendar_zone()
    today = datetime.combine(timezone.localdate(timezone=zone), time.min, tzinfo=zone)
    return calendar_survivors().filter(event_at__gte=today).order_by("pk")


def _read(params):
    lots = _eligible().select_related("market_review", "discovery_review", "discovery_feedback")
    if "ids" in params:
        ids = params["ids"].split(",")
        if (not 1 <= len(ids) <= MAX_PAGE or len(set(ids)) != len(ids)
                or any(not re.fullmatch(r"[1-9]\d{0,18}", pk) or int(pk) > MAX_ID for pk in ids)):
            raise ValueError(f"Provide up to {MAX_PAGE} distinct positive IDs.")
        lots = lots.filter(pk__in=ids)
        limit = len(ids)
    else:
        cursor, limit = int(params.get("cursor", 0)), int(params.get("limit", 100))
        if not 0 <= cursor <= MAX_ID or not 1 <= limit <= MAX_PAGE:
            raise ValueError("Invalid cursor or limit.")
        lots = lots.filter(pk__gt=cursor)
    # Scan forward once in ID order without recalculating the full historical roster per page.
    tracked = calendar_tracked_credit()
    page = []
    next_cursor = None
    for lot in lots.iterator(chunk_size=limit + 1):
        if is_regular_catalog_lot(lot, tracked):
            continue
        if len(page) == limit:
            next_cursor = str(page[-1].pk)
            break
        page.append(lot)
    rows = _market_review_projections(page)
    for lot, row in zip(page, rows):
        row.update(market_review_fields(lot, row))
        row.update(discovery_state(lot, row))
        row.update(
            needs_refresh=row["review"] is None and hasattr(lot, "discovery_review"),
            lot_url=public_url(lot.lot_url), sale_url=public_url(lot.sale_url),
            image_url=public_url(lot.image_url) or public_url(_calendar_lot_image(lot)),
            current_bid=lot.current_bid, bid_count=lot.bid_count,
            calendar_day=timezone.localdate(lot.event_at, _calendar_zone()).isoformat(),
            discovery_signals=(["mismatch"] if row["market_mismatch"] else []) + catalog_signals(lot),
        )
    return {"lots": rows, "next_cursor": next_cursor}


def _locked(plan, *, feedback=False):
    # All writers lock the same lot rows in ID order, before loading any nullable joins.
    base = calendar_survivors().order_by("pk") if feedback else _eligible()
    ids = list(base.filter(pk__in=plan).select_for_update().values_list("pk", flat=True))
    tracked = calendar_tracked_credit()
    lots = list(base.filter(pk__in=ids).select_related("market_review", "discovery_review", "discovery_feedback"))
    if len(lots) != len(plan) or any(is_regular_catalog_lot(lot, tracked) for lot in lots):
        raise StaleDiscovery("One or more lots are no longer eligible. Refresh Discoveries.")
    checked = []
    for lot, row in zip(lots, _market_review_projections(lots)):
        row.update(market_review_fields(lot, row))
        evidence = evidence_fingerprint(lot, row)
        review = getattr(lot, "discovery_review", None)
        preference = getattr(getattr(lot, "discovery_feedback", None), "feedback", "")
        if write_fingerprint(evidence, review, preference) != plan[lot.pk][0]:
            raise StaleDiscovery(f"Lot {lot.pk}, its review or feedback changed. Refresh Discoveries.")
        checked.append((lot, evidence, review))
    return checked


@transaction.atomic
def _publish(plan):
    created, updated = [], []
    for lot, evidence, review in _locked(plan):
        if review is None:
            review = AuctionLotDiscoveryReview(lot=lot)
            created.append(review)
        else:
            review.revision += 1
            review.reviewed_at = timezone.now()
            updated.append(review)
        review.fingerprint = evidence
        for field, value in plan[lot.pk][1].items():
            setattr(review, field, value)
    AuctionLotDiscoveryReview.objects.bulk_create(created)
    AuctionLotDiscoveryReview.objects.bulk_update(
        updated, ["fingerprint", "revision", "labels", "reason", "cautions", "sources", "reviewed_at"],
    )
    return {"reviewed_ids": list(plan)}


@csrf_exempt
@never_cache
@require_http_methods(["GET", "POST"])
def discovery_review(request):
    if not _sync_authorized(request):
        return JsonResponse({"ok": False, "error": "Unauthorized."}, status=401)
    try:
        result = _read(request.GET) if request.method == "GET" else _publish(_plan(_json(request, 1_000_000)))
    except RequestDataTooBig:
        return JsonResponse({"ok": False, "error": "Review batch too large."}, status=413)
    except StaleDiscovery as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=409)
    except ValueError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    return JsonResponse({"ok": True, **result})


@never_cache
@staff_member_required
@csrf_protect
@require_POST
def discovery_feedback(request):
    try:
        item = _json(request, 4096)
        if not isinstance(item, dict) or set(item) != {"id", "feedback", "fingerprint"}:
            raise ValueError("Provide the lot ID, feedback and fingerprint.")
        pk, fingerprint = _identity(item)
        feedback = item["feedback"]
        if feedback != "" and feedback not in AuctionLotDiscoveryFeedback.Choice.values:
            raise ValueError("Choose interesting, pass, track or an empty value to clear feedback.")
        with transaction.atomic():
            (_, evidence, review), = _locked({pk: (fingerprint, None)}, feedback=True)
            AuctionLotDiscoveryFeedback.objects.update_or_create(
                lot_id=pk, defaults={"feedback": feedback, "updated_by": request.user},
            )
    except RequestDataTooBig:
        return JsonResponse({"ok": False, "error": "Feedback payload too large."}, status=413)
    except StaleDiscovery as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=409)
    except ValueError as exc:
        return JsonResponse({"ok": False, "error": str(exc)}, status=400)
    return JsonResponse({"ok": True, "id": pk, "feedback": feedback,
                         "fingerprint": write_fingerprint(evidence, review, feedback)})
