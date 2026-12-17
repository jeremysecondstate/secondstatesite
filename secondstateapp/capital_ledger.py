"""Read the entity ledger into a staff dashboard snapshot without executing macros.

Only journal lines feed book balances. Activity, evidence and operating schedules
are independent comparisons. Preserve fractional cents until display rounding.
"""

import re
import warnings as py_warnings
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from openpyxl import load_workbook


ZERO = Decimal("0")
CENT = Decimal("0.01")
CASH = "Bank / Cash"
CLEARING = "Liability/Equity Clearing"


def _money(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError("Expected a numeric ledger amount. Check for blank cells or formula errors.")
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError("Non-finite ledger amount")
    return number


def _optional(value):
    return None if value in (None, "") else _money(value)


def _cents(value):
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _json_values(value):
    if isinstance(value, Decimal):
        return float(_cents(value)) or 0.0
    if isinstance(value, dict):
        return {k: _json_values(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_values(v) for v in value]
    return value


def _date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    return date.fromisoformat(str(value).strip()).isoformat()


def _label(value):
    return " ".join(str(value or "").split())[:160]


def _description(value):
    # Omit personal counterparties, handles, account numbers and raw notes.
    label = _label(value)
    if re.search(r"\bZelle\b", label, re.I):
        return "Zelle transfer"
    if re.search(r"\b(?:Venmo|Cash App) (?:from|to)\b", label, re.I):
        return "Payment platform transfer"
    if re.search(r"\bgifts?\b", label, re.I):
        return "Gift"
    if "@" in label or "://" in label:
        return "Payment"
    if re.search(r"\bATM withdrawal\b", label, re.I):
        return "ATM withdrawal"
    if re.search(r"\b(?:personal|psychiatry|psychology)\b", label, re.I):
        return "Private transaction"
    return re.sub(r"\b(?:\d{5,}|[a-zA-Z0-9]{24,}|(?<=Chase )\d{4})\b", "…", label)


def _rows(book, tab, columns, header=1):
    """Require known headers, tolerate reordering and ignore empty formatted rows."""
    rows = book[tab].iter_rows(min_row=header, values_only=True)
    labels = tuple(_label(v) for v in next(rows, ()))
    fields = columns.split("|")
    if any(labels.count(field) != 1 for field in fields):
        raise ValueError(f"Check the column headings in {tab} row {header}.")
    positions = {field: labels.index(field) for field in fields}
    for i, values in enumerate(rows, header + 1):
        record = {key: values[pos] if pos < len(values) else None for key, pos in positions.items()}
        if any(v not in (None, "") for v in record.values()):
            yield i, record


def _drive_url(value):
    """Accept a literal Drive/Docs URL or Excel HYPERLINK, never evaluate a formula."""
    text = str(value or "").strip()
    formula = re.fullmatch(r'=HYPERLINK\(\s*"([^"]+)"\s*(?:,\s*"(?:[^"]|"")*")?\s*\)', text, re.I)
    parts = urlsplit(formula[1] if formula else text)
    if parts.scheme != "https":
        return None
    if parts.netloc == "drive.google.com":
        if parts.path == "/open":
            key = parse_qs(parts.query).get("id", [""])[0]
        else:
            match = re.fullmatch(r"/file/d/([\w-]+)(?:/view)?/?", parts.path)
            key = match[1] if match else ""
        if re.fullmatch(r"[a-zA-Z0-9_-]+", key):
            return f"https://drive.google.com/file/d/{key}/view"
    if parts.netloc == "docs.google.com" and re.fullmatch(
        r"/(?:document|spreadsheets)/d/[a-zA-Z0-9_-]+(?:/edit)?/?", parts.path
    ):
        anchor = parts.fragment if re.fullmatch(r"gid=\d+(?:&range=[A-Z0-9:$]+)?", parts.fragment) else ""
        return "https://docs.google.com" + parts.path + ("#" + anchor if anchor else "")
    return None


def _income(movement, chart):
    # Movement is debit minus credit even for accounts with normal credit balances.
    income = -sum(value for name, value in movement.items() if chart[name]["type"] == "Income")
    sales = -movement.get("Sales Revenue", ZERO)
    cogs = sum(value for name, value in movement.items() if chart[name]["type"] == "COGS")
    expenses = sum(value for name, value in movement.items() if chart[name]["type"] == "Expense")
    return dict(sales=sales, cogs=cogs, gross_profit=sales - cogs, expenses=expenses,
                other_income=income - sales, net_income=income - cogs - expenses)


def _journal(book, warnings):
    chart = {}
    for i, r in _rows(book, "Chart of Accounts", "Account Code|Account Name|Type|Normal Balance"):
        name, kind, normal = _label(r["Account Name"]), r["Type"], r["Normal Balance"]
        if (not name or name in chart or normal not in {"Debit", "Credit"}
                or kind not in {"Asset", "Liability", "Equity", "Income", "COGS", "Expense", CLEARING}):
            raise ValueError(f"Check Chart of Accounts row {i}.")
        code = _label(r["Account Code"]).removesuffix(".0")
        chart[name] = dict(code=code, name=name, type=kind, normal=normal, debit=ZERO, credit=ZERO)
    if not {CASH, "Inventory", "Sales Revenue", "Cost of Goods Sold"} <= chart.keys():
        raise ValueError("Missing core ledger accounts")

    journal, keys, entry_dates = [], set(), {}
    by_month = defaultdict(lambda: defaultdict(Decimal))
    differences, gifts = defaultdict(Decimal), defaultdict(Decimal)
    cash_date = None
    columns = ("Date|JE#|Line #|Transaction Type|Description|Artwork ID / Catalog #|Account|"
               "Debit|Credit|Payment Source|Reconciled?")
    for i, r in _rows(book, "Journal Entries", columns):
        day, key, number = _date(r["Date"]), _label(r["JE#"]), _money(r["Line #"])
        name, kind = _label(r["Account"]), _label(r["Transaction Type"])
        debit, credit = _optional(r["Debit"]) or ZERO, _optional(r["Credit"]) or ZERO
        if (not key or name not in chart or number <= 0 or number % 1
                or (key, number) in keys or entry_dates.setdefault(key, day) != day
                or bool(debit) == bool(credit) or min(debit, credit) < 0):
            raise ValueError(f"Invalid or duplicate posting in Journal Entries row {i}.")
        keys.add((key, number))
        chart[name]["debit"] += debit
        chart[name]["credit"] += credit
        by_month[day[:7]][name] += debit - credit
        differences[key] += debit - credit
        if name == CASH:
            cash_date = max(cash_date or day, day)
        if name == "Other Income" and "gift" in kind.lower():
            for source in ("Venmo", "Cash App"):
                if source.lower() in _label(r["Payment Source"]).lower():
                    gifts[source] += credit - debit
        description = _description(r["Description"])
        if kind in {"Bank cash import", "Chase posted outflow", "Personal expense classification", "Owner Draw"}:
            description = kind
        journal.append(dict(row=i, date=day, id=key, line=int(number), type=kind,
                            description=description, artwork=_label(r["Artwork ID / Catalog #"]),
                            account=name, debit=debit, credit=credit, reconciled=_label(r["Reconciled?"])))
    if not journal:
        raise ValueError("Journal Entries has no postings.")

    movement, by_type = {}, defaultdict(Decimal)
    for name, account in chart.items():
        amount = account["debit"] - account["credit"]
        movement[name] = amount
        by_type[account["type"]] += amount
        account["balance"] = amount if account["normal"] == "Debit" else -amount
        account.update(ending_debit=max(amount, ZERO), ending_credit=max(-amount, ZERO))
    debit = sum(a["debit"] for a in chart.values())
    credit = sum(a["credit"] for a in chart.values())
    totals = _income(movement, chart)
    assets, liabilities, clearing = by_type["Asset"], -by_type["Liability"], -by_type[CLEARING]
    equity = totals["net_income"] - by_type["Equity"]
    errors = [k for k, diff in differences.items() if _cents(diff)]
    if errors:
        warnings.append(f"{len(errors)} journal entries have unequal debits and credits.")
    totals.update(
        cash=movement[CASH], receivables=movement.get("Accounts Receivable", ZERO),
        inventory=movement["Inventory"], due_to_owner=-movement.get("Due to Owner", ZERO),
        payables=-movement.get("Accounts Payable", ZERO),
        owner_contributions=-movement.get("Owner Contributions", ZERO),
        owner_draws=movement.get("Owner Draws / Distributions", ZERO),
        uncategorized=movement.get("Uncategorized Business Expense", ZERO),
        assets=assets, liabilities=liabilities, clearing=clearing, equity=equity,
        debits=debit, credits=credit, trial_difference=debit - credit,
        balance_difference=assets - liabilities - clearing - equity,
        journal_entries=len(entry_dates), journal_lines=len(journal), unbalanced_entries=len(errors),
    )
    monthly = [dict(month=month, cash_change=moves.get(CASH, ZERO), **_income(moves, chart))
               for month, moves in sorted(by_month.items())]
    return (dict(as_of=max(entry_dates.values()), cash_as_of=cash_date, totals=totals,
                 monthly=monthly, accounts=list(chart.values()), journal=journal,
                 unbalanced=errors), entry_dates, gifts)


def _check_saved(book, result):
    """Compare independent calculations to the last Excel saves, even if stale."""
    trial = {r["Account"]: (_optional(r["Total Debits"]), _optional(r["Total Credits"]))
             for _, r in _rows(book, "Trial Balance", "Account|Total Debits|Total Credits")}
    issues = 0
    for account in result["accounts"]:
        debit, credit = trial.get(account["name"], (None, None))
        if (debit is None or credit is None or _cents(debit - account["debit"])
                or _cents(credit - account["credit"])):
            issues += 1
    needed = {"Sales Revenue": "sales", "Cost of Goods Sold": "cogs", "Gross Profit": "gross_profit",
              "Total Operating Expenses": "expenses", "Net Income": "net_income",
              "Total Assets": "assets", "Total Liabilities": "liabilities", "Total Equity": "equity"}
    dashboard = {"Bank / Cash Balance": "cash", "Inventory Balance": "inventory",
                 "Accounts Receivable": "receivables", "Due to Owner": "due_to_owner",
                 "Sales Revenue": "sales", "Cost of Goods Sold": "cogs", "Gross Profit": "gross_profit",
                 "Operating Expenses": "expenses", "Net Income": "net_income",
                 "Owner Contributions": "owner_contributions", "Owner Draws / Distributions": "owner_draws",
                 "Balance Check": "trial_difference"}
    for tab, checks in [("Financial Statements", needed), ("Dashboard", dashboard)]:
        for row in book[tab].iter_rows(max_col=2, values_only=True):
            if row[0] in checks:
                key = checks.pop(row[0])
                if row[1] is None or _cents(_money(row[1]) - result["totals"][key]):
                    issues += 1
        issues += len(checks)
    result["totals"]["saved_mismatches"] = issues
    if issues:
        result["warnings"].append(f"{issues} saved workbook totals are missing or differ from the journal.")


def _inventory_and_sales(book, result, entry_dates):
    totals, warnings = result["totals"], result["warnings"]
    inventory, sales = {}, {}
    costs = ["Purchase Price", "Buyer Premium / Fees", "Shipping Capitalized",
             "Restoration Capitalized", "Other Capitalized Cost"]
    columns = "Artwork ID|Artist|Title|Purchase Date|Status|Sold Date|COGS Recorded?|" + "|".join(costs)
    for i, r in _rows(book, "Inventory Cost Basis", columns):
        key, status = _label(r["Artwork ID"]), _label(r["Status"])
        if not key or key in inventory or not status:
            raise ValueError(f"Check the artwork ID and status in Inventory Cost Basis row {i}.")
        basis = _money(r[costs[0]]) + sum(_optional(r[k]) or ZERO for k in costs[1:])
        inventory[key] = dict(
            row=i, id=key, artist=_label(r["Artist"]), title=_label(r["Title"]),
            date=_date(r["Purchase Date"]), basis=basis, status=status,
            sold_date=_date(r["Sold Date"]) if r["Sold Date"] else None,
            cogs_recorded=_label(r["COGS Recorded?"]),
        )
    columns = ("Sale ID|Artwork ID|Sale Date|Buyer / Platform|Gross Sale Price|"
               "Selling Fees / Commissions|Cost Basis|Journal Sale JE#|Journal COGS JE#")
    for i, r in _rows(book, "Sales & COGS", columns):
        key, artwork = _label(r["Sale ID"]), _label(r["Artwork ID"])
        if not key and _label(r["Buyer / Platform"]).upper().endswith("TOTAL"):
            continue
        if not key or not artwork or key in sales:
            raise ValueError(f"Check the sale ID and artwork in Sales & COGS row {i}.")
        gross, fees = _money(r["Gross Sale Price"]), _money(r["Selling Fees / Commissions"])
        basis = _money(r["Cost Basis"])
        je = _label(r["Journal Sale JE#"])
        sales[key] = dict(row=i, id=key, artwork=artwork, title=inventory.get(artwork, {}).get("title", ""),
                          date=_date(r["Sale Date"]), booked_date=entry_dates.get(je),
                          platform=_label(r["Buyer / Platform"]), gross=gross, fees=fees,
                          net=gross - fees, basis=basis, profit=gross - fees - basis,
                          je=je, cogs_je=_label(r["Journal COGS JE#"]))
    held = [v for v in inventory.values() if v["status"].lower() != "sold"]
    unmatched = sum(not s["booked_date"] or s["cogs_je"] not in entry_dates or s["artwork"] not in inventory
                    for s in sales.values())
    conflicts = sum(bool(s["booked_date"] and s["date"][:4] != s["booked_date"][:4]) for s in sales.values())
    totals.update(inventory_count=len(held), sales_count=len(sales), sales_date_conflicts=conflicts,
                  inventory_difference=totals["inventory"] - sum(v["basis"] for v in held),
                  sales_difference=totals["sales"] - sum(s["gross"] for s in sales.values()),
                  cogs_difference=totals["cogs"] - sum(s["basis"] for s in sales.values()))
    if any(_cents(totals[f"{k}_difference"]) for k in ("inventory", "sales", "cogs")) or unmatched:
        warnings.append("Compare inventory, sales and cost basis records with their journal entries.")
    if conflicts:
        warnings.append(f"{conflicts} sales have different sale and posting years. Statements use journal dates.")
    result.update(inventory=list(inventory.values()), sales=list(sales.values()))


def _evidence(book, formulas, result):
    # Only the allowlisted link field is read in formula mode. Do not publish
    # Gmail message references, transaction IDs, notes or receipt contents.
    links = {i: _drive_url(r["Receipt / Invoice Link"]) for i, r in
             _rows(formulas, "Receipts Index", "Receipt / Invoice Link")}
    receipts, spending = [], []
    columns = "Date|Vendor / Source|Amount|Category|Artwork ID|Matched JE#|Stored in Drive?"
    for i, r in _rows(book, "Receipts Index", columns):
        value = r["Amount"]
        foreign = isinstance(value, str) and re.fullmatch(r"[A-Z]{3} [-\d,.]+", value)
        vendor = _description(r["Vendor / Source"])
        if "gift" in _label(r["Category"]).lower():
            vendor = "Gift"
        receipts.append(dict(
            row=i, date=_date(r["Date"]), vendor=vendor, category=_label(r["Category"]),
            amount=None if foreign else _optional(value), original_amount=value if foreign else "",
            artwork=_label(r["Artwork ID"]), je=_label(r["Matched JE#"]),
            status=_label(r["Stored in Drive?"]) or "Unknown", link=links.get(i),
        ))
    columns = ("Source ID|Source date|Source category|Source amount USD|Match status|"
               "JE reference / candidate|Ledger amount USD")
    for i, r in _rows(book, "SUPREME Spending Review", columns, header=9):
        amount, ledger = _money(r["Source amount USD"]), _optional(r["Ledger amount USD"])
        spending.append(dict(row=i, id=_label(r["Source ID"]), date=_date(r["Source date"]),
                             category=_label(r["Source category"]), amount=amount,
                             status=_label(r["Match status"]), je=_label(r["JE reference / candidate"]),
                             ledger_amount=ledger, difference=amount - ledger if ledger is not None else None))
    result.update(receipts=receipts, spending=spending)
    result["totals"].update(
        receipts=len(receipts), receipt_gaps=sum(v["status"] != "Yes" for v in receipts),
        receipt_unlinked=sum(not v["je"] for v in receipts),
        missing_evidence=sum(v["status"] == "Needs evidence" for v in spending),
    )


def _supporting_schedules(book, result):
    """Compare the owner subledgers without counting their repeated subtotal rows."""
    totals, warnings = result["totals"], result["warnings"]
    due = contributions = draws = ZERO
    for _, r in _rows(book, "Due to Owner", "Related JE#|Amount Owner Paid|Amount Reimbursed"):
        if r["Related JE#"]:
            due += _money(r["Amount Owner Paid"]) - _money(r["Amount Reimbursed"])
    for _, r in _rows(book, "Owner Equity", "Related JE#|Contribution|Draw / Distribution"):
        if r["Related JE#"]:
            contributions += _money(r["Contribution"])
            draws += _money(r["Draw / Distribution"])
    if any(_cents(totals[key] - value) for key, value in [
        ("due_to_owner", due), ("owner_contributions", contributions), ("owner_draws", draws)
    ]):
        warnings.append("Owner schedules differ from the journal. Review contributions, draws and reimbursements.")
    pending = {r["Artwork ID"] for _, r in _rows(
        book, "Pre-LLC Contributions", "Artwork ID|Owner Attestation Needed?"
    ) if r["Owner Attestation Needed?"] == "Yes"}
    for item in result["inventory"]:
        item["attestation_needed"] = item["id"] in pending
    totals["attestations"] = len(pending)
    if pending:
        warnings.append(f"{len(pending)} pre-LLC inventory records require owner attestations.")

    # Management-only labor estimates are never part of ledger cost or expenses.
    time = defaultdict(Decimal)
    for _, r in _rows(book, "Owner Time & Research", "Artwork ID / Sale|Hours|Internal Rate / Hr"):
        if r["Artwork ID / Sale"]:
            time[r["Artwork ID / Sale"]] += _money(r["Hours"]) * _money(r["Internal Rate / Hr"])
    costs = {r["Artwork ID"]: _money(r["Research Hours"]) * _money(r["Internal Rate"])
             for _, r in _rows(book, "Mgmt Cost Basis", "Artwork ID|Research Hours|Internal Rate") if r["Artwork ID"]}
    totals["management_difference"] = sum(time.values()) - sum(costs.values())
    conflicts = sum(_cents(time.get(k, ZERO) - costs.get(k, ZERO)) != 0 for k in time.keys() | costs.keys())
    if conflicts:
        warnings.append(f"Research values differ for {conflicts} works across management schedules. "
                        "These estimates are outside the journal.")


def _chase(book, result):
    rows, seen = [], set()
    # Bank Transactions has overlapping statement summaries, duplicates and holds.
    # Join its classifications by source ID only. Never add those amounts again.
    bank = {r["Bank Transaction ID"]: r for _, r in
            _rows(book, "Bank Transactions", "Bank Transaction ID|Matched JE#|Review Status")
            if r["Bank Transaction ID"]}
    columns = ("Source Key|Transaction ID|Status|Transaction Date|Posted Date|Sort Date|Description Raw|"
               "Amount Raw|Currency|Observation Status|Linked Source Key|Exclude From Deductions")
    observations = list(_rows(book, "Chase Activity Raw", columns, header=8))
    lookup = {r["Source Key"]: r for _, r in observations}
    if not observations or None in lookup or len(lookup) != len(observations):
        raise ValueError("Missing or duplicate source keys in Chase Activity Raw.")
    for i, r in observations:
        key = r["Transaction ID"]
        status = _label(r["Status"]).title()
        review = _label(r["Observation Status"])
        if (not key or key in seen or status not in {"Posted", "Pending"}
                or r["Currency"] != "USD" or r["Exclude From Deductions"] not in (True, False)):
            raise ValueError(f"Check status, currency, exclusion flag or duplicate ID in Chase Activity Raw row {i}.")
        seen.add(key)
        if status == "Pending" and (r["Linked Source Key"] or review.lower().startswith("superseded")):
            linked = lookup.get(r["Linked Source Key"], {})
            if (_label(linked.get("Status")).lower() != "posted"
                    or linked.get("Amount Raw") != r["Amount Raw"]):
                raise ValueError(f"Check the matching posted transaction for Chase Activity Raw row {i}.")
            status = "Superseded"
        day = _date(r["Sort Date"] or r["Posted Date"] or r["Transaction Date"])
        excluded = bool(r["Exclude From Deductions"])
        description = "Excluded transaction" if excluded else _description(r["Description Raw"])
        amount = -_money(r["Amount Raw"])
        match = bank.get(key, {})
        rows.append(dict(row=i, source="Chase", date=day, transaction_date=_date(r["Transaction Date"]),
                         description=description, status=status, amount=amount, gross=amount, fee=None,
                         excluded=excluded, review=review, chase_status=status, purpose="",
                         bank_review=_label(match.get("Review Status")), je=_label(match.get("Matched JE#"))))
    counts = Counter(r["status"] for r in rows)
    cutoff = result["cash_as_of"] or ""
    later = [r["amount"] for r in rows if r["status"] == "Posted" and r["date"] > cutoff]
    if later:
        result["warnings"].append(f"{len(later)} Chase postings fall after the latest cash journal entry.")
    result["totals"].update(
        posted=counts["Posted"], pending=counts["Pending"], superseded=counts["Superseded"],
        excluded=sum(r["excluded"] and r["status"] == "Posted" for r in rows),
        posted_after_cash=len(later), posted_after_cash_net=sum(later, ZERO),
    )
    result["activity_as_of"] = max((r["date"] for r in rows), default=None)
    return rows


def _platform(book, source, booked, warnings):
    """Keep processor statement movements distinct from related bank deposits."""
    venmo = source == "Venmo"
    tab = f"{source} Activity Raw"
    columns = "Date|Fee|Currency|Chase status|Purpose|" + (
        "Type|Status|Total|Balance change|To Chase|Transaction ID" if venmo
        else "Details|Amount|Balance|Source key"
    )
    summary = None
    rows, seen = [], set()
    transfers = pending = ZERO
    for i, r in _rows(book, tab, columns, header=8):
        if r["Date"] == "Statement totals (USD)":
            break
        key = r["Transaction ID" if venmo else "Source key"]
        if not key or key in seen or r["Currency"] != "USD":
            raise ValueError(f"Check transaction key or currency in {tab} row {i}.")
        seen.add(key)
        gross = _money(r["Total" if venmo else "Amount"])
        fee = abs(_money(r["Fee"]))
        change = _money(r["Balance change"]) if venmo else gross
        kind, purpose = _label(r["Type" if venmo else "Details"]), _label(r["Purpose"])
        bank_status = _label(r["Chase status"])
        transfer = _optional(r["To Chase"]) if venmo else (-gross if "transfer" in kind.lower() else None)
        if transfer:
            transfers += transfer
            if bank_status.lower() == "pending":
                pending += transfer
        rows.append(dict(row=i, source=source, date=_date(r["Date"]), description=kind,
                         status=_label(r["Status"]) if venmo else "Statement", amount=change,
                         gross=gross, fee=fee, excluded=None, purpose=purpose, chase_status=bank_status,
                         review=purpose, je="", bank_review=""))
    if not rows:
        raise ValueError(f"No payment activity in {tab}.")
    for row in book[tab].iter_rows(min_row=9, max_col=6, values_only=True):
        if re.fullmatch(r"\d{4}-\d{2}", str(row[0])):
            summary = _money(row[5])
    gifts = sum((v["gross"] for v in rows if v["purpose"].lower().startswith("gift")), ZERO)
    if _cents(gifts - booked):
        warnings.append(f"{source} gift receipts and booked gift income differ by ${abs(gifts - booked):,.2f}.")
    if summary is not None and _cents(sum(v["amount"] for v in rows) - summary):
        warnings.append(f"Check {source} activity against the statement closing balance.")
    in_transit = any("in transit" in _label(row[0]).lower() for row in
                     book[tab].iter_rows(max_row=7, max_col=1, values_only=True))
    if in_transit:
        warnings.append(f"The {source} worksheet notes a transfer in transit. Check the bank for settlement.")
    return rows, dict(source=source, as_of=max(v["date"] for v in rows), gifts=gifts,
                      booked_gifts=booked, gift_difference=gifts - booked, transfers=transfers,
                      fees=sum(v["fee"] for v in rows), ending_balance=summary, pending_transfer=pending,
                      in_transit_note=in_transit)


def _reconciliation(book, result):
    monthly = {m["month"]: m["cash_change"] for m in result["monthly"]}
    bank = defaultdict(Decimal)
    for r in result["activity"]:
        if r["source"] == "Chase" and r["status"] == "Posted":
            bank[r["date"][:7]] += r["amount"]
    periods = []
    columns = "Month|Statement Ending Balance|Outstanding Deposits|Outstanding Payments"
    for i, r in _rows(book, "Monthly Reconciliation", columns):
        month = _date(r["Month"])[:7]
        statement = _optional(r["Statement Ending Balance"])
        ledger = sum((v for m, v in monthly.items() if m <= month), ZERO)
        posted = sum((v for m, v in bank.items() if m <= month), ZERO)
        adjusted = difference = None
        status = "Open"
        if statement is not None:
            adjusted = (statement + (_optional(r["Outstanding Deposits"]) or ZERO)
                        - (_optional(r["Outstanding Payments"]) or ZERO))
            difference = adjusted - ledger
            status = "Difference" if _cents(difference) else "Matched"
        periods.append(dict(row=i, month=month, statement=statement, adjusted=adjusted, ledger=ledger,
                            difference=difference, status=status, posted_net=posted,
                            activity_difference=posted - ledger))
    matched = [p["month"] for p in periods if p["status"] == "Matched"]
    result.update(reconciliation=periods, reconciled_month=max(matched, default=None))
    result["totals"]["unreconciled_months"] = len(periods) - len(matched)
    if len(periods) > len(matched):
        result["warnings"].append(f"{len(periods) - len(matched)} statement months remain open.")


def build_ledger(path):
    """Return JSON-safe data for one immutable snapshot of the General Ledger."""
    data = Path(path).read_bytes()
    warnings = []
    with closing(load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)) as book:
        result, dates, gifts = _journal(book, warnings)
        result["warnings"] = warnings
        _check_saved(book, result)
        _inventory_and_sales(book, result, dates)
        _supporting_schedules(book, result)
        with closing(load_workbook(BytesIO(data), read_only=True, keep_links=False)) as formulas:
            _evidence(book, formulas, result)
        # An Excel extension on the Chase tab would be lost on save. This is
        # a read-only import and never saves the workbook.
        with py_warnings.catch_warnings():
            py_warnings.filterwarnings("ignore", message="Unknown extension is not supported and will be removed",
                                      category=UserWarning, module=r"openpyxl\.worksheet\._reader")
            activity = _chase(book, result)
        platforms = []
        for name in ("Venmo", "Cash App"):
            rows, summary = _platform(book, name, gifts[name], warnings)
            activity.extend(rows)
            platforms.append(summary)
        result.update(activity=activity, platforms=platforms)
        _reconciliation(book, result)
    for name in ("activity", "journal", "inventory", "sales", "receipts", "spending"):
        result[name].sort(key=lambda r: r["date"], reverse=True)
    return _json_values(result)
