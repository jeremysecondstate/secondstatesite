"""Validate Discovery recommendations and bind them to the evidence the worker saw."""

from hashlib import sha256
import json
import re
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.core.validators import URLValidator

from .calendar_market_evidence import valid_object_evidence
from .calendar_market_review import review_fingerprint


LABELS = ("priority", "curatorial", "market", "watch")
_validate_url = URLValidator(schemes=["http", "https"])


def public_url(value):
    """Allow normal public web links only. No URL is fetched during validation."""
    if not isinstance(value, str) or len(value) > 2000 or "\\" in value or re.search(r"[\x00-\x20\x7f]", value):
        return ""
    try:
        _validate_url(value)
        url = urlsplit(value)
        host = (url.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        if (url.username is not None or url.password is not None or url.port not in (None, 80, 443)
                or "." not in host or not re.fullmatch(r"[a-z][a-z0-9-]*", host.split(".")[-1])
                or host.endswith((".local", ".internal", ".localhost", ".home", ".lan", ".localdomain"))):
            return ""
    except (ValidationError, ValueError):
        return ""
    return value


def _text(value, field, maximum, *, required=True):
    if (not isinstance(value, str) or len(value) > maximum or (required and not value.strip())
            or re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", value)):
        raise ValueError(f"Invalid {field} (up to {maximum} characters).")
    return value.strip()


def recommendation(labels, reason, cautions, sources):
    if (not isinstance(labels, list) or len(labels) > len(LABELS)
            or any(label not in LABELS for label in labels) or len(set(labels)) != len(labels)):
        raise ValueError("Use distinct labels from priority, curatorial, market and watch.")
    if not isinstance(sources, list) or len(sources) > 10:
        raise ValueError("Provide up to ten sources.")
    citations, seen = [], set()
    for source in sources:
        if not isinstance(source, dict) or set(source) - {"object_evidence"} != {"label", "url"}:
            raise ValueError("Every source needs a label and a public web link.")
        label = _text(source["label"], "source label", 300)
        url = public_url(source["url"])
        if not url:
            raise ValueError("Use public HTTP or HTTPS source links without credentials.")
        parts = urlsplit(url)
        identity = (parts.hostname.rstrip("."), parts.path.rstrip("/"), parts.query)
        if identity in seen:
            raise ValueError("Use distinct evidence links.")
        seen.add(identity)
        citation = {"label": label, "url": url}
        if "object_evidence" in source:
            if not valid_object_evidence(source["object_evidence"]):
                raise ValueError("Cite a hand signature or a documented prewar impression.")
            citation["object_evidence"] = source["object_evidence"]
        citations.append(citation)
    if labels and not citations:
        raise ValueError("A recommendation requires cited evidence.")
    if "market" in labels and len(citations) < 2:
        raise ValueError("Market recommendations require at least two distinct sources.")
    return {
        "labels": labels, "sources": citations, "reason": _text(reason, "reason", 4000),
        "cautions": _text(cautions, "cautions", 2000, required=False),
    }


def evidence_fingerprint(lot, row):
    """Include the effective attribution, venue, image, prices and current market evidence."""
    facts = (
        review_fingerprint(lot, row["attribution_label"], row["sale_country"], row["sale_region"]),
        lot.image_url, lot.current_bid, lot.bid_count, lot.sold_price, lot.sold_currency, lot.active,
        row["market_review_status"], row["market_mismatch"],
    )
    if row.get("market_object_sources"):
        facts += (row["market_object_sources"],)
    encoded = json.dumps(facts, cls=DjangoJSONEncoder, sort_keys=True, separators=(",", ":"))
    return sha256(encoded.encode()).hexdigest()


def write_fingerprint(evidence, review, feedback):
    """Protect concurrent decisions while keeping feedback separate from review validity."""
    revision = review.revision if review else 0
    return sha256(f"{evidence}:{revision}:{feedback}".encode()).hexdigest()


def current_review(review, evidence):
    if not review or review.fingerprint != evidence:
        return None
    try:
        result = recommendation(review.labels, review.reason, review.cautions, review.sources)
    except ValueError:
        return None
    return {**result, "reviewed_at": review.reviewed_at.isoformat()}


def discovery_state(lot, row):
    evidence = evidence_fingerprint(lot, row)
    review = getattr(lot, "discovery_review", None)
    feedback = getattr(getattr(lot, "discovery_feedback", None), "feedback", "")
    return {
        "review": current_review(review, evidence),
        "fingerprint": write_fingerprint(evidence, review, feedback),
        "feedback": feedback,
    }
