from copy import deepcopy
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase

from .sale_geography import _index_sale_countries, sale_geography


class SaleGeographyTests(SimpleTestCase):
    def lot(self, **fields):
        return SimpleNamespace(
            **{"auction_house": "Unlisted house", "location": "", "currency": "USD",
               "source": "Drouot", "title": "American landscape", **fields}
        )

    def assert_country(self, expected, **fields):
        result = sale_geography(self.lot(**fields))
        self.assertEqual(result["country_code"], expected)
        self.assertEqual(result["region"], "us" if expected == "US" else "outside_us" if expected else "unknown")

    def test_january_sale_locations_require_the_exact_catalog_and_utc_date(self):
        sweep = "https://marketplace.cleansweepauctions.com/listview.cgi?listing_type=auction&sort_by=end"
        for house, source, day, url in (
            ("Clean Sweep Auctions", "Clean Sweep Auctions", 7, sweep),
            ("Clean Sweep Auctions", "Clean Sweep Auctions", 8, sweep),
            ("Four Seasons Auction Gallery", "Invaluable", 10, "https://www.invaluable.com/catalog/QWXGLQAM6A"),
            ("Helios Auctions", "Invaluable", 17, "https://www.invaluable.com/catalog/AZNLESYMV7"),
        ):
            fields = dict(auction_house=house, source=source, sale_url=url,
                          event_at=datetime(2027, 1, day, 5, 45, tzinfo=timezone.utc))
            self.assert_country("US", **fields)
            self.assert_country("", **(fields | {"sale_url": url + "0"}))
            self.assert_country("", **(fields | {"event_at": fields["event_at"].replace(day=9)}))

    def test_explicit_country_locations_include_provider_address_formats(self):
        self.assert_country("US", location="Kingston, NY")
        self.assert_country("", location="Kingston")
        cases = {
            "Detroit, MI, US": "US", "New York, NY, USA": "US",
            "United States of America": "US", "U.S.A.": "US",
            "London, LDN, UK": "GB", "Paris, France": "FR",
            "Sydney, NSW, AU": "AU", "Hong Kong, HK": "HK",
            "online, IT": "IT", "Berlin, DE": "DE",
            "Toronto, ON, CA": "CA", "New York": "US",
            "Stockholm": "SE", "Cologne": "DE", "Nantucket, MA": "US", "New York, NY": "US",
            "515 Dover Road, Suite 100, Rockville, Maryland": "US",
            "7232 N. Western Ave., Chicago, IL": "US", "Chicago, IL": "US",
            "2 Mill Street, Suite 301, Cornwall, NY": "US",
            "Alameda, CA": "US", "Herzeliya Pituah, IL": "IL",
        }
        for location, country in cases.items():
            with self.subTest(location=location):
                self.assert_country(country, location=location)

    def test_sale_location_overrides_the_houses_usual_country(self):
        self.assert_country("GB", auction_house="DuMouchelles", location="London, UK")
        self.assert_country("US", auction_house="Aalders Auctions", location="New York, NY, US")
        self.assert_country("", auction_house="DuMouchelles", location="Unconfirmed venue")

    def test_millon_paris_venue_requires_the_complete_address(self):
        fields = {"auction_house": "Millon & Associes", "source": "Invaluable", "currency": ""}
        self.assert_country("FR", **fields, location="Salle Millon Drouot, 3 rue Rossini, Paris")
        for location in ("Paris", "Salle Millon Drouot, Paris", "3 rue Rossini, Paris",
                         "Salle Millon Drouot, 33 rue Rossini, Paris", "Salle Millon Drouot, 3 rue Rossini, Lyon"):
            with self.subTest(location=location):
                self.assert_country("", **fields, location=location)

    def test_address_state_abbreviations_are_not_mistaken_for_countries(self):
        for location in ("CA", "IL", "Alameda", "Herzeliya Pituah", "MA", "Nantucket", "Los Angeles, CA", "Wilmington, DE",
                         "Chicago", "West Chicago, IL", "Indianapolis, IN",
                         "123 Main Street, Los Angeles, CA"):
            with self.subTest(location=location):
                self.assert_country("", location=location)

    def test_ambiguous_or_unrecognized_location_is_not_foreign_by_default(self):
        for location in ("", "Online", "London", "Paris", "US Embassy London", "London, UK; New York, USA",
                         "New York, US; London, GB", "United States; London, GB",
                         "New York, US; Toronto, CA", "Toronto, CA; New York, US",
                         "New York, United States; Berlin, DE", "Berlin, DE; New York, US"):
            with self.subTest(location=location):
                self.assert_country("", location=location)

    def test_multinational_house_requires_sale_location(self):
        for house in ("Sotheby's", "Christie's", "Bonhams", "Phillips", "Heritage Auctions", "Artvisory"):
            with self.subTest(house=house):
                self.assert_country("", auction_house=house)
                self.assert_country("US", auction_house=house, location="New York")
                self.assert_country("GB", auction_house=house, location="London, UK")

    def test_heritage_urban_art_showcase_is_limited_to_the_dallas_sale(self):
        sale = {
            "source": "Heritage", "auction_house": "Heritage Auctions",
            "event_at": datetime(2027, 1, 12, 17, tzinfo=timezone.utc),
            "sale_url": "https://fineart.ha.com/c/search.zx?saleNo=16247",
        }
        self.assert_country("US", **sale)
        for change in (
            {"sale_url": "https://fineart.ha.com/c/search.zx?saleNo=16248"},
            {"sale_url": ""}, {"event_at": "2027-01-13"}, {"source": "Invaluable"},
        ):
            self.assert_country("", **{**sale, **change})
        self.assert_country("GB", **sale, location="London, UK")

    def test_verified_house_aliases_match_complete_names_only(self):
        for house in ("Templum Fine Art Auctions", "Templum Fine art Auction"):
            self.assert_country("ES", auction_house=house)
        self.assert_country("FR", auction_house="  CRAIT + MÜLLER  ")
        self.assert_country("FR", auction_house="Crait & Muller")
        self.assert_country("DE", auction_house="Nosbusch & Stucke GmbH")
        self.assert_country("US", auction_house="Rago Arts and Auction Center")
        for house in ("New Copake Auction Inc.", "DuMouchelles affiliate",
                      "Wright & Sons", "Doyle London", "Crait"):
            with self.subTest(house=house):
                self.assert_country("", auction_house=house)

    def test_online_only_location_can_use_verified_house(self):
        self.assert_country("US", auction_house="Dennis Auction Service", location="Online only")
        self.assert_country("GB", auction_house="Britannica Auctions", location="online")

    def test_same_day_sale_index_preserves_catalog_checks_and_registry_order(self):
        shared = {"auction_house": "Unlisted Hôuse", "source": "Drouot", "date": "2026-12-12"}
        url = "https://example.org/catalog"
        index = _index_sale_countries([
            {**shared, "country_code": "FR", "sale_urls": [url + "?session=1", url]},
            {**shared, "country_code": "GB", "sale_urls": [url + "?session=2", url]},
        ])
        with patch("secondstateapp.sale_geography._SALE_COUNTRIES", index):
            self.assert_country("FR", event_at=shared["date"], sale_url=url + "/")
            self.assert_country("GB", event_at=shared["date"], sale_url=url + "?session=2")
            self.assert_country("", event_at=shared["date"], sale_url=url + "?session=3")
            self.assert_country("", event_at="2026-12-13", sale_url=url)
            self.assert_country("", event_at=shared["date"], source="Invaluable", sale_url=url)

    def test_wilsons_fine_art_uses_verified_local_house_without_overriding_source(self):
        for source_lot_id, number in (("207602069", "1022"), ("207602701", "1032")):
            with self.subTest(source_lot_id=source_lot_id):
                lot = self.lot(
                    auction_house="Wilson's Fine Art", source="Invaluable",
                    source_lot_id=source_lot_id, lot_number=number, sale_url="",
                    event_at=datetime(2026, 12, 6, 17, tzinfo=timezone.utc),
                )
                before = deepcopy(vars(lot))
                self.assertEqual(sale_geography(lot), {"region": "us", "country_code": "US"})
                self.assertEqual(vars(lot), before)
        self.assert_country("", auction_house="Wilson's Fine Art affiliate")
        self.assert_country("", auction_house="Wilson's Fine Art", location="Unconfirmed venue")
        self.assert_country("GB", auction_house="Wilson's Fine Art", location="London, UK")

    def test_provider_title_and_links_do_not_establish_country(self):
        lot = self.lot(currency="USD", source="Invaluable", title="New York / American artist",
                       lot_url="https://www.example.us/item", sale_url="https://drouot.com/en/v/123")
        self.assertEqual(sale_geography(lot), {"region": "unknown", "country_code": ""})
        lot.currency = "EUR"
        lot.source = "Drouot"
        self.assertEqual(sale_geography(lot), {"region": "outside_us", "country_code": ""})

    def test_native_non_usd_currency_classifies_the_sale_without_inventing_a_country(self):
        for currency in ("EUR", "GBP", "CAD", "AUD", "CHF", "JPY", "HKD", "SEK", " eur "):
            with self.subTest(currency=currency):
                lot = self.lot(currency=currency, location="Unconfirmed venue")
                self.assertEqual(sale_geography(lot), {"region": "outside_us", "country_code": ""})

    def test_non_usd_category_rule_preserves_verified_country_metadata(self):
        self.assertEqual(sale_geography(self.lot(currency="EUR", location="Paris, France")),
                         {"region": "outside_us", "country_code": "FR"})
        self.assertEqual(sale_geography(self.lot(currency="CAD", location="New York, US")),
                         {"region": "outside_us", "country_code": "US"})
        self.assertEqual(sale_geography(self.lot(currency="USD", location="London, UK")),
                         {"region": "outside_us", "country_code": "GB"})

    def test_missing_currency_and_display_or_research_currency_do_not_classify_sale(self):
        for currency in ("", None, "unknown", "XXX", "€", "USD"):
            with self.subTest(currency=currency):
                lot = self.lot(currency=currency, sold_currency="EUR", usd_currency="USD",
                               original_currency="GBP", usd_prices={"source_currency": "EUR"})
                self.assertEqual(sale_geography(lot), {"region": "unknown", "country_code": ""})

    def test_presentation_helper_does_not_modify_source_or_saved_fields(self):
        lot = self.lot(auction_house="DuMouchelles", source_lot_id="source-1", won_by_us=True,
                       superseded_by_id=25, artprice_url="https://www.artprice.com/artist/1")
        before = deepcopy(vars(lot))
        self.assert_country("US", auction_house=lot.auction_house)
        sale_geography(lot)
        self.assertEqual(vars(lot), before)

    def test_current_november13_house_labels_have_verified_countries(self):
        countries = {
            "Copake Auction Inc.": "US", "Cross Gate Gallery": "US",
            "Dennis Auction Service": "US", "DuMouchelles": "US",
            "Thomaston Place Auction Galleries": "US", "Aalders Auctions": "AU",
            "Britannica Auctions": "GB", "Crait + Müller": "FR", "Ferri & Associés": "FR",
            "Gregory's Casa d'Aste": "IT", "Mytika": "FR",
            "Nosbüsch & Stucke GmbH": "DE", "Rossini": "FR",
            "Templum Fine art Auction": "ES", "Templum Fine Art Auctions": "ES",
        }
        for house, country in countries.items():
            with self.subTest(house=house):
                self.assert_country(country, auction_house=house)

    def test_blank_locations_on_following_days_use_verified_house_aliases(self):
        # These observed import labels previously left most November 14/15 lots
        # unclassified. Include cross-provider spellings and both US/foreign
        # houses; the absence of imported location must not discard them.
        countries = {
            "Auktionshaus Angerland": "DE", "Auktionshaus Angerland GmbH": "DE",
            "DEWIT Auctions": "BE", "Dewit Auctions": "BE",
            "Kunst & Design Auktionshaus Schops Turowski": "DE",
            "Kunst und Design Auktionshaus Schops Turowski": "DE",
            "Richard Bedot Auction": "FR", "Pastor Maison de Ventes": "FR",
            "FauveParis": "FR", "ArteIn Gallery": "IT",
            "Phillip Caldwell Auctioneers": "AU", "Domusarte": "PT",
            "Neely Auction": "US", "Sarasota Estate Auction": "US",
            "Grogan & Company": "US", "Roland Auctions NY": "US",
            "Burchard Galleries Inc": "US", "Fine Estate Inc.": "US",
            "Trillium Antique Prints & Rare Books": "US",
        }
        for house, country in countries.items():
            with self.subTest(house=house):
                self.assert_country(country, auction_house=house)
                self.assert_country("", auction_house=house, location="Unconfirmed venue")
                self.assert_country("", auction_house=house + " affiliate")
                other_country, location = ("FR", "Paris, France") if country == "US" else ("US", "New York, US")
                self.assert_country(other_country, auction_house=house, location=location)

    def test_usd_sales_outside_us_keep_verified_foreign_country(self):
        for house, country in (("Alyes Auctions", "HK"), ("Hammersite", "IL"), ("Zorrilla Subastas", "UY")):
            with self.subTest(house=house):
                self.assert_country(country, auction_house=house, currency="USD")
        self.assert_country("IL", auction_house="Pasarel", location="Netanya, IL", currency="USD")

    def test_verified_heritage_sale_requires_exact_source_house_date_and_url(self):
        fields = dict(auction_house="Heritage Auctions", source="Heritage", currency="USD",
                      event_at=datetime(2026, 11, 18, 7, tzinfo=timezone.utc),
                      sale_url="https://fineart.ha.com/c/search.zx?saleNo=18242")
        self.assert_country("US", **fields)
        for changed in (
            {"source": "Other provider"}, {"auction_house": "Unverified house"},
            {"event_at": datetime(2026, 11, 19, 7, tzinfo=timezone.utc)},
            {"sale_url": "https://fineart.ha.com/c/search.zx?saleNo=182420"},
            {"sale_url": "https://other.example/c/search.zx?saleNo=18242"},
        ):
            with self.subTest(changed=changed):
                self.assert_country("", **{**fields, **changed})
        self.assert_country("GB", **fields, location="London, UK")

    def test_collective_hudson_new_year_sale_requires_the_drouot_catalog(self):
        fields = dict(auction_house="COLLECTive Hudson", source="Drouot",
                      event_at=datetime(2027, 1, 10, 15, tzinfo=timezone.utc),
                      sale_url="https://drouot.com/en/v/190203")
        self.assert_country("US", **fields)
        self.assert_country("GB", **fields, location="London, UK")
        for changed in (
            {"source": "Invaluable"}, {"auction_house": "Hudson"},
            {"sale_url": ""}, {"sale_url": "https://drouot.com/en/v/190204"},
            {"event_at": datetime(2027, 1, 11, 0, tzinfo=timezone.utc)},
        ):
            with self.subTest(changed=changed):
                self.assert_country("", **{**fields, **changed})

    def test_january_10_estate_sales_require_the_matching_house_and_catalog(self):
        for house, hour, catalog, other in (
            ("Amero Auctions", 16, "X1LAQQ0MXE", "G47T9VB45F"),
            ("Gold Coast Auctions", 15, "G47T9VB45F", "X1LAQQ0MXE"),
        ):
            fields = dict(auction_house=house, source="Invaluable",
                          event_at=datetime(2027, 1, 10, hour, tzinfo=timezone.utc),
                          sale_url=f"https://www.invaluable.com/catalog/{catalog}")
            self.assert_country("US", **fields)
            self.assert_country("GB", **fields, location="London, UK")
            for changed in (
                {"source": "Drouot"}, {"sale_url": ""}, {"location": "Unconfirmed venue"},
                {"sale_url": f"https://www.invaluable.com/catalog/{other}"},
                {"event_at": datetime(2027, 1, 11, 0, tzinfo=timezone.utc)},
            ):
                with self.subTest(house=house, changed=changed):
                    self.assert_country("", **{**fields, **changed})

    def test_heritage_photography_only_for_the_dallas_session(self):
        fields = dict(auction_house="Heritage Auctions", source="Heritage",
                      event_at=datetime(2027, 1, 13, 19, tzinfo=timezone.utc),
                      sale_url="https://fineart.ha.com/c/search.zx?saleNo=14244")
        self.assert_country("US", **fields)
        self.assert_country("GB", **fields, location="London, UK")
        for change in ({"event_at": fields["event_at"].replace(day=14)}, {"source": "Drouot"},
                       {"sale_url": fields["sale_url"] + "0"}):
            self.assert_country("", **{**fields, **change})

    def test_heritage_illustration_art_requires_dallas_catalog_and_utc_date(self):
        fields = dict(auction_house="Heritage Auctions", source="Heritage",
                      event_at=datetime(2027, 1, 20, 18, tzinfo=timezone.utc),
                      sale_url="https://fineart.ha.com/c/search.zx?saleNo=15279")
        self.assert_country("US", **fields)
        self.assert_country("GB", **fields, location="London, UK")
        for changed in ({"sale_url": fields["sale_url"] + "0"}, {"source": "Invaluable"},
                        {"event_at": datetime(2027, 1, 21, 18, tzinfo=timezone.utc)}):
            self.assert_country("", **{**fields, **changed})

    def test_hess_january_jubilee_requires_the_verified_catalog(self):
        fields = dict(auction_house="Hess Fine Art", source="Invaluable",
                      event_at=datetime(2027, 1, 21, 23, tzinfo=timezone.utc),
                      sale_url="https://www.invaluable.com/catalog/NK6S29TI69")
        self.assert_country("US", **fields)
        self.assert_country("US", **{**fields, "event_at": datetime(2027, 1, 28, 23, tzinfo=timezone.utc)})
        self.assert_country("GB", **fields, location="London, UK")
        for changed in (
            {"source": "Drouot"}, {"auction_house": "Hess Fine Art affiliate"},
            {"event_at": datetime(2027, 1, 22, 0, tzinfo=timezone.utc)},
            {"sale_url": "https://www.invaluable.com/catalog/NK6S29TI690"},
            {"sale_url": ""}, {"location": "Unconfirmed venue"},
        ):
            with self.subTest(changed=changed):
                self.assert_country("", **{**fields, **changed})

    def test_online_print_auctions_and_knoxville_venue(self):
        for house in ("Fuji Arts", "EBTH", "Pristine Auction"):
            self.assert_country("US", auction_house=house)
            self.assert_country("FR", auction_house=house, location="Paris, France")
            self.assert_country("", auction_house=house + " affiliate")
        self.assert_country("US", location="Knoxville, TN")
        self.assert_country("", location="Knoxville")

    def test_goldin_weekly_auctions_use_the_utc_day_and_exact_catalog(self):
        for date, catalog in (
            ("2026-12-29", "202603-0420-4318-1974c66e-efe2-4ff2-9c16-e0df44a37496"),
            ("2027-01-04", "202610-1514-1028-9edc45e5-d63c-4cb7-9cbd-269623158a8d"),
            ("2027-01-08", "202603-0420-4511-f6f2a533-81c2-4087-a247-6652bb57dd86"),
        ):
            url = f"https://goldin.co/buy?Auctions={catalog}"
            event = datetime.fromisoformat(date + "T03:00:00+00:00")
            fields = dict(auction_house="Goldin", source="Goldin", sale_url=url, event_at=event)
            self.assert_country("US", **fields)
            self.assert_country("", **(fields | {"sale_url": url + "0"}))
            self.assert_country("", **(fields | {"event_at": event.replace(day=event.day - 1)}))

    def test_january_us_auctions_require_the_recorded_utc_day_and_catalog(self):
        for house, source, day, url in (
            ("Michael Stephen Auctions", "Invaluable", 12, "https://www.invaluable.com/catalog/L67FTD4GMJ"),
            ("Americana Auctions", "Invaluable", 9, "https://www.invaluable.com/catalog/60T0IBTQAP"),
            ("Goldin", "Goldin", 7, "https://goldin.co/buy?Auctions=202607-1314-4709-6d215873-2060-44ea-9dac-7eda96279dbf"),
            ("Goldin", "Goldin", 10, "https://goldin.co/buy?Auctions=202607-2015-4741-82c5d32d-740d-4925-9de3-1ab7d036eefe"),
        ):
            fields = dict(auction_house=house, source=source, sale_url=url,
                          event_at=datetime(2027, 1, day, 3, tzinfo=timezone.utc))
            self.assert_country("US", **fields)
            self.assert_country("", **(fields | {"sale_url": url + "0"}))
            self.assert_country("", **(fields | {"event_at": fields["event_at"].replace(day=day - 1)}))

    def test_case_winter_sessions_require_their_own_date_and_catalog(self):
        for day, hour, catalog in ((30, 14, "190083"), (31, 15, "190084")):
            fields = dict(auction_house="Case Auctions", source="Drouot",
                          event_at=datetime(2027, 1, day, hour, tzinfo=timezone.utc),
                          sale_url=f"https://drouot.com/en/v/{catalog}")
            self.assert_country("US", **fields)
            self.assert_country("GB", **fields, location="London, UK")
            for changed in (
                {"event_at": datetime(2027, 1, 31 if day == 30 else 30, hour, tzinfo=timezone.utc)},
                {"source": "Invaluable"}, {"auction_house": "Case Auctions affiliate"},
                {"sale_url": ""}, {"sale_url": fields["sale_url"] + "0"},
            ):
                with self.subTest(day=day, changed=changed):
                    self.assert_country("", **{**fields, **changed})

    def test_aisne_sale_location_requires_exact_sale_identity(self):
        fields = dict(auction_house="Aisne Enchères", source="Drouot", currency="",
                      event_at=datetime(2026, 12, 5, 13, tzinfo=timezone.utc),
                      sale_url="https://www.gazette-drouot.com/en/auctions/188149-a-collectors-treasures")
        self.assert_country("FR", **fields)
        for changed in (
            {"source": "Other provider"}, {"auction_house": "Another house"},
            {"event_at": datetime(2026, 12, 6, 13, tzinfo=timezone.utc)},
            {"sale_url": "https://www.gazette-drouot.com/en/auctions/another-sale"},
            {"sale_url": ""},
        ):
            with self.subTest(changed=changed):
                self.assert_country("", **{**fields, **changed})
        self.assert_country("US", **fields, location="New York, US")

    def test_lot_specific_venue_requires_the_catalog_and_lot_identity(self):
        for house, sale_id, lot_id, number, country in (
            ("Bamberger Auktionshaus", "188786", "36226583", "5", "DE"),
            ("Brissonneau", "183108", "35879479", "20", "FR"),
        ):
            fields = dict(auction_house=house, currency="", source_lot_id=lot_id, lot_number=number,
                          event_at=datetime(2026, 11, 27, 12, tzinfo=timezone.utc),
                          sale_url=f"https://drouot.com/en/v/{sale_id}", lot_url=f"https://drouot.com/en/l/{lot_id}")
            with self.subTest(house=house):
                self.assert_country(country, **fields)
            for changed in ({"source_lot_id": "other"}, {"lot_number": "1"}, {"lot_url": ""},
                            {"sale_url": ""}, {"sale_url": "https://drouot.com/en/v/1"}):
                with self.subTest(house=house, changed=changed):
                    self.assert_country("", **{**fields, **changed})

    def test_verified_bonhams_source_lot_fallback_does_not_cover_other_sales(self):
        fields = dict(auction_house="Bonhams", source="Invaluable", currency="USD",
                      source_lot_id="207195647", lot_number="29",
                      event_at=datetime(2026, 10, 28, 16, tzinfo=timezone.utc),
                      lot_url="https://www.invaluable.com/auction-lot/albrecht-durer-1471-1528-the-large-horse-29-c-2f5e2703c1")
        self.assert_country("US", **fields)
        for changed in (
            {"source_lot_id": "another-id"}, {"lot_number": "30"},
            {"lot_url": "https://www.invaluable.com/auction-lot/different-lot"},
            {"sale_url": "https://www.invaluable.com/catalog/another-sale"},
            {"event_at": datetime(2026, 10, 29, 16, tzinfo=timezone.utc)},
        ):
            with self.subTest(changed=changed):
                self.assert_country("", **{**fields, **changed})

    def test_bonhams_online_editions_los_angeles_uses_exact_sale_or_lot(self):
        fields = dict(
            auction_house="Bonhams", source="Invaluable", currency="USD",
            event_at=datetime(2026, 12, 17, 20, tzinfo=timezone.utc),
            source_lot_id="208020061", lot_number="20",
            lot_url="https://www.invaluable.com/auction-lot/sam-francis-1923-1994-untitled-20-c-17af246a4d",
        )
        self.assert_country("US", **fields)
        self.assert_country("US", **{**fields, "sale_url": "https://www.invaluable.com/catalog/12A31L75Y9"})
        for changed in (
            {"source_lot_id": "208020062"}, {"lot_number": "21"},
            {"lot_url": "https://www.invaluable.com/auction-lot/another-lot"},
            {"sale_url": "https://www.invaluable.com/catalog/another-sale"},
            {"source": "Drouot"}, {"auction_house": "Bonhams affiliate"},
            {"event_at": datetime(2026, 12, 18, 20, tzinfo=timezone.utc)},
            {"location": "Unconfirmed venue"},
        ):
            with self.subTest(changed=changed):
                self.assert_country("", **{**fields, **changed})

    def test_december_verified_sale_locations_are_narrowly_bound(self):
        cases = (
            ("US", dict(auction_house="Michaan's Auctions", source="Drouot",
                        event_at=datetime(2026, 12, 17, 18, tzinfo=timezone.utc),
                        sale_url="https://drouot.com/en/v/189395")),
            ("US", dict(auction_house="Michaan's Auctions", source="Drouot",
                        event_at=datetime(2026, 12, 18, 3, tzinfo=timezone.utc),
                        sale_url="https://drouot.com/en/v/189395")),
            ("US", dict(auction_house="Barton's Auction", source="Invaluable",
                        event_at=datetime(2026, 12, 13, 15, tzinfo=timezone.utc),
                        source_lot_id="208058559", lot_number="334",
                        lot_url="https://www.invaluable.com/auction-lot/marc-chagall-watercolor-etching-334-c-d6ebfdb281")),
            ("US", dict(auction_house="Bonhams", source="Invaluable",
                        event_at=datetime(2026, 12, 16, 17, tzinfo=timezone.utc),
                        source_lot_id="208056984", lot_number="75",
                        lot_url="https://www.invaluable.com/auction-lot/henri-matisse-1869-1954-voilier-a-collioure-5-9-16-x-7-7-16-in-14-2-x-18-9-cm-sheet-size-6-3-8-x-8-1-16-in-16-15-x-20-55-cm-mount-size-executed-in-collioure-circa-1905-1906-75-c-6400f79bf3")),
            ("IL", dict(auction_house="Tiroche Auction House", source="Invaluable",
                        event_at=datetime(2026, 12, 27, 17, tzinfo=timezone.utc),
                        source_lot_id="208058797", lot_number="145",
                        lot_url="https://www.invaluable.com/auction-lot/1937-2026-145-c-e1b23372a1")),
        )
        for country, fields in cases:
            with self.subTest(house=fields["auction_house"]):
                self.assert_country(country, **fields)
                for changed in ({"source": "Another provider"},
                                {"auction_house": fields["auction_house"] + " affiliate"},
                                {"event_at": datetime(2027, 1, 1, tzinfo=timezone.utc)},
                                {"sale_url": "https://example.com/another-sale"},
                                {"location": "Unconfirmed venue"}):
                    self.assert_country("", **{**fields, **changed})
                if "source_lot_id" in fields:
                    for changed in ({"source_lot_id": "other"}, {"lot_number": "other"}, {"lot_url": ""}):
                        self.assert_country("", **{**fields, **changed})

