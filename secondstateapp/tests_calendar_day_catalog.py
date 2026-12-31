import gzip
import json
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from .tests_calendar import CALENDAR_ZONE, watch_lot
from . import calendar_wright
from .calendar_house_bid_links import _HEFFEL_LINKS, verified_heffel_lot_url, verified_house_bid_links
from .calendar_rago import MANIFEST, SALE_START, SALE_URL
from .calendar_featured_sales import CAZA, JESCHKE, SIMPSON, SOULIS
from .calendar_catalog_scope import calendar_tracked_credit, is_regular_catalog_lot


@override_settings(
    CALENDAR_TIME_ZONE="America/Los_Angeles",
    AUCTION_EMAIL_SENDING_ENABLED=False,
)
class CalendarDayCatalogLinkTests(TestCase):
    def setUp(self):
        self.client.force_login(
            get_user_model().objects.create_user("day-catalog-admin", is_staff=True)
        )

    def random_cards(self, day):
        url = reverse("auction_calendar_random_lots")
        first = self.client.get(url, {"day": day}).json()
        rows = first["lots"]
        for page in range(2, first["pages"] + 1):
            rows.extend(self.client.get(url, {"day": day, "page": page}).json()["lots"])
        self.assertEqual(len(rows), first["total"])
        return rows

    def test_cuxhaven_tuesday_sale_keeps_prints_in_discoveries_and_protects_fresh_times(self):
        from importlib import import_module
        from django.apps import apps
        from django.db import connection
        from . import calendar_cuxhaven_378 as sale
        from .calendar_sales import calendar_event_at

        migrate = import_module("secondstateapp.migrations.0069_cuxhaven_tuesday").correct_day
        corrected = {}
        for item, (number, original, final) in sale.LISTINGS.items():
            category = "grafik-gerahmtes" if number.startswith("5") else "uebersee-asiatike-afrika-suedamerika-etc-"
            fields = dict(source=sale.HOUSE, auction_house=sale.HOUSE, sale_url=sale.SALE, is_all_day=False,
                          lot_url=f"https://www.auktionshalle-cuxhaven.com/{category}/print--id-{item}-item.html",
                          lot_number=number, source_lot_id=item)
            old = datetime.fromisoformat(f"2026-12-30T{original}Z")
            expected = datetime.fromisoformat(f"2026-12-29T{final}Z") if final else sale.OPENING
            self.assertEqual(calendar_event_at(old, **fields), expected)
            for change in (dict(sale_url=""), dict(lot_number="1"), dict(lot_url=fields["lot_url"] + "x"),
                           dict(source_lot_id="other"), dict(auction_house="Other"), dict(is_all_day=True)):
                self.assertEqual(calendar_event_at(old, **(fields | change)), old)
            row = watch_lot(**fields, event_at=old, artist="", artist_watchlist_name="", random_lot=True,
                            artprice_url="https://www.artprice.com/artist/123/example")
            corrected[row.pk] = row, expected
        schema = SimpleNamespace(connection=connection)
        migrate(apps, schema)
        migrate(apps, schema)
        cards = self.random_cards("2026-12-29")
        self.assertEqual(len(cards), 10)
        self.assertFalse(self.random_cards("2026-12-30"))
        for card in cards:
            row, expected = corrected[card["id"]]
            before = dict(vars(row))
            row.refresh_from_db()
            self.assertEqual({key for key in before if before[key] != vars(row)[key]}, {"event_at"})
            self.assertEqual(row.event_at, expected)
            self.assertTrue(card["ended"])
            if expected == sale.OPENING:
                self.assertEqual(card["arrival_schedule"]["kind"], "unavailable")
            else:
                self.assertEqual(datetime.fromisoformat(card["arrival_schedule"]["at"]), expected)
        fresh = old + timedelta(minutes=3)
        row.event_at = fresh
        row.save(update_fields=["event_at"])
        migrate(apps, schema)
        row.refresh_from_db()
        self.assertEqual(row.event_at, fresh)

    def test_heffel_lot_links_and_scheduled_closes_use_the_same_public_catalog_url(self):
        links = {}
        for identity, number, artist, hour, token in (
            ("1366418", "227", "David Brown Milne", 12, "Qd9G++Div"),
            ("1369067", "418", "Walter Joseph (W.J.) Phillips", 14, "xdP++6viau"),
        ):
            url = _HEFFEL_LINKS[identity, number][1]
            self.assertIn(token, url)
            lot = watch_lot(
                source="Heffel", auction_house="Heffel", source_lot_id=identity, lot_number=number,
                artist=artist, artist_watchlist_name="", event_at=datetime(2027, 1, 28, hour, tzinfo=CALENDAR_ZONE),
                sale_url="https://www.heffel.com/online", lot_url=url.replace("++", "+"),
            )
            links[lot.pk] = lot, url
            for changes in ({"source": "Invaluable"}, {"auction_house": "Other"}, {"lot_number": "228"},
                            {"source_lot_id": "other"}, {"event_at": lot.event_at + timedelta(hours=1)},
                            {"lot_url": url}, {"lot_url": lot.lot_url + "1"}, {"sale_url": ""}):
                with self.subTest(identity=identity, changes=changes):
                    self.assertFalse(verified_heffel_lot_url(SimpleNamespace(**(vars(lot) | changes))))

        cards = self.random_cards("2027-01-28")
        self.assertCountEqual([card["id"] for card in cards], links)
        for card in cards:
            lot, url = links[card["id"]]
            self.assertEqual((card["url"], card["lot_url"], card["arrival_schedule"]["source_url"]), (url,) * 3)
            self.assertEqual(datetime.fromisoformat(card["arrival_schedule"]["at"]), lot.event_at)
            lot.refresh_from_db()
            self.assertEqual(lot.lot_url, url.replace("++", "+"))

    def test_white_ware_and_ecce_homo_require_the_exact_credit_listing_and_tracked_artist(self):
        from catalogapp.tracked_artists import is_calendar_artist
        from .models import CalendarTrackedArtist

        expected = {}
        outside = []
        for source, ids, credit, artist, key, artprice in (
            ("Invaluable", ("208204938", "208204939"), "Patrick Caulfield RA",
             "Patrick Caulfield", "caulfield patrick", "42357"),
            ("Drouot", ("36639613", "36639619"), "Georges Grosz",
             "George Grosz", "george grosz", "12098"),
        ):
            for identity in ids:
                lot = watch_lot(source=source, source_lot_id=identity, artist=credit, artist_watchlist_name="")
                self.assertFalse(is_calendar_artist(credit, artist, frozenset(), source=source, source_lot_id=identity))
                self.assertFalse(is_calendar_artist("Other artist", artist, frozenset({key}),
                                                    source=source, source_lot_id=identity))
                expected[lot.pk] = credit, artprice
            CalendarTrackedArtist.objects.create(name=artist, identity=key)
            outside.append(watch_lot(source=source, source_lot_id="unverified", artist=credit,
                                     artist_watchlist_name=artist).pk)
            outside.append(watch_lot(source="Drouot" if source == "Invaluable" else "Invaluable",
                                     source_lot_id=ids[0], artist=credit, artist_watchlist_name="").pk)
        day = "2026-07-25"
        cards = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        self.assertCountEqual([card["id"] for card in cards], expected)
        self.assertCountEqual([card["id"] for card in self.random_cards(day)], outside)
        for card in cards:
            credit, artist_id = expected[card["id"]]
            self.assertEqual(card["artist_source"], credit)
            self.assertEqual(card["artist_artprice_visual_url"],
                             f"https://www.artprice.com/visual-search/search?filter_idartists={artist_id}&filter_idcategories=2")

    def test_qualified_credits_keep_their_labels_and_only_match_verified_lots(self):
        from .models import CalendarTrackedArtist

        CalendarTrackedArtist.objects.create(name="Wassily Kandinsky", identity="kandinsky wassily")
        CalendarTrackedArtist.objects.create(name="Léonard Tsuguharu Foujita", identity="foujita leonard tsuguharu")
        CalendarTrackedArtist.objects.create(name="Paul Klee", identity="klee paul")
        CalendarTrackedArtist.objects.create(name="Paul Gauguin", identity="gauguin paul")
        expected = {}
        for identity, credit, badge, artist_id in (
            ("36316611", "After Chagall", "After", "5240"),
            ("36629990", "SPACE INVADER", "", "225783"),
            ("36629991", "SPACE INVADER", "", "225783"),
            ("36629992", "SPACE INVADER", "", "225783"),
            ("208269066", "After Bansky, P.O.W. Printmaking", "After", "282428"),
            ("36566601", "PIRANESE, D'après - XXe SIECLE", "After", "22998"),
            ("208303326", "After Pablo Picasso by Jacques Villon", "After", ""),
            ("36570598", "Kandinsky and others", "", ""),
            ("36570730", "After Kandinsky, Marc and Rousseau", "After", ""),
            ("36501757", "Paul & Pola GAUGUIN", "", ""),
            ("36597854", "ARMAN Fernandez, d'après", "After", "788"),
            ("36597892", "CALDER Alexandre, d'après", "After", "4516"),
            ("36587776", "Kiyoshi Sato", "", "74678"),
            ("36579748", "u. a. nach Rembrandt", "After", ""),
            ("36522134", "Signed Pablo Picasso", "", "22796"),
            ("36495633", "Léonard FOUJITA", "", "10153"),
            ("36495634", "Léonard FOUJITA, d'après", "After", "10153"),
            ("36488854", "After Tsuguharu Foujita", "After", "10153"),
            ("bedot", "After FOUJITA Tsuguharu Léonard", "After", "10153"),
            ("pastor", "Léonard Tsuguharu FOUJITA (after)", "After", "10153"),
            ("klee", "After Paul Klee", "After", "15447"),
            ("flanders", "Leonard Foujita", "", "10153"),
        ):
            lot = watch_lot(source="Invaluable" if identity in {"flanders", "208303326", "208269066"} else "Drouot",
                            source_lot_id=identity, artist=credit, artist_watchlist_name="", random_lot=True)
            expected[lot.pk] = credit, badge, artist_id
        others = [
            watch_lot(source=source, source_lot_id=identity, artist=credit, artist_watchlist_name="Wassily Kandinsky")
            for source, identity, credit in (
                ("Invaluable", "36629990", "SPACE INVADER"),
                ("Drouot", "different-print", "After Chagall"),
                ("Drouot", "another-poster", "SPACE INVADER"),
                ("Invaluable", "another-print", "After Bansky, P.O.W. Printmaking"),
                ("Drouot", "208269066", "After Bansky, P.O.W. Printmaking"),
                ("Invaluable", "36566601", "PIRANESE, D'après - XXe SIECLE"),
                ("Drouot", "208303326", "After Pablo Picasso by Jacques Villon"),
                ("Drouot", "other-print", "PIRANESE, D'après - XXe SIECLE"),
                ("Invaluable", "36570598", "Kandinsky and others"),
                ("Invaluable", "36501757", "Paul & Pola GAUGUIN"),
                ("Drouot", "unverified", "ARMAN Fernandez, d'après"),
                ("Drouot", "other-artist", "Kiyoshi Sato"),
                ("Drouot", "different", "Kandinsky and others"),
                ("Drouot", "other", "Signed Pablo Picasso"),
                ("Drouot", "blank", ""),
            )
        ]
        day = "2026-07-25"
        cards = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        self.assertCountEqual([card["id"] for card in cards], expected)
        self.assertCountEqual([card["id"] for card in self.random_cards(day)], [lot.pk for lot in others])
        for card in cards:
            credit, badge, artist_id = expected[card["id"]]
            self.assertEqual((card["artist_source"], card["attribution_label"]), (credit, badge))
            url = f"https://www.artprice.com/visual-search/search?filter_idartists={artist_id}&filter_idcategories=2"
            self.assertEqual(card["artist_artprice_visual_url"], url if artist_id else "")

    def test_reproduction_and_joint_credits_keep_the_complete_credit(self):
        renoir = "After Pierre-Auguste Renoir by Fine Art Inc., Canada"
        pair = "Hokusai (1760 - 1849) and Hiroshige (1797 - 1858)"
        for identity, credit in (("208269086", renoir), ("1231784", pair), ("other", "After Sophie Renoir")):
            watch_lot(source="Fuji Arts" if identity == "1231784" else "Invaluable",
                      source_lot_id=identity, artist=credit, artist_watchlist_name="", random_lot=True)
        day = "2026-07-25"
        cards = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        by_credit = {card["artist_source"]: card for card in cards}
        self.assertCountEqual(by_credit, [renoir, pair])
        self.assertEqual(by_credit[renoir]["attribution_label"], "After")
        self.assertEqual(by_credit[renoir]["artist_artprice_visual_url"],
                         "https://www.artprice.com/visual-search/search?filter_idartists=24156&filter_idcategories=2")
        self.assertFalse(by_credit[pair]["artist_artprice_visual_url"])
        self.assertEqual([card["artist_source"] for card in self.random_cards(day)], ["After Sophie Renoir"])

    def test_ting_variants_resolve_only_for_the_two_verified_prints(self):
        for source, identity, day, number, credit in (
            ("Invaluable", "208372105", 9, "295", "Walesse Ting"),
            ("Drouot", "36646038", 25, "865", "Wallace TING"),
        ):
            event = datetime(2027, 1, day, 8, tzinfo=CALENDAR_ZONE)
            date = event.date().isoformat()
            fields = dict(source=source, artist=credit, artist_watchlist_name="", event_at=event,
                          lot_number=number, random_lot=True)
            work = watch_lot(**fields, source_lot_id=identity, artprice_url="https://www.artprice.com/saved-example")
            other = watch_lot(**fields, source_lot_id=identity + "0")
            card, = self.client.get(reverse("auction_calendar_day_lots"), {"day": date}).json()["lots"]
            self.assertEqual((card["id"], card["artist"], card["calendar_day"]), (work.pk, "Ting, Walasse", date))
            self.assertEqual(card["artist_artprice_visual_url"],
                             "https://www.artprice.com/visual-search/search?filter_idartists=28448&filter_idcategories=2")
            self.assertEqual([row["id"] for row in self.random_cards(date)], [other.pk])
            work.refresh_from_db()
            self.assertEqual((work.artist, work.artist_watchlist_name, work.artprice_url),
                             (credit, "", "https://www.artprice.com/saved-example"))

    def test_magna_calder_short_credit_is_specific_to_each_verified_listing(self):
        day = "2026-12-30"
        sale = dict(source="Drouot", auction_house="Magna Art Auctions",
                    event_at=datetime(2026, 12, 30, 8, tzinfo=CALENDAR_ZONE),
                    sale_url="https://drouot.com/en/v/189887", artist="CALDER",
                    artist_watchlist_name="", random_lot=True)
        waves = watch_lot(**sale, source_lot_id="36520527", lot_number="1100", title="The Waves",
                          artprice_url="https://www.artprice.com/saved-example")
        other = watch_lot(**sale, source_lot_id="36520528", lot_number="1101")
        same_id = watch_lot(**(sale | {"source": "Invaluable"}), source_lot_id="36520527")
        changed = watch_lot(**(sale | {"artist": "Alexander Stirling Calder"}), source_lot_id="36520593")
        blank = watch_lot(**(sale | {"artist": "", "artist_watchlist_name": "Alexander Calder"}),
                          source_lot_id="36520613")
        tracked = calendar_tracked_credit()
        self.assertTrue(is_regular_catalog_lot(waves, tracked))
        excluded = (other, same_id, changed, blank)
        self.assertFalse(any(is_regular_catalog_lot(lot, tracked) for lot in excluded))
        grid = self.client.get(reverse("auction_calendar"), {"day": day}).context
        self.assertEqual(grid["calendar_day_counts"][day], {"lots": 1, "oliver_lots": 0})
        self.assertEqual(grid["random_lots_by_day"][day], 4)
        card, = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        self.assertEqual((card["id"], card["artist"], card["calendar_day"]), (waves.pk, "Calder, Alexander", day))
        self.assertEqual(card["artist_artprice_visual_url"],
                         "https://www.artprice.com/visual-search/search?filter_idartists=4516&filter_idcategories=2")
        self.assertCountEqual([row["id"] for row in self.random_cards(day)], [lot.pk for lot in excluded])
        waves.refresh_from_db()
        self.assertEqual((waves.artist, waves.artist_watchlist_name, waves.artprice_url),
                         ("CALDER", "", "https://www.artprice.com/saved-example"))

    def test_reproductions_and_portfolio_contributors_require_verified_source_ids(self):
        expected = {}
        for source, identity, credit, artist_id in (
            ("Drouot", "36316580", "After Chagall", "5240"),
            ("Drouot", "36316583", "After Picasso", "22796"),
            ("Drouot", "36316619", "After Miro", "19928"),
            ("Drouot", "36562988", "After Picasso", "22796"),
            ("Invaluable", "208215272", "Chagall and Stuart Egnal", ""),
        ):
            lot = watch_lot(source=source, source_lot_id=identity, artist=credit, artist_watchlist_name="")
            expected[lot.pk] = credit, artist_id
        other = watch_lot(source="Drouot", source_lot_id="unverified", artist="After Picasso",
                          artist_watchlist_name="Pablo Picasso")
        day = "2026-07-25"
        cards = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        self.assertCountEqual([card["id"] for card in cards], expected)
        self.assertEqual([card["id"] for card in self.random_cards(day)], [other.pk])
        for card in cards:
            credit, artist_id = expected[card["id"]]
            if artist_id:
                self.assertEqual(card["attribution_label"], "After")
                self.assertIn(f"filter_idartists={artist_id}&", card["artist_artprice_visual_url"])
            else:
                self.assertEqual(card["artist_source"], credit)
                self.assertFalse(card["artist_artprice_visual_url"])

    def test_short_after_credit_preserves_qualification(self):
        lot = watch_lot(source="Drouot", source_lot_id="36570605", artist="After Degas", artist_watchlist_name="")
        card, = self.client.get(reverse("auction_calendar_day_lots"), {"day": "2026-07-25"}).json()["lots"]
        self.assertEqual((card["id"], card["artist_source"], card["attribution_label"]),
                         (lot.pk, "Edgar Degas", "After"))

    def test_cnock_murakami_credit_and_title_mention_have_separate_destinations(self):
        day = "2026-12-20"
        sale = dict(source="Drouot", auction_house="Cnock", event_at=datetime(2026, 12, 20, 6, tzinfo=CALENDAR_ZONE),
                    sale_title="Cnock Modern Art Sale", sale_url="", artist_watchlist_name="", random_lot=True)
        other = watch_lot(**{**sale, "artist_watchlist_name": "Takashi Murakami", "random_lot": False},
                          source_lot_id="36444785", lot_number="437", artist="Takashi Murakami, drawn on the plate",
                          title="Offset lithograph, 80/300")
        print_lot = watch_lot(**sale, source_lot_id="36444786", lot_number="438", artist="Murakami",
                              title="Offset lithograph, 115/300")
        roy = watch_lot(**sale, source_lot_id="36444787", lot_number="439", artist="Brian ROY, signed on the plate",
                        title="Marilyn Balloon-Murakami")

        self.assertTrue(is_regular_catalog_lot(print_lot, calendar_tracked_credit()))
        rows = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        self.assertCountEqual([row["id"] for row in rows], [other.pk, print_lot.pk])
        self.assertEqual({row["artist"] for row in rows}, {"Murakami, Takashi"})
        card = next(row for row in rows if row["id"] == print_lot.pk)
        self.assertIn("/144846/takashi-murakami/", card["artist_artprice_url"])
        self.assertEqual(parse_qs(urlsplit(card["artist_artprice_visual_url"]).query),
                         {"filter_idartists": ["144846"], "filter_idcategories": ["2"]})
        self.assertEqual([row["id"] for row in self.random_cards(day)], [roy.pk])
        print_lot.refresh_from_db()
        self.assertEqual((print_lot.artist, print_lot.artist_watchlist_name), ("Murakami", ""))

    def test_fuji_early_close_preserves_original_day_and_source_clock(self):
        event = datetime.fromisoformat("2026-12-27T18:27Z")
        lot = watch_lot(
            source="Fuji Arts", auction_house="Fuji Arts", source_lot_id="1232228", lot_number="1232228",
            artist="Kiyochika (1847 - 1915)", artist_watchlist_name="", event_at=event,
            sale_url="https://www.fujiarts.com/japanese-print-auctions",
            lot_url="https://www.fujiarts.com/meiji-era-japanese-prints/kiyochika/1232228-the-kanei-to-shoho-era",
        )
        card, = self.random_cards("2026-12-27")
        self.assertEqual(card["id"], lot.pk)
        self.assertTrue(card["ended"])
        self.assertEqual(card["time"], "Closed early")
        self.assertEqual(card["arrival_schedule"], {"kind": "unavailable", "closed_early": True})
        self.assertEqual(card["event_at"], event.isoformat())
        lot.refresh_from_db()
        self.assertTrue(lot.active)
        self.assertEqual(lot.event_at, event)

    def test_hudson_first_close_matches_grid_and_cards_without_moving_lots(self):
        day = "2027-01-10"
        event = datetime.fromisoformat("2027-01-10T15:00Z")
        sale = "https://drouot.com/en/v/190203"
        for number, artist in (("54", "Henri de Toulouse-Lautrec (after)"), ("55", "Henri Rousseau")):
            item = str(36584347 + int(number))
            watch_lot(source="Drouot", source_lot_id=item, lot_number=number,
                      lot_url=f"https://drouot.com/en/l/{item}", sale_url=sale,
                      auction_house="COLLECTive Hudson", sale_title="", event_at=event,
                      artist=artist, artist_watchlist_name="")
        response = self.client.get(reverse("auction_calendar"), {"day": day})
        sales = response.context["calendar_sales_data"][day]
        self.assertEqual([(s["time_label"], s["lot_count"], s["sale_url"]) for s in sales],
                         [("8:00 AM", 1, sale)])
        self.assertEqual(response.context["oliver_calendar_sales_data"][day], [])
        main = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        random = self.random_cards(day)
        self.assertEqual([[row["lot_number"] for row in rows] for rows in (main, random)], [["54"], ["55"]])
        for row in main + random:
            self.assertEqual(row["arrival_schedule"]["kind"], "closing_start")
            self.assertEqual(row["time"], "8:00 AM")
            self.assertEqual(row["event_at"], event.isoformat())
            self.assertEqual(row["calendar_day"], day)

    def test_wright_links_preserved_across_roster_and_random_lots(self):
        day = "2026-12-16"
        expected = {}
        for number in range(100, 308):
            lot = watch_lot(
                source_lot_id=str(208014212 + number - 100), lot_number=str(number),
                auction_house="Wright", event_at=calendar_wright.START,
                sale_title="", sale_url=calendar_wright.INVALUABLE if number % 2 else "",
                lot_url=f"https://www.invaluable.com/auction-lot/work-{number}-c-1234567890",
                artist={100: "Joan Miró", 101: ""}.get(number, "Louise Nevelson"),
                artist_watchlist_name="Joan Miró", random_lot=number == 100,
            )
            expected[lot.pk] = lot
        response = self.client.get(reverse("auction_calendar"), {"month": "2026-12", "day": day})
        for scope in ("calendar_sales_data", "oliver_calendar_sales_data"):
            self.assertEqual([(sale["sale_url"], sale["lot_count"]) for sale in response.context[scope][day]],
                             [(calendar_wright.URL, 1)])
        rows = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        self.assertEqual([row["lot_number"] for row in rows], ["100"])
        combined = rows + self.random_cards(day)
        self.assertCountEqual([row["id"] for row in combined], expected)
        for row in combined:
            original = expected[row["id"]]
            self.assertEqual(row["wright_lot_url"], f"{calendar_wright.URL}/{original.lot_number}")
            self.assertEqual(row["url"], original.lot_url)
            self.assertTrue(row["oliver_house"])
            self.assertEqual((row["numbering_baseline"], row["sale_title"]), (100, calendar_wright.TITLE))

    def test_wright_links_require_the_verified_sale_and_number_pair(self):
        day = "2026-12-16"
        common = dict(auction_house="Wright", event_at=calendar_wright.START, sale_url=calendar_wright.INVALUABLE,
                      artist="Louise Nevelson", artist_watchlist_name="")
        valid = watch_lot(**(common | {"artist": "Joan Miró"}), source_lot_id="208014230", lot_number="118")
        watch_lot(**common, source_lot_id="208014231", lot_number="119", superseded_by=valid, active=False)
        others = [
            watch_lot(**(common | changes), source_lot_id=identity, lot_number=number)
            for identity, number, changes in (
                ("wrong-id", "118", {}), ("208014232", "118", {}),
                ("208014233", "121", {"source": "Drouot"}),
                ("208014234", "122", {"sale_url": "https://www.invaluable.com/catalog/another"}),
                ("208014235", "123", {"auction_house": "Other"}),
                ("208014236", "124", {"event_at": calendar_wright.START + timedelta(hours=1)}),
            )
        ]
        tracked = calendar_tracked_credit()
        self.assertTrue(is_regular_catalog_lot(valid, tracked))
        self.assertFalse(any(is_regular_catalog_lot(lot, tracked) for lot in others))
        rows = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        self.assertEqual([row["id"] for row in rows], [valid.pk])
        self.assertEqual(rows[0]["wright_lot_url"], f"{calendar_wright.URL}/118")
        random = self.random_cards(day)
        self.assertCountEqual([row["id"] for row in random], [lot.pk for lot in others])
        self.assertFalse(any("wright_lot_url" in row for row in random))

    def test_rago_sale_links_do_not_override_the_roster_in_either_catalog(self):
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual({r["lot_number"] for r in manifest}, {str(n) for n in range(100, 325)})
        expected = {}
        for entry in manifest:
            lot = watch_lot(source=entry["source"], source_lot_id=entry["source_lot_id"],
                            lot_number=entry["lot_number"], auction_house="Rago Arts and Auction Center",
                            artist="Joan Miró" if not expected else "Off-roster artist", artist_watchlist_name="", sale_title="", sale_url="",
                            event_at=SALE_START, random_lot=True)
            expected[lot.pk] = entry
        outsider = watch_lot(artist="Off-roster artist", artist_watchlist_name="", event_at=SALE_START,
                             lot_number="100", auction_house="Rago Arts and Auction Center", sale_url=SALE_URL)
        self.assertFalse(is_regular_catalog_lot(outsider, calendar_tracked_credit()))
        response = self.client.get(reverse("auction_calendar"), {
            "month": "2026-12", "day": "2026-12-03", "view": "catalog",
        })
        context = response.context
        for calendar in ("calendar_sales_data", "oliver_calendar_sales_data"):
            groups = context[calendar]["2026-12-03"]
            self.assertEqual([(g["lot_count"], g["sale_url"]) for g in groups], [(1, SALE_URL)])
        data = context["calendar_data"]["2026-12-03"]
        self.assertEqual([row["id"] for row in data], [next(iter(expected))])
        random = self.random_cards("2026-12-03")
        self.assertEqual(len(random), 225)
        self.assertIn(outsider.pk, {r["id"] for r in random})
        combined = data + [r for r in random if r["id"] != outsider.pk]
        self.assertCountEqual([row["id"] for row in combined], expected)
        for row in combined:
            entry = expected[row["id"]]
            self.assertTrue(row["oliver_house"])
            self.assertEqual(row["rago_lot_url"], f"{SALE_URL}/{row['lot_number']}")
            self.assertTrue(row["artist_artprice_url"] or row["sale_artprice_links"] or row["artist_artprice_search_url"])
            if entry.get("artprice_artist_url"):
                self.assertEqual(row["artist_artprice_url"], entry["artprice_artist_url"])
            self.assertEqual(row["sale_artprice_links"], entry.get("artprice_links", []))
            if entry.get("artprice_links"):
                self.assertEqual([link["artist"] for link in row["artprice_visual_links"]],
                                 [link["artist"] for link in entry["artprice_links"] if link.get("kind") == "artist"])

    def test_soulis_print_selection_and_links_preserve_other_lots_in_the_session(self):
        manifest = json.loads(SOULIS.manifest.read_text(encoding="utf-8"))
        numbers = {int(row["lot_number"]) for row in manifest}
        self.assertEqual(numbers, {300, 301, *range(304, 346), 350, 356, 368, 370, 412, 491})
        self.assertEqual(len(numbers), len(manifest))
        self.assertEqual(len({row["lot_url"] for row in manifest}), len(manifest))
        day = "2026-12-05"
        expected = {}
        for entry in manifest:
            lot = watch_lot(
                source=entry["source"], source_lot_id=entry["source_lot_id"], lot_number=entry["lot_number"],
                event_at=SOULIS.start, auction_house="Soulis Auctions",
                artist="Joan Miró" if not expected else "Off-roster", artist_watchlist_name="",
                sale_url="", sale_title="", random_lot=True,
            )
            expected[lot.pk] = entry
        sale = {"auction_house": "Soulis Auctions", "event_at": SOULIS.start,
                "sale_url": "https://www.invaluable.com/catalog/ZY8HB04842", "medium": "Sculpture"}
        saved = watch_lot(**sale, source_lot_id="207432446", lot_number="302", artist="", artist_watchlist_name="",
                          random_lot=True)
        tracked = watch_lot(**sale, source_lot_id="207432450", lot_number="303", artist="Victor Vasarely",
                            artist_watchlist_name="Victor Vasarely", won_by_us=True)
        existing = type(saved).objects.filter(pk__in=[saved.pk, tracked.pk]).order_by("pk")
        before = list(existing.values())
        entry = manifest[0]
        self.assertIsNone(SOULIS.lot(entry["source"], entry["source_lot_id"], SALE_START))
        self.assertIsNone(SOULIS.lot("Other provider", entry["source_lot_id"], SOULIS.start))
        response = self.client.get(reverse("auction_calendar"), {"day": day, "view": "oliver"})
        data = response.context["calendar_data"][day]
        scoped = {row["id"]: row for row in data if row["oliver_house"]}
        self.assertEqual(set(scoped), {next(iter(expected))})
        self.assertEqual({row["id"] for row in data}, set(scoped) | {tracked.pk})
        self.assertNotIn("soulis_lot_url", next(row for row in data if row["id"] == tracked.pk))
        for scope in ("calendar_sales_data", "oliver_calendar_sales_data"):
            groups = [g for g in response.context[scope][day] if g["sale_url"] == SOULIS.url]
            self.assertEqual([(g["lot_count"], g["sale_title"]) for g in groups], [(1, SOULIS.title)])
        random = self.random_cards(day)
        self.assertCountEqual([r["id"] for r in random], (set(expected) - set(scoped)) | {saved.pk})
        self.assertNotIn("soulis_lot_url", next(r for r in random if r["id"] == saved.pk))
        for row in [*scoped.values(), *(r for r in random if r["id"] != saved.pk)]:
            pk = row["id"]
            self.assertEqual(row["soulis_lot_url"], expected[pk]["lot_url"])
            self.assertEqual(urlsplit(row["soulis_lot_url"]).netloc, "us.bidspirit.com")
            self.assertEqual(row["numbering_baseline"], 300)
        self.assertEqual(list(existing.values()), before)

    def test_jeschke_prints_use_invaluable_and_exclude_unselected_lots(self):
        manifest = json.loads(JESCHKE.manifest.read_text(encoding="utf-8"))
        self.assertEqual(len(manifest), 768)
        self.assertEqual(len(JESCHKE.lots), len(manifest))
        self.assertEqual({row["source"] for row in manifest}, {"Invaluable"})
        first, last = manifest[0], manifest[-1]
        sale = {
            "event_at": JESCHKE.start, "auction_house": "Jeschke Jadi Auctions Berlin GmbH",
            "sale_title": "", "sale_url": "", "artist_watchlist_name": "", "random_lot": True,
        }
        uncredited = watch_lot(**sale, source_lot_id=first["source_lot_id"], lot_number=first["lot_number"],
                               artist="", lot_url="")
        off_roster = watch_lot(**sale, source_lot_id=last["source_lot_id"], lot_number=last["lot_number"],
                               artist="Off-roster printmaker", lot_url=last["lot_url"],
                               image_url="https://image.invaluable.com/housePhotos/Jeschke/23/810123/H0123-L123.jpg")
        unrelated = watch_lot(**sale, source_lot_id="outside-selection", artist="", medium="Painting")
        watch_lot(**{**sale, "sale_url": "https://drouot.com/en/v/188842"}, source="Drouot",
                  source_lot_id="36000001", lot_url="https://drouot.com/en/l/36000001-print",
                  lot_number=last["lot_number"], artist="Joan Miró", superseded_by=off_roster, active=False)
        self.assertIsNone(JESCHKE.lot("Drouot", first["source_lot_id"], JESCHKE.start))
        self.assertIsNone(JESCHKE.lot("Invaluable", first["source_lot_id"], CAZA.start))
        tracked = calendar_tracked_credit()
        self.assertFalse(is_regular_catalog_lot(uncredited, tracked))
        listed = watch_lot(**sale, source_lot_id=manifest[1]["source_lot_id"],
                           lot_number=manifest[1]["lot_number"], artist="Joan Miró")
        self.assertFalse(is_regular_catalog_lot(unrelated, tracked))
        day = "2026-12-12"
        response = self.client.get(reverse("auction_calendar"), {"day": day, "view": "catalog"})
        group, = response.context["calendar_sales_data"][day]
        self.assertEqual((group["sale_url"], group["sale_title"], group["lot_count"]), (JESCHKE.url, JESCHKE.title, 1))
        self.assertEqual(response.context["oliver_calendar_sales_data"][day], [])
        data = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()
        self.assertEqual([row["id"] for row in data["lots"]], [listed.pk])
        self.assertEqual(response.context["random_lots_count"], 3)
        rows = {row["id"]: row for row in self.random_cards(day)}
        self.assertEqual(set(rows), {uncredited.pk, off_roster.pk, unrelated.pk})
        self.assertEqual(rows[uncredited.pk]["lot_url"], first["lot_url"])
        self.assertEqual(rows[off_roster.pk]["lot_url"], last["lot_url"])
        for lot in (uncredited, off_roster):
            self.assertEqual(rows[lot.pk]["sale_url"], JESCHKE.url)

    def test_caza_prints_share_one_sale_in_both_calendars(self):
        sale = {"source": "Invaluable", "auction_house": "Caza Sikes", "event_at": CAZA.start,
                "artist_watchlist_name": "", "sale_title": "", "sale_url": "", "random_lot": True}
        koitsu = watch_lot(**sale, source_lot_id="207571659", lot_number="146", artist="Tuschiya Koitsu")
        group = watch_lot(**sale, source_lot_id="207571685", lot_number="172", artist="Hiroshige and others")
        painting = watch_lot(**sale, source_lot_id="207571660", lot_number="147", artist="Kinichiro Ishikawa")
        drawing = watch_lot(**{**sale, "sale_url": CAZA.url}, source_lot_id="207571657", lot_number="144",
                            artist="Gustave Baumann")
        day = "2026-12-08"
        response = self.client.get(reverse("auction_calendar"), {"day": day, "view": "oliver"})
        lots = {row["id"]: row for row in response.context["calendar_data"][day]}
        self.assertEqual(set(lots), {koitsu.pk, group.pk, drawing.pk})
        self.assertFalse(lots[drawing.pk]["oliver_house"])
        for row in (lots[koitsu.pk], lots[group.pk]):
            self.assertEqual(row["oliver_house_name"], "Caza Sikes")
            self.assertEqual(urlsplit(row["caza_lot_url"]).netloc, "www.cazasikes.com")
        self.assertEqual(lots[koitsu.pk]["artist"], "Tsuchiya, Koitsu")
        self.assertIn("/121690/tsuchiya-koitsu/", lots[koitsu.pk]["artist_artprice_url"])
        self.assertEqual(lots[group.pk]["artist"], "Hiroshige and others")
        self.assertEqual(lots[group.pk]["sale_artprice_links"][0]["artist"], "Hiroshige")
        self.assertEqual(lots[group.pk]["artprice_visual_links"], [{
            "artist": "Hiroshige",
            "url": "https://www.artprice.com/visual-search/search?filter_idartists=13564&filter_idcategories=2",
        }])
        for scope, count in (("calendar_sales_data", 3), ("oliver_calendar_sales_data", 2)):
            groups = response.context[scope][day]
            self.assertEqual([(g["sale_url"], g["lot_count"]) for g in groups], [(CAZA.url, count)])
        random = self.client.get(reverse("auction_calendar_random_lots"), {"day": day}).json()
        self.assertEqual([row["id"] for row in random["lots"]], [painting.pk])
        self.assertIsNone(CAZA.lot("Drouot", koitsu.source_lot_id, CAZA.start))
        self.assertIsNone(CAZA.lot("Invaluable", koitsu.source_lot_id, SOULIS.start))

    def test_caza_woodblock_group_keeps_one_lot_with_individual_design_links(self):
        source_credit = "Suzuki Hatunobu, Utamaro and others"
        lot = watch_lot(source="Invaluable", source_lot_id="207571683", auction_house="Caza Sikes",
                        event_at=CAZA.start, lot_number="170", artist=source_credit, artist_watchlist_name="")
        day = "2026-12-08"
        for view in ("catalog", "oliver"):
            response = self.client.get(reverse("auction_calendar"), {"day": day, "view": view})
            self.assertEqual(response.context["calendar_data"][day], [])
        row, = self.random_cards(day)
        self.assertEqual((row["id"], row["artist_source"]), (lot.pk, source_credit))
        self.assertEqual([d["artist"] for d in row["designs"]], [
            "Suzuki, Harunobu", "Utagawa, Hiroshige I", "Kitagawa, Utamaro", "Utagawa, Kunisada I", "Tokuriki, Tomikichirō",
        ])
        slugs = ["12869/harunobu-suzuki", "13564/hiroshige-ando", "29054/utamaro-kitagawa",
                 "66633/kunisada-i", "66132/tomikichiro-tokuriki"]
        self.assertEqual([d["url"] for d in row["designs"]], [
            f"https://www.artprice.com/artist/{slug}/lots/pasts?idcategory=2&p=1&sort=datesale_desc"
            for slug in slugs
        ])

    def test_simpson_links_follow_existing_cards_in_the_catalog_and_random_lots(self):
        entries = json.loads(SIMPSON.manifest.read_text(encoding="utf-8"))
        sale = {"auction_house": "Simpson Galleries, LLC", "event_at": SIMPSON.start}
        expected = {}
        original_urls = {}
        for entry, artist in zip(entries, ["Joan Miró", "Off-roster artist"]):
            lot = watch_lot(**sale, source=entry["source"], source_lot_id=entry["source_lot_id"],
                            lot_number=entry["lot_number"], artist=artist, artist_watchlist_name="",
                            lot_url=f"https://www.invaluable.com/auction-lot/test-{entry['source_lot_id']}",
                            random_lot=True)
            expected[lot.pk] = entry["lot_url"]
            original_urls[lot.pk] = lot.lot_url
        tracked, saved = expected
        unrelated = watch_lot(**sale, lot_number=entries[0]["lot_number"])
        original_urls[unrelated.pk] = unrelated.lot_url
        self.assertIsNone(SIMPSON.lot(entries[0]["source"], entries[0]["source_lot_id"], SOULIS.start))
        day = {"day": "2026-12-05"}
        regular = self.client.get(reverse("auction_calendar_day_lots"), day).json()["lots"]
        all_artists = self.client.get(reverse("auction_calendar_day_lots"), {**day, "artists": "all"}).json()["lots"]
        random = self.client.get(reverse("auction_calendar_random_lots"), day).json()["lots"]
        for rows, ids in ((regular, {tracked, unrelated.pk}), (all_artists, {tracked, unrelated.pk}),
                          (random, {saved})):
            self.assertEqual({row["id"] for row in rows}, ids)
            for row in rows:
                self.assertEqual(row.get("simpson_lot_url"), expected.get(row["id"]))
                self.assertEqual(row["url"], original_urls[row["id"]])
                self.assertFalse(row["oliver_house"])

    def test_abell_bidding_links_follow_the_verified_lots_and_existing_catalog_scope(self):
        entries = json.loads((Path(__file__).parent / "data" / "abell_holiday_20261211.json").read_text(encoding="utf-8"))
        self.assertEqual(len({entry["source_lot_id"] for entry in entries}), 22)
        day = {"day": "2026-12-11"}
        expected = {}
        original_urls = {}
        for entry in entries:
            number = entry["lot_number"]
            official = entry["lot_url"]
            self.assertEqual(urlsplit(official).netloc, "bid.abell.com")
            token = official.rsplit("_", 1)[1]
            lot = watch_lot(
                auction_house="Abell Auction", source_lot_id=entry["source_lot_id"], lot_number=number,
                event_at=datetime(2026, 12, 11, 9 if number == "111" else 12, 58, tzinfo=CALENDAR_ZONE),
                lot_url=f"https://www.invaluable.com/auction-lot/verified-{number}-c-{token}",
                sale_url="" if number == "111" else "https://www.invaluable.com/catalog/1HIW9Q4V0T",
                artist="Off-roster artist" if number == "118" else "Joan Miró",
                artist_watchlist_name="", random_lot=number == "118",
            )
            expected[lot.pk] = official
            original_urls[lot.pk] = lot.lot_url
            if number == "118":
                random_id = lot.pk
        unrelated = watch_lot(
            auction_house="Abell Auction", source_lot_id="207987044", lot_number="142",
            event_at=datetime(2026, 12, 11, 9, tzinfo=CALENDAR_ZONE),
            lot_url="https://www.invaluable.com/auction-lot/removed-142-c-be86333b12",
            sale_url="", artist="Off-roster artist", artist_watchlist_name="", random_lot=True,
        )
        original_urls[unrelated.pk] = unrelated.lot_url
        regular = self.client.get(reverse("auction_calendar_day_lots"), day).json()["lots"]
        all_saved = self.client.get(reverse("auction_calendar_day_lots"), {**day, "artists": "all"}).json()["lots"]
        random = self.client.get(reverse("auction_calendar_random_lots"), day).json()["lots"]
        for rows, ids in (
            (regular, set(expected) - {random_id}),
            (all_saved, set(expected) - {random_id}),
            (random, {random_id, unrelated.pk}),
        ):
            self.assertEqual({row["id"] for row in rows}, ids)
            for row in rows:
                self.assertEqual(row.get("abell_lot_url"), expected.get(row["id"]))
                self.assertEqual(row["url"], original_urls[row["id"]])
                self.assertFalse(row["oliver_house"])

    def test_abell_link_rejects_inconsistent_sale_or_lot_identity(self):
        known = {
            "source": "Invaluable", "source_lot_id": "207987013", "lot_number": "111",
            "auction_house": "Abell Auction", "event_at": datetime(2026, 12, 11, 9, tzinfo=CALENDAR_ZONE),
            "lot_url": "https://www.invaluable.com/auction-lot/freedom-kiss-111-c-8914aa882a",
            "sale_url": "https://www.invaluable.com/catalog/1HIW9Q4V0T",
        }
        self.assertEqual(
            verified_house_bid_links(SimpleNamespace(**known)),
            {"abell_lot_url": "https://bid.abell.com/auction-lot/mr-brainwash-french-b-1966-freedom-kiss_8914aa882a"},
        )
        for overrides in (
            {"source": "Drouot"}, {"source_lot_id": "another-lot"}, {"auction_house": "Another House"},
            {"event_at": datetime(2026, 12, 10, 23, tzinfo=CALENDAR_ZONE)},
            {"lot_number": "112"}, {"sale_url": "https://www.invaluable.com/catalog/other-sale"},
            {"lot_url": "https://www.invaluable.com/auction-lot/freedom-kiss-111-c-0000000000"},
            {"lot_url": "https://www.example.com/auction-lot/freedom-kiss-111-c-8914aa882a"},
        ):
            with self.subTest(overrides=overrides):
                self.assertEqual(verified_house_bid_links(SimpleNamespace(**(known | overrides))), {})

    def test_weschlers_bidding_links_follow_tracked_and_random_lots(self):
        entries = json.loads((Path(__file__).parent / "data" / "weschlers_capital_20261211.json").read_text(encoding="utf-8"))
        self.assertEqual(len({entry["source_lot_id"] for entry in entries}), 19)
        expected = {}
        random_ids = set()
        for entry in entries:
            number = entry["lot_number"]
            official = entry["lot_url"]
            self.assertEqual(urlsplit(official).netloc, "www.weschlers.com")
            is_random = number in {"342", "457", "458", "459", "460", "462", "463", "471"}
            token = official.rsplit("_", 1)[1]
            lot = watch_lot(
                source_lot_id=entry["source_lot_id"], auction_house="Weschler's", lot_number=number,
                event_at=datetime(2026, 12, 11, 7, tzinfo=CALENDAR_ZONE),
                lot_url=f"https://www.invaluable.com/auction-lot/test-{number}-c-{token}",
                sale_url="" if number in {"461", "465", "472"} else "https://www.invaluable.com/catalog/0I6JX7V1XM",
                artist="Off-roster artist" if is_random else "Joan Miró",
                artist_watchlist_name="", random_lot=is_random,
            )
            expected[lot.pk] = (official, lot.lot_url)
            if is_random:
                random_ids.add(lot.pk)
        day = {"day": "2026-12-11"}
        regular = self.client.get(reverse("auction_calendar_day_lots"), day).json()["lots"]
        all_saved = self.client.get(reverse("auction_calendar_day_lots"), {**day, "artists": "all"}).json()["lots"]
        random = self.client.get(reverse("auction_calendar_random_lots"), day).json()["lots"]
        for rows, ids in ((regular, set(expected) - random_ids), (all_saved, set(expected) - random_ids), (random, random_ids)):
            self.assertEqual({row["id"] for row in rows}, ids)
            for row in rows:
                self.assertEqual((row["weschlers_lot_url"], row["url"]), expected[row["id"]])
                self.assertNotIn("abell_lot_url", row)

    def test_link_session_two_direct_bidding_pages_for_all_calendar_lots(self):
        entries = json.loads((Path(__file__).parent / "data" / "link_gallery_20261212.json").read_text(encoding="utf-8"))
        numbers = {*range(408, 416), 439, 440, 445, 446, 461, 474, 480, 486, 487, 491, 492, 493,
                   *range(501, 518), 519, 520, 619, 659, 685}
        self.assertCountEqual([entry["lot_number"] for entry in entries], map(str, numbers))
        self.assertEqual(len({entry["lot_url"] for entry in entries}), len(numbers))
        expected = {}
        for entry in entries:
            number = entry["lot_number"]
            official = entry["lot_url"]
            self.assertRegex(official, r"^https://www\.linkauctiongalleries\.com/auction-lot/[^/]+_[a-f0-9]{10}$")
            token = official.rsplit("_", 1)[1]
            is_random = number != "492"
            lot = watch_lot(
                source_lot_id=entry["source_lot_id"], auction_house="Link Auction Galleries",
                event_at=datetime(2026, 12, 12, 8, tzinfo=CALENDAR_ZONE), lot_number=number,
                lot_url=f"https://www.invaluable.com/auction-lot/print-{number}-c-{token}",
                sale_url="https://www.invaluable.com/catalog/313VIH2KA1" if is_random else "",
                artist="Off-roster artist" if is_random else "Salvador Dali", artist_watchlist_name="",
                random_lot=is_random,
            )
            expected[lot.pk] = (official, lot.lot_url)
            if not is_random:
                tracked = lot.pk
        day = {"day": "2026-12-12"}
        for route, params, ids in (
            ("auction_calendar_day_lots", day, {tracked}),
            ("auction_calendar_day_lots", {**day, "artists": "all"}, {tracked}),
            ("auction_calendar_random_lots", day, set(expected) - {tracked}),
        ):
            page = self.client.get(reverse(route), params).json()
            rows = page["lots"]
            for number in range(2, page.get("pages", 1) + 1):
                rows.extend(self.client.get(reverse(route), {**params, "page": number}).json()["lots"])
            self.assertCountEqual([row["id"] for row in rows], ids)
            for row in rows:
                self.assertEqual((row["link_lot_url"], row["url"]), expected[row["id"]])

    def test_link_fuji_requires_matching_session_and_listing(self):
        fuji = {
            "source": "Invaluable", "source_lot_id": "207805396", "auction_house": "Link Auction Galleries",
            "event_at": datetime(2026, 12, 12, 8, tzinfo=CALENDAR_ZONE), "lot_number": "619",
            "sale_url": "https://www.invaluable.com/catalog/313VIH2KA1",
            "lot_url": "https://www.invaluable.com/auction-lot/fuji-619-c-7d722813c8",
        }
        self.assertEqual(verified_house_bid_links(SimpleNamespace(**fuji)), {
            "link_lot_url": "https://www.linkauctiongalleries.com/auction-lot/hiroaki-takahashi-japanese-1871-1944-fuji-from-mi_7d722813c8",
        })
        for mismatch in (
            {"event_at": datetime(2026, 12, 11, 8, tzinfo=CALENDAR_ZONE)},
            {"sale_url": "https://www.invaluable.com/catalog/other-session"},
            {"source_lot_id": "207805269"}, {"lot_number": "492"},
            {"lot_url": "https://www.invaluable.com/auction-lot/fuji-619-c-344cfcd380"},
        ):
            with self.subTest(mismatch=mismatch):
                self.assertEqual(verified_house_bid_links(SimpleNamespace(**(fuji | mismatch))), {})

    def test_new_orleans_day_two_links_stay_with_their_original_catalog_lots(self):
        path = Path(__file__).parent / "data" / "new_orleans_20261213.json"
        entries = json.loads(path.read_text(encoding="utf-8"))
        numbers = "560 561 562 579 607 612 638 639 647 671 672 673 697 698 699 701 702 703 704 707 725 767 773 774"
        self.assertCountEqual([row["lot_number"] for row in entries], numbers.split())
        self.assertEqual(len({row["lot_url"] for row in entries}), len(entries))
        tracked = {"560": "Joan Miró", "561": "Keith Haring", "562": "Pablo Picasso",
                   "638": "Fernando Botero", "725": "Norman Rockwell"}
        expected = {}
        for entry in entries:
            number, official = entry["lot_number"], entry["lot_url"]
            self.assertRegex(official, r"^https://www\.neworleansauction\.com/auction-lot/[a-z0-9-]+_[a-f0-9]{10}$")
            token = official.rsplit("_", 1)[1]
            lot = watch_lot(
                source_lot_id=entry["source_lot_id"], auction_house="New Orleans Auction Galleries",
                lot_number=number, event_at=datetime(2026, 12, 13, 8, tzinfo=CALENDAR_ZONE),
                artist=tracked.get(number, "Other artist"), artist_watchlist_name="",
                sale_url="" if number in {"560", "561", "638", "725"} else "https://www.invaluable.com/catalog/Y5KJXUUC74",
                lot_url=f"https://www.invaluable.com/auction-lot/print-{number}-c-{token}",
            )
            expected[lot.pk] = (official, lot.lot_url)
        day = "2026-12-13"
        main = self.client.get(reverse("auction_calendar_day_lots"), {"day": day}).json()["lots"]
        random = self.random_cards(day)
        self.assertCountEqual([row["lot_number"] for row in main], tracked.keys())
        self.assertCountEqual([row["id"] for row in main + random], expected.keys())
        for row in main + random:
            self.assertEqual((row["nola_lot_url"], row["lot_url"]), expected[row["id"]])
            self.assertEqual(row["url"], row["lot_url"])

    def test_new_orleans_botero_requires_the_verified_sale_and_lot(self):
        botero = dict(
            source="Invaluable", source_lot_id="207820164", auction_house="New Orleans Auction Galleries",
            event_at=datetime(2026, 12, 13, 8, tzinfo=CALENDAR_ZONE), lot_number="638", sale_url="",
            lot_url="https://www.invaluable.com/auction-lot/fernando-botero-the-dancers-638-c-7d2eb7d472",
        )
        self.assertEqual(verified_house_bid_links(SimpleNamespace(**botero)), {
            "nola_lot_url": "https://www.neworleansauction.com/auction-lot/fernando-botero-colombian-1932-2023-the-dancers-1_7d2eb7d472",
        })
        for mismatch in (
            {"event_at": datetime(2026, 12, 12, 8, tzinfo=CALENDAR_ZONE)},
            {"sale_url": "https://www.invaluable.com/catalog/other-day"},
            {"source": "Drouot"}, {"auction_house": "Another house"},
            {"source_lot_id": "207820165"}, {"lot_number": "639"},
            {"lot_url": "https://www.invaluable.com/auction-lot/other-638-c-76374483c7"},
        ):
            with self.subTest(mismatch=mismatch):
                self.assertEqual(verified_house_bid_links(SimpleNamespace(**(botero | mismatch))), {})

    def test_catalog_html_and_day_json_negotiate_gzip(self):
        lot = watch_lot()
        day = "2026-07-25"
        for route in ("auction_calendar", "auction_calendar_day_lots"):
            with self.subTest(route=route):
                url = reverse(route)
                params = {"day": day, "view": "catalog"}
                plain = self.client.get(url, params)
                response = self.client.get(url, params, HTTP_ACCEPT_ENCODING="gzip")
                self.assertNotIn("Content-Encoding", plain.headers)
                self.assertEqual(response.headers["Content-Encoding"], "gzip")
                self.assertIn("Accept-Encoding", response.headers["Vary"])
                self.assertIn("no-store", response.headers["Cache-Control"])
                self.assertLess(len(response.content), len(plain.content))
                body = gzip.decompress(response.content)
                if route == "auction_calendar":
                    page = BeautifulSoup(body, "html.parser")
                    lots = json.loads(page.select_one("#auction-calendar-data").string)[day]
                    self.assertEqual(lots, plain.context["calendar_data"][day])
                else:
                    self.assertEqual(body, plain.content)
                    lots = json.loads(body)["lots"]
                self.assertEqual([row["id"] for row in lots], [lot.pk])

    def test_sale_location_choices_keep_all_source_records_available_for_research(self):
        domestic = watch_lot(source_lot_id="region-us", auction_house="DuMouchelles", location="Detroit, MI, US",
                             artist="After Pablo Picasso", artist_watchlist_name="Pablo Picasso")
        overseas = watch_lot(source_lot_id="region-overseas", auction_house="Bonhams", location="London, United Kingdom")
        unknown = watch_lot(source_lot_id="region-unknown", auction_house="Unverified Auction House", location="", currency="USD")
        native_foreign = watch_lot(source_lot_id="region-native-foreign", auction_house="Unverified Auction House", location="", currency="EUR")
        originals = {lot.pk: lot.__class__.objects.filter(pk=lot.pk).values().get() for lot in (domestic, overseas, unknown, native_foreign)}

        response = self.client.get(reverse("auction_calendar"), {
            "month": "2026-07", "day": "2026-07-25", "view": "catalog",
            "sale_region": "us", "hide_attributed": "1",
        })

        self.assertEqual(response.status_code, 200)
        lots = {lot["id"]: lot for lot in response.context["calendar_data"]["2026-07-25"]}
        self.assertEqual(set(lots), set(originals), "Browsing choices must not remove source records from research data")
        self.assertEqual((lots[domestic.pk]["sale_region"], lots[domestic.pk]["sale_country"]), ("us", "US"))
        self.assertEqual(lots[domestic.pk]["attribution_label"], "After")
        self.assertEqual((lots[overseas.pk]["sale_region"], lots[overseas.pk]["sale_country"]), ("outside_us", "GB"))
        self.assertEqual((lots[unknown.pk]["sale_region"], lots[unknown.pk]["sale_country"]), ("unknown", ""))
        self.assertEqual((lots[native_foreign.pk]["sale_region"], lots[native_foreign.pk]["sale_country"]), ("outside_us", ""))
        self.assertEqual(lots[native_foreign.pk]["currency"], "EUR")
        for lot in (domestic, overseas, unknown, native_foreign):
            self.assertEqual(lots[lot.pk]["lot_url"], lot.lot_url)
            self.assertEqual(lot.__class__.objects.filter(pk=lot.pk).values().get(), originals[lot.pk])

    def test_native_currency_region_is_shared_by_both_calendars_and_catalogs(self):
        foreign = watch_lot(source_lot_id="native-currency-shared", auction_house="Bonhams", currency="GBP")
        for view in ("calendar", "catalog", "oliver-calendar", "oliver"):
            with self.subTest(view=view):
                response = self.client.get(reverse("auction_calendar"), {
                    "month": "2026-07", "day": "2026-07-25", "view": view,
                })
                payload = next(lot for lot in response.context["calendar_data"]["2026-07-25"] if lot["id"] == foreign.pk)
                self.assertEqual(payload["sale_region"], "outside_us")
                self.assertTrue(payload["oliver_house"])
                self.assertEqual(payload["currency"], "GBP")

    def test_catalog_price_sort_receives_numeric_estimates_and_missing_values(self):
        priced = watch_lot(
            source_lot_id="catalog-price-estimates",
            estimate_low=Decimal("900.25"),
            estimate_high=Decimal("1200.50"),
        )
        unpriced = watch_lot(
            source_lot_id="catalog-price-missing",
            estimate_low=None,
            estimate_high=None,
        )

        response = self.client.get(reverse("auction_calendar"), {"month": "2026-07"})
        page = BeautifulSoup(response.content, "html.parser")
        calendar_data = json.loads(page.select_one("#auction-calendar-data").string)
        lots = {lot["id"]: lot for lot in calendar_data["2026-07-25"]}

        self.assertEqual(lots[priced.pk]["estimate_low"], "900.25")
        self.assertEqual(lots[priced.pk]["estimate_high"], "1200.50")
        self.assertIsNone(lots[unpriced.pk]["estimate_low"])
        self.assertIsNone(lots[unpriced.pk]["estimate_high"])
        sort_options = {option["value"] for option in page.select("#day-gallery-sort option")}
        self.assertTrue({"price_asc", "price_desc"}.issubset(sort_options))

    def test_catalog_sections_can_collapse_without_hiding_primary_controls(self):
        watch_lot()
        response = self.client.get(reverse("auction_calendar"), {"month": "2026-07"})
        page = BeautifulSoup(response.content, "html.parser")
        for section_id in ("day-gallery-houses", "day-gallery-artists"):
            section = page.select_one(f"#{section_id}")
            self.assertEqual(section.name, "details")
            self.assertNotIn("open", section.attrs)
            self.assertIsNotNone(section.find("summary", recursive=False))
            self.assertIsNone(section.summary.select_one("button, select, input, a"))
        for control_id in ("day-gallery-filters", "day-gallery-sort", "day-gallery-send-launch"):
            self.assertIsNone(page.select_one(f"#{control_id}").find_parent("details"))
        self.assertEqual(page.select_one("#day-gallery-artists")["data-time-zone"], "America/Los_Angeles")
        self.assertIsNotNone(page.select_one('#day-gallery-artist-sort option[value="arrival_asc"]'))
        self.assertIn("Assumes the listed time is the sale start", page.select_one("#day-gallery-artists-note").get_text())

    def test_populated_day_links_below_sales_without_nesting_interactive_controls(self):
        for index in range(4):
            watch_lot(
                source_lot_id=f"day-catalog-{index}",
                sale_url=f"https://www.invaluable.com/catalog/sale-{index}",
            )
        watch_lot(
            source_lot_id="single-sale-day",
            event_at=datetime(2026, 7, 26, 9, tzinfo=CALENDAR_ZONE),
        )

        response = self.client.get(reverse("auction_calendar"), {"month": "2026-07"})
        page = BeautifulSoup(response.content, "html.parser")
        calendar = page.select_one(".calendar-grid")
        self.assertEqual(calendar["role"], "group")
        self.assertEqual(calendar["aria-label"], "July 2026 Jeremy’s auction calendar")
        for iso_day in ("2026-07-25", "2026-07-26"):
            with self.subTest(day=iso_day):
                button = page.select_one(f'.calendar-day-select[data-calendar-day="{iso_day}"]')
                self.assertEqual(button.name, "button")
                self.assertEqual(button["type"], "button")
                cell = button.parent
                self.assertNotIn("role", cell.attrs)
                self.assertIs(cell.parent, calendar)
                link = cell.select_one(".day-catalog-link")
                self.assertIsNotNone(link)
                self.assertIs(button.find_next("a"), link)
                self.assertIsNone(button.select_one("a"))
                self.assertEqual(
                    parse_qs(urlsplit(link["href"]).query),
                    {"month": ["2026-07"], "day": [iso_day], "view": ["catalog"]},
                )
                self.assertIn("Jeremy’s Catalog", link.get_text())

        crowded_cell = page.select_one('[data-calendar-day="2026-07-25"]').parent
        self.assertEqual(crowded_cell.select_one(".more-events").get_text(), "+1 more auction")
        empty_cell = page.select_one('[data-calendar-day="2026-07-24"]').parent
        self.assertIsNone(empty_cell.select_one(".day-catalog-link"))

    def test_outside_month_catalog_link_preserves_visible_month_and_loads_requested_day(self):
        lot = watch_lot(event_at=datetime(2026, 6, 30, 9, tzinfo=CALENDAR_ZONE))
        response = self.client.get(reverse("auction_calendar"), {"month": "2026-07"})
        page = BeautifulSoup(response.content, "html.parser")
        cell = page.select_one('[data-calendar-day="2026-06-30"]').parent
        self.assertIn("is-outside", cell["class"])
        link = cell.select_one(".day-catalog-link")

        destination = self.client.get(reverse("auction_calendar") + link["href"])

        self.assertEqual(destination.status_code, 200)
        self.assertEqual(destination.context["month_value"], "2026-07")
        self.assertEqual(destination.wsgi_request.GET["day"], "2026-06-30")
        self.assertEqual(destination.wsgi_request.GET["view"], "catalog")
        self.assertEqual(destination.context["calendar_data"]["2026-06-30"][0]["id"], lot.pk)
