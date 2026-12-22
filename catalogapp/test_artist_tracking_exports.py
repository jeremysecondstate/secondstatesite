"""Offline coverage for Calendar and worker projections of the same tracked artists."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import artist_tracking_exports as exports
from .artist_tracking_exports import bulk_3a_names, bulk_3a_url, render_tracking_files
from .bookmark_watchlist import invaluable_search_artists
from .tracked_artists import CALENDAR_ROSTER, tracked_artist_match, tracked_artist_names


SEARCH = "https://www.invaluable.com/search?artistName=Taro%2520Okamoto&artistName=Alice%2520Neel"
FILTERS = "&Fine%20Art=Prints&Fine%20Art=Posters&sort=endDateAsc&query=fine%2520art"
HTML = (f'<A HREF="{SEARCH}{FILTERS}" ICON="unchanged">BULK-3A</A>'
        f'<A HREF="{SEARCH}{FILTERS}">BULK-3B</A>\r\n').encode()
TABLE = (
    "# Calendar artists\r\n\r\n**4 artists**\r\n"
    "| # | BULK-1A (1) | BULK-1B (0) | BULK-2A (0) | BULK-2B (0) | BULK-3A (2) | Calendar additions (1) |\r\n"
    "|---:|---|---|---|---|---|---|\r\n"
    "|  1 | Joan Miró | | | | Taro Okamoto | Hiroshi Yoshida |\r\n"
    "|  2 |           | | | | Alice Neel   |                 |\r\n"
    "\r\nUnrelated notes **17 artists**"
).encode("utf-8-sig")


class ArtistTrackingExportTests(TestCase):
    def test_kandinsky_uses_one_invaluable_filter_and_one_roster_entry_in_either_order(self):
        expected = render_tracking_files(HTML, TABLE, ["Wassily Kandinsky"])
        for names in (["Vassily Kandinsky"], ["Vassily Kandinsky", "Wassily Kandinsky"],
                      ["Wassily Kandinsky", "Vassily Kandinsky"]):
            html, roster = render_tracking_files(HTML, TABLE, names)
            self.assertEqual((html, roster), expected)
            self.assertEqual(html.count(b"artistName=Wassily%2520Kandinsky"), 1)
            self.assertEqual(roster.count(b"Kandinsky"), 1)
            self.assertEqual(render_tracking_files(html, roster, names), expected)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / CALENDAR_ROSTER.name
            path.write_bytes(expected[1])
            names = tracked_artist_names(path)
            self.assertEqual(tracked_artist_match("Vassily KANDINSKY (after)", names), "Wassily Kandinsky")
            self.assertEqual(tracked_artist_match("Anton Skorubsky Kandinsky", names), "")

    def test_current_export_and_roster_share_canonical_names_and_preserve_3b(self):
        html = exports.BOOKMARKS.read_bytes()
        roster = CALENDAR_ROSTER.read_bytes()
        names = ["Man Ray", "Marino Marini", "Ray, Man", "MARINI, MARINO", "Pablo Ruiz Picasso",
                 "Murakami", "LeRoy Neiman", "Okamoto, Tarō"]
        self.assertEqual(render_tracking_files(html, roster, names), (html, roster))
        names.extend(["Édouard Manet", "Manet, Edouard", "Georgia O’Keeffe"])
        url = bulk_3a_url(names)
        self.assertEqual(bulk_3a_names(url)[-2:], ("Édouard Manet", "Georgia O’Keeffe"))
        self.assertIn("&artistName=%25C3%2589douard%2520Manet&artistName=Georgia%2520O%25E2%2580%2599Keeffe", url)
        self.assertEqual(set(invaluable_search_artists(url)), set(bulk_3a_names(url)))
        new_html, new_roster = render_tracking_files(html, roster, names)
        self.assertEqual(new_html, html.replace(bulk_3a_url([]).encode(), url.encode()))
        self.assertEqual(render_tracking_files(new_html, new_roster, names), (new_html, new_roster))
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / CALENDAR_ROSTER.name
            path.write_bytes(new_roster)
            table = tracked_artist_names(path)
            self.assertEqual(tracked_artist_match("Manet, Edouard", table), "Édouard Manet")
            self.assertEqual(tracked_artist_match("Georgia O’Keeffe", table), "Georgia O’Keeffe")
            self.assertEqual(set(table.values()) - set(tracked_artist_names(CALENDAR_ROSTER).values()),
                             {"Édouard Manet", "Georgia O’Keeffe"})

    def test_restore_either_file_and_grow_full_table_without_touching_footer(self):
        names = ["Man Ray", "Marino Marini", "RAY, MAN"]
        html, table = render_tracking_files(HTML, TABLE, names)
        self.assertEqual(html, HTML.replace(FILTERS.encode(), b"&artistName=Man%2520Ray&artistName=Marino%2520Marini"
                                            + FILTERS.encode(), 1))
        self.assertTrue(table.startswith("# Calendar artists\r\n\r\n**6 artists**".encode("utf-8-sig")))
        self.assertIn(b"BULK-3A (4)", table)
        self.assertIn(b"|  3 |           | | | | Man Ray      |                 |\r\n", table)
        self.assertTrue(table.endswith(b"|  4 |           | | | | Marino Marini |                 |\r\n"
                                       b"\r\nUnrelated notes **17 artists**"))
        for first, second in ((HTML, table), (html, TABLE), (html, table)):
            self.assertEqual(render_tracking_files(first, second, names), (html, table))

    def test_a_discovery_only_artist_can_join_3a_without_changing_3b(self):
        discovery = b'<A HREF="https://www.invaluable.com/search?artistName=Kawase%2520Hasui">BULK-3B</A>'
        source = HTML.split(b"</A>")[0] + b"</A>" + discovery
        html, roster = render_tracking_files(source, TABLE, ["Kawase Hasui"])
        self.assertTrue(html.endswith(discovery))
        self.assertIn(b"&artistName=Kawase%2520Hasui&Fine", html)
        self.assertIn(b"| Kawase Hasui |", roster)
        self.assertEqual(render_tracking_files(html, roster, ["Hasui Kawase"]), (html, roster))

    def test_escaped_bookmarks_archives_and_unterminated_roster(self):
        old = b'<H3>OLD</H3><DL><A HREF="https://example.org/">BULK-3A</A></DL>'
        source = old + HTML.replace(b"&", b"&amp;")
        table = TABLE.split(b"\r\n\r\nUnrelated")[0]
        html, roster = render_tracking_files(source, table, ["René D'Arcy"])
        self.assertEqual(html, source.replace(b"&amp;Fine", b"&amp;artistName=Ren%25C3%25A9%2520D%2527Arcy&amp;Fine", 1))
        self.assertFalse(roster.endswith(b"\n"))
        self.assertEqual(render_tracking_files(html, roster, ["Rene D’Arcy"]), (html, roster))

    def test_refresh_cached_bookmark_by_stat(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "artist-links.html"
            path.write_bytes(HTML)
            with patch.object(exports, "BOOKMARKS", path), patch.object(exports, "_source", wraps=exports._source) as load:
                self.assertEqual(bulk_3a_url([]), SEARCH + FILTERS)
                self.assertIn("artistName=Man%2520Ray", bulk_3a_url(["Man Ray"]))
                self.assertEqual(load.call_count, 1)
                path.write_bytes(HTML.replace(b"Taro%2520Okamoto", b"Marino%2520Marini"))
                self.assertEqual(bulk_3a_names(bulk_3a_url([])), ("Marino Marini", "Alice Neel"))
                self.assertEqual(load.call_count, 2)

    def test_url_capacity_includes_the_double_encoded_name(self):
        argument = "&artistName=Man%2520Ray"
        url = SEARCH + "&q="
        padded = url.ljust(8192 - len(argument), "x")
        html = f'<A HREF="{padded}">BULK-3A</A>'.encode()
        result, _ = render_tracking_files(html, TABLE, ["Man Ray"])
        self.assertEqual(len(result) - len(html), len(argument))
        with self.assertRaisesRegex(ValueError, r"BULK-3A is full.*8192"):
            render_tracking_files(html, TABLE, ["Man Ray", "Marino Marini"])

    def test_reject_unsafe_names_invalid_targets_and_malformed_rosters(self):
        for name in ("", " ", "Unknown", "Uncredited", "Anonymous", "Various Artists", "<tag>",
                     "A|B", "A#B", "A\nB", "A\tB", "A\u202eB", "A\x00B", "A%20B", "A" * 161, 42):
            with self.subTest(name=name), self.assertRaises(ValueError):
                render_tracking_files(HTML, TABLE, [name])
        for html in (b"", HTML + HTML, HTML.replace(b"www.invaluable.com", b"example.org"),
                     HTML.replace(b"artistName", b"keyword")):
            with self.subTest(html=html), self.assertRaises(ValueError):
                render_tracking_files(html, TABLE, ["Man Ray"])
        for roster in (b"", TABLE.replace(b"BULK-3A", b"BULK-3B"), TABLE.replace(b"|  2 |", b"|  9 |")):
            with self.subTest(roster=roster), self.assertRaises(ValueError):
                render_tracking_files(HTML, roster, ["Man Ray"])
