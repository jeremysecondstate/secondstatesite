from django.test import SimpleTestCase

from .oliver_houses import is_oliver_house, oliver_house_name, oliver_house_names


class OliverHouseMembershipTests(SimpleTestCase):
    def test_all_workbook_houses_are_included_in_workbook_order(self):
        expected = (
            "Sotheby's", "Christie's", "Bonhams", "Phillips", "Swann Auction Galleries",
            "Doyle", "Rago Auctions", "Wright", "John Moran Auctioneers", "Heritage Auctions",
            "Freeman's", "Artcurial", "Dorotheum", "Bukowskis", "Bradford's Auction Galleries",
            "Los Angeles Modern Auctions (LAMA)", "Clars Auctions",
        )
        self.assertEqual(oliver_house_names()[:17], expected)
        self.assertEqual(oliver_house_names()[17:], ("Ketterer Kunst",))
        self.assertTrue(is_oliver_house("Ketterer Kunst"))
        self.assertFalse(is_oliver_house("Ketterer Kunst affiliate"))
        for name in expected:
            with self.subTest(name=name):
                self.assertTrue(is_oliver_house(name))
                self.assertEqual(oliver_house_name(name), name)

    def test_observed_calendar_names_match_explicit_aliases(self):
        aliases = {
            "Bradford's": "Bradford's Auction Galleries",
            "Rago Arts and Auction Center": "Rago Auctions",
            "Los Angeles Modern Auctions": "Los Angeles Modern Auctions (LAMA)",
            "Freeman’s": "Freeman's",
            "Dorotheum · online print auctions": "Dorotheum",
            "Bukowskis · themed online auctions": "Bukowskis",
        }
        for name, canonical in aliases.items():
            with self.subTest(name=name):
                self.assertTrue(is_oliver_house(name))
                self.assertEqual(oliver_house_name(name), canonical)

    def test_case_unicode_punctuation_and_spacing_do_not_prevent_membership(self):
        for name in (
            "  PHILLIPS\t", "SOTHEBY’S", "Christies", "Freeman\u02bcs",
            "Swann  Auction\nGalleries", "John Moran, Auctioneers", "Ｂｏｎｈａｍｓ",
            "Los Angeles Modern Auctions [LAMA]", "Freeman&rsquo;s", "Freemanâ€™s",
        ):
            with self.subTest(name=name):
                self.assertTrue(is_oliver_house(name))
                self.assertIn(oliver_house_name(name), oliver_house_names())

    def test_similar_names_affiliates_and_unlisted_houses_are_excluded(self):
        for name in (
            "Artcurial Beurret Bailly Widmer", "Bonhams Skinner", "Bonhams Cornette de Saint Cyr",
            "Freeman's | Hindman", "Heritage Auctions Europe", "Phillips Auctioneers Example",
            "Wright & Company", "Clarke Auction Gallery", "Rago Auctions Example",
            "Bradford's Collectibles", "Not Bonhams", "Sotheby's Example", "Dorotheum affiliate",
            "Bukowskis affiliate",
        ):
            with self.subTest(name=name):
                self.assertFalse(is_oliver_house(name))
                self.assertEqual(oliver_house_name(name), "")

    def test_short_names_are_not_inferred_and_missing_names_are_excluded(self):
        for name in ("Heritage", "Swann", "Rago", "Moran", "Clars", "LAMA", "", "   ", None):
            with self.subTest(name=name):
                self.assertFalse(is_oliver_house(name))
                self.assertEqual(oliver_house_name(name), "")

    def test_aliases_resolve_to_one_canonical_house_label(self):
        variants = ("Bradford's Auction Galleries", "Bradford's", "BRADFORD’S", "Bradford&apos;s")
        self.assertEqual({oliver_house_name(name) for name in variants}, {"Bradford's Auction Galleries"})
