"""Read-only local index of supporting material for the staff capital dashboard.

The index describes documents. A receipt, an invoice, and a bank confirmation can
refer to the same event. No totals or journal entries are inferred from these files.
Content never runs as code and raw document text never goes into the cache or UI.
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import logging
import math
import os
import re
import tempfile
from collections import Counter
from datetime import datetime
from email import policy
from email.parser import BytesParser
from pathlib import Path


def _paths(root):
    """Inventory every path, separating originals from generated files."""
    files, excluded = [], Counter()

    def fail(err):
        raise err

    for base, dirs, names in os.walk(root, onerror=fail):
        dirs[:] = [name for name in dirs if not (Path(base) / name).is_symlink()
                   and not getattr(Path(base) / name, "is_junction", lambda: False)()]
        for name in names:
            path = Path(base) / name
            rel = path.relative_to(root)
            if name.startswith("~$") or name in {".DS_Store", "desktop.ini", "Thumbs.db"} or path.is_symlink():
                excluded["System files and links"] += 1
            elif len(rel.parts) == 1 and name.casefold() in {
                "supreme.xlsm", "second state books — general ledger.xlsm", "ss transactions.gsheet"
            }:
                excluded["Primary books"] += 1
            elif rel.parts[0] == "_BOOKKEEPING" and rel.parts[1:2] not in {
                ("evidence",), ("equipment-review",)
            }:
                excluded["Bookkeeping history and control files"] += 1
            elif any(
                p.name.lower().endswith("_files") and
                (root / p.with_name(p.name[:-6] + ".html")).is_file()
                for p in rel.parents
            ):
                excluded["Saved page assets"] += 1
            else:
                files.append(rel)
    return sorted(files, key=lambda p: p.as_posix().casefold()), dict(excluded)


async def _win_ocr(data):
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.media.ocr import OcrEngine
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream)
    writer.write_bytes(data)
    await writer.store_async()
    writer.detach_stream()
    stream.seek(0)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    engine = OcrEngine.try_create_from_user_profile_languages()
    result = await engine.recognize_async(bitmap)
    return "\n".join(line.text for line in result.lines)


def _ocr(image):
    from PIL import ImageOps

    image = ImageOps.exif_transpose(image)
    image.thumbnail((3500, 3500))
    if os.name == "nt":
        stream = io.BytesIO()
        image.convert("RGB").save(stream, "PNG")
        return asyncio.run(_win_ocr(stream.getvalue()))
    import pytesseract
    return pytesseract.image_to_string(image, timeout=60)


def _pdf(data):
    from pypdf import PdfReader

    # Suppress the large character map pypdf logs for unsupported Symbol fonts.
    cmap_log = logging.getLogger("pypdf._cmap")
    level = cmap_log.level
    cmap_log.setLevel(logging.CRITICAL)
    try:
        return _pdf_pages(PdfReader(io.BytesIO(data)), data)
    finally:
        cmap_log.setLevel(level)


def _pdf_pages(pdf, data):
    texts, flags = [], []
    scanned = False
    for i, page in enumerate(pdf.pages):
        try:
            body = page.extract_text() or ""
        except Exception:
            body = ""
        if len(re.sub(r"\s+", "", body)) < 80 or body.count("\ufffd") > 20:
            scanned = True
            try:
                import pypdfium2 as pdfium
                with pdfium.PdfDocument(data) as doc:
                    p = doc[i]
                    image = p.render(scale=min(2.5, 3000 / max(p.get_size()))).to_pil()
                    body = _ocr(image) or body
            except Exception:
                flags.append("Check scanned pages")
        texts.append(body)
    return "\n".join(texts), "PDF + OCR" if scanned else "PDF text", len(pdf.pages), sorted(set(flags))


def _read_document(rel, data):
    ext = rel.suffix.lower()
    if data.startswith(b"%PDF-") or ext == ".pdf":
        return _pdf(data)
    if ext in ("", ".jpg", ".jpeg", ".png", ".heic", ".webp", ".tif", ".tiff"):
        from PIL import Image
        if ext == ".heic" or data[4:8] == b"ftyp":
            from pillow_heif import register_heif_opener
            register_heif_opener()
        with Image.open(io.BytesIO(data)) as image:
            return _ocr(image), "Image OCR", 1, []
    if ext == ".eml":
        message = BytesParser(policy=policy.default).parsebytes(data)
        body = message.get_body(preferencelist=("plain", "html"))
        text = body.get_content() if body else ""
        if body and body.get_content_type() == "text/html":
            from bs4 import BeautifulSoup
            text = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
        parts = [str(message["Subject"] or ""), text]
        flags = []
        for attachment in message.iter_attachments():
            if attachment.get_content_type() == "application/pdf":
                extracted, _, _, warnings = _pdf(attachment.get_payload(decode=True))
                parts.append(extracted)
                flags.extend(warnings)
            elif attachment.get_content_disposition() == "attachment":
                flags.append("Check email attachment")
        return "\n".join(parts), "Email", None, sorted(set(flags))
    if ext in {".html", ".htm"}:
        from bs4 import BeautifulSoup
        return BeautifulSoup(data, "html.parser").get_text(" ", strip=True), "Saved page", None, []
    if ext == ".docx":
        from docx import Document
        doc = Document(io.BytesIO(data))
        lines = [p.text for p in doc.paragraphs]
        lines.extend(" ".join(c.text for c in row.cells) for t in doc.tables for row in t.rows)
        return "\n".join(lines), "Word text", None, []
    if ext in {".xlsx", ".xlsm"}:
        import openpyxl
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            lines = list(book.sheetnames)
            for sheet in book:
                lines.extend(" ".join(str(c) for c in row if c is not None)
                             for row in sheet.iter_rows(values_only=True))
            return "\n".join(lines), "Workbook", None, []
        finally:
            book.close()
    if ext in {".json", ".txt", ".csv", ".md"}:
        return data.decode("utf-8-sig"), ext[1:].upper(), None, []
    return "", "Metadata", None, ["Check file type"]


# Only labels selected from this allowlist reach the site. Never send OCR snippets,
# email bodies, descriptions, credentials, account numbers, or embedded links.
_CATEGORIES = {
    "CAPITAL": "Capital", "PAYOUTS": "Payouts", "EXPENSES": "Expenses",
    "CASHAPP": "Statements", "CHASE": "Statements", "VENMO": "Statements",
    "EXTRA NOTES": "Research", "WON PICS": "Auction results",
    "PURCHASE INVOICES": "Acquisitions", "PURCHASE SUMMARIES": "Summaries",
    "LLC STUFF": "Company records", "INFRASTRUCTURE": "Equipment",
    "_BOOKKEEPING": "Supporting records", "MISC": "Reference",
}

_SERVICES = (
    ("LiveArt API", "LiveArt API subscription"),
    ("LiveArt Pro", "LiveArt Pro subscription"),
    ("ChatGPT Business", "ChatGPT Business subscription"),
    ("ChatGPT Pro", "ChatGPT Pro subscription"),
    ("OpenAI", "OpenAI subscription"),
    ("Google Workspace", "Google Workspace subscription"),
    ("Artprice", "Artprice subscription"),
    ("Render", "Render hosting"),
    ("Square Plus", "Square Plus subscription"),
    ("Suno Premier", "Suno Premier subscription"),
    ("Suno Pro", "Suno Pro subscription"),
    ("Adobe", "Adobe subscription"),
)
_DATE_FORMATS = ("%B %d, %Y", "%b %d, %Y", "%d %b %Y", "%d-%b-%Y", "%m/%d/%Y", "%Y-%m-%d")
_CURRENCY = {"$": "USD", "US$": "USD", "£": "GBP", "€": "EUR", "USD": "USD", "GBP": "GBP", "EUR": "EUR", "CAD": "CAD"}
_NATIVE = {".gsheet", ".gdoc", ".gslides"}


def _date(raw):
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(raw.strip(), fmt).date().isoformat()
        except ValueError:
            continue
    return None


def _billed_amount(text):
    """Only accept a single explicit, positive, currency-qualified document total."""
    values = set()
    for token, amount, suffix in re.findall(
        r"(?im)^\s*(?:invoice total|grand total|total charged|amount paid|amount due|total)"
        r"[:\s]*\(?([€£$]|US\$|USD|EUR|GBP|CAD)\)?\s*"
        r"(\d{1,3}(?:,\d{3})*\.\d{2}|\d+\.\d{2})(?:[ \t]*(USD|EUR|GBP|CAD))?[ \t]*$",
        text,
    ):
        currency = _CURRENCY[token.upper()]
        if suffix and suffix.upper() != currency:
            return None, None
        values.add((float(amount.replace(",", "")), currency))
    if len(values) != 1 or re.search(r"\b(?:AUD|NZD|HKD|CAD|MXN|SGD|CHF|JPY|CNY)\b", text, re.I):
        return None, None
    amount, currency = values.pop()
    return (amount, currency) if amount else (None, None)


def _service_details(text, service):
    text = text.replace("\u00a0", " ").replace("\r", "")
    amount, currency = _billed_amount(text)
    date = None
    if service == "Google Workspace subscription":
        # Google's invoice summary prints labels in the first column, then values.
        dates = re.findall(r"\b[A-Z][a-z]{2} \d{1,2}, 20\d\d\b", text)
        date = _date(dates[0]) if dates and "Invoice date" in text else None
        amounts = {float(s.replace(",", "")) for s in re.findall(r"(?m)^\s*\$([\d,]+\.\d\d)\s*$", text)}
        if "Total in USD" in text and len(amounts - {0}) == 1:
            amount, currency = max(amounts), "USD"
    elif service == "Artprice subscription":
        receipt = re.search(r"paid\s+\$([\d.]+)\s+on\s+(\d{1,2} [A-Za-z]{3} 20\d\d)", text, re.I)
        invoice = re.search(r"\(\$US([\d.]+)\)\s*Payment date:\s*(\d{1,2} [A-Za-z]{3} 20\d\d)", text, re.I)
        if receipt or invoice:
            match = receipt or invoice
            date, amount, currency = _date(match[2]), float(match[1]), "USD"
    elif service == "Adobe subscription":
        match = re.search(r"(\d\d-\w{3}-20\d\d)\s*Invoice D", text)
        date = _date(match[1]) if match else None
    if not date:
        match = re.search(r"(?i)\b(?:date paid|date of issue|invoice date|charge date)\s*:?\s*"
                          r"([A-Za-z]+ \d{1,2}, 20\d\d|\d{2}/\d{2}/20\d\d|20\d\d-\d\d-\d\d)", text)
        date = _date(match[1]) if match else None
    return date, amount, currency


def _describe(rel, data):
    category = _CATEGORIES.get(rel.parts[0].upper(), "Other")
    flags = []
    date = amount = currency = pages = None
    restricted = rel.name.casefold() in {
        "art accounts.docx", "selected_project_files_export.docx", "directory_structure.docx"
    } or bool(re.search(r"(?i)\b(?:passwords?|credentials?|secret keys?)\b", rel.stem))
    if rel.suffix.lower() in _NATIVE:
        text, method = "", "Google Drive"
    elif restricted:
        text, method = "", "Metadata"
    else:
        text, method, pages, flags = _read_document(rel, data)
        if not text.strip() and not flags:
            flags.append("No readable text")
        restricted = bool(re.search(
            r"(?i)\b(?:card identification number|card verification|authorization for credit card|"
            r"security code|cvv2?|employer identification number)\b|\bpassword\s*[:=]\s*\S+", text
        ))
    restricted = restricted or category == "Company records"
    normalized = " ".join(text.casefold().split())
    service = next((label for term, label in _SERVICES if term.casefold() in normalized), "")
    if restricted:
        kind, purpose = "Restricted", "Sensitive record. Direct link withheld."
    elif rel.suffix.lower() in _NATIVE:
        kind, purpose = "Google file", "Native file. Check the source in Drive."
        flags.append("Check native document")
    elif category == "Statements":
        kind = "Statement"
        provider = {"CASHAPP": "Cash App", "VENMO": "Venmo", "CHASE": "Chase"}[rel.parts[0].upper()]
        purpose = f"{provider} account activity"
        if provider == "Venmo" and rel.suffix.lower() == ".csv":
            rows = list(csv.DictReader(io.StringIO(text)))
            entries = [r for r in rows if r.get("Type")]
            if entries and all(r.get("Date") and r.get("Amount (total)") for r in entries):
                purpose += f" · {len(entries)} movements"
            else:
                flags.append("Check statement columns")
        elif "statement" not in text.lower() and "beginning balance" not in text.lower():
            flags.append("Check statement format")
    elif category == "Expenses" and service and method in {"PDF text", "Email"}:
        kind = "Receipt" if re.search(r"(?i)\b(?:date paid|receipt|paid order|order #\d+ paid)\b", text) else "Invoice"
        purpose = service
        date, amount, currency = _service_details(text, service)
        if not date or not amount:
            flags.append("Check document date or amount")
    elif category in {"Capital", "Payouts"}:
        kind, purpose = "Transfer", "Transfer evidence. Verify settlement and direction."
        flags.append("Check transfer")
    elif category in {"Research", "Auction results"}:
        kind = "Lot record" if re.search(r"(?i)\b(?:lot|sold|auction|estimate)\b", text) else "Reference"
        purpose = "Auction reference" if kind == "Lot record" else "Supporting material"
        flags.append("Check relevance")
    elif rel.suffix.lower() in {".xlsx", ".xlsm", ".docx"}:
        kind, purpose = "Reference", "Supplementary records"
        flags.append("Check scope")
    else:
        if re.search(r"(?i)\b(?:receipt|payment successful|proof of payment|you paid)\b", text):
            kind = "Receipt"
        elif re.search(r"(?i)\b(?:invoice|facture|rechnung)\b", text):
            kind = "Invoice"
        else:
            kind = "Reference"
        purpose = "Confirm purpose and related entry"
        if kind in {"Invoice", "Receipt"} and method == "PDF text":
            amount, currency = _billed_amount(text)
        flags.append("Check purpose")
    return {
        "category": category, "kind": kind, "purpose": purpose,
        "date": date, "amount": amount, "currency": currency,
        "method": method, "pages": pages, "flags": flags, "restricted": restricted,
    }


def _read_json(path, default):
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8-sig"))
    return default


def _write_cache(path, obj):
    with tempfile.NamedTemporaryFile("w", encoding="utf8", dir=path.parent, delete=False) as file:
        try:
            json.dump(obj, file, ensure_ascii=False, allow_nan=False)
            file.close()
            os.replace(file.name, path)
        finally:
            Path(file.name).unlink(missing_ok=True)


def _registered_url(source):
    url = source.get("drive_url", "")
    pattern = (r"https://(?:drive\.google\.com/file|docs\.google\.com/(?:document|spreadsheets|presentation))"
               r"/d/([a-zA-Z0-9_-]+)/(?:view|edit)(?:\?[\w=&-]+)?")
    match = re.fullmatch(pattern, url or "")
    return url if match and match[1] == source.get("drive_id") else None


def _annotate(record, note):
    # Annotations are local summaries tied to exact content, not fuzzy filename matches.
    # Only the fields below may override scanner results. Restriction can only increase.
    failed = record["kind"] == "Unverified"
    for key in ("purpose", "kind", "category", "date", "amount", "currency", "flags"):
        if failed and key in {"kind", "flags"}:
            continue
        if key in note:
            record[key] = note[key]
    if note.get("restricted") or record["restricted"]:
        record.update(restricted=True, url=None, date=None, amount=None, currency=None)
    if record["date"] and _date(record["date"]) != record["date"]:
        raise ValueError(f"Invalid review date for {record['path']}")
    amount = record["amount"]
    if amount is not None and (not math.isfinite(amount) or record["currency"] not in _CURRENCY.values()):
        raise ValueError(f"Invalid reviewed amount for {record['path']}")
    if not isinstance(record["flags"], list) or not all(isinstance(x, str) for x in record["flags"]):
        raise ValueError(f"Invalid review flags for {record['path']}")


def build_evidence(root, cache_dir):
    """Read originals and emit JSON-safe metadata without uploading or changing files.

    cache_dir must be private and outside the books. reviewed.json is an optional
    mapping from sha256 to reviewed field overrides. Use cache.json for keys.
    Google Drive pointers are not downloadable bytes on Windows and use a
    path/mtime/size marker instead. Check their contents via the Drive connector.
    """
    root, cache_dir = Path(root).resolve(strict=True), Path(cache_dir).resolve()
    if not root.is_dir() or cache_dir.is_relative_to(root):
        raise ValueError("Use a books folder and a separate private cache directory")
    files, excluded = _paths(root)
    if not files:
        raise ValueError("No supporting documents visible. Check Drive sync before refreshing.")
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_path = cache_dir / "cache.json"
    old = _read_json(cache_path, {})
    notes = _read_json(cache_dir / "reviewed.json", {})
    version = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    cached = old.get("files", {}) if old.get("version") == version else {}
    sources = _read_json(root / "_BOOKKEEPING" / "source-register.json", [])
    registered = {(row.get("relative", "").replace("\\", "/"), row.get("sha256")): row
                  for row in sources if row.get("sha256")}
    seen, next_cache, records = {}, {}, []
    for rel in files:
        path, name = root / rel, rel.as_posix()
        stat = path.stat()
        native = rel.suffix.lower() in _NATIVE
        if native:
            data = b""
            key = f"native:{name}:{stat.st_size}:{stat.st_mtime_ns}"
        else:
            data = path.read_bytes()
            if len(data) != stat.st_size or path.stat().st_mtime_ns != stat.st_mtime_ns:
                raise RuntimeError(f"File changed during scan: {name}")
            key = hashlib.sha256(data).hexdigest()
        if cached.get(name, {}).get("key") == key:
            details = cached[name]["details"]
        else:
            try:
                details = _describe(rel, data)
            except ImportError:
                # Do not silently replace a full index with metadata if local tooling is missing.
                raise
            except Exception as exc:
                # Parser errors are reviewable, transient read failures must stop the refresh.
                details = {
                    "category": _CATEGORIES.get(rel.parts[0].upper(), "Other"), "kind": "Unverified",
                    "purpose": "Check source document", "date": None, "amount": None, "currency": None,
                    "method": "Metadata", "pages": None, "restricted": True,
                    "flags": [f"Extraction failed ({type(exc).__name__})"],
                }
        if details["kind"] != "Unverified" and "Check scanned pages" not in details["flags"]:
            next_cache[name] = {"key": key, "details": details}
        source = registered.get((name, key))
        record = dict(details, path=name, registered=bool(source), reviewed=key in notes,
                      duplicate_of=seen.get(key), url=_registered_url(source or {}))
        _annotate(record, notes.get(key, {}))
        seen.setdefault(key, name)
        records.append(record)
    _write_cache(cache_path, {"version": version, "files": next_cache})
    # A sensitive file copied elsewhere may lack the original path's warning.
    protected = {r["duplicate_of"] or r["path"] for r in records if r["restricted"]}
    for record in records:
        if (record["duplicate_of"] or record["path"]) in protected:
            _annotate(record, {"restricted": True})
    duplicates = len(records) - len(seen)
    return {
        "total": len(records), "unique": len(seen), "duplicates": duplicates,
        "review_count": sum(bool(r["flags"]) for r in records),
        "categories": dict(Counter(r["category"] for r in records)),
        "excluded": excluded, "register_count": len(sources),
        "register_matches": sum(r["registered"] for r in records),
        "restricted_count": sum(r["restricted"] for r in records),
        "files": records,
    }
