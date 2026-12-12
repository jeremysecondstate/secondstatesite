from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from catalogapp.tracked_artists import (
    CALENDAR_ROSTER, calendar_artist_keys, is_calendar_artist, tracked_artist_match, tracked_artist_names,
)


class CalendarArtistTests(TestCase):
    def test_markdown_table_is_the_only_roster(self):
        names = tracked_artist_names(CALENDAR_ROSTER)
        self.assertEqual(len(set(names.values())), 119)
        self.assertEqual(calendar_artist_keys(), frozenset(names))
        for name in set(names.values()):
            self.assertEqual(tracked_artist_match(name, names), name)
        for name in ("Joseph Beuys", "Wassily Kandinsky", "Jacques Villon", "BULK-1A", "Unknown"):
            self.assertEqual(tracked_artist_match(name, names), "")

    def test_markdown_edit_changes_the_roster_and_aliases_without_reading_html(self):
        table = (
            "| # | BULK-1A | BULK-1B | BULK-2A | BULK-2B |\n"
            "| ---: | --- | --- | --- | --- |\n"
            "| 1 | Joan Miró | | | Leroy Neimann |\n"
            "\n| 2 | Andy Warhol | | | |\n"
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

    def test_normalization_aliases_and_contributors(self):
        names = tracked_artist_names(CALENDAR_ROSTER)
        for credit, expected in (
            ("MIRO, Joan", "Joan Miró"),
            ("Alexander Calder", "Alexander (1898) Calder"),
            ("Clifton Karhu", "Clifton Carhu"),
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

    def test_unrelated_or_missing_credits_cannot_inherit_a_watch_label(self):
        keys = calendar_artist_keys()
        for artist, watch in (
            ("", "Joan Miró"),
            ("After Another Artist", "Joan Miró"),
            ("Arman Vahanyan (American, 1930-2000)", "Arman"),
            ("Arman Vahanyan and Another Artist", "Arman"),
            ("Utagawa Hiroshige II", "Hiroshige (1797)"),
            ("Shmuel Katz", "Alex Katz"),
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
