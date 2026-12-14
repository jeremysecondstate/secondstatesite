"""Portable setup counts follow the packaged export without building an archive."""

from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from urllib.parse import urlencode

from scripts.build_invaluable_collector import portable_instructions


def bookmark(title, artists, categories=(), *, parent=""):
    params = [("artistName", artist) for artist in artists]
    params.extend(("Fine Art", category) for category in categories)
    if parent:
        params.append(("supercategoryName", parent))
    url = "https://www.invaluable.com/search?" + urlencode(params)
    return f'<DT><A HREF="{escape(url, quote=True)}">{escape(title)}</A>'


class PortableGuideTests(TestCase):
    def instructions(self, entries):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "intake.html"
            path.write_text("<DL>" + "".join(entries) + "</DL>", encoding="utf-8")
            return portable_instructions("test", path)

    def test_named_split_excludes_legacy_counts_and_preserves_multiple_categories(self):
        categories = ("Prints", "Drawings", "Mixed Media")
        entries = [bookmark("Old bulk", ["Old A", "Old B"]), bookmark("Single", ["Other"])]
        entries.extend(bookmark(title, ["Shared", title], categories) for title in
                       ("BULK-1A", "BULK-1B", "BULK-2A", "BULK-2B"))
        entries.append(bookmark("BULK-3B", ["Shared", "Hiroshi Yoshida"], parent="Asian Art & Antiques"))
        for artists in (["Taro Okamoto"], ["Taro Okamoto", "Another Artist"]):
            with self.subTest(artists=artists):
                extra = bookmark("BULK-3A", artists, (*categories, "Posters", "General"))
                guide = self.instructions([extra, *entries])
                total = len(artists) + 6
                self.assertIn(f"6 bulk searches covering {total} distinct artist names (2 + 2 + 2 + 2 + {len(artists)} + 2)", guide)
                self.assertIn("BULK-1A uses Drawings, Mixed Media, Prints.", guide)
                self.assertIn("BULK-3A uses Drawings, General, Mixed Media, Posters, Prints.", guide)
                self.assertIn("BULK-3B uses Asian Art & Antiques.", guide)
                self.assertIn(f"{total} selected artist names", guide)

    def test_legacy_and_single_artist_exports_derive_their_own_counts(self):
        guide = self.instructions([
            bookmark("Old 1", ["A", "B"], ["Prints"]),
            bookmark("Old 2", ["B", "C", "D"], ["Prints"]),
            bookmark("Single", ["Skipped"]),
        ])
        self.assertIn("2 bulk searches covering 4 distinct artist names (2 + 3)", guide)
        self.assertIn("Selected category filters include Prints.", guide)
        guide = self.instructions([bookmark("A", ["A"]), bookmark("B", ["B"])])
        self.assertIn("2 artist searches covering 2 distinct artist names (1 + 1)", guide)
        self.assertIn("no category restriction", guide)

    def test_incomplete_named_split_cannot_be_packaged_as_a_legacy_fallback(self):
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.instructions([bookmark("BULK-1A", ["A", "B"]), bookmark("Old", ["C", "D"])])
