"""Offline contract between the bookmark export and the Calendar's visual search action."""

from pathlib import Path

from django.test import SimpleTestCase

from catalogapp.artprice_artist_links import extract_artprice_bookmarks
from catalogapp.artprice_visual_links import VISUAL_FOLDER, artprice_visual_url, sync_artprice_visual_links
from catalogapp.bookmark_watchlist import parse_netscape_bookmarks
from .artprice_research_links import group_visual_links


ICART = "https://www.artprice.com/artist/14235/louis-icart"
INDIANA = "https://www.artprice.com/artist/14269/robert-indiana"
SEARCH = "https://www.artprice.com/visual-search/search?filter_idartists={}&filter_idcategories=2"


class VisualSearchTests(SimpleTestCase):
    def test_export_contains_exactly_one_visual_search_for_every_bookmarked_artist_id(self):
        html = (Path(__file__).resolve().parents[1] / "docs" / "artist-links.html").read_text(encoding="utf-8")
        artists = extract_artprice_bookmarks(html)
        expected = list(dict.fromkeys(SEARCH.format(b.artist_id) for b in artists))
        actual = [entry.url for entry in parse_netscape_bookmarks(html) if VISUAL_FOLDER in entry.folder_path]
        self.assertTrue(expected)
        self.assertEqual(actual, expected)
        self.assertEqual(sync_artprice_visual_links(html), html)

    def test_sync_preserves_adjacent_folders_and_deduplicates_aliases_by_id(self):
        source = (
            '<DL><p>\r\n    <DT><H3>ARTPRICE</H3>\r\n    <DL><p>\r\n'
            f'        <DT><A HREF="{ICART}/lots/pasts?idcategory=1">Icart, Louis: History</A>\r\n'
            f'        <DT><A HREF="{ICART}">Louis Icart</A>\r\n'
            f'        <DT><A HREF="{INDIANA}">Robert Indiana</A>\r\n'
            '    </DL><p>\r\n'
        )
        other = '    <DT><H3>Other</H3>\r\n    <DL><p>\r\n    </DL><p>\r\n</DL><p>\r\n'
        updated = sync_artprice_visual_links(source + other)
        self.assertTrue(updated.startswith(source))
        self.assertTrue(updated.endswith(other))
        self.assertNotIn("\n", updated.replace("\r\n", ""))
        self.assertEqual(updated.count("filter_idartists=14235&amp;filter_idcategories=2"), 1)
        self.assertEqual(updated.count("filter_idartists=14269&amp;filter_idcategories=2"), 1)
        self.assertEqual(extract_artprice_bookmarks(updated), extract_artprice_bookmarks(source + other))
        self.assertEqual(sync_artprice_visual_links(updated), updated)
        self.assertEqual(sync_artprice_visual_links(updated.replace(INDIANA, ICART)).count("filter_idartists="), 1)

    def test_artist_urls_only(self):
        self.assertEqual(artprice_visual_url(ICART), SEARCH.format(14235))
        self.assertEqual(artprice_visual_url(INDIANA + "/lots/pasts?keyword=love"), SEARCH.format(14269))
        for bad in ("", ICART.replace("14235", "0"), ICART.replace(".com/", ".com.invalid/"),
                    "https://www.artprice.com/lots/search?filter_idartists=14235", SEARCH.format(14235)):
            self.assertEqual(artprice_visual_url(bad), "")

    def test_group_credits_exclude_unresolved_and_repeated_artists(self):
        self.assertEqual(group_visual_links([
            {"artist": "Louis Icart", "url": ICART},
            {"artist": "Icart", "url": ICART + "/lots/pasts"},
            {"artist": "Unresolved", "url": "", "kind": "search"},
            {"artist": "Robert Indiana", "url": INDIANA},
        ]), [
            {"artist": "Louis Icart", "url": SEARCH.format(14235)},
            {"artist": "Robert Indiana", "url": SEARCH.format(14269)},
        ])
