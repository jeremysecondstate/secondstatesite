"""Discovery filters apply to the entire off-roster sale day before pagination."""

from datetime import datetime

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from .calendar_views import _market_review_projections
from .models import AuctionLotMarketReview
from .tests_calendar import CALENDAR_ZONE, watch_lot


@override_settings(CALENDAR_TIME_ZONE="America/Los_Angeles")
class CalendarDiscoveryTests(TestCase):
    day = datetime(2026, 12, 19, 22, tzinfo=CALENDAR_ZONE)

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("discovery-staff", is_staff=True))
        self.url = reverse("auction_calendar_random_lots")

    def lot(self, number, medium="Etching", **kwargs):
        values = dict(
            source_lot_id=f"example-{number}", lot_number=str(number), event_at=self.day,
            artist="Tracey Emin", artist_watchlist_name="", title="The Crossing",
            medium=medium, location="Dublin, Ireland", estimate_low=number,
        )
        return watch_lot(**{**values, **kwargs})

    def flag(self, lot):
        lot.refresh_from_db()
        row, = _market_review_projections([lot])
        return AuctionLotMarketReview.objects.create(
            lot=lot, fingerprint=row["fingerprint"], status="mismatch", reason="Comparable exhibitions",
            sale_market="Dublin", stronger_market="London",
            sources=[
                {"artist_signature": {"artist": lot.artist, "observation": "Signed in pencil."}},
                {"label": "Resale auction house · Example Auctions · London, UK", "url": "https://example.com/1"},
            ],
        )

    def gallery(self, focus, **params):
        response = self.client.get(self.url, {
            "day": self.day.date().isoformat(), "collection_focus": focus, **params,
        })
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_overlapping_signals_rank_once_in_picks_and_preserve_other_orders(self):
        plain = self.lot(1)
        numbered = self.lot(2, "Etching, numbered 7/40")
        signed = self.lot(3, "Etching, signed in pencil")
        both = self.lot(4, "Etching, signed in pencil and numbered 3/30")
        mismatch = self.lot(5)
        self.flag(mismatch)
        combined = self.lot(6, "Lithograph, signed in pencil and numbered 12/35")
        self.flag(combined)
        self.lot(7, "Etching, signed in pencil", artist="Joan Miró", random_lot=True)
        self.lot(8, "Etching, signed in pencil", superseded_by=plain)
        self.lot(9, "Etching, signed in pencil", event_at=None)
        self.lot(10, "Etching, signed in pencil", event_at=self.day.replace(day=20))
        expected = [plain, numbered, signed, both, mismatch, combined]
        for focus, order in (
            ("all", expected), ("picks", [mismatch, combined, both, signed, numbered]),
            ("mismatch", [mismatch, combined]), ("signed", [signed, both, combined]),
            ("numbered", [numbered, both, combined]),
        ):
            with self.subTest(focus=focus):
                result = self.gallery(focus)
                self.assertEqual([card["id"] for card in result["lots"]], [lot.pk for lot in order])
                self.assertEqual(result["focus_counts"], {
                    "all": 6, "picks": 5, "mismatch": 2, "signed": 3, "numbered": 3,
                    "priority": 0, "curatorial": 0, "market": 0, "watch": 0,
                })
        picks = self.gallery("picks", sort="estimate-asc")
        self.assertEqual([r["id"] for r in picks["lots"]], [lot.pk for lot in expected[1:]])
        self.assertEqual(picks["lots"][-1]["discovery_signals"], ["mismatch", "signed", "numbered"])
        legacy = self.client.get(self.url, {"day": "2026-12-19"}).json()
        self.assertNotIn("focus_counts", legacy)
        self.assertEqual([row["id"] for row in legacy["lots"]], [lot.pk for lot in expected])
        self.assertTrue(all("discovery_signals" not in card for card in legacy["lots"]))
        self.assertEqual(self.client.get(self.url, {"collection_focus": "invalid"}).status_code, 400)

    def test_mismatch_uses_current_card_attribution_geography_and_required_evidence(self):
        valid = self.lot(1)
        self.lot(2, artist="After Tracey Emin", superseded_by=valid)
        self.flag(valid)
        changed = self.lot(3)
        self.flag(changed)
        changed.location = "Paris, France"
        changed.save(update_fields=["location"])
        incomplete = self.flag(self.lot(4))
        incomplete.sources = incomplete.sources[:1]
        incomplete.save(update_fields=["sources"])
        stale = self.lot(5)
        self.flag(stale)
        self.lot(6, artist="After Tracey Emin", superseded_by=stale)
        result = self.gallery("all")
        for row in result["lots"]:
            self.assertEqual(bool(row["market_mismatch"]), "mismatch" in row["discovery_signals"])
        card, = self.gallery("mismatch")["lots"]
        self.assertEqual((card["id"], card["sale_country"], card["attribution_label"]), (valid.pk, "IE", "After"))
        hidden = self.gallery("mismatch", collection_hide_attributed="1")
        self.assertEqual((hidden["total"], hidden["focus_counts"]["mismatch"]), (0, 0))

    def test_focus_counts_ignore_focus_and_facet_counts_respect_it(self):
        self.lot(1)
        signed = self.lot(2, title="Etching signed in pencil")
        self.lot(3, "Etching, numbered 2/10", artist="Other artist")
        self.lot(4, "Etching, signed in pencil", auction_house="Other House")
        self.lot(5, "Etching, signed in pencil", title="Attributed to Tracey Emin: The Crossing")
        options = dict(facets="1", collection_artist="emin, tracey", collection_house="bonhams",
                       collection_hide_attributed="1")
        data = self.gallery("signed", **options)
        self.assertEqual((data["day_total"], data["attribution_hidden"], data["total"]), (5, 1, 1))
        self.assertEqual([row["id"] for row in data["lots"]], [signed.pk])
        self.assertEqual(data["focus_counts"], {
            "all": 2, "picks": 1, "mismatch": 0, "signed": 1, "numbered": 0,
            "priority": 0, "curatorial": 0, "market": 0, "watch": 0,
        })
        self.assertEqual({r["key"]: r["count"] for r in data["facets"]["houses"]}, {"bonhams": 1, "other house": 1})
        self.assertEqual({r["key"]: r["count"] for r in data["facets"]["artists"]}, {"emin, tracey": 1})
        empty = self.gallery("numbered", **options)
        self.assertEqual((empty["total"], empty["focus_counts"]), (0, data["focus_counts"]))
        self.assertEqual({r["key"]: r["count"] for r in empty["facets"]["houses"]}, {"bonhams": 0})
        self.assertEqual({r["key"]: r["count"] for r in empty["facets"]["artists"]},
                         {"emin, tracey": 0, "other artist": 1})

    def test_picks_precede_paging_and_price_queries_without_per_lot_reads(self):
        self.flag(self.lot(1))
        with CaptureQueriesContext(connection) as queries:
            self.gallery("picks", facets="1")
        signed = [self.lot(n, "Signed in pencil").pk for n in range(2, 27)]
        self.lot(27)
        for n in range(28, 35):
            self.flag(self.lot(n))
        with self.assertNumQueries(len(queries)):
            result = self.gallery("picks", facets="1", page=2)
        self.assertEqual((result["total"], result["pages"]), (33, 2))
        self.assertEqual([row["id"] for row in result["lots"]], signed[-9:])
        prices = self.gallery("picks", prices="usd", page=2)
        self.assertEqual(prices["focus_counts"], result["focus_counts"])
        self.assertEqual([row["id"] for row in prices["lots"]], signed[-9:])

    def test_explore_rounds_span_pages_and_use_displayed_credits_in_catalog_order(self):
        # Insert out of order. Emin's two spellings share a group but her
        # qualified credit remains distinct, as it does in the artist filter.
        names = {1: "", 2: "Tracey Emin", 3: "Anonymous", 4: "Emin, Tracey", 5: "After Tracey Emin",
                 6: "Unknown artist", 7: "Tracey Emin", 8: "Uncredited"}
        # 26 credited artists plus one group for unknowns, each round crossing a page.
        names.update({n: f"Artist {n // 2}" for n in range(10, 58)})
        ids = {n: self.lot(n, "Signed in pencil", artist=names[n]).pk for n in sorted(names, reverse=True)}
        self.lot(0, artist="Tracey Emin")
        # The flagged lot would otherwise rank ahead of the signed lots in Picks.
        flagged = self.lot(58, artist="Artist 28")
        self.flag(flagged)
        ids[58] = flagged.pk
        firsts = [1, 2, 5, *range(10, 58, 2)]
        seconds = [3, 4, *range(11, 58, 2)]
        expected = [ids[n] for n in [*firsts, *seconds, 6, 7, 58, 8]]
        for page in range(1, 4):
            options = {"sort": "explore", "page": page}
            cards = self.gallery("picks", **options, facets="1")
            prices = self.gallery("picks", **options, prices="usd")
            for data in (cards, prices):
                self.assertEqual((data["total"], data["pages"]), (57, 3))
                self.assertEqual([row["id"] for row in data["lots"]], expected[(page - 1) * 24:page * 24])
        filtered = self.gallery("signed", sort="explore", collection_artist="emin, tracey")
        self.assertEqual([row["id"] for row in filtered["lots"]], [ids[2], ids[4], ids[7]])
