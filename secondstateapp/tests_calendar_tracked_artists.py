from datetime import datetime, timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from catalogapp.artprice_artist_links import artist_identity_key
from catalogapp.tracked_artists import CALENDAR_ROSTER, tracked_artist_names
from . import calendar_views
from .models import AuctionWatchArtist, AuctionWatchLot


@override_settings(CALENDAR_TIME_ZONE="America/Los_Angeles")
class CalendarTrackedArtistsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.staff = get_user_model().objects.create_user("tracked-reviewer", is_staff=True)
        cls.day = "2026-12-03"
        cls.visible, cls.other = set(), set()
        for artist, label, tracked in [
            ("After Picasso, Pablo", "", True),
            ("(after) PICASSO, Pablo", "", True),
            ("nach Pablo Picasso", "", True),
            ("Nach Wassily Kandinsky", "", False),
            ("nach Unbekannt", "Pablo Picasso", False),
            ("Georges Test and Sonia Delaunay", "", True),
            ("D’après plusieurs artistes, de Dürer à Dufy", "Albrecht Dürer", True),
            ("Jean-Baptiste Piranèse", "", True),
            ("ROBERTO SEBASTIAN MATTA", "Roberto Matta", True),
            ("After Roberto Sebastián Matta", "", True),
            ("Inspired by Roberto Sebastián Matta", "Roberto Matta", False),
            ("Joseph Beuys (German, 1921-1986)", "", False),
            ("After Henri Matisse (French 1869–1954)", "", True),
            ("Arman Vahanyan (American, 1930-2000)", "Arman", False),
            ("Joseph Beuys (exhibition catalogue, 1970)", "", False),
            ("Arman Vahanyan", "Arman", False),
            ("Vahanyan, Arman", "", False),
            ("Arman Vahanyan", "Arman Vahanyan", False),
            ("Inspired by Edgar Degas and Sonia Delaunay", "Edgar Degas", False),
            ("Style of Keith Haring", "Keith Haring", False),
            ("D’après plusieurs artistes, de Dürer à Dufy", "Pablo Picasso", False),
            ("", "Joan Miró", False),
            ("Andy Warhol", "Unrelated Creator", True),
            ("", "", False),
        ]:
            number = str(len(cls.visible) + len(cls.other) + 1)
            registry = None
            if label:
                registry, _ = AuctionWatchArtist.objects.get_or_create(
                    normalized_name=artist_identity_key(label), defaults={"name": label},
                )
            lot = AuctionWatchLot.objects.create(
                source="Invaluable", source_lot_id=number, artist=artist, artist_watchlist_name=label,
                watchlist_artist=registry, title="Study " + number, lot_number=number,
                auction_house="Example" if tracked else "Untracked House",
                event_at=datetime(2026, 12, 3, 18, tzinfo=timezone.utc),
            )
            (cls.visible if tracked else cls.other).add(lot.pk)

    def setUp(self):
        self.client.force_login(self.staff)

    def test_lots_road_pochoirs_keep_the_joint_credit_on_the_verified_listing_only(self):
        event = datetime(2027, 1, 14, 11, tzinfo=timezone.utc)
        fields = dict(source="Drouot", artist="MATISSE & PICASSO", auction_house="Lots Road", event_at=event)
        group = AuctionWatchLot.objects.create(**fields, source_lot_id="36627657", lot_number="1240")
        other = AuctionWatchLot.objects.create(**fields, source_lot_id="unverified", lot_number="1241")
        params = {"day": "2027-01-14"}
        card, = self.client.get(reverse("auction_calendar_day_lots"), params).json()["lots"]
        self.assertEqual((card["id"], card["artist_source"]), (group.pk, group.artist))
        self.assertFalse(card.get("artist_artprice_visual_url"))
        random = self.client.get(reverse("auction_calendar_random_lots"), params).json()
        self.assertEqual([lot["id"] for lot in random["lots"]], [other.pk])

    def test_every_roster_artist_qualifies_across_sources_regardless_of_import_flags(self):
        names = sorted(set(tracked_artist_names(CALENDAR_ROSTER).values()))
        event = datetime(2026, 12, 4, 18, tzinfo=timezone.utc)
        AuctionWatchLot.objects.bulk_create([
            AuctionWatchLot(source=("Invaluable", "Drouot", "Other")[index % 3], source_lot_id=f"all-{index}",
                            event_at=event, artist=name, random_lot=True)
            for index, name in enumerate(names)
        ])
        outside = AuctionWatchLot.objects.create(source="Other", source_lot_id="unexpected",
                                                 artist="Joseph Beuys", event_at=event)
        params = {"day": "2026-12-04", "artists": "all"}
        data = self.client.get(reverse("auction_calendar_day_lots"), params).json()
        self.assertCountEqual([row["artist_source"] for row in data["lots"]], names)
        random = self.client.get(reverse("auction_calendar_random_lots"), params).json()
        self.assertEqual([row["id"] for row in random["lots"]], [outside.pk])

    def test_separate_after_credit_survives_a_style_reference_without_relabeling_the_lot(self):
        day = "2027-01-09"
        credit = "In the style of Utagawa Kuniyoshi and after Utagawa Hiroshige"
        ids = []
        for index, artist in enumerate((credit, credit.replace("and after", "and"), credit + " II")):
            lot = AuctionWatchLot.objects.create(
                source="Invaluable", source_lot_id=f"prints-{index}", artist=artist, random_lot=True,
                event_at=datetime(2027, 1, 9, 15, tzinfo=timezone.utc), title="2 Japanese Woodblock Prints",
            )
            ids.append(lot.pk)
        main = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        self.assertEqual([card["id"] for card in main], ids[:1])
        self.assertEqual(main[0]["artist_source"], credit)
        self.assertEqual(main[0]["attribution_label"], "After")
        self.assertEqual(main[0]["artist_artprice_visual_url"], "")
        random = self.client.get(reverse("auction_calendar_random_lots"), {"day": day}).json()["lots"]
        self.assertCountEqual([card["id"] for card in random], ids[1:])

    def test_day_scope_does_not_restrict_later_month_queries(self):
        other_day = AuctionWatchLot.objects.create(
            source="Invaluable", source_lot_id="next", artist="Andy Warhol",
            event_at=datetime(2026, 12, 4, 8, tzinfo=timezone.utc),
        )
        request = RequestFactory().get("/calendar/")
        bounds = (datetime(2026, 12, 3, 8, tzinfo=timezone.utc), other_day.event_at)
        day = calendar_views._calendar_display_lots(request, day_bounds=bounds)
        self.assertEqual(set(day.values_list("pk", flat=True)), self.visible)
        self.assertTrue(calendar_views._calendar_display_lots(request).filter(pk=other_day.pk).exists())

    @patch("secondstateapp.calendar_views._calendar_revision", return_value="sample-1")
    def test_only_calendar_summaries_are_shared_and_lot_changes_invalidate_them(self, revision):
        calendar_views._month_overviews.clear()
        self.addCleanup(calendar_views._month_overviews.clear)
        url = reverse("auction_calendar")
        params = {"day": self.day, "view": "catalog"}
        with patch.object(calendar_views, "_random_lots_by_day", wraps=calendar_views._random_lots_by_day) as build:
            page = self.client.get(url, params)
            self.assertEqual(page.context["synced_lot_count"], len(self.visible))
            pk = min(self.visible)
            with patch.object(calendar_views, "selected_queue_state", return_value={pk: {"status": "new"}}):
                refreshed = self.client.get(url, {**params, "view": "research", "lot": pk})
            self.assertEqual(build.call_count, 1)
            row = next(item for item in refreshed.context["calendar_data"][self.day] if item["id"] == pk)
            self.assertTrue(row["research_queue_selected"])
            self.assertIn("no-store", refreshed["Cache-Control"])
            all_saved = self.client.get(url, {**params, "artists": "all"})
            self.assertEqual(all_saved.context["synced_lot_count"], len(self.visible))
            self.assertEqual(build.call_count, 1)
            AuctionWatchLot.objects.filter(pk=pk).update(artist="Unknown", artist_watchlist_name="")
            revision.return_value = "sample-2"
            changed = self.client.get(url, params)
            self.assertEqual(changed.context["synced_lot_count"], len(self.visible) - 1)
            self.assertEqual(build.call_count, 2)

    @patch("secondstateapp.calendar_views.timezone.now", return_value=datetime(2026, 12, 1, tzinfo=timezone.utc))
    def test_default_and_all_saved_use_same_scope_across_views(self, _now):
        expected = self.visible
        for scope in ({}, {"artists": "all"}):
            with self.subTest(scope=scope):
                params = {"day": self.day, **scope}
                month = self.client.get(reverse("auction_calendar"), {**params, "view": "catalog"})
                self.assertEqual(month.context["synced_lot_count"], len(expected))
                self.assertEqual(month.context["calendar_day_counts"][self.day]["lots"], len(expected))
                self.assertEqual(sum(sale["lot_count"] for sale in month.context["upcoming_groups"]), len(expected))
                inline = month.context["calendar_data"][self.day]
                self.assertEqual({row["id"] for row in inline}, expected)
                self.assertNotIn("Unrelated Creator", {row["artist_source"] for row in inline})
                for endpoint in ("auction_calendar_day_lots", "auction_calendar_usd_prices"):
                    response = self.client.get(reverse(endpoint), params)
                    self.assertEqual({row["id"] for row in response.json()["lots"]}, expected)
                self.assertNotContains(month, "Show all saved lots")
                self.assertEqual(month.context["random_lots_count"], len(self.other))
                for extra in ({}, {"prices": "usd"}):
                    random = self.client.get(reverse("auction_calendar_random_lots"), {**params, **extra}).json()
                    self.assertEqual({row["id"] for row in random["lots"]}, self.other)
        self.assertEqual(AuctionWatchLot.objects.count(), len(self.visible | self.other))

    def test_saved_research_link_to_an_untracked_lot_opens_its_dossier(self):
        lot_id = min(self.other)
        for scope in ({}, {"collection": "random"}, {"artists": "all"}):
            params = {"day": self.day, "view": "research", "lot": lot_id, "look": "dossier", **scope}
            page = self.client.get(reverse("auction_calendar"), params)
            self.assertEqual(page.status_code, 200)
            day = self.client.get(reverse("auction_calendar_day_lots"), params).json()
            for dossier in (day["retained_research_lot"], page.context["retained_research_lot"]):
                self.assertEqual(dossier["id"], lot_id)
                self.assertTrue(dossier["random_research"])
            for lots in (day["lots"], page.context["calendar_data"][self.day]):
                self.assertEqual({row["id"] for row in lots}, self.visible)
        prices = self.client.get(reverse("auction_calendar_usd_prices"), {
            "day": self.day, "collection": "random", "view": "research", "lot": lot_id,
        }).json()
        self.assertEqual([row["id"] for row in prices["lots"]], [lot_id])
        other_day = self.client.get(reverse("auction_calendar_day_lots"), {**params, "day": "2026-12-04"}).json()
        self.assertIsNone(other_day["retained_research_lot"])
