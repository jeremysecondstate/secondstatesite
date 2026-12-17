from datetime import date
from unittest import TestCase
from unittest.mock import patch

from openpyxl.utils import get_column_letter

from .capital_internal import build_internal


class _Sheet(list):
    def iter_rows(self, *, max_col, values_only):
        for row in self:
            yield tuple(row.get(get_column_letter(i)) for i in range(1, max_col + 1))


class _Book(dict):
    @property
    def sheetnames(self):
        return list(self)

    def close(self):
        self.closed = True


def _fixture():
    day = date(2024, 1, 1)
    return _Book({
        "Contributions": _Sheet([
            dict(B="Cycle", C="Participant", F="Calculated adjustment"),
            dict(B="Winter", C="P", D=0, E=20, F=0, G=20, H=.2, I=.8, J=.65, K=6.5, L=26.5),
            dict(B="Winter", C="Q", D=0, E=0, F=80, G=80, H=.8, I=.2, J=.35, K=3.5, L=83.5),
            dict(B="Cycle", C="Order", F="Capital pool"),
            dict(B="Summer cycle", C=2, D=100, E=0, F=.5, G=.5),
            dict(B="Winter", C=1, D=100, E=10, F=.25, G=.75),
            dict(B="Cycle", C="Participant", F="Payouts"),
            dict(B="Summer cycle", C="P", D=26.5, E=0, F=10, G=16.5, H=.165, I=.8, J=.4825, K=0, L=16.5),
            dict(B="Summer cycle", C="Q", D=83.5, E=0, F=0, G=83.5, H=.835, I=.2, J=.5175, K=0, L=83.5),
        ]),
        "Capital Log": _Sheet([
            dict(B="Entry ID"), dict(B="Entry-1", C=day, D="P", E=20, F="Winter"),
        ]),
        "Payouts": _Sheet([
            dict(B="Payout ID", C="Recipient"),
            dict(B="Draw-1", C="P", D=10, E="Summer cycle", F="Q", G="Completed", H=day),
            dict(B="Payout ID", C="Installment"),
            dict(B="Draw-1", C=1, E=3, F="Completed", G=day),
            dict(B="Draw-1", C=1, E=7, F="Completed", G=day),
        ]),
        "Winter Inventory": _Sheet([
            dict(B="Records", C=2, F=100, I=3, L=0),
            dict(B="Comparable", C=1, F=80, I=90, L=100),
            dict(B="Artwork ID", H="Purchase + premium USD", K="Appraisal low USD"),
            dict(B="Work-1", C="Artist", D="Sold work", H=80, K=90, L=100, M="Sold"),
            dict(B="Work-2", C="Artist", D="Unpriced work", H=20, I=3, K=45),
            dict(AG=0), dict(B="Additional source notes"), dict(B="Not an item"),
        ]),
        "Winter Sales": _Sheet([
            dict(B="Sales entered", C=1), dict(B="Net proceeds", C=90, F=10),
            dict(B="Sale ID", M="Net proceeds USD", R="Trading profit USD"),
            dict(B="Sale-1", C=day, D="Artist", E="Sold work", F="Auction", G="USD",
                 H=100, I=1, J=100, K=.1, L=10, M=90, P=80, R=10, U="Recorded"),
        ]),
        "Summer Sales": _Sheet([
            dict(B="Sales entered", C=0), dict(B="Net proceeds", C=0, F=0),
            dict(B="Sale ID", M="Net proceeds USD", R="Trading profit USD"),
        ]),
        "Subscription Log": _Sheet([
            dict(B="Activity date"),
            dict(C="Hosting", E=25, F=25, G="Paid", N="Included", R="Monthly-1"),
        ]),
    })


class InternalTests(TestCase):
    def setUp(self):
        self.book = _fixture()
        loader = patch("secondstateapp.capital_internal.load_workbook", return_value=self.book)
        self.load = loader.start()
        self.addCleanup(loader.stop)

    def test_historical_shares_and_one_draw_across_multiple_transfers(self):
        data = build_internal("sample.xlsm")
        self.load.assert_called_once_with("sample.xlsm", read_only=True, keep_links=False, data_only=True)
        self.assertTrue(self.book.closed)
        self.assertEqual([c["name"] for c in data["cycles"]], ["Winter", "Summer cycle"])
        self.assertEqual(data["sales"][0]["allocations"], {"P": 6.5, "Q": 3.5})
        self.assertEqual(data["partners"][0]["profit_share"], .4825)
        self.assertEqual(data["partners"][0]["capital"], 16.5)
        self.assertEqual(data["partners"][1]["adjustments"], 80)
        self.assertEqual(len(data["payouts"][0]["payments"]), 2)
        self.assertEqual(data["totals"]["payouts"], 10)
        self.assertEqual(data["totals"]["contributions"], 20)
        self.assertEqual(data["totals"]["capital"], 100)
        self.assertIsNone(data["sales"][0]["restoration"])

    def test_inventory_snapshot_and_incomplete_appraisal(self):
        data = build_internal("sample.xlsm")
        snapshot = data["inventories"][0]
        self.assertEqual(snapshot["count"], 2)
        self.assertEqual(snapshot["comparable"], 1)
        self.assertEqual(snapshot["midpoint"], 95)
        self.assertEqual(snapshot["spread"], 15)
        self.assertIsNone(data["subscriptions"][0]["date"])
        self.assertIn("activity date", data["warnings"][0])

    def test_stale_caches_incomplete_sales_or_missing_cycles_block_publication(self):
        for sheet, index, change in [
            ("Winter Sales", 3, {"U": "Incomplete"}),
            ("Winter Sales", 3, {"M": None}),
            ("Winter Sales", 3, {"P": 81}),
            ("Winter Inventory", 3, {"H": 81}),
            ("Winter Inventory", 3, {"B": "Work-2"}),
            ("Contributions", 1, {"J": .2}),
            ("Contributions", 7, {"D": 28}),
            ("Capital Log", 1, {"F": "Unknown"}),
            ("Payouts", 1, {"D": 9}),
        ]:
            with self.subTest(sheet=sheet, change=change):
                self.book[sheet][index].update(change)
                with self.assertRaises(ValueError):
                    build_internal("sample.xlsm")
                self.assertTrue(self.book.closed)
                self.book[sheet] = _fixture()[sheet]
        self.book["New Sales"] = _Sheet([])
        with self.assertRaisesRegex(ValueError, "no matching cycle"):
            build_internal("sample.xlsm")
