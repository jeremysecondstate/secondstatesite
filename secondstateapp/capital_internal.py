"""Read and reconcile the sale-cycle edition of SUPREME, including hidden cycles.

Read saved values only. Excel's capital model carries fractional cents across
cycles, so keep them through reconciliation and round only the JSON amounts.
"""
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
import warnings as py_warnings

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter


_CENT = Decimal("0.01")
_RATE_TOLERANCE = Decimal("0.00000001")


class _Row(dict):
    def __init__(self, sheet, number, values):
        super().__init__((get_column_letter(i), value) for i, value in enumerate(values, 1)
                         if value is not None and value != "")
        self.source = f"{sheet} row {number}"
        self.number = number

    def text(self, key):
        value = self.get(key, "")
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value).strip()

    def amount(self, key, optional=False):
        value = self.get(key)
        if optional and value is None:
            return None
        if type(value) not in (float, int) or not Decimal(str(value)).is_finite():
            raise ValueError(f"{self.source} column {key} needs a numeric value. "
                             "Review inputs and recalculate the workbook.")
        return Decimal(str(value))

    def day(self, key):
        value = self.get(key)
        if isinstance(value, datetime):
            return value.date().isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, str):
            try:
                return date.fromisoformat(value.strip()).isoformat()
            except ValueError:
                pass
        return None


def _rows(book, sheet, width):
    if sheet not in book.sheetnames:
        raise ValueError(f"Missing SUPREME sheet {sheet}.")
    return [_Row(sheet, i, values) for i, values in enumerate(
        book[sheet].iter_rows(max_col=width, values_only=True), 1
    ) if any(v is not None and v != "" for v in values)]


def _find(rows, label, column="B"):
    for row in rows:
        if row.get(column) == label:
            return row
    raise ValueError(f"Missing SUPREME header {label}.")


def _check(value, expected, source, tolerance=_CENT / 2):
    if abs(value - expected) >= tolerance:
        raise ValueError(f"SUPREME values disagree at {source}. Check inputs and recalculate.")


def _unique(records, source, key="id"):
    identifiers = [r[key] for r in records]
    if not all(identifiers) or len(set(identifiers)) != len(identifiers):
        raise ValueError(f"Missing or duplicate {key} in {source}.")


def _total(records, key):
    return sum((r[key] or 0 for r in records), Decimal(0))


def _json(value):
    if isinstance(value, Decimal):
        return float(value.quantize(_CENT, rounding=ROUND_HALF_UP))
    if isinstance(value, list):
        return [_json(x) for x in value]
    if isinstance(value, dict):
        return {k: _json(v) for k, v in value.items()}
    return value


def _contributions(book):
    rows = _rows(book, "Capital Log", 9)
    header = _find(rows, "Entry ID")
    result = []
    for r in rows:
        if r.number <= header.number:
            continue
        if r.get("I") or not r.day("C"):
            raise ValueError(f"Review capital entry at {r.source}.")
        result.append(dict(id=r.text("B"), date=r.day("C"), name=r.text("D"),
                           amount=r.amount("E"), cycle=r.text("F"), notes=r.text("H"),
                           status="Assigned", row=r.number))
    _unique(result, "Capital Log")
    return result


def _payouts(book, warnings):
    rows = _rows(book, "Payouts", 9)
    register = _find(rows, "Recipient", "C")
    payouts, evidence = {}, defaultdict(list)
    in_evidence = False
    for r in rows:
        if r.number <= register.number:
            continue
        if r.get("B") == "Payout ID" and r.get("C") == "Installment":
            in_evidence = True
            continue
        if in_evidence:
            if r.get("C") is not None and r.get("B"):
                evidence[r.text("B")].append(dict(date=r.day("G"), amount=r.amount("E"),
                                                  status=r.text("F"), row=r.number))
        elif any(k in r for k in "CDEFGHI"):
            key = r.text("B")
            if not key or key in payouts or r.get("I") or r.amount("D") <= 0:
                raise ValueError(f"Review payout register at {r.source}.")
            payouts[key] = dict(id=key, date=r.day("H"), name=r.text("C"), amount=r.amount("D"),
                                cycle=r.text("E"), sender=r.text("F"), status=r.text("G"),
                                row=r.number)
    if evidence.keys() - payouts.keys():
        raise ValueError("Payout evidence has no matching payout register entry.")
    for key, payout in payouts.items():
        # Several transfers can fund a single payout. Only the register affects capital.
        payout["payments"] = evidence[key]
        if payout["status"] != "Completed" or _total(evidence[key], "amount") != payout["amount"]:
            warnings.append(f"Verify payment status and transfer amounts for payout {key}.")
    return list(payouts.values())


def _subscriptions(book, warnings):
    rows = _rows(book, "Subscription Log", 18)
    header = _find(rows, "Activity date")
    records = [dict(id=r.text("R"), date=r.day("B"), service=r.text("C"), plan=r.text("D"),
                    paid=r.amount("E", optional=True), invoiced=r.amount("F", optional=True),
                    status=r.text("G"), scope=r.text("N"), row=r.number)
               for r in rows if r.number > header.number]
    _unique(records, "Subscription Log")
    missing = sum(r["date"] is None for r in records)
    if missing:
        warnings.append(f"{missing} subscription records lack an activity date. "
                        "The monthly summary may omit them.")
    return records


def _inventory(book, sheet, cycle):
    rows = _rows(book, sheet, 38)
    header = _find(rows, "Artwork ID")
    if header.get("H") != "Purchase + premium USD" or header.get("K") != "Appraisal low USD":
        raise ValueError(f"Review inventory columns in {sheet}.")
    items = []
    for r in rows:
        if r.number <= header.number:
            continue
        if r.get("B") == "Additional source notes":
            break
        if not any(k in r for k in ("B", "C", "D", "H", "K", "L")):
            continue  # Unused table space still has formula results in the review columns.
        items.append(dict(
            id=r.text("B"), artist=r.text("C"), title=r.text("D"), edition=r.text("E"),
            date=r.day("F") or r.text("F") or None, vendor=r.text("G"), cost=r.amount("H"),
            shipping=r.amount("I", optional=True), restoration=r.amount("J", optional=True),
            low=r.amount("K", optional=True), high=r.amount("L", optional=True),
            status=r.text("M"), location=r.text("N"), year=r.text("Q"), medium=r.text("R"),
            review=r.text("AK"), shipping_difference=r.amount("AI", optional=True),
            restoration_difference=r.amount("AJ", optional=True), row=r.number,
        ))
    _unique(items, sheet)
    appraised = [x for x in items if x["low"] is not None and x["high"] is not None]
    summary = dict(cycle=cycle, sheet=sheet, items=items, count=len(items),
                   comparable=len(appraised), subset_cost=_total(appraised, "cost"),
                   low=_total(appraised, "low"), high=_total(appraised, "high"),
                   cost=_total(items, "cost"), shipping=_total(items, "shipping"),
                   restoration=_total(items, "restoration"))
    for label, keys in (("Records", ("count", "cost", "shipping", "restoration")),
                        ("Comparable", ("comparable", "subset_cost", "low", "high"))):
        control = _find(rows, label)
        for column, key in zip("CFIL", keys):
            _check(summary[key], control.amount(column), f"{sheet} {key}")
    midpoint = (summary["low"] + summary["high"]) / 2 if appraised else None
    summary["midpoint"] = midpoint
    summary["spread"] = midpoint - summary["subset_cost"] if appraised else None
    return summary


def _sales(book, sheet, cycle, warnings):
    rows = _rows(book, sheet, 23)
    header = _find(rows, "Sale ID")
    if header.get("M") != "Net proceeds USD" or header.get("R") != "Trading profit USD":
        raise ValueError(f"Review sales columns in {sheet}.")
    sales = []
    for r in rows:
        if r.number <= header.number:
            continue
        if r.get("U") not in {"Recorded", "Complete"} or not r.day("C"):
            raise ValueError(f"Incomplete sale at {r.source}. Review inputs and recalculate.")
        sale = dict(
            id=r.text("B"), cycle=cycle, date=r.day("C"), artist=r.text("D"), title=r.text("E"),
            venue=r.text("F"), currency=r.text("G"), hammer_original=r.amount("H"),
            hammer=r.amount("J"), commission=r.amount("L"), net=r.amount("M"),
            basis=r.amount("P"), restoration=r.amount("Q", optional=r.get("U") == "Recorded"),
            profit=r.amount("R"), status=r.text("U"), notes=r.text("W"), sheet=sheet, row=r.number,
        )
        _check(sale["hammer"], sale["hammer_original"] * r.amount("I"), r.source)
        _check(sale["commission"], sale["hammer"] * r.amount("K"), r.source)
        _check(sale["net"], sale["hammer"] - sale["commission"], r.source)
        # Historical blanks reduce profit by zero. Preserve the distinction in the detail.
        _check(sale["profit"], sale["net"] - sale["basis"] - (sale["restoration"] or 0), r.source)
        if "unverified" in sale["notes"].casefold():
            warnings.append(f"{sale['id']} has an unverified settlement. Review its sale notes.")
        sales.append(sale)
    _check(len(sales), _find(rows, "Sales entered").amount("C"), sheet)
    control = _find(rows, "Net proceeds")
    _check(_total(sales, "net"), control.amount("C"), sheet)
    _check(_total(sales, "profit"), control.amount("F"), sheet)
    return sales


def _cycle_tables(book):
    """Read all settings and participant blocks in order, independent of tab visibility."""
    settings, positions = [], defaultdict(list)
    section = None
    for r in _rows(book, "Contributions", 14):
        if r.get("B") == "Cycle":
            section = r.get("C")
            payout_column = r.get("F") == "Payouts"
            continue
        if "C" not in r or "B" not in r:
            section = None
        elif section == "Order":
            if r.get("N"):
                raise ValueError(f"Check sharing percentages at {r.source}.")
            settings.append(r)
        elif section == "Participant":
            positions[r.text("B")].append((r, payout_column))
    settings.sort(key=lambda r: r.amount("C"))
    names = {r.text("B") for r in settings}
    if (not settings or len(names) != len(settings) or names != set(positions)
            or len({r["C"] for r in settings}) != len(settings)):
        raise ValueError("Review SUPREME cycle names, order and participant blocks.")
    return settings, positions


def _cycle_sheet(remaining, cycle, kind):
    prefixes = {cycle.casefold(), cycle.casefold().removesuffix(" cycle")}
    candidates = {f"{prefix} {kind}" for prefix in prefixes} & remaining.keys()
    if len(candidates) > 1:
        raise ValueError(f"Multiple {kind} sheets for {cycle}.")
    return remaining.pop(candidates.pop()) if candidates else None


def _partners(setting, positions, previous, contributions, payouts):
    cycle = setting.text("B")
    capital, profit = setting.amount("D"), setting.amount("E")
    capital_pool, worker_pool = setting.amount("F"), setting.amount("G")
    if capital <= 0 or min(capital_pool, worker_pool) < 0:
        raise ValueError(f"Review sharing inputs at {setting.source}.")
    _check(capital_pool + worker_pool, 1, setting.source, _RATE_TOLERANCE)
    partners = []
    for r, has_payout in positions:
        name = r.text("C")
        additions = [x for x in contributions if x["cycle"] == cycle and x["name"] == name]
        draws = [x for x in payouts if x["cycle"] == cycle and x["name"] == name]
        opening, added, change = r.amount("D"), r.amount("E"), r.amount("F")
        amount = r.amount("G")
        share, worker, rate = r.amount("H"), r.amount("I"), r.amount("J")
        earned, closing = r.amount("K"), r.amount("L")
        if min(share, worker, rate) < 0:
            raise ValueError(f"Review negative shares at {r.source}.")
        _check(opening, previous.get(name, 0), r.source)
        _check(added, _total(additions, "amount"), r.source)
        _check(change if has_payout else 0, _total(draws, "amount"), r.source)
        _check(amount, opening + added + (-change if has_payout else change), r.source)
        _check(share * capital, amount, r.source)
        _check(rate, share * capital_pool + worker * worker_pool, r.source, _RATE_TOLERANCE)
        _check(earned, rate * profit, r.source)
        _check(closing, amount + earned, r.source)
        partners.append(dict(name=name, opening=opening, contributions=added,
                             adjustments=0 if has_payout else change,
                             payouts=change if has_payout else 0, capital=amount,
                             capital_share=share, worker_share=worker, profit_share=rate,
                             profit=earned, closing=closing, row=r.number))
    _unique(partners, cycle, "name")
    for key in ("capital_share", "worker_share", "profit_share"):
        _check(_total(partners, key), 1, cycle, _RATE_TOLERANCE)
    _check(_total(partners, "capital"), capital, cycle)
    _check(_total(partners, "profit"), profit, cycle)
    return partners


def _build(book):
    warnings = []
    settings, positions = _cycle_tables(book)
    contributions = _contributions(book)
    payouts = _payouts(book, warnings)
    sales, inventories, cycles = [], [], []
    previous = {}
    remaining = {s.casefold(): s for s in book.sheetnames
                 if s.casefold().endswith((" sales", " inventory"))}
    for setting in settings:
        name = setting.text("B")
        # A cycle such as "Next cycle" may have a sales sheet but no inventory yet.
        sales_sheet = _cycle_sheet(remaining, name, "sales")
        inventory_sheet = _cycle_sheet(remaining, name, "inventory")
        if not sales_sheet:
            raise ValueError(f"Missing sales sheet for {name}.")
        if inventory_sheet:
            snapshot = _inventory(book, inventory_sheet, name)
            _check(snapshot["cost"], setting.amount("D"), inventory_sheet)
            inventories.append(snapshot)
        elif any(not is_payout for _, is_payout in positions[name]):
            raise ValueError(f"Missing inventory for {name}.")
        transactions = _sales(book, sales_sheet, name, warnings)
        _check(_total(transactions, "profit"), setting.amount("E"), sales_sheet)
        partners = _partners(setting, positions[name], previous, contributions, payouts)
        previous = {p["name"]: p["closing"] for p in partners}
        for sale in transactions:
            sale["allocations"] = {p["name"]: p["profit_share"] * sale["profit"] for p in partners}
        sales.extend(transactions)
        cycles.append(dict(name=name, capital=setting.amount("D"), profit=setting.amount("E"),
                           net=_total(transactions, "net"), capital_pool=float(setting.amount("F")),
                           worker_pool=float(setting.amount("G")), closing=_total(partners, "closing"),
                           sale_count=len(transactions), partners=partners))
    if remaining:
        raise ValueError("Some sales or inventory sheets have no matching cycle in Contributions.")
    _unique(sales, "sales sheets")
    history = defaultdict(list)
    for cycle in cycles:
        for partner in cycle["partners"]:
            history[partner["name"]].append(partner)
            for key in ("capital_share", "worker_share", "profit_share"):
                partner[key] = float(partner[key])
    if set(history) != set(previous):
        raise ValueError("A previous participant is missing from the latest cycle.")
    partners = []
    for name, records in history.items():
        latest = records[-1]
        totals = {key: _total(records, key) for key in ("contributions", "adjustments", "payouts", "profit")}
        partners.append(dict(name=name, capital=latest["closing"], capital_share=latest["capital_share"],
                             worker_share=latest["worker_share"], profit_share=latest["profit_share"], **totals))
    totals = {key: _total(sales, key) for key in ("net", "profit", "hammer", "commission", "basis", "restoration")}
    totals.update({key: _total(partners, key) for key in ("capital", "contributions", "adjustments", "payouts")})
    _check(totals["contributions"], _total(contributions, "amount"), "Capital Log")
    _check(totals["payouts"], _total(payouts, "amount"), "Payouts")
    _check(totals["capital"], totals["contributions"] + totals["adjustments"]
           + totals["profit"] - totals["payouts"], "capital roll-forward")
    if inventories:
        latest = inventories[-1]
        mismatches = [x for x in latest["items"] if x["shipping_difference"] or x["restoration_difference"]]
        if mismatches:
            warnings.append(f"{len(mismatches)} works in {latest['sheet']} have shipping or restoration "
                            "costs that differ from the amounts assigned to payers.")
    subscriptions = _subscriptions(book, warnings)
    return _json(dict(totals=totals, partners=partners, cycles=cycles, sales=sales, inventories=inventories,
                      contributions=contributions, payouts=payouts, subscriptions=subscriptions, warnings=warnings))


def build_internal(path):
    """Return the reconciled internal dashboard or raise rather than publish partial figures."""
    with closing(load_workbook(path, read_only=True, keep_links=False, data_only=True)) as book:
        # The unsupported extension warning refers to saving. We only stream values.
        with py_warnings.catch_warnings():
            py_warnings.filterwarnings("ignore", message="Unknown extension is not supported and will be removed",
                                       category=UserWarning, module=r"openpyxl\.worksheet\._reader")
            return _build(book)
