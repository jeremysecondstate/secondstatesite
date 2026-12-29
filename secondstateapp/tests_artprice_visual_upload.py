"""Saved Artprice Visual Search results in the Calendar workbench."""

import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from PIL import Image

from .tests_artprice_react_store import react_store_html
from .tests_artprice_saved_page import raster
from .tests_artprice_visual import visual_card, visual_page
from .tests_calendar import watch_lot


class ArtpriceVisualUploadTests(TestCase):
    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("visual-search", is_staff=True))
        lot = watch_lot(
            artist="Hiroaki Takahashi", artist_watchlist_name="Hiroaki Takahashi",
            title="Mount Fuji from Mizukubo", medium="Woodcut",
        )
        self.upload_url = reverse("auction_lot_artprice_analysis", args=(lot.pk,))
        self.resale_url = reverse("auction_lot_liveart_analysis", args=(lot.pk,))

    def upload(self, html, filename="fuji.html", **fields):
        response = self.client.post(self.upload_url, {
            "action": "add_sources",
            "artprice_html": SimpleUploadedFile(filename, html.encode("utf-8"), content_type="text/html"),
            **fields,
        })
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["analysis"]

    def preview(self):
        response = self.client.get(self.resale_url)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["analysis"]

    def test_only_sold_results_are_available_and_other_artists_need_manual_selection(self):
        page = visual_page(
            visual_card("35164224", "$ 1,000", artist="Hiroaki  TAKAHASHI &amp; Koitsu  ISHIWATA"),
            visual_card("10129380", "Not sold"),
            visual_card("9142217", "$ 379"),
            visual_card("4999156", "$ 250", artist="Aki TAKAHASHI"),
            visual_card("20001", "Not listed"),
        )
        analysis = self.upload(page)
        self.assertEqual(analysis["sold_records_count"], 3)
        preview = self.preview()
        by_id = {item["id"]: item for item in preview["candidates"]}
        manual = ["artprice:35164224", "artprice:4999156"]
        self.assertCountEqual(by_id, [*manual, "artprice:9142217"])
        self.assertEqual(preview["selected_ids"], ["artprice:9142217"])
        self.assertEqual(preview["scenarios"][1]["resale_hammer"], "379.00")
        self.assertEqual(by_id["artprice:9142217"]["source_url"], "https://www.artprice.com/visual-search/lot/9142217")
        self.assertEqual(by_id[manual[0]]["artist"], "Hiroaki TAKAHASHI & Koitsu ISHIWATA")
        for identifier in manual:
            self.assertTrue(by_id[identifier]["selectable"])
            self.assertFalse(by_id[identifier]["selected"])
            self.assertTrue(by_id[identifier]["match_notes"])
        saved = self.client.post(self.resale_url, json.dumps({
            "action": "save", "selected_ids": manual, "assumptions": {},
        }), content_type="application/json")
        self.assertEqual(saved.status_code, 200, saved.content)
        self.assertCountEqual(self.preview()["selected_ids"], manual)

    def test_extensionless_companion_photo_attaches_to_its_exact_sold_card_on_reupload(self):
        page = visual_page(
            visual_card("10129380", "Not sold", image="./fuji_files/xl"),
            visual_card("9142217", "$ 379", image="./fuji_files/xl(1)"),
            visual_card("42397404", "$ 2,100", image="./fuji_files/xl(2)"),
        )
        self.upload(page)
        picture = BytesIO()
        Image.new("RGB", (48, 32), "navy").save(picture, "JPEG")
        with TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=Path(folder) / "media"):
            analysis = self.upload(
                page, artprice_companion_path=["fuji_files/xl(1)"],
                artprice_companion_image=[SimpleUploadedFile("xl(1)", picture.getvalue())],
            )
            self.assertEqual(analysis["source_count"], 1)
            self.assertEqual(analysis["sold_records_count"], 2)
            sales = {item["provider_id"]: item for item in self.preview()["candidates"]}
            self.assertFalse(sales["42397404"].get("image_url"))
            url = sales["9142217"]["image_url"]
            self.assertRegex(url, r"^/calendar/artprice-images/[0-9a-f]{64}\.jpg$")
            response = self.client.get(url)
            try:
                self.assertEqual(response.status_code, 200)
                with Image.open(BytesIO(b"".join(response.streaming_content))) as artwork:
                    self.assertEqual(artwork.size, (48, 32))
            finally:
                response.close()

    def test_visual_photo_status_counts_only_uploaded_sold_cards_and_explicit_placeholders(self):
        name = "1ReTSQFcIoycMFALY8F46Q"
        placeholder = visual_card("101").replace(
            '<img src="./fuji_files/xl" alt="Mt...">', '<div class="ai-result-card__no-pict"></div>',
        )
        page = visual_page(
            placeholder, visual_card("102", "$ 200", image="./fuji_files/" + name), visual_card("103", "Not sold"),
        )
        self.upload(visual_page(visual_card("104", "$ 400")), "other.html")
        self.upload(page)
        with TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=Path(folder) / "media"):
            response = self.client.post(self.upload_url, {
                "action": "add_sources",
                "artprice_html": SimpleUploadedFile("fuji.html", page.encode()),
                "artprice_companion_path": ["fuji_files/" + name],
                "artprice_companion_image": [SimpleUploadedFile(name, raster("navy"))],
            })
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["visual_photo_status"], {"saved": 1, "missing": 0, "unavailable": 1})
            self.assertEqual(response.json()["analysis"]["sold_records_count"], 3)
            # A second page can supply the missing reference. A previously saved photo still counts.
            response = self.client.post(self.upload_url, {
                "action": "add_sources",
                "artprice_html": [
                    SimpleUploadedFile("lake.html", visual_page(visual_card("101", image="./lake_files/xl")).encode()),
                    SimpleUploadedFile("fuji.html", page.encode()),
                ],
            })
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["visual_photo_status"], {"saved": 1, "missing": 1, "unavailable": 0})

    def test_multiple_pages_keep_same_named_photos_in_their_own_folders(self):
        fuji = visual_page(
            visual_card("9142217", "$ 379"),
            visual_card("42397404", "$ 2,100", image="./lake_files/xl"),
        )
        lake = visual_page(visual_card("333", "$ 800", image="./lake_files/xl"))
        with TemporaryDirectory() as folder, self.settings(MEDIA_ROOT=Path(folder) / "media"):
            response = self.client.post(self.upload_url, {
                "action": "add_sources",
                "artprice_html": [
                    SimpleUploadedFile("fuji.html", fuji.encode()),
                    SimpleUploadedFile("lake.htm", lake.encode()),
                ],
                # Photo order deliberately differs from page order.
                "artprice_companion_path": ["lake_files/xl", "fuji_files/xl"],
                "artprice_companion_image": [
                    SimpleUploadedFile("xl", raster("blue")),
                    SimpleUploadedFile("xl", raster("red")),
                ],
            })
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["analysis"]["source_count"], 2)
            sales = {item["provider_id"]: item for item in self.preview()["candidates"]}
            self.assertFalse(sales["42397404"].get("image_url"))
            for identifier, channel in (("9142217", 0), ("333", 2)):
                delivered = self.client.get(sales[identifier]["image_url"])
                try:
                    self.assertEqual(delivered.status_code, 200)
                    with Image.open(BytesIO(b"".join(delivered.streaming_content))) as artwork:
                        self.assertGreater(artwork.getpixel((1, 1))[channel], 250)
                finally:
                    delivered.close()

    def test_one_bad_or_ambiguous_photo_path_rejects_the_whole_batch(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(self.settings(MEDIA_ROOT=Path(folder) / "media"))
        fuji = visual_page(visual_card("9142217")).encode()
        lake = visual_page(visual_card("333", "$ 800", image="./lake_files/xl")).encode()
        for filename, path, image_name in (
            ("fuji.html", "fuji_files/xl(1)", "xl(1)"),
            ("fuji.htm", "fuji_files/xl(1)", "xl(1)"),
            ("lake.htm", "unrelated_files/xl", "xl"),
            ("lake.htm", "lake_files/../fuji_files/xl", "xl"),
            ("lake.htm", "lake_files/wrong-name", "xl"),
            ("lake.htm", "fuji_files/xl", "xl"),
        ):
            with self.subTest(filename=filename, path=path):
                response = self.client.post(self.upload_url, {
                    "action": "add_sources",
                    "artprice_html": [SimpleUploadedFile("fuji.html", fuji), SimpleUploadedFile(filename, lake)],
                    "artprice_companion_path": ["fuji_files/xl", path],
                    "artprice_companion_image": [
                        SimpleUploadedFile("xl", raster("red")),
                        SimpleUploadedFile(image_name, raster("blue")),
                    ],
                })
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn("matching _files folder", response.json()["error"])
                self.assertIsNone(self.client.get(self.upload_url).json()["analysis"])

    def test_visual_and_artist_pages_share_a_sale_and_keep_ordinary_selection_behavior(self):
        self.upload(visual_page(
            visual_card("34000614", "$ 6,284", artist="Hasui KAWASE"),
            visual_card("9142217", "$ 379"),
        ))
        self.assertEqual(self.preview()["selected_ids"], ["artprice:9142217"])
        ordinary = react_store_html({
            "42397404": {
                "id": 42397404, "title": "Mount Fuji from Mizukubo", "price": "$ 2,100",
                "saleDtStart": "03 Jun 2026", "auctioneerName": "Leland Little", "number": "3072",
                "artistOrAssociation": "Hiroaki TAKAHASHI", "lotstatus": 1,
            },
            "34000614": {
                "id": 34000614, "title": "Autumn in Hirano", "price": "$ 6,284",
                "saleDtStart": "24 May 2024", "auctioneerName": "Mainichi Auction Inc.", "number": "260",
                "artistOrAssociation": "Hasui KAWASE", "lotstatus": 1,
            },
        })
        analysis = self.upload(ordinary, "artist.html")
        self.assertEqual(analysis["raw_sold_records_count"], 4)
        self.assertEqual(analysis["sold_records_count"], 3)
        self.assertEqual(analysis["duplicate_records_count"], 1)
        shared = next(row for row in analysis["comparables"] if row["provider_id"] == "34000614")
        self.assertEqual(shared["source_filenames"], ["fuji.html", "artist.html"])
        self.assertEqual(shared["lot_number"], "260")
        self.assertCountEqual(self.preview()["selected_ids"], [
            "artprice:42397404", "artprice:34000614", "artprice:9142217",
        ])
