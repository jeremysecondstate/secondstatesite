"""Private Fall Inventory preview and recipient catalog checks."""
import json
from hashlib import sha256
import os
import re
import time
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from django.contrib.auth.models import AnonymousUser, User
from django.test import SimpleTestCase
from django.urls import reverse
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PIL import Image
from reportlab.platypus import Paragraph

from scripts.build_inventory_catalog import build
from . import capital_snapshot, inventory_publication


class InventoryProposalTests(SimpleTestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, SUPREME_PRIVATE_DATA_ROOT=str(root)))
        static = root / "static"
        static.mkdir()
        self.enterContext(self.settings(STATIC_ROOT=static))
        self.user = self.enterContext(patch("django.contrib.auth.middleware.get_user"))
        self.user.return_value = User(username="cataloguer", is_staff=True)
        self.workspace = reverse("inventory_proposals")
        self.pdf = reverse("inventory_proposal_pdf")
        self.photo = reverse("inventory_proposal_photo", args=["SS-1"])
        self.books = root / "capital" / "books.json"
        self.package = root / "inventory" / "catalog.zip"
        self.books.parent.mkdir()
        self.package.parent.mkdir()

        self.first = dict(id="SS-1", artist="León, María", title="Coast", year="1970", medium="Etching",
                          cost=87654, low=91234, high=99876, vendor="Private vendor",
                          edition="Supplier Lot 411", location="Vault A", review="Check invoice")
        self.second = {**self.first, "id": "SS-2", "low": 125.50, "high": 320}
        self.third = dict(id="SS-3", artist="Yu, Lee", title="Beacon", medium="Woodcut")
        self.write_books([self.third, self.second, self.first])
        stream = BytesIO()
        Image.new("RGB", (120, 80), "teal").save(stream, format="JPEG")
        self.jpeg = stream.getvalue()
        source = dict(source_artist="León, María", source_title="Coast")
        with ZipFile(self.package, "w") as package:
            package.writestr("entries.json", json.dumps({
                "SS-1": dict(source, edition="7/25", description="First impression."),
                "SS-2": dict(source, edition="9/25", description="Second impression."),
            }))
            package.writestr("SS-1.jpg", self.jpeg)

    def write_books(self, rows):
        other = dict(id="SS-4", artist="Other, Pat", title="Excluded work")
        inventories = [
            dict(sheet="Fall Inventory", count=len(rows), items=rows),
            dict(sheet="Fall Inventory Archive", count=1, items=[other]),
        ]
        self.books.write_text(json.dumps({"internal": {"inventories": inventories}}), encoding="utf-8")

    def assert_recipient_safe(self, text):
        text = text.replace(",", "")
        for private in ("Private vendor", "Supplier Lot 411", "Vault A", "Check invoice", "87654",
                        "Excluded work"):
            self.assertNotIn(private, text)

    def render_pdf(self, pages, **params):
        with patch("reportlab.platypus.Paragraph", wraps=Paragraph) as paragraphs:
            response = self.client.get(self.pdf, params)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("no-store", response["Cache-Control"])
        data = b"".join(response.streaming_content)
        self.assertEqual(len(re.findall(rb"/Type\s*/Page\b", data)), pages)
        text = "\n".join(call.args[0] for call in paragraphs.call_args_list)
        self.assert_recipient_safe(text)
        self.assertNotIn("SS-", text)
        return data, text

    def test_all_routes_require_active_staff(self):
        for user in (AnonymousUser(), User(), User(is_staff=True, is_active=False)):
            self.user.return_value = user
            for route in (self.workspace, self.pdf, self.photo):
                with self.subTest(user=user, route=route):
                    self.assertEqual(self.client.get(route).status_code, 302)

    def test_only_signed_current_catalog_can_replace_the_private_package(self):
        signer = Ed25519PrivateKey.generate()
        self.enterContext(patch.dict(os.environ, CAPITAL_PUBLIC_KEY=signer.public_key().public_bytes_raw().hex()))
        url = reverse("inventory_proposal_sync")
        data = self.package.read_bytes()

        def post(body, *, age=0, signed=None, wrong_domain=False):
            timestamp = int(time.time()) - age
            digest = sha256(body if signed is None else signed).hexdigest()
            message = inventory_publication.signed_message(timestamp, digest)
            if wrong_domain:
                message = capital_snapshot.DOMAIN + body
            return self.client.post(url, body, content_type="application/zip", HTTP_X_CATALOG_SHA256=digest,
                                    HTTP_X_CATALOG_TIME=str(timestamp), HTTP_X_CATALOG_SIGNATURE=signer.sign(message).hex())

        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, data, content_type="application/zip").status_code, 403)
        self.assertEqual(post(data, wrong_domain=True).status_code, 403)
        self.assertEqual(post(data, age=600).status_code, 403)
        self.assertEqual(post(data + b"x", signed=data).status_code, 400)
        self.assertEqual(post(b"not a catalog").status_code, 400)
        self.assertEqual(self.package.read_bytes(), data)
        self.package.unlink()
        self.user.return_value = AnonymousUser()
        receipt = post(data).json()
        self.assertEqual(receipt["sha256"], sha256(data).hexdigest())
        self.assertEqual((receipt["works"], receipt["reviewed"], receipt["photos"]), (3, 2, 1))
        self.assertGreater(receipt["pdf_bytes"], 1000)
        self.assertEqual(self.package.read_bytes(), data)
        self.assertEqual(post(data).status_code, 200)
        self.write_books([{**self.first, "title": "Renamed"}, self.second])
        self.assertEqual(post(data).status_code, 400)
        self.assertEqual(self.package.read_bytes(), data)

    def test_staff_navigation_and_read_only_routes(self):
        page = self.client.get(self.workspace)
        self.assertContains(page, f'href="{self.workspace}" aria-current="page">Inventory Catalog</a>')
        self.assertContains(page, reverse("calendar_consignment_proposals"))
        for url in (self.pdf, self.photo, self.workspace):
            self.assertEqual(self.client.post(url).status_code, 405)
        self.user.return_value = User(username="visitor")
        self.assertNotContains(self.client.get(reverse("about")), self.workspace)

    def test_compiler_validates_source_and_leaves_previous_package_on_failure(self):
        folder = self.package.parent / "source"
        folder.mkdir()
        (folder / "SS-1.jpg").write_bytes(self.jpeg)
        data = {"SS-1": dict(source_artist="León, María", source_title="Coast", dimensions="6 × 8 in.")}
        source = folder / "entries.json"
        source.write_text(json.dumps(data))
        build(folder, self.package, [self.first])
        self.assertContains(self.client.get(self.workspace), "6 × 8 in.")
        original = self.package.read_bytes()
        for invalid in ({"cost": "Private acquisition"}, {"source_title": "Another work"}):
            source.write_text(json.dumps({"SS-1": {**data["SS-1"], **invalid}}))
            with self.assertRaises(ValueError):
                build(folder, self.package, [self.first])
            self.assertEqual(original, self.package.read_bytes())

    def test_empty_inventory_does_not_fall_back_to_other_sheets_or_package(self):
        self.write_books([])
        self.assertContains(self.client.get(self.workspace), "No works in Fall Inventory")
        self.assertEqual(self.client.get(self.pdf).status_code, 404)
        self.assertEqual(self.client.get(self.photo).status_code, 404)

    def test_duplicate_artwork_ids_block_ambiguous_exports(self):
        self.write_books([self.first, {**self.first, "title": "Different print"}])
        self.assertContains(self.client.get(self.workspace), "Fall Inventory is unavailable")
        self.assertEqual(self.client.get(self.pdf).status_code, 404)

    def test_same_title_keeps_separate_impressions_and_only_reviewed_copy(self):
        page = self.client.get(self.workspace, {"work": "SS-2"})
        self.assertEqual([e.pk for e in page.context["entries"]], ["SS-1", "SS-2", "SS-3"])
        self.assertEqual(page.context["entry"].edition, "9/25")
        self.assertEqual(page.context["previous"].edition, "7/25")
        self.assertContains(page, "María León")
        self.assertContains(page, self.photo)
        self.assert_recipient_safe(page.content.decode())
        photo = self.client.get(self.photo)
        self.assertEqual(photo["Content-Type"], "image/jpeg")
        self.assertIn("no-store", photo["Cache-Control"])
        self.assertEqual(b"".join(photo.streaming_content), self.jpeg)

    def test_reused_id_drops_stale_copy_and_photo(self):
        self.write_books([{**self.first, "title": "New work"}])
        page = self.client.get(self.workspace)
        self.assertContains(page, "New work")
        self.assertNotContains(page, "First impression.")
        self.assertNotContains(page, self.photo)
        self.assertEqual(self.client.get(self.photo).status_code, 404)
        data, text = self.render_pdf(1)
        self.assertIn("New work", text)
        self.assertNotIn("First impression.", text)
        self.assertNotIn(b"/Subtype /Image", data)

    def test_full_catalog_keeps_unphotographed_works(self):
        self.assertContains(self.client.get(self.workspace), "2 works will export without a photograph")
        data, text = self.render_pdf(3)
        self.assertIn(b"/Subtype /Image", data)
        self.assertEqual(text.count("Coast"), 2)
        self.assertIn("First impression.", text)
        self.assertIn("Second impression.", text)
        self.assertIn("Beacon", text)

    def test_appraisal_ranges_come_from_each_live_book_row(self):
        summary = "Subtotal (2 of 3 works): $91,359.50–$100,196"
        page = self.client.get(self.workspace)
        self.assertContains(page, "1 estimate pending")
        self.assertContains(page, 'data-low="12550" data-high="32000"')
        self.assertContains(page, summary)
        self.assertContains(page, "Estimate: $91,234–$99,876")
        _, text = self.render_pdf(3)
        self.assertEqual(text.count("Estimate: "), 3)
        self.assertIn("First impression.\nEstimate: $91,234–$99,876", text)
        self.assertIn("Second impression.\nEstimate: $125.50–$320", text)
        self.assertTrue(text.endswith("Estimate: Pending\n" + summary))
        self.write_books([{**self.first, "low": 200, "high": 400}])
        _, text = self.render_pdf(1)
        self.assertTrue(text.endswith("Estimate: $200–$400"))
        self.assertNotIn("91,234", text)

    def test_selection_totals_exclude_unselected_and_pending_works(self):
        _, text = self.render_pdf(2, work=["SS-1", "SS-2", "SS-2"])
        self.assertTrue(text.endswith("Total: $91,359.50–$100,196"))
        _, text = self.render_pdf(2, work=["SS-2", "SS-3"])
        self.assertTrue(text.endswith("Subtotal (1 of 2 works): $125.50–$320"))
        self.assertNotIn("91,234", text)
        _, text = self.render_pdf(1, work="SS-3")
        self.assertTrue(text.endswith("Estimate: Pending"))
        self.assertNotIn("$", text)

    def test_invalid_or_incomplete_ranges_never_generate_a_total(self):
        for low, high in [(1, None), (0, 10), (3, 2), ("Pending", 50), ("NaN", 5), (20, "Infinity")]:
            with self.subTest(low=low, high=high):
                self.write_books([{**self.first, "low": low, "high": high}, self.third])
                _, text = self.render_pdf(2)
                self.assertEqual(text.count("Estimate: Pending"), 2)
                self.assertNotIn("$", text)

    def test_single_and_repeated_selection_export_each_requested_id_once(self):
        data, text = self.render_pdf(1, work="SS-2")
        self.assertNotIn(b"/Subtype /Image", data)
        self.assertIn("Second impression.", text)
        self.assertNotIn("First impression.", text)
        data, text = self.render_pdf(2, scope="selection", work=["SS-3", "SS-1", "SS-3"])
        self.assertIn(b"/Subtype /Image", data)
        self.assertEqual(text.count("Beacon"), 1)
        self.assertIn("First impression.", text)
        self.assertNotIn("Second impression.", text)

    def test_invalid_selection_never_exports_the_whole_roster(self):
        for params in ({"scope": "selection"}, {"work": ""}, {"work": ["SS-1", "SS-4"]}):
            with self.subTest(params=params):
                self.assertEqual(self.client.get(self.pdf, params).status_code, 404)
        self.assertEqual(self.client.get(self.workspace, {"work": "SS-4"}).status_code, 404)
