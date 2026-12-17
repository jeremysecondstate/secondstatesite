"""Audit native A:H observations against Chase Activity Raw, optionally stage a copy.

This command never publishes, posts journal entries or edits its inputs. Input
JSON contains checked (ISO timestamp), rows (unformatted values, no header) and
optional links mapping a posted ID to its provider-confirmed pending ID.
"""
import argparse
from collections import defaultdict
from copy import copy
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import posixpath
import re
from zipfile import ZipFile

from lxml import etree as xml
from openpyxl.utils import column_index_from_string


_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_EPOCH = date(1899, 12, 30)
_BOOK = "xl/workbook.xml"
_SHEET = "Chase Activity Raw"
_STAGING = Path(__file__).resolve().parents[1] / "private_data"
_ALIAS = re.compile(r"\b(?:Current source ID|(?:Posted|Pending) source alias) ([\w-]+)\b")
_SOURCE = re.compile(r"(https://docs\.google\.com/spreadsheets/d/[\w-]+/edit#gid=\d+&range=)A\d+:H\d+")


def _day(value):
    if value in (None, ""):
        return None
    if type(value) in (int, float) and 1 <= value <= 100000 and int(value) == value:
        return _EPOCH + timedelta(days=value)
    return date.fromisoformat(str(value))


def _amount(value):
    if type(value) not in (int, float):
        raise ValueError("Expected a numeric source amount.")
    result = Decimal(str(value))
    if not result.is_finite() or result != result.quantize(Decimal(".01")):
        raise ValueError("Source amount must be in whole cents.")
    return result


@dataclass(frozen=True)
class _Source:
    number: int
    day: date | None
    merchant: str
    amount: Decimal
    currency: str
    account: str
    tid: str
    status: str
    category: str


def _feed(data):
    stamp = datetime.fromisoformat(data["checked"].replace("Z", "+00:00"))
    if not stamp.tzinfo or not data["rows"]:
        raise ValueError("Provide a complete Sheet1 snapshot with a timezone-qualified capture time.")
    sources = {}
    for i, row in enumerate(data["rows"], 2):
        if not isinstance(row, list) or len(row) != 8:
            raise ValueError(f"Expected Sheet1 A:H at row {i}.")
        day, merchant, amount, currency, account, tid, status, category = row
        if (not all(isinstance(s, str) and s.strip() for s in (merchant, account, tid, category))
                or currency != "USD" or status not in ("Pending", "Posted")
                or not re.fullmatch(r"[\w-]+", tid) or tid in sources):
            raise ValueError(f"Invalid fields or duplicate ID at Sheet1 row {i}.")
        sources[tid] = _Source(i, _day(day), merchant, _amount(amount), currency, account,
                               tid, status.lower(), category)
    links = data.get("links", {})
    if not isinstance(links, dict) or len(set(links.values())) != len(links):
        raise ValueError("Expected one-to-one provider links.")
    return stamp.astimezone(timezone.utc), sources, links


def _parse(raw):
    return xml.fromstring(raw, parser=xml.XMLParser(resolve_entities=False, no_network=True))


def _target(archive, parent, node):
    folder, filename = posixpath.split(parent)
    rels = _parse(archive.read(f"{folder}/_rels/{filename}.rels"))
    matches = [r for r in rels if r.get("Id") == node.get(_RID) and r.get("TargetMode") != "External"]
    if len(matches) != 1:
        raise ValueError("Expected one internal workbook relationship.")
    return posixpath.normpath(posixpath.join(folder, matches[0].get("Target"))).lstrip("/")


def _cell_value(cell, strings):
    kind = cell.get("t")
    value = cell.findtext(_NS + "v")
    if kind == "s":
        return strings[int(value)]
    if kind == "inlineStr":
        return "".join(cell.itertext())
    if kind == "b":
        return value == "1"
    if kind in (None, "n") and value:
        return float(value)
    return value


def _column(cell):
    return cell.get("r").rstrip("0123456789")


class _Archive:
    """Only the active raw sheet, its table and its filter range are mutable."""
    def __init__(self, archive):
        self.workbook = _parse(archive.read(_BOOK))
        if self.workbook.find(f"{_NS}workbookPr[@date1904='1']") is not None:
            raise ValueError("The Chase ledger requires the standard date system.")
        sheet = self.workbook.find(f"{_NS}sheets/{_NS}sheet[@name='{_SHEET}']")
        if sheet is None:
            raise ValueError(f"Missing {_SHEET}.")
        self.sheet_path = _target(archive, _BOOK, sheet)
        self.sheet = _parse(archive.read(self.sheet_path))
        part, = self.sheet.findall(f"{_NS}tableParts/{_NS}tablePart")
        self.table_path = _target(archive, self.sheet_path, part)
        self.table = _parse(archive.read(self.table_path))
        ref = re.fullmatch(r"A8:AG(\d+)", self.table.get("ref", ""))
        if not ref or self.table.get("name") != "ChaseActivitySource":
            raise ValueError("Unexpected Chase table structure.")
        self.end = int(ref[1])
        strings = []
        if "xl/sharedStrings.xml" in archive.namelist():
            strings = ["".join(s.itertext()) for s in _parse(archive.read("xl/sharedStrings.xml"))]
        self.body = self.sheet.find(_NS + "sheetData")
        self.nodes = {int(r.get("r")): r for r in self.body}
        self.records = {}
        for number, node in self.nodes.items():
            cells = {_column(c): _cell_value(c, strings) for c in node.findall(_NS + "c")}
            if number == 8:
                if (cells.get("G"), cells.get("S"), cells.get("AE")) != (
                        "Transaction ID", "Amount Raw", "Duplicate Review"):
                    raise ValueError("Unexpected Chase columns.")
            elif 8 < number <= self.end:
                if not cells.get("A") or not cells.get("G") or cells.get("K") not in ("posted", "pending"):
                    raise ValueError(f"Check {_SHEET} row {number}.")
                self.records[number] = cells
            elif number > self.end and any(v is not None for v in cells.values()):
                raise ValueError("Unexpected data after the Chase table.")
        if 8 not in self.nodes or len(self.records) != self.end - 8 or self.end < 9:
            raise ValueError("Chase table contains gaps.")
        latest = self.records[self.end]
        self.account = latest["E"]
        self.last4 = str(latest["F"])
        if (not re.fullmatch(r"\d{4}", self.last4) or not self.account.endswith(self.last4)
                or any(str(int(r["F"])).zfill(4) != self.last4 for r in self.records.values())):
            raise ValueError("Chase account is inconsistent across the archive.")
        self.source_url = _SOURCE.fullmatch(latest["AA"])
        self.styles = {_column(c): c.get("s") for c in self.nodes[self.end].findall(_NS + "c")}

    def put(self, number, column, value):
        node = self.nodes[number]
        key = f"{column}{number}"
        cell = node.find(f"{_NS}c[@r='{key}']")
        if cell is None:
            cell = xml.Element(_NS + "c", r=key)
            index = column_index_from_string(column)
            before = sum(column_index_from_string(_column(c)) < index for c in node.findall(_NS + "c"))
            node.insert(before, cell)
            style = self.styles.get(column, self.styles.get("A"))
            if style:
                cell.set("s", style)
        if cell.find(_NS + "f") is not None:
            raise ValueError(f"Refusing to replace a formula in {key}.")
        cell[:] = []
        if isinstance(value, (date, Decimal, bool)):
            cell.set("t", "b" if isinstance(value, bool) else "n")
            if isinstance(value, date):
                value = (value - _EPOCH).days
            if isinstance(value, bool):
                value = int(value)
            xml.SubElement(cell, _NS + "v").text = str(value)
        else:
            cell.set("t", "inlineStr")
            xml.SubElement(xml.SubElement(cell, _NS + "is"), _NS + "t").text = value

    def append(self, number, values):
        if number not in self.nodes:
            self.nodes[number] = xml.SubElement(self.body, _NS + "row", r=str(number))
        node = self.nodes[number]
        if len(node):
            raise ValueError(f"Staging row {number} is not empty.")
        node.set("ht", self.nodes[self.end].get("ht", "60"))
        node.set("customHeight", "1")
        for key, value in values.items():
            self.put(number, key, value)

    def parts(self, end):
        old, new = f"A8:AG{self.end}", f"A8:AG{end}"
        old_view, new_view = f"$A$8:$AG${self.end}", f"$A$8:$AG${end}"
        self.table.set("ref", new)
        for root in (self.sheet, self.table):
            for node in root.iter(_NS + "autoFilter"):
                ref = node.get("ref")
                if ref not in (old, old_view):
                    raise ValueError("Unexpected Chase filter range.")
                node.set("ref", new if ref == old else new_view)
        dimension = self.sheet.find(_NS + "dimension")
        if dimension is not None and dimension.get("ref") == f"A1:AG{self.end}":
            dimension.set("ref", f"A1:AG{end}")
        parts = {self.sheet_path: self.sheet, self.table_path: self.table}
        for node in self.workbook.iter(_NS + "definedName"):
            if node.text == f"'{_SHEET}'!{old_view}":
                node.text = f"'{_SHEET}'!{new_view}"
                parts[_BOOK] = self.workbook
        return {k: xml.tostring(v, encoding="UTF-8", standalone=True) for k, v in parts.items()}


def _plan(archive, data):
    _, sources, links = _feed(data)
    # Resolve only ID declarations. Free-text evidence often mentions a different
    # transaction ID when describing a supersession or an accounting review.
    ids = defaultdict(set)
    for i, r in archive.records.items():
        ids[r["G"]].add(i)
        for alias in _ALIAS.findall(r.get("AE") or ""):
            ids[alias].add(i)
    if any(len(v) > 1 for v in ids.values()):
        raise ValueError("Conflicting transaction IDs or aliases in the Chase archive.")
    known = {k: next(iter(v)) for k, v in ids.items()}
    matched, aliases, conflicts = set(), 0, set()
    additions = []
    for tid, source in sources.items():
        if source.account != archive.account:
            conflicts.add(source.number)
            continue
        if tid not in known:
            if not source.day:
                conflicts.add(source.number)
                continue
            additions.append(source)
            continue
        number = known[tid]
        r = archive.records[number]
        alias = tid != r["G"]
        if (number in matched or source.amount != _amount(r["S"]) or source.currency != r["T"]
                or source.status != r["K"] or (source.day and source.day != _day(r["L"]))
                or (alias and source.merchant != r["Q"])):
            conflicts.add(source.number)
            continue
        matched.add(number)
        aliases += int(alias)

    supersede = {}
    for posted, pending in links.items():
        if (posted not in sources or sources[posted].status != "posted" or pending not in known
                or pending in sources):
            raise ValueError("Invalid posted-to-pending provider link.")
        number = known[pending]
        hold = archive.records[number]
        if hold["K"] != "pending" or _amount(hold["S"]) != sources[posted].amount:
            raise ValueError("Provider link needs a matching pending observation and signed amount.")
        if posted in known:
            if hold.get("AD") != archive.records[known[posted]]["A"]:
                raise ValueError("Existing posted observation needs a link review.")
        elif hold.get("AD") or number in supersede.values():
            raise ValueError("Pending observation is already linked.")
        else:
            supersede[posted] = number

    # Fail closed on a truncated sheet or a disappeared hold without a
    # provider link. Never coalesce by date, amount or merchant alone.
    absent = {i for i, r in archive.records.items()
              if i not in matched and i not in supersede.values()
              and (r["K"] == "posted" or not r.get("AD"))}
    signatures = {(r["K"], _day(r["L"]), _amount(r["S"]), r["Q"].casefold())
                  for r in archive.records.values()}
    for source in additions:
        signature = source.status, source.day, source.amount, source.merchant.casefold()
        if signature in signatures:
            conflicts.add(source.number)
        signatures.add(signature)
        if source.status == "posted" and source.tid not in supersede:
            if any(r["K"] == "pending" and not r.get("AD") and _amount(r["S"]) == source.amount
                   and r["Q"].casefold() == source.merchant.casefold() for r in archive.records.values()):
                conflicts.add(source.number)
    posted = sum(s.status == "posted" for s in sources.values())
    summary = dict(rows=len(sources), posted=posted, pending=len(sources) - posted, matched=len(matched),
                   aliases=aliases, missing=len(additions), conflicts=len(conflicts),
                   absent=len(absent), checked=data["checked"])
    return summary, additions, supersede


def audit_coverage(ledger_path, transactions_dict):
    """Count represented source rows (matched includes aliases), gaps and conflicts."""
    with ZipFile(ledger_path) as archive:
        return _plan(_Archive(archive), transactions_dict)[0]


def _changes(archive, data, digest, summary, additions, supersede):
    stamp, _, _ = _feed(data)
    if not archive.source_url:
        raise ValueError("Missing the existing SS TRANSACTIONS sheet reference.")
    rules = {r["Q"].casefold(): r["AG"] for r in archive.records.values()
             if r.get("AF") and "exclusion-v" in (r.get("AG") or "")}
    for i, s in enumerate(additions, archive.end + 1):
        key = f"chase-activity-sheet:{archive.last4}:{s.tid}"
        values = dict(
            A=key, B="chase-activity-sheet", E=s.account, F=archive.last4, G=s.tid,
            J=s.status.title(), K=s.status, L=s.day, O=s.day,
            P=f"SS TRANSACTIONS source date, row {s.number}.", Q=s.merchant, S=s.amount, T=s.currency,
            V="Positive raw=outflow; negative raw=inflow", W=s.category,
            Y=stamp.isoformat().replace("+00:00", "Z"), Z=f"chase-google-{stamp:%Y%m%d}",
            AA=f"{archive.source_url[1]}A{s.number}:H{s.number}", AB=digest,
            AC="Posted in source. Accounting review pending." if s.status == "posted" else "Pending authorization.",
            AF=False,
        )
        rule = rules.get(s.merchant.casefold())
        if s.tid in supersede:
            hold_row = supersede[s.tid]
            hold = archive.records[hold_row]
            archive.put(hold_row, "AC", "Superseded pending observation. Matched to posted transaction.")
            archive.put(hold_row, "AD", key)
            note = f"{stamp.date()} Finances links this authorization to posted raw row {i}."
            archive.put(hold_row, "AE", " | ".join(filter(None, (hold.get("AE"), note))))
            values.update(H=hold["G"], AD=hold["A"],
                          AE=f"Finances links this posted transaction to the authorization in raw row {hold_row}.")
            if hold.get("AF"):
                rule = hold.get("AG") or rule
        if rule:
            values.update(AF=True, AG=rule)
        archive.append(i, values)
    posted = sum(r["K"] == "posted" for r in archive.records.values())
    replaced = sum(r["K"] == "pending" and bool(r.get("AD")) for r in archive.records.values())
    posted += sum(s.status == "posted" for s in additions)
    replaced += len(supersede)
    end = archive.end + len(additions)
    archive.put(3, "A", f"The {stamp.date()} source lists {summary['posted']} posted and {summary['pending']} "
                f"pending transactions. The archive holds {posted} posted observations, "
                f"{replaced} superseded holds and {end - 8 - posted - replaced} unmatched holds.")
    archive.put(6, "A", f"Column AF flags exclusions. Column AB identifies each source snapshot. "
                f"The {stamp.date()} SHA-256 covers Sheet1!A2:H{summary['rows'] + 1} "
                "as compact UTF-8 JSON arrays of unformatted values, without the header.")
    return archive.parts(end)


def _staged_bytes(ledger, data, digest):
    """Construct a verified package in memory. Keep all unrelated XML and VBA bytes intact."""
    with ZipFile(BytesIO(ledger)) as source:
        archive = _Archive(source)
        summary, additions, supersede = _plan(archive, data)
        if summary["conflicts"] or summary["absent"]:
            raise ValueError(f"Review {summary['conflicts']} conflicting source rows and "
                             f"{summary['absent']} missing archive observations. No copy staged.")
        if not additions:
            return summary, None
        changes = _changes(archive, data, digest, summary, additions, supersede)
        buffer = BytesIO()
        with ZipFile(buffer, "w") as output:
            for info in source.infolist():
                payload = changes[info.filename] if info.filename in changes else source.read(info)
                output.writestr(copy(info), payload)
        with ZipFile(buffer) as output:
            for name in source.namelist():
                if name not in changes and output.read(name) != source.read(name):
                    raise ValueError("Unexpected change outside the Chase update.")
            verified = _plan(_Archive(output), data)[0]
            if verified["matched"] != summary["rows"] or verified["absent"] or verified["conflicts"]:
                raise ValueError("Staged ledger failed reconciliation.")
    return summary, buffer.getvalue()


def stage(ledger, transactions, output):
    """Stage exclusively under this checkout's private_data. Never overwrite a path."""
    ledger, transactions, output = map(lambda p: Path(p).resolve(), (ledger, transactions, output))
    if (not output.is_relative_to(_STAGING) or output.suffix.lower() != ".xlsm"
            or output in (ledger, transactions) or output.exists()):
        raise ValueError("Provide a new .xlsm filename within this checkout's private_data directory.")
    raw, snapshot = ledger.read_bytes(), transactions.read_bytes()
    data = json.loads(snapshot.decode("utf-8-sig"))
    compact = json.dumps(data["rows"], ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    digest = sha256(compact.encode()).hexdigest()
    summary, result = _staged_bytes(raw, data, digest)
    summary.update(ledger_sha256=sha256(raw).hexdigest(), transactions_sha256=sha256(snapshot).hexdigest(),
                   snapshot_sha256=digest, staged_sha256=None)
    if ledger.read_bytes() != raw or transactions.read_bytes() != snapshot:
        raise ValueError("Inputs changed while staging. Refresh both sources and retry.")
    if result is not None:
        with output.open("xb") as handle:
            handle.write(result)
        if output.read_bytes() != result:
            raise ValueError("Staged bytes failed verification.")
        summary["staged_sha256"] = sha256(result).hexdigest()
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("ledger", "transactions", "output"):
        parser.add_argument("--" + flag, required=True, type=Path)
    print(json.dumps(stage(**vars(parser.parse_args())), indent=2))
