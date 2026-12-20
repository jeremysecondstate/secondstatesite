"""The named bookmark searches supersede archived bulk selections."""

from dataclasses import replace
from html import escape
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import parse_qsl, urlencode, urlsplit

from catalogapp.bookmark_watchlist import (
    BookmarkEntry, INVALUABLE_INTAKE_BULK_TITLES, canonicalize_bookmark_url,
    expand_invaluable_bulk_entries, invaluable_search_artists, parse_bookmarks_html, parse_netscape_bookmarks,
    select_invaluable_discovery_entries, select_invaluable_intake_entries,
)
from catalogapp.watchlist_adapters import InvaluableAdapter
from catalogapp.watchlist_bookmark_source import load_bookmark_source
from catalogapp.watchlist_cache import WatchlistCache
from catalogapp.watchlist_invaluable_pages import import_saved_invaluable_pages
from scripts import import_invaluable_capture as cli
from secondstateapp.tests_watchlist_capture_bundle import NOW, bundle, hit, snapshot


ROOT = Path(__file__).resolve().parents[1]
MEDIA = ("Prints", "Drawings", "Mixed Media")
EXTRA_MEDIA = (*MEDIA, "Posters", "General")
ASIAN_ART = "Asian Art & Antiques"


def search(title, *artists, media=MEDIA, folder="Current"):
    query = [("artistName", artist) for artist in artists]
    query.extend(("Fine Art", medium) for medium in media)
    query.extend((("query", "fine art"), ("keyword", "fine art"), ("sort", "endDateAsc")))
    return BookmarkEntry(folder_path=(folder,), title=title,
                         url="https://www.invaluable.com/search?" + urlencode(query))


def asian_search(*artists):
    params = [("supercategoryName", ASIAN_ART), ("query", "fine art"), ("sort", "endDateAsc")]
    params.extend(("artistName", artist) for artist in artists)
    return BookmarkEntry(folder_path=("Group 5",), title="BULK-3B",
                         url="https://www.invaluable.com/search?" + urlencode(params))


def html(entries):
    return "<DL>" + "".join(
        f'<DT><H3>{escape(entry.folder)}</H3><DL><DT><A HREF="{escape(entry.url, quote=True)}">'
        f'{escape(entry.title)}</A></DL>' for entry in entries
    ) + "</DL>"


class SplitIntakeSelectionTests(TestCase):
    def setUp(self):
        self.split = [search(title, f"Artist {index}A", f"Artist {index}B", folder=f"Group {index}")
                      for index, title in enumerate(INVALUABLE_INTAKE_BULK_TITLES[:4])]
        self.split.append(search("BULK-3A", "Taro Okamoto", media=EXTRA_MEDIA, folder="Group 4"))
        self.split.append(asian_search("Artist 3A", "Hiroshi Yoshida"))

    def test_complete_split_excludes_old_bulks_but_preserves_singles_and_research(self):
        old = search("BULK 1", "Archived A", "Archived B", folder="OLD")
        single = search("Single", "Individual Artist", media=("Prints",))
        research = BookmarkEntry(folder_path=("ARTPRICE",), title="Research", url="https://www.artprice.com/artist/1/example")
        selected = select_invaluable_intake_entries([old, single, *self.split, research])
        self.assertEqual(selected, [single, *self.split, research])
        self.assertEqual(select_invaluable_discovery_entries([old, single, *reversed(self.split), research]), self.split)
        expanded = parse_bookmarks_html(html([old, single, *self.split, research]))
        self.assertEqual({entry.artist for entry in expanded},
                         {"Individual Artist", "Taro Okamoto", "Hiroshi Yoshida",
                          *(f"Artist {index}{suffix}" for index in range(4) for suffix in "AB")})
        self.assertTrue(all(len(invaluable_search_artists(entry.url)) == 1 for entry in expanded))
        self.assertEqual(len([entry for entry in expanded if entry.artist == "Artist 3A"]), 2)

    def test_partial_invalid_and_conflicting_named_sets_fail_without_legacy_fallback(self):
        old = search("BULK 1", "Archived A", "Archived B")
        with self.assertRaisesRegex(ValueError, "missing BULK-3A"):
            parse_bookmarks_html(html([*self.split[:4], self.split[5], old]))
        with self.assertRaisesRegex(ValueError, "missing BULK-3B"):
            parse_bookmarks_html(html([*self.split[:-1], old]))
        with self.assertRaisesRegex(ValueError, "missing BULK-2B"):
            parse_bookmarks_html(html([*self.split[:3], self.split[-1], old]))
        with self.assertRaisesRegex(ValueError, "BULK-1A must contain"):
            parse_bookmarks_html(html([replace(self.split[0], url="https://www.invaluable.com/search?artistName=One"), *self.split[1:]]))
        with self.assertRaisesRegex(ValueError, "conflicting searches named BULK-1A"):
            parse_bookmarks_html(html([*self.split, search("BULK-1A", "Different", "Artists")]))
        self.assertEqual(len(parse_bookmarks_html(html([*self.split, self.split[0]]))), 11)

    def test_archived_named_bookmark_cannot_conflict_or_complete_an_active_set(self):
        archived = search("BULK-3A", "Old Artist", folder="Old")
        self.assertEqual(select_invaluable_discovery_entries([archived, *self.split]), self.split)
        with self.assertRaisesRegex(ValueError, "missing BULK-3A"):
            select_invaluable_discovery_entries([archived, *self.split[:4], self.split[5]])
        self.assertEqual(select_invaluable_discovery_entries([archived]), [])

    def test_singleton_needs_an_explicit_artist_and_a_distinct_public_search(self):
        for url in ("https://www.invaluable.com/search?query=Taro+Okamoto",
                    "https://www.invaluable.com/search?artistName=",
                    "https://user:private@www.invaluable.com/search?artistName=Taro+Okamoto"):
            with self.subTest(url=url), self.assertRaisesRegex(ValueError, "BULK-3A must contain"):
                parse_bookmarks_html(html([*self.split[:4], replace(self.split[4], url=url), self.split[5]]))
        with self.assertRaisesRegex(ValueError, "distinct searches"):
            select_invaluable_discovery_entries([*self.split[:4], replace(self.split[4], url=self.split[0].url), self.split[5]])
        with self.assertRaisesRegex(ValueError, "conflicting searches named BULK-3A"):
            select_invaluable_discovery_entries([*self.split, search("BULK-3A", "Someone Else")])

    def test_asian_search_can_have_one_artist_but_needs_its_own_parent_category(self):
        entry = asian_search("Artist 3A")
        entries = [*self.split[:5], entry]
        self.assertEqual(select_invaluable_discovery_entries(entries), entries)
        self.assertEqual(len(parse_bookmarks_html(html(entries))), 10)
        for invalid in (search("BULK-3B", "Artist 3A"),
                        replace(entry, url=entry.url.replace("Asian+Art+%26+Antiques", "Fine+Art")),
                        replace(entry, url=entry.url + "&supercategoryName=Fine+Art")):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "Asian Art & Antiques"):
                select_invaluable_discovery_entries([*entries[:5], invalid])
        with self.assertRaisesRegex(ValueError, "BULK-3B must contain"):
            select_invaluable_discovery_entries([*entries[:5], asian_search()])

    def test_profile_scan_uses_artist_facet_even_when_query_comes_first(self):
        third = replace(self.split[4], url=self.split[4].url.replace("?artistName=", "?q=fine+art&artistName="))
        browser = {"roots": {"bookmark_bar": {"type": "folder", "name": "Bookmarks bar", "children": [
            {"type": "url", "name": entry.title, "url": entry.url} for entry in [*self.split[:4], third, self.split[5]]
        ]}}}
        with TemporaryDirectory() as directory:
            path = Path(directory) / "Bookmarks"
            path.write_text(json.dumps(browser), encoding="utf-8")
            watches, _ = load_bookmark_source(path)
        self.assertEqual(len(watches), 11)
        self.assertEqual(watches[8].watch_label, "Taro Okamoto")
        self.assertEqual(watches[8].url, canonicalize_bookmark_url(third.url))

    def test_folder_choice_happens_after_complete_set_validation(self):
        entries = parse_bookmarks_html(html(self.split), selected_folders=["Group 0"])
        self.assertEqual({entry.artist for entry in entries}, {"Artist 0A", "Artist 0B"})

    def test_all_invalid_reserved_urls_cannot_fall_back_to_valid_archived_bulk(self):
        old = search("BULK 1", "Archived A", "Archived B")
        for invalid in ("not-a-url", "https://example.com/search?artistName=A&artistName=B",
                        "https://user:private@www.invaluable.com/search?artistName=A&artistName=B"):
            entries = [*(replace(entry, url=invalid) for entry in self.split), old]
            with self.subTest(url=invalid):
                with self.assertRaisesRegex(ValueError, "BULK-1A must contain"):
                    parse_bookmarks_html(html(entries))
                with TemporaryDirectory() as directory:
                    path = Path(directory) / "bookmarks.html"
                    path.write_text(html(entries), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "BULK-1A must contain"):
                        load_bookmark_source(path)
                    browser = Path(directory) / "Bookmarks"
                    browser.write_text(json.dumps({"roots": {"bookmark_bar": {
                        "type": "folder", "name": "Bookmarks bar", "children": [
                            {"type": "url", "name": entry.title, "url": entry.url} for entry in entries
                        ],
                    }}}), encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "BULK-1A must contain"):
                        load_bookmark_source(browser)

    def test_legacy_two_bulk_and_single_exports_keep_existing_behavior(self):
        legacy = [search("BULK 1", "Artist A", "Artist B", media=("Prints",)),
                  search("BULK 2", "Artist C", "Artist D", media=("Prints",))]
        self.assertEqual(select_invaluable_intake_entries(legacy), legacy)
        self.assertEqual({entry.artist for entry in parse_bookmarks_html(html(legacy))},
                         {"Artist A", "Artist B", "Artist C", "Artist D"})
        single = search("Single", "Artist E", media=("Prints",))
        self.assertEqual([entry.artist for entry in parse_bookmarks_html(html([single]))], ["Artist E"])

    def test_full_capture_requires_every_current_search_even_if_empty(self):
        with TemporaryDirectory() as directory, patch.object(cli, "sync_watchlist_lots") as sync:
            bookmarks = Path(directory) / "bookmarks.html"
            bookmarks.write_text(html(self.split), encoding="utf-8")
            capture = Path(directory) / "capture.json"
            args = [str(capture), "--bookmarks", str(bookmarks), "--cache", str(Path(directory) / "cache.sqlite3"),
                    "--require-current-bulks", "--sync"]
            pages = [snapshot([], entry=entry) for entry in self.split]
            capture.write_text(json.dumps(bundle(pages[:-1])), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing BULK-3B"):
                cli.main(args)
            capture.write_text(json.dumps(bundle(pages)), encoding="utf-8")
            with patch("builtins.print"):
                self.assertEqual(cli.main(args), 0)
            pages[4] = snapshot([hit("22", artist="Taro Okamoto")], entry=self.split[4], total=2, size=1)
            capture.write_text(json.dumps(bundle(pages)), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "BULK-3A: incomplete"):
                cli.main(args)
            pages[4] = snapshot([], entry=search("BULK-3A", "Taro Okamoto", "Another Artist", media=EXTRA_MEDIA))
            capture.write_text(json.dumps(bundle(pages)), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "does not match"):
                cli.main(args)
            sync.assert_not_called()

    def test_complete_coverage_rejects_wrong_scope_category_artist_and_repeated_pages_before_writes(self):
        entry = self.split[5]
        good = hit("789", artist="Hiroshi Yoshida", supercategoryName=ASIAN_ART, categoryName="Japanese")
        missing = dict(good)
        del missing["supercategoryName"]
        wrong_query = replace(entry, url=entry.url.replace("query=fine+art", "keyword=prints"))
        wrong_parent = replace(entry, url=entry.url.replace("Asian+Art+%26+Antiques", "Fine+Art"))
        with TemporaryDirectory() as directory, WatchlistCache(":memory:") as cache:
            path = Path(directory) / "capture.json"
            for message, pages in [
                ("does not match", [snapshot([], entry=wrong_query)]),
                ("does not match", [snapshot([], entry=wrong_parent)]),
                ("lot category", [snapshot([missing], entry=entry)]),
                ("lot category", [snapshot([{**good, "supercategoryName": "Fine Art"}], entry=entry)]),
                ("artistName", [snapshot([{**good, "artistName": "Artist 3B"}], entry=entry)]),
                ("artistName", [snapshot([{**good, "artistName": ""}], entry=entry)]),
                ("duplicate lot", [snapshot([good], entry=entry, total=2, page=page) for page in range(2)]),
            ]:
                capture = [snapshot([], entry=item) for item in self.split[:5]] + pages
                path.write_text(json.dumps(bundle(capture)), encoding="utf-8")
                with self.subTest(message=message, pages=pages), self.assertRaisesRegex(ValueError, message):
                    import_saved_invaluable_pages([path], self.split, cache, now=NOW, required_bulks=self.split)
                self.assertIsNone(cache.get("invaluable:789"))

    def test_same_lot_in_two_scopes_counts_once_and_both_watches_keep_membership(self):
        pages = [snapshot([], entry=entry) for entry in self.split]
        lot = hit("300", artist="Artist 3A")
        pages[3] = snapshot([lot], entry=self.split[3])
        asian = self.split[5]
        alternate = replace(asian, url=asian.url.replace("query=", "keyword="))
        pages[5] = snapshot([{**lot, "categoryName": "Japanese", "supercategoryName": ASIAN_ART}], entry=alternate)
        entries = parse_bookmarks_html(html(self.split))
        with TemporaryDirectory() as directory, WatchlistCache(":memory:") as cache:
            path = Path(directory) / "capture.json"
            path.write_text(json.dumps(bundle(pages)), encoding="utf-8")
            result = import_saved_invaluable_pages([path], entries, cache, now=NOW, required_bulks=self.split)
            self.assertEqual(result.errors, [])
            self.assertEqual(result.metrics.bookmark_urls, 11)
            self.assertEqual(result.metrics.artists, 10)
            self.assertEqual(result.metrics.new_lots, 1)
            self.assertEqual([lot.artist for lot in result.lots], ["Artist 3A"])
            self.assertEqual(len([entry for entry in entries if cache.lots_for_watch_url(entry.url)]), 2)
            for entry in entries:
                self.assertEqual(bool(cache.lots_for_watch_url(entry.url)), entry.artist == "Artist 3A")

    def test_actual_export_keeps_all_named_searches_with_their_own_filters(self):
        raw = parse_netscape_bookmarks((ROOT / "docs/artist-links.html").read_text(encoding="utf-8-sig"))
        bulks = select_invaluable_discovery_entries(raw)
        self.assertEqual([entry.title for entry in bulks], ["BULK-1A", "BULK-1B", "BULK-2A", "BULK-2B", "BULK-3A", "BULK-3B"])
        self.assertTrue(all(entry in raw for entry in bulks))
        self.assertTrue({"Taro Okamoto", "Alice Neel", "Man Ray", "Marino Marini"}
                        <= set(invaluable_search_artists(bulks[4].url)))
        artists = {artist for entry in bulks for artist in invaluable_search_artists(entry.url)}
        self.assertGreaterEqual(len(artists), 132)
        asian_artists = set(invaluable_search_artists(bulks[5].url))
        self.assertTrue({"Hiroshige (1797)", "Hiroshige (1826)", "Hasui Kawase", "Kawase Hasui"} <= asian_artists)
        bulk_2b = next(entry for entry in bulks if entry.title == "BULK-2B")
        self.assertEqual(asian_artists.intersection(invaluable_search_artists(bulk_2b.url)),
                         {"Hiroshige (1797)", "Kiyoshi Saito", "Tsuchiya Koitsu"})
        self.assertTrue({"Hiroshige (1797)", "Kiyoshi Saito", "Eisho Narazaki", "Tsuchiya Koitsu",
                         "Ido Masao", "Toshi Yoshida"}.issubset(invaluable_search_artists(bulk_2b.url)))
        old = [entry for entry in raw if entry.title in {"BULK 1", "BULK 2"}
               and "OLD" in entry.folder_path]
        if old:
            old_artists = {artist for entry in old for artist in invaluable_search_artists(entry.url)}
            self.assertTrue(old_artists <= artists)
        for entry in bulks:
            filters = parse_qsl(urlsplit(canonicalize_bookmark_url(entry.url)).query)
            if entry.title == "BULK-3B":
                self.assertIn(("supercategoryName", ASIAN_ART), filters)
                self.assertIn(("query", "fine art"), filters)
                self.assertNotIn("Fine Art", dict(filters))
                params = InvaluableAdapter()._catalog_request_payload(entry.url)["requests"][0]["params"]
                self.assertEqual(params["query"], "fine art")
                self.assertEqual(params["facetFilters"], [[f"artistName:{name}" for name in sorted(asian_artists)],
                                                          [f"supercategoryName:{ASIAN_ART}"]])
                continue
            media = EXTRA_MEDIA if entry.title == "BULK-3A" else MEDIA
            self.assertEqual({value for key, value in filters if key == "Fine Art"}, set(media))
        entries, _ = load_bookmark_source(ROOT / "docs/artist-links.html")
        self.assertEqual({entry.artist for entry in entries if entry.source == "Invaluable"}, artists)


class SplitIntakeCategoryTests(TestCase):
    def test_asian_parent_filter_preserves_explicit_credits_and_rejects_contradictions(self):
        names = ("Hiroshige (1797)", "Hiroshige (1826)", "Kawase Hasui", "Hasui Kawase")
        entry = asian_search(*names)
        hits = [hit(str(index), artist=name, categoryName="Japanese", supercategoryName=ASIAN_ART)
                for index, name in enumerate(names)]
        hits.append(hit("99", artist=names[0], categoryName="Japanese", supercategoryName="Fine Art"))
        with TemporaryDirectory() as directory, WatchlistCache(":memory:") as cache:
            path = Path(directory) / "capture.json"
            path.write_text(json.dumps(bundle([snapshot(hits, entry=entry)])), encoding="utf-8")
            result = import_saved_invaluable_pages([path], [entry], cache, now=NOW)
            self.assertEqual(result.errors, [])
            self.assertEqual({lot.source_lot_id: (lot.artist, lot.artist_watchlist_name) for lot in result.lots},
                             {str(i): (name, name) for i, name in enumerate(names)})
            self.assertIsNone(cache.get("invaluable:99"))
            for watch in expand_invaluable_bulk_entries([entry]):
                self.assertEqual([lot.artist for lot in cache.lots_for_watch_url(watch.url)], [watch.artist])

    def test_third_list_singleton_and_expansion_preserve_five_categories_and_artist_credits(self):
        for artists in (("Taro Okamoto",), ("Taro Okamoto", "Another Artist")):
            with self.subTest(artists=artists), TemporaryDirectory() as directory, WatchlistCache(":memory:") as cache:
                entry = search("BULK-3A", *artists, media=EXTRA_MEDIA)
                hits = [hit(f"{i}-{j}", artist=artist, categoryName=medium)
                        for i, artist in enumerate(artists) for j, medium in enumerate(EXTRA_MEDIA)]
                hits.append(hit("excluded", artist="Taro Okamoto", categoryName="Paintings"))
                path = Path(directory) / "capture.json"
                path.write_text(json.dumps(bundle([snapshot(hits, entry=entry)])), encoding="utf-8")
                result = import_saved_invaluable_pages([path], [entry], cache, now=NOW)
                self.assertEqual(result.errors, [])
                self.assertEqual(len(result.lots), len(artists) * len(EXTRA_MEDIA))
                self.assertEqual({lot.artist for lot in result.lots}, set(artists))
                self.assertTrue(all(lot.artist == lot.artist_watchlist_name for lot in result.lots))
                self.assertIsNone(cache.get("invaluable:excluded"))
                narrow = search("Three categories", "Taro Okamoto")
                rejected = import_saved_invaluable_pages([path], parse_bookmarks_html(html([narrow])), cache, now=NOW)
                self.assertIn("filters do not match", " ".join(rejected.errors))

    def test_catalog_request_groups_same_category_choices_as_or_and_preserves_other_groups(self):
        entry = search("Multi media", "Artist A", media=(*MEDIA, "Prints"))
        url = canonicalize_bookmark_url(entry.url + "&Jewelry=Rings")
        facets = InvaluableAdapter()._catalog_request_payload(url)["requests"][0]["params"]["facetFilters"]
        self.assertEqual(facets, [["artistName:Artist A"],
                                 ["Fine Art:Drawings", "Fine Art:Mixed Media", "Fine Art:Prints"],
                                 ["Jewelry:Rings"]])

    def test_mixed_media_capture_routes_once_per_lot_and_preserves_exact_scope(self):
        entry = search("Bulk", "Artist A", "Artist B")
        narrow = search("Prints only", "Artist A", media=("Prints",))
        entries = parse_bookmarks_html(html([entry, narrow]))
        hits = [hit(str(index), artist="Artist A", categoryName=medium) for index, medium in enumerate(MEDIA)]
        hits.append(hit("excluded", artist="Artist A", categoryName="Paintings"))
        with TemporaryDirectory() as directory, WatchlistCache(":memory:") as cache:
            path = Path(directory) / "capture.json"
            path.write_text(json.dumps(bundle([snapshot(hits, entry=entry)])), encoding="utf-8")
            with patch("requests.sessions.Session.request", side_effect=AssertionError("Offline import")):
                result = import_saved_invaluable_pages([path], entries, cache, now=NOW)
            self.assertEqual(result.errors, [])
            self.assertEqual(result.metrics.new_lots, 3)
            self.assertEqual(len(result.lots), 3)
            self.assertEqual(cache.lots_for_watch_url(canonicalize_bookmark_url(narrow.url)), [])
            self.assertIsNone(cache.get("invaluable:excluded"))
            # A print-only saved watch cannot claim coverage of this broader capture.
            with WatchlistCache(":memory:") as narrow_cache:
                rejected = import_saved_invaluable_pages([path], parse_bookmarks_html(html([narrow])), narrow_cache, now=NOW)
                self.assertIn("filters do not match", " ".join(rejected.errors))
                self.assertEqual(rejected.metrics.new_lots, 0)
