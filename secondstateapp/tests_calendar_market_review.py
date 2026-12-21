import json
import os
from datetime import date, datetime, time, timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import AuctionLotMarketReview, AuctionWatchLot
from .tests_calendar import CALENDAR_ZONE, watch_lot


KEY = "test-market-review-key"


def sold_sources(artist):
    return [
        {"label": "Realized print price", "url": f"https://example.org/archive/{n}",
         "sold_result": {
             "artist": artist, "work": "Untitled landscape", "medium": "Etching",
             "house": "Example Auctions", "location": "New York, USA", "lot": str(n),
             "date": f"202{n}-05-08", "price": "225.50", "currency": "USD",
             "basis": "hammer", "target_market": n == 1, "match": "comparable",
             "comparison": "Same signed series, a smaller sheet with wider margins.",
         }} for n in (1, 2)
    ]


@patch.dict(os.environ, {"CATALOG_API_KEY": KEY})
class CalendarMarketReviewTests(TestCase):
    def setUp(self):
        self.endpoint = reverse("calendar_market_review")
        self.today = date(2026, 11, 20)
        self.start = datetime.combine(self.today, time.min, tzinfo=CALENDAR_ZONE)
        self.clock = self.enterContext(patch("django.utils.timezone.now", return_value=self.start + timedelta(hours=12)))
        self.lot = watch_lot(source="Whyte's", source_lot_id="ie-1", event_at=self.start,
                             location="Dublin, Ireland", artist="Rufino Tamayo", artist_watchlist_name="Rufino Tamayo")

    def get(self, **params):
        return self.client.get(self.endpoint, params, HTTP_X_API_KEY=KEY)

    def plan(self, lot=None, status="mismatch"):
        row = self.get(ids=str((lot or self.lot).pk)).json()["lots"][0]
        result = {key: row[key] for key in ("id", "fingerprint", "revision")}
        result.update(status=status, reason="Venue's regional buyer base and recent sales of comparable editions.")
        if status == "mismatch":
            result.update(sale_market="Regional Irish art auctions", stronger_market="New York Latin American prints",
                          sources=[{"label": "Current catalog", "url": "https://example.com/catalog/1"},
                                   {"label": "Resale auction house · Example Auctions · New York, USA",
                                    "url": "https://example.com/results/5"}])
            result["sources"][0]["artist_signature"] = {"artist": "Rufino Tamayo", "observation": "Signed in pencil at lower right."}
            result["sources"].extend(sold_sources("Rufino Tamayo"))
        return result

    def post(self, *reviews):
        return self.client.post(self.endpoint, json.dumps({"reviews": reviews}),
                                content_type="application/json", HTTP_X_API_KEY=KEY)

    def day_row(self):
        rows = self.client.get(reverse("auction_calendar_day_lots"), {"day": self.today.isoformat()}).json()["lots"]
        return next(row for row in rows if row["id"] == self.lot.pk)

    def login_staff(self):
        self.client.force_login(get_user_model().objects.create_user("market-staff", is_staff=True))

    def test_rossini_engraver_credit_agrees_on_the_calendar_and_market_review(self):
        self.login_staff()
        self.lot = watch_lot(source="Drouot", source_lot_id="35858577", event_at=self.start,
                             auction_house="Rossini", artist="Sorlier, after Bernard Buffet",
                             artist_watchlist_name="", title="Affiche en lithographie")
        row = self.get(ids=str(self.lot.pk)).json()["lots"][0]
        self.assertEqual(row["attribution_label"], "After")
        self.assertEqual(self.post(self.plan(status="clear")).status_code, 200)
        cards = self.client.get(reverse("auction_calendar_random_lots"),
                                {"day": self.today.isoformat()}).json()["lots"]
        card = next(card for card in cards if card["id"] == self.lot.pk)
        self.assertEqual(card["attribution_label"], "After")
        self.assertEqual(card["market_review_status"], "clear")

    def test_full_recheck_enumerates_all_sources_and_can_correct_an_ended_sale(self):
        first = watch_lot(source="Other source", source_lot_id="ended", event_at=self.start + timedelta(days=1))
        next_lot = watch_lot(source_lot_id="later", event_at=self.start + timedelta(days=4))
        watch_lot(source_lot_id="superseded", event_at=first.event_at, superseded_by=first)
        watch_lot(source_lot_id="undated", event_at=None)
        self.assertEqual(self.post(self.plan(first)).status_code, 200)
        self.clock.return_value = self.start + timedelta(days=3, hours=1)

        origin = "2026-11-21"
        first_page = self.get(mode="census", start=origin, page_size=1).json()
        self.assertEqual([item["id"] for item in first_page["lots"]], [first.pk])
        second_page = self.get(mode="census", start=origin, page_size=1, cursor=first_page["next_cursor"]).json()
        self.assertEqual([item["id"] for item in second_page["lots"]], [next_lot.pk])
        self.assertIsNone(second_page["next_cursor"])
        self.assertEqual(self.get(mode="census", start="2026-11-20").status_code, 400)
        self.assertTrue(self.get(ids=str(first.pk), recheck_from=origin).json()["lots"][0]["eligible"])
        self.assertFalse(self.get(ids=str(self.lot.pk), recheck_from=origin).json()["lots"][0]["eligible"])
        plan = self.plan(first, status="clear")
        self.assertEqual(self.post(plan).status_code, 409)
        path = f"{self.endpoint}?recheck_from={origin}"
        response = self.client.post(path, {"reviews": [plan]}, content_type="application/json", HTTP_X_API_KEY=KEY)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.get(ids=str(first.pk)).json()["lots"][0]["review"]["status"], "clear")
        excluded = self.client.post(path, {"reviews": [self.plan()]}, content_type="application/json", HTTP_X_API_KEY=KEY)
        self.assertEqual(excluded.status_code, 409)

    def test_signature_evidence_controls_calendar_visibility_and_reopens_legacy_flags(self):
        self.login_staff()
        self.lot.event_at = self.start + timedelta(days=1)
        self.lot.save(update_fields=["event_at"])
        day = self.lot.event_at.date().isoformat()
        def finding():
            return self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"][0]
        plan = self.plan()
        del plan["sources"][0]["artist_signature"]
        self.assertEqual(self.post(plan).status_code, 409)
        plan["sources"][0]["artist_signature"] = {"artist": "Rufino Tamayo", "observation": " "}
        self.assertEqual(self.post(plan).status_code, 400)
        plan["sources"][0]["artist_signature"]["observation"] = "Lot photograph shows the artist’s pencil signature in the margin."
        self.assertEqual(self.post(plan).status_code, 200)
        self.assertEqual(finding()["market_mismatch"]["sources"], plan["sources"])
        del plan["sources"][0]["artist_signature"]
        AuctionLotMarketReview.objects.filter(lot=self.lot).update(sources=plan["sources"])
        self.assertIsNone(finding()["market_mismatch"])
        self.assertEqual(finding()["market_review_status"], "unreviewed")
        self.assertFalse(self.get(ids=str(self.lot.pk)).json()["lots"][0]["review"]["current"])
        self.assertEqual([lot["id"] for lot in self.get().json()["lots"]], [self.lot.pk])
        self.assertEqual(self.post(self.plan(status="clear")).status_code, 200)
        self.assertEqual(finding()["market_review_status"], "clear")

    def test_named_resale_house_required_from_recheck_start_and_older_flags_return_for_research(self):
        self.login_staff()
        prior = self.plan()
        prior["sources"][1]["label"] = "Regional prints fair"
        self.assertEqual(self.post(prior).status_code, 200)
        self.assertEqual(self.day_row()["market_mismatch"]["resale_auction_houses"], [])

        next_lot = watch_lot(source_lot_id="nov-21", event_at=self.start + timedelta(days=1))
        plan = self.plan(next_lot)
        citation = plan["sources"][1]
        for label in ("Nice, France", "Resale auction house · · Nice, France",
                      "Resale auction house · Example Auctions · France"):
            with self.subTest(label=label):
                citation["label"] = label
                self.assertEqual(self.post(plan).status_code, 409)
        citation["label"] = "Resale auction house · Example Auctions · Nice, France"
        self.assertEqual(self.post(plan).status_code, 200)
        day = {"day": "2026-11-21"}
        day_url = reverse("auction_calendar_day_lots")
        finding = self.client.get(day_url, day).json()["lots"][0]["market_mismatch"]
        self.assertEqual(finding["resale_auction_houses"], [
            {"name": "Example Auctions", "location": "Nice, France", "url": citation["url"]},
        ])
        self.assertEqual(finding["sources"], plan["sources"])
        self.assertEqual(self.get().json()["pending_count"], 0)

        citation["label"] = "Regional prints fair"
        AuctionLotMarketReview.objects.filter(lot=next_lot).update(sources=plan["sources"])
        self.assertIsNone(self.client.get(day_url, day).json()["lots"][0]["market_mismatch"])
        pending = self.get().json()
        self.assertEqual([r["id"] for r in pending["lots"]], [next_lot.pk])
        self.assertEqual(pending["oldest_pending_day_count"], 1)
        inspection = self.get(ids=str(next_lot.pk), recheck_from="2026-11-21").json()["lots"][0]
        self.assertEqual(inspection["review"]["status"], "mismatch")
        self.assertFalse(inspection["review"]["current"])

    def test_reject_unsubstantiated_flags_and_reopen_legacy_market_cards(self):
        self.login_staff()
        plan = self.plan()
        for count in (2, 3):
            self.assertEqual(self.post({**plan, "sources": plan["sources"][:count]}).status_code, 409)
        self.assertEqual(self.post(plan).status_code, 200)
        self.assertEqual(self.day_row()["market_mismatch"]["sources"][-1], plan["sources"][-1])
        # Old cultural referrals remain inspectable, but are neither counted nor shown.
        AuctionLotMarketReview.objects.filter(lot=self.lot).update(sources=plan["sources"][:2])
        self.assertIsNone(self.day_row()["market_mismatch"])
        saved = self.get(ids=self.lot.pk).json()["lots"][0]["review"]
        self.assertEqual(saved["status"], "mismatch")
        self.assertFalse(saved["current"])
        self.assertEqual(self.get().json()["pending_count"], 1)

    def test_result_fields_identity_geography_dates_and_syndicated_results(self):
        for change, expected in [
            ({"date": "2026-11-20"}, 409), ({"date": "2026-02-30"}, 400),
            ({"target_market": False}, 409), ({"target_market": 1}, 400),
            ({"price": "0.00"}, 400), ({"price": "-12"}, 400), ({"basis": "estimate"}, 400),
            ({"match": "similar artist"}, 400), ({"artist": "Namesake"}, 409),
            ({"comparison": ""}, 400), ({"currency": "$"}, 400),
            ({"date": "2022-05-08", "lot": "Lot 002", "house": "EXAMPLE AUCTIONS"}, 409),
        ]:
            with self.subTest(change=change):
                plan = self.plan()
                plan["sources"][2]["sold_result"].update(change)
                self.assertEqual(self.post(plan).status_code, expected)
        self.assertFalse(AuctionLotMarketReview.objects.exists())

    def test_documented_prewar_exception_still_requires_sales(self):
        plan = self.plan()
        source = plan["sources"][0]
        del source["artist_signature"]
        source["historical_exception"] = {
            "artist": "Rufino Tamayo", "year": 1960,
            "observation": "The edition catalogue identifies the original unsigned issue on this paper.",
        }
        self.assertEqual(self.post(plan).status_code, 400)
        source["historical_exception"]["year"] = 1935
        self.assertEqual(self.post({**plan, "sources": plan["sources"][:-1]}).status_code, 409)
        self.assertEqual(self.post(plan).status_code, 200)

    def test_api_requires_key_and_prioritizes_upcoming_lots_from_all_sources(self):
        self.login_staff()
        self.assertEqual(self.client.get(self.endpoint).status_code, 401)
        self.assertEqual(self.client.post(self.endpoint).status_code, 401)
        inactive = watch_lot(source_lot_id="inactive", event_at=self.start + timedelta(days=200), active=False)
        for name, values in (
            ("yesterday", {"event_at": self.start - timedelta(seconds=1)}),
            ("undated", {"event_at": None}),
            ("replaced", {"event_at": self.start, "superseded_by": self.lot}),
        ):
            watch_lot(source_lot_id=name, **values)
        response = self.get(limit=1)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response.headers["Cache-Control"])
        page = response.json()
        self.assertEqual((page["pending_count"], page["eligible_count"]), (2, 2))
        self.assertEqual((page["upcoming_pending_count"], page["archive_pending_count"]), (2, 0))
        self.assertEqual((page["oldest_pending_day"], page["oldest_pending_day_count"]), (self.today.isoformat(), 1))
        self.assertEqual([row["id"] for row in page["lots"]], [self.lot.pk])
        self.assertEqual((page["lots"][0]["source"], page["lots"][0]["sale_country"]), ("Whyte's", "IE"))
        self.assertEqual(self.post(self.plan(status="clear")).status_code, 200)
        self.assertEqual([row["id"] for row in self.get(limit=1).json()["lots"]], [inactive.pk])
        self.assertIsNone(self.day_row()["market_mismatch"])
        self.assertEqual(self.day_row()["market_review_status"], "clear")

    def test_launch_floor_and_rolling_local_midnight_keep_prior_findings_inspectable(self):
        prelaunch = watch_lot(source_lot_id="prelaunch", event_at=self.start - timedelta(seconds=1), is_all_day=True)
        next_day = watch_lot(source_lot_id="next-day", event_at=self.start + timedelta(days=1))
        self.clock.return_value = self.start - timedelta(seconds=1)
        self.assertEqual([row["id"] for row in self.get().json()["lots"]], [self.lot.pk, next_day.pk])
        self.assertEqual(self.post(self.plan(prelaunch)).status_code, 409)
        self.clock.return_value = self.start + timedelta(days=1, seconds=-1)
        self.assertEqual(self.post(self.plan()).status_code, 200)
        self.login_staff()
        saved = self.day_row()["market_mismatch"]
        self.assertEqual(saved["sale_market"], "Regional Irish art auctions")
        self.clock.return_value = self.start + timedelta(days=1)
        page = self.get(limit=200).json()
        self.assertEqual((page["pending_count"], page["eligible_count"]), (1, 1))
        self.assertEqual(page["lots"][0]["id"], next_day.pk)
        past = self.get(ids=str(self.lot.pk)).json()["lots"][0]
        self.assertFalse(past["eligible"])
        self.assertTrue(past["review"]["current"])
        self.assertEqual(self.post(self.plan(status="clear")).status_code, 409)
        self.assertEqual(self.day_row()["market_mismatch"], saved)
        catalog = self.client.get(reverse("auction_calendar"), {"day": self.today.isoformat(), "view": "catalog"})
        self.assertEqual(catalog.context["market_review_start"], self.today.isoformat())
        self.assertEqual(catalog.context["calendar_data"][self.today.isoformat()][0]["market_mismatch"], saved)
        self.assertEqual(catalog.context["calendar_data"][self.today.isoformat()][0]["market_review_status"], "mismatch")

    def test_counts_full_earliest_day_including_changed_rows_even_if_page_is_smaller(self):
        tomorrow = watch_lot(source_lot_id="tomorrow", event_at=self.start + timedelta(days=1))
        later_today = watch_lot(source_lot_id="later-today", event_at=self.start + timedelta(hours=23))
        watch_lot(source_lot_id="prior-day", event_at=self.start - timedelta(hours=1))
        self.assertEqual(self.post(self.plan(lot=self.lot, status="clear")).status_code, 200)
        AuctionWatchLot.objects.filter(pk=self.lot.pk).update(title="Changed edition")
        first = self.get(limit=1).json()
        self.assertEqual((first["oldest_pending_day"], first["oldest_pending_day_count"]), (self.today.isoformat(), 2))
        self.assertEqual([row["id"] for row in self.get().json()["lots"]], [self.lot.pk, later_today.pk, tomorrow.pk])
        self.assertEqual(self.post(*(self.plan(lot=lot, status="clear") for lot in (self.lot, later_today, tomorrow))).status_code, 200)
        done = self.get().json()
        self.assertEqual((done["oldest_pending_day"], done["oldest_pending_day_count"], done["pending_count"]), (None, 0, 0))

    def test_review_displays_evidence_only_while_catalog_facts_match(self):
        self.login_staff()
        plan = self.plan()
        result = self.post(plan)
        self.assertEqual(result.status_code, 200, result.content)
        summary = self.day_row()["market_mismatch"]
        self.assertEqual(summary["stronger_market"], plan["stronger_market"])
        self.assertEqual(summary["sources"], plan["sources"])
        self.assertTrue(summary["reviewed_at"])
        AuctionWatchLot.objects.filter(pk=self.lot.pk).update(current_bid=200, active=False, source_status="changed")
        self.assertEqual(self.get().json()["pending_count"], 0)
        self.assertEqual(self.day_row()["market_mismatch"], summary)
        AuctionWatchLot.objects.filter(pk=self.lot.pk).update(location="London, UK")
        self.assertIsNone(self.day_row()["market_mismatch"])
        self.assertEqual(self.day_row()["market_review_status"], "unreviewed")
        changed = self.get().json()["lots"][0]
        self.assertNotEqual(changed["fingerprint"], plan["fingerprint"])
        self.assertEqual(changed["revision"], 1)
        reread = self.get(ids=str(self.lot.pk)).json()["lots"][0]
        self.assertFalse(reread["review"]["current"])
        self.assertEqual(self.post(plan).status_code, 409)
        self.assertEqual(self.post(self.plan(status="clear")).status_code, 200)
        self.assertEqual(self.get().json()["pending_count"], 0)
        self.assertIsNone(self.day_row()["market_mismatch"])

    def test_superseded_attribution_change_invalidates_review_in_worker_and_calendar(self):
        self.login_staff()
        self.assertEqual(self.post(self.plan()).status_code, 200)
        watch_lot(source_lot_id="superseded", artist="After Rufino Tamayo",
                  event_at=self.start, superseded_by=self.lot)
        self.assertEqual(self.get().json()["lots"][0]["attribution_label"], "After")
        self.assertIsNone(self.day_row()["market_mismatch"])

    def test_catalog_links_retained_market_reviews_to_their_original_evidence(self):
        self.login_staff()
        day = self.today.isoformat()
        day_url = reverse("auction_calendar_day_lots")
        children = []
        for status in ("clear", "uncertain", "mismatch"):
            child = watch_lot(source="Drouot", source_lot_id=status, event_at=self.start, artprice_url="")
            plan = self.plan(child, status=status)
            self.assertEqual(self.post(plan).status_code, 200)
            child.superseded_by = self.lot
            child.save(update_fields=["superseded_by"])
            children.append(child)
        before = list(AuctionLotMarketReview.objects.order_by("lot_id").values())
        row = self.day_row()
        self.assertEqual((row["market_review_status"], row["market_mismatch"]), ("unreviewed", None))
        links = {work["id"]: work for work in row["retained_saved_work"]}
        self.assertEqual(set(links), {child.pk for child in children})
        for child, original in zip(children, before):
            self.assertTrue(links[child.pk]["has_market_review"])
            self.assertNotIn("sources", links[child.pk])
            self.assertEqual(original["lot_id"], child.pk)
            detail = self.client.get(links[child.pk]["research_url"]).context["retained_research_lot"]
            self.assertEqual((detail["id"], detail["retained_listing"]["source"]), (child.pk, "Drouot"))
            self.assertEqual(detail["retained_listing"]["canonical_id"], self.lot.pk)
            review = detail["retained_market_review"]
            self.assertTrue(review["current"])
            for field in ("status", "revision", "reason", "sale_market", "stronger_market", "sources"):
                self.assertEqual(review[field], original[field])
            self.assertEqual(review["reviewed_at"], original["reviewed_at"].isoformat())
            if review["status"] == "mismatch":
                self.assertEqual(review["resale_auction_houses"][0]["name"], "Example Auctions")
            response = self.client.get(day_url, {"day": day, "view": "research", "lot": child.pk}).json()
            self.assertEqual(response["retained_research_lot"]["retained_market_review"], review)
            self.assertEqual([r["id"] for r in response["lots"]], [self.lot.pk])

        child = children[-1]
        AuctionWatchLot.objects.filter(pk=child.pk).update(title="Updated catalogue evidence")
        stale = self.client.get(links[child.pk]["research_url"]).context["retained_research_lot"]["retained_market_review"]
        self.assertFalse(stale["current"])
        self.assertEqual(stale["status"], "mismatch")
        self.assertEqual(stale["sources"], before[-1]["sources"])
        self.assertEqual(list(AuctionLotMarketReview.objects.order_by("lot_id").values()), before)
        self.client.logout()
        self.assertEqual(self.client.get(links[child.pk]["research_url"]).status_code, 302)
        self.assertEqual(self.client.get(day_url, {"day": day, "view": "research", "lot": child.pk}).status_code, 302)

    def test_uncertainty_waits_one_week_and_equivalent_retry_preserves_review_date(self):
        self.login_staff()
        plan = self.plan(status="uncertain")
        first = self.post(plan)
        self.assertEqual(first.status_code, 200, first.content)
        self.assertEqual(self.day_row()["market_review_status"], "uncertain")
        self.assertFalse(self.get().json()["lots"])
        old = timezone.now() - timedelta(days=8)
        AuctionLotMarketReview.objects.filter(lot=self.lot).update(reviewed_at=old)
        replay = self.post(plan)
        self.assertEqual(replay.json()["reviews"], first.json()["reviews"])
        self.assertEqual(AuctionLotMarketReview.objects.get().reviewed_at, old)
        self.assertEqual(self.get().json()["lots"][0]["revision"], 1)
        self.assertEqual(self.post(self.plan(status="uncertain")).status_code, 200)
        self.assertFalse(self.get().json()["lots"])

    def test_stale_reviewer_cannot_overwrite_newer_decision_and_batch_is_atomic(self):
        second = watch_lot(source_lot_id="second", event_at=self.start + timedelta(days=1))
        outdated = self.plan(lot=second, status="clear")
        self.assertEqual(self.post(self.plan(lot=second)).status_code, 200)
        self.assertEqual(self.post(self.plan(), outdated).status_code, 409)
        self.assertFalse(AuctionLotMarketReview.objects.filter(lot=self.lot).exists())
        self.assertEqual(AuctionLotMarketReview.objects.get().status, "mismatch")

    def test_validates_positive_evidence_and_rejects_out_of_scope_writes(self):
        plan = self.plan()
        for bad in (
            {**plan, "sources": []}, {**plan, "sale_market": ""}, {**plan, "revision": False},
            {**plan, "sources": [plan["sources"][0], plan["sources"][0]]},
            {**plan, "sources": [{"label": "Invalid source", "url": "javascript:alert(1)"}, plan["sources"][0]]},
        ):
            self.assertEqual(self.post(bad).status_code, 400)
        for params in ({"ids": "-1"}, {"ids": "1,1"}, {"limit": 201}):
            self.assertEqual(self.get(**params).status_code, 400)
        AuctionWatchLot.objects.filter(pk=self.lot.pk).update(event_at=None)
        undated = self.get(ids=str(self.lot.pk)).json()["lots"][0]
        self.assertFalse(undated["eligible"])
        self.assertEqual(self.post(self.plan()).status_code, 409)
        self.assertFalse(AuctionLotMarketReview.objects.exists())
