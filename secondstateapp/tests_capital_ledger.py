import json
from datetime import date
from unittest import TestCase
from unittest.mock import patch

from .capital_ledger import _drive_url, build_ledger


class Sheet(list):
    def iter_rows(self, *, values_only, min_row=1, max_row=None, max_col=None):
        for row in self[min_row - 1:max_row]:
            yield tuple(row) if max_col is None else tuple((list(row) + [None] * max_col)[:max_col])


class Book(dict):
    def close(self):
        self.closed = True


def table(headings, *rows, header=1):
    return Sheet([()] * (header - 1) + [headings.split("|"), *rows])


def fixture():
    day = date(2023, 1, 2)
    later = "2023-02-01"
    accounts = [
        ("Bank / Cash", "Asset", "Debit", 118.013, 7),
        ("Inventory", "Asset", "Debit", 10, 10),
        ("Owner Contributions", "Equity", "Credit", 0, 100),
        ("Cost of Goods Sold", "COGS", "Debit", 10, 0),
        ("Sales Revenue", "Income", "Credit", 0, 24.015),
        ("Other Income", "Income", "Credit", 0, 3),
        ("Selling Fees", "Expense", "Debit", 4.002, 0),
        ("Bank Review Clearing", "Liability/Equity Clearing", "Credit", 0, 5),
        ("Owner Draws / Distributions", "Equity", "Debit", 7, 0),
    ]
    lines = [(1, 1, 0, 90), (1, 2, 1, 10), (1, 3, 2, -100),
             (2, 1, 3, 10), (2, 2, 1, -10),
             (3, 1, 0, 20.013), (3, 2, 6, 4.002), (3, 3, 4, -24.015),
             (4, 1, 0, 3), (4, 2, 5, -3),
             (5, 1, 0, 5), (5, 2, 7, -5),
             (6, 1, 8, 7), (6, 2, 0, -7)]
    return Book({
        "Chart of Accounts": table("Account Code|Account Name|Type|Normal Balance",
                                   *((i, *r[:3]) for i, r in enumerate(accounts, 1))),
        "Trial Balance": table("Account|Total Debits|Total Credits",
                               *((r[0], *r[3:]) for r in accounts)),
        "Financial Statements": Sheet([
            ("Sales Revenue", 24.015), ("Cost of Goods Sold", 10), ("Gross Profit", 14.015),
            ("Total Operating Expenses", 4.002), ("Net Income", 13.013), ("Total Assets", 111.013),
            ("Total Liabilities", 0), ("Total Equity", 106.013),
        ]),
        "Dashboard": Sheet([
            ("Bank / Cash Balance", 111.013), ("Inventory Balance", 0), ("Accounts Receivable", 0),
            ("Due to Owner", 0), ("Sales Revenue", 24.015), ("Cost of Goods Sold", 10),
            ("Gross Profit", 14.015), ("Operating Expenses", 4.002), ("Net Income", 13.013),
            ("Owner Contributions", 100), ("Owner Draws / Distributions", 7), ("Balance Check", 0),
        ]),
        "Journal Entries": table(
            "Date|JE#|Line #|Transaction Type|Description|Artwork ID / Catalog #|Account|"
            "Debit|Credit|Payment Source|Reconciled?|Notes",
            *((day, f"JE-{key}", line, "Gift receipt" if key == 4 else "Posting",
               "Zelle from PRIVATE", None, accounts[index][0], max(amount, 0), max(-amount, 0),
               "Venmo", "No", "PRIVATE") for key, line, index, amount in lines)),
        "Monthly Reconciliation": table(
            "Month|Statement Ending Balance|Outstanding Deposits|Outstanding Payments",
            (day, 110.013, 2, 1), (later, None, None, None)),
        "Inventory Cost Basis": table(
            "Artwork ID|Artist|Title|Purchase Date|Status|Sold Date|COGS Recorded?|Purchase Price|"
            "Buyer Premium / Fees|Shipping Capitalized|Restoration Capitalized|Other Capitalized Cost",
            ("Work", "Artist", "Title", "2022-03-01", "Sold", day, "Yes", 9, 1)),
        "Sales & COGS": table(
            "Sale ID|Artwork ID|Sale Date|Buyer / Platform|Gross Sale Price|Selling Fees / Commissions|"
            "Cost Basis|Journal Sale JE#|Journal COGS JE#",
            ("S1", "Work", "2022-12-20", "Auction", 24.015, 4.002, 10, "JE-3", "JE-2"),
            (None, None, None, "SALES TOTAL", 24.015)),
        "Receipts Index": table(
            "Date|Vendor / Source|Amount|Category|Artwork ID|Matched JE#|Stored in Drive?|Receipt / Invoice Link",
            (day, "Source", "GBP 100.00", "Art", "Work", "JE-1", "Partial",
             '=HYPERLINK("https://drive.google.com/file/d/abc/view?ouid=PRIVATE","Open")'),
            (day, "Source", None, "Art", None, None, "No", "https://mail.google.com/mail/PRIVATE")),
        "SUPREME Spending Review": table(
            "Source ID|Source date|Source category|Source amount USD|Match status|"
            "JE reference / candidate|Ledger amount USD",
            ("Fund1", day, "Maintenance", 9, "Needs evidence"), header=9),
        "Due to Owner": table("Related JE#|Amount Owner Paid|Amount Reimbursed"),
        "Owner Equity": table("Related JE#|Contribution|Draw / Distribution",
                              ("JE-1", 100, 0), (None, 100, 0), ("JE-6", 0, 7)),
        "Pre-LLC Contributions": table("Artwork ID|Owner Attestation Needed?", ("Work", "Yes")),
        "Owner Time & Research": table("Artwork ID / Sale|Hours|Internal Rate / Hr", ("Work", 20, 4)),
        "Mgmt Cost Basis": table("Artwork ID|Research Hours|Internal Rate", ("Work", 20, 3)),
        "Bank Transactions": table("Bank Transaction ID|Matched JE#|Review Status",
                                   ("PRIVATE1", "JE-1", "Reviewed")),
        "Chase Activity Raw": table(
            "Transaction ID|Status|Transaction Date|Posted Date|Sort Date|Description Raw|"
            "Amount Raw|Currency|Observation Status|Exclude From Deductions|Source Key|Linked Source Key",
            ("PRIVATE1", "posted", day, day, day, "Deposit", -111.013, "USD", "Booked", False, "r1"),
            ("PRIVATE2", "pending", day, None, day, "Hold", 5, "USD", "Superseded hold", True, "r2", "r3"),
            ("PRIVATE3", "posted", day, later, later, "PRIVATE", 5, "USD", "Review", True, "r3"),
            ("PRIVATE4", "pending", later, None, later, "Zelle from PRIVATE", 9, "USD", "Pending", False, "r4"),
            header=8),
        "Venmo Activity Raw": table(
            "Date|Fee|Currency|Chase status|Purpose|Type|Status|Total|Balance change|To Chase|Transaction ID",
            (day, .5, "USD", None, "Gift to business", "Payment", "Complete", 4, 3.5, None, "PRIVATE"),
            (day, -.25, "USD", "Pending", "Transfer", "Instant", "Complete", -3.5, -3.5, 3.25, "PRIVATE2"),
            ("Statement totals (USD)",), ("2023-01", 0, 4, -3.5, .75, 0), header=8),
        "Cash App Activity Raw": table(
            "Date|Fee|Currency|Chase status|Purpose|Details|Amount|Balance|Source key",
            (day, 0, "USD", None, "Gift to business", "Payment", 9, 9, "PRIVATE"), header=8),
    })


class LedgerTests(TestCase):
    def setUp(self):
        self.book = fixture()

    def read(self):
        with patch("pathlib.Path.read_bytes", return_value=b"source"), \
                patch("secondstateapp.capital_ledger.load_workbook", return_value=self.book) as load:
            result = build_ledger("example.xlsm")
        self.assertTrue(self.book.closed)
        self.assertTrue(all(call.kwargs["read_only"] for call in load.call_args_list))
        self.assertNotIn("PRIVATE", json.dumps(result, allow_nan=False))
        return result

    def test_journal_drives_statement_and_unrounded_inputs(self):
        result = self.read()
        totals = result["totals"]
        self.assertEqual(totals["sales"], 24.02)
        self.assertEqual(totals["gross_profit"], 14.02)
        self.assertEqual(totals["net_income"], 13.01)
        self.assertEqual(totals["assets"], 111.01)
        self.assertEqual(totals["equity"], 106.01)
        self.assertEqual(totals["clearing"], 5)
        self.assertEqual(totals["saved_mismatches"], 0)
        self.assertEqual(totals["trial_difference"], 0)
        self.assertEqual(totals["balance_difference"], 0)
        self.assertEqual(totals["management_difference"], 20)
        self.assertEqual(totals["sales_count"], 1)
        self.assertEqual(totals["sales_date_conflicts"], 1)
        self.assertEqual(result["sales"][0]["booked_date"], "2023-01-02")
        self.assertEqual(result["sales"][0]["profit"], 10.01)
        self.assertEqual(result["monthly"][0]["month"], "2023-01")

    def test_observations_are_separate_from_book_cash(self):
        self.book["Cash App Activity Raw"][2] = ("A transfer is in transit.",)
        result = self.read()
        totals = result["totals"]
        self.assertEqual((totals["posted"], totals["superseded"], totals["pending"]), (2, 1, 1))
        self.assertEqual(totals["posted_after_cash_net"], -5)
        self.assertEqual(totals["excluded"], 1)
        self.assertEqual(result["reconciled_month"], "2023-01")
        self.assertIsNone(result["reconciliation"][1]["difference"])
        self.assertEqual(result["reconciliation"][1]["activity_difference"], -5)
        self.assertEqual(totals["cash"], 111.01)
        venmo, cash = result["platforms"]
        self.assertEqual(venmo["gift_difference"], 1)
        self.assertEqual(venmo["pending_transfer"], 3.25)
        self.assertEqual(venmo["fees"], .75)
        self.assertEqual(venmo["ending_balance"], 0)
        self.assertTrue(cash["in_transit_note"])

    def test_receipts_and_unmatched_spending(self):
        result = self.read()
        linked, other = result["receipts"]
        self.assertEqual(linked["link"], "https://drive.google.com/file/d/abc/view")
        self.assertIsNone(linked["amount"])
        self.assertEqual(linked["original_amount"], "GBP 100.00")
        self.assertIsNone(other["link"])
        self.assertIsNone(other["amount"])
        self.assertEqual(result["totals"]["receipt_gaps"], 2)
        self.assertIsNone(result["spending"][0]["difference"])
        self.assertIsNone(_drive_url('=HYPERLINK("javascript:alert(1)","Click")'))
        self.assertIsNone(_drive_url("https://drive.google.com.fake.example/file/d/abc"))
        self.assertEqual(_drive_url("https://docs.google.com/spreadsheets/d/abc/edit?user=0#gid=9"),
                         "https://docs.google.com/spreadsheets/d/abc/edit#gid=9")

    def test_imbalances_cannot_cancel_between_entries(self):
        lines = self.book["Journal Entries"]
        lines[1] = (*lines[1][:7], 89, *lines[1][8:])
        lines[6] = (*lines[6][:7], 21.013, *lines[6][8:])
        result = self.read()
        self.assertEqual(result["totals"]["trial_difference"], 0)
        self.assertEqual(result["unbalanced"], ["JE-1", "JE-3"])

    def test_invalid_sources_fail_clearly(self):
        self.book["Financial Statements"][4] = ("Net Income", 1)
        self.assertEqual(self.read()["totals"]["saved_mismatches"], 1)
        for sheet in ["Journal Entries", "Chase Activity Raw"]:
            with self.subTest(sheet=sheet), self.assertRaisesRegex(ValueError, sheet):
                self.book = fixture()
                self.book[sheet].append(self.book[sheet][-1])
                self.read()

    def test_superseded_hold_needs_valid_posting(self):
        raw = self.book["Chase Activity Raw"]
        raw[9] = (*raw[9][:-1], "r1")
        with self.assertRaisesRegex(ValueError, "matching posted transaction"):
            self.read()
