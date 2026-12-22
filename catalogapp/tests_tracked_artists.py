from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from catalogapp.calendar_credit_evidence import SHORT_CREDITS
from catalogapp.tracked_artists import (
    CALENDAR_ROSTER, calendar_artist_keys, is_calendar_artist, tracked_artist_match, tracked_artist_names,
)


class CalendarArtistTests(TestCase):
    def test_desktop_roster_uses_only_the_markdown_table(self):
        names = tracked_artist_names(CALENDAR_ROSTER)
        self.assertGreaterEqual(len(set(names.values())), 124)
        self.assertIn("Taro Okamoto", names.values())
        self.assertEqual(calendar_artist_keys(), frozenset(names))
        for name in set(names.values()):
            self.assertEqual(tracked_artist_match(name, names), name)
        for name in ("Joseph Beuys", "Wassily Kandinsky", "Jacques Villon", "BULK-1A", "BULK-3A", "BULK-3B", "Ippô Okamoto", "Unknown"):
            self.assertEqual(tracked_artist_match(name, names), "")

    def test_staff_additions_use_verified_aliases_without_mutating_the_file_roster(self):
        before = calendar_artist_keys()
        live = calendar_artist_keys(staff_identities=["jacques villon", "jacques villon"])
        self.assertTrue(is_calendar_artist("Villon, Jacques", "", live))
        self.assertTrue(is_calendar_artist("Jacques Villon Gaston Duchamp dit", "", live))
        self.assertFalse(is_calendar_artist("Villon", "Jacques Villon", live))
        self.assertEqual(calendar_artist_keys(), before)

    def test_overlapping_bulk_search_does_not_conflate_hiroshige_birth_years(self):
        table = (
            "| # | BULK-1A | BULK-1B | BULK-2A | BULK-2B | BULK-3A | Calendar additions |\n"
            "| ---: | --- | --- | --- | --- | --- | --- |\n"
            "| 1 | | | | Hiroshige (1797) | Taro Okamoto | Hiroshi Yoshida |\n"
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / CALENDAR_ROSTER.name
            path.write_text(table, encoding="utf-8")
            names = tracked_artist_names(path)
            self.assertEqual(tracked_artist_match("Hiroshige (1797)", names), "Hiroshige (1797)")
            self.assertEqual(tracked_artist_match("Hiroshi Yoshida", names), "Hiroshi Yoshida")
            for credit in ("Hiroshige (1826)", "After Hiroshige (1826)", "Utagawa Hiroshige (1826–1869)"):
                self.assertFalse(is_calendar_artist(credit, "Hiroshige (1797)", frozenset(names)))
            path.write_text(table + "| 2 | | | | | | Hiroshige (1826) |\n", encoding="utf-8")
            names = tracked_artist_names(path)
            for year in ("1797", "1826"):
                credit = f"Hiroshige ({year})"
                self.assertEqual(tracked_artist_match(credit, names), credit)

    def test_spaced_lifespans_do_not_split_joint_credits(self):
        roster = tracked_artist_names(CALENDAR_ROSTER)
        # Fuji Arts 1231784, Set of Five Miniature Hokusai 36 Fuji and Hiroshige Reprints.
        prefix = "Hokusai (1760 - 1849) and "
        self.assertEqual(tracked_artist_match(prefix + "Hiroshige (1797 - 1858)", roster), "Hiroshige (1797)")
        for other in ("Hiroshige II (1826 - 1869)", "Hiroshige (1826 - 1869)", "Hiroshige III (1843 - 1894)"):
            self.assertFalse(is_calendar_artist(prefix + other, "Hiroshige (1797)", frozenset(roster)))
        self.assertEqual(tracked_artist_match("Hokusai - Joan Miró", roster), "Joan Miró")

    def test_markdown_edit_changes_the_roster_and_aliases_without_reading_html(self):
        table = (
            "| # | BULK-1A | BULK-1B | BULK-2A | BULK-2B | BULK-3A |\n"
            "| ---: | --- | --- | --- | --- | --- |\n"
            "| 1 | Joan Miró | | | Leroy Neimann | |\n"
            "\n| 2 | Andy Warhol | | | | |\n"
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / CALENDAR_ROSTER.name
            path.write_text(table, encoding="utf-8-sig")
            legacy_path = path.with_name("artist-links.html")
            names = tracked_artist_names(legacy_path)
            self.assertEqual(set(names.values()), {"Joan Miró", "Leroy Neimann"})
            self.assertEqual(tracked_artist_match("LeRoy Neiman", names), "Leroy Neimann")
            path.write_text(table.replace("Leroy Neimann", "Jim Dine"), encoding="utf-8")
            updated = tracked_artist_names(legacy_path)
            self.assertEqual(set(updated.values()), {"Joan Miró", "Jim Dine"})
            self.assertEqual(tracked_artist_match("LeRoy Neiman", updated), "")
            path.write_text("No table", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Missing Calendar artist table"):
                tracked_artist_names(legacy_path)

    def test_verified_short_credits_require_exact_listing_credit_and_roster_identity(self):
        names = tracked_artist_names(CALENDAR_ROSTER)
        seen = set()
        for source, credit, artist, ids in SHORT_CREDITS:
            for identity in ids:
                with self.subTest(source=source, credit=credit, identity=identity):
                    self.assertNotIn((source, identity), seen)
                    seen.add((source, identity))
                    listing = dict(source=source, source_lot_id=identity)
                    keys = frozenset(names)
                    self.assertTrue(is_calendar_artist(credit, "", keys, **listing))
                    self.assertFalse(is_calendar_artist(credit, artist, frozenset(), **listing))
                    self.assertFalse(is_calendar_artist("", artist, keys, **listing))
                    self.assertFalse(is_calendar_artist("Another maker", artist, keys, **listing))

        listing = dict(source="Drouot", source_lot_id="36520527")
        without_calder = frozenset(k for k, v in names.items() if v != "Alexander (1898) Calder")
        self.assertFalse(is_calendar_artist("CALDER", "Alexander Calder", without_calder, **listing))
        for credit in ("Alexander Stirling Calder", "Portrait of Calder", "After Calder", "CALDER (1870–1945)"):
            self.assertFalse(is_calendar_artist(credit, "Alexander Calder", keys, **listing))

    def test_murakami_as_the_entire_artist_credit(self):
        names = tracked_artist_names(CALENDAR_ROSTER)
        keys = frozenset(names)
        self.assertEqual(tracked_artist_match(" MURAKAMI ", names), "Takashi Murakami")
        self.assertTrue(is_calendar_artist("Murakami", "", keys))
        self.assertFalse(is_calendar_artist("Murakami", "", frozenset()))
        for credit in ("Tomoharu Murakami", "Murakami Jinbei", "Murakami (1925–1996)",
                       "Murakami and Another Artist", "Inspired by Murakami", "Portrait of Murakami"):
            with self.subTest(credit=credit):
                self.assertFalse(is_calendar_artist(credit, "Takashi Murakami", keys))

    def test_normalization_aliases_and_contributors(self):
        names = tracked_artist_names(CALENDAR_ROSTER)
        for credit, expected in (
            ("MIRO, Joan", "Joan Miró"),
            ("Okamoto, Tarō", "Taro Okamoto"),
            ("MAN RAY", "Man Ray"),
            ("MARINI, MARINO", "Marino Marini"),
            ("Alexander Calder", "Alexander (1898) Calder"),
            ("Clifton Karhu", "Clifton Carhu"),
            ("Gerald Brockhurst", "Gerald Leslie Brockhurst"),
            ("Roy Lichenstein", "Roy Lichtenstein"),
            ("Salvatore Dali", "Salvador Dalí"),
            ("Fernand Le'ger", "Fernand Léger"),
            ("Louis Justin Lauent Icart", "Louis Icart"),
            ("Karel Christiaan Appel", "Karel Appel"),
            ("Elsworth Kelly", "Ellsworth Kelly"),
            ("Wilfredo Lam", "Wifredo Lam"),
            ("Toulouse Lautrec", "Henri de Toulouse-Lautrec"),
            ("George Braque", "Georges Braque"),
            ("JOAN MIRÓ I FERRÀ", "Joan Miró"),
            ("Utagawa Hiroshige", "Hiroshige (1797)"),
            ("John Nieto", "John W Nieto"),
            ("Pierre-Auguste Renoir", "Auguste Renoir"),
            ("After Roberto Sebastián Matta", "Roberto Matta"),
            ("nach Pablo Picasso", "Pablo Picasso"),
            ("Henri Matisse (French, 1869–1954)", "Henri Matisse"),
            ("Shepard FAIREY x Jamie REID", "Shepard Fairey"),
            ("Tristan Tzara (poems) and Joan Miró (lithographs)", "Joan Miró"),
        ):
            with self.subTest(credit=credit):
                self.assertEqual(tracked_artist_match(credit, names), expected)

    def test_verified_group_credits_require_the_whole_line_and_a_current_contributor(self):
        banner = "J. Dine, R. Indiana, N. Krushenick, R. Lichtenstein, A. Warhol and T. Wesselmann"
        names = tracked_artist_names(CALENDAR_ROSTER)
        for artist in ("Jim Dine", "Roy Lichtenstein", "Andy Warhol", "Robert Indiana"):
            keys = frozenset(k for k, v in names.items() if v == artist)
            self.assertTrue(is_calendar_artist(banner, "", keys))
        self.assertFalse(is_calendar_artist(banner, "Arman", frozenset({"arman"})))
        self.assertTrue(is_calendar_artist("Chagall and Soulages", "", frozenset(names)))
        for credit in ("Chagall", "Soulages", "A. Warhol", "Chagall and another artist",
                       "Portrait of Chagall and Soulages", "Inspired by " + banner, "Style of Wilfredo Lam"):
            self.assertFalse(is_calendar_artist(credit, "Andy Warhol", frozenset(names)))

    def test_qualified_reproduction_credits_require_the_whole_line_and_roster_artist(self):
        names = tracked_artist_names(CALENDAR_ROSTER)
        for credit, artist in (
            ("D’après Bansky", "Banksy"),
            ("JOSEP VALLÈS I ROVIRA, with reproductions after DALÍ", "Salvador Dalí"),
        ):
            with self.subTest(credit=credit):
                self.assertEqual(tracked_artist_match(credit, names), artist)
                without_artist = frozenset(k for k, v in names.items() if v != artist)
                self.assertFalse(is_calendar_artist(credit, artist, without_artist))
        for credit in ("Bansky", "Bansky (crédit du catalogue)", "NOT BANKSY", "DALÍ",
                       "JOSEP VALLÈS I ROVIRA", "Another artist, with reproductions after DALÍ"):
            self.assertFalse(is_calendar_artist(credit, "Banksy", frozenset(names)), credit)

    def test_unrelated_or_missing_credits_cannot_inherit_a_watch_label(self):
        keys = calendar_artist_keys()
        for artist, watch in (
            ("", "Joan Miró"),
            ("", "Taro Okamoto"),
            ("Portrait of Man Ray", "Man Ray"),
            ("Marini", "Marino Marini"),
            ("After Another Artist", "Joan Miró"),
            ("Arman Vahanyan (American, 1930-2000)", "Arman"),
            ("Arman Vahanyan and Another Artist", "Arman"),
            ("Utagawa Hiroshige II", "Hiroshige (1797)"),
            ("Shmuel Katz", "Alex Katz"),
            ("Salvatore Brancato", "Salvador Dalí"),
            ("Léger", "Fernand Léger"),
            ("Icart", "Louis Icart"),
            ("In the style of Karel Christiaan Appel", "Karel Appel"),
            ("In the style of George Braque", "Georges Braque"),
            ("Portrait of Elsworth Kelly", "Ellsworth Kelly"),
            ("Ippô Okamoto", "Taro Okamoto"),
            ("Brockhurst", "Gerald Leslie Brockhurst"),
            ("In the style of Roy Lichenstein", "Roy Lichtenstein"),
            ("Various artists (portfolio)", "Joan Miró"),
            ("Inspired by Edgar Degas and Sonia Delaunay", "Edgar Degas"),
            ("Portrait of Pablo Picasso", "Pablo Picasso"),
            ("Pablo Picasso (style of)", "Pablo Picasso"),
            ("nach Unbekannt", "Pablo Picasso"),
        ):
            with self.subTest(artist=artist):
                self.assertFalse(is_calendar_artist(artist, watch, keys))
        group = "D’après plusieurs artistes, de Dürer à Dufy"
        self.assertTrue(is_calendar_artist(group, "Albrecht Dürer", keys))
        self.assertFalse(is_calendar_artist(group, "Andy Warhol", keys))
        self.assertFalse(is_calendar_artist(group, "", keys))
        self.assertTrue(is_calendar_artist("Andy Warhol", "Unknown artist", keys))

    def test_named_portfolio_contributors_and_qualified_credits(self):
        names = tracked_artist_names(CALENDAR_ROSTER)
        for credit, expected in (
            ("Arman, Boris Bucan, Corneille, José De Guimaraes And Luis Gordillo", "Arman"),
            ("Allan Kaprow, Wolf Vostell, Panamarenko and other artists", "Panamarenko"),
            ("Christo-Jeanne Claude, Paul Bogaret, Antonio Girbes", "Christo"),
            ("Hiroshige, Shuntai, Toyokini I", "Hiroshige (1797)"),
            ("Various Artists, including Roy Lichtenstein", "Roy Lichtenstein"),
            ("Georg Baselitz and others, with a record sleeve by Andy Warhol", "Andy Warhol"),
            ("Pablo Picasso (ink drawing); photographer uncredited", "Pablo Picasso"),
            ("Joan Miró (bois gravés), Jacques Dupin (texte)", "Joan Miró"),
            ("Valério Adami, D’après Joan Miró (reproductions)", "Joan Miró"),
            ("D’après Pablo Picasso (catalogue), Christian Bérard", "Pablo Picasso"),
            ("After Utagawa Hiroshige (reprint)", "Hiroshige (1797)"),
            ("After Henri Matisse (collotype after his drawing)", "Henri Matisse"),
            ("Henry Moore (sculptor, signatory and attributed photographer)", "Henry (1898) Moore"),
            ("Gerhard Richter (catalogued as Gerard Richter)", "Gerhard Richter"),
            ("Léonor Fini (catalogued as Léonord Fini)", "Leonor Fini"),
            ("Alexandre CALDER", "Alexander (1898) Calder"),
            ("After Sonia Delaunay-Terk", "Sonia Delaunay"),
            ("HENRI MARIE RAYMOND DE TOULOUSE- LAUTREC-MONFA", "Henri de Toulouse-Lautrec"),
            ("Antoni Tàpies Puig for Artika", "Antoni Tàpies"),
            ("D’après Albert DURER", "Albrecht (1471) Dürer"),
            ("D’après Yoshimoto Nara", "Yoshitomo Nara"),
        ):
            with self.subTest(credit=credit):
                self.assertEqual(tracked_artist_match(credit, names), expected)
                self.assertTrue(is_calendar_artist(credit, "", frozenset(names)))

    def test_reference_lists_and_surname_first_names_do_not_supply_credits(self):
        for credit in (
            "Vahanyan, Arman", "Vahanyan, Arman, another artist",
            "Arman Vahanyan, Boris Bucan, Corneille", "Jeanne-Claude",
            "Hiroshige UTAGAWA, école de (XIXe siècle)", "École de Pablo Picasso",
            "Uncredited posters for exhibitions of Kandinsky, Walasse Ting, Riopelle and René Char",
            "Signed by Keith Haring; poster designer unspecified",
            "Photographs of artists, including Roy Lichtenstein",
            "Unidentified photographers (Yayoi Kusama installations)",
            "Max Ernst (exhibition credit)", "Various artists (catalogued as Joan Miró)",
            "Alexander Stirling Calder", "After Robert Delaunay", "Utagawa Hiroshige II (reprint)",
        ):
            with self.subTest(credit=credit):
                self.assertFalse(is_calendar_artist(credit, "Arman", calendar_artist_keys()))
