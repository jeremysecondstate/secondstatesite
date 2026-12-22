"""Worker recommendations, staff feedback and their readback on dated Discovery cards."""

from datetime import datetime, timedelta
import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from catalogapp.artist_tracking_exports import bulk_3a_names
from catalogapp.tracked_artists import trackable_artist_name
from .calendar_views import _market_review_projections, _month_overviews
from .models import (
    AuctionLotDiscoveryFeedback, AuctionLotDiscoveryReview, AuctionLotMarketReview, AuctionWatchLot,
    CalendarTrackedArtist,
)
from .tests_calendar import CALENDAR_ZONE, watch_lot
from .tests_calendar_market_review import sold_sources


KEY = "discovery-test-key"
CATALOG = {"url": "https://example.org/lot/1", "label": "Auction catalog"}
COMPARABLE = {"url": "https://example.org/results/2", "label": "Comparable sale"}


@override_settings(CALENDAR_TIME_ZONE="America/Los_Angeles")
@patch.dict(os.environ, {"CATALOG_API_KEY": KEY})
class DiscoveryReviewTests(TestCase):
    def setUp(self):
        self.worker = reverse("discovery_review")
        self.gallery = reverse("auction_calendar_random_lots")
        self.feedback = reverse("discovery_feedback")
        self.staff = get_user_model().objects.create_user("review-staff", is_staff=True)
        self.client.force_login(self.staff)
        self.start = datetime(2026, 12, 18, tzinfo=CALENDAR_ZONE)
        self.enterContext(patch("django.utils.timezone.now", return_value=self.start + timedelta(hours=23)))
        self.lot = self.create(1)

    def create(self, n, **kwargs):
        return watch_lot(**{
            "source_lot_id": f"discovery-{n}", "artist": "Tracey Emin", "artist_watchlist_name": "",
            "lot_number": str(n), "event_at": self.start, "current_bid": 200, "bid_count": 3,
            "image_url": "https://example.org/photo.jpg", "medium": "Lithograph, signed in pencil", **kwargs,
        })

    def read(self, **params):
        return self.client.get(self.worker, params, HTTP_X_API_KEY=KEY)

    def inspect(self, lot):
        row, = self.read(ids=lot.pk).json()["lots"]
        return row

    def decision(self, lot, **kwargs):
        return {
            "id": lot.pk, "fingerprint": self.inspect(lot)["fingerprint"], "labels": ["priority", "curatorial"],
            "reason": "Unusual state of the print.", "cautions": "Inspect the margins.", "sources": [CATALOG],
            **kwargs,
        }

    def publish(self, *reviews):
        return self.client.post(self.worker, {"reviews": list(reviews)}, content_type="application/json",
                                HTTP_X_API_KEY=KEY)

    def cards(self, focus="all", **params):
        return self.client.get(self.gallery, {
            "day": "2026-12-18", "facets": "1", "collection_focus": focus, **params,
        }).json()

    def vote(self, row, feedback):
        return self.client.post(self.feedback, {
            "id": row["id"], "fingerprint": row["fingerprint"], "feedback": feedback,
        }, content_type="application/json")

    def test_worker_auth_and_staff_csrf_are_separate(self):
        self.assertEqual(self.client.get(self.worker).status_code, 401)
        self.assertEqual(self.client.post(self.worker, {}).status_code, 401)
        self.assertEqual(self.client.get(self.worker, HTTP_X_API_KEY="wrong").status_code, 401)
        self.assertEqual(self.client.get(self.feedback).status_code, 405)
        self.assertIn("no-store", self.read()["Cache-Control"])
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.staff)
        self.assertEqual(browser.post(self.feedback, {}).status_code, 403)
        self.client.force_login(get_user_model().objects.create_user("ordinary-user"))
        self.assertEqual(self.client.post(self.feedback, {}, HTTP_X_API_KEY=KEY).status_code, 302)
        self.assertEqual(self.client.get(self.gallery).status_code, 302)
        self.assertFalse(AuctionLotDiscoveryFeedback.objects.exists())

    def test_pacific_window_roster_and_cursor_apply_to_listing_readback_and_writes(self):
        excluded = [
            self.create(2, event_at=self.start - timedelta(seconds=1)),
            self.create(3, artist="After Joan Miró"), self.create(4, event_at=None),
            self.create(5, superseded_by=self.lot),
        ]
        other = self.create(6, active=False, artist="", event_at=self.start + timedelta(days=300))
        page = self.read(cursor=0, limit=1).json()
        first, = page["lots"]
        self.assertEqual((first["id"], first["calendar_day"], first["review"], first["needs_refresh"]),
                         (self.lot.pk, "2026-12-18", None, False))
        self.assertEqual(first["discovery_signals"], [])
        self.assertEqual((first["current_bid"], first["bid_count"], first["image_url"]),
                         ("200.00", 3, self.lot.image_url))
        following = self.read(cursor=page["next_cursor"], limit=1).json()
        self.assertEqual([r["id"] for r in following["lots"]], [other.pk])
        self.assertIsNone(following["next_cursor"])
        self.assertEqual(self.read(ids=",".join(str(lot.pk) for lot in excluded)).json()["lots"], [])
        for lot in excluded:
            self.assertEqual(self.publish(self.decision(self.lot, id=lot.pk)).status_code, 409)
        for invalid in ({"cursor": -1}, {"limit": 0}, {"limit": 201}, {"ids": "1,1"}, {"ids": "no"}):
            self.assertEqual(self.read(**invalid).status_code, 400)
        self.assertFalse(AuctionLotDiscoveryReview.objects.exists())

    def test_overlapping_labels_are_distinct_from_signals_and_pending_or_reviewed_pass(self):
        passed = self.create(2, medium="Etching")
        pending = self.create(3)
        positive = self.decision(self.lot, labels=["priority", "curatorial", "market", "watch"],
                                 sources=[CATALOG, COMPARABLE])
        result = self.publish(positive, self.decision(passed, labels=[], sources=[], reason="Common edition."))
        self.assertEqual(result.json(), {"ok": True, "reviewed_ids": [self.lot.pk, passed.pk]})
        row = self.inspect(self.lot)
        self.assertNotEqual(positive["fingerprint"], row["fingerprint"])
        self.assertEqual(row["review"]["labels"], positive["labels"])
        self.assertFalse(row["needs_refresh"])
        for label in positive["labels"]:
            data = self.cards(label)
            card, = data["lots"]
            self.assertEqual(card["id"], self.lot.pk)
            self.assertEqual(card["discovery"], {**row["review"], "feedback": "", "fingerprint": row["fingerprint"],
                                                 "track_artist": "Tracey Emin"})
            self.assertEqual(card["discovery_signals"], [])
            self.assertEqual(card["discovery_pick"], "priority")
            self.assertEqual((data["focus_counts"][label], data["focus_counts"]["mismatch"]), (1, 0))
        cards = {r["id"]: r["discovery"] for r in self.cards()["lots"]}
        self.assertEqual(cards[passed.pk]["labels"], [])
        self.assertTrue(cards[passed.pk]["reviewed_at"])
        self.assertIsNone(cards[pending.pk]["reviewed_at"])
        self.assertIsNone(self.inspect(pending)["review"])
        self.assertEqual(AuctionLotDiscoveryReview.objects.count(), 2)

    def track(self, lot, artist="Tracey Emin"):
        return self.client.post(reverse("discovery_track_artist"), {"lot_id": lot.pk, "artist": artist},
                                content_type="application/json")

    @patch("secondstateapp.calendar_views._calendar_revision", return_value="unchanged-lots")
    def test_tracking_immediately_moves_matching_credits_and_updates_counts_and_search(self, revision):
        _month_overviews.clear()
        self.addCleanup(_month_overviews.clear)
        other = self.create(2, source="Drouot", artist="EMIN, TRACEY (British, b. 1963)",
                            artist_watchlist_name="Unrelated Artist", random_lot=True)
        mention = self.create(3, artist="Unknown", title="Portrait of Tracey Emin")
        namesake = self.create(4, artist="John Emin", artist_watchlist_name="Tracey Emin")
        params = {"day": "2026-12-18", "view": "catalog"}
        before = self.client.get(reverse("auction_calendar"), params)
        self.assertEqual(before.context["random_lots_count"], 4)
        self.assertEqual(before.context["synced_lot_count"], 0)
        self.assertFalse(CalendarTrackedArtist.objects.exists())
        self.assertContains(before, reverse("discovery_track_artist"))
        self.assertContains(before, reverse("discovery_bulk_3a"))
        reply = self.track(self.lot).json()
        self.assertEqual(reply["artist"], "Tracey Emin")
        self.assertEqual(reply["bulk"], "BULK-3A")
        self.assertIn("&artistName=Tracey%2520Emin&Fine%20Art=", reply["url"])
        after = self.client.get(reverse("auction_calendar"), params)
        self.assertEqual(after.context["random_lots_count"], 2)
        self.assertEqual(after.context["synced_lot_count"], 2)
        self.assertEqual(after.context["calendar_day_counts"][params["day"]]["lots"], 2)
        rows = self.client.get(reverse("auction_calendar_day_lots"), params).json()["lots"]
        self.assertCountEqual([row["id"] for row in rows], [self.lot.pk, other.pk])
        self.assertNotIn("Unrelated Artist", [row["artist_source"] for row in rows])
        for data in (self.cards(), self.read().json()):
            self.assertCountEqual([row["id"] for row in data["lots"]], [mention.pk, namesake.pk])
        self.assertEqual(self.read(ids=f"{self.lot.pk},{other.pk}").json()["lots"], [])
        self.assertEqual(self.track(other).json(), reply)
        self.assertEqual(CalendarTrackedArtist.objects.get().added_by, self.staff)
        self.assertFalse(AuctionLotDiscoveryFeedback.objects.exists())
        link = self.client.get(reverse("discovery_bulk_3a"))
        self.assertEqual(link["Location"], reply["url"])
        self.assertIn("no-store", link["Cache-Control"])
        export = self.client.get(reverse("tracked_artists_export"), HTTP_X_API_KEY=KEY)
        self.assertEqual(export.json(), {"ok": True, "artists": list(bulk_3a_names(reply["url"]))})
        self.assertEqual(export.json()["artists"][-1], "Tracey Emin")

    def test_track_feedback_keeps_discovery_eligible_until_staff_tracks_the_artist(self):
        self.assertEqual(self.publish(self.decision(self.lot)).status_code, 200)
        self.assertEqual(self.vote(self.inspect(self.lot), "track").status_code, 200)
        self.assertFalse(CalendarTrackedArtist.objects.exists())
        self.assertEqual(self.inspect(self.lot)["feedback"], "track")
        self.assertEqual([row["id"] for row in self.cards("priority")["lots"]], [self.lot.pk])
        pending = self.decision(self.lot, labels=["watch"])
        original = AuctionWatchLot.objects.values().get(pk=self.lot.pk)
        review = AuctionLotDiscoveryReview.objects.values().get(lot=self.lot)
        feedback = AuctionLotDiscoveryFeedback.objects.values().get(lot=self.lot)

        self.assertEqual(self.track(self.lot).status_code, 200)
        self.assertEqual(self.cards("priority")["total"], 0)
        self.assertEqual(self.publish(pending).status_code, 409)
        self.assertEqual(self.vote(pending, "pass").status_code, 409)
        self.assertEqual(AuctionWatchLot.objects.values().get(pk=self.lot.pk), original)
        self.assertEqual(AuctionLotDiscoveryReview.objects.values().get(lot=self.lot), review)
        self.assertEqual(AuctionLotDiscoveryFeedback.objects.values().get(lot=self.lot), feedback)

    def test_pastor_kandinsky_credits_share_one_search_and_artist_link(self):
        self.lot.delete()
        direct = self.create(8, source="Drouot", artist="Vassily KANDINSKY", title="Surrealist Guitar")
        after = self.create(7, source="Drouot", artist="Vassily KANDINSKY (after)", title="Toward Blue")
        other = self.create(9, artist="Wassily Kandinsky")
        namesake = self.create(10, artist="Dasha S. Kandinsky")
        self.assertEqual(trackable_artist_name(direct.artist), "Wassily Kandinsky")
        result = self.track(direct, "Wassily Kandinsky").json()
        self.assertEqual([name for name in bulk_3a_names(result["url"]) if "Kandinsky" in name],
                         ["Wassily Kandinsky"])
        self.assertEqual(self.track(other, "Wassily Kandinsky").json(), result)
        self.assertEqual(CalendarTrackedArtist.objects.get().name, "Wassily Kandinsky")
        self.assertEqual([row["id"] for row in self.cards()["lots"]], [namesake.pk])
        data = self.client.get(reverse("auction_calendar_day_lots"), {"day": "2026-12-18"}).json()
        cards = {row["id"]: row for row in data["lots"]}
        self.assertEqual(set(cards), {direct.pk, after.pk, other.pk})
        for lot in (direct, after, other):
            card = cards[lot.pk]
            self.assertEqual(card["artist_source"], lot.artist)
            self.assertIn("Kandinsky, Wassily", card["artist"])
            self.assertIn("/artist/15079/wassily-kandinsky/lots/pasts?", card["artist_artprice_url"])
            self.assertEqual(card["artist_artprice_visual_url"],
                             "https://www.artprice.com/visual-search/search?filter_idartists=15079&filter_idcategories=2")
            self.assertEqual(card["artprice_url"], "")
        self.assertEqual(cards[after.pk]["attribution_label"], "After")
        self.assertNotEqual(cards[direct.pk]["attribution_label"], "After")

    def test_staff_post_only_worker_get_only_and_csrf(self):
        url = reverse("discovery_track_artist")
        export = reverse("tracked_artists_export")
        self.assertEqual(self.client.get(export).status_code, 401)
        self.assertEqual(self.client.post(export, HTTP_X_API_KEY=KEY).status_code, 405)
        self.assertEqual(self.client.get(url).status_code, 405)
        browser = Client(enforce_csrf_checks=True)
        browser.force_login(self.staff)
        self.assertEqual(browser.post(url, {}).status_code, 403)
        self.client.force_login(get_user_model().objects.create_user("nonstaff"))
        self.assertEqual(self.track(self.lot).status_code, 302)
        self.assertEqual(self.client.get(reverse("discovery_bulk_3a")).status_code, 302)
        self.assertFalse(CalendarTrackedArtist.objects.exists())

    def test_tracking_rejects_stale_ambiguous_or_malformed_requests_and_rolls_back_full_url(self):
        self.assertEqual(self.track(self.lot, "Invented Artist").status_code, 409)
        self.assertEqual(self.track(self.lot, "").status_code, 400)
        self.assertEqual(self.track(self.create(2, artist="Man Ray"), "Man Ray").status_code, 409)
        self.assertEqual(self.track(self.create(3, artist="Unknown"), "Unknown").status_code, 409)
        self.assertEqual(self.track(self.create(4, event_at=None)).status_code, 409)
        with patch("secondstateapp.discovery_views.bulk_3a_url", side_effect=ValueError("BULK-3A is full.")):
            self.assertEqual(self.track(self.lot).status_code, 409)
        self.assertFalse(CalendarTrackedArtist.objects.exists())

    def test_suggestions_come_only_from_a_single_matching_credit(self):
        self.assertEqual(trackable_artist_name("MARINI, MARINO"), "Marino Marini")
        self.assertEqual(trackable_artist_name("After MAN RAY"), "Man Ray")
        self.assertEqual(trackable_artist_name("CORNEILLE"), "Corneille")
        self.assertEqual(trackable_artist_name("José López (Spanish, 1910–1980)"), "José López")
        for credit in ("", "Various Artists", "Unknown artist", "Portrait of Tracey Emin",
                       "Ronald Searle and Corneille", "J. Smith, T. Jones", "<script>", "N/A"):
            with self.subTest(credit=credit):
                self.assertEqual(trackable_artist_name(credit), "")

    def test_invalid_evidence_or_feedback_fields_never_partially_publish(self):
        other = self.create(2)
        valid = self.decision(other)
        review = self.decision(self.lot)
        invalid = [
            {"labels": ["unknown"]}, {"labels": ["watch", "watch"]}, {"labels": [["market"]]},
            {"labels": ["market"]}, {"reason": " "}, {"sources": []}, {"feedback": "pass"},
            {"sources": [CATALOG, {**CATALOG, "url": CATALOG["url"] + "#second"}]},
            {"fingerprint": ""}, {"id": True}, {"cautions": "x" * 2001},
        ]
        for url in ("javascript:alert(1)", "https://user:secret@example.org/a", "file:///private",
                    "http://127.0.0.1/a", "http://[::1]/a", "https://localhost/a", "https://office.local/a"):
            invalid.append({"sources": [{"url": url, "label": "Bad link"}]})
        for change in invalid:
            with self.subTest(change=change):
                self.assertEqual(self.publish(valid, {**review, **change}).status_code, 400)
        self.assertEqual(self.publish(valid, valid).status_code, 400)
        self.assertEqual(self.vote(review, "unexpected").status_code, 400)
        self.assertFalse(AuctionLotDiscoveryReview.objects.exists())
        self.assertFalse(AuctionLotDiscoveryFeedback.objects.exists())

    def test_an_older_review_or_staff_feedback_cannot_overwrite_newer_work(self):
        initial = self.decision(self.lot)
        self.assertEqual(self.publish(initial).status_code, 200)
        self.assertEqual(self.vote(initial, "pass").status_code, 409)
        self.assertEqual(self.publish(initial).status_code, 409)
        planned = self.decision(self.lot, labels=["watch"])
        response = self.vote(planned, "interesting")
        self.assertEqual(response.status_code, 200)
        self.assertNotEqual(response.json()["fingerprint"], planned["fingerprint"])
        self.assertEqual(self.publish(planned).status_code, 409)
        self.assertEqual(self.vote(planned, "pass").status_code, 409)
        self.assertEqual(self.cards("priority")["total"], 1)
        self.assertEqual(self.publish(self.decision(self.lot, labels=["watch"])).status_code, 200)
        row = self.inspect(self.lot)
        self.assertEqual((row["feedback"], row["review"]["labels"]), ("interesting", ["watch"]))
        for value in ("track", "pass", ""):
            row = self.vote(row, value).json()
            card, = self.cards("watch")["lots"]
            self.assertEqual(card["discovery"]["feedback"], value)
            self.assertEqual(card["discovery"]["fingerprint"], row["fingerprint"])
        self.assertEqual(AuctionLotDiscoveryReview.objects.get().revision, 2)
        self.assertEqual(AuctionLotDiscoveryFeedback.objects.get().updated_by, self.staff)
        self.lot.refresh_from_db()
        self.assertEqual(self.lot.artist, "Tracey Emin")
        self.assertIsNone(self.lot.watchlist_artist_id)

    def test_changed_facts_hide_stale_review_preserve_feedback_and_abort_batch(self):
        self.vote(self.inspect(self.lot), "track")
        self.publish(self.decision(self.lot))
        stale = self.decision(self.lot)
        new = self.decision(self.create(2))
        AuctionWatchLot.objects.filter(pk=self.lot.pk).update(image_url="https://example.org/other.jpg")
        self.assertEqual(self.publish(new, stale).status_code, 409)
        self.assertEqual(self.vote(stale, "pass").status_code, 409)
        self.assertEqual(AuctionLotDiscoveryReview.objects.count(), 1)
        row = self.inspect(self.lot)
        self.assertTrue(row["needs_refresh"])
        self.assertIsNone(row["review"])
        self.assertEqual(row["feedback"], "track")
        self.assertEqual(self.cards("priority")["total"], 0)
        self.assertEqual(self.cards()["lots"][0]["discovery"]["reason"], "")
        self.assertEqual(self.publish(self.decision(self.lot)).status_code, 200)
        self.assertFalse(self.inspect(self.lot)["needs_refresh"])
        self.create(3, artist="After Tracey Emin", superseded_by=self.lot)
        self.assertTrue(self.inspect(self.lot)["needs_refresh"])
        self.assertEqual(self.cards("priority")["total"], 0)

    def test_worth_a_look_uses_current_object_evidence_and_a_distinct_reason(self):
        no_signature = self.create(2, medium="Etching")
        historical = self.create(3, medium="Unsigned early woodcut")
        market = self.create(4)
        watch = self.create(5)
        limited = self.create(6, medium="Hand-signed, edition of 25")
        source = {**CATALOG, "object_evidence": {
            "kind": "historical", "year": 1922, "observation": "1922 first issue.", "edition_size": 20,
        }}
        self.assertEqual(self.publish(
            self.decision(self.lot, labels=["curatorial"]),
            self.decision(no_signature),
            self.decision(historical, sources=[source]),
            self.decision(market, labels=["market"], sources=[CATALOG, COMPARABLE]),
            self.decision(watch, labels=["watch"]),
        ).status_code, 200)
        result = self.cards("picks")
        self.assertEqual(result["focus_counts"]["all"], 6)
        self.assertEqual(result["focus_counts"]["picks"], 4)
        self.assertEqual([(r["id"], r["discovery_pick"]) for r in result["lots"]], [
            (historical.pk, "priority"), (market.pk, "market"), (self.lot.pk, "curatorial"), (limited.pk, "limited"),
        ])
        self.assertEqual([r["id"] for r in self.cards("limited")["lots"]], [historical.pk, limited.pk])
        self.assertEqual(self.inspect(historical)["discovery_signals"], ["limited"])
        self.assertEqual(self.inspect(no_signature)["discovery_signals"], [])
        historical.medium = "Later unsigned woodcut"
        historical.save(update_fields=["medium"])
        self.assertEqual(self.cards("picks")["total"], 3)
        self.assertEqual(self.cards("limited")["total"], 1)

    def test_analyst_can_document_signed_and_historical_impressions(self):
        evidence = {"kind": "historical", "year": 1932, "observation": "Early unsigned issue.", "edition_size": 20}
        for invalid in ({"year": 1970}, {"edition_size": True}, {"observation": ""}, {"kind": "plate_signed"}):
            source = {**CATALOG, "object_evidence": {**evidence, **invalid}}
            self.assertEqual(self.publish(self.decision(self.lot, sources=[source])).status_code, 400)
        for case in (evidence, {"kind": "hand_signed", "observation": "Pencil at lower right."}):
            source = {**CATALOG, "object_evidence": case}
            self.assertEqual(self.publish(self.decision(self.lot, sources=[source])).status_code, 200)
            self.assertEqual(self.inspect(self.lot)["review"]["sources"], [source])

    def test_new_market_evidence_invalidates_previously_loaded_decision(self):
        self.publish(self.decision(self.lot))
        old = self.decision(self.lot)
        self.lot.refresh_from_db()
        row, = _market_review_projections([self.lot])
        AuctionLotMarketReview.objects.create(
            lot=self.lot, fingerprint=row["fingerprint"], status="mismatch", reason="Stronger regional demand.",
            sources=[{**CATALOG, "artist_signature": {"artist": self.lot.artist, "observation": "Signed in pen."}},
                     {**COMPARABLE, "label": "Resale auction house · Example · Paris, France"},
                     *sold_sources(self.lot.artist)],
        )
        row = self.inspect(self.lot)
        self.assertEqual(row["discovery_signals"], ["mismatch"])
        self.assertTrue(row["needs_refresh"])
        self.assertEqual(self.publish(old).status_code, 409)
        self.assertEqual(self.cards("priority")["total"], 0)
        self.assertEqual(self.cards("mismatch")["total"], 1)

    def test_focus_and_usd_pages_filter_before_pagination_with_constant_read_queries(self):
        self.publish(self.decision(self.lot))
        with CaptureQueriesContext(connection) as queries:
            self.cards("priority")
        baseline = len(queries)
        for number in range(2, 29):
            self.create(number)
        plan = [{"id": row["id"], "fingerprint": row["fingerprint"], "labels": ["priority"],
                 "sources": [CATALOG], "reason": "Notable example."} for row in self.read().json()["lots"]]
        self.assertEqual(self.publish(*plan).status_code, 200)
        self.create(29, auction_house="Elsewhere")
        with self.assertNumQueries(baseline):
            first = self.cards("priority")
        self.assertEqual((first["total"], first["focus_counts"]["all"], len(first["lots"])), (28, 29, 24))
        self.assertEqual([entry["key"] for entry in first["facets"]["houses"]], ["bonhams"])
        second = self.cards("priority", page=2)
        prices = self.cards("priority", page=2, prices="usd")
        self.assertEqual(len(second["lots"]), 4)
        self.assertEqual([r["id"] for r in second["lots"]], [r["id"] for r in prices["lots"]])
        self.assertEqual(self.cards("priority", collection_house="elsewhere")["focus_counts"]["priority"], 0)
