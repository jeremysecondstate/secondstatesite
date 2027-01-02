"""Write-only publication of the reviewed photo package from the books computer."""
from hashlib import sha256
from io import BytesIO
import json
import os
import time
from zipfile import BadZipFile, ZIP_STORED, ZipFile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from django.core.files import locks
from django.http import HttpResponse, JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import capital_snapshot
from . import inventory_proposals as catalog

MAX_BYTES = 24 * 1024 * 1024
FIELDS = {"source_artist", "source_title", "artist", "title", "year_text", "medium", "dimensions",
          "edition", "object_notes", "condition", "provenance", "literature", "description"}


def signed_message(timestamp, digest):
    return f"secondstate.art/inventory-catalog/v1\0{timestamp}\0{digest}".encode()


def _preflight(body):
    rows = catalog._roster()
    ids = {row["id"] for row in rows}
    with ZipFile(BytesIO(body)) as package:
        names = set(package.namelist())
        if (not ids or len(names) != len(package.infolist()) or "entries.json" not in names
                or not names <= {"entries.json", *(key + ".jpg" for key in ids)}
                or any(item.compress_type != ZIP_STORED or item.flag_bits & 1
                       or not 0 < item.file_size <= 2_000_000 for item in package.infolist())
                or sum(item.file_size for item in package.infolist()) > MAX_BYTES):
            raise ValueError("Invalid catalog files")
        approved = json.loads(package.read("entries.json"))
        if (not isinstance(approved, dict) or not approved or not approved.keys() <= ids
                or any(name[:-4] not in approved for name in names if name.endswith(".jpg"))):
            raise ValueError("Invalid catalog index")
        for row in rows:
            if row["id"] not in approved:
                continue
            entry = approved[row["id"]]
            if (not isinstance(entry, dict) or not entry.keys() <= FIELDS
                    or any(not isinstance(value, str) for value in entry.values())
                    or not catalog._reviewed(row, approved)):
                raise ValueError("Catalog differs from Fall Inventory")
        entries = catalog._entries(rows, package, export=True)
    # Verify that the server can actually render all the supplied photos and text before replacing anything.
    pdf = catalog._build_pdf(catalog.pdf_context(entries))
    return dict(works=len(entries), reviewed=len(approved), photos=len(names) - 1, pdf_bytes=pdf.getbuffer().nbytes)


@never_cache
@csrf_exempt  # Only a publisher signature authorizes writes. Session cookies have no authority.
@require_POST
def publish(request):
    if request.content_type != "application/zip":
        return HttpResponse(status=415)
    digest = request.headers.get("X-Catalog-SHA256", "")
    try:
        timestamp = int(request.headers.get("X-Catalog-Time", ""))
        if len(digest) != 64 or abs(time.time() - timestamp) > 300:
            return HttpResponse(status=403)
        key = os.environ.get("CAPITAL_PUBLIC_KEY", capital_snapshot.PUBLIC_KEY)
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
            bytes.fromhex(request.headers.get("X-Catalog-Signature", "")), signed_message(timestamp, digest)
        )
    except (InvalidSignature, ValueError):
        return HttpResponse(status=403)

    body = request.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES:
        return HttpResponse(status=413)
    if sha256(body).hexdigest() != digest:
        return HttpResponse(status=400)
    try:
        receipt = _preflight(body)
    except (BadZipFile, KeyError, ValueError, TypeError, FileNotFoundError):
        return HttpResponse(status=400)

    path = catalog.catalog_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.with_suffix(".lock").open("a+b") as lock:
        if not locks.lock(lock, locks.LOCK_EX):
            return HttpResponse(status=409)
        try:
            previous = path.read_bytes() if path.is_file() else None
            if previous != body:
                if previous is not None:
                    if timestamp <= path.stat().st_mtime:
                        return HttpResponse(status=409)
                    capital_snapshot._commit(path.with_suffix(".previous"), previous)
                capital_snapshot._commit(path, body)
            stored = sha256(path.read_bytes()).hexdigest()
            if stored != digest:
                raise OSError("Inventory verification failed")
        finally:
            locks.unlock(lock)
    return JsonResponse({"sha256": stored, **receipt})
