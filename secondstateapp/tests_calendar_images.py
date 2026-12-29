from __future__ import annotations

import base64
from io import BytesIO
import json
import os
from pathlib import Path
import tempfile
from unittest.mock import ANY, Mock, patch
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image
import requests

from .calendar_images import MAX_SAVED_IMAGE_BYTES, prepare_saved_calendar_image
from .calendar_views import _calendar_image_url, _calendar_lot_image, _lot_json, _photo_version
from .models import AuctionEmailBatch, AuctionEmailBatchItem, AuctionWatchArtist, AuctionWatchLot
from .tests_calendar import CALENDAR_ZONE, watch_lot


BUKOWSKIS_LISTING = dict(
    source="Bukowskis", source_lot_id="1739130", lot_number="1739130",
    lot_url="https://www.bukowskis.com/en/lots/1739130-marc-chagall-daphnis-et-chloe",
)
BUKOWSKIS_IMAGE = (
    "https://d3tj81smxskx4e.cloudfront.net/AdF3DL8n5zpS91XhJmJDDeW79IrwQuDw0i-3SOroEPM/"
    "s:768:768/rt:fit/sm:1/scp:1/q:75/fn:1739130-14732876_fullscreen/"
    "czM6Ly9hdWt0aW9u/LXByb2R1Y3Rpb24v/aXRlbV9pbWFnZXMv/MTczOTEzMC8xNDcz/Mjg3Nl9vcmlnaW5h/bC5qcGc"
)


def encoded_image(*, image_format="JPEG", size=(40, 60), color="gold", exif=None):
    output = BytesIO()
    options = {"exif": exif} if exif is not None else {}
    Image.new("RGB", size, color).save(output, format=image_format, **options)
    return base64.b64encode(output.getvalue()).decode("ascii")


class SavedCalendarImageValidationTests(SimpleTestCase):
    def test_accepts_supported_formats_and_removes_metadata_and_resizes(self):
        exif = Image.Exif()
        exif[270] = "Private source metadata"
        for image_format in ("JPEG", "PNG", "WEBP"):
            with self.subTest(image_format=image_format):
                content = prepare_saved_calendar_image(encoded_image(
                    image_format=image_format, size=(1800, 1000), exif=exif,
                ))
                with Image.open(BytesIO(content)) as image:
                    self.assertEqual(image.format, "JPEG")
                    self.assertEqual(image.size, (1600, 889))
                    self.assertFalse(image.getexif())
                    self.assertNotIn("Private source metadata", str(image.info))

    def test_rejects_invalid_formats_bytes_and_dimensions(self):
        invalid_images = (
            None, "", 1, "not base64!", "../../secret.jpg",
            base64.b64encode(b'<svg xmlns="http://www.w3.org/2000/svg"/>').decode("ascii"),
            base64.b64encode(b"not an image").decode("ascii"),
            encoded_image(image_format="GIF"),
            encoded_image(size=(8, 50)),
            encoded_image(size=(2001, 2000)),
            encoded_image()[:80],
        )
        for value in invalid_images:
            with self.subTest(value=str(value)[:40]):
                with self.assertRaises(ValueError):
                    prepare_saved_calendar_image(value)

    def test_rejects_oversized_encoded_and_decoded_data(self):
        for size in (MAX_SAVED_IMAGE_BYTES + 1, MAX_SAVED_IMAGE_BYTES + 10):
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, "512 KiB"):
                prepare_saved_calendar_image(base64.b64encode(b"x" * size).decode("ascii"))

    def test_relative_image_urls_accept_only_the_exact_saved_image_shape(self):
        valid = "/media/calendar-lots/" + "a" * 64 + ".jpg"
        self.assertEqual(_calendar_image_url(valid), valid)
        for url in (
            valid + "?query=1", valid + "/../private.jpg", valid + "\n",
            "/media/calendar-lots/../private.jpg", "/media/calendar-lots/%2e%2e/private.jpg",
            "/media/calendar-lots/" + "a" * 64 + ".svg", "//evil.example/image.jpg",
            "file:///C:/private/image.jpg", "data:image/jpeg;base64,aGVsbG8=",
        ):
            with self.subTest(url=url):
                self.assertEqual(_calendar_image_url(url), "")

    def test_bukowskis_requires_exact_gallery_host_asset_and_listing(self):
        photo = BUKOWSKIS_IMAGE
        self.assertEqual(_calendar_image_url(photo, **BUKOWSKIS_LISTING), photo)
        self.assertEqual(_calendar_image_url(photo), "")
        for url in (
            photo.replace("https:", "http:"), photo.replace(".net/", ".net.evil.test/"),
            photo.replace("d3tj81smxskx4e", "unrelated"), photo + "?tracking=1", photo + "#fragment",
            photo.replace("14732876", "14766550"), photo.replace("MTczOTEz", "MTc2NTE5"),
            photo.replace("fullscreen", "other"), photo.replace("768:768", "350:768"),
        ):
            with self.subTest(url=url):
                self.assertEqual(_calendar_image_url(url, **BUKOWSKIS_LISTING), "")
        for change in (
            {"source": "Other"}, {"source_lot_id": "1765196"}, {"lot_number": "1765196"},
            {"lot_url": BUKOWSKIS_LISTING["lot_url"].replace("1739130", "1765196")},
            {"lot_url": BUKOWSKIS_LISTING["lot_url"].replace(".com/", ".com.example/")},
        ):
            with self.subTest(change=change):
                self.assertEqual(_calendar_image_url(photo, **{**BUKOWSKIS_LISTING, **change}), "")

    def test_doyle_and_phillips_images_use_only_recognized_hosts(self):
        for url in ("https://dist.phillips.com/auction-assets/NY030726/123.jpg",
                    "https://goauctiondoyle.blob.core.windows.net/stock/123.jpg"):
            self.assertEqual(_calendar_image_url(url), url)
        self.assertEqual(_calendar_image_url("https://other.blob.core.windows.net/123.jpg"), "")
        self.assertEqual(_calendar_image_url("https://dist.phillips.com.evil.test/123.jpg"), "")

    def test_clars_cover_requires_its_exact_cdn_account_and_lot_path(self):
        photo = "https://images-cdn.auctionmobility.com/is3/auctionmobility-static/Q7Bf-1-OJD2F/1-DQOFIX/9086_1.jpg"
        self.assertEqual(_calendar_image_url(photo), photo)
        for bad in (
            photo.replace("OJD2F", "OTHER"), photo.replace("https:", "http:"),
            photo.replace(".com/", ".com.example/"), photo.replace("1-DQOFIX", ".."),
            photo.replace("9086_1.jpg", ""), photo + "?other=1",
            "https://image.invaluable.com/housePhotos/",
        ):
            with self.subTest(bad=bad):
                self.assertEqual(_calendar_image_url(bad), "")

    def test_bidvise_allows_only_lot_photos_in_the_catalog_bucket(self):
        photo = "https://bidvise-production.ams3.cdn.digitaloceanspaces.com/uploads/item_image/image/373567/fitted_20.jpg"
        self.assertEqual(_calendar_image_url(photo), photo)
        for bad in (
            photo.replace("bidvise-production", "other"), photo.replace(".com/", ".com.example/"),
            photo.replace("item_image", "site_image"), photo.replace("373567", ".."),
            photo.replace("373567", "%2e%2e"), photo.replace("https:", "http:"),
            photo.replace("fitted_20.jpg", "unrelated.svg"), photo + "?url=other",
        ):
            with self.subTest(bad=bad):
                self.assertEqual(_calendar_image_url(bad), "")

    def test_tiroche_photos_require_the_house_gallery_or_cover_on_bidspirit(self):
        base = "https://bidspirit-images.global.ssl.fastly.net/tiroche/cloned-images/"
        photo = base + "113693/006/a_ignore_q_80_w_1000_c_limit_006.jpg"
        for valid in (
            photo, base + "113693/006/a_ignore_q_80_w_400_h_400_c_fit_006.jpg",
            base + "113889/001/a_ignore_q_80_w_1000_c_limit_001.png",
        ):
            self.assertEqual(_calendar_image_url(valid), valid)
        for bad in (
            photo.replace("tiroche", "another"), photo.replace("https:", "http:"),
            photo.replace(".net/", ".net.example/"), photo.replace("113693", ".."),
            photo.replace("/006/", "/002/"), photo.replace(".jpg", ".svg"), photo + "?other=1",
        ):
            with self.subTest(bad=bad):
                self.assertEqual(_calendar_image_url(bad), "")

    def test_forum_images_require_the_exact_public_bucket_and_lot_path(self):
        base = "https://am-s3-bucket-assets.s3.eu-west-2.amazonaws.com"
        valid = base + "/forum/prod/lot_images/large/123/456.webp"
        self.assertEqual(_calendar_image_url(valid), valid)
        for url in (
            base + "/other/123.jpg", base + "/forum/prod/lot_images/../private.jpg",
            base + "/forum/prod/lot_images/%2e%2e/private.jpg",
            base + "/forum/prod/lot_images/large%5cprivate.jpg",
            valid.replace(".amazonaws.com", ".amazonaws.com.evil.test"),
            valid.replace("https:", "http:"),
        ):
            with self.subTest(url=url):
                self.assertEqual(_calendar_image_url(url), "")


class CalendarClipboardImageTests(TestCase):
    def setUp(self):
        session = self.enterContext(patch("secondstateapp.calendar_images.requests.Session"))
        self.session = session.return_value.__enter__.return_value
        self.get = self.session.get
        self.remote = self.get.return_value.__enter__.return_value
        self.remote.status_code = 200
        self.client.force_login(get_user_model().objects.create_user("clipboard-staff", is_staff=True))
        self.lot = watch_lot(auction_house="Michaan's Auctions", lot_number="4043",
                             image_url="https://cdn.drouot.com/d/lot/ftall/3176/189395/example")
        self.lot.refresh_from_db()
        self.path = reverse("auction_lot_clipboard_image", args=[self.lot.pk])
        self.url = _lot_json(self.lot, CALENDAR_ZONE)["clipboard_image_url"]

    def test_only_fetches_recorded_photo_on_request_and_returns_clean_oriented_png(self):
        self.assertEqual(urlsplit(self.url).path, self.path)
        self.get.assert_not_called()
        exif = Image.Exif()
        exif[274] = 6
        exif[270] = "Private source metadata"
        self.remote.iter_content.return_value = [base64.b64decode(encoded_image(exif=exif))]
        response = self.client.get(self.url + "&url=https://www.artprice.com/other.jpg")
        self.assertEqual(response.status_code, 200)
        self.get.assert_called_once_with(self.lot.image_url, allow_redirects=False, stream=True,
                                         headers=ANY, timeout=(3, 6))
        self.assertFalse(self.session.trust_env)
        self.assertIn("SecondState", self.get.call_args.kwargs["headers"]["User-Agent"])
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(response["Content-Type"], "image/png")
        with Image.open(BytesIO(response.content)) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.size, (60, 40))
            self.assertFalse(image.getexif())
            self.assertGreater(image.getpixel((5, 5))[0], 240)

    def test_only_staff_get_of_current_photo_can_contact_the_provider(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)
        self.assertEqual(self.client.get(self.path).status_code, 404)
        self.lot.image_url = "https://image.invaluable.com/housePhotos/Example/other.jpg"
        self.lot.save()
        self.assertEqual(self.client.get(self.url).status_code, 404)
        current = _lot_json(self.lot, CALENDAR_ZONE)["clipboard_image_url"]
        self.client.force_login(get_user_model().objects.create_user("visitor"))
        self.assertEqual(self.client.get(current).status_code, 302)
        self.client.logout()
        self.assertEqual(self.client.get(current).status_code, 302)
        self.get.assert_not_called()

    def test_no_download_of_missing_local_or_unapproved_images(self):
        for url in ("", "/media/calendar-lots/" + "a" * 64 + ".jpg", "https://www.artprice.com/lot.jpg",
                    "https://image.invaluable.com.evil.test/image.jpg", "https://localhost/image.jpg"):
            with self.subTest(url=url):
                self.lot.image_url = url
                self.lot.save()
                self.assertNotIn("clipboard_image_url", _lot_json(self.lot, CALENDAR_ZONE))
                self.assertEqual(self.client.get(self.path, {"v": _photo_version(url)}).status_code, 404)
        self.get.assert_not_called()

    def test_rejects_redirects_timeouts_invalid_images_and_excess_bytes(self):
        self.remote.status_code = 302
        self.assertEqual(self.client.get(self.url).status_code, 502)
        self.remote.iter_content.assert_not_called()
        self.remote.status_code = 200
        for content in (b"<svg/>", base64.b64decode(encoded_image(size=(1, 1)))):
            self.remote.iter_content.return_value = [content]
            self.assertEqual(self.client.get(self.url).status_code, 502)
        with patch("secondstateapp.calendar_images.MAX_PHOTO_BYTES", 10):
            self.remote.iter_content.return_value = [b"123456", b"78901"]
            self.assertEqual(self.client.get(self.url).status_code, 502)
        self.get.side_effect = requests.Timeout("private upstream details")
        self.assertNotContains(self.client.get(self.url), "private upstream details", status_code=502)

    def test_clars_cards_and_copies_use_verified_replacements_without_changing_observations(self):
        base = "https://image.invaluable.com/housePhotos/clars/70/824070/H0054-"
        self.remote.iter_content.return_value = [base64.b64decode(encoded_image())]
        for number, oid, ref, old, new in (
            ("7241", "208081510", "379ca4d0bb", "L8eBmeLokrAqrL.jpg", "LAgI9qCtEbVbuO.jpg"),
            ("7242", "208081654", "5de5e91712", "LL5AuvzoqVYr1o.jpg", "L6piJMZ8RQEtlt.jpg"),
        ):
            lot = watch_lot(source_lot_id=oid, auction_house="Clars Auctions", lot_number=number,
                            sale_url="", lot_url=f"https://www.invaluable.com/auction-lot/print-{number}-c-{ref}",
                            image_url=base + old)
            lot.refresh_from_db()
            row = _lot_json(lot, CALENDAR_ZONE)
            self.assertEqual(row["images"], [base + new])
            self.assertEqual(self.client.get(row["clipboard_image_url"]).status_code, 200)
            self.assertEqual(self.get.call_args.args[0], base + new)
            lot.refresh_from_db()
            self.assertEqual(lot.image_url, base + old)
            lot.sale_url = "https://www.invaluable.com/catalog/C2QRGQTXV3"
            self.assertEqual(_lot_json(lot, CALENDAR_ZONE)["images"], [base + old])
            lot.sale_url = ""
            lot.image_url = base + "Lnewer.jpg"
            self.assertEqual(_lot_json(lot, CALENDAR_ZONE)["images"], [lot.image_url])
        self.session.post.assert_not_called()

    def _retired_photo(self):
        self.lot.source_lot_id = "12345"
        self.lot.lot_url = "https://www.invaluable.com/auction-lot/print-4043-c-aabbccddee"
        self.lot.sale_url = "https://www.invaluable.com/catalog/12345ABCDE"
        self.lot.image_url = "https://image.invaluable.com/housePhotos/example/70/824070/H0071-Lold.jpg"
        self.lot.save()
        self.remote.status_code = 403
        self.catalog = self.session.post.return_value.__enter__.return_value
        self.catalog.status_code = 200
        self.hit = dict(objectID="12345", lotNumber="4043", lotRef="AABBCCDDEE", catalogRef="12345ABCDE",
                        houseName=self.lot.auction_house, photoPath="example/70/824070/H0071-Lnew.JPG")
        return _lot_json(self.lot, CALENDAR_ZONE)["clipboard_image_url"]

    def test_retired_photo_retries_once_with_the_current_photo_of_the_same_listing(self):
        url = self._retired_photo()
        self.get.assert_not_called()
        self.session.post.assert_not_called()
        self.catalog.iter_content.return_value = [json.dumps({"results": [{"nbHits": 1, "hits": [self.hit]}]}).encode()]
        replacement = Mock(status_code=200)
        replacement.iter_content.return_value = [base64.b64decode(encoded_image())]
        self.get.return_value.__enter__.side_effect = [self.remote, replacement]
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual([call.args[0] for call in self.get.call_args_list], [
            self.lot.image_url, "https://image.invaluable.com/housePhotos/example/70/824070/H0071-Lnew.JPG",
        ])
        self.session.post.assert_called_once_with("https://www.invaluable.com/catResults", json=ANY,
                                                  timeout=(2, 3), allow_redirects=False, stream=True, headers=ANY)
        params = self.session.post.call_args.kwargs["json"]["requests"][0]["params"]
        self.assertEqual(params["filters"], "channelIDs:1 AND objectID:12345")
        self.assertFalse(self.session.trust_env)

    def test_unverified_catalog_responses_never_trigger_a_second_download(self):
        url = self._retired_photo()
        for change in (
            dict(objectID="54321"), dict(lotNumber="4044"), dict(lotRef="1122334455"), dict(houseName="Other"),
            dict(catalogRef="ABCDE12345"), dict(photoPath="example/70/824070/H0071-Lold.jpg"),
            dict(photoPath="example/70/824071/H0071-Lnew.jpg"), dict(photoPath="example/70/824070/H0072-Lnew.jpg"),
            dict(photoPath="https://other.example/file.jpg"), dict(photoPath="example/70/824070/H0071-../file.jpg"),
        ):
            with self.subTest(change=change):
                hit = self.hit | change
                self.catalog.iter_content.return_value = [json.dumps({"results": [{"nbHits": 1, "hits": [hit]}]}).encode()]
                self.get.reset_mock()
                self.assertEqual(self.client.get(url).status_code, 502)
                self.get.assert_called_once()
        for body in (b"{}", b"<html>", b"x" * 65537, b'{"results":[{"nbHits":0,"hits":[]}]}'):
            self.catalog.iter_content.return_value = [body]
            self.assertEqual(self.client.get(url).status_code, 502)
        self.catalog.status_code = 302
        self.catalog.iter_content.reset_mock()
        self.assertEqual(self.client.get(url).status_code, 502)
        self.catalog.iter_content.assert_not_called()

    def test_no_lookup_for_foreign_hosts_redirects_or_untrusted_listing_ids(self):
        self.remote.status_code = 404
        self.assertEqual(self.client.get(self.url).status_code, 502)
        url = self._retired_photo()
        self.remote.status_code = 302
        self.assertEqual(self.client.get(url).status_code, 502)
        self.remote.status_code = 410
        self.lot.source_lot_id = "12345 OR objectID:54321"
        self.lot.save()
        self.assertEqual(self.client.get(url).status_code, 502)
        self.session.post.assert_not_called()

    def test_retired_replacement_does_not_start_another_lookup(self):
        url = self._retired_photo()
        self.catalog.iter_content.return_value = [json.dumps({"results": [{"nbHits": 1, "hits": [self.hit]}]}).encode()]
        self.assertEqual(self.client.get(url).status_code, 502)
        self.assertEqual(self.get.call_count, 2)
        self.session.post.assert_called_once()

    def test_random_lots_supports_the_verified_kiefer_manifest_fallback(self):
        watch_lot(source="Drouot", source_lot_id="35868096", auction_house="Kiefer", lot_number="2917",
                  image_url="", artist="Off-list artist", artist_watchlist_name="")
        row, = self.client.get(reverse("auction_calendar_random_lots")).json()["lots"]
        self.remote.iter_content.return_value = [base64.b64decode(encoded_image(size=(1800, 900)))]
        response = self.client.get(row["clipboard_image_url"])
        self.assertEqual(self.get.call_args.args[0], "https://www.kiefer.de/Abbildungen/146/146-2917-01.jpg")
        with Image.open(BytesIO(response.content)) as image:
            self.assertEqual(image.size, (1600, 800))


@override_settings(CALENDAR_TIME_ZONE="America/New_York")
@patch.dict(os.environ, {"CATALOG_API_KEY": "saved-image-test-key"}, clear=False)
class CalendarSavedImageSyncTests(TestCase):
    endpoint = "/calendar/sync/"

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.media_settings = override_settings(MEDIA_ROOT=self.temporary.name)
        self.media_settings.enable()
        self.addCleanup(self.media_settings.disable)
        self.record = {
            "source": "Heritage", "source_lot_id": "8280-65050", "lot_number": "65050",
            "artist": "Agnes Martin", "artist_watchlist_name": "Agnes Martin",
            "title": "Paintings and Drawings", "auction_house": "Heritage Auctions",
            "end_at": "2026-10-22", "current_bid": 2000, "currency": "USD",
            "lot_url": "https://fineart.ha.com/itm/prints-and-multiples/a/8280-65050.s",
            "image_url": "https://dyn1.heritagestatic.com/ha?p=sample",
            "saved_image_base64": encoded_image(),
        }

    def sync(self, records=None, *, artist_links=None):
        payload = {"lots": records if records is not None else [self.record]}
        if artist_links is not None:
            payload["artist_links"] = artist_links
        return self.client.post(
            self.endpoint, json.dumps(payload), content_type="application/json",
            HTTP_X_API_KEY="saved-image-test-key",
        )

    def image_files(self):
        return list(Path(self.temporary.name).rglob("*.*"))

    def photo_record(self, number):
        source_id = str(36500000 + number)
        fields = dict(source="Drouot", source_lot_id=source_id, lot_number=str(number),
                      sale_url="https://drouot.com/en/v/190104",
                      lot_url=f"https://drouot.com/en/l/{source_id}-print",
                      image_url=f"https://cdn.drouot.com/d/lot/ftall/1689/190104/{number:032x}")
        lot = watch_lot(**fields, current_bid=125, random_lot=True,
                        artprice_url="https://www.artprice.com/artist/123/example/lots/pasts")
        return dict(fields, id=lot.pk, saved_image_base64=encoded_image(image_format="PNG"))

    def save_photos(self, lots, **extra):
        return self.client.post(self.endpoint, {"mode": "save_photos", "lots": lots, **extra},
                                content_type="application/json", HTTP_X_API_KEY="saved-image-test-key")

    def test_bukowskis_photo_survives_bid_refresh_and_can_be_saved_locally(self):
        listing = dict(**BUKOWSKIS_LISTING, sale_url="https://www.bukowskis.com/en/lots")
        lot = dict(**listing, auction_house="Bukowskis", title="Daphnis et Chloe", end_at="2027-01-03T17:20:00Z")
        for incoming in (BUKOWSKIS_IMAGE, "", BUKOWSKIS_IMAGE.replace("1739130", "1765196")):
            with self.subTest(incoming=incoming):
                self.assertEqual(self.sync([{**lot, "image_url": incoming}]).status_code, 200)
                saved = AuctionWatchLot.objects.get()
                self.assertEqual(_calendar_lot_image(saved), BUKOWSKIS_IMAGE)
        self.assertEqual(self.save_photos([{
            **listing, "id": saved.id, "image_url": BUKOWSKIS_IMAGE, "saved_image_base64": encoded_image(),
        }]).status_code, 200)
        self.assertEqual(self.sync([{**lot, "image_url": BUKOWSKIS_IMAGE}]).status_code, 200)
        saved.refresh_from_db()
        self.assertRegex(_calendar_lot_image(saved), r"^/media/calendar-lots/[0-9a-f]{64}\.jpg$")

    def test_save_photos_changes_only_the_photo_and_rejects_replacement(self):
        record = self.photo_record(24)
        before = AuctionWatchLot.objects.values().get()
        response = self.save_photos([record])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ok": True, "images_saved": 1})
        after = AuctionWatchLot.objects.values().get()
        self.assertEqual(after, dict(before, image_url=after["image_url"]))
        self.assertRegex(after["image_url"], r"^/media/calendar-lots/[0-9a-f]{64}\.jpg$")
        saved, = self.image_files()
        self.assertEqual(saved.name, Path(after["image_url"]).name)
        self.assertEqual(saved.read_bytes(), prepare_saved_calendar_image(record["saved_image_base64"]))
        replacement = dict(record, saved_image_base64=encoded_image(color="blue"))
        self.assertEqual(self.save_photos([replacement]).status_code, 409)
        self.assertEqual(AuctionWatchLot.objects.values().get(), after)
        self.assertEqual(self.image_files(), [saved])

    def test_save_photos_fills_an_empty_photo_without_replaying_the_lot(self):
        record = self.photo_record(24)
        AuctionWatchLot.objects.filter(pk=record["id"]).update(image_url="")
        before = AuctionWatchLot.objects.values().get()
        record["image_url"] = ""
        self.assertEqual(self.save_photos([record]).json(), {"ok": True, "images_saved": 1})
        after = AuctionWatchLot.objects.values().get()
        self.assertRegex(after["image_url"], r"^/media/calendar-lots/[0-9a-f]{64}\.jpg$")
        self.assertEqual(after, dict(before, image_url=after["image_url"]))
        self.assertEqual(self.save_photos([record]).status_code, 409)
        self.assertEqual(AuctionWatchLot.objects.values().get(), after)

    def test_empty_photo_must_be_explicit_and_cannot_replace_a_concurrent_photo(self):
        first, second = self.photo_record(24), self.photo_record(25)
        AuctionWatchLot.objects.filter(pk=first["id"]).update(image_url="")
        first["image_url"] = ""
        before = list(AuctionWatchLot.objects.values())
        for bad in (None, False, " ", "/media/calendar-lots/" + "a" * 64 + ".jpg"):
            self.assertEqual(self.save_photos([dict(first, image_url=bad)]).status_code, 400)
        for key in ("image_url", "lot_url", "sale_url", "source_lot_id"):
            self.assertEqual(self.save_photos([{k: v for k, v in first.items() if k != key}]).status_code, 400)
        self.assertEqual(self.save_photos([first, dict(second, image_url="")]).status_code, 409)
        self.assertEqual(list(AuctionWatchLot.objects.values()), before)
        self.assertEqual(self.image_files(), [])

    def test_save_photos_rejects_unauthorized_or_malformed_batches_before_writing(self):
        first, second = self.photo_record(24), self.photo_record(25)
        before = list(AuctionWatchLot.objects.values())
        response = self.client.post(self.endpoint, {"mode": "save_photos", "lots": [first]},
                                    content_type="application/json")
        self.assertEqual(response.status_code, 401)
        for lots, extra in (([first, first], {}), ([first], {"artist_links": []}),
                            ([first, dict(second, current_bid=0)], {}),
                            ([first, dict(second, saved_image_base64="bm90IGFuIGltYWdl")], {})):
            self.assertEqual(self.save_photos(lots, **extra).status_code, 400)
            self.assertEqual(list(AuctionWatchLot.objects.values()), before)
            self.assertEqual(self.image_files(), [])

    def test_save_photos_stale_second_lot_prevents_both_writes(self):
        first, second = self.photo_record(24), self.photo_record(25)
        lot = AuctionWatchLot.objects.filter(pk=second["id"])
        original = lot.values().get()
        for change in ({"active": False}, {"superseded_by_id": first["id"]}, {"lot_number": "25A"},
                       {"lot_url": second["lot_url"] + "-new"}, {"sale_url": "https://drouot.com/en/v/190105"},
                       {"image_url": second["image_url"][:-1] + "a"}, {"source_lot_id": "36500026"}, None):
            with self.subTest(change=change):
                if change:
                    lot.update(**change)
                else:
                    lot.delete()
                before = list(AuctionWatchLot.objects.values())
                self.assertEqual(self.save_photos([first, second]).status_code, 409)
                self.assertEqual(list(AuctionWatchLot.objects.values()), before)
                self.assertEqual(self.image_files(), [])
                if change:
                    lot.update(**{key: original[key] for key in change})

    def test_sync_saves_valid_image_and_reuses_the_same_file_on_repeated_upload(self):
        first = self.sync()
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["images_received"], 1)
        lot = AuctionWatchLot.objects.get()
        self.assertRegex(lot.image_url, r"^/media/calendar-lots/[0-9a-f]{64}\.jpg$")
        self.assertEqual(len(self.image_files()), 1)
        with Image.open(self.image_files()[0]) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.size, (40, 60))
        second = self.sync()
        lot.refresh_from_db()
        self.assertEqual(second.json()["created"], 0)
        self.assertEqual(second.json()["updated"], 1)
        self.assertEqual(second.json()["images_received"], 1)
        self.assertEqual(len(self.image_files()), 1)
        self.assertEqual(AuctionWatchLot.objects.count(), 1)

    def test_later_url_only_sync_preserves_saved_image_artprice_and_tray(self):
        self.sync()
        lot = AuctionWatchLot.objects.get()
        image_url = lot.image_url
        lot.artprice_url = "https://www.artprice.com/artist/27973/agnes-martin/lots/pasts"
        lot.save(update_fields=("artprice_url",))
        batch = AuctionEmailBatch.objects.create()
        tray_item = AuctionEmailBatchItem.objects.create(batch=batch, lot=lot)
        record = dict(self.record, current_bid=2400, status="changed")
        record.pop("saved_image_base64")
        for replacement in ("", "https://dyn1.heritagestatic.com/ha?p=new"):
            with self.subTest(replacement=replacement):
                record["image_url"] = replacement
                response = self.sync([record])
                self.assertEqual(response.json()["images_received"], 0)
                lot.refresh_from_db()
                self.assertEqual(lot.image_url, image_url)
                self.assertEqual(lot.current_bid, 2400)
                self.assertEqual(lot.source_status, "changed")
                self.assertTrue(lot.artprice_url.endswith("/lots/pasts"))
                self.assertEqual(lot.lot_number, "65050")
                self.assertTrue(lot.is_all_day)
                self.assertTrue(AuctionEmailBatchItem.objects.filter(pk=tray_item.pk, lot=lot).exists())

    def test_new_saved_image_can_replace_an_existing_saved_image(self):
        self.sync()
        old_url = AuctionWatchLot.objects.get().image_url
        response = self.sync([dict(self.record, saved_image_base64=encoded_image(color="red"))])
        self.assertEqual(response.json()["images_received"], 1)
        self.assertNotEqual(AuctionWatchLot.objects.get().image_url, old_url)

    def test_invalid_later_record_prevents_any_file_artist_or_lot_writes(self):
        invalid_records = (
            dict(self.record, source_lot_id="bad-image", saved_image_base64="broken"),
            dict(self.record, source_lot_id="bad-date", end_at="not a date"),
        )
        for record in invalid_records:
            with self.subTest(source_lot_id=record["source_lot_id"]):
                response = self.sync([self.record, record], artist_links=[{
                    "name": "Agnes Martin", "artprice_url": "https://www.artprice.com/artist/1/agnes-martin",
                }])
                self.assertEqual(response.status_code, 400)
                self.assertFalse(AuctionWatchLot.objects.exists())
                self.assertFalse(AuctionWatchArtist.objects.exists())
                self.assertEqual(self.image_files(), [])

    def test_authentication_happens_before_image_processing(self):
        with patch("secondstateapp.calendar_views.prepare_saved_calendar_image") as prepare:
            response = self.client.post(
                self.endpoint, json.dumps({"lots": [self.record]}), content_type="application/json",
            )
        self.assertEqual(response.status_code, 401)
        prepare.assert_not_called()
        self.assertEqual(self.image_files(), [])

    def test_storage_failure_leaves_database_unchanged(self):
        with patch("secondstateapp.calendar_views.store_saved_calendar_image", side_effect=OSError("private path")):
            response = self.sync()
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private path", response.content.decode())
        self.assertFalse(AuctionWatchLot.objects.exists())
        self.assertFalse(AuctionWatchArtist.objects.exists())

    def test_default_django_body_limit_returns_a_controlled_error(self):
        with override_settings(DATA_UPLOAD_MAX_MEMORY_SIZE=100):
            response = self.sync()
        self.assertEqual(response.status_code, 413)
        self.assertFalse(AuctionWatchLot.objects.exists())
