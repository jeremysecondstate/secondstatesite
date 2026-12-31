import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .artist_research_registry import ArtistResearchRegistry, artist_research_urls
from .tests_calendar import watch_lot


class ArtistResearchRegistryTests(SimpleTestCase):
    def test_rossini_after_braque_requires_the_complete_credit_and_listing(self):
        resolve = ArtistResearchRegistry().qualified_artprice_url
        credit = "George Braque d'après"
        listing = {"source": "Drouot", "source_lot_id": "36645248"}
        self.assertIn("/artist/3734/", resolve(credit, **listing))
        self.assertFalse(resolve(credit, source="Drouot", source_lot_id="other"))
        self.assertFalse(resolve(credit, source="Invaluable", source_lot_id="36645248"))
        self.assertFalse(resolve(credit + " and others", **listing))

    def test_villeneuve_requires_more_than_a_surname_for_print_history(self):
        for curated in (True, False):
            self.assertEqual(artist_research_urls("VILLENEUVE", bookmarks_only=curated)[0], "")
            self.assertIn("/artist/85630/", artist_research_urls("Justin de Villeneuve", bookmarks_only=curated)[0])

    def test_print_credit_fallback_requires_a_complete_credit_and_unique_bookmark(self):
        for credit in ("Bansky (crédit du catalogue)", "JOSEP VALLÈS I ROVIRA, with reproductions after DALÍ",
                       "Alexandre Calder and Max Papart", "After Utagawa Hiroshige II (reprint)",
                       "After Utagawa Hiroshige (1826) (reprint)", "Gerald Brockhurst and Andy Warhol"):
            with self.subTest(credit=credit):
                self.assertEqual(artist_research_urls(credit)[0], "")
        with TemporaryDirectory() as directory, self.settings(BASE_DIR=Path(directory)):
            docs = Path(directory) / "docs"
            docs.mkdir()
            entries = "".join(
                f'<DT><A HREF="https://www.artprice.com/artist/{pk}/alexander-calder">Alexander Calder</A>'
                for pk in (100, 200)
            )
            (docs / "artist-links.html").write_text(
                f"<DL><DT><H3>ARTPRICE</H3><DL>{entries}</DL></DL>", encoding="utf-8",
            )
            self.assertEqual(artist_research_urls("Alexandre CALDER")[0], "")
            self.assertEqual(ArtistResearchRegistry().qualified_artprice_url("After Alexander Calder"), "")

    def test_corita_kent_credits_use_mary_corita_kents_print_history(self):
        url = "https://www.artprice.com/artist/79659/mary-corita-kent/lots/pasts?idcategory=2&p=1&sort=datesale_desc"
        for credit in ("Mary Corita Kent", "Corita Kent", "Corita Kent (Sister Mary Corita)"):
            with self.subTest(credit=credit):
                self.assertEqual(artist_research_urls(credit, bookmarks_only=True)[0], url)
        for credit in ("Rockwell Kent", "After Corita Kent", "Corita Kent & Andy Warhol"):
            with self.subTest(credit=credit):
                self.assertNotEqual(artist_research_urls(credit)[0], url)

    def test_takahashi_print_history_matches_the_credited_artist(self):
        url = "https://www.artprice.com/artist/83732/hiroaki-takahashi/lots/pasts?idcategory=2&p=1&sort=datesale_desc"
        for credit in (
            "Hiroaki Takahashi", "Takahashi (Hiroaki) Shotei",
            "Hiroaki Takahashi (Shōtei), published by S. Watanabe",
        ):
            with self.subTest(credit=credit):
                self.assertEqual(artist_research_urls(credit)[0], url)
        for credit in ("Rikio Takahashi", "Hiroaki Takahashi & Koitsu Ishiwata"):
            with self.subTest(credit=credit):
                self.assertNotEqual(artist_research_urls(credit)[0], url)

    def test_gorman_print_history_matches_full_name_and_initials(self):
        url = "https://www.artprice.com/artist/192590/rudolph-carl-gorman/lots/pasts?idcategory=2&p=1&sort=datesale_desc"
        for credit in (
            "Rudolph Carl Gorman", "Gorman, Rudolph Carl", "R. C. Gorman",
            "R.C. Gorman", "RC Gorman", "Gorman, R.C.", "Gorman, RC",
        ):
            with self.subTest(credit=credit):
                self.assertEqual(artist_research_urls(credit)[0], url)
        for credit in ("Greg Gorman", "Richard Gorman", "R. Gorman", "After R.C. Gorman"):
            with self.subTest(credit=credit):
                self.assertNotEqual(artist_research_urls(credit)[0], url)

    def test_all_supplied_artists_resolve_from_project_bookmarks(self):
        artists = {
            "Adolph Gottlieb": "11716", "Gottlieb": "11716", "ARMAN": "788",
            "Charles Sheeler": "26539", "Chuck Close": "5928", "Claudio Bravo": "3762",
            "Damien Hirst": "110693", "Ellsworth Kelly": "15231",
            "Giovanni Battista Piranesi": "22998",
        }
        for name, identifier in artists.items():
            with self.subTest(name=name):
                artprice, invaluable = artist_research_urls(name)
                self.assertIn(f"/artist/{identifier}/", artprice)
                self.assertEqual(parse_qs(urlsplit(artprice).query)["idcategory"], ["2"])
                if name not in {"Charles Sheeler", "Claudio Bravo"}:
                    self.assertIn("https://www.invaluable.com/search?artistName=", invaluable)

    def test_cached_registry_reloads_and_rejects_ambiguous_and_unsafe_links(self):
        with TemporaryDirectory() as directory, self.settings(BASE_DIR=Path(directory)):
            docs = Path(directory) / "docs"
            docs.mkdir()
            self.assertEqual(artist_research_urls("Jane Example"), ("", ""))
            generated = docs / "artprice-artist-links.json"
            generated.write_text(json.dumps({"version": 1, "artists": [
                {"name": "Jane Example", "url": "https://www.artprice.com/artist/100/jane-example/lots/pasts",
                 "source_url": "https://www.artprice.com/artist/100/jane-example"},
                {"name": "John Example", "url": "https://www.artprice.com/artist/200/john-example/lots/pasts",
                 "source_url": "https://www.artprice.com/artist/200/john-example"},
                {"name": "Unsafe Artist", "url": "https://artprice.com.evil.test/artist/300/unsafe-artist",
                 "source_url": "https://artprice.com.evil.test/artist/300/unsafe-artist"},
            ]}), encoding="utf-8")
            self.assertIn("/artist/100/", artist_research_urls("Example, Jane")[0])
            self.assertEqual(artist_research_urls("Example, Jane", bookmarks_only=True), ("", ""))
            self.assertEqual(artist_research_urls("Example"), ("", ""))
            self.assertEqual(artist_research_urls("Unsafe Artist"), ("", ""))
            generated.write_text("not valid json", encoding="utf-8")
            self.assertEqual(artist_research_urls("Jane Example"), ("", ""))

    def test_omitted_middle_initial_does_not_match_a_conflicting_initial(self):
        with TemporaryDirectory() as directory, self.settings(BASE_DIR=Path(directory)):
            docs = Path(directory) / "docs"
            docs.mkdir()
            url = "https://www.artprice.com/artist/100/john-a-smith"
            (docs / "artprice-artist-links.json").write_text(json.dumps({"version": 1, "artists": [
                {"name": "John A. Smith", "url": url + "/lots/pasts", "source_url": url},
            ]}), encoding="utf-8")
            self.assertEqual(artist_research_urls("John B. Smith"), ("", ""))
            self.assertEqual(artist_research_urls("John Smith")[0], url + "/lots/pasts")

    def test_surname_ambiguity_spans_curated_and_generated_artists(self):
        with TemporaryDirectory() as directory, self.settings(BASE_DIR=Path(directory)):
            docs = Path(directory) / "docs"
            docs.mkdir()
            curated = "https://www.artprice.com/artist/15231/ellsworth-kelly"
            generated = "https://www.artprice.com/artist/100/jane-kelly"
            (docs / "artist-links.html").write_text(
                '<DL><DT><H3>ARTPRICE</H3><DL><DT><A HREF="' + curated
                + '">Kelly, Ellsworth</A></DL></DL>', encoding="utf-8",
            )
            (docs / "artprice-artist-links.json").write_text(json.dumps({"version": 1, "artists": [
                {"name": "Jane Kelly", "url": generated, "source_url": generated},
            ]}), encoding="utf-8")
            self.assertEqual(artist_research_urls("Kelly"), ("", ""))
            self.assertEqual(artist_research_urls("Ellsworth Kelly")[0], curated)
            self.assertEqual(artist_research_urls("Jane Kelly")[0], generated)

    def test_first_matching_bookmark_wins_across_exact_and_initial_aliases(self):
        with TemporaryDirectory() as directory, self.settings(BASE_DIR=Path(directory)):
            docs = Path(directory) / "docs"
            docs.mkdir()
            first = "https://www.invaluable.com/search?artistName=John%20A%20Smith&ref=first"
            second = first.replace("ref=first", "ref=second")
            (docs / "artist-links.html").write_text(
                '<DL><DT><H3>ARTISTS INVALUABLE</H3><DL>'
                f'<DT><A HREF="{first}">John A. Smith</A>'
                f'<DT><A HREF="{second}">John Smith</A></DL></DL>', encoding="utf-8",
            )
            self.assertEqual(artist_research_urls("John Smith")[1], first)
            self.assertEqual(artist_research_urls("John Q. Smith")[1], second)

    def test_invalid_generated_name_or_source_path_is_ignored_per_record(self):
        with TemporaryDirectory() as directory, self.settings(BASE_DIR=Path(directory)):
            docs = Path(directory) / "docs"
            docs.mkdir()
            kelly = "https://www.artprice.com/artist/15231/ellsworth-kelly"
            jane = "https://www.artprice.com/artist/100/jane-example"
            (docs / "artprice-artist-links.json").write_text(json.dumps({"version": 1, "artists": [
                {"name": "Wrong Artist", "url": kelly, "source_url": kelly},
                {"name": "Ellsworth Kelly", "url": kelly,
                 "source_url": "https://www.artprice.com/artist/15231/kelly-ellsworth"},
                {"name": "Jane Example", "url": jane, "source_url": jane},
            ]}), encoding="utf-8")
            self.assertEqual(artist_research_urls("Wrong Artist"), ("", ""))
            self.assertEqual(artist_research_urls("Ellsworth Kelly"), ("", ""))
            self.assertEqual(artist_research_urls("Jane Example")[0], jane)


class CalendarBookmarkFallbackTests(TestCase):
    def test_discovery_bookmarks_distinguish_generations_and_edition_specific_credits(self):
        self.client.force_login(get_user_model().objects.create_user("edition-links", is_staff=True))
        expected = {}
        for source, identity, credit, artist_id in (
            ("Fuji Arts", "1231315", "Kunisada (1786 - 1864)", "66633"),
            ("Fuji Arts", "second", "Kunisada II (1823 - 1880)", "15989"),
            ("Fuji Arts", "third", "Kunisada III (1848 - 1920)", ""),
            ("Fuji Arts", "joint", "Kunisada (1786 - 1864) and Hiroshige II (1826 - 1869)", ""),
            ("Fuji Arts", "1231778", "Sharaku (active 1794 - 1795)", "43168"),
            ("Invaluable", "207996338", "Utagawa Kunisada / Toyokuni III", "66633"),
            ("Invaluable", "208181896", "Toyokuni III (Utagawa Kunisada)", "66633"),
            ("Invaluable", "208230819", "Utagawa Kunisada (Toyokuni III)", "66633"),
            ("Invaluable", "208226098", "Thomas McKnight", "79349"),
            ("Pristine Auction", "12604710", "Thomas Mcknight", "79349"),
            ("Invaluable", "208212331", "Zoran Music", "20761"),
            ("Drouot", "36501710", "Georg PFAHLER", "22716"),
            ("Drouot", "36567752", "Charles DUFRESNE (after)", "8246"),
            ("Drouot", "36568113", "HERGÉ (after)", "13302"),
            ("Invaluable", "208140665", "Antonio López", "17889"),
            ("Drouot", "36466749", "Van Dongen", "7927"),
            ("Drouot", "36570753", "After Klimt", "15495"),
            ("Drouot", "other", "After Klimt", ""),
            ("Invaluable", "36466749", "Van Dongen", ""),
            ("Drouot", "208140665", "Antonio López", ""),
            ("Drouot", "unverified", "After Chagall", ""),
        ):
            lot = watch_lot(source=source, source_lot_id=identity, artist=credit, artist_watchlist_name="",
                            artprice_url="https://www.artprice.com/saved-example")
            expected[lot.pk] = credit, artist_id
        params = {"day": "2026-07-25"}
        self.assertEqual(self.client.get(reverse("auction_calendar_day_lots"), params).json()["lots"], [])
        cards = self.client.get(reverse("auction_calendar_random_lots"), params).json()["lots"]
        self.assertCountEqual([card["id"] for card in cards], expected)
        for card in cards:
            credit, artist_id = expected[card["id"]]
            self.assertEqual(card["artist_source"], credit)
            self.assertEqual(card["artprice_url"], "https://www.artprice.com/saved-example")
            url = f"https://www.artprice.com/visual-search/search?filter_idartists={artist_id}&filter_idcategories=2"
            self.assertEqual(card["artist_artprice_visual_url"], url if artist_id else "")
        self.assertFalse(ArtistResearchRegistry().qualified_artprice_url(
            "After Klimt", source="Drouot", source_lot_id="36466749",
        ))

    def test_qualified_discoveries_keep_their_credits_and_only_link_a_unique_full_name(self):
        self.client.force_login(get_user_model().objects.create_user("discovery-links", is_staff=True))
        credits = {
            "D’après Raoul Dufy": "8248",
            "After Jacques Callot": "36165",
            "After Dufy": "",
            "After Raoul Dufy and Jean Cocteau": "",
            "In the style of Raoul Dufy": "",
            "": "",
        }
        for i, credit in enumerate(credits):
            watch_lot(source_lot_id=f"qualified-{i}", artist=credit, artist_watchlist_name="",
                      title="Raoul Dufy", artprice_url="https://www.artprice.com/saved-example")
        params = {"day": "2026-07-25"}
        self.assertEqual(self.client.get(reverse("auction_calendar_day_lots"), params).json()["lots"], [])
        cards = self.client.get(reverse("auction_calendar_random_lots"), params).json()["lots"]
        self.assertEqual(len(cards), len(credits))
        for card in cards:
            credit = card["artist_source"]
            artist_id = credits[credit if credit != "Unknown artist" else ""]
            visual = f"https://www.artprice.com/visual-search/search?filter_idartists={artist_id}&filter_idcategories=2"
            self.assertEqual(card["artist_artprice_visual_url"], visual if artist_id else "")
            self.assertEqual(card["artprice_url"], "https://www.artprice.com/saved-example")
            if artist_id:
                self.assertEqual(card["attribution_label"], "After")
                self.assertIn(f"/artist/{artist_id}/", card["artist_artprice_url"])

    def test_full_credit_variants_keep_source_names_and_use_the_roster_artists_print_links(self):
        self.client.force_login(get_user_model().objects.create_user("credit-calendar", is_staff=True))
        expected = {}
        for source, credit, artist_id in (
            ("Drouot", "Salvatore Dali", "6866"),
            ("Tiroche Auction House", "Fernand Le'ger", "16980"),
            ("Drouot", "Louis Justin Lauent Icart", "14235"),
            ("Drouot", "Karel Christiaan Appel", "711"),
            ("Drouot", "Elsworth Kelly", "15231"),
            ("Drouot", "Wilfredo Lam", "16272"),
            ("Drouot", "Toulouse Lautrec", "28638"),
            ("Drouot", "George Braque", "3734"),
            ("Drouot", "JOAN MIRÓ I FERRÀ", "19928"),
            ("Drouot", "Alexandre CALDER", "4516"),
            ("Invaluable", "Gerald Brockhurst", "3948"),
            ("Invaluable", "Arthur Dow", "8010"),
            ("Drouot", "D’après Bansky", "282428"),
            ("Drouot", "D’après Yoshimoto Nara", "171599"),
            ("Invaluable", "After Francisco de Goya", "11778"),
            ("Invaluable", "After Utagawa Hiroshige (reprint)", "13564"),
            ("Invaluable", "After Andy Warhol; published by teNeues, 2000", "30269"),
        ):
            lot = watch_lot(source=source, source_lot_id=f"credit-{artist_id}", artist=credit,
                            artist_watchlist_name="", random_lot=True)
            expected[lot.pk] = (credit, artist_id)
        params = {"day": "2026-07-25"}
        cards = self.client.get(reverse("auction_calendar_day_lots"), params).json()["lots"]
        self.assertCountEqual([card["id"] for card in cards], expected.keys())
        for card in cards:
            credit, artist_id = expected[card["id"]]
            self.assertEqual(card["artist_source"], credit)
            if credit.startswith(("After ", "D’après ")):
                self.assertEqual(card["attribution_label"], "After")
            self.assertIn(f"/artist/{artist_id}/", card["artist_artprice_url"])
            self.assertEqual(
                card["artist_artprice_visual_url"],
                f"https://www.artprice.com/visual-search/search?filter_idartists={artist_id}&filter_idcategories=2",
            )
            self.assertEqual(card["artprice_url"], "")
        self.assertEqual(self.client.get(reverse("auction_calendar_random_lots"), params).json()["lots"], [])

    def test_wright_corita_kent_card_keeps_the_source_credit_and_auction_links(self):
        from . import calendar_wright

        self.client.force_login(get_user_model().objects.create_user("kent-calendar", is_staff=True))
        lot = watch_lot(
            source_lot_id="208014337", auction_house="Wright", lot_number="225",
            event_at=calendar_wright.START, sale_url=calendar_wright.INVALUABLE,
            artist="Corita Kent (Sister Mary Corita)", artist_watchlist_name="", title="if i",
        )
        params = {"day": "2026-12-16"}
        card, = self.client.get(reverse("auction_calendar_day_lots"), params).json()["lots"]
        self.assertEqual((card["id"], card["artist_source"]), (lot.pk, lot.artist))
        self.assertTrue(card["oliver_house"])
        self.assertEqual(card["wright_lot_url"], f"{calendar_wright.URL}/225")
        self.assertEqual(card["lot_url"], lot.lot_url)
        self.assertEqual(card["artist_artprice_url"], artist_research_urls("Mary Corita Kent")[0])
        self.assertIn("idartist=79659", card["artprice_search_url"])
        self.assertEqual(self.client.get(reverse("auction_calendar_random_lots"), params).json()["lots"], [])

    def test_moran_bamboo_wood_uses_hiroshi_yoshidas_print_history_in_both_scopes(self):
        self.client.force_login(get_user_model().objects.create_user("yoshida-calendar", is_staff=True))
        lot = watch_lot(
            source_lot_id="207830310", auction_house="John Moran Auctioneers", lot_number="2276",
            title='"Bamboo Wood," 1939', artist="Hiroshi Yoshida", artist_watchlist_name="Hiroshi Yoshida",
        )
        other = watch_lot(auction_house=lot.auction_house, artist="Kimiko Yoshida", artist_watchlist_name=lot.artist)
        params = {"day": "2026-07-25"}
        main = self.client.get(reverse("auction_calendar_day_lots"), params).json()["lots"]
        random = self.client.get(reverse("auction_calendar_random_lots"), params).json()["lots"]
        self.assertEqual([card["id"] for card in main], [lot.pk])
        self.assertTrue(main[0]["oliver_house"])
        self.assertEqual([card["id"] for card in random], [other.pk])
        self.assertEqual(
            main[0]["artist_artprice_url"],
            "https://www.artprice.com/artist/40663/hiroshi-yoshida/lots/pasts?idcategory=2&p=1&sort=datesale_desc",
        )
        self.assertNotEqual(random[0]["artist_artprice_url"], main[0]["artist_artprice_url"])

    def test_matsart_okamoto_card_uses_print_history_without_promoting_the_sale(self):
        self.client.force_login(get_user_model().objects.create_user("okamoto-calendar", is_staff=True))
        sale = dict(auction_house="Matsart Auctioneers & Appraisers", random_lot=True)
        lot = watch_lot(
            **sale, source_lot_id="207978507", lot_number="22", title="Red rabbit",
            artist="Taro Okamoto", artist_watchlist_name="",
        )
        other = watch_lot(**sale, artist="", artist_watchlist_name="Taro Okamoto")
        params = {"day": "2026-07-25"}
        main = self.client.get(reverse("auction_calendar_day_lots"), params).json()["lots"]
        random = self.client.get(reverse("auction_calendar_random_lots"), params).json()["lots"]
        self.assertEqual([card["id"] for card in main], [lot.pk])
        self.assertEqual([card["id"] for card in random], [other.pk])
        self.assertFalse(main[0]["oliver_house"])
        self.assertEqual(
            main[0]["artist_artprice_url"],
            "https://www.artprice.com/artist/71107/taro-okamoto/lots/pasts?idcategory=2&p=1&sort=datesale_desc",
        )
        self.assertEqual(main[0]["artprice_url"], "")
        self.assertEqual(random[0]["artist_artprice_url"], "")

    def test_stair_hiroshige_credit_uses_ando_artprice_bookmark(self):
        self.client.force_login(get_user_model().objects.create_user("stair-calendar", is_staff=True))
        lot = watch_lot(
            source="Invaluable", source_lot_id="207770415", auction_house="STAIR",
            artist="Hiroshige Utagawa", artist_watchlist_name="", watchlist_artist=None,
        )
        response = self.client.get(reverse("auction_calendar"), {"month": "2026-07"})
        detail = next(row for row in response.context["calendar_data"]["2026-07-25"] if row["id"] == lot.pk)
        self.assertEqual(detail["artist"], "Hiroshige Utagawa")
        self.assertEqual(
            detail["artist_artprice_url"],
            "https://www.artprice.com/artist/13564/hiroshige-ando/lots/pasts?idcategory=2&p=1&sort=datesale_desc",
        )

    def test_whole_sale_artist_gets_both_links_and_scoped_search_without_mutation(self):
        self.client.force_login(get_user_model().objects.create_user("bookmark-calendar", is_staff=True))
        saved_lot_url = "https://www.artprice.com/lots/12345/saved-work"
        lots = [watch_lot(
            source=source, source_lot_id=f"{source}-gottlieb",
            artist="Adolph Gottlieb", artist_watchlist_name="", watchlist_artist=None,
            artprice_url=saved_lot_url,
        ) for source in ("Doyle", "Phillips", "Heritage")]
        response = self.client.get(reverse("auction_calendar"), {"month": "2026-07"})
        details = {row["id"]: row for row in response.context["calendar_data"]["2026-07-25"]}
        for lot in lots:
            detail = details[lot.pk]
            self.assertIn("/artist/11716/adolph-gottlieb/", detail["artist_artprice_url"])
            self.assertIn("artistName=Adolph%2520Gottlieb", detail["artist_invaluable_url"])
            self.assertEqual(parse_qs(urlsplit(detail["artprice_search_url"]).query)["idartist"], ["11716"])
            self.assertEqual(detail["artprice_url"], saved_lot_url)
            self.assertFalse(detail["email_tray_selected"])
            lot.refresh_from_db()
            self.assertIsNone(lot.watchlist_artist_id)
            self.assertEqual(lot.artprice_url, saved_lot_url)
        self.assertContains(response, "Invaluable prints ↗")
