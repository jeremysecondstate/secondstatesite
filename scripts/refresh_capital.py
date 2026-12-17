"""Build a private staff snapshot locally. Only --publish contacts the site."""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import requests
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE))
from secondstateapp.capital_internal import build_internal
from secondstateapp.capital_ledger import build_ledger
from secondstateapp import capital_snapshot as snap
from scripts.capital_evidence import build_evidence
from scripts.capital_activity import audit_coverage

ENDPOINT = "https://secondstate.art/capital-dashboard/sync/"
ROOT = Path("H:/Shared drives/SECONDSTATE/THE BOOKS")
DEFAULT = BASE / "private_data"
DRIVE_HOSTS = {"drive.google.com", "docs.google.com"}


def read_json(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def source_id(url):
    parts = urlsplit(url or "")
    if parts.scheme != "https" or parts.netloc not in DRIVE_HOSTS:
        return None
    match = re.search(r"/(?:d|folders)/([A-Za-z0-9_-]+)(?:/|$)", parts.path)
    return match[1] if match else None


def source_time(path):
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()


def link_records(source, evidence, ledger):
    """Only index known Drive objects. Never link to protected originals indirectly."""
    urls = source["links"]
    protected = set()
    allowed = {source_id(url) for url in source["sources"].values()}
    for doc in evidence["files"]:
        p = Path(doc["path"])
        if p.is_absolute() or ".." in p.parts:
            raise ValueError("Relative evidence path expected")
        url = urls.get(p.as_posix())
        if not url and p.suffix.lower() in {".gsheet", ".gdoc", ".pdf"}:
            url = urls.get(p.with_suffix("").as_posix())
        if doc.get("restricted"):
            protected.add(source_id(url))
            doc["url"] = None
        else:
            doc["url"] = url.split("?")[0] if source_id(url) else None
            allowed.add(source_id(url))
        for key in ("path", "duplicate_of"):
            if doc.get(key):
                doc[key] = re.sub(r"\d{15,}", "[reference]", doc[key])
    for record in ledger["receipts"]:
        key = source_id(record.get("link"))
        if not key or key in protected or key not in allowed:
            record["link"] = None
        else:
            record["link"] = record["link"].split("?")[0]
    for doc in evidence["files"]:
        if source_id(doc["url"]) in protected:
            doc["url"] = None


def crosswalk(root, internal, ledger):
    path = root / "_BOOKKEEPING" / "artwork-crosswalk.csv"
    if not path.exists():
        return
    with path.open(encoding="utf-8-sig", newline="") as handle:
        by_id = {}
        for pair in csv.DictReader(handle):
            by_id.setdefault(pair["supreme_id"], set()).add(pair["ledger_id"])
    booked = {r["id"] for r in ledger["inventory"]}
    for inventory in internal["inventories"]:
        for item in inventory["items"]:
            choices = by_id.get(item["id"], {item["id"]}) & booked
            if len(choices) == 1:
                item["ledger_id"] = next(iter(choices))


def build(root, private):
    state = private / "capital_sync"
    sources = read_json(state / "drive.json")
    transactions = read_json(state / "transactions.json")
    filenames = {"internal": "SUPREME.xlsm", "ledger": "Second State Books — General Ledger.xlsm",
                 "transactions": "SS TRANSACTIONS", "folder": "THE BOOKS"}
    files = {k: root / filenames[k] for k in ("internal", "ledger")}
    def fingerprint():
        return [hashlib.sha256(path.read_bytes()).digest() for path in files.values()]
    cached = fingerprint()
    internal = build_internal(files["internal"])
    ledger = build_ledger(files["ledger"])
    audit = audit_coverage(files["ledger"], transactions)
    evidence = build_evidence(root, private / "capital_evidence")
    if cached != fingerprint():
        raise ValueError("A source workbook changed during the read. Retry from the new version.")
    link_records(sources, evidence, ledger)
    crosswalk(root, internal, ledger)
    # Statements, movements and payment screenshots are separate views of the same events.
    evidence.pop("payment_activity", None)
    meta = {}
    for k, name in filenames.items():
        url = sources["sources"].get(name)
        if not source_id(url):
            raise ValueError("Missing Drive reference for " + name)
        meta[k] = dict(name=name, url=url.split("?")[0], modified=source_time(files[k]) if k in files else None)
    decisions = state / "decisions.json"
    confirmed = read_json(decisions) if decisions.exists() else []
    for item in confirmed:
        if item.get("url") and not any(source_id(item["url"]) == source_id(d["url"])
                                       and d["url"] for d in evidence["files"]):
            item.pop("url")
        if item.get("sale"):
            old = item["sale"] + " has an unverified settlement."
            internal["warnings"] = [w for w in internal["warnings"] if not w.startswith(old)]
    data = dict(schema=1, generated=int(time.time()), sources=meta, internal=internal,
                ledger=ledger, evidence=evidence, coverage=audit,
                confirmations=confirmed)
    snap.validate(data)
    return data


def publish(state, body):
    signer = Ed25519PrivateKey.from_private_bytes((state / "publisher.key").read_bytes())
    if signer.public_key().public_bytes_raw().hex() != os.environ.get("CAPITAL_PUBLIC_KEY", snap.PUBLIC_KEY):
        raise ValueError("Unrecognized publisher key")
    signature = signer.sign(snap.DOMAIN + body).hex()
    response = requests.post(ENDPOINT, data=body, allow_redirects=False, timeout=(10, 60),
                             headers={"Content-Type": "application/json", "X-Capital-Signature": signature})
    if response.status_code != 200 or response.json().get("sha256") != hashlib.sha256(body).hexdigest():
        raise RuntimeError(f"Publication not verified. HTTP {response.status_code}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--books", type=Path, default=ROOT)
    ap.add_argument("--private", type=Path, default=DEFAULT)
    ap.add_argument("--publish", action="store_true")
    args = ap.parse_args()
    result = build(args.books, args.private)
    body = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if len(body) > snap.LIMIT:
        raise ValueError("Dashboard exceeds the signed payload limit")
    path = args.private / "capital" / "books.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    snap._commit(path, body)
    t, audit = result["ledger"]["totals"], result["coverage"]
    docs = result["evidence"]["files"]
    print(json.dumps(dict(generated=result["generated"], bytes=len(body),
                          sales=len(result["internal"]["sales"]), journal_entries=t["journal_entries"],
                          trial_difference=t["trial_difference"], activity=audit,
                          documents=len(docs), linked=sum(bool(d["url"]) for d in docs),
                          restricted=sum(bool(d.get("restricted")) for d in docs))))
    if args.publish:
        if any(t[k] for k in ("unbalanced_entries", "trial_difference", "balance_difference", "saved_mismatches")):
            raise ValueError("Financial controls failed. Retaining the last published snapshot.")
        if audit["conflicts"] or audit["missing"] or audit["absent"]:
            raise ValueError("Resolve the raw activity differences before publishing.")
        publish(args.private / "capital_sync", body)
        print("Verified the saved snapshot digest on secondstate.art.")


if __name__ == "__main__":
    main()
