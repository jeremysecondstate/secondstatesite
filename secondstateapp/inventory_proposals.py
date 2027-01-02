"""Staff inventory proposals. The books own membership, never recipient copy."""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from io import BytesIO
import json
import re
from urllib.parse import urlencode
from zipfile import BadZipFile, ZipFile

from django.contrib.admin.views.decorators import staff_member_required
from django.http import FileResponse, Http404
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from . import capital_snapshot
from .consignment_proposals import ProposalPhotoError, _build_pdf, _range

SHEET = "Fall Inventory"
TEMPLATE = "calendar/inventory_proposals.html"


@dataclass
class Print:
    pk: str
    artist: str
    title: str
    year_text: str
    medium: str
    page_url: str
    estimate_cents: tuple[int, int] | None = None
    dimensions: str = ""
    edition: str = ""
    object_notes: str = ""
    condition: str = ""
    provenance: str = ""
    literature: str = ""
    description: str = ""
    photo_url: str = ""
    photo_data: bytes = b""

    @property
    def estimate(self):
        return _usd_range(*self.estimate_cents) if self.estimate_cents else "Pending"


def _usd_range(low, high):
    return _range(Decimal(low) / 100, Decimal(high) / 100)


def _estimate_cents(row):
    # Only the synced Fall Inventory appraisal columns (K and L) are recipient-facing.
    try:
        low, high = (Decimal(str(row.get(key))) for key in ("low", "high"))
        if low.is_finite() and high.is_finite() and 0 < low <= high:
            cents = (low * 100, high * 100)
            if all(value == value.to_integral_value() for value in cents):
                return tuple(map(int, cents))
    except InvalidOperation:
        pass
    return None


def catalog_path():
    return capital_snapshot.location().parent.parent / "inventory" / "catalog.zip"


def _artist(name):
    surname, _, given = name.partition(",")
    if given.strip().endswith("(after)"):
        return f"After {given.removesuffix('(after)').strip()} {surname}"
    return f"{given.strip()} {surname}".strip()


def _roster():
    books = capital_snapshot.read()
    inventory, = (item for item in books["internal"]["inventories"] if item["sheet"] == SHEET)
    items = inventory["items"]
    if len(items) != inventory["count"] or len({row["id"] for row in items}) != len(items):
        raise ValueError("Incomplete inventory")
    if any(not re.fullmatch(r"[-\w]+", row["id"], re.ASCII)
           or not row["artist"].strip() or not row["title"].strip() for row in items):
        raise ValueError("Incomplete print identification")
    return sorted(items, key=lambda row: (row["artist"].casefold(), row["title"].casefold(), row["id"]))


def _reviewed(row, reviewed):
    # Never attach another impression's photo or notes after a correction/reused ID.
    copy = reviewed.get(row["id"], {})
    if (copy.get("source_artist"), copy.get("source_title")) == (row["artist"], row["title"]):
        return copy
    return {}


def _entries(rows, package, *, export=False):
    reviewed = json.loads(package.read("entries.json")) if package else {}
    photos = set(package.namelist()) if package else set()
    result = []
    for row in rows:
        key = row["id"]
        copy = _reviewed(row, reviewed)
        entry = Print(
            pk=key, artist=copy.get("artist") or _artist(row["artist"]),
            estimate_cents=_estimate_cents(row),
            title=copy.get("title") or row["title"], year_text=copy.get("year_text") or row.get("year", ""),
            medium=copy.get("medium") or row.get("medium", ""),
            page_url=reverse("inventory_proposals") + "?" + urlencode({"work": key}),
            dimensions=copy.get("dimensions", ""), edition=copy.get("edition", ""),
            object_notes=copy.get("object_notes", ""), condition=copy.get("condition", ""),
            provenance=copy.get("provenance", ""), literature=copy.get("literature", ""),
            description=copy.get("description", ""),
        )
        if copy and f"{key}.jpg" in photos:
            entry.photo_url = reverse("inventory_proposal_photo", args=[key])
            if export:
                entry.photo_data = package.read(f"{key}.jpg")
        result.append(entry)
    return result


def pdf_context(entries):
    # Sum only the works in this packet, after selection and deduplication.
    priced = [entry.estimate_cents for entry in entries if entry.estimate_cents]
    summary = ""
    if len(entries) > 1 and priced:
        low, high = zip(*priced)
        label = "Total" if len(priced) == len(entries) else f"Subtotal ({len(priced)} of {len(entries)} works)"
        summary = f"{label}: {_usd_range(sum(low), sum(high))}"
    return dict(inventory=True, house_name="SecondState", season_label="Inventory Proposal Catalog",
                entries=entries, estimate_summary=summary)


def _context(request, *, export=False):
    try:
        rows = _roster()
        if export and ("work" in request.GET or request.GET.get("scope") == "selection"):
            ids = set(request.GET.getlist("work"))
            if not ids or not ids <= {row["id"] for row in rows}:
                raise Http404("Select prints from the current inventory.")
            rows = [row for row in rows if row["id"] in ids]
        path = catalog_path()
        if path.is_file():
            with ZipFile(path) as package:
                entries = _entries(rows, package, export=export)
        else:
            entries = _entries(rows, None)
    except (OSError, BadZipFile, KeyError, ValueError, TypeError, AttributeError):
        return {"error": "Fall Inventory is unavailable. Check the private books sync and catalog files."}
    if not entries:
        return {}
    current = request.GET.get("work", entries[0].pk)
    index = next((i for i, entry in enumerate(entries) if entry.pk == current), None)
    if index is None:
        raise Http404("Unknown inventory artwork.")
    return dict(**pdf_context(entries), entry=entries[index], position=index + 1,
                previous=entries[index - 1] if index else None,
                following=entries[index + 1] if index + 1 < len(entries) else None,
                unpriced=[entry for entry in entries if not entry.estimate_cents],
                missing=[entry for entry in entries if not entry.photo_url])


@never_cache
@staff_member_required
@require_safe
def workspace(request):
    return render(request, TEMPLATE, _context(request))


@never_cache
@staff_member_required
@require_safe
def photo(request, work):
    try:
        row = next((item for item in _roster() if item["id"] == work), None)
        with ZipFile(catalog_path()) as package:
            if not row or not _reviewed(row, json.loads(package.read("entries.json"))):
                raise Http404("Photograph unavailable.")
            data = package.read(f"{work}.jpg")
    except (OSError, KeyError, BadZipFile, ValueError, TypeError, AttributeError):
        raise Http404("Photograph unavailable.") from None
    return FileResponse(BytesIO(data), content_type="image/jpeg")


@never_cache
@staff_member_required
@require_safe
def catalog_pdf(request):
    context = _context(request, export=True)
    if not context.get("entries"):
        raise Http404("No inventory available.")
    entries = context["entries"]
    try:
        pdf = _build_pdf(context)
    except ProposalPhotoError:
        context["error"] = "A catalog photo could not be read. Check the photographs and try again."
        return render(request, TEMPLATE, context, status=422)
    filename = f"SecondState-{len(entries)}-print{'s' if len(entries) != 1 else ''}.pdf"
    return FileResponse(pdf, as_attachment=True, filename=filename, content_type="application/pdf")
