from datetime import datetime, timedelta
from types import SimpleNamespace

from django.test import SimpleTestCase

from .calendar_arrival import published_lot_arrival, sale_arrival_estimate


def listing(source, sale, url, item, number, stamp, *, house=None):
    return SimpleNamespace(source=source, auction_house=house or source, sale_url=sale, lot_url=url,
                           source_lot_id=item, lot_number=number, is_all_day=False,
                           event_at=datetime.fromisoformat(stamp))


class DirectClockTests(SimpleTestCase):
    def test_gardner_uses_the_scheduled_close_without_offsets(self):
        for sale, item, number, stamp in (
            ("227-holiday-art-auction", "29225", "3670", "2027-01-11T17:00Z"),
            ("237-spring-2027-fine-art-auction", "30245", "4325", "2027-05-24T16:00Z"),
            ("237-spring-2027-fine-art-auction", "30257", "4337", "2027-05-24T16:00Z"),
        ):
            base = "https://www.gardnergalleries.com/auctions"
            lot = listing("Gardner Galleries", f"{base}/{sale}", f"{base}/{sale[:3]}/lot/{item}-work",
                          item, number, stamp)
            clock = published_lot_arrival(lot)
            self.assertEqual((clock["kind"], clock["at"]), ("scheduled_close", lot.event_at.isoformat()))
            self.assertIsNone(sale_arrival_estimate(lot))
            lot.event_at += timedelta(hours=1)
            self.assertIsNone(published_lot_arrival(lot))

    def test_f914_uses_each_item_close_in_its_own_sale(self):
        for number, stamp in (("1757819", "18:22"), ("1750323", "19:58")):
            lot = listing("Bukowskis", "https://www.bukowskis.com/en/auctions/online/F914/lots",
                          f"https://www.bukowskis.com/en/auctions/F914/lots/{number}-print",
                          number, number, f"2027-01-06T{stamp}Z", house="Bukowskis · themed online auctions")
            clock = published_lot_arrival(lot)
            self.assertEqual((clock["kind"], clock["at"]), ("published_closing", lot.event_at.isoformat()))
            lot.lot_url = lot.lot_url.replace("F914", "F947")
            self.assertIsNone(published_lot_arrival(lot))

    def test_f947_extended_clocks_only_replace_the_original_listing_times(self):
        for slug, before, after in (
            ("1761365-roland-svensson-two-colour-lithographs", 16, 19),
            ("1761312-roland-svensson-baten-fran-staden-vastan", 40, 43),
            ("1761335-roland-svensson-aktersalongen", 46, 55),
            ("1761350-roland-svensson-four-colour-lithographs-dagar-i-skargarden", 48, 54),
        ):
            lot = listing("Bukowskis", "https://www.bukowskis.com/en/auctions/online/F947/lots",
                          f"https://www.bukowskis.com/en/auctions/F947/lots/{slug}",
                          slug[:7], slug[:7], f"2026-12-29T20:{before}Z", house="Bukowskis · themed online auctions")
            clock = published_lot_arrival(lot)
            self.assertTrue(clock["final_close"])
            self.assertEqual(clock["at"], f"2026-12-29T20:{after}:00+00:00")
            lot.event_at += timedelta(minutes=1)
            self.assertNotIn("final_close", published_lot_arrival(lot))
            lot.event_at -= timedelta(minutes=1)
            lot.sale_url = "https://www.bukowskis.com/en/lots"
            lot.auction_house = "Bukowskis"
            self.assertNotIn("final_close", published_lot_arrival(lot) or {})

    def test_missing_january_listings_do_not_show_unconfirmed_clocks(self):
        sale = "https://www.bukowskis.com/en/lots"
        for slug, hour in (("1756202-pablo-picasso-after-la-danse-du-berger", 16),
                           ("1765196-marc-chagall-daphnis-et-chloe", 17)):
            lot = listing("Bukowskis", sale, f"{sale}/{slug}", slug[:7], slug[:7], f"2027-01-03T{hour}:56Z")
            self.assertEqual(published_lot_arrival(lot), {"kind": "unavailable"})
            lot.event_at += timedelta(minutes=1)
            self.assertEqual(published_lot_arrival(lot)["kind"], "published_closing")

    def test_artbid_books_and_extended_december_item_clocks(self):
        for item, number, original, final in (("270941", "21", "23:10:00", "23:13:00"),
                                               ("271178", "58", "23:28:30", "23:31:30")):
            lot = listing("ArtBid", "https://artbid.pt/en/auction/5178/modern-contemporary-art",
                          f"https://artbid.pt/en/lot/{item}-work", item, number, f"2026-12-29T{original}Z")
            clock = published_lot_arrival(lot)
            self.assertTrue(clock["final_close"])
            self.assertEqual(clock["at"], f"2026-12-29T{final}+00:00")
            lot.event_at += timedelta(seconds=1)
            self.assertNotIn("final_close", published_lot_arrival(lot))
        lot = listing("ArtBid", "https://artbid.pt/en/auction/5186/books",
                      "https://artbid.pt/en/lot/271811-jose-de-guimaraes", "271811", "6", "2027-01-05T22:02:30Z")
        self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())
        lot.event_at += timedelta(seconds=1)
        self.assertIsNone(published_lot_arrival(lot))
