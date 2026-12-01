from datetime import datetime, timezone
from types import SimpleNamespace
from unittest import TestCase

from .calendar_december_sessions import published_december_session


class PublishedDecemberSessionTests(TestCase):
    def lot(self, house="Finarte", number="293A", day=3, ref="HZCSAAUOOY",
            photo="/housePhotos/Finarte/55/823055/H0484", **changes):
        fields = dict(source="Invaluable", auction_house=house, lot_number=number, source_lot_id="207921111",
                      event_at=datetime(2026, 12, day, 9, tzinfo=timezone.utc), is_all_day=False,
                      sale_title="", sale_url="https://www.invaluable.com/catalog/" + ref,
                      lot_url=f"https://www.invaluable.com/auction-lot/print-{number}-c-1234567890",
                      image_url=f"https://image.invaluable.com{photo}-Labcdef.jpg")
        return SimpleNamespace(**{**fields, **changes})

    def test_catalog_and_lot_number_select_published_session(self):
        cases = (
            ("Finarte", 3, "HZCSAAUOOY", "/housePhotos/Finarte/55/823055/H0484",
             (("189", "09:00"), ("190", "14:00"), ("293A", "14:00"))),
            ("Germann Auction House Ltd", 2, "7ZTKL83YPA", "/housePhotos/Germann/88/821488/H0515",
             (("791", "17:00"), ("801", "18:00"), ("901", "18:30"))),
            ("Capitolium Art", 9, "EIFXKDVSJ1", "/housePhotos/Capitolium/64/823264/H4007",
             (("74", "14:00"), ("75", "16:00"))),
            ("Rago Arts and Auction Center", 9, "0GM1IKAJKF", "/housePhotos/rago/68/823368/H0020",
             (("144", "16:00"), ("150", "17:00"), ("200", "17:30"))),
            ("Lehner Kunstauktionen", 10, "5E95TG7CD7", "/housePhotos/Lehner/93/823193/H20301",
             (("27", "15:00"), ("100", "17:00"), ("200", "17:00"))),
        )
        for house, day, ref, photo, examples in cases:
            for number, start in examples:
                with self.subTest(house=house, number=number):
                    lot = self.lot(house, number, day, ref, photo)
                    result = published_december_session(lot)
                    self.assertEqual(result["starts_at"].strftime("%H:%M"), start)
                    self.assertEqual(result["catalog_url"], lot.sale_url)
                    lot.sale_url = ""
                    self.assertEqual(published_december_session(lot), result)
                    self.assertEqual(lot.event_at.hour, 9)

    def test_finarte_cross_provider_identity_and_separate_sessions(self):
        older = self.lot(sale_url="")
        copy = self.lot(source="Drouot", auction_house="Finarte Auction House", number="293-A",
                        source_lot_id="36105911", lot_url="https://drouot.com/en/l/36105911",
                        sale_url="https://drouot.com/fr/v/188582")
        first = self.lot(number="1", sale_title="Prints & Multiples")
        self.assertEqual(published_december_session(older), published_december_session(copy))
        self.assertNotEqual(published_december_session(first)["identity"], published_december_session(copy)["identity"])
        copy.lot_url = "https://drouot.com/en/l/36105912"
        self.assertIsNone(published_december_session(copy))

    def test_mismatched_evidence_qualified_catalogs_and_unlisted_lots(self):
        for changes in (
            {"sale_url": "https://www.invaluable.com/catalog/HZCSAAUOOY?session=other"},
            {"sale_url": "https://www.invaluable.com/catalog/0123456789"},
            {"source": "Other"}, {"day": 4}, {"is_all_day": True},
            {"photo": "/housePhotos/Finarte/55/823056/H0484"}, {"auction_house": "Finarte Affiliate"},
            {"lot_url": "https://www.invaluable.com/auction-lot/print-19-c-1234567890"},
            {"number": "421"}, {"sale_title": "A different sale"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(published_december_session(self.lot(**changes)))
