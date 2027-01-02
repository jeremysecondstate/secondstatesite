from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from django.test import SimpleTestCase, TestCase

from .calendar_arrival import (
    HERITAGE_8256_URL, HISTORIA_182_TIMETABLE_URL, TIMETABLE_URL, ZWAAN_117_TIMETABLE_URL,
    published_lot_arrival, sale_arrival_estimate, sale_numbering_baseline,
)
from .calendar_views import _lot_json
from .tests_calendar import CALENDAR_ZONE, watch_lot


def source_lot(**changes):
    values = dict(
        source="Drouot", source_lot_id="35448391", auction_house="Dobiaschofsky Auktionen",
        event_at=datetime(2026, 11, 6, 8, tzinfo=timezone.utc), is_all_day=False,
        lot_number="3466", sale_url="https://drouot.com/en/v/186532", lot_url="",
    )
    values.update(changes)
    return SimpleNamespace(**values)


class JanuaryDirectTimingTests(SimpleTestCase):
    def test_vergeau_patrimonia_begins_with_lot_one_in_nice(self):
        sale = "https://maison-vergeau.com/ventes/patrimonia-2"
        for number in ("1", "7", "34", "153", "154"):
            lot = source_lot(source="Maison Vergeau", auction_house="Maison Vergeau", lot_number=number,
                             sale_url=sale, source_lot_id=f"patrimonia-2:{number}", lot_url=f"{sale}/lots/{number}",
                             event_at=datetime.fromisoformat("2027-01-14T13:00:00Z"))
            estimate = sale_arrival_estimate(lot)
            if number == "154":
                self.assertIsNone(estimate)
                continue
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"], estimate["source_url"]),
                             ("1", int(number) - 1, sale))
            lot.event_at += timedelta(days=1)
            self.assertIsNone(sale_arrival_estimate(lot))
            lot.event_at -= timedelta(days=1)
            lot.source_lot_id = f"patrimonia-3:{number}"
            self.assertIsNone(sale_arrival_estimate(lot))

    def test_december_31_pacific_ebth_extensions_use_the_january_1_utc_slot(self):
        for catalog, item, code, original, final in (
            ("87928-killer-mod", "14664602", "ITMGV56936", "01:21", "01:25:47"),
            ("89793-pop-portraits-big-sparkle", "14706877", "ITMGV41699", "00:48", "00:53:45"),
            ("90770-this-week-s-sensational-finds", "14706892", "ITMGV41703", "01:21", "01:23:21"),
        ):
            lot = source_lot(source="EBTH", auction_house="EBTH", source_lot_id=item, lot_number=code,
                             sale_url=f"https://www.ebth.com/sales/{catalog}",
                             lot_url=f"https://www.ebth.com/items/{item}-print",
                             event_at=datetime.fromisoformat(f"2027-01-01T{original}Z"))
            clock = published_lot_arrival(lot)
            self.assertTrue(clock["final_close"])
            self.assertEqual(clock["at"], f"2027-01-01T{final}+00:00")
            lot.event_at += timedelta(minutes=1)
            self.assertNotIn("final_close", published_lot_arrival(lot))

    def test_bukowskis_spanish_duke_closes_at_1345_cet(self):
        lot = source_lot(source="Bukowskis", auction_house="Bukowskis", lot_number="1765738",
                         source_lot_id="1765738", event_at=datetime.fromisoformat("2027-01-07T12:45:00Z"),
                         sale_url="https://www.bukowskis.com/en/lots",
                         lot_url="https://www.bukowskis.com/en/lots/1765738-kaj-stenvall-spanish-duke")
        schedule = published_lot_arrival(lot)
        self.assertEqual((schedule["kind"], schedule["at"]), ("published_closing", lot.event_at.isoformat()))
        lot.event_at += timedelta(days=1)
        self.assertIsNone(published_lot_arrival(lot))

    def test_artlarosa_202_starts_at_one_in_the_single_session(self):
        for number, item, label in (
            ("1", "44316", "mastroianni-umberto-umberto-mastroianni-aluminum-relief"),
            ("134", "44232", "caruso-bruno-bruno-caruso-wildflowers"),
            ("167", "44746", "calogero-jean-jean-calogero-journey-of-the-knowable-fish"),
        ):
            lot = source_lot(source="ArtLaRosa", auction_house="ArtLaRosa", lot_number=number, source_lot_id=item,
                             event_at=datetime.fromisoformat("2027-01-08T16:00:00Z"),
                             sale_url="https://www.artlarosa.com/uk/auction-0202/modern-art.asp?action=reset",
                             lot_url=f"https://www.artlarosa.com/uk/auction-0202/{label}-{item}")
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"], estimate["lots_per_hour"]),
                             ("1", int(number) - 1, 60))
            lot.event_at += timedelta(days=1)
            self.assertIsNone(sale_arrival_estimate(lot))

    def test_hibid_absentee_subset_cannot_establish_the_live_order(self):
        lot = source_lot(source="HiBid", auction_house="Direct Auction Galleries, Inc.",
                         lot_number="403", source_lot_id="338048698",
                         event_at=datetime.fromisoformat("2027-01-09T17:00:00Z"),
                         sale_url="https://directauction.hibid.com/catalog/805706/"
                                  "january-9th--2027-live-and-online-auction--high-end-and-more-",
                         lot_url="https://directauction.hibid.com/lot/338048698/lot-of-antique-photographs-")
        self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        lot.source_lot_id = "338048699"
        self.assertIsNone(sale_arrival_estimate(lot))
        lot.lot_number, lot.source_lot_id = "231", "338140839"
        lot.lot_url = "https://directauction.hibid.com/lot/338140839/ellen-lanyon--hand-colored-print--strange-games-"
        self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        lot.lot_number, lot.source_lot_id = "446", "338260108"
        lot.lot_url = "https://directauction.hibid.com/lot/338260108/-the-dream-city--worlds-columbian-exposition-book"
        self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        lot.event_at += timedelta(days=1)
        self.assertIsNone(sale_arrival_estimate(lot))

    def test_january_7_fuji_listings_each_have_their_own_clock(self):
        for item, path, clock in (
            ("1234028", "contemporary-japanese-prints/masao-ido", "18:36"),
            ("1234040", "contemporary-japanese-prints/masao-ido", "18:48"),
            ("1234114", "fine-woodblock-reprints/hiroshige", "20:02"),
            ("1234130", "edo-era-japanese-prints/hiroshige", "20:18"),
            ("1234146", "edo-era-japanese-prints/hiroshige", "20:34"),
        ):
            lot = source_lot(source="Fuji Arts", auction_house="Fuji Arts", lot_number=item, source_lot_id=item,
                             sale_url="https://www.fujiarts.com/japanese-print-auctions",
                             lot_url=f"https://www.fujiarts.com/{path}/{item}-print",
                             event_at=datetime.fromisoformat(f"2027-01-07T{clock}:00Z"))
            schedule = published_lot_arrival(lot)
            self.assertEqual((schedule["kind"], schedule["at"]), ("published_closing", lot.event_at.isoformat()))
            lot.event_at += timedelta(minutes=1)
            self.assertIsNone(published_lot_arrival(lot))


class JanuaryDrouotClosingTests(SimpleTestCase):
    def test_maison_vergeau_positions_are_specific_to_the_live_session(self):
        for number, offset in (("1", 0), ("9", 8), ("149", 148), ("152", 151)):
            lot = source_lot(auction_house="Maison Vergeau", lot_number=number,
                             source_lot_id="36654866", lot_url="https://drouot.com/en/l/36654866",
                             sale_url="https://drouot.com/en/v/190527",
                             event_at=datetime(2027, 1, 14, 13, tzinfo=timezone.utc))
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("1", offset))
            self.assertIsNone(published_lot_arrival(lot))
            lot.sale_url = "https://drouot.com/en/v/190534"
            self.assertIsNone(sale_arrival_estimate(lot))

    def test_online_clocks_keep_the_individual_deadline_without_another_offset(self):
        for house, catalog, item, number, clock in (
            ("Yellow Peacock", "190534", "36656679", "320", "2027-01-19T15:40:00Z"),
            ("Yellow Peacock", "190534", "36656681", "322", "2027-01-19T15:41:00Z"),
            ("Éric Caudron", "190541", "36658677", "2", "2027-01-14T13:01:00Z"),
            ("Éric Caudron", "190541", "36658866", "191", "2027-01-14T14:35:00Z"),
            ("Auction Partners", "190543", "36659235", "2651", "2027-01-17T14:14:00Z"),
            ("Auction Partners", "190543", "36659743", "3209", "2027-01-17T18:28:00Z"),
            ("Auction Partners", "190507", "36648602", "82", "2027-01-16T12:38:00Z"),
            ("Auction Partners", "190507", "36648681", "162", "2027-01-16T13:17:30Z"),
            ("Art Classique Auction - Tongres", "190484", "36649957", "144", "2027-01-11T19:42:00Z"),
            ("Rossini", "190492", "36645245", "72", "2027-01-25T13:36:00Z"),
            ("Rossini", "190492", "36645909", "736", "2027-01-25T19:08:00Z"),
        ):
            with self.subTest(catalog=catalog, number=number):
                lot = source_lot(auction_house=house, source_lot_id=item, lot_number=number,
                                 event_at=datetime.fromisoformat(clock),
                                 sale_url=f"https://drouot.com/en/v/{catalog}",
                                 lot_url=f"https://drouot.com/en/l/{item}")
                schedule = published_lot_arrival(lot)
                self.assertEqual(schedule["kind"], "published_closing")
                self.assertEqual(schedule["at"], lot.event_at.isoformat())
                self.assertIsNone(sale_arrival_estimate(lot))
                lot.event_at = lot.event_at.replace(day=18)
                self.assertIsNone(published_lot_arrival(lot))

    def test_missing_rossini_items_and_disputed_horta_positions_have_no_offset(self):
        # Horta's schedule opens day two at 251. Its catalog also assigns
        # 107, 155–157 and 183 to that day, so later positions are uncertain.
        for catalog, day, item, number in (
            ("189653", 25, "36452368", "158"), ("189653", 25, "36452375", "165"),
            ("189653", 25, "36452442", "232"), ("189657", 26, "36452555", "343"),
        ):
            lot = source_lot(auction_house="Hôtel de Ventes Horta", source_lot_id=item, lot_number=number,
                             event_at=datetime(2027, 1, day, 18, tzinfo=timezone.utc),
                             sale_url=f"https://drouot.com/en/v/{catalog}", lot_url=f"https://drouot.com/en/l/{item}")
            self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        lot = source_lot(auction_house="Rossini", source_lot_id="36645690", lot_number="517",
                         event_at=datetime.fromisoformat("2027-01-25T17:18:30Z"),
                         sale_url="https://drouot.com/en/v/190492", lot_url="https://drouot.com/en/l/36645690")
        self.assertEqual(published_lot_arrival(lot), {"kind": "unavailable"})


class WinterCatalogClockTests(SimpleTestCase):
    def test_dorotheum_final_clocks_require_the_original_item_and_time(self):
        for item, number, initial, closed in (("10469686", "26", 8, 10), ("10469836", "76", 25, 27),
                                              ("10469902", "98", 32, 38)):
            lot = source_lot(source="Dorotheum", auction_house="Dorotheum · online print auctions",
                             sale_url="https://www.dorotheum.com/en/a/127669", source_lot_id=item, lot_number=number,
                             lot_url=f"https://www.dorotheum.com/en/l/{item}",
                             event_at=datetime(2026, 12, 30, 16, initial, tzinfo=timezone.utc))
            self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.replace(minute=closed).isoformat())
            self.assertEqual(lot.event_at.minute, initial)
            lot.source_lot_id = "other"
            self.assertNotIn("final_close", published_lot_arrival(lot))
            lot.source_lot_id = item
            lot.event_at = lot.event_at.replace(minute=closed + 1)
            self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())

    def test_early_january_timed_lots_use_item_clocks(self):
        buk = "https://www.bukowskis.com/en"
        art = "https://artbid.pt/en"
        fuji = "https://www.fujiarts.com"
        for source, item, number, sale, link, at in (
            ("ArtBid", "271581", "143", art + "/auction/5185/books",
             art + "/lot/271581-guerreiro-e-monge-romance-historico", "05T00:11:00"),
            ("ArtBid", "271775", "1", art + "/auction/5186/books",
             art + "/lot/271775-mundo-portugues-imagens-de-uma-exposicao-historica-1940", "05T22:00:00"),
            ("ArtBid", "271721", "111", art + "/auction/5186/books",
             art + "/lot/271721-portas-ornamentadas", "05T22:55:00"),
            ("ArtBid", "271719", "32", art + "/auction/5186/books",
             art + "/lot/271719-alvaro-cunhal-desenhos-da-prisao", "05T22:15:30"),
            ("ArtBid", "272104", "1", art + "/auction/5190/modern-contemporary-art",
             art + "/lot/272104-vhils-1987-joana-vasconcelos-1971", "07T22:00:00"),
            ("ArtBid", "272133", "48", art + "/auction/5190/modern-contemporary-art",
             art + "/lot/272133-silva-palmeira-1934", "07T22:23:30"),
            ("ArtBid", "271967", "1", art + "/auction/5188/modern-contemporary-art",
             art + "/lot/271967-manuel-cargaleiro-1927-2024", "06T22:00:00"),
            ("ArtBid", "272029", "46", art + "/auction/5188/modern-contemporary-art",
             art + "/lot/272029-franz-herbelot-sec-xx", "06T22:22:30"),
            ("Bukowskis", "1743659", "1743659", buk + "/lots",
             buk + "/lots/1743659-carl-johan-de-geer-marie-louise-i-paris-1967", "08T14:55:00"),
            ("Bukowskis", "1765490", "1765490", buk + "/lots",
             buk + "/lots/1765490-per-bjurstrom-tekniker-inom-bildkonsten-1956-with-original-graphic-prints-by-among-others-olle-baertling",
             "09T19:52:00"),
            ("Bukowskis", "1763073", "1763073", buk + "/lots",
             buk + "/lots/1763073-lennart-jirlow-restauranginterior", "06T14:12:00"),
            ("Bukowskis", "1764268", "1764268", buk + "/auctions/online/F959/lots",
             buk + "/auctions/F959/lots/1764268-doifel-videla-schulz-gallinita-ciega", "06T20:38:00"),
            ("Bukowskis", "1742880", "1742880", buk + "/auctions/online/E1456/lots",
             buk + "/auctions/E1456/lots/1742880-emile-gilioli-composition-ii", "07T17:24:00"),
            ("Fuji Arts", "1233796", "1233796", fuji + "/japanese-print-auctions",
             fuji + "/edo-era-japanese-prints/hiroshige-and-kunisada/1233796-kuwana-ocean-whitebait-at-winters-end-1855",
             "06T18:19:00"),
            ("Fuji Arts", "1233946", "1233946", fuji + "/japanese-print-auctions",
             fuji + "/edo-era-japanese-prints/hiroshige/1233946-hakone", "06T20:34:00"),
            ("Fuji Arts", "1233953", "1233953", fuji + "/japanese-print-auctions",
             fuji + "/edo-era-japanese-prints/hiroshige/1233953-kaga", "06T20:40:00"),
        ):
            house = "Bukowskis · themed online auctions" if "/auctions/online/" in sale else source
            lot = source_lot(source=source, auction_house=house, source_lot_id=item, lot_number=number,
                             sale_url=sale, lot_url=link, event_at=datetime.fromisoformat(f"2027-01-{at}Z"))
            self.assertEqual(published_lot_arrival(lot), {
                "kind": "published_closing", "at": lot.event_at.isoformat(), "source_url": link, "lot_number": number,
            })
            lot.event_at += timedelta(days=1)
            self.assertIsNone(published_lot_arrival(lot))

    def test_bukowskis_january_six_ids_are_individual_clocks(self):
        sale = "https://www.bukowskis.com/en/lots"
        for identity, slug, clock in (
            ("1763150", "1763150-diederik-van-apple-the-godfather-signed-and-numbered-verso", "14:57"),
            ("1757548", "1757548-maps-3-pcs", "17:56"),
            ("online-2027-01-06/1758041", "1758041-george-rodrigue-untitled", "20:20"),
        ):
            lot = source_lot(source="Bukowskis", auction_house="Bukowskis", sale_url=sale,
                             lot_url=f"{sale}/{slug}", source_lot_id=identity, lot_number=slug.split("-")[0],
                             event_at=datetime.fromisoformat(f"2027-01-06T{clock}+00:00"))
            self.assertEqual(published_lot_arrival(lot), {
                "kind": "published_closing", "at": lot.event_at.isoformat(),
                "lot_number": lot.lot_number, "source_url": lot.lot_url,
            })
            lot.event_at += timedelta(days=1)
            self.assertIsNone(published_lot_arrival(lot))

    def test_bukowskis_final_clock_requires_the_original_sale_item_and_time(self):
        base = "https://www.bukowskis.com/en"
        for catalog, slug, start, end in (
            ("E1420", "1762393-olle-baertling-optical-movement", "11:33", "11:36"),
            ("E1420", "1758670-reidar-sarestoniemi-untitled", "11:57", "12:03"),
            ("F925", "1750266-frans-toikkanen-kitten", "19:14", "19:17"),
            ("", "1678718-pablo-picasso-exhibition-poster-picasso-172-dessins-recents-1972", "10:00", "10:03"),
        ):
            number = slug.split("-")[0]
            house = "Bukowskis · themed online auctions" if catalog else "Bukowskis"
            sale = f"{base}/auctions/online/{catalog}/lots" if catalog else f"{base}/lots"
            items = f"{base}/auctions/{catalog}/lots" if catalog else sale
            listed = datetime.fromisoformat(f"2026-12-30T{start}+00:00")
            lot = source_lot(source="Bukowskis", auction_house=house, sale_url=sale,
                             lot_url=f"{items}/{slug}", source_lot_id=number, lot_number=number, event_at=listed)
            schedule = published_lot_arrival(lot)
            self.assertTrue(schedule["final_close"])
            self.assertEqual(schedule["at"], f"2026-12-30T{end}:00+00:00")
            self.assertEqual(lot.event_at, listed)
            for change in (dict(sale_url=sale + "/other"), dict(event_at=listed + timedelta(minutes=1)),
                           dict(lot_url=lot.lot_url + "-other"), dict(source_lot_id="1234567")):
                changed = source_lot(**(vars(lot) | change))
                self.assertFalse((published_lot_arrival(changed) or {}).get("final_close"))

    def test_historia_183_uses_each_berlin_category_start_and_published_pace(self):
        for day, catalog, number, first, clock, position in (
            (23, "NIAEDHDF0X", "4000", "4000", "09:00", 0),
            (23, "NIAEDHDF0X", "4035", "4000", "09:00", 35),
            (25, "40PDG7RQCW", "4800", "4800", "09:00", 0),
            (25, "40PDG7RQCW", "5009", "4800", "09:00", 209),
            (26, "W018FVTKUY", "6000", "6000", "11:30", 0),
            (26, "W018FVTKUY", "6050", "6000", "11:30", 50),
            (27, "8A0KYDYQVV", "7000", "7000", "09:00", 0),
            (27, "8A0KYDYQVV", "7088", "7000", "09:00", 88),
            (27, "8A0KYDYQVV", "7200", "7200", "10:30", 0),
            (27, "8A0KYDYQVV", "7295", "7200", "10:30", 95),
            (28, "GDSOJM0CW8", "8000", "8000", "09:00", 0),
            (28, "GDSOJM0CW8", "8071", "8000", "09:00", 71),
        ):
            with self.subTest(number=number):
                listed = "09:00" if day == 27 else clock
                lot = source_lot(source="Invaluable", auction_house="Historia Auctionata", lot_number=number,
                                 sale_url=f"https://www.invaluable.com/catalog/{catalog}",
                                 lot_url=f"https://www.invaluable.com/auction-lot/print-{number}-c-a55efd0d61",
                                 event_at=datetime.fromisoformat(f"2027-01-{day}T{listed}Z"))
                estimate = sale_arrival_estimate(lot)
                self.assertEqual(estimate["session_start_at"], f"2027-01-{day}T{clock}:00+00:00")
                self.assertEqual((estimate["first_lot"], estimate["preceding_lots"], estimate["lots_per_hour"]),
                                 (first, position, 80))
                lot.event_at = lot.event_at.replace(day=29)
                self.assertIsNone(sale_arrival_estimate(lot))

    def test_bossard_friday_category_openings_override_the_provider_order(self):
        for number, clock in ((1, "09:00"), (270, "09:00"), (271, "11:00"), (320, "11:50"),
                              (390, "11:50"), (448, "12:40"), (883, "15:30"), (1150, "17:50"),
                              (1281, "14:40"), (1376, "18:30")):
            lot = source_lot(source="Invaluable", auction_house="Auktionshaus Bossard",
                             lot_number=str(number), sale_url="https://www.invaluable.com/catalog/F9HEA92DBX",
                             lot_url=f"https://www.invaluable.com/auction-lot/print-{number}-c-a55efd0d61",
                             event_at=datetime(2027, 1, 15, 9, tzinfo=timezone.utc))
            schedule = published_lot_arrival(lot)
            self.assertEqual(schedule["kind"], "published_timetable")
            self.assertEqual(schedule["at"], f"2027-01-15T{clock}:00+00:00")
            self.assertEqual(schedule["session_start_at"], lot.event_at.isoformat())
            self.assertIsNone(sale_arrival_estimate(lot))
            lot.event_at = lot.event_at.replace(day=16)
            self.assertIsNone(published_lot_arrival(lot))
        for number in ("463", "530", "531"):
            lot.event_at = lot.event_at.replace(day=15)
            lot.lot_number = number
            lot.lot_url = f"https://www.invaluable.com/auction-lot/print-{number}-c-a55efd0d61"
            self.assertEqual(published_lot_arrival(lot), {"kind": "unavailable"})
            self.assertIsNone(sale_arrival_estimate(lot))

    def test_franke_category_time_in_drouot_does_not_receive_another_lot_offset(self):
        lot = source_lot(auction_house="Auktionshaus Franke", sale_url="https://drouot.com/en/v/189678",
                         source_lot_id="36554065", lot_url="https://drouot.com/en/l/36554065",
                         lot_number="1304", event_at=datetime.fromisoformat("2027-01-15T13:00:00Z"))
        for number in ("1295", "1304", "1314"):
            lot.lot_number = number
            block = published_lot_arrival(lot)
            self.assertEqual(block["session_start_at"], "2027-01-15T09:00:00+00:00")
            self.assertEqual(block["at"], lot.event_at.isoformat())
        lot.lot_number = "1315"
        self.assertIsNone(published_lot_arrival(lot))
        lot.event_at = lot.event_at.replace(day=16)
        self.assertIsNone(published_lot_arrival(lot))

    def test_january_premier_uses_item_closes_on_the_correct_utc_day(self):
        sale = "https://www.ebth.com/sales/90753-january-premier-sale"
        for item, number, minute, second in (("14707276", "ITMGV41720", 25, 40), ("14707283", "ITMGV41724", 33, 0)):
            event = datetime(2027, 1, 4, 1, minute, tzinfo=timezone.utc)
            lot = source_lot(source="EBTH", auction_house="EBTH", source_lot_id=item, lot_number=number,
                             sale_url=sale, lot_url=f"https://www.ebth.com/items/{item}-print", event_at=event)
            schedule = published_lot_arrival(lot)
            self.assertEqual(schedule["kind"], "published_closing")
            self.assertEqual(schedule["at"], event.replace(second=second).isoformat())
            lot.event_at = event.replace(minute=45)
            self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())
            lot.event_at = event.replace(day=3)
            self.assertIsNone(published_lot_arrival(lot))

    def test_cuxhaven_militaria_uses_the_published_call_without_a_number_offset(self):
        sale = "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html"
        house = "Auktionshalle Cuxhaven"
        lot = source_lot(source=house, auction_house=house, source_lot_id="108472", lot_number="7003",
                         sale_url=sale, event_at=datetime(2026, 12, 29, 10, 52, tzinfo=timezone.utc))
        self.assertEqual(published_lot_arrival(lot), {
            "kind": "house_call", "at": lot.event_at.isoformat(), "lot_number": "7003", "source_url": sale,
        })
        lot.sale_url = sale.replace("block-145", "block-146")
        self.assertIsNone(published_lot_arrival(lot))

    def test_auction_partners_preserves_individual_closing_seconds_across_the_pause(self):
        for number, item, clock in (("3413", "36639582", "12:23:30"), ("4463", "36640304", "18:24:30"),
                                    ("4503", "36640339", "18:42:00")):
            lot = source_lot(auction_house="Auction Partners", sale_url="https://drouot.com/en/v/190485",
                             source_lot_id=item, lot_url=f"https://drouot.com/en/l/{item}", lot_number=number,
                             event_at=datetime.fromisoformat(f"2027-01-16T{clock}Z"))
            self.assertEqual(published_lot_arrival(lot), {
                "kind": "published_closing", "at": lot.event_at.isoformat(),
                "lot_number": number, "source_url": lot.lot_url,
            })
            self.assertIsNone(sale_arrival_estimate(lot))
            lot.event_at = lot.event_at.replace(day=15)
            self.assertIsNone(published_lot_arrival(lot))

    def test_sala_retiro_skips_77_and_170_in_the_december_29_catalog(self):
        lot = source_lot(auction_house="Sala Retiro Subastas", sale_url="https://drouot.com/en/v/189873",
                         source_lot_id="36514008", lot_url="https://drouot.com/en/l/36514008",
                         event_at=datetime(2026, 12, 29, 17, tzinfo=timezone.utc))
        for number, position in (("1", 0), ("76", 75), ("78", 76), ("169", 167),
                                 ("171", 168), ("181", 178), ("230", 227)):
            lot.lot_number = number
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("1", position))
        for lot.lot_number in ("77", "170"):
            self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        lot.event_at = lot.event_at.replace(day=30)
        self.assertIsNone(sale_arrival_estimate(lot))

    def test_heritage_poster_session_uses_live_pace(self):
        lot = source_lot(source="Heritage", auction_house="Heritage Auctions",
                         sale_url="https://movieposters.ha.com/c/search.zx?saleNo=42196",
                         event_at=datetime(2027, 1, 16, 18, tzinfo=timezone.utc))
        for lot.lot_number, position in (("8001", 0), ("8015", 14), ("8183", 182)):
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"], estimate["lots_per_hour"]),
                             ("8001", position, 94))
        lot.lot_number = "8184"
        self.assertIsNone(sale_arrival_estimate(lot))
        lot.lot_number = "8001"
        lot.event_at = lot.event_at.replace(hour=17, minute=50)
        self.assertIsNone(sale_arrival_estimate(lot))

    def test_meeting_art_restarts_and_inserts(self):
        for catalog, day, number, first, position in (
            ("190095", 9, "1", "1", 0), ("190095", 9, "16-a", "1", 16),
            ("190160", 17, "301", "301", 0), ("190160", 17, "393", "301", 94),
            ("190162", 24, "491", "491", 0), ("190162", 24, "520", "491", 29),
        ):
            lot = source_lot(auction_house="Meeting Art", source_lot_id="36566794",
                             lot_url="https://drouot.com/en/l/36566794", lot_number=number,
                             sale_url=f"https://drouot.com/en/v/{catalog}",
                             event_at=datetime(2027, 1, day, 13, tzinfo=timezone.utc))
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), (first, position))
            lot.event_at = lot.event_at.replace(day=18)
            self.assertIsNone(sale_arrival_estimate(lot))

    def test_helios_catalog_skips_141_and_starts_at_one(self):
        lot = source_lot(source="Invaluable", auction_house="Helios Auctions",
                         sale_url="https://www.invaluable.com/catalog/AZNLESYMV7",
                         event_at=datetime(2027, 1, 17, 16, tzinfo=timezone.utc))
        for number, position in (("1", 0), ("56", 55), ("57", 56), ("142", 140), ("201", 199)):
            lot.lot_number = number
            lot.lot_url = f"https://www.invaluable.com/auction-lot/example-{number}-c-123456789a"
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("1", position))
        lot.lot_number = "141"
        lot.lot_url = "https://www.invaluable.com/auction-lot/example-141-c-123456789a"
        self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        lot.event_at = lot.event_at.replace(hour=17)
        self.assertIsNone(sale_arrival_estimate(lot))

    def test_main_auction_galleries_six_inserts_before_149(self):
        lot = source_lot(source="Invaluable", auction_house="Main Auction Galleries", lot_number="149",
                         source_lot_id="208317925", sale_url="https://www.invaluable.com/catalog/9I2U2P1GZY",
                         lot_url="https://www.invaluable.com/auction-lot/andy-warhol-149-c-af92df2194",
                         event_at=datetime(2027, 1, 17, 17, tzinfo=timezone.utc), image_url="")
        self.assertEqual(sale_arrival_estimate(lot)["preceding_lots"], 154)

    def test_ebth_new_year_item_clocks_respect_utc_date_and_refreshed_times(self):
        for sale, item, number, slot, seconds in (
            ("91049-wanderlust-finds", "14707277", "ITMGV41721", "00:30", 40),
            ("91049-wanderlust-finds", "14707279", "ITMGV41723", "00:38", 0),
            ("91049-wanderlust-finds", "14707278", "ITMGV41722", "00:51", 40),
            ("90983-estate-classics", "14704884", "ITMA000OT2", "01:00", 20),
            ("90983-estate-classics", "14692757", "ITMGV79457", "01:20", 20),
        ):
            lot = source_lot(source="EBTH", auction_house="EBTH", source_lot_id=item, lot_number=number,
                             sale_url=f"https://www.ebth.com/sales/{sale}", lot_url=f"https://www.ebth.com/items/{item}-print",
                             event_at=datetime.fromisoformat(f"2027-01-02T{slot}:00Z"))
            clock = published_lot_arrival(lot)
            self.assertEqual(clock["kind"], "published_closing")
            self.assertEqual(clock["at"], lot.event_at.replace(second=seconds).isoformat())
            lot.event_at = lot.event_at.replace(second=51)
            self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())
            lot.event_at = lot.event_at.replace(day=1)
            self.assertIsNone(published_lot_arrival(lot))
            lot.event_at = lot.event_at.replace(day=2)
            lot.source_lot_id = "other"
            self.assertIsNone(published_lot_arrival(lot))

    def test_fuji_hiroshige_closes_match_the_item_and_exact_auction_end(self):
        for item, clock in (("1233104", "01T18:05"), ("1233109", "01T18:10"),
                            ("1233188", "02T18:12"), ("1233193", "02T18:17")):
            lot = source_lot(source="Fuji Arts", auction_house="Fuji Arts", source_lot_id=item, lot_number=item,
                             sale_url="https://www.fujiarts.com/japanese-print-auctions",
                             lot_url=f"https://www.fujiarts.com/clearance-japanese-prints/2999/hiroshige/{item}-print",
                             event_at=datetime.fromisoformat(f"2027-01-{clock}Z"))
            self.assertEqual(published_lot_arrival(lot), {
                "kind": "published_closing", "at": lot.event_at.isoformat(),
                "lot_number": item, "source_url": lot.lot_url,
            })
            lot.event_at = lot.event_at.replace(second=30)
            self.assertIsNone(published_lot_arrival(lot))
            lot.event_at = lot.event_at.replace(second=0)
            lot.source_lot_id = "other"
            self.assertIsNone(published_lot_arrival(lot))
            lot.source_lot_id = item
            lot.lot_url = lot.lot_url.replace(item, "1233110")
            self.assertIsNone(published_lot_arrival(lot))

    def test_fuji_ido_item_clocks_require_the_matching_listing_and_time(self):
        for item, minute in (("1233763", 33), ("1233765", 35), ("1233768", 38)):
            lot = source_lot(source="Fuji Arts", auction_house="Fuji Arts", source_lot_id=item, lot_number=item,
                             sale_url="https://www.fujiarts.com/japanese-print-auctions",
                             lot_url=f"https://www.fujiarts.com/contemporary-japanese-prints/masao-ido/{item}-print",
                             event_at=datetime(2027, 1, 5, 20, minute, tzinfo=timezone.utc))
            self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())
            lot.event_at = lot.event_at.replace(day=6)
            self.assertIsNone(published_lot_arrival(lot))
            lot.event_at = lot.event_at.replace(day=5)
            lot.lot_url = lot.lot_url.replace(item, "1233769")
            self.assertIsNone(published_lot_arrival(lot))

    def test_fuji_early_purchases_only_hide_the_verified_original_clock(self):
        for number, path, clock in (
            ("1232228", "meiji-era-japanese-prints/kiyochika/1232228-the-kanei-to-shoho-era", "27T18:27"),
            ("1232709", "shin-hanga-modern-japanese-prints/yamaguchi-ryoshu/1232709-ono-no-komachi", "29T20:42"),
            ("1232981", "edo-era-japanese-prints/yoshitora/1232981-picture-of-people-of-the-five-nations-drinking-and-eating-1861", "31T18:44"),
        ):
            lot = source_lot(source="Fuji Arts", auction_house="Fuji Arts", source_lot_id=number, lot_number=number,
                             sale_url="https://www.fujiarts.com/japanese-print-auctions",
                             lot_url=f"https://www.fujiarts.com/{path}",
                             event_at=datetime.fromisoformat(f"2026-12-{clock}Z"))
            self.assertEqual(published_lot_arrival(lot), {"kind": "unavailable", "closed_early": True})
            lot.event_at = lot.event_at.replace(second=30)
            self.assertFalse((published_lot_arrival(lot) or {}).get("closed_early"))
            lot.event_at = lot.event_at.replace(second=0)
            lot.source_lot_id = "other"
            self.assertFalse((published_lot_arrival(lot) or {}).get("closed_early"))
            lot.source_lot_id = number
            lot.lot_url += "-relisted"
            self.assertFalse((published_lot_arrival(lot) or {}).get("closed_early"))

    def test_january_closings_match_the_source_item_and_utc_day(self):
        for source, sale, item, number, clock in (
            ("EBTH", "www.ebth.com/sales/90969-aqua-splash", "14703645", "ITMGV76588", "00:37:20"),
            ("EBTH", "www.ebth.com/sales/90969-aqua-splash", "14694007", "ITMGV79099", "00:38:00"),
            ("EBTH", "www.ebth.com/sales/90969-aqua-splash", "14693802", "ITMGV79002", "00:50:20"),
            ("Bukowskis", "www.bukowskis.com/en/lots", "1764296", "1764296", "19:34:00"),
            ("Bukowskis", "www.bukowskis.com/en/lots", "1764272", "1764272", "19:42:00"),
            ("Bukowskis", "www.bukowskis.com/en/lots", "1765254", "1765254", "20:00:00"),
            ("Bukowskis", "www.bukowskis.com/en/lots", "1762796", "1762796", "20:30:00"),
            ("Bukowskis", "www.bukowskis.com/en/lots", "1764637", "1764637", "16:00:00"),
            ("Bukowskis", "www.bukowskis.com/en/lots", "1553343", "1553343", "19:02:00"),
            ("Bukowskis", "www.bukowskis.com/en/lots", "1760059", "1760059", "17:04:00"),
        ):
            base = "www.ebth.com/items" if source == "EBTH" else sale
            lot = source_lot(source=source, auction_house=source, source_lot_id=item, lot_number=number,
                             sale_url=f"https://{sale}", lot_url=f"https://{base}/{item}-print",
                             event_at=datetime.fromisoformat(f"2027-01-02T{clock}Z"))
            self.assertEqual(published_lot_arrival(lot), {
                "kind": "published_closing", "at": lot.event_at.isoformat(),
                "lot_number": number, "source_url": lot.lot_url,
            })
            lot.event_at = lot.event_at.replace(day=3)
            self.assertIsNone(published_lot_arrival(lot))
            lot.event_at = lot.event_at.replace(day=2)
            lot.source_lot_id = "other"
            self.assertIsNone(published_lot_arrival(lot))

    def test_bukowskis_january_3_and_4_and_artbid_books_use_individual_clocks(self):
        for source, item, number, clock in (
            ("Bukowskis", "1756202", "1756202", "03T16:56:00"),
            ("Bukowskis", "1739130", "1739130", "03T17:20:00"),
            ("Bukowskis", "1764947", "1764947", "03T20:48:00"),
            ("Bukowskis", "1765479", "1765479", "04T14:24:00"),
            ("Bukowskis", "1739108", "1739108", "04T15:16:00"),
            ("Bukowskis", "1764733", "1764733", "04T16:52:00"),
            ("Bukowskis", "1765178", "1765178", "04T16:58:00"),
            ("Bukowskis", "1763419", "1763419", "04T18:04:00"),
            ("ArtBid", "271525", "1", "04T23:00:00"),
            ("ArtBid", "271526", "8", "04T23:03:30"),
            ("ArtBid", "271578", "9", "04T23:04:00"),
        ):
            bukowskis = source == "Bukowskis"
            sale = "https://www.bukowskis.com/en/lots" if bukowskis else "https://artbid.pt/en/auction/5185/books"
            base = sale if bukowskis else "https://artbid.pt/en/lot"
            lot = source_lot(source=source, auction_house=source, source_lot_id=item, lot_number=number,
                             sale_url=sale, lot_url=f"{base}/{item}-work",
                             event_at=datetime.fromisoformat(f"2027-01-{clock}Z"))
            self.assertEqual(published_lot_arrival(lot), {
                "kind": "published_closing", "at": lot.event_at.isoformat(),
                "lot_number": number, "source_url": lot.lot_url,
            })
            lot.event_at = lot.event_at.replace(day=2)
            self.assertIsNone(published_lot_arrival(lot))
            lot.event_at = datetime.fromisoformat(f"2027-01-{clock}Z")
            lot.source_lot_id = "other"
            self.assertIsNone(published_lot_arrival(lot))

    def test_artbid_final_clocks_are_bound_to_the_original_item_and_time(self):
        for item, number, original, closed in (
            ("270622", "3", "23:01:00", "23:04:00"),
            ("270630", "7", "23:03:00", "23:06:00"),
            ("270615", "20", "23:09:30", "23:12:30"),
            ("270623", "23", "23:11:00", "23:14:00"),
            ("270642", "32", "23:15:30", "23:18:30"),
        ):
            lot = source_lot(source="ArtBid", auction_house="ArtBid", source_lot_id=item, lot_number=number,
                             sale_url="https://artbid.pt/en/auction/5175/modern-contemporary-art",
                             lot_url=f"https://artbid.pt/en/lot/{item}-work",
                             event_at=datetime.fromisoformat(f"2026-12-27T{original}Z"))
            self.assertEqual(published_lot_arrival(lot), {
                "kind": "published_closing", "at": f"2026-12-27T{closed}+00:00", "final_close": True,
                "lot_number": number, "source_url": lot.lot_url,
            })
            lot.lot_number = "2"
            self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())
            lot.lot_number = number
            lot.event_at = lot.event_at.replace(second=45)
            self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())
            lot.sale_url = "https://artbid.pt/en/auction/5185/books"
            self.assertIsNone(published_lot_arrival(lot))

    def test_ebth_final_item_clock_only_replaces_the_matching_original(self):
        for day, sale, item, number, original, closed in (
            (26, "89788-the-modern-mix", "14699953", "ITMGV46219", "00:40:40", "00:43:10"),
            (26, "90062-eclectic-atelier", "14700501", "ITMGV76567", "01:16:00", "01:16:12"),
            (26, "90128-stately-living", "14700925", "ITMGV76631", "02:11:20", "02:34:26"),
            (27, "89789-modern-estate", "14697219", "ITMGV41068", "01:05:00", "01:07:59"),
            (27, "89853-earthy-elegance", "14701042", "ITMGV39428", "00:41:00", "01:05:03"),
            (27, "89935-curated-world-masterpieces", "14703979", "ITMGV41682", "00:34:00", "00:34:32"),
            (27, "89999-hobby-vault", "14691163", "ITMGT27005", "01:08:40", "01:27:28"),
            (27, "90129-timeless-charm", "14699571", "ITMGV78689", "02:22:20", "02:26:30"),
            (28, "90752-landmark-encore", "14688981", "ITMGV47543", "01:31:00", "01:31:12"),
            (31, "90298-literary-grand-tour-signed-first-editions-with-global-accoutrements",
             "14693972", "ITMGV18937", "02:31:00", "02:32:05"),
            (31, "90298-literary-grand-tour-signed-first-editions-with-global-accoutrements",
             "14693956", "ITMGV18935", "02:42:00", "02:42:37"),
            (30, "89791-fine-modern-art", "14704008", "ITMGV41672", "00:44:00", "00:44:32"),
        ):
            lot = source_lot(source="EBTH", auction_house="EBTH", source_lot_id=item, lot_number=number,
                             sale_url=f"https://www.ebth.com/sales/{sale}", lot_url=f"https://www.ebth.com/items/{item}-print",
                             event_at=datetime.fromisoformat(f"2026-12-{day}T{original}Z"))
            clock = published_lot_arrival(lot)
            self.assertTrue(clock["final_close"])
            self.assertEqual(clock["at"], f"2026-12-{day}T{closed}+00:00")
            lot.lot_number = "other"
            # This listing already had a verified 20-second slot before bidding extended.
            scheduled = lot.event_at.replace(second=20) if item == "14703979" else lot.event_at
            self.assertEqual(published_lot_arrival(lot)["at"], scheduled.isoformat())
            self.assertNotIn("final_close", published_lot_arrival(lot))
            lot.lot_number = number
            lot.event_at = lot.event_at.replace(second=57)
            self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())

    def test_pristine_soft_closes_use_the_scheduled_sale_and_item(self):
        for sale, item, day in (
            ("daily", "13701083", "2026-12-27"),
            ("classic", "13302875", "2026-12-31"),
            ("pop-culture", "13721403", "2027-01-02"),
            ("pop-culture", "10541542", "2027-01-02"),
            ("showcase", "13721144", "2027-01-02"),
            ("classic", "13739449", "2027-01-03"),
        ):
            lot = source_lot(source="Pristine Auction", auction_house="Pristine Auction", source_lot_id=item,
                             lot_number=item, sale_url=f"https://www.pristineauction.com/auction/type/{sale}",
                             lot_url=f"https://www.pristineauction.com/a{item}-print",
                             event_at=datetime.fromisoformat(f"{day}T03:00:00Z"))
            clock = published_lot_arrival(lot)
            self.assertEqual((clock["kind"], clock["at"]), ("scheduled_close", lot.event_at.isoformat()))
            lot.event_at = lot.event_at.replace(hour=4)
            self.assertIsNone(published_lot_arrival(lot))
            lot.event_at = lot.event_at.replace(hour=3)
            lot.source_lot_id = "123"
            self.assertIsNone(published_lot_arrival(lot))

    def test_timed_inventory_ids_never_add_minutes(self):
        for house, sale, item, number, url, at, expected, kind in (
            ("ArtBid", "https://artbid.pt/en/auction/5189/art-decoration", "272085",
             "15", "https://artbid.pt/en/lot/272085-cartaz-50-anos-de-carreira-de-amalia-rodrigues",
             "2027-01-06T23:07:00Z", "23:07:00", "published_closing"),
            ("EBTH", "https://www.ebth.com/sales/91052-artisan-wonders", "14706894",
             "ITMGV41702", "https://www.ebth.com/items/14706894-alexander-calder-color-lithograph-for-derriere-le-miroir-1973",
             "2027-01-07T00:33:00Z", "00:33:00", "published_closing"),
            ("Pristine Auction", "https://www.pristineauction.com/auction/type/daily", "13722618",
             "13722618", "https://www.pristineauction.com/a13722618-magic-johnson",
             "2026-12-26T03:00:00Z", "03:00:00", "scheduled_close"),
            ("Pristine Auction", "https://www.pristineauction.com/auction/type/fine-art", "13302709",
             "13302709", "https://www.pristineauction.com/a13302709-2-liberties",
             "2027-01-01T03:00:00Z", "03:00:00", "scheduled_close"),
            ("EBTH", "https://www.ebth.com/sales/91386-curated-modern", "14707357",
             "ITMGV76761", "https://www.ebth.com/items/14707357-after-picasso-offset-lithograph-bouquet-of-peace",
             "2027-01-03T01:18:00Z", "01:18:40", "published_closing"),
            ("EBTH", "https://www.ebth.com/sales/87928-killer-mod", "14701338",
             "ITMGV78021", "https://www.ebth.com/items/14701338-leroy-neiman",
             "2027-01-01T01:04:00Z", "01:04:40", "published_closing"),
            ("EBTH", "https://www.ebth.com/sales/90003-playtime-flashback", "14704413",
             "ITMGV76981", "https://www.ebth.com/items/14704413-isaac-stern-signed-carnegie-hall-print-1999",
             "2027-01-01T00:31:40Z", "00:31:40", "published_closing"),
            ("Bruun Rasmussen", "https://bruun-rasmussen.dk/m/auctions/1008754", "C4F411164B1B",
             "2652/4334", "https://bruun-rasmussen.dk/m/lots/C4F411164B1B",
             "2026-12-27T15:51:20Z", "15:51:20", "published_closing"),
        ):
            lot = source_lot(source=house, auction_house=house, source_lot_id=item, lot_number=number,
                             sale_url=sale, lot_url=url, event_at=datetime.fromisoformat(at))
            clock = published_lot_arrival(lot)
            self.assertEqual((clock["kind"], clock["at"][11:19]), (kind, expected))
            lot.event_at = lot.event_at.replace(day=2)
            self.assertIsNone(published_lot_arrival(lot))


def heritage_lot(**changes):
    return source_lot(**(dict(
        source_lot_id="35700126", auction_house="Heritage Auctions",
        event_at=datetime(2026, 11, 11, 16, 50, tzinfo=timezone.utc),
        lot_number="79087", sale_url="https://drouot.com/en/v/187633",
    ) | changes))


def zwaan_lot(**changes):
    return source_lot(**(dict(
        source="Invaluable", source_lot_id="207090363", auction_house="Veilinggebouw de Zwaan",
        event_at=datetime(2026, 11, 12, 9, tzinfo=timezone.utc),
        lot_number="6816", sale_url="",
        lot_url="https://www.invaluable.com/auction-lot/francisco-zuniga-1912-1998-6816-c-b76b923688",
    ) | changes))


def historia_lot(**changes):
    return source_lot(**(dict(
        source="Invaluable", source_lot_id="206926827", auction_house="Historia Auctionata",
        event_at=datetime(2026, 11, 11, 9, tzinfo=timezone.utc),
        lot_number="8016", sale_url="",
        lot_url="https://www.invaluable.com/auction-lot/james-rizzi-19502011-self-po-8016-c-a8376b68f2",
    ) | changes))


def dumouchelles_lot(**changes):
    return source_lot(**(dict(
        source="Invaluable", source_lot_id="207125720", auction_house="DuMouchelles",
        event_at=datetime(2026, 11, 13, 16, tzinfo=timezone.utc),
        lot_number="1172", sale_url="https://www.invaluable.com/catalog/ZEHO4544S4",
        lot_url="https://www.invaluable.com/auction-lot/walasse-ting-1172-c-bf4331f62a",
    ) | changes))


MILLEA_DAY_THREE_CATALOG = "https://www.invaluable.com/catalog/BM4DYMU7U9"
MILLEA_MIRO_LOTS = (
    {
        "lot_number": "3213",
        "source_lot_id": "207655234",
        "lot_url": "https://www.invaluable.com/auction-lot/joan-miro-signed-lithograph-1965-3213-c-5b44d55bea",
        "image_url": "https://image.invaluable.com/housePhotos/MilleaBros/88/822488/H2037-L6jST1pT98noaO.jpg",
    },
    {
        "lot_number": "3215",
        "source_lot_id": "207655236",
        "lot_url": "https://www.invaluable.com/auction-lot/joan-miro-signed-lithograph-in-colors-1965-3215-c-30e97685ae",
        "image_url": "https://image.invaluable.com/housePhotos/MilleaBros/88/822488/H2037-L0r9ovlGJlIJwG.jpg",
    },
)


def millea_day_three_lot(**changes):
    return source_lot(**(dict(
        source="Invaluable", auction_house="Millea Bros Ltd",
        event_at=datetime(2026, 12, 11, 15, tzinfo=timezone.utc),
        sale_title="", sale_url="", **MILLEA_MIRO_LOTS[0],
    ) | changes))


class RunningOrderTests(SimpleTestCase):
    def test_winter_invaluable_session_positions_and_house_paces(self):
        for house, catalog, start, pace, positions in (
            ("Henry's Auktionshaus", "NRUB81D5K4", "2026-12-30T13:00Z", 110,
             {"6300": 0, "6307": None, "6308": 7, "6399": 98}),
            ("Magna Art Auctions", "NN74X81SC2", "2026-12-30T16:00Z", 60,
             {"844": 0, "1099": None, "1100": 253, "1123": 276}),
            ("EJ'S Auction & Appraisal", "2GWOM27V0V", "2027-01-02T17:00Z", 60,
             {"3000": 0, "3333": 333, "3413": 413, "3415": 415}),
            ("Trillium Antique Prints & Rare Books", "B255IMPIIS", "2027-01-09T15:00Z", 60,
             {"7201": 0, "7202": 1, "7222": 21, "7320": 119}),
            ("Kaminski Auctions", "B68EUL3YQ6", "2027-01-09T16:00Z", 85,
             {"1": 0, "10": None, "11": 9, "216": 163, "401": 330}),
            ("Kaminski Auctions", "PBJQI96C4R", "2027-01-10T16:00Z", 85,
             {"501": 0, "502": 1, "538": None, "596": 90, "847": 340, "883": 370}),
            ("Direct Auction Galleries, Inc.", "ZGE8S6C9H2", "2027-01-09T17:00Z", 60,
             {"1": None, "4": None, "234": None, "553": None}),
            ("Amero Auctions", "X1LAQQ0MXE", "2027-01-10T16:00Z", 75,
             {"1": 0, "61A": 68, "149": 189, "150": None, "151": 190, "295": 360, "466": 536}),
            ("Lion and Unicorn", "D9VPNR01NX", "2027-01-03T17:00Z", 60, {"1": 0, "200": 199}),
            ("Lion and Unicorn", "IZAKE6RL9X", "2027-01-07T19:00Z", 60, {"1": 0, "93": 92, "508": None}),
            ("Lion and Unicorn", "VTIL219YJI", "2027-01-09T17:00Z", 60, {"1": 0, "297": 296, "618": 617}),
            ("Fine Estate Inc.", "6MZO1V29X2", "2027-01-10T19:00Z", 60, {"1": 0, "217": 216, "279": 278}),
            ("Akiba Galleries", "K3B5SSK8BZ", "2027-01-12T16:00Z", 60, {"1": 0, "15": 14, "542": 541}),
            ("Ararity Auctions", "S727S6WXCW", "2027-01-12T18:00Z", 60,
             {"1A": 0, "1E": 4, "2": 5, "4": None, "1440": 193, "1446A": 200, "5034": 268}),
            ("Meridian Auction Gallery", "P35A9NIPOS", "2027-01-12T18:00Z", 60,
             {"1": 0, "176": None, "177": 175, "220": 218, "303": 301}),
            ("Bill Hood & Sons Arts & Antiques Auctions", "OYTN616EO8", "2027-01-12T18:00Z", 60,
             {"1": 0, "7A": 7, "172": 185, "524": 587, "625": 691}),
            ("Andrew Jones Auctions", "EAGD7JZUX3", "2027-01-13T18:00Z", 60, {"1": 0, "77": 76, "347": 346}),
            ("Burchard Galleries Inc", "PD350WI6DU", "2027-01-17T17:00Z", 60,
             {"1001": None, "1080": None, "1095": None, "1096": None}),
            ("Cottone Auctions", "Q3KWMJBYMF", "2027-01-13T17:00Z", 80,
             {"1": 0, "48": 47, "77A": 77, "80A": 81, "81": 82, "149": 150, "160": 161, "379": 380}),
            ("Williamson Auction Gallery", "7Y6B4B0LKD", "2027-01-14T15:30Z", 60,
             {"1": 0, "181": 180, "491": 490, "580": None, "581": 579, "644": None, "646": 642, "700": 696}),
            ("Copake Auction Inc.", "XN2KONSLVV", "2027-02-12T15:00Z", 100,
             {"1": 0, "17A": 17, "498": 515, "680": 704}),
            ("Copake Auction Inc.", "U3NPFODR8L", "2027-02-13T15:00Z", 100,
             {"681": 0, "761A": 81, "1257": 579, "1340": 662}),
        ):
            for number, position in positions.items():
                with self.subTest(catalog=catalog, number=number):
                    lot = self.willow(number, auction_house=house, event_at=datetime.fromisoformat(start),
                                      sale_url=f"https://www.invaluable.com/catalog/{catalog}")
                    estimate = sale_arrival_estimate(lot)
                    if position is None:
                        self.assertEqual(estimate, {"kind": "unavailable"})
                    else:
                        self.assertEqual((estimate["first_lot"], estimate["preceding_lots"], estimate["lots_per_hour"]),
                                         (next(iter(positions)), position, pace))
                    lot.event_at += timedelta(days=1)
                    self.assertIsNone(sale_arrival_estimate(lot))

    def test_mytika_includes_113_and_counts_repeated_meigret_175_once(self):
        lot = source_lot(auction_house="Mytika", sale_url="https://drouot.com/en/v/188742",
                         source_lot_id="36466880", lot_url="https://drouot.com/en/l/36466880",
                         event_at=datetime(2027, 1, 1, 13, tzinfo=timezone.utc))
        for number in ("96", "332", "346"):
            lot.lot_number = number
            self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        for number, position in (("1", 0), ("97", 95), ("113", 111), ("117-1", 116),
                                 ("174", 171), ("175", 172), ("176", 173), ("255", 250),
                                 ("258", 253), ("298", 292), ("333", 326), ("345", 332)):
            lot.lot_number = number
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("1", position))
        lot.event_at = lot.event_at.replace(day=2)
        self.assertIsNone(sale_arrival_estimate(lot))

    def test_saint_val_skips_eight_withdrawals_and_counts_replacement_88_and_three_insertions(self):
        # https://www.gazette-drouot.com/en/lots/36649734-art-deco-style-ring-in-white---
        lot = source_lot(auction_house="Saint Val enchères", sale_url="https://drouot.com/en/v/189459",
                         source_lot_id="36628674", lot_url="https://drouot.com/en/l/36628674",
                         event_at=datetime(2027, 1, 1, 13, 10, tzinfo=timezone.utc))
        for number in ("64", "65", "72", "73", "74", "75", "120", "123"):
            lot.lot_number = number
            self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        for number, position in (("1", 0), ("66", 63), ("76", 69), ("88", 81), ("89", 82),
                                 ("121", 113), ("124", 115), ("190-2", 182), ("195-2", 188),
                                 ("250-2", 244), ("265", 259), ("313", 307), ("342", 336)):
            lot.lot_number = number
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("1", position))
        lot.event_at = lot.event_at.replace(day=2)
        self.assertIsNone(sale_arrival_estimate(lot))

    def test_meeting_art_restarts_each_session_and_counts_both_inserts(self):
        for catalog, day, positions in (
            ("190096", 10, {"101": 0, "175": 74}),
            ("190098", 16, {"201": 0, "266": 65}),
            ("190161", 23, {"401": 0, "418A": 18, "441A": 42, "467": 68, "485": 86}),
        ):
            for number, index in positions.items():
                row = source_lot(auction_house="Meeting Art", sale_url=f"https://drouot.com/en/v/{catalog}",
                                 source_lot_id="36567438", lot_url="https://drouot.com/en/l/36567438",
                                 lot_number=number, event_at=datetime(2027, 1, day, 13, tzinfo=timezone.utc))
                estimate = sale_arrival_estimate(row)
                self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), (next(iter(positions)), index))
                row.event_at = row.event_at.replace(day=17)
                self.assertIsNone(sale_arrival_estimate(row))

    def test_catalog_insertions_and_withdrawals_change_the_preceding_count(self):
        for house, catalog, start, positions in (
            ("Artemis Fine Arts", "6999ZHUEGE", "2026-12-28T16:00Z",
             {"1": 0, "38A": 40, "290": 358, "414": 489}),
            ("Danielle Elizabeth Antique & Estate Auctioneers", "OZTT5NCO4G", "2026-12-27T00:00Z",
             {"1": 0, "47A": 49, "142": 158, "308A": 343, "323A": 362, "361": 403, "364": 406,
              "380A": 423, "383A": 424, "384A": 426, "418": 466}),
            ("Amelia Auctions & Appraisals", "WJ0HWMYN4H", "2026-12-30T15:00Z",
             {"1": 0, "313": 307, "315": 308, "598": 594, "600": 595, "642": 637}),
            ("Ripley Auctions", "LL9RPOE8PO", "2026-12-30T20:00Z",
             {"1": 0, "89A": 89, "99": 99, "101": 100, "132": 131, "147A": 147, "212": 212}),
            ("Main Auction Galleries", "9I2U2P1GZY", "2027-01-17T17:00Z",
             {"1": 0, "71": 72, "71A": 73, "72": 74, "198": 203, "198A": 204, "208": 214,
              "279": 285, "280": 286, "287": 293, "292": 298}),
            ("Vero Beach Auction", "2XZXX3DMWN", "2027-01-09T16:00Z",
             {"1": 0, "218": 216, "219": 217, "220": 218, "299": 298, "370": 370}),
            ("Four Seasons Auction Gallery", "QWXGLQAM6A", "2027-01-10T18:00Z",
             {"1": 0, "38": 37, "40": 38, "131": 129, "133": 130, "270": 267, "373": 370}),
            ("EJ'S Auction & Appraisal", "G4Q4QODLPZ", "2027-01-02T17:00Z",
             {"1000": 0, "1010A": 11, "1010B": 12, "1183": 185, "1185": 187, "1201A": 204,
              "1201B": 205, "1201C": 206, "1201D": 207, "1202": 208, "1370": 376}),
            ("Charleston Estate Services Auctions & Appraisals", "ZZC8YBLO7J", "2027-01-03T17:00Z",
             {"1": 0, "146": 145, "148": 146, "162": 159, "215": 210, "268": 263, "311": 306}),
            ("Roland Auctions NY", "0DKTM1M203", "2027-01-09T15:00Z",
             {"1": 0, "231": 108, "358": 189, "601": 268, "629": 292, "677": 339, "726": 377}),
            ("Hess Fine Art", "NK6S29TI69", "2027-01-28T23:00Z",
             {"1000": 0, "1306": 55, "1332": 81, "1396": 117, "1474": 143}),
            ("Rivich Auction", "0QK12PIF5X", "2027-01-10T17:00Z",
             {"101": 0, "118B": 19, "342": 243, "344": 244, "417": 317, "430": 330}),
            ("Austin Auction Gallery", "EIZ3ITD5K9", "2027-01-15T16:00Z",
             {"1001": 0, "1143": 142, "1154": 153, "1367": 366, "1508": 507}),
            ("Austin Auction Gallery", "LO0Z7E3QQ5", "2027-01-16T16:00Z",
             {"2001": 0, "2205": 204, "2510": 509}),
            ("Austin Auction Gallery", "J4OQJ99DYM", "2027-01-17T16:00Z",
             {"3001": 0, "3079": 78, "3081": 80, "3516": 515, "3517": 516, "3525": 524}),
        ):
            for number, position in positions.items():
                row = self.willow(number, auction_house=house, event_at=datetime.fromisoformat(start),
                                  sale_url=f"https://www.invaluable.com/catalog/{catalog}")
                estimate = sale_arrival_estimate(row)
                self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), (next(iter(positions)), position))
                row.event_at = row.event_at.replace(hour=1)
                self.assertIsNone(sale_arrival_estimate(row))

    def test_schwab_january_house_order_and_separate_paces(self):
        lot = source_lot(auction_house="Auktionshaus Schwab", sale_url="https://drouot.com/en/v/189809",
                         source_lot_id="36501757", lot_url="https://drouot.com/en/l/36501757",
                         event_at=datetime(2027, 1, 5, 8, tzinfo=timezone.utc))
        for number, position in (("100188", 0), ("257304", 368), ("430494", 743), ("450198", 814),
                                 ("456486", 899), ("460092", 904), ("460306", 907), ("540110", 1088),
                                 ("530000", 1089), ("750422", 1877)):
            lot.lot_number = number
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"], estimate["lots_per_hour"]),
                             ("100188", position, 60))
        lot.event_at = lot.event_at.replace(day=9)
        self.assertIsNone(sale_arrival_estimate(lot))
        lot.auction_house = "Auktionshaus Schwab 2"
        lot.sale_url = "https://drouot.com/en/v/190191"
        lot.lot_number = "460414"
        estimate = sale_arrival_estimate(lot)
        self.assertEqual((estimate["first_lot"], estimate["preceding_lots"], estimate["lots_per_hour"]),
                         ("100014", 696, 120))

    def test_artflow_january_6_omits_42_before_the_dali_print(self):
        lot = source_lot(auction_house="Artflow Enchères", sale_url="https://drouot.com/en/v/189287",
                         source_lot_id="36349580", lot_url="https://drouot.com/en/l/36349580",
                         event_at=datetime(2027, 1, 6, 14, tzinfo=timezone.utc))
        for number, position in (("1", 0), ("34", 31), ("41", 38), ("43", 39), ("44", 40), ("171", 166)):
            lot.lot_number = number
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("1", position))
        lot.lot_number = "42"
        self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        lot.event_at += timedelta(days=1)
        self.assertIsNone(sale_arrival_estimate(lot))

    def test_metz_starts_at_one_and_skips_missing_numbers(self):
        lot = source_lot(auction_house="Martin et Associés (HDV Metz)", sale_url="https://drouot.com/en/v/190474",
                         source_lot_id="36635234", lot_url="https://drouot.com/en/l/36635234",
                         event_at=datetime(2027, 1, 24, 13, tzinfo=timezone.utc))
        for number, position in (("1", 0), ("2", 1), ("7", 6), ("56", 54), ("200", 179), ("376", 320)):
            lot.lot_number = number
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("1", position))
        lot.lot_number = "55"
        self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        lot.event_at = lot.event_at.replace(day=25)
        self.assertIsNone(sale_arrival_estimate(lot))

    def test_lots_road_pictures_begin_the_fourth_day(self):
        for number, position in (("1047", 0), ("1231", 184), ("1267", 220)):
            row = source_lot(auction_house="Lots Road", sale_url="https://drouot.com/en/v/190439",
                             source_lot_id="36627648", lot_url="https://drouot.com/en/l/36627648",
                             lot_number=number, event_at=datetime.fromisoformat("2027-01-14T11:00Z"))
            estimate = sale_arrival_estimate(row)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("1047", position))
            row.event_at = row.event_at.replace(day=13)
            self.assertIsNone(sale_arrival_estimate(row))

    def test_online_drouot_uses_each_lots_own_published_deadline(self):
        for house, catalog, item, number, clock in (
            ("Richard Bedot Auction", "190391", "36609206", "5", "2027-01-03T19:02:30Z"),
            ("Richard Bedot Auction", "190391", "36609406", "205", "2027-01-03T20:42:30Z"),
            ("Minerve Enchères", "190451", "36630181", "220", "2027-01-04T20:50Z"),
            ("Artesia", "190457", "36629289", "240", "2027-01-05T15:00Z"),
            ("Sophie Renard", "190399", "36628844", "167", "2027-01-05T20:23:30Z"),
            ("Lazuli Encheres", "190471", "36633988", "1", "2027-01-06T13:00Z"),
            ("Lazuli Encheres", "190471", "36634435", "446", "2027-01-06T16:44Z"),
            ("Lazuli Encheres", "190471", "36634436", "447", "2027-01-06T16:44:30Z"),
            ("Lazuli Encheres", "190471", "36634437", "448", "2027-01-06T16:45Z"),
            ("Pastor Maison de Ventes", "190460", "36630996", "410", "2027-01-10T20:55Z"),
            ("Haynault Maison de Ventes aux Enchères", "190422", "36622448", "1222", "2027-01-24T18:47:30Z"),
            ("Haynault Maison de Ventes aux Enchères", "190422", "36622451", "1225", "2027-01-24T18:49Z"),
        ):
            row = source_lot(auction_house=house, sale_url=f"https://drouot.com/en/v/{catalog}",
                             source_lot_id=item, lot_url=f"https://drouot.com/en/l/{item}",
                             lot_number=number, event_at=datetime.fromisoformat(clock))
            self.assertEqual(published_lot_arrival(row)["at"], row.event_at.isoformat())
            self.assertIsNone(sale_arrival_estimate(row))
            row.event_at = row.event_at.replace(day=11)
            self.assertIsNone(published_lot_arrival(row))

    def test_january_12_prints_and_design_have_separate_clocks_and_a_published_pace(self):
        for house, catalog, hour, later in (
            ("Los Angeles Modern Auctions", "8FMMHD5BBT", 18, 266),
            ("Wright", "ZV8DSG7YCF", 17, 309),
        ):
            for number in (100, later):
                row = self.willow(str(number), auction_house=house,
                                  event_at=datetime(2027, 1, 12, hour, tzinfo=timezone.utc),
                                  sale_url=f"https://www.invaluable.com/catalog/{catalog}")
                estimate = sale_arrival_estimate(row)
                self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("100", number - 100))
                self.assertEqual((estimate["min_lots_per_hour"], estimate["max_lots_per_hour"]), (60, 70))
                row.event_at = row.event_at.replace(hour=17 if hour == 18 else 18)
                self.assertIsNone(sale_arrival_estimate(row))

    def test_potomack_timed_lots_skip_number_21(self):
        for number, hour, minute in (("1", 15, 0), ("22", 15, 20), ("72", 16, 10), ("73", 16, 11)):
            row = self.willow(number, auction_house="Potomack Company",
                              event_at=datetime(2027, 1, 26, hour, minute, tzinfo=timezone.utc),
                              sale_url="https://www.invaluable.com/catalog/WSCAH77A7V")
            self.assertEqual(published_lot_arrival(row)["at"], row.event_at.isoformat())
            self.assertIsNone(sale_arrival_estimate(row))

    def test_potomack_257a_changes_only_the_old_rackham_deadline(self):
        lot = self.willow("357", auction_house="Potomack Company", source_lot_id="208310761",
                          event_at=datetime(2027, 1, 26, 20, 53, tzinfo=timezone.utc),
                          sale_url="https://www.invaluable.com/catalog/WSCAH77A7V")
        self.assertEqual(published_lot_arrival(lot)["at"], "2027-01-26T20:54:00+00:00")
        self.assertEqual(lot.event_at.minute, 53)
        for minute in (54, 57):
            lot.event_at = lot.event_at.replace(minute=minute)
            self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())
        lot.source_lot_id = "208310762"
        lot.event_at = lot.event_at.replace(minute=53)
        self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())

    def test_catalog_positions_include_insertions_and_honor_the_new_session(self):
        for number, index in (("1", 0), ("8A", 8), ("9", 9), ("204", 222), ("265", 284)):
            row = self.willow(number, auction_house="White's Auctions",
                              event_at=datetime(2027, 1, 10, 16, tzinfo=timezone.utc),
                              sale_url="https://www.invaluable.com/catalog/10O6P1DOKQ")
            self.assertEqual(sale_arrival_estimate(row)["preceding_lots"], index)
        for number, index in (("1", 0), ("120", 119), ("142", 140), ("315A", 314)):
            row = source_lot(source="Doyle", auction_house="Doyle", lot_number=number,
                             sale_url="https://doyle.com/auction/search?au=9281",
                             event_at=datetime(2027, 1, 13, 15, tzinfo=timezone.utc))
            self.assertEqual(sale_arrival_estimate(row)["preceding_lots"], index)
            row.sale_url += "0"
            self.assertIsNone(sale_arrival_estimate(row))

    def test_giraudeau_afternoon_restarts_at_131_without_changing_the_listing(self):
        for number, opening, index, hour in (("130", "1", 129, 9), ("131", "131", 0, 13),
                                             ("141", "131", 10, 13), ("164", "131", 33, 13)):
            row = source_lot(auction_house="Hôtel des ventes Giraudeau", lot_number=number,
                             sale_url="https://drouot.com/en/v/187686", lot_url="https://drouot.com/en/l/35448391",
                             event_at=datetime(2027, 1, 13, 9, 30, tzinfo=timezone.utc))
            result = sale_arrival_estimate(row)
            self.assertEqual((result["first_lot"], result["preceding_lots"]), (opening, index))
            self.assertEqual(datetime.fromisoformat(result["session_start_at"]).hour, hour)
            self.assertEqual(row.event_at.hour, 9)
            row.sale_url = "https://drouot.com/en/v/189878"
            self.assertIsNone(sale_arrival_estimate(row))

    def test_hannams_general_sale_starts_with_6000_on_day_five(self):
        sale = ("https://www.easyliveauction.com/catalogue/30d3e9373825d7faf3989a782288fc37/"
                "0af8d24542e81eb9357e7ef448a6646f/fine-antiques-oriental-works-of-art-auction")
        for number, index in (("6000", 0), ("6001", 1), ("6957", 957)):
            row = source_lot(source="Easy Live Auction", auction_house="Hannam's Auctioneers",
                             event_at=datetime(2027, 1, 8, 9, 30, tzinfo=timezone.utc), lot_number=number, sale_url=sale)
            self.assertEqual(sale_arrival_estimate(row)["preceding_lots"], index)
            row.event_at = row.event_at.replace(day=7)
            self.assertIsNone(sale_arrival_estimate(row))

    def test_trillium_starts_at_7001_and_hannams_restarts_on_day_two(self):
        for number, index in (("7001", 0), ("7002", 1), ("7024", 23)):
            lot = self.willow(number, auction_house="Trillium Antique Prints & Rare Books",
                              event_at=datetime(2027, 1, 2, 15, tzinfo=timezone.utc),
                              sale_url="https://www.invaluable.com/catalog/E93O6GXXQQ")
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("7001", index))
        for day, catalog, number, first, index in (
            (4, "190139", "1", "1", 0), (4, "190139", "149", "1", 149),
            (4, "190139", "151", "1", 150), (4, "190139", "950", "1", 950),
            (5, "190142", "1000", "1000", 0),
            (5, "190142", "1030", "1000", 30), (5, "190142", "1919", "1000", 920),
        ):
            lot = source_lot(auction_house="Hannam's Auctioneers", lot_number=number,
                             event_at=datetime(2027, 1, day, 9, 30, tzinfo=timezone.utc),
                             sale_url=f"https://drouot.com/en/v/{catalog}", lot_url="https://drouot.com/en/l/35448391")
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), (first, index))

    def willow(self, number, **changes):
        return source_lot(**(dict(
            source="Invaluable", auction_house="Willow Auction House", lot_number=number,
            event_at=datetime(2027, 1, 13, 16, tzinfo=timezone.utc),
            sale_url="https://www.invaluable.com/catalog/OQF8UP8P3C",
            lot_url=f"https://www.invaluable.com/auction-lot/print-{number}-c-a55efd0d61",
        ) | changes))

    def test_opening_insert_and_separate_session(self):
        for number, position in (("500", 0), ("501", 1), ("537A", 38), ("538", 39)):
            lot = self.willow(number)
            estimate = sale_arrival_estimate(lot)
            self.assertEqual(estimate["preceding_lots"], position)
            self.assertEqual(estimate["first_lot"], "500")
            self.assertEqual(estimate["session_start_at"], lot.event_at.isoformat())
            self.assertIsNone(published_lot_arrival(lot))
        self.assertEqual(sale_arrival_estimate(self.willow("537B")), {"kind": "unavailable"})
        self.assertIsNone(sale_arrival_estimate(self.willow("538", sale_url="https://www.invaluable.com/catalog/JXAESS2ZIW")))
        self.assertIsNone(sale_arrival_estimate(self.willow("538", event_at=datetime(2027, 1, 12, 16, tzinfo=timezone.utc))))
        self.assertIsNone(sale_arrival_estimate(self.willow("538", lot_url="https://example.org/")))

    def test_collective_hudson_reports_first_close_without_an_individual_deadline(self):
        listed = datetime(2027, 1, 10, 15, tzinfo=timezone.utc)
        for number in (1, 32, 256, 459, 460):
            item = str(36584347 + number)
            lot = source_lot(auction_house="COLLECTive Hudson", event_at=listed, lot_number=str(number),
                             sale_url="https://drouot.com/en/v/190203", source_lot_id=item,
                             lot_url=f"https://drouot.com/en/l/{item}")
            schedule = published_lot_arrival(lot)
            self.assertEqual(schedule, {
                "kind": "closing_start", "at": "2027-01-10T16:00:00+00:00", "lot_number": str(number),
                "source_url": "https://timed.collectivehudson.com/#new-year-sale",
            })
            self.assertIsNone(sale_arrival_estimate(lot))
            self.assertEqual(lot.event_at, listed)
            lot.event_at = listed.replace(hour=16)
            self.assertEqual(published_lot_arrival(lot), schedule)
        lot.event_at = listed.replace(day=11)
        self.assertIsNone(published_lot_arrival(lot))
        lot.event_at = listed
        lot.sale_url = "https://drouot.com/en/v/190204"
        self.assertIsNone(published_lot_arrival(lot))

    def test_rhoswens_counts_the_extended_rug_block_before_the_prints(self):
        lot = source_lot(auction_house="Rhoswens", sale_url="https://drouot.com/en/v/189179",
                         event_at=datetime(2027, 1, 17, 18, tzinfo=timezone.utc))
        lot.lot_url = f"https://drouot.com/en/l/{lot.source_lot_id}"
        for number, position in (
            ("100", 0), ("154", 54), ("170", 69), ("274", 173), ("276", 174),
            ("284", 182), ("286", 183), ("301", 198), ("460", 281), ("464", 285), ("466", 286),
            ("473", 293), ("474", 294), ("487", 307), ("488", 308), ("494", 314), ("500", 315),
            ("536", 340), ("550", 354),
        ):
            lot.lot_number = number
            estimate = sale_arrival_estimate(lot)
            self.assertEqual((estimate["first_lot"], estimate["preceding_lots"]), ("100", position))
            self.assertTrue(estimate["source_url"].endswith("the-winter-fine-art-rugs-auction-26016"))
        for number in ("275", "285", "465", "533"):
            lot.lot_number = number
            self.assertEqual(sale_arrival_estimate(lot), {"kind": "unavailable"})
        lot.lot_number = "550"
        lot.event_at = lot.event_at.replace(day=18)
        self.assertIsNone(sale_arrival_estimate(lot))

    def test_drouot_current_slot_does_not_assign_time_to_old_listing(self):
        lot = source_lot(auction_house="Rhoswens", lot_number="162", source_lot_id="36529429",
                         sale_url="https://drouot.com/en/v/189179", lot_url="https://drouot.com/en/l/36529429",
                         event_at=datetime(2027, 1, 17, 18, tzinfo=timezone.utc))
        for number, current, old, position in (
            ("161", "36636141", "36316384", 61), ("162", "36529429", "36316385", 62),
        ):
            lot.lot_number = number
            lot.source_lot_id, lot.lot_url = current, f"https://drouot.com/en/l/{current}"
            self.assertEqual(sale_arrival_estimate(lot)["preceding_lots"], position)
            lot.source_lot_id, lot.lot_url = old, f"https://drouot.com/en/l/{old}"
            self.assertEqual(sale_arrival_estimate(lot)["kind"], "unavailable")

    def test_cuxhaven_overseas_calls_use_the_individual_timetable(self):
        house = "Auktionshalle Cuxhaven"
        sale = "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html"
        for number, minute in (("15501", 34), ("15511", 38)):
            start = datetime(2026, 12, 30, 11, minute, tzinfo=timezone.utc)
            lot = source_lot(source=house, auction_house=house, lot_number=number, sale_url=sale, event_at=start)
            self.assertEqual(published_lot_arrival(lot), {
                "kind": "house_call", "at": start.isoformat(), "lot_number": number, "source_url": sale,
            })
            lot.event_at = start.replace(day=29)
            self.assertIsNone(published_lot_arrival(lot))
            lot.event_at, lot.sale_url = start, sale.replace("block-145", "block-146")
            self.assertIsNone(published_lot_arrival(lot))

    def test_rossini_withdrawn_timed_listing_does_not_supply_a_close(self):
        lot = source_lot(auction_house="Rossini", lot_number="340", source_lot_id="36600116",
                         sale_url="https://drouot.com/en/v/186916", lot_url="https://drouot.com/en/l/36600116",
                         event_at=datetime(2027, 1, 20, 15, 50, tzinfo=timezone.utc))
        self.assertEqual(published_lot_arrival(lot), {"kind": "unavailable"})
        lot.source_lot_id, lot.lot_url = "36600117", "https://drouot.com/en/l/36600117"
        self.assertEqual(published_lot_arrival(lot)["at"], lot.event_at.isoformat())

    def test_auctioneer_close_is_computed_from_first_close_only(self):
        for minute, second in ((0, 0), (4, 10)):
            lot = self.willow("11", auction_house="Forum Auctions - UK",
                              event_at=datetime(2027, 1, 13, 12, minute, second, tzinfo=timezone.utc),
                              sale_url="https://www.invaluable.com/catalog/PI55DUFU8C")
            self.assertEqual(published_lot_arrival(lot)["at"], "2027-01-13T12:04:10+00:00")
            self.assertIsNone(sale_arrival_estimate(lot))
            self.assertEqual(lot.event_at.minute, minute)

    def test_case_restarts_on_sunday_with_its_own_pace(self):
        lot = source_lot(auction_house="Case Auctions", lot_number="726", source_lot_id="12345678",
                         sale_url="https://drouot.com/en/v/190084", lot_url="https://drouot.com/en/l/12345678",
                         event_at=datetime(2027, 1, 31, 15, tzinfo=timezone.utc))
        estimate = sale_arrival_estimate(lot)
        self.assertEqual(estimate["preceding_lots"], 0)
        self.assertEqual((estimate["min_lots_per_hour"], estimate["max_lots_per_hour"]), (80, 100))
        lot.sale_url = "https://drouot.com/en/v/190083"
        self.assertIsNone(sale_arrival_estimate(lot))


class HessJubileeTests(TestCase):
    def test_only_original_matching_lots_move_and_cached_refresh_cannot_undo_the_move(self):
        from importlib import import_module
        from django.apps import apps
        from django.db import connection
        from . import calendar_hess_jubilee as jubilee
        from .calendar_sales import calendar_event_at

        migration = import_module("secondstateapp.migrations.0068_reschedule_hess_january_jubilee")
        fields = dict(source="Invaluable", source_lot_id="208175649", auction_house="Hess Fine Art",
                      event_at=jubilee.ORIGINAL, sale_url=jubilee.CATALOG, lot_number="1396", is_all_day=False,
                      lot_url="https://www.invaluable.com/auction-lot/blue-dog-1396-c-a4e8ee7c88")
        lot = watch_lot(**fields, artprice_url="https://www.artprice.com/artist/1", won_by_us=True)
        other = watch_lot(**{**fields, "source_lot_id": "208175619", "lot_number": "1306"})
        original = type(lot).objects.values().get(pk=lot.pk)
        for _ in range(2):
            migration.reschedule(apps, SimpleNamespace(connection=connection))
        self.assertEqual(type(lot).objects.values().get(pk=lot.pk), {**original, "event_at": jubilee.RESCHEDULED})
        other.refresh_from_db()
        self.assertEqual(other.event_at, jubilee.ORIGINAL)
        lot.refresh_from_db()
        card = _lot_json(lot, CALENDAR_ZONE)
        self.assertEqual(card["calendar_day"], "2027-01-28")
        self.assertEqual(card["arrival_estimate"]["preceding_lots"], 117)
        self.assertEqual(calendar_event_at(**fields), jubilee.RESCHEDULED)
        for changes in ({"source": "Drouot"}, {"lot_number": "1397"}, {"is_all_day": True},
                        {"lot_url": ""}, {"sale_url": jubilee.CATALOG + "0"},
                        {"event_at": datetime(2027, 1, 21, 22, tzinfo=timezone.utc)}):
            incoming = {**fields, **changes}
            self.assertEqual(calendar_event_at(**incoming), incoming["event_at"])



class December15ArrivalTests(TestCase):
    def test_moran_provider_time_is_already_offset(self):
        lot = watch_lot(
            auction_house="John Moran Auctioneers", sale_title="", sale_url="", lot_number="2061",
            event_at=datetime(2026, 12, 15, 19, tzinfo=timezone.utc), source_lot_id="207830095",
            lot_url="https://www.invaluable.com/auction-lot/george-rodrigue-1944-2013-second-line-white-circa-1994-2061-c-dcaf55d402",
            image_url="https://image.invaluable.com/housePhotos/johnmoran/71/823371/H0045-LKKgz0qHnTASyB.JPG",
        )
        lot.refresh_from_db()
        payload = _lot_json(lot, CALENDAR_ZONE)
        self.assertEqual(payload["event_at"], "2026-12-15T19:00:00+00:00")
        self.assertEqual(payload["time"], "10:00 AM")
        self.assertEqual(payload["arrival_estimate"]["minutes"], 60)
        self.assertIn("61 of 416", payload["arrival_estimate"]["basis"])
        self.assertNotIn("arrival_schedule", payload)
        for changes in [
            {"sale_url": "https://www.invaluable.com/catalog/UU579A03QJ"},
            {"image_url": lot.image_url.replace("823371", "823372")},
            {"event_at": lot.event_at.replace(day=16)}, {"lot_number": "2062"},
            {"source": "Drouot"}, {"is_all_day": True},
        ]:
            with self.subTest(changes=changes):
                self.assertIsNone(sale_arrival_estimate(source_lot(**(vars(lot) | changes))))
        for number, minutes in [("2001", 0), ("2416", 415), ("2000", None)]:
            row = source_lot(**(vars(lot) | {"lot_number": number, "event_at": lot.event_at.replace(hour=18),
                                            "lot_url": lot.lot_url.replace("-2061-", f"-{number}-")}))
            self.assertEqual((sale_arrival_estimate(row) or {}).get("minutes"), minutes)

    def test_published_catalog_order_counts_insertions_and_skips(self):
        for house, catalog, hour, minute, positions in [
            ("Colasanti Casa d'Aste", "189414", 9, 30, {"141": 140}),
            ("Gregory's Casa d'Aste", "189275", 14, 0, {"14": 13, "17": 16}),
            ("Crait + Müller", "182425", 12, 30, {"148": 148}),
            ("Vermot et Associés", "181430", 13, 0, {"212": 197}),
            ("Mirabaud - Mercier", "189612", 13, 0, {"241": 246, "244": 249}),
            ("Pasarel", "189716", 17, 0, {"54": 53, "110": 108}),
            ("Subastas Segre", "189419", 16, 0, {"624": 417, "625": 418}),
        ]:
            for number, minutes in positions.items():
                with self.subTest(house=house, number=number):
                    lot = source_lot(auction_house=house, lot_number=number,
                                     event_at=datetime(2026, 12, 15, hour, minute, tzinfo=timezone.utc),
                                     sale_url=f"https://drouot.com/en/v/{catalog}",
                                     lot_url="https://drouot.com/en/l/35448391")
                    self.assertEqual(sale_arrival_estimate(lot)["minutes"], minutes)
                    lot.sale_url += "9"
                    self.assertIsNone(sale_arrival_estimate(lot))

    def test_leonard_individual_time_and_clarks_duration(self):
        for house, prefix, hour, number, offset in [
            ("Leonard Auction", "LeonardAuction/53/823353/H21444", 16, "148", 49),
            ("Clark's Fine Art & Auctioneers Inc.", "Cierlak/30/823830/H0344", 19, "112", 146),
        ]:
            lot = source_lot(auction_house=house, source="Invaluable", sale_url="", lot_number=number,
                             event_at=datetime(2026, 12, 15, hour, tzinfo=timezone.utc),
                             image_url=f"https://image.invaluable.com/housePhotos/{prefix}-example.jpg",
                             lot_url=f"https://www.invaluable.com/auction-lot/art-{number}-c-123456abcd")
            estimate = sale_arrival_estimate(lot)
            self.assertEqual(estimate["minutes"], offset)
            if house == "Leonard Auction":
                self.assertTrue(estimate["source_url"].endswith("/lot-148-alexander-calder/"))

    def test_kanerz_closing_is_lot_specific(self):
        lot = source_lot(auction_house="Kanerz Art Luxembourg", source_lot_id="36436611", lot_number="398",
                         event_at=datetime(2026, 12, 15, 16, 19, tzinfo=timezone.utc),
                         sale_url="https://drouot.com/en/v/188675", lot_url="https://drouot.com/en/l/36436611")
        self.assertIsNone(sale_arrival_estimate(lot))
        self.assertEqual(published_lot_arrival(lot), {"kind": "published_closing", "source_url": lot.lot_url,
                                                      "at": "2026-12-15T16:19:00+00:00"})
        for changes in [{"lot_number": "397"}, {"event_at": lot.event_at.replace(second=30)},
                        {"sale_url": "https://drouot.com/en/v/188676"}, {"source_lot_id": "36436612"}]:
            self.assertIsNone(published_lot_arrival(source_lot(**(vars(lot) | changes))))


class ClarsDecemberGalleryTests(SimpleTestCase):
    def lot(self, number="7241", **changes):
        return source_lot(**(dict(
            source="Invaluable", auction_house="Clars Auctions", lot_number=number,
            event_at=datetime(2026, 12, 18, 17, 30, tzinfo=timezone.utc),
            sale_url="https://www.invaluable.com/catalog/Y8ZYNEMTZL",
            lot_url=f"https://www.invaluable.com/auction-lot/print-{number.lower()}-c-379ca4d0bb",
            image_url="https://image.invaluable.com/housePhotos/clars/70/824070/H0054-L8eBmeLokrAqrL.jpg",
        ) | changes))

    def test_gallery_lots_with_and_without_sale_links_count_from_7000(self):
        for number in ("7000", "7232A", "7241", "7242", "7255B", "7257", "7709"):
            for lot in (self.lot(number, image_url=""), self.lot(number, sale_url="")):
                with self.subTest(number=number, sale=lot.sale_url):
                    self.assertEqual(sale_numbering_baseline(lot), 7000)
                    self.assertIsNone(sale_arrival_estimate(lot))
                    self.assertIsNone(published_lot_arrival(lot))

    def test_requires_the_gallery_session_and_catalog_identity(self):
        for changes in (
            dict(event_at=datetime(2026, 12, 19, 17, 30, tzinfo=timezone.utc)),
            dict(auction_house="Other Auctions"), dict(source="Drouot"), dict(is_all_day=True),
            dict(number="6999"), dict(number="7241-42"), dict(number="9081"),
            dict(sale_url="https://www.invaluable.com/catalog/C2QRGQTXV3"),
            dict(sale_url="", image_url=""),
            dict(sale_url="", image_url=self.lot().image_url.replace("70/824070", "71/824071")),
            dict(sale_url="", lot_url=self.lot("7242").lot_url),
            dict(number="7232A", sale_url="", lot_url=self.lot("7232").lot_url),
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(sale_numbering_baseline(self.lot(**changes)))


class ClarsNovemberGalleryTests(SimpleTestCase):
    def lot(self, number, **changes):
        return source_lot(**(dict(source="Invaluable", auction_house="Clars Auctions",
            event_at=datetime(2026, 11, 20, 17, 30, tzinfo=timezone.utc),
            sale_url="", lot_number=number) | changes))

    def test_catalog_order_includes_lettered_lots_and_skips_omitted_numbers(self):
        for number, preceding in (("4000", 0), ("4008A", 9), ("4180", 187),
                                  ("4207", 214), ("4207A", 215), ("4207B", 216),
                                  ("4212", 221), ("4673", 673)):
            with self.subTest(number=number):
                estimate = sale_arrival_estimate(self.lot(number))
                self.assertEqual(estimate["preceding_lots"], preceding)
                self.assertEqual(estimate["session_start_at"], "2026-11-20T17:30:00+00:00")
                self.assertEqual((estimate["min_lots_per_hour"], estimate["max_lots_per_hour"]), (80, 120))

    def test_baseline_and_pace_belong_only_to_this_session_and_catalog(self):
        for number in ("3999", "4674", "4302", "4008B", "4180A", "4207C"):
            self.assertIsNone(sale_arrival_estimate(self.lot(number)))
        for changes in ({"auction_house": "Another House"}, {"is_all_day": True},
                        {"sale_title": "November Warehouse Auction"},
                        {"event_at": datetime(2026, 11, 21, 17, 30, tzinfo=timezone.utc)}):
            self.assertIsNone(sale_arrival_estimate(self.lot("4180", **changes)))


class MilleaDecemberSelectArrivalTests(SimpleTestCase):
    def expected_estimate(self, preceding_lots):
        return {
            "kind": "published_pace_range",
            "session_start_at": "2026-12-11T15:00:00+00:00",
            "first_lot": 3001,
            "last_lot": 3306,
            "preceding_lots": preceding_lots,
            "min_lots_per_hour": 60,
            "max_lots_per_hour": 70,
            "source_url": "https://www.milleabros.com/faq/",
        }

    def test_catalog_link_supplies_contiguous_session_positions_with_or_without_photo(self):
        for number in ("3001", "3121", "3213", "3214", "3215", "3306"):
            for image_url in ("", MILLEA_MIRO_LOTS[0]["image_url"]):
                with self.subTest(number=number, has_photo=bool(image_url)):
                    lot = millea_day_three_lot(
                        lot_number=number, sale_url=MILLEA_DAY_THREE_CATALOG,
                        image_url=image_url, lot_url="",
                    )
                    self.assertEqual(sale_arrival_estimate(lot), self.expected_estimate(int(number) - 3001))

    def test_miro_lots_infer_day_three_from_their_actual_lot_and_image_links(self):
        for observed, preceding in zip(MILLEA_MIRO_LOTS, (212, 214)):
            with self.subTest(number=observed["lot_number"]):
                lot = millea_day_three_lot(**observed)
                fields_before = vars(lot).copy()
                self.assertEqual(sale_arrival_estimate(lot), self.expected_estimate(preceding))
                self.assertEqual(vars(lot), fields_before)

    def test_rejects_other_catalogs_dates_and_nonstandard_lot_numbers(self):
        for changes in (
            {"sale_url": "https://www.invaluable.com/catalog/4J9ZUO6XMP"},
            {"sale_url": "https://www.invaluable.com/catalog/Q9DONU9QVT"},
            {"sale_url": "https://www.invaluable.com/catalog/BM4DYMU7U90"},
            {"event_at": datetime(2026, 12, 10, 15, tzinfo=timezone.utc)},
            {"event_at": datetime(2026, 12, 12, 15, tzinfo=timezone.utc)},
            {"is_all_day": True}, {"auction_house": "Another House"}, {"source": "Drouot"},
            {"lot_number": "3000"}, {"lot_number": "3307"},
            {"lot_number": "3213A"}, {"lot_number": "3215B"}, {"lot_number": "3213/1"},
        ):
            with self.subTest(changes=changes):
                fields = {"sale_url": MILLEA_DAY_THREE_CATALOG} | changes
                self.assertIsNone(sale_arrival_estimate(millea_day_three_lot(**fields)))

    def test_missing_catalog_requires_matching_photo_directory_and_lot_link(self):
        photo = MILLEA_MIRO_LOTS[0]["image_url"]
        for changes in (
            {"image_url": ""}, {"image_url": photo.replace("822488", "822487")},
            {"lot_url": ""}, {"lot_url": MILLEA_MIRO_LOTS[1]["lot_url"]},
            {"lot_url": "https://example.org/auction-lot/joan-miro-signed-lithograph-1965-3213-c-5b44d55bea"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(sale_arrival_estimate(millea_day_three_lot(**changes)))


class DuMouchellesNumberingBaselineTests(SimpleTestCase):
    def test_this_sale_uses_the_user_supplied_1000_baseline_without_changing_source_time(self):
        for number in ("1000", "1172", "1173", " 01172A "):
            with self.subTest(number=number):
                lot = dumouchelles_lot(lot_number=number)
                before = vars(lot).copy()
                self.assertEqual(sale_numbering_baseline(lot), 1000)
                self.assertIsNone(sale_arrival_estimate(lot))
                self.assertIsNone(published_lot_arrival(lot))
                self.assertEqual(vars(lot), before)

    def test_catalogue_identity_accepts_the_saved_filter_url_and_house_case(self):
        for url in (
            "https://www.invaluable.com/catalog/ZEHO4544S4",
            "https://invaluable.com/catalog/ZEHO4544S4/",
            "https://www.invaluable.com/catalog/ZEHO4544S4?Fine%20Art=Prints&size=192",
        ):
            with self.subTest(url=url):
                self.assertEqual(sale_numbering_baseline(dumouchelles_lot(
                    sale_url=url, auction_house="  DUMOUCHELLES  ",
                    event_at=datetime(2026, 11, 13, 11, tzinfo=ZoneInfo("America/New_York")),
                )), 1000)

    def test_unrelated_sales_and_unknown_times_keep_their_existing_behavior(self):
        for changes in (
            {"source": "Drouot"}, {"source": "Other"},
            {"auction_house": "DuMouchelles affiliate"}, {"auction_house": "Other House"},
            {"event_at": datetime(2026, 11, 12, 16, tzinfo=timezone.utc)},
            {"event_at": datetime(2026, 11, 14, 16, tzinfo=timezone.utc)},
            {"event_at": datetime(2027, 11, 13, 16, tzinfo=timezone.utc)},
            {"event_at": datetime(2026, 11, 13, 16)},
            {"event_at": None}, {"is_all_day": True},
            {"sale_url": "https://www.invaluable.com/catalog/OTHER"},
            {"sale_url": "https://www.invaluable.com/catalog/ZEHO4544S40"},
            {"sale_url": "https://www.invaluable.com/catalog/ZEHO4544S4/extra"},
            {"sale_url": "http://www.invaluable.com/catalog/ZEHO4544S4"},
            {"sale_url": "https://www.invaluable.com.evil.test/catalog/ZEHO4544S4"},
            {"sale_url": "https://user@www.invaluable.com/catalog/ZEHO4544S4"},
            {"sale_url": "https://www.invaluable.com:443/catalog/ZEHO4544S4"},
            {"sale_url": "https://[invalid"},
            {"lot_number": "999"}, {"lot_number": ""}, {"lot_number": "TBA"},
            {"lot_number": "1172/1"}, {"lot_number": "1172-1173"}, {"lot_number": "1172.5"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(sale_numbering_baseline(dumouchelles_lot(**changes)))

    def test_missing_sale_url_requires_the_verified_provider_id_number_and_link_together(self):
        lot = dumouchelles_lot(sale_url="")
        self.assertEqual(sale_numbering_baseline(lot), 1000)
        for changes in (
            {"source_lot_id": "unknown"}, {"lot_number": "1173"}, {"lot_url": ""},
            {"lot_url": "https://www.invaluable.com/auction-lot/walasse-ting-1172-c-wrong"},
            {"lot_url": "https://www.invaluable.com/auction-lot/walasse-ting-1173-c-bf4331f62a"},
            {"lot_url": "http://www.invaluable.com/auction-lot/walasse-ting-1172-c-bf4331f62a"},
            {"lot_url": "https://www.invaluable.com.evil.test/auction-lot/walasse-ting-1172-c-bf4331f62a"},
            {"lot_url": "https://user@www.invaluable.com/auction-lot/walasse-ting-1172-c-bf4331f62a"},
            {"lot_url": "https://www.invaluable.com:443/auction-lot/walasse-ting-1172-c-bf4331f62a"},
            {"lot_url": "https://[invalid"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(sale_numbering_baseline(dumouchelles_lot(sale_url="", **changes)))


class PublishedSessionNumberingTests(SimpleTestCase):
    def test_each_provider_uses_the_first_lot_of_the_known_session(self):
        sessions = (
            ("Kruso Art", "2026-11-25T15:00:00Z", 201, 278, "188068", "ArtRite/41/822741"),
            ("Karl & Faber", "2026-12-04T10:00:00Z", 600, 734, "187125", "Karl-Faber/34/821434"),
            ("Karl & Faber", "2026-12-04T13:00:00Z", 800, 879, "188024", "Karl-Faber/35/821435"),
            ("Lempertz", "2026-12-05T10:00:00Z", 100, 317, "187112", "Lempertz/82/821482"),
            ("Lempertz", "2026-12-05T13:00:00Z", 400, 585, "187112", "Lempertz/83/821483"),
            ("Mallet Auction", "2026-12-10T03:00:00Z", 1001, 1091, "188574", "malletauctionjapan/47/823047"),
        )
        for house, start, first, last, catalog, image_path in sessions:
            for number in (first - 1, first, last, last + 1):
                for source in ("Invaluable", "Drouot"):
                    with self.subTest(house=house, start=start, number=number, source=source):
                        lot = source_lot(
                            source=source, auction_house=house, event_at=datetime.fromisoformat(start),
                            lot_number=str(number), sale_url=f"https://drouot.com/en/v/{catalog}" if source == "Drouot" else "",
                            image_url=f"https://image.invaluable.com/housePhotos/{image_path}/H1234-Test.jpg",
                            lot_url=f"https://www.invaluable.com/auction-lot/catalogue-{number}-c-6bc3fc5b32",
                        )
                        self.assertEqual(sale_numbering_baseline(lot), first if first <= number <= last else None)

    def test_session_and_both_provider_identities_must_match(self):
        lot = dict(
            source="Invaluable", auction_house="Lempertz", event_at=datetime.fromisoformat("2026-12-05T13:00:00Z"),
            sale_url="", lot_number="437", lot_url="https://www.invaluable.com/auction-lot/ada-in-hat-437-c-fc59eadf7f",
            image_url="https://image.invaluable.com/housePhotos/Lempertz/83/821483/H0684-Test.jpg",
        )
        for changes in (
            {"is_all_day": True}, {"source": "Other"}, {"auction_house": "Lempertz affiliate"},
            {"event_at": datetime.fromisoformat("2026-12-05T10:00:00Z")}, {"lot_number": "437-1"},
            {"lot_url": lot["lot_url"].replace("-437-", "-438-")}, {"lot_url": "https://[invalid"},
            {"image_url": lot["image_url"].replace("821483", "821482")},
            {"image_url": lot["image_url"].replace("image.invaluable.com", "other.example")},
            {"sale_url": "https://www.invaluable.com/catalog/OTHER"},
            {"source": "Drouot", "sale_url": "https://drouot.com/en/v/187111"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(sale_numbering_baseline(source_lot(**(lot | changes))))


class HistoriaSessionArrivalTests(SimpleTestCase):
    def test_current_lot_uses_afternoon_session_and_published_typical_pace(self):
        lot = historia_lot()
        before = vars(lot).copy()
        self.assertEqual(sale_arrival_estimate(lot), {
            "kind": "published_pace", "session_start_at": "2026-11-11T14:00:00+00:00",
            "first_lot": 8000, "last_lot": 8377, "lots_per_hour": 80,
            "source_url": HISTORIA_182_TIMETABLE_URL,
        })
        self.assertIsNone(published_lot_arrival(lot))
        self.assertEqual(vars(lot), before)

    def test_verified_catalogues_use_two_separate_session_ranges(self):
        for source, house, sale in (
            ("Drouot", "Historia Auktionshaus", "https://drouot.com/en/v/186571"),
            ("Invaluable", "  HISTORIA\tAuctionata ", "https://www.invaluable.com/catalog/X05NBF4PNX/"),
        ):
            for first, last, hour in ((7350, 7686, 9), (8000, 8377, 14)):
                for number in (str(first), str(last), f"0{first}A"):
                    with self.subTest(source=source, number=number):
                        result = sale_arrival_estimate(historia_lot(
                            source=source, auction_house=house, sale_url=sale,
                            source_lot_id="new-catalogue-observation", lot_number=number))
                        self.assertEqual(result["session_start_at"], f"2026-11-11T{hour:02d}:00:00+00:00")
                        self.assertEqual((result["first_lot"], result["last_lot"]), (first, last))
                        self.assertEqual(result["lots_per_hour"], 80)
            for number in ("7349", "7687", "7999", "8378", "8016/1", "8016-8017", ""):
                with self.subTest(source=source, number=number):
                    self.assertIsNone(sale_arrival_estimate(historia_lot(source=source, sale_url=sale, lot_number=number)))

    def test_unrelated_sales_dates_houses_and_malformed_urls_do_not_match(self):
        for changes in (
            {"auction_house": "Historia"}, {"auction_house": "Historia Auctionata affiliate"},
            {"source": "Other"}, {"is_all_day": True}, {"event_at": None},
            {"event_at": datetime(2026, 11, 11, 9)},
            {"event_at": datetime(2026, 11, 10, 9, tzinfo=timezone.utc)},
            {"event_at": datetime(2026, 11, 12, 9, tzinfo=timezone.utc)},
            {"event_at": datetime(2027, 11, 11, 9, tzinfo=timezone.utc)},
            {"source": "Drouot", "sale_url": ""},
            {"source": "Drouot", "sale_url": "https://drouot.com/en/v/186572"},
            {"source": "Drouot", "sale_url": "https://drouot.com/en/v/1865710"},
            {"source": "Drouot", "sale_url": "https://drouot.com.evil.test/en/v/186571"},
            {"source": "Drouot", "sale_url": "https://user@drouot.com/en/v/186571"},
            {"source": "Drouot", "sale_url": "https://drouot.com:443/en/v/186571"},
            {"sale_url": "https://www.invaluable.com/catalog/OTHER"},
            {"sale_url": "https://www.invaluable.com/catalog/X05NBF4PNX0"},
            {"sale_url": "http://www.invaluable.com/catalog/X05NBF4PNX"},
            {"sale_url": "https://www.invaluable.com.evil.test/catalog/X05NBF4PNX"},
            {"sale_url": "https://user@www.invaluable.com/catalog/X05NBF4PNX"},
            {"sale_url": "https://www.invaluable.com:443/catalog/X05NBF4PNX"},
            {"sale_url": "https://[invalid"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(sale_arrival_estimate(historia_lot(**changes)))
        self.assertIsNotNone(sale_arrival_estimate(historia_lot(
            event_at=datetime(2026, 11, 11, 10, tzinfo=ZoneInfo("Europe/Berlin")))))

    def test_missing_sale_fallback_requires_provider_id_number_and_exact_link(self):
        for changes in (
            {"source_lot_id": "unknown"}, {"lot_number": "8017"}, {"lot_url": ""},
            {"lot_url": "https://www.invaluable.com/auction-lot/rizzi-8016-c-wrong"},
            {"lot_url": "http://www.invaluable.com/auction-lot/rizzi-8016-c-a8376b68f2"},
            {"lot_url": "https://www.invaluable.com.evil.test/auction-lot/rizzi-8016-c-a8376b68f2"},
            {"lot_url": "https://user@www.invaluable.com/auction-lot/rizzi-8016-c-a8376b68f2"},
            {"lot_url": "https://www.invaluable.com:443/auction-lot/rizzi-8016-c-a8376b68f2"},
            {"lot_url": "https://[invalid"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(sale_arrival_estimate(historia_lot(**changes)))


def sothebys_lot(**changes):
    sale = "https://www.sothebys.com/en/buy/auction/2026/modern-contemporary-discoveries-de2640"
    return source_lot(**(dict(
        source="Sotheby's", source_lot_id="DE2640:37", auction_house="Sotheby's",
        event_at=datetime(2026, 11, 12, 13, 36, tzinfo=timezone.utc),
        lot_number="37", sale_url=sale, lot_url=sale + "/untitled?locale=en",
    ) | changes))


class SothebysClosingTests(SimpleTestCase):
    def test_observed_per_lot_closing_is_used_without_a_number_derived_offset(self):
        for number, minute in (("3", 3), ("37", 36), ("56", 54)):
            lot = sothebys_lot(lot_number=number, source_lot_id=f"DE2640:{number}",
                              event_at=datetime(2026, 11, 12, 13, minute, tzinfo=timezone.utc))
            before = vars(lot).copy()
            self.assertEqual(published_lot_arrival(lot), {
                "kind": "published_closing", "at": lot.event_at.isoformat(), "source_url": lot.lot_url,
            })
            self.assertIsNone(sale_arrival_estimate(lot))
            self.assertEqual(vars(lot), before)

    def test_published_closing_requires_this_source_sale_id_date_and_lot_link(self):
        sale = sothebys_lot().sale_url
        for changes in (
            {"source": "Invaluable"}, {"auction_house": "Sotheby's affiliate"},
            {"source_lot_id": "DE2641:37"}, {"source_lot_id": "DE2640:38"},
            {"lot_number": "37A"}, {"lot_number": ""}, {"is_all_day": True},
            {"event_at": None}, {"event_at": datetime(2026, 11, 12, 13, 36)},
            {"event_at": datetime(2026, 11, 13, 13, 36, tzinfo=timezone.utc)},
            {"sale_url": sale + "0"}, {"sale_url": ""},
            {"sale_url": sale.replace("https:", "http:")},
            {"sale_url": sale.replace("sothebys.com", "sothebys.com.evil.test")},
            {"sale_url": sale.replace("www.sothebys.com", "user@www.sothebys.com")},
            {"sale_url": sale.replace("www.sothebys.com", "www.sothebys.com:443")},
            {"lot_url": sale}, {"lot_url": sale + "/untitled/another-lot"},
            {"lot_url": sale.replace("de2640", "de2641") + "/untitled"},
            {"lot_url": sale.replace("sothebys.com", "sothebys.com.evil.test") + "/untitled"},
            {"lot_url": sale.replace("www.sothebys.com", "user@www.sothebys.com") + "/untitled"},
            {"lot_url": sale.replace("www.sothebys.com", "www.sothebys.com:443") + "/untitled"},
            {"lot_url": "https://[invalid"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(published_lot_arrival(sothebys_lot(**changes)))


def ketterer_lot(**changes):
    return source_lot(**(dict(
        source="Ketterer Kunst", source_lot_id="609:149", auction_house="Ketterer Kunst",
        event_at=datetime(2026, 11, 15, 15, 14, tzinfo=timezone.utc),
        lot_number="149", sale_url="https://onlinesale.kettererkunst.com/browse.php",
        lot_url="https://onlinesale.kettererkunst.com/item.php?id=126000766",
    ) | changes))


class KettererClosingTests(SimpleTestCase):
    def test_verified_pairs_use_observed_closes_including_simultaneous_lots(self):
        for number, item, hour, minute in ((1, "126000604", 14, 0), (2, "126000603", 14, 0),
                                           (149, "126000766", 15, 14), (149, "126000766", 15, 17)):
            lot = ketterer_lot(lot_number=str(number), source_lot_id=f"609:{number}",
                lot_url=f"https://onlinesale.kettererkunst.com/item.php?id={item}",
                event_at=datetime(2026, 11, 15, hour, minute, tzinfo=timezone.utc))
            before = vars(lot).copy()
            self.assertEqual(published_lot_arrival(lot), {
                "kind": "published_closing", "at": lot.event_at.isoformat(), "source_url": lot.lot_url,
            })
            self.assertIsNone(sale_arrival_estimate(lot))
            self.assertEqual(vars(lot), before)

    def test_closing_requires_verified_sale_number_item_pair_and_date(self):
        for changes in (
            {"source": "Invaluable"}, {"auction_house": "Ketterer Kunst affiliate"},
            {"source_lot_id": "610:149"}, {"source_lot_id": "609:148"},
            {"lot_number": "21", "source_lot_id": "609:21"}, {"lot_number": "149A"},
            {"is_all_day": True}, {"event_at": None}, {"event_at": datetime(2026, 11, 15, 15, 14)},
            {"event_at": datetime(2026, 11, 16, 15, 14, tzinfo=timezone.utc)},
            {"lot_url": "https://onlinesale.kettererkunst.com/item.php?id=117000067"},
            {"lot_url": "https://onlinesale.kettererkunst.com/item.php?id=126000766&id=126000766"},
            {"lot_url": "https://onlinesale.kettererkunst.com/item.php?id=126000766&other=1"},
            {"lot_url": "https://onlinesale.kettererkunst.com/item.php?id=126000766#other"},
            {"lot_url": "https://onlinesale.kettererkunst.com/browse.php?objsei=1"},
            {"lot_url": "https://onlinesale.kettererkunst.com.evil.test/item.php?id=126000766"},
            {"lot_url": "https://user@onlinesale.kettererkunst.com/item.php?id=126000766"},
            {"lot_url": "https://onlinesale.kettererkunst.com:443/item.php?id=126000766"},
            {"lot_url": "http://onlinesale.kettererkunst.com/item.php?id=126000766"},
            {"sale_url": "https://onlinesale.kettererkunst.com/browse.php?anummer=610"},
            {"sale_url": "https://[invalid"}, {"sale_url": ""},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(published_lot_arrival(ketterer_lot(**changes)))


class ZwaanSessionArrivalTests(SimpleTestCase):
    def test_zuniga_uses_evening_session_with_default_pace_not_whole_day_number(self):
        lot = zwaan_lot()
        before = vars(lot).copy()
        self.assertEqual(sale_arrival_estimate(lot), {
            "kind": "session_estimate",
            "session_start_at": "2026-11-12T18:00:00+00:00",
            "first_lot": 6800, "last_lot": 7015, "lots_per_hour": 60,
            "source_url": ZWAAN_117_TIMETABLE_URL,
        })
        self.assertIsNone(published_lot_arrival(lot))
        self.assertEqual(vars(lot), before)

    def test_each_session_has_its_own_start_and_range_in_both_number_directions(self):
        for first, last, hour in ((6000, 6233, 9), (6400, 6586, 13), (6800, 7015, 18)):
            for number in (str(first), str(last), f"0{first}A"):
                with self.subTest(number=number):
                    lot = zwaan_lot(source="Drouot", auction_house="  DE ZWAAN\tAmsterdam ",
                                    sale_url="https://drouot.com/en/v/186921", lot_number=number)
                    result = sale_arrival_estimate(lot)
                    self.assertEqual(result["session_start_at"], f"2026-11-12T{hour:02d}:00:00+00:00")
                    self.assertEqual((result["first_lot"], result["last_lot"]), (first, last))
                    self.assertEqual(result["kind"], "session_estimate")
                    self.assertEqual(result["lots_per_hour"], 60)
        for number in ("5999", "6234", "6399", "6587", "6799", "7016", "6816/1", "6816-6817", ""):
            with self.subTest(number=number):
                self.assertIsNone(sale_arrival_estimate(zwaan_lot(
                    source="Drouot", sale_url="https://drouot.com/en/v/186921", lot_number=number)))

    def test_session_matching_requires_exact_house_provider_date_and_sale(self):
        for changes in (
            {"auction_house": "De Zwaan Amsterdam affiliate"}, {"auction_house": "De Zwaan"},
            {"source": "Other"}, {"is_all_day": True}, {"event_at": None},
            {"event_at": datetime(2026, 11, 12, 9)},
            {"event_at": datetime(2026, 11, 11, 9, tzinfo=timezone.utc)},
            {"event_at": datetime(2026, 11, 13, 9, tzinfo=timezone.utc)},
            {"event_at": datetime(2027, 11, 12, 9, tzinfo=timezone.utc)},
            {"source": "Drouot", "sale_url": ""},
            {"source": "Drouot", "sale_url": "https://drouot.com/en/v/186922"},
            {"source": "Drouot", "sale_url": "https://drouot.com/en/v/1869210"},
            {"source": "Drouot", "sale_url": "https://drouot.com.evil.test/en/v/186921"},
            {"source": "Drouot", "sale_url": "http://drouot.com/en/v/186921"},
            {"source": "Drouot", "sale_url": "https://[invalid"},
            {"sale_url": "https://www.invaluable.com/catalog/unrelated-sale"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(sale_arrival_estimate(zwaan_lot(**changes)))
        self.assertIsNotNone(sale_arrival_estimate(zwaan_lot(
            event_at=datetime(2026, 11, 12, 10, tzinfo=ZoneInfo("Europe/Amsterdam")))))

    def test_missing_invaluable_sale_requires_scoped_id_number_and_source_link(self):
        for changes in (
            {"source_lot_id": "unknown"}, {"lot_number": "6817"},
            {"lot_url": ""},
            {"lot_url": "https://www.invaluable.com/auction-lot/francisco-zuniga-6816-c-wrong"},
            {"lot_url": "https://www.invaluable.com.evil.test/auction-lot/francisco-zuniga-6816-c-b76b923688"},
            {"lot_url": "http://www.invaluable.com/auction-lot/francisco-zuniga-6816-c-b76b923688"},
            {"lot_url": "https://[invalid"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(sale_arrival_estimate(zwaan_lot(**changes)))

    def test_verified_catalogue_identifies_new_observations_without_borrowing_another_sale(self):
        for number, expected in (("6000", "09:00"), ("6400", "13:00"), ("6816", "18:00")):
            with self.subTest(number=number):
                lot = zwaan_lot(source_lot_id="new-catalogue-observation", lot_number=number,
                                sale_url="https://www.invaluable.com/catalog/9ESB0TMK4J/", lot_url="")
                self.assertEqual(sale_arrival_estimate(lot)["session_start_at"], f"2026-11-12T{expected}:00+00:00")
        for sale_url in ("https://www.invaluable.com/catalog/9ESB0TMK4J0",
                         "https://www.invaluable.com.evil.test/catalog/9ESB0TMK4J",
                         "http://www.invaluable.com/catalog/9ESB0TMK4J"):
            with self.subTest(sale_url=sale_url):
                self.assertIsNone(sale_arrival_estimate(zwaan_lot(sale_url=sale_url)))


class SaleArrivalEstimateTests(SimpleTestCase):
    def test_verified_heritage_sale_uses_official_session_and_pace(self):
        for number in ("79001", "79087", "79095", "79230", " 079087A "):
            with self.subTest(number=number):
                lot = heritage_lot(lot_number=number)
                before = vars(lot).copy()
                self.assertEqual(sale_arrival_estimate(lot), {
                    "session_start_at": "2026-11-11T17:00:00+00:00",
                    "first_lot": 79001, "last_lot": 79230, "lots_per_hour": 54,
                    "source_url": HERITAGE_8256_URL,
                })
                self.assertEqual(vars(lot), before)
                self.assertIsNone(published_lot_arrival(lot))

    def test_sale_identity_accepts_verified_url_forms_and_house_normalization(self):
        for url in (
            "https://drouot.com/en/v/187633", "https://www.drouot.com/fr/v/187633/",
            "https://drouot.com/v/187633/tiffany-lalique-art-glass?lang=en",
        ):
            with self.subTest(url=url):
                self.assertIsNotNone(sale_arrival_estimate(heritage_lot(
                    sale_url=url, auction_house="  HERITAGE\tAuctions ",
                    event_at=datetime(2026, 11, 11, 10, 50, tzinfo=ZoneInfo("America/Chicago")),
                )))

    def test_unverified_sales_sources_dates_and_numbers_do_not_receive_estimates(self):
        for changes in (
            {"auction_house": "Heritage Auctions affiliate"}, {"auction_house": "Heritage"},
            {"source": "Invaluable"}, {"source": "Heritage"},
            {"sale_url": "https://drouot.com/en/v/187634"},
            {"sale_url": "https://drouot.com/en/v/1876330"},
            {"sale_url": "https://drouot.com/en/v/187633/extra/path"},
            {"sale_url": "https://drouot.com.evil.test/en/v/187633"},
            {"sale_url": "https://drouot.com@evil.test/en/v/187633"},
            {"sale_url": "http://drouot.com/en/v/187633"},
            {"sale_url": "https://[invalid"}, {"sale_url": ""},
            {"event_at": datetime(2026, 11, 10, 17, tzinfo=timezone.utc)},
            {"event_at": datetime(2026, 11, 12, 17, tzinfo=timezone.utc)},
            {"event_at": datetime(2027, 11, 11, 17, tzinfo=timezone.utc)},
            {"event_at": datetime(2026, 11, 11, 17)},
            {"event_at": None}, {"is_all_day": True},
            {"lot_number": "79000"}, {"lot_number": "79231"}, {"lot_number": "80000"},
            {"lot_number": "79087/1"}, {"lot_number": "79087-79088"},
            {"lot_number": "79087.5"}, {"lot_number": ""},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(sale_arrival_estimate(heritage_lot(**changes)))


class PublishedCalendarArrivalTests(SimpleTestCase):
    def test_november_fifth_uses_the_published_morning_and_resumed_afternoon_blocks(self):
        for source, sale_url in (
            ("Drouot", "https://drouot.com/en/v/186531"),
            ("Invaluable", "https://www.invaluable.com/catalog/JS1Q8ZMLH2"),
        ):
            for number, expected, session in (
                (2001, "08:00", "08:00"), (2040, "08:15", "08:00"),
                (2057, "08:20", "08:00"), (2201, "08:25", "08:00"),
                (2268, "08:55", "08:00"), (2376, "09:40", "08:00"),
                (2442, "10:10", "08:00"), (2443, "13:00", "13:00"),
                (2472, "13:00", "13:00"), (2473, "13:15", "13:00"),
                (2531, "13:30", "13:00"), (2532, "13:45", "13:00"),
                (2589, "14:00", "13:00"), (2617, "14:15", "13:00"),
                (2804, "15:10", "13:00"), (2936, "15:30", "13:00"),
            ):
                with self.subTest(source=source, number=number):
                    lot = source_lot(source=source, sale_url=sale_url, lot_number=str(number),
                                     event_at=datetime(2026, 11, 5, 8, tzinfo=timezone.utc))
                    before = vars(lot).copy()
                    result = published_lot_arrival(lot)
                    self.assertIsNotNone(result)
                    self.assertEqual(result["at"], f"2026-11-05T{expected}:00+00:00")
                    self.assertEqual(result["session_start_at"], f"2026-11-05T{session}:00+00:00")
                    self.assertEqual(result["source_url"], TIMETABLE_URL)
                    self.assertEqual(vars(lot), before)

    def test_november_fifth_requires_its_own_sale_date_and_published_number_range(self):
        base = dict(source="Invaluable", sale_url="https://www.invaluable.com/catalog/JS1Q8ZMLH2",
                    source_lot_id="206829153", lot_number="2376",
                    event_at=datetime(2026, 11, 5, 8, tzinfo=timezone.utc))
        for changes in (
            {"sale_url": "https://www.invaluable.com/catalog/A4TLQ5DFCI"},
            {"sale_url": "https://www.invaluable.com.evil.test/catalog/JS1Q8ZMLH2"},
            {"source": "Drouot", "sale_url": "https://drouot.com/en/v/186532"},
            {"event_at": datetime(2026, 11, 6, 8, tzinfo=timezone.utc)},
            {"event_at": datetime(2027, 11, 5, 8, tzinfo=timezone.utc)},
            {"lot_number": "2058"}, {"lot_number": "2200"},
            {"lot_number": "2590"}, {"lot_number": "2937"}, {"lot_number": "3466"},
            {"sale_url": "", "source_lot_id": "206829045", "lot_number": "2268",
             "lot_url": "https://www.invaluable.com/auction-lot/dali-salvador-nach-after-normandie-2268-c-f0edf01163"},
            {"sale_url": "", "source_lot_id": "206830784", "lot_number": "3443",
             "lot_url": "https://www.invaluable.com/auction-lot/catalogue-3443-c-217ffff078"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(published_lot_arrival(source_lot(**(base | changes))))

    def test_provider_day_and_afternoon_timestamps_produce_the_same_published_block(self):
        drouot = source_lot()
        invaluable = source_lot(
            source="Invaluable", source_lot_id="206830807", auction_house="Dobiaschofsky Auktionen AG",
            sale_url="https://www.invaluable.com/catalog/A4TLQ5DFCI",
            event_at=datetime(2026, 11, 6, 13, tzinfo=timezone.utc),
        )
        before = [vars(lot).copy() for lot in (drouot, invaluable)]
        expected = published_lot_arrival(drouot)
        self.assertEqual(expected, published_lot_arrival(invaluable))
        self.assertEqual(expected["at"], "2026-11-06T13:30:00+00:00")
        self.assertEqual(expected["session_start_at"], "2026-11-06T13:00:00+00:00")
        self.assertEqual((expected["first_lot"], expected["last_lot"]), (3446, 3467))
        self.assertEqual(expected["source_url"], TIMETABLE_URL)
        self.assertEqual([vars(lot) for lot in (drouot, invaluable)], before)

    def test_official_block_boundaries_and_separate_sessions(self):
        for number, expected, session in (
            (3001, "08:00", "08:00"), (3030, "08:00", "08:00"),
            (3031, "08:15", "08:00"), (3290, "10:15", "08:00"),
            (3401, "13:00", "13:00"), (3445, "13:15", "13:00"),
            (3446, "13:30", "13:00"), (3587, "15:00", "13:00"),
            (3701, "17:00", "17:00"), (3903, "19:00", "17:00"),
        ):
            with self.subTest(number=number):
                result = published_lot_arrival(source_lot(lot_number=str(number)))
                self.assertEqual(result["at"], f"2026-11-06T{expected}:00+00:00")
                self.assertEqual(result["session_start_at"], f"2026-11-06T{session}:00+00:00")
        for number in ("3000", "3291", "3325", "3400", "3588", "3700", "3904", "5140", "", "3466/1", "3466-3467"):
            self.assertIsNone(published_lot_arrival(source_lot(lot_number=number)), number)
        self.assertEqual(published_lot_arrival(source_lot(lot_number="03466A"))["at"], "2026-11-06T13:30:00+00:00")

    def test_house_sale_provider_and_date_must_all_match(self):
        for changes in (
            {"auction_house": "Not Dobiaschofsky Auktionen"},
            {"auction_house": "Dobiaschofsky Auktionen affiliate"},
            {"sale_url": "https://drouot.com/en/v/186533"},
            {"sale_url": "https://drouot.com/en/v/1865320"},
            {"sale_url": "https://drouot.com.evil.test/en/v/186532"},
            {"sale_url": "https://example.test/en/v/186532"},
            {"sale_url": ""}, {"source": "Other"},
            {"event_at": datetime(2026, 11, 5, 8, tzinfo=timezone.utc)},
            {"event_at": datetime(2027, 11, 6, 8, tzinfo=timezone.utc)},
            {"event_at": datetime(2026, 11, 6, 8)},
            {"event_at": None}, {"is_all_day": True},
            {"source": "Invaluable", "sale_url": "https://www.invaluable.com/catalog/PMN86OUHA9"},
            {"source": "Invaluable", "sale_url": "https://www.invaluable.com/catalog/A4TLQ5DFCI", "lot_number": "3001"},
            {"source": "Invaluable", "sale_url": "https://www.invaluable.com/catalog/A4TLQ5DFCI", "lot_number": "3701"},
        ):
            with self.subTest(changes=changes):
                self.assertIsNone(published_lot_arrival(source_lot(**changes)))

    def test_verified_missing_sale_observations_require_provider_id_number_and_lot_link(self):
        for source_id, number, reference, expected in (
            ("206830784", "3443", "217ffff078", "13:15"),
            ("206830861", "3520", "f180321dbe", "14:15"),
        ):
            lot = source_lot(source="Invaluable", source_lot_id=source_id, lot_number=number,
                             sale_url="", lot_url=f"https://www.invaluable.com/auction-lot/catalogue-{number}-c-{reference}")
            self.assertEqual(published_lot_arrival(lot)["at"], f"2026-11-06T{expected}:00+00:00")
            lot.source_lot_id = "another-id"
            self.assertIsNone(published_lot_arrival(lot))
            lot.source_lot_id = source_id
            lot.lot_url += "changed"
            self.assertIsNone(published_lot_arrival(lot))


class CalendarArrivalPayloadTests(TestCase):
    def test_millea_estimate_keeps_the_shared_catalog_time_and_source_fields(self):
        for observed, preceding in zip(MILLEA_MIRO_LOTS, (212, 214)):
            with self.subTest(number=observed["lot_number"]):
                lot = watch_lot(**vars(millea_day_three_lot(**observed)), artist="Joan Miró")
                lot.refresh_from_db()
                payload = _lot_json(lot, CALENDAR_ZONE)
                self.assertEqual(payload["arrival_estimate"]["preceding_lots"], preceding)
                self.assertEqual(payload["event_at"], "2026-12-11T15:00:00+00:00")
                self.assertEqual(payload["time"], "7:00 AM")
                self.assertNotIn("arrival_schedule", payload)
                lot.refresh_from_db()
                self.assertEqual(lot.sale_url, "")
                for field, expected in observed.items():
                    self.assertEqual(getattr(lot, field), expected)

    def test_dumouchelles_baseline_reaches_shared_payload_without_changing_saved_records(self):
        for number, source_id, ref in (("1172", "207125720", "bf4331f62a"),
                                       ("1173", "207125721", "bb72abe492")):
            with self.subTest(number=number):
                lot = watch_lot(**vars(dumouchelles_lot(
                    lot_number=number, source_lot_id=source_id,
                    lot_url=f"https://www.invaluable.com/auction-lot/walasse-ting-{number}-c-{ref}")),
                    artist="Walasse Ting", artist_watchlist_name="Walasse Ting", won_by_us=True,
                    artprice_url="https://www.artprice.com/artist/28448/walasse-ting/lots/pasts")
                lot.refresh_from_db()
                before = {field.attname: getattr(lot, field.attname) for field in lot._meta.concrete_fields}
                payload = _lot_json(lot, CALENDAR_ZONE, selected_lot_ids={lot.pk},
                                    research_queue_state={lot.pk: {"status": "queued"}})
                self.assertEqual(payload["numbering_baseline"], 1000)
                self.assertEqual(payload["event_at"], "2026-11-13T16:00:00+00:00")
                self.assertEqual(payload["time"], "8:00 AM")
                self.assertEqual(payload["artist"], "Ting, Walasse")
                self.assertEqual(payload["lot_number"], number)
                self.assertTrue(payload["won_by_us"])
                self.assertTrue(payload["email_tray_selected"])
                self.assertTrue(payload["research_queue_selected"])
                for field in ("lot_url", "sale_url", "artprice_url"):
                    self.assertEqual(payload[field], getattr(lot, field))
                lot.refresh_from_db()
                self.assertEqual({field.attname: getattr(lot, field.attname) for field in lot._meta.concrete_fields}, before)
        unrelated = watch_lot(source_lot_id="other-numbering-sale")
        unrelated.refresh_from_db()
        self.assertNotIn("numbering_baseline", _lot_json(unrelated, CALENDAR_ZONE))

    def test_historia_presentation_keeps_source_time_attribution_links_and_saved_work(self):
        lot = watch_lot(**vars(historia_lot()), artist="After James Rizzi",
                        artist_watchlist_name="James Rizzi", won_by_us=True,
                        artprice_url="https://www.artprice.com/artist/1/example/lots/pasts")
        lot.refresh_from_db()
        before = {field.attname: getattr(lot, field.attname) for field in lot._meta.concrete_fields}
        payload = _lot_json(lot, CALENDAR_ZONE, selected_lot_ids={lot.pk},
                            research_queue_state={lot.pk: {"status": "queued"}})
        self.assertEqual(payload["arrival_estimate"], sale_arrival_estimate(lot))
        self.assertEqual(payload["event_at"], "2026-11-11T09:00:00+00:00")
        self.assertEqual(payload["time"], "1:00 AM")
        self.assertEqual(payload["attribution_label"], "After")
        self.assertTrue(payload["won_by_us"])
        self.assertTrue(payload["email_tray_selected"])
        self.assertTrue(payload["research_queue_selected"])
        for field in ("lot_url", "sale_url", "artprice_url"):
            self.assertEqual(payload[field], getattr(lot, field))
        self.assertNotIn("arrival_schedule", payload)
        lot.refresh_from_db()
        self.assertEqual({field.attname: getattr(lot, field.attname) for field in lot._meta.concrete_fields}, before)

    def test_ketterer_keeps_source_data_and_shared_controls_in_both_calendars(self):
        lot = watch_lot(**vars(ketterer_lot()), artist="Peter Nagel", artist_watchlist_name="Peter Nagel",
                        won_by_us=True)
        lot.refresh_from_db()
        before = {field.attname: getattr(lot, field.attname) for field in lot._meta.concrete_fields}
        payload = _lot_json(lot, CALENDAR_ZONE, selected_lot_ids={lot.pk},
                            research_queue_state={lot.pk: {"status": "queued"}})
        self.assertEqual(payload["arrival_schedule"], published_lot_arrival(lot))
        self.assertEqual(payload["event_at"], "2026-11-15T15:14:00+00:00")
        self.assertEqual(payload["time"], "7:14 AM")
        self.assertEqual(payload["artist"], "Nagel, Peter")
        self.assertTrue(payload["oliver_house"])
        self.assertEqual(payload["oliver_house_name"], "Ketterer Kunst")
        self.assertTrue(payload["won_by_us"])
        self.assertTrue(payload["email_tray_selected"])
        self.assertTrue(payload["research_queue_selected"])
        self.assertEqual(payload["lot_url"], lot.lot_url)
        lot.refresh_from_db()
        self.assertEqual({field.attname: getattr(lot, field.attname) for field in lot._meta.concrete_fields}, before)

    def test_published_closing_payload_preserves_raw_credit_time_and_saved_work(self):
        lot = watch_lot(**vars(sothebys_lot()), artist="After Pablo Picasso",
                        artist_watchlist_name="Pablo Picasso", won_by_us=True)
        lot.refresh_from_db()
        before = {field.attname: getattr(lot, field.attname) for field in lot._meta.concrete_fields}
        payload = _lot_json(lot, CALENDAR_ZONE, selected_lot_ids={lot.pk},
                            research_queue_state={lot.pk: {"status": "queued"}})
        self.assertEqual(payload["arrival_schedule"], published_lot_arrival(lot))
        self.assertEqual(payload["event_at"], "2026-11-12T13:36:00+00:00")
        self.assertEqual(payload["time"], "5:36 AM")
        self.assertEqual(payload["attribution_label"], "After")
        self.assertTrue(payload["won_by_us"])
        self.assertTrue(payload["email_tray_selected"])
        self.assertTrue(payload["research_queue_selected"])
        self.assertEqual(payload["lot_url"], lot.lot_url)
        self.assertNotIn("arrival_estimate", payload)
        lot.refresh_from_db()
        self.assertEqual({field.attname: getattr(lot, field.attname) for field in lot._meta.concrete_fields}, before)

    def test_zwaan_session_preserves_raw_time_provenance_and_saved_selections(self):
        lot = watch_lot(**vars(zwaan_lot()), artist="Francisco Zúñiga",
                        artist_watchlist_name="Francisco Zúñiga", won_by_us=True,
                        artprice_url="https://www.artprice.com/artist/1/example/lots/pasts")
        lot.refresh_from_db()
        before = {f.attname: getattr(lot, f.attname) for f in lot._meta.concrete_fields}
        payload = _lot_json(lot, CALENDAR_ZONE, selected_lot_ids={lot.pk},
                            research_queue_state={lot.pk: {"status": "queued"}})
        self.assertEqual(payload["arrival_estimate"], sale_arrival_estimate(lot))
        self.assertEqual(payload["event_at"], "2026-11-12T09:00:00+00:00")
        self.assertEqual(payload["time"], "1:00 AM")
        self.assertEqual(payload["lot_number"], "6816")
        self.assertEqual(payload["artist"], "Zúñiga, Francisco")
        for field in ("artprice_url", "lot_url", "sale_url"):
            self.assertEqual(payload[field], getattr(lot, field))
        self.assertTrue(payload["won_by_us"])
        self.assertTrue(payload["email_tray_selected"])
        self.assertTrue(payload["research_queue_selected"])
        self.assertEqual(payload["research_queue_status"], "queued")
        self.assertNotIn("arrival_schedule", payload)
        lot.refresh_from_db()
        self.assertEqual({f.attname: getattr(lot, f.attname) for f in lot._meta.concrete_fields}, before)

    def test_official_sale_estimate_preserves_proxy_time_source_and_saved_state(self):
        lot = watch_lot(**vars(heritage_lot()), artist="Alphonse Mucha",
                        artist_watchlist_name="Alphonse Mucha", won_by_us=True,
                        artprice_url="https://www.artprice.com/artist/20603/alphonse-mucha/lots/pasts")
        lot.refresh_from_db()
        before = {f.attname: getattr(lot, f.attname) for f in lot._meta.concrete_fields}
        queue = {lot.pk: {"status": "queued"}}
        payload = _lot_json(lot, CALENDAR_ZONE, selected_lot_ids={lot.pk}, research_queue_state=queue)
        self.assertEqual(payload["arrival_estimate"], sale_arrival_estimate(lot))
        self.assertEqual(payload["event_at"], "2026-11-11T16:50:00+00:00")
        self.assertEqual(payload["time"], "8:50 AM")
        self.assertEqual(payload["lot_number"], "79087")
        self.assertEqual(payload["artist"], "Mucha, Alphonse")
        self.assertEqual(payload["artprice_url"], lot.artprice_url)
        self.assertEqual(payload["sale_url"], lot.sale_url)
        self.assertEqual(payload["lot_url"], lot.lot_url)
        self.assertTrue(payload["won_by_us"])
        self.assertTrue(payload["email_tray_selected"])
        self.assertTrue(payload["research_queue_selected"])
        self.assertEqual(payload["research_queue_status"], "queued")
        self.assertNotIn("arrival_schedule", payload)
        lot.refresh_from_db()
        self.assertEqual({f.attname: getattr(lot, f.attname) for f in lot._meta.concrete_fields}, before)
        unrelated = watch_lot(source_lot_id="other-sale-estimate")
        unrelated.refresh_from_db()
        self.assertNotIn("arrival_estimate", _lot_json(unrelated, CALENDAR_ZONE))

    def test_presentation_adds_schedule_without_rewriting_source_or_saved_state(self):
        lot = watch_lot(**vars(source_lot()), artist="Joan Miró", artist_watchlist_name="Joan Miró", won_by_us=True)
        lot.refresh_from_db()
        before = lot.__dict__.copy()
        payload = _lot_json(lot, CALENDAR_ZONE, selected_lot_ids={lot.pk})
        self.assertEqual(payload["arrival_schedule"]["at"], "2026-11-06T13:30:00+00:00")
        self.assertEqual(payload["event_at"], "2026-11-06T08:00:00+00:00")
        self.assertEqual(payload["lot_number"], "3466")
        self.assertTrue(payload["won_by_us"])
        self.assertTrue(payload["email_tray_selected"])
        lot.refresh_from_db()
        for field in ("event_at", "source", "source_lot_id", "lot_number", "sale_url", "won_by_us"):
            self.assertEqual(getattr(lot, field), before[field])
        unrelated = watch_lot(source_lot_id="other-arrival")
        unrelated.refresh_from_db()
        self.assertNotIn("arrival_schedule", _lot_json(unrelated, CALENDAR_ZONE))


class MainichiArrivalTests(SimpleTestCase):
    def mainichi(self, catalog, number):
        opening = {"5145": "2027-01-14T04:00Z", "872": "2027-01-15T01:00Z"}[catalog]
        return source_lot(
            source="Mainichi Auction", auction_house="Mainichi Auction",
            event_at=datetime.fromisoformat(opening), lot_number=number,
            sale_url=f"https://www.my-auction.co.jp/en/schedule/work_init/{catalog}",
            source_lot_id=f"{catalog}-{int(number)}",
            lot_url=f"https://www.my-auction.co.jp/en/schedule/details/{catalog}/{int(number)}",
        )

    def test_session_restarts_and_skips_gaps_in_the_printed_order(self):
        for catalog, number, position in (
            ("5145", "0001", 0), ("5145", "0369", 363), ("5145", "0454", 448),
            ("872", "0001", 0), ("872", "0025", 23), ("872", "0752", 737),
        ):
            row = self.mainichi(catalog, number)
            estimate = sale_arrival_estimate(row)
            self.assertEqual(estimate["session_start_at"], row.event_at.isoformat())
            self.assertEqual((estimate["first_lot"], estimate["lot_number"]), ("0001", number))
            self.assertEqual(estimate["preceding_lots"], position)
            self.assertEqual((estimate["min_lots_per_hour"], estimate["max_lots_per_hour"]), (100, 150))
            self.assertEqual(estimate["source_url"], row.sale_url)

    def test_missing_or_conflicting_lot_identity_never_inherits_a_position(self):
        self.assertEqual(sale_arrival_estimate(self.mainichi("5145", "0065")), {"kind": "unavailable"})
        other = self.mainichi("872", "0025")
        for field in ("sale_url", "lot_url", "source_lot_id", "event_at"):
            row = self.mainichi("5145", "0025")
            setattr(row, field, getattr(other, field))
            self.assertIsNone(sale_arrival_estimate(row))
