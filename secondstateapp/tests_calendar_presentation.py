import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import get_script_prefix, reverse, set_script_prefix

from . import artist_research_registry
from .calendar_views import _catalog_rows, _group_lots, _lot_json, _with_catalog_details
from .models import AuctionWatchLot
from .tests_calendar import CALENDAR_ZONE, stored_analysis, watch_lot
from .tests_liveart_artist_links import bookmarks


@override_settings(CALENDAR_TIME_ZONE="America/Los_Angeles")
class CalendarPresentationTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("presentation-admin", is_staff=True))

    def test_catalog_reuses_routes_and_artist_files_only_within_each_response(self):
        for i, name in enumerate(("Jane Example", "Another Artist", "Jane Example")):
            watch_lot(source_lot_id=str(i), artist=name, artist_watchlist_name=name)
        lots = list(_with_catalog_details(AuctionWatchLot.objects.order_by("id")))
        self.addCleanup(set_script_prefix, get_script_prefix())
        with TemporaryDirectory() as directory, self.settings(BASE_DIR=Path(directory)):
            docs = Path(directory) / "docs"
            docs.mkdir()
            for prefix, url in (("/tenant/0/", ""), ("/other/", "https://www.liveart.ai/artists/abc123/jane-example")):
                set_script_prefix(prefix)
                if url:
                    (docs / "artist-links.html").write_text(bookmarks(("Jane Example", url)), encoding="utf-8")
                with patch("secondstateapp.calendar_views.reverse", wraps=reverse) as routes, \
                        patch.object(artist_research_registry, "_signature", wraps=artist_research_registry._signature) as files:
                    rows, _ = _catalog_rows(RequestFactory().get("/"), lots, CALENDAR_ZONE, set(), {})
                self.assertEqual(routes.call_count, len({call.args[0] for call in routes.call_args_list}))
                self.assertCountEqual([call.args[0].name for call in files.call_args_list],
                                      ["artist-links.html", "artprice-artist-links.json"])
                self.assertEqual(rows[0]["artist_liveart_url"], url)
                for lot, row in zip(lots, rows):
                    expected = _lot_json(lot, CALENDAR_ZONE)
                    self.assertEqual({key: row[key] for key in expected}, expected)

    def test_screenshot_examples_render_cleanly_without_rewriting_source_or_links(self):
        cases = (
            ("James Ensor", "View of Ostend", "Ensor, James"),
            ("Roland Reed", "The Pottery Maker", "Reed, Roland"),
            ("Joseph Beuys", "Original source title", "Beuys, Joseph"),
            ("Joseph Beuys (German, 1921-1986)", "A complete source biography", "Beuys, Joseph (German, 1921-1986)"),
            ("Leonor Fini", "La gardienne", "Fini, Leonor"),
            ("Hubert Robert, Attributed to.", "Landscape", "Robert, Hubert, Attributed to."),
            ("Victor Vasarely", "§ Victor Vasarely (1906–1997), Sir-Ris Negatif, 1974", "Vasarely, Victor"),
            ("David Hockney", "§ David Hockney OM, CH, RA (1937–2026)", "Hockney, David"),
            ("Christo", "Â§ Christo & Jeanne Claude (Bulgarian/American, 1935–2020) Wrapped Reichstag; Berlin and The wall", "Christo"),
            ("Alexander (1898) Calder", "After Alexander Calder (1898–1976)", "Calder, Alexander"),
        )
        source_rows = []
        for index, (artist, title, expected_artist) in enumerate(cases):
            lot = watch_lot(source_lot_id=f"presentation-{index}", artist=artist, artist_watchlist_name=artist, title=title)
            lot.refresh_from_db()
            source_rows.append((lot.pk, artist, title))
            artprice = "https://www.artprice.com/artist/19928/joan-miro/lots/pasts"
            invaluable = "https://www.invaluable.com/search?artistName=Christo"
            with patch("secondstateapp.calendar_views.artist_research_urls", return_value=(artprice, invaluable)) as lookup:
                displayed = _lot_json(lot, CALENDAR_ZONE)
            lookup.assert_called_once_with(artist)
            self.assertEqual(displayed["artist"], expected_artist)
            self.assertEqual(displayed["artist_source"], artist)
            self.assertEqual(displayed["title"], title.removeprefix("Â§ ").removeprefix("§ "))
            self.assertEqual(displayed["artist_artprice_url"], artprice + "?idcategory=2&p=1&sort=datesale_desc")
            self.assertEqual(displayed["artist_invaluable_url"], invaluable)
            self.assertEqual(displayed["lot_url"], lot.lot_url)
            self.assertEqual(displayed["id"], lot.pk)

        response = self.client.get(reverse("auction_calendar"), {"month": "2026-07", "artists": "all"})
        self.assertEqual(response.status_code, 200)
        main = response.context["calendar_data"]["2026-07-25"]
        random = self.client.get(reverse("auction_calendar_random_lots"), {"day": "2026-07-25"}).json()["lots"]
        self.assertEqual(len(main), 5)
        self.assertCountEqual([r["id"] for r in main + random], [row[0] for row in source_rows])
        for pk, artist, title in source_rows:
            lot = AuctionWatchLot.objects.get(pk=pk)
            self.assertEqual((lot.artist, lot.artist_watchlist_name, lot.title), (artist, artist, title))

    def test_sale_summary_uses_surname_labels_and_clean_display_text(self):
        lots = [
            watch_lot(source_lot_id="group-hockney", artist="David Hockney", artist_watchlist_name="David Hockney",
                      auction_house="Dawsonâ€™s", sale_title="Prints &amp; Multiples"),
            watch_lot(source_lot_id="group-calder", artist="Alexander (1898) Calder", artist_watchlist_name="Alexander (1898) Calder"),
        ]
        groups = _group_lots(lots, CALENDAR_ZONE)
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["artists"], "Calder, Alexander; Hockney, David")
        self.assertEqual(groups[0]["auction_house"], "Dawson’s")
        self.assertEqual(groups[0]["sale_title"], "Prints & Multiples")
        self.assertEqual(groups[0]["lot_count"], 2)

    def test_new_surname_labels_keep_attribution_source_and_purchase_state(self):
        lot = watch_lot(
            artist="Joseph Beuys (1921-1986) d'après", artist_watchlist_name="Joseph Beuys",
            title="Untitled", won_by_us=True,
            artprice_url="https://www.artprice.com/artist/2485/joseph-beuys/lots/pasts",
        )
        lot.refresh_from_db()
        before = AuctionWatchLot.objects.filter(pk=lot.pk).values().get()
        with patch("secondstateapp.calendar_views.artist_research_urls", return_value=(lot.artprice_url, "")) as lookup:
            displayed = _lot_json(lot, CALENDAR_ZONE)
        lookup.assert_called_once_with("Joseph Beuys")
        self.assertEqual(displayed["artist"], "Beuys, Joseph")
        self.assertEqual(displayed["artist_source"], "Joseph Beuys")
        self.assertEqual(displayed["artist_sort_key"], "beuys, joseph")
        self.assertEqual(displayed["attribution_label"], "After")
        self.assertTrue(displayed["won_by_us"])
        self.assertEqual(displayed["artprice_url"], lot.artprice_url)
        self.assertEqual(displayed["lot_url"], lot.lot_url)
        self.assertEqual(AuctionWatchLot.objects.filter(pk=lot.pk).values().get(), before)

    @patch.dict(os.environ, {"CATALOG_API_KEY": "presentation-test-key"}, clear=False)
    def test_later_capture_still_displays_cleanly_and_preserves_research_identity(self):
        lot = watch_lot(artist="Joan Miró", artist_watchlist_name="Joan Miró", title="Original source title",
                        artprice_url="https://www.artprice.com/artist/19928/joan-miro/lots/pasts", won_by_us=True)
        analysis = stored_analysis(lot)
        payload = {"lots": [{
            "source": lot.source, "source_lot_id": lot.source_lot_id,
            "artist": lot.artist, "artist_watchlist_name": lot.artist_watchlist_name,
            "title": "Â§ Attributed to Joan MirÃ³ — Composition",
            "medium": "Lithograph &amp; aquatint", "auction_house": lot.auction_house,
            "sale_title": lot.sale_title, "lot_number": lot.lot_number,
            "end_at": lot.event_at.isoformat(), "lot_url": lot.lot_url, "sale_url": lot.sale_url,
            "currency": "USD", "current_bid": 500, "bid_count": 2,
            "last_seen_at": "2026-10-22T06:00:00Z", "status": "changed",
        }]}
        response = self.client.post(reverse("auction_calendar_sync"), data=json.dumps(payload),
                                    content_type="application/json", HTTP_X_API_KEY="presentation-test-key")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["updated"], 1)
        lot.refresh_from_db()
        self.assertEqual(AuctionWatchLot.objects.count(), 1)
        self.assertEqual(lot.artist, "Joan Miró")
        self.assertEqual(lot.title, payload["lots"][0]["title"])
        self.assertTrue(lot.won_by_us)
        self.assertEqual(lot.artprice_url, "https://www.artprice.com/artist/19928/joan-miro/lots/pasts")
        self.assertEqual(lot.max_bid_analysis.pk, analysis.pk)
        displayed = _lot_json(lot, CALENDAR_ZONE)
        self.assertEqual(displayed["artist"], "Miró, Joan")
        self.assertEqual(displayed["title"], "Attributed to Joan Miró — Composition")
        self.assertEqual(displayed["medium"], "Lithograph & aquatint")
        self.assertTrue(displayed["artist_sort_key"].startswith("miro"))
