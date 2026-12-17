"""Private, write-only import from the designated books computer."""
import json
import math
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from django.core.files import locks

from .capital_dashboard import _private_data_root

# This is only the public verification key. The signer stays off the web server.
PUBLIC_KEY = "447fb6af8893a0db5103af003b815fe48f1d6172dc6bd18474c0961956acbbd6"
DOMAIN = b"secondstate.art/capital-dashboard/v1\0"
LIMIT = 2400000


def location():
    return _private_data_root() / "capital" / "books.json"


def read():
    return json.loads(location().read_bytes())


def _records(section, name, *, required=False):
    rows = section[name]
    if (not isinstance(rows, list) or (required and not rows)
            or any(not isinstance(r, dict) or not r for r in rows)):
        raise ValueError(f"Invalid {name} records")
    if any(r.get("date") is not None and not isinstance(r["date"], str) for r in rows):
        raise ValueError(f"Invalid {name} date")
    return rows


def _strings(values):
    if not isinstance(values, list) or any(not isinstance(s, str) for s in values):
        raise ValueError("Expected a list of messages")


def _numbers(row, fields):
    for name in fields.split():
        value = row[name]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("Invalid dashboard amount or count")


def _drive_url(url):
    if not isinstance(url, str):
        raise ValueError("Missing Drive URL")
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.netloc not in {"drive.google.com", "docs.google.com"}
            or not re.search(r"/(?:d|folders)/[a-zA-Z0-9_-]+(?:/|$)", parts.path)):
        raise ValueError("Expected a Google Drive file or folder")


def _validate_internal(book):
    _numbers(book["totals"], "net profit hammer commission basis restoration capital contributions adjustments payouts")
    _strings(book["warnings"])
    partners = _records(book, "partners", required=True)
    names = {p["name"] for p in partners}
    if len(names) != len(partners) or not all(isinstance(n, str) and n for n in names):
        raise ValueError("Invalid partner names")
    for p in partners:
        _numbers(p, "capital capital_share profit contributions adjustments payouts")
    cycles = {}
    for cycle in _records(book, "cycles", required=True):
        name = cycle["name"]
        rows = _records(cycle, "partners", required=True)
        members = {p["name"] for p in rows}
        if (not isinstance(name, str) or not name or name in cycles
                or not members <= names or len(members) != len(rows)):
            raise ValueError("Invalid funding cycle")
        cycles[name] = members
    for sale in _records(book, "sales"):
        splits = sale["allocations"]
        if (not sale["date"] or not isinstance(splits, dict)
                or splits.keys() != cycles[sale["cycle"]]
                or any(type(n) not in (int, float) for n in splits.values())):
            raise ValueError("Invalid sale date or allocation")
        _numbers(sale, "net profit")
    for inventory in _records(book, "inventories", required=True):
        if not isinstance(inventory["sheet"], str) or len(_records(inventory, "items")) != inventory["count"]:
            raise ValueError("Invalid inventory snapshot")
    for payout in _records(book, "payouts"):
        _records(payout, "payments")
    for field in ("contributions", "subscriptions"):
        _records(book, field)


def _validate_ledger(book):
    _numbers(book["totals"], "sales cogs gross_profit expenses other_income net_income cash receivables "
             "inventory assets liabilities clearing equity debits credits journal_lines journal_entries "
             "trial_difference balance_difference unbalanced_entries saved_mismatches receipts receipt_gaps "
             "sales_count inventory_count posted pending superseded posted_after_cash posted_after_cash_net "
             "unreconciled_months")
    _strings(book["warnings"])
    _strings(book["unbalanced"])
    for month in _records(book, "monthly", required=True):
        _numbers(month, "sales cogs expenses other_income net_income")
    for account in _records(book, "accounts", required=True):
        _numbers(account, "debit credit balance")
    journal = _records(book, "journal", required=True)
    for line in journal:
        _numbers(line, "debit credit")
    receipts = _records(book, "receipts")
    if len(journal) != book["totals"]["journal_lines"] or len(receipts) != book["totals"]["receipts"]:
        raise ValueError("Truncated ledger")
    for receipt in receipts:
        if receipt.get("link") is not None:
            _drive_url(receipt["link"])
    sales = _records(book, "sales")
    if len(sales) != book["totals"]["sales_count"]:
        raise ValueError("Truncated sales register")
    for sale in sales:
        _numbers(sale, "net profit")
    for field in ("inventory", "spending", "activity", "platforms", "reconciliation"):
        _records(book, field)


def validate(data):
    """Validate what both dashboard views consume before replacing any saved data."""
    if (not isinstance(data, dict) or type(data.get("schema")) is not int or data["schema"] != 1
            or type(data.get("generated")) is not int or not 0 < data["generated"] < 2**53):
        raise ValueError("Unsupported snapshot")
    # Python accepts NaN and infinities in JSON. A single such value, even in
    # an optional detail, makes JSON.parse fail for both dashboards.
    json.dumps(data, allow_nan=False)
    _validate_internal(data["internal"])
    _validate_ledger(data["ledger"])
    for key in ("internal", "ledger", "transactions", "folder"):
        source = data["sources"][key]
        if not isinstance(source["name"], str) or not source["name"]:
            raise ValueError("Missing workbook name")
        _drive_url(source["url"])
    _numbers(data["coverage"], "rows posted pending matched aliases missing conflicts absent")
    if not isinstance(data["coverage"]["checked"], str):
        raise ValueError("Missing activity check date")
    for note in _records(data, "confirmations"):
        if note.get("url") is not None:
            _drive_url(note["url"])
    evidence = data["evidence"]
    files = _records(evidence, "files", required=True)
    _numbers(evidence, "total unique duplicates restricted_count review_count")
    if not isinstance(evidence["categories"], dict) or evidence["total"] != len(files):
        raise ValueError("Invalid evidence index")
    for item in files:
        _strings(item["flags"])
        if not isinstance(item["path"], str) or not item["path"] or type(item["restricted"]) is not bool:
            raise ValueError("Invalid evidence record")
        if item.get("amount") is not None:
            _numbers(item, "amount")
        if item.get("url") is not None:
            if item["restricted"]:
                raise ValueError("Restricted evidence must not have a direct link")
            _drive_url(item["url"])


def _commit(path, body):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as writer:
        try:
            writer.write(body)
            writer.flush()
            os.fsync(writer.fileno())
        except BaseException:
            writer.close()
            Path(writer.name).unlink(missing_ok=True)
            raise
    try:
        os.replace(writer.name, path)
    finally:
        Path(writer.name).unlink(missing_ok=True)


def accept(body, signature):
    if len(body) > LIMIT:
        raise OverflowError
    key = os.environ.get("CAPITAL_PUBLIC_KEY", PUBLIC_KEY)
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(
            bytes.fromhex(signature), DOMAIN + body
        )
    except (ValueError, InvalidSignature) as exc:
        raise PermissionError from exc
    data = json.loads(body)
    validate(data)
    if abs(time.time() - data["generated"]) > 300:
        raise PermissionError
    path = location()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with path.with_suffix(".lock").open("a+b") as lock:
        if not locks.lock(lock, locks.LOCK_EX):
            raise FileExistsError
        try:
            if path.exists():
                previous = path.read_bytes()
                if body == previous:
                    return
                if data["generated"] <= json.loads(previous)["generated"]:
                    raise FileExistsError
                _commit(path.with_suffix(".previous"), previous)
            _commit(path, body)
            if path.read_bytes() != body:
                raise OSError("Snapshot verification failed")
        finally:
            locks.unlock(lock)
