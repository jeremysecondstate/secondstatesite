import json
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from .bid_board import BidBoardError, BidLadder, build_board, cash_flow, ceiling, detail_for, normalize_assumptions
from .models import AuctionBidBoardAnalysis, AuctionMaxBidAnalysis, AuctionWatchLot, LiveArtResaleAnalysis


class BidBoardCalculationTests(SimpleTestCase):
    def assumptions(self, **values):
        return normalize_assumptions({"starting_hammer": "1000", "buyer_premium_pct": "0", "acquisition_costs": "0", "minimum_profit": "0", "minimum_return_pct": "0", **values})

    def test_explicit_tax_and_selling_cost_cash_flows(self):
        assumptions = self.assumptions(buyer_premium_pct="25", purchase_tax_pct="8.5", purchase_tax_basis="hammer_premium", acquisition_costs="200", selling_commission_pct="10", selling_costs="50", fixed_increment="50")
        detail = detail_for(Decimal(1000), Decimal(2500), assumptions, BidLadder(assumptions))
        self.assertEqual(detail["buyer_premium"], "250.00")
        self.assertEqual(detail["purchase_tax_basis_amount"], "1250.00")
        self.assertEqual(detail["purchase_tax"], "106.25")
        self.assertEqual(detail["all_in_acquisition"], "1556.25")
        self.assertEqual(detail["net_resale_proceeds"], "2200.00")
        self.assertEqual(detail["net_profit"], "643.75")
        self.assertEqual(detail["return_on_cost_pct"], "41.37")
        self.assertEqual(detail["profit_on_gross_pct"], "25.75")
        self.assertEqual(detail["one_more_bid"]["additional_all_in_cost"], "67.81")
        self.assertEqual(detail["one_more_bid"]["profit_reduction"], "67.81")
        self.assertTrue(detail["profit_500"])
        self.assertFalse(detail["profit_1000"])

    def test_tax_bases_are_distinct(self):
        taxes = []
        for basis in ("hammer", "hammer_premium", "acquisition"):
            assumptions = self.assumptions(buyer_premium_pct="25", acquisition_costs="200", purchase_tax_pct="10", purchase_tax_basis=basis)
            taxes.append(cash_flow(Decimal(1000), Decimal(2000), assumptions)["purchase_tax"])
        self.assertEqual(taxes, [Decimal(100), Decimal(125), Decimal(145)])

    def test_three_decimal_tax_rate_is_exact_and_only_cash_tax_rounds_to_cents(self):
        assumptions = self.assumptions(buyer_premium_pct="25", purchase_tax_pct="8.875", purchase_tax_basis="hammer_premium")
        self.assertEqual(assumptions["purchase_tax_pct"], "8.875")
        detail = detail_for(Decimal(1000), Decimal(2000), assumptions, BidLadder(assumptions))
        self.assertEqual(detail["purchase_tax_basis_amount"], "1250.00")
        self.assertEqual(detail["purchase_tax"], "110.94")
        self.assertEqual(detail["all_in_acquisition"], "1360.94")
        for values in ({"purchase_tax_pct": "8.8751"}, {"purchase_tax_pct": "100.001"}, {"purchase_tax_pct": "-0.001"},
                       {"buyer_premium_pct": "25.001"}, {"selling_commission_pct": "1.001"}, {"minimum_return_pct": "20.001"}, {"acquisition_costs": "1.001"}):
            with self.subTest(values=values), self.assertRaises(BidBoardError):
                self.assumptions(**values)

    def test_opening_includes_start_but_current_begins_with_next_bid(self):
        opening = BidLadder(self.assumptions(starting_hammer="975", fixed_increment="100"))
        current = BidLadder(self.assumptions(starting_hammer="975", starting_basis="current", fixed_increment="100"))
        self.assertEqual(opening.at(0), Decimal(975))
        self.assertEqual(current.at(0), Decimal(1075))
        self.assertEqual(current.at(1), Decimal(1175))

    def test_tier_boundary_and_one_more_bid(self):
        assumptions = self.assumptions(starting_hammer="975", increment_mode="tiers", tiers=[{"up_to": "1000", "increment": "50"}, {"up_to": None, "increment": "100"}])
        ladder = BidLadder(assumptions)
        self.assertEqual([ladder.at(i) for i in range(4)], list(map(Decimal, (975, 1000, 1100, 1200))))
        self.assertEqual(ceiling(ladder, Decimal("1099.99"), assumptions), Decimal(1000))
        self.assertEqual(detail_for(Decimal(975), Decimal(1500), assumptions, ladder)["one_more_bid"]["hammer_increment"], "25.00")
        self.assertEqual(detail_for(Decimal(1000), Decimal(1500), assumptions, ladder)["one_more_bid"]["hammer_increment"], "100.00")

    def test_finite_tiers_include_final_boundary_without_extrapolating(self):
        assumptions = self.assumptions(starting_hammer="975", increment_mode="tiers", tiers=[
            {"up_to": "1000", "increment": "50"}, {"up_to": "1300", "increment": "200"},
        ])
        ladder = BidLadder(assumptions)
        self.assertEqual(ladder.count, 4)
        self.assertEqual([ladder.at(index) for index in range(5)], [Decimal(975), Decimal(1000), Decimal(1200), Decimal(1300), None])
        self.assertEqual(ladder.index_at_or_below(Decimal(1299)), 2)
        self.assertEqual(ladder.index_at_or_below(Decimal(9999)), 3)
        self.assertEqual(ladder.next(Decimal(1200)), Decimal(1300))
        self.assertIsNone(ladder.next(Decimal(1300)))
        self.assertIsNone(ladder.next(Decimal(1400)))
        self.assertEqual(ceiling(ladder, Decimal(5000), assumptions), Decimal(1300))
        last = detail_for(Decimal(1300), Decimal(5000), assumptions, ladder)
        self.assertFalse(last["one_more_bid"]["available"])
        self.assertIsNone(last["one_more_bid"]["bid"])
        self.assertIsNone(last["one_more_bid"]["additional_all_in_cost"])
        self.assertIn("No bid rules", last["one_more_bid"]["reason"])

    def test_finite_tier_opening_and_current_at_or_above_final_boundary(self):
        for start, basis, expected in (("1300", "opening", ["1300.00"]), ("1250", "current", ["1300.00"]),
                                       ("1300", "current", []), ("1300.01", "opening", []), ("1400", "current", [])):
            with self.subTest(start=start, basis=basis):
                assumptions = self.assumptions(starting_hammer=start, starting_basis=basis, increment_mode="tiers",
                                               tiers=[{"up_to": "1300", "increment": "100"}], resale_overrides={"working": "5000"})
                board = build_board(assumptions)
                self.assertEqual([row["bid"] for row in board["rows"]], expected)
                self.assertEqual(board["coverage_limit"], "1300.00")
                self.assertFalse(board["pagination"]["has_next"])
                if not expected:
                    self.assertIsNone(board["selected_bid"])
                    self.assertIsNone(board["detail"])
                    self.assertIn("No available bid", board["empty_reason"])

    def test_finite_coverage_limit_is_not_reported_as_financial_ceiling(self):
        assumptions = self.assumptions(increment_mode="tiers", tiers=[{"up_to": "1300", "increment": "100"}],
                                       minimum_profit="100", resale_overrides={"conservative": "1200", "working": "5000"})
        board = build_board(assumptions)
        picks = {pick["case_key"]: pick for pick in board["shortlist"]}
        conservative, working, optimistic = (picks[key] for key in ("conservative", "working", "optimistic"))
        self.assertEqual(conservative["bid"], "1100.00")
        self.assertFalse(conservative["coverage_limited"])
        self.assertEqual(conservative["label"], "Conservative ceiling")
        self.assertEqual(working["bid"], "1300.00")
        self.assertTrue(working["coverage_limited"])
        self.assertEqual(working["label"], "Working highest supported bid")
        self.assertIn("ceiling is not established", working["reason"])
        self.assertFalse(optimistic["coverage_limited"])
        self.assertTrue(any("Bids above this amount are not evaluated" in notice for notice in board["notices"]))
        target = next(item for item in board["profit_targets"] if item["minimum_profit"] == "100.00")
        self.assertEqual(target["coverage_limited"], {
            "conservative": False, "working": True, "upside_one_third": False,
            "upside_two_thirds": False, "optimistic": False,
        })
        with self.assertRaisesMessage(BidBoardError, "not an available bid"):
            build_board(assumptions, selected_bid="1400")

    def test_finite_ladder_pagination_ends_at_last_supported_bid(self):
        assumptions = self.assumptions(starting_hammer="100", increment_mode="tiers",
                                       tiers=[{"up_to": "950", "increment": "100"}], resale_overrides={"working": "5000"})
        board = build_board(assumptions, page=1)
        self.assertEqual([row["bid"] for row in board["rows"]], ["900.00", "950.00"])
        self.assertEqual(board["pagination"]["row_count"], 10)
        self.assertFalse(board["pagination"]["has_next"])
        self.assertEqual(board["selected_bid"], "950.00")

    def test_open_ended_tiers_and_fixed_ladders_remain_unbounded(self):
        for values in ({"increment_mode": "tiers", "tiers": [{"up_to": "1300", "increment": "100"}, {"up_to": None, "increment": "200"}]},
                       {"increment_mode": "fixed", "tiers": [{"up_to": "1300", "increment": "100"}]}):
            with self.subTest(values=values):
                assumptions = self.assumptions(**values, resale_overrides={"working": "5000"})
                board = build_board(assumptions)
                self.assertIsNone(board["coverage_limit"])
                self.assertGreater(Decimal(board["shortlist"][1]["bid"]), Decimal(1300))
                self.assertFalse(board["shortlist"][1]["coverage_limited"])
                self.assertTrue(board["detail"]["one_more_bid"]["available"])

    def test_ceiling_satisfies_both_and_next_bid_does_not(self):
        for resale in ("2000", "2499.99", "3000", "3999.99"):
            for target, minimum_return in (("500", "20"), ("1000", "0"), ("0", "40")):
                assumptions = self.assumptions(buyer_premium_pct="25", acquisition_costs="200", minimum_profit=target, minimum_return_pct=minimum_return)
                ladder = BidLadder(assumptions)
                bid = ceiling(ladder, Decimal(resale), assumptions)
                if bid is None:
                    self.assertFalse(cash_flow(ladder.at(0), Decimal(resale), assumptions)["qualifies"])
                else:
                    self.assertTrue(cash_flow(bid, Decimal(resale), assumptions)["qualifies"])
                    self.assertFalse(cash_flow(ladder.next(bid), Decimal(resale), assumptions)["qualifies"])

    def test_rounded_return_display_does_not_make_bid_qualify(self):
        assumptions = self.assumptions(starting_hammer="300.01", minimum_return_pct="20")
        detail = detail_for(Decimal("300.01"), Decimal("360.01"), assumptions, BidLadder(assumptions))
        self.assertEqual(detail["return_on_cost_pct"], "20.00")
        self.assertFalse(detail["meets_return"])
        self.assertFalse(detail["qualifies"])

    def test_break_even_is_lowest_cent_even_at_high_commission(self):
        for commission in ("0", "10", "33.33", "99.99"):
            assumptions = self.assumptions(selling_commission_pct=commission, selling_costs="27.31", buyer_premium_pct="25", purchase_tax_pct="8.88")
            result = detail_for(Decimal(1000), Decimal(3000), assumptions, BidLadder(assumptions))
            gross = Decimal(result["break_even_resale"])
            self.assertGreaterEqual(cash_flow(Decimal(1000), gross, assumptions)["net_profit"], 0)
            self.assertLess(cash_flow(Decimal(1000), gross - Decimal("0.01"), assumptions)["net_profit"], 0)

    def test_eight_rows_pagination_exposes_losses_and_conservative_downside(self):
        assumptions = self.assumptions(minimum_profit="500", minimum_return_pct="20", resale_overrides={"conservative": "2000", "working": "3000", "optimistic": "4000"})
        first = build_board(assumptions)
        self.assertEqual(len(first["rows"]), 8)
        self.assertTrue(first["pagination"]["has_next"])
        last = build_board(assumptions, page=first["pagination"]["page_count"] - 1)
        self.assertTrue(any(Decimal(cell["net_profit"]) < 0 for row in last["rows"] for cell in row["cells"]))
        optimistic = next(pick for pick in first["shortlist"] if pick["case_key"] == "optimistic")
        self.assertLess(Decimal(optimistic["conservative_downside"]["net_profit"]), 0)
        self.assertEqual(optimistic["detail"]["bid"], optimistic["conservative_downside"]["bid"])

    def test_missing_evidence_and_missing_start_do_not_use_demo_values(self):
        result = build_board({})
        self.assertFalse(result["rows"])
        self.assertTrue(all(case["resale_hammer"] is None for case in result["cases"]))
        with_start = build_board(self.assumptions())
        self.assertTrue(all(item["bid"] is None for item in with_start["shortlist"]))
        self.assertIsNone(with_start["detail"])

    def test_invalid_inputs_rejected(self):
        for values in ({"fixed_increment": "0"}, {"selling_commission_pct": "100"}, {"minimum_profit": "NaN"}, {"acquisition_costs": "1.001"}, {"starting_hammer": True}, {"purchase_tax_basis": "whatever"},
                       {"tiers": [{"up_to": None, "increment": "100"}, {"up_to": "1000", "increment": "100"}]},
                       {"tiers": [{"up_to": "1000", "increment": "100"}, {"up_to": "1000", "increment": "100"}]}):
            with self.subTest(values=values), self.assertRaises(BidBoardError):
                normalize_assumptions(values)

    def test_selection_focus_and_custom_profit_target(self):
        result = build_board(self.assumptions(minimum_profit="650", resale_overrides={"working": "5000"}), selected_bid="4100", focus_selected=True)
        self.assertEqual(result["selected_bid_index"], 31)
        self.assertEqual(result["pagination"]["page"], 3)
        self.assertIn("4100.00", [row["bid"] for row in result["rows"]])
        self.assertTrue(all("all_in_acquisition" in row for row in result["rows"]))
        self.assertIn("650.00", [target["minimum_profit"] for target in result["profit_targets"]])

    def test_two_upside_stops_split_effective_resale_range_and_calculate_each_cell(self):
        evidence = [
            {"key": "downside", "resale_hammer": "800.00"},
            {"key": "typical", "resale_hammer": "2200.00"},
            {"key": "upside", "resale_hammer": "9900.00"},
        ]
        board = build_board(self.assumptions(), evidence, {"combined_comp_count": 3},
                            selected_bid="1000", selected_case="upside_one_third")
        keys = ["conservative", "working", "upside_one_third", "upside_two_thirds", "optimistic"]
        self.assertEqual([case["key"] for case in board["cases"]], keys)
        self.assertEqual([case["resale_hammer"] for case in board["cases"]],
                         ["800.00", "2200.00", "4766.67", "7333.33", "9900.00"])
        for case, fraction in zip(board["cases"][2:4], ("One-third", "Two-thirds")):
            self.assertEqual(case["origin"], "interpolated")
            self.assertIn(fraction, case["basis"])
            self.assertIn("working and optimistic", case["basis"])
        self.assertEqual(board["selected_case"], "upside_one_third")
        self.assertEqual(board["detail"]["gross_resale_hammer"], "4766.67")
        self.assertEqual(board["detail"]["net_profit"], "3766.67")
        self.assertEqual([cell["case_key"] for cell in board["rows"][0]["cells"]], keys)
        self.assertEqual(board["rows"][0]["cells"][2]["net_profit"], "3766.67")
        self.assertEqual({pick["case_key"]: pick["bid"] for pick in board["shortlist"]}, {
            "conservative": None, "working": "2200.00", "upside_one_third": "4700.00",
            "upside_two_thirds": "7300.00", "optimistic": "9900.00",
        })
        target = next(item for item in board["profit_targets"] if item["minimum_profit"] == "500.00")
        self.assertEqual(target["ceilings"]["upside_one_third"], "4200.00")
        self.assertEqual(target["ceilings"]["upside_two_thirds"], "6800.00")

    def test_upside_stops_use_manual_anchor_override_without_adding_editable_overrides(self):
        board = build_board(self.assumptions(resale_overrides={"working": "3300"}), [
            {"key": "typical", "resale_hammer": "2200.00"},
            {"key": "upside", "resale_hammer": "9900.00"},
        ])
        by_case = {case["key"]: case for case in board["cases"]}
        self.assertEqual(by_case["upside_one_third"]["resale_hammer"], "5500.00")
        self.assertEqual(by_case["upside_two_thirds"]["resale_hammer"], "7700.00")
        self.assertEqual(set(board["assumptions"]["resale_overrides"]), {"conservative", "working", "optimistic"})
        with self.assertRaises(BidBoardError):
            normalize_assumptions({"resale_overrides": {"upside_one_third": "5500"}})

    def test_upside_stops_round_each_fraction_independently_to_cents(self):
        for working, optimistic, expected in (
            ("0.00", "0.01", ["0.00", "0.01"]),
            ("0.01", "0.00", ["0.01", "0.00"]),
            ("1000.00", "1000.02", ["1000.01", "1000.01"]),
        ):
            with self.subTest(working=working, optimistic=optimistic):
                board = build_board({"resale_overrides": {"working": working, "optimistic": optimistic}})
                self.assertEqual([case["resale_hammer"] for case in board["cases"][2:4]], expected)

    def test_upside_stops_keep_missing_equal_and_reversed_anchors_explicit(self):
        for overrides in ({}, {"working": "2200"}, {"optimistic": "9900"}):
            with self.subTest(overrides=overrides):
                board = build_board(self.assumptions(resale_overrides=overrides), selected_case="upside_two_thirds")
                self.assertTrue(all(case["resale_hammer"] is None for case in board["cases"][2:4]))
                self.assertIsNone(board["detail"])
                self.assertTrue(all(pick["bid"] is None for pick in board["shortlist"][2:4]))
        equal = build_board({"resale_overrides": {"working": "2200", "optimistic": "2200"}})
        self.assertEqual([case["resale_hammer"] for case in equal["cases"][2:4]], ["2200.00", "2200.00"])
        reversed_board = build_board({"resale_overrides": {"conservative": "1000", "working": "9900", "optimistic": "2200"}})
        self.assertEqual([case["resale_hammer"] for case in reversed_board["cases"][2:4]], ["7333.33", "4766.67"])
        self.assertTrue(any("not in ascending order" in notice for notice in reversed_board["notices"]))


class BidBoardAPITests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user("board-staff", is_staff=True)
        self.client.force_login(self.staff)
        self.lot = AuctionWatchLot.objects.create(source="test", source_lot_id="bid-board", artist="Artist", title="Print", currency="USD", current_bid="1000", bid_count=1)
        self.url = reverse("auction_lot_bid_board", args=(self.lot.pk,))

    def post(self, **payload):
        return self.client.post(self.url, json.dumps(payload), content_type="application/json")

    def candidate(self, identifier="501", **values):
        return {"id": identifier, "provider": "LiveArt", "category_id": "2", "credible": True, "status": "sold", "hammer_usd": "4000.00", "artist": "Artist", "title": "Print", **values}

    def save_research(self, candidates=None):
        session = self.client.session
        session[f"liveart_research_{self.lot.pk}"] = {"research_id": "session-proof", "candidates": candidates or [self.candidate()], "selected_ids": ["501"], "retrieved_at": timezone.now().isoformat(), "data_units_spent": 1.5, "search_category": {"id": "2", "label": "Prints & Multiples"}}
        session.save()

    def zar_conversion(self):
        return {"source_currency": "ZAR", "source_amount": "19000.00", "usd_amount": "1064.00", "rate": "0.056", "rate_date": "2026-10-16", "provider": "Frankfurter"}

    def use_zar_lot(self, bid_count=0):
        self.lot.currency = "ZAR"
        self.lot.current_bid = Decimal("19000")
        self.lot.bid_count = bid_count
        self.lot.save(update_fields=["currency", "current_bid", "bid_count"])

    def test_staff_and_csrf_required(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        ordinary = get_user_model().objects.create_user("ordinary")
        self.client.force_login(ordinary)
        self.assertEqual(self.client.get(self.url).status_code, 302)
        guarded = Client(enforce_csrf_checks=True)
        guarded.force_login(self.staff)
        self.assertEqual(guarded.post(self.url, "{}", content_type="application/json").status_code, 403)

    @patch("secondstateapp.calendar_views._research_liveart_lot")
    def test_get_and_preview_do_not_search_or_persist(self, paid_lookup):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["analysis"]["assumptions"]["starting_hammer"], "1000.00")
        self.assertEqual(response.json()["analysis"]["rows"][0]["bid"], "1100.00")
        preview = self.post(assumptions={"resale_overrides": {"working": "3000"}})
        self.assertEqual(preview.status_code, 200)
        self.assertFalse(AuctionBidBoardAnalysis.objects.exists())
        self.assertFalse(LiveArtResaleAnalysis.objects.exists())
        paid_lookup.assert_not_called()

    def test_save_reloads_assumptions_selections_and_trusted_provenance(self):
        self.save_research()
        response = self.post(action="save", research_id="session-proof", selected_ids=["501"], assumptions={"minimum_profit": "650", "purchase_tax_pct": "8.5"}, selected_case="optimistic")
        self.assertEqual(response.status_code, 200, response.content)
        board = response.json()["analysis"]
        self.assertTrue(board["saved"])
        self.assertEqual(board["source_summary"]["combined_comp_count"], 1)
        self.assertEqual(board["cases"][1]["resale_hammer"], "4000.00")
        self.assertEqual(LiveArtResaleAnalysis.objects.get(lot=self.lot).selected_ids, ["501"])
        stored = AuctionBidBoardAnalysis.objects.get(lot=self.lot)
        self.assertEqual(stored.evidence_snapshot["selected_records"][0]["hammer_usd"], "4000.00")
        loaded = self.client.get(self.url).json()["analysis"]
        self.assertEqual(loaded["assumptions"]["minimum_profit"], "650.00")
        self.assertEqual(loaded["selected_case"], "optimistic")
        self.assertEqual(loaded["selected_ids"], ["501"])

    def test_three_decimal_tax_rate_survives_save_and_reload(self):
        response = self.post(action="save", selected_bid="1100", assumptions={"purchase_tax_pct": "8.875", "purchase_tax_basis": "hammer_premium", "resale_overrides": {"working": "3000"}})
        self.assertEqual(response.status_code, 200, response.content)
        stored = AuctionBidBoardAnalysis.objects.get(lot=self.lot)
        self.assertEqual(stored.assumptions["purchase_tax_pct"], "8.875")
        self.assertEqual(stored.analysis["assumptions"]["purchase_tax_pct"], "8.875")
        loaded = self.client.get(self.url).json()["analysis"]
        self.assertEqual(loaded["assumptions"]["purchase_tax_pct"], "8.875")
        self.assertEqual(loaded["assumptions"]["purchase_tax_basis"], "hammer_premium")
        self.assertEqual(loaded["detail"]["purchase_tax"], "122.03")

    def test_interpolated_cell_selection_survives_save_and_reload(self):
        for selected_case, expected_resale in (
            ("upside_one_third", "4766.67"), ("upside_two_thirds", "7333.33"),
        ):
            with self.subTest(selected_case=selected_case):
                response = self.post(
                    action="save", selected_case=selected_case, selected_bid="1400",
                    assumptions={"resale_overrides": {"working": "2200", "optimistic": "9900"}},
                )
                self.assertEqual(response.status_code, 200, response.content)
                stored = AuctionBidBoardAnalysis.objects.get(lot=self.lot)
                loaded = self.client.get(self.url).json()["analysis"]
                for board in (response.json()["analysis"], stored.analysis, loaded):
                    self.assertEqual(board["selected_case"], selected_case)
                    self.assertEqual(board["selected_bid"], "1400.00")
                    self.assertEqual(board["detail"]["gross_resale_hammer"], expected_resale)
                    self.assertEqual(len(board["cases"]), 5)
                self.assertEqual(response.json()["saved_board"]["selected_case"], selected_case)
                self.assertEqual(set(stored.assumptions["resale_overrides"]), {"conservative", "working", "optimistic"})

    def test_finite_tiers_save_reload_and_keep_coverage_warning(self):
        self.save_research()
        response = self.post(action="save", research_id="session-proof", selected_ids=["501"], selected_bid="1200",
                             assumptions={"increment_mode": "tiers", "tiers": [{"up_to": "1200", "increment": "100"}]})
        self.assertEqual(response.status_code, 200, response.content)
        loaded = self.client.get(self.url).json()["analysis"]
        stored = AuctionBidBoardAnalysis.objects.get(lot=self.lot)
        for board in (response.json()["analysis"], loaded, stored.analysis):
            with self.subTest(source=board.get("saved")):
                self.assertEqual(board["assumptions"]["tiers"], [{"up_to": "1200.00", "increment": "100.00"}])
                self.assertEqual(board["coverage_limit"], "1200.00")
                self.assertEqual(board["selected_bid"], "1200.00")
                self.assertTrue(board["shortlist"][1]["coverage_limited"])
                self.assertFalse(board["detail"]["one_more_bid"]["available"])
                self.assertIsNone(board["detail"]["one_more_bid"]["bid"])

    def test_changed_finite_ladder_with_no_next_bid_clears_previous_selection(self):
        response = self.post(action="save", assumptions={"resale_overrides": {"working": "4000"}}, selected_bid="1500")
        self.assertEqual(response.status_code, 200, response.content)
        response = self.post(assumptions={"increment_mode": "tiers", "starting_hammer": "1200", "starting_basis": "current",
                                          "tiers": [{"up_to": "1200", "increment": "100"}]})
        self.assertEqual(response.status_code, 200, response.content)
        board = response.json()["analysis"]
        self.assertEqual(board["rows"], [])
        self.assertIsNone(board["selected_bid"])
        self.assertIn("No available bid", board["empty_reason"])
        self.assertEqual(AuctionBidBoardAnalysis.objects.get(lot=self.lot).analysis["selected_bid"], "1500.00")

    def test_updated_workbench_selection_is_used_instead_of_stale_board_snapshot(self):
        self.save_research()
        self.assertEqual(self.post(action="save", research_id="session-proof", selected_ids=["501"]).status_code, 200)
        saved = LiveArtResaleAnalysis.objects.get(lot=self.lot)
        saved.selected_ids = []
        saved.save(update_fields=["selected_ids"])
        loaded = self.client.get(self.url).json()["analysis"]
        self.assertEqual(loaded["selected_ids"], [])
        self.assertEqual(loaded["source_summary"]["combined_comp_count"], 0)
        self.assertTrue(loaded["evidence_changed_since_save"])

    def test_artprice_with_no_positive_bid_supports_workbench_and_board_selections(self):
        source = AuctionMaxBidAnalysis.objects.create(
            lot=self.lot, source_filename="legacy.html", currency="USD", resale_method="median",
            expected_resale_hammer="150.00", net_resale_proceeds="150.00", inbound_shipping="200.00",
            target_profit="100.00", seller_commission_pct="0.00", outbound_shipping="0.00",
            other_resale_costs="0.00", premium_min=23, premium_max=35, sold_records_count=2,
            comparables=[
                {"provider_id": "22", "lot_number": "22", "hammer_price": "100.00"},
                {"provider_id": "23", "lot_number": "23", "hammer_price": "200.00"},
            ],
            bid_rows=[],
        )
        workbench_url = reverse("auction_lot_liveart_analysis", args=(self.lot.pk,))
        workbench = self.client.get(workbench_url).json()["analysis"]
        self.assertEqual(workbench["selected_ids"], ["artprice:22", "artprice:23"])
        self.assertTrue(all(candidate["selectable"] for candidate in workbench["candidates"]))

        opened = self.client.get(self.url).json()["analysis"]
        self.assertEqual(opened["selected_ids"], workbench["selected_ids"])
        self.assertEqual(opened["cases"][1]["resale_hammer"], "150.00")
        self.assertIsNone(opened["shortlist"][1]["bid"])
        self.assertTrue(opened["rows"])
        self.assertFalse(opened["detail"]["qualifies"])

        cleared = self.client.post(
            workbench_url, json.dumps({"action": "save", "selected_ids": []}), content_type="application/json",
        )
        self.assertEqual(cleared.status_code, 200, cleared.content)
        self.assertEqual(cleared.json()["analysis"]["selected_ids"], [])
        self.assertEqual(len(cleared.json()["analysis"]["candidates"]), 2)
        self.assertEqual(self.client.get(self.url).json()["analysis"]["selected_ids"], [])

        selected = self.post(action="save", selected_ids=["artprice:23"])
        self.assertEqual(selected.status_code, 200, selected.content)
        self.assertEqual(selected.json()["analysis"]["cases"][1]["resale_hammer"], "200.00")
        self.assertFalse(selected.json()["saved_board"]["qualifies"])
        self.assertIsNone(selected.json()["saved_board"]["qualifying_bid"])
        reopened = self.client.get(workbench_url).json()["analysis"]
        self.assertEqual(reopened["selected_ids"], ["artprice:23"])
        self.assertEqual(len(reopened["candidates"]), 2)
        source.refresh_from_db()
        self.assertEqual(source.sold_records_count, 2)
        self.assertEqual(source.bid_rows, [])

    def test_forged_comp_values_and_stale_session_rejected(self):
        self.save_research()
        forged = self.post(research_id="session-proof", selected_ids=["forged"], candidates=[self.candidate("forged", hammer_usd="999999")])
        self.assertEqual(forged.status_code, 400)
        stale = self.post(research_id="replaced", selected_ids=["501"])
        self.assertEqual(stale.status_code, 409)
        changed_value = self.post(research_id="session-proof", selected_ids=["501"], candidates=[self.candidate(hammer_usd="999999")])
        self.assertEqual(changed_value.json()["analysis"]["cases"][1]["resale_hammer"], "4000.00")

    def test_equivalent_count_evidence_change_is_identified(self):
        self.save_research([self.candidate(), self.candidate("502", hammer_usd="6000.00")])
        self.assertEqual(self.post(action="save", research_id="session-proof", selected_ids=["501"]).status_code, 200)
        self.assertFalse(self.client.get(self.url).json()["analysis"]["evidence_changed_since_save"])
        saved = LiveArtResaleAnalysis.objects.get(lot=self.lot)
        saved.selected_ids = ["502"]
        saved.save(update_fields=["selected_ids"])
        result = self.client.get(self.url).json()["analysis"]
        self.assertTrue(result["evidence_changed_since_save"])
        self.assertEqual(result["cases"][1]["resale_hammer"], "6000.00")

    def test_category_eligibility_deduplication_and_selection_limit(self):
        self.save_research([self.candidate(), self.candidate(), self.candidate("502", category_id="1"), self.candidate("503", credible=False, artist="Other Artist")])
        duplicate = self.post(research_id="session-proof", selected_ids=["501", "501"])
        self.assertEqual(duplicate.json()["analysis"]["source_summary"]["combined_comp_count"], 1)
        self.assertEqual(self.post(research_id="session-proof", selected_ids=["502"]).status_code, 400)
        self.assertEqual(self.post(research_id="session-proof", selected_ids=["503"]).status_code, 400)
        self.assertEqual(self.post(research_id="session-proof", selected_ids=[str(i) for i in range(26)]).status_code, 400)

    def test_manual_review_sale_from_older_research_can_enter_bid_board(self):
        self.save_research([self.candidate(
            "503", credible=False, manual_selectable=False, title="Older print title",
            exclusion_reasons=["Related work has no matching category or specific medium"],
        )])
        response = self.post(action="save", research_id="session-proof", selected_ids=["503"])
        self.assertEqual(response.status_code, 200, response.content)
        board = response.json()["analysis"]
        self.assertEqual(board["selected_ids"], ["503"])
        self.assertEqual(board["cases"][1]["resale_hammer"], "4000.00")
        stored = LiveArtResaleAnalysis.objects.get(lot=self.lot)
        self.assertEqual(stored.selected_ids, ["503"])
        self.assertTrue(stored.candidates[0]["manual_selectable"])

    @patch("secondstateapp.bid_board_views.convert_to_usd")
    def test_non_usd_source_hammer_is_converted_with_opening_or_current_basis(self, convert):
        convert.return_value = self.zar_conversion()
        for bid_count, basis, first_bid in ((0, "opening", "1064.00"), (2, "current", "1164.00"), (None, "current", "1164.00")):
            with self.subTest(bid_count=bid_count):
                self.use_zar_lot(bid_count)
                result = self.client.get(self.url).json()["analysis"]
                self.assertEqual(result["assumptions"]["starting_hammer"], "1064.00")
                self.assertEqual(result["assumptions"]["starting_basis"], basis)
                self.assertEqual(result["rows"][0]["bid"], first_bid)
                self.assertEqual(result["source_current_hammer"], "1064.00")
                self.assertEqual(result["source_hammer_conversion"], self.zar_conversion())
                notices = " ".join(result["notices"])
                for attribution in ("ZAR", "Frankfurter", "2026-10-16"):
                    self.assertIn(attribution, notices)

    @patch("secondstateapp.currency.requests.get")
    def test_usd_source_hammer_does_not_fetch_rate(self, rate_request):
        result = self.client.get(self.url).json()["analysis"]
        self.assertEqual(result["assumptions"]["starting_hammer"], "1000.00")
        self.assertEqual(result["source_current_hammer"], "1000.00")
        self.assertNotIn("source_hammer_conversion", result)
        rate_request.assert_not_called()

    @patch("secondstateapp.bid_board_views.convert_to_usd", return_value=None)
    def test_unavailable_non_usd_conversion_leaves_new_board_empty(self, convert):
        self.lot.currency = "GBP"
        self.lot.save(update_fields=["currency"])
        result = self.client.get(self.url).json()["analysis"]
        self.assertIsNone(result["assumptions"]["starting_hammer"])
        self.assertFalse(result["rows"])
        self.assertNotIn("source_current_hammer", result)
        self.assertNotIn("source_hammer_conversion", result)
        self.assertTrue(any("USD conversion is unavailable" in notice for notice in result["notices"]))
        convert.assert_called_once()

    @patch("secondstateapp.currency.requests.get")
    def test_missing_or_zero_source_bid_does_not_convert_estimate(self, rate_request):
        self.use_zar_lot()
        self.lot.estimate_low = Decimal("20000")
        for current_bid in (None, Decimal("0")):
            with self.subTest(current_bid=current_bid):
                self.lot.current_bid = current_bid
                self.lot.save(update_fields=["current_bid", "estimate_low"])
                result = self.client.get(self.url).json()["analysis"]
                self.assertIsNone(result["assumptions"]["starting_hammer"])
                self.assertEqual(result["rows"], [])
                self.assertNotIn("source_current_hammer", result)
                self.assertNotIn("source_hammer_conversion", result)
        rate_request.assert_not_called()

    @patch("secondstateapp.bid_board_views.convert_to_usd")
    def test_converted_source_preserves_saved_and_explicit_starting_hammers(self, convert):
        self.use_zar_lot()
        convert.return_value = self.zar_conversion()
        response = self.post(action="save", assumptions={"starting_hammer": "900"})
        self.assertEqual(response.status_code, 200, response.content)
        loaded = self.client.get(self.url).json()["analysis"]
        self.assertEqual(loaded["assumptions"]["starting_hammer"], "900.00")
        self.assertEqual(loaded["source_current_hammer"], "1064.00")
        self.assertTrue(any("latest synced source" in notice for notice in loaded["notices"]))
        for supplied, expected in (("1500", "1500.00"), (None, None)):
            with self.subTest(supplied=supplied):
                result = self.post(assumptions={"starting_hammer": supplied}).json()["analysis"]
                self.assertEqual(result["assumptions"]["starting_hammer"], expected)
        self.assertEqual(AuctionBidBoardAnalysis.objects.get(lot=self.lot).assumptions["starting_hammer"], "900.00")

    @patch("secondstateapp.bid_board_views.convert_to_usd")
    def test_legacy_empty_start_is_backfilled_from_converted_source_on_get(self, convert):
        convert.return_value = None
        self.lot.current_bid = None
        self.lot.save(update_fields=["current_bid"])
        self.assertEqual(self.post(action="save").status_code, 200)
        stored = AuctionBidBoardAnalysis.objects.get(lot=self.lot)
        stored.analysis.pop("usd_normalization_version", None)
        stored.save(update_fields=["analysis"])
        self.use_zar_lot()
        convert.return_value = self.zar_conversion()
        result = self.client.get(self.url).json()["analysis"]
        self.assertEqual(result["assumptions"]["starting_hammer"], "1064.00")
        self.assertEqual(result["assumptions"]["starting_basis"], "opening")
        self.assertEqual(result["rows"][0]["bid"], "1064.00")
        self.assertIsNone(AuctionBidBoardAnalysis.objects.get(lot=self.lot).assumptions["starting_hammer"])

    def test_newly_saved_explicit_empty_usd_start_stays_empty(self):
        response = self.post(action="save", assumptions={"starting_hammer": None})
        self.assertEqual(response.status_code, 200, response.content)
        result = self.client.get(self.url).json()["analysis"]
        self.assertIsNone(result["assumptions"]["starting_hammer"])
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["source_current_hammer"], "1000.00")

    @patch("secondstateapp.bid_board_views.convert_to_usd")
    def test_newly_saved_explicit_empty_non_usd_start_stays_empty(self, convert):
        self.use_zar_lot()
        convert.return_value = self.zar_conversion()
        response = self.post(action="save", assumptions={"starting_hammer": None})
        self.assertEqual(response.status_code, 200, response.content)
        result = self.client.get(self.url).json()["analysis"]
        self.assertIsNone(result["assumptions"]["starting_hammer"])
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["source_current_hammer"], "1064.00")

    def test_legacy_saved_empty_usd_start_stays_empty(self):
        response = self.post(action="save", assumptions={"starting_hammer": None})
        self.assertEqual(response.status_code, 200, response.content)
        stored = AuctionBidBoardAnalysis.objects.get(lot=self.lot)
        stored.analysis.pop("usd_normalization_version", None)
        stored.save(update_fields=["analysis"])
        result = self.client.get(self.url).json()["analysis"]
        self.assertIsNone(result["assumptions"]["starting_hammer"])
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["source_current_hammer"], "1000.00")

    @patch("secondstateapp.bid_board_views.convert_to_usd")
    def test_saved_snapshot_retains_conversion_without_refreshing_rate(self, convert):
        self.use_zar_lot()
        convert.return_value = self.zar_conversion()
        response = self.post(action="save")
        self.assertEqual(response.status_code, 200, response.content)
        stored = AuctionBidBoardAnalysis.objects.get(lot=self.lot)
        self.assertEqual(stored.analysis["source_hammer_conversion"], self.zar_conversion())
        convert.reset_mock()
        convert.return_value = None
        saved_url = reverse("auction_lot_saved_bid_board", args=(self.lot.pk,))
        snapshot = self.client.get(saved_url).json()["board"]
        self.assertEqual(snapshot["analysis"]["source_hammer_conversion"], self.zar_conversion())
        self.assertEqual(snapshot["assumptions"]["starting_hammer"], "1064.00")
        convert.assert_not_called()

    def test_euro_lot_retains_resale_cases_until_usd_start_is_entered(self):
        self.lot.currency = "EUR"
        self.lot.current_bid = None
        self.lot.save(update_fields=["currency", "current_bid"])
        candidates = [self.candidate(str(501 + index), hammer_usd=str(2000 + 100 * index)) for index in range(12)]
        self.save_research(candidates)
        evidence = {"research_id": "session-proof", "selected_ids": [item["id"] for item in candidates]}
        result = self.post(**evidence).json()["analysis"]
        self.assertEqual(result["source_summary"]["combined_comp_count"], 12)
        self.assertEqual([case["resale_hammer"] for case in result["cases"]],
                         ["1600.00", "2550.00", "2836.67", "3123.33", "3410.00"])
        self.assertEqual([case["origin"] for case in result["cases"]],
                         ["evidence", "evidence", "interpolated", "interpolated", "evidence"])
        self.assertIsNone(result["assumptions"]["starting_hammer"])
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["shortlist"], [])

        preview = self.post(**evidence, assumptions={"starting_hammer": "1000"}).json()["analysis"]
        self.assertEqual(preview["rows"][0]["bid"], "1000.00")
        self.assertEqual(len(preview["rows"]), 8)
        self.assertEqual(preview["cases"], result["cases"])
        cleared = self.post(**evidence, assumptions={"starting_hammer": None}).json()["analysis"]
        self.assertEqual(cleared["rows"], [])
        self.assertEqual(cleared["cases"], result["cases"])
        self.assertFalse(AuctionBidBoardAnalysis.objects.exists())

    def test_new_source_bid_warns_without_overwriting_saved_assumptions(self):
        response = self.post(action="save", assumptions={"starting_hammer": "900"})
        result = response.json()["analysis"]
        self.assertEqual(result["assumptions"]["starting_hammer"], "900.00")
        self.assertEqual(result["source_current_hammer"], "1000.00")
        self.assertTrue(any("latest synced source" in notice for notice in result["notices"]))
        self.lot.currency = "GBP"
        self.lot.save(update_fields=["currency"])
        with patch("secondstateapp.bid_board_views.convert_to_usd", return_value=None):
            result = self.client.get(self.url).json()["analysis"]
        self.assertEqual(result["assumptions"]["starting_hammer"], "900.00")
        self.assertNotIn("source_current_hammer", result)
