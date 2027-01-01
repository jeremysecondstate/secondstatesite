from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import TestCase

from .calendar_direct_arrivals import direct_estimate, direct_schedule


def lot(source, time, number, sale, url="", *, house=None, all_day=False):
    return SimpleNamespace(
        source=source, auction_house=house or source, lot_number=number,
        event_at=datetime.fromisoformat(time + "+00:00"), is_all_day=all_day,
        sale_url=sale, lot_url=url,
    )


class DirectArrivalTests(TestCase):
    def test_sold_cuxhaven_listings_override_only_their_original_clock(self):
        house = "Auktionshalle Cuxhaven"
        sale = "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html"
        for item, number, original, closed in (
            ("109546", "3031", "14:42", "14:17:42"),
            ("109604", "5067", "15:33", "15:07:24"),
            ("108472", "7003", "10:52", "15:41:44"),
        ):
            url = f"https://www.auktionshalle-cuxhaven.com/print--id-{item}-item.html"
            row = lot(house, "2026-12-29T" + original, number, sale, url)
            row.source_lot_id = item
            self.assertEqual(direct_schedule(row)["at"], "2026-12-29T" + closed + "+00:00")
            self.assertTrue(direct_schedule(row)["ended"])
            row.lot_url = url.replace(item, "0")
            self.assertFalse(direct_schedule(row).get("ended"))

    def test_january_5_individual_print_clocks_are_scoped_to_the_listing(self):
        for source, item, clock, sale, url in (
            ("Fuji Arts", "1233697", "19:31", "https://www.fujiarts.com/japanese-print-auctions",
             "https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1233697-lobster-and-shrimp"),
            ("Bukowskis", "1765476", "16:28", "https://www.bukowskis.com/en/lots",
             "https://www.bukowskis.com/en/lots/1765476-antoni-tapies-pointilles"),
        ):
            row = lot(source, "2027-01-05T" + clock, item, sale, url)
            row.source_lot_id = item
            self.assertEqual(direct_schedule(row), {
                "kind": "published_closing", "at": row.event_at.isoformat(), "lot_number": item, "source_url": url,
            })
            for change in (dict(source_lot_id="0"), dict(event_at=row.event_at + timedelta(days=1)),
                           dict(lot_url=url.replace(item, "0")), dict(sale_url=sale + "-other")):
                self.assertIsNone(direct_schedule(SimpleNamespace(**(vars(row) | change))))

    def test_daily_soft_close_and_artbid_item_clocks_do_not_add_lot_numbers(self):
        for source, item, number, clock, sale, url, kind in (
            ("Pristine Auction", "13735466", "13735466", "2026-12-30T03:00",
             "https://www.pristineauction.com/auction/type/daily",
             "https://www.pristineauction.com/a13735466-Nolan-Ryan-Signed-Custom-Framed-Neiman-Art-Print-with-Vintage-Pin-PSA",
             "scheduled_close"),
            ("ArtBid", "271811", "6", "2027-01-05T22:02:30",
             "https://artbid.pt/en/auction/5186/books", "https://artbid.pt/en/lot/271811-jose-de-guimaraes",
             "published_closing"),
            ("ArtBid", "271795", "94", "2027-01-05T22:46:30",
             "https://artbid.pt/en/auction/5186/books",
             "https://artbid.pt/en/lot/271795-album-dos-desenhos-das-antiguidades", "published_closing"),
            ("EBTH", "14711698", "ITMGW21062", "2027-01-08T00:46",
             "https://www.ebth.com/sales/91054-passport-to-rare-finds",
             "https://www.ebth.com/items/14711698-after-henri-matisse-offset-lithograph-goldfish", "published_closing"),
            ("ArtBid", "271918", "65", "2027-01-05T23:32",
             "https://artbid.pt/en/auction/5187/art-decoration",
             "https://artbid.pt/en/lot/271918-mapa-antigo-da-peninsula-iberica", "published_closing"),
            ("ArtBid", "271943", "87", "2027-01-05T23:43",
             "https://artbid.pt/en/auction/5187/art-decoration",
             "https://artbid.pt/en/lot/271943-mapa-de-portugal", "published_closing"),
        ):
            row = lot(source, clock, number, sale, url)
            row.source_lot_id = item
            self.assertEqual(direct_schedule(row), {
                "kind": kind, "at": row.event_at.isoformat(), "lot_number": number, "source_url": url,
            })
            for change in (dict(source_lot_id="0"), dict(lot_number="1"), dict(sale_url=sale + "-other"),
                           dict(lot_url=url.replace(item, "0")), dict(event_at=row.event_at + timedelta(days=1))):
                self.assertIsNone(direct_schedule(SimpleNamespace(**(vars(row) | change))))

    def test_january_7_fine_art_uses_the_soft_close_for_both_id_formats(self):
        for number, prefix in (("12257030", "fine-art-20270107/"), ("12772864", "")):
            row = lot("Pristine Auction", "2027-01-08T03:00", number,
                      "https://www.pristineauction.com/auction/type/fine-art",
                      f"https://www.pristineauction.com/a{number}-print")
            row.source_lot_id = prefix + number
            schedule = direct_schedule(row)
            self.assertEqual((schedule["kind"], schedule["at"]), ("scheduled_close", row.event_at.isoformat()))
            for change in (dict(source_lot_id="fine-art-20261231/" + number), dict(lot_number="1"),
                           dict(event_at=row.event_at + timedelta(days=7)),
                           dict(sale_url="https://www.pristineauction.com/auction/type/classic")):
                self.assertIsNone(direct_schedule(SimpleNamespace(**(vars(row) | change))))

    def test_pristine_fine_art_sale_qualified_ids_keep_the_december_31_mst_close(self):
        for item in ("12427915", "13669196"):
            row = lot("Pristine Auction", "2027-01-01T03:00", item,
                      "https://www.pristineauction.com/auction/type/fine-art",
                      f"https://www.pristineauction.com/a{item}-print")
            row.source_lot_id = f"fine-art-20261231/{item}"
            schedule = direct_schedule(row)
            self.assertEqual((schedule["kind"], schedule["at"]), ("scheduled_close", row.event_at.isoformat()))
            row.source_lot_id = f"fine-art-20261224/{item}"
            self.assertIsNone(direct_schedule(row))
            row.source_lot_id = f"fine-art-20261231/{item}"
            row.sale_url = "https://www.pristineauction.com/auction/type/classic"
            self.assertIsNone(direct_schedule(row))

    def test_january_4_item_clocks_match_the_item_and_listing(self):
        for item, minute in (("1233454", 18), ("1233455", 19), ("1233456", 20), ("1233457", 21), ("1233548", 52)):
            clearance = item == "1233548"
            path = "clearance-japanese-prints/2999" if clearance else "edo-era-japanese-prints"
            row = lot("Fuji Arts", f"2027-01-04T{19 if clearance else 18}:{minute}", item,
                      "https://www.fujiarts.com/japanese-print-auctions",
                      f"https://www.fujiarts.com/{path}/hiroshige/{item}-print")
            row.source_lot_id = item
            self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())
            row.event_at += timedelta(minutes=1)
            self.assertIsNone(direct_schedule(row))
            row.event_at -= timedelta(minutes=1)
            row.lot_url = row.lot_url.replace("hiroshige", "another-artist")
            self.assertIsNone(direct_schedule(row))

        for item, time in (("1760874", "13:28"), ("1763805", "16:16"), ("1734305", "20:10")):
            sale = "https://www.bukowskis.com/en/lots"
            row = lot("Bukowskis", f"2027-01-04T{time}", item, sale, f"{sale}/{item}-print")
            row.source_lot_id = item
            self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())
            row.source_lot_id = f"online-2027-01-03/{item}"
            self.assertIsNone(direct_schedule(row))
            row.source_lot_id = f"online-2027-01-04/{item}"
            self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())
            row.event_at -= timedelta(days=1)
            self.assertIsNone(direct_schedule(row))

    def test_december_28_pacific_final_clocks_preserve_newer_source_observations(self):
        for source, item, number, sale, url, date, original, closed in (
            ("EBTH", "14704012", "ITMGV41683", "www.ebth.com/sales/89790-pop-art-retro-chic",
             "www.ebth.com/items/14704012-print", 29, "00:50:00", "00:50:22"),
            ("EBTH", "14703970", "ITMGV41676", "www.ebth.com/sales/89790-pop-art-retro-chic",
             "www.ebth.com/items/14703970-print", 29, "01:01:00", "01:01:57"),
            ("ArtBid", "270758", "39", "artbid.pt/en/auction/5176/furniture-decoration",
             "artbid.pt/en/lot/270758-reproducao-promocional-de-herding-sheep-in-snow-c-1910", 28, "23:19:30", "23:18:30"),
            ("Bukowskis", "1763156", "1763156", "www.bukowskis.com/en/lots",
             "www.bukowskis.com/en/lots/1763156-lars-tunebo-the-lv-mystery", 28, "18:42:00", "18:45:00"),
            ("Bukowskis", "1759282", "1759282", "www.bukowskis.com/en/lots",
             "www.bukowskis.com/en/lots/1759282-helene-schjerfbeck-helene-schjerfbeck-portfolio", 28, "19:18:00", "19:27:00"),
        ):
            row = lot(source, f"2026-12-{date}T{original}", number, f"https://{sale}", f"https://{url}")
            row.source_lot_id = item
            self.assertEqual(direct_schedule(row), {
                "kind": "published_closing", "at": f"2026-12-{date}T{closed}+00:00", "final_close": True,
                "lot_number": number, "source_url": row.lot_url,
            })
            row.source_lot_id = "other"
            self.assertNotIn("final_close", direct_schedule(row) or {})
            row.source_lot_id = item
            row.event_at += timedelta(seconds=1)
            self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())

    def test_published_item_clocks_do_not_take_a_number_offset(self):
        for row in (
            lot("EBTH", "2026-12-31T01:06:20", "ITMGV78059", "https://www.ebth.com/sales/90132-fine-art-decor",
                "https://www.ebth.com/items/14701959-robert-fabe-offset-lithographs-first-frost-and-others-late-20th-century"),
            lot("Bruun Rasmussen", "2027-01-04T19:21", "2701/244", "https://bruun-rasmussen.dk/m/auctions/1008843",
                "https://bruun-rasmussen.dk/m/lots/8A4857CB4630"),
            lot("Bruun Rasmussen", "2027-01-12T18:16:40", "2702/550", "https://bruun-rasmussen.dk/m/auctions/1008920",
                "https://bruun-rasmussen.dk/m/lots/274DC095BAB9"),
        ):
            self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())
            row.event_at += timedelta(days=1)
            self.assertIsNone(direct_schedule(row))

    def test_bruun_session_uses_each_imported_hammer_clock(self):
        for number, item, clock in (("2702/28", "A74AE1C76807", "18:09"),
                                    ("2702/306", "743E51FBCED6", "19:41:40")):
            row = lot("Bruun Rasmussen", "2027-01-11T" + clock, number,
                      "https://bruun-rasmussen.dk/m/auctions/1008918", f"https://bruun-rasmussen.dk/m/lots/{item}")
            self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())
            row.sale_url = "https://bruun-rasmussen.dk/m/auctions/1008920"
            self.assertIsNone(direct_schedule(row))

    def test_december_31_fuji_clocks_exclude_unverified_item_numbers(self):
        for number, clock in (
            ("1232929", "18:00"), ("1232942", "18:13"), ("1232949", "18:14"),
            ("1232951", "18:15"), ("1232963", "18:26"), ("1232990", "18:52"),
            ("1233012", "19:09"), ("1233034", "19:31"), ("1233043", "19:40"),
            ("1233067", "20:04"), ("1233081", "20:18"),
        ):
            row = lot("Fuji Arts", "2026-12-31T" + clock, number, "https://www.fujiarts.com/japanese-print-auctions",
                      f"https://www.fujiarts.com/prints/{number}-print")
            self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())
            row.event_at += timedelta(minutes=1)
            self.assertIsNone(direct_schedule(row))
        gap = lot("Fuji Arts", "2026-12-31T18:14", "1232943", "https://www.fujiarts.com/japanese-print-auctions",
                  "https://www.fujiarts.com/prints/1232943-print")
        self.assertIsNone(direct_schedule(gap))

    def test_clean_sweep_close_matches_item_and_session(self):
        sale = "https://marketplace.cleansweepauctions.com/listview.cgi?listing_type=auction&sort_by=end"
        for session, date, number, item in ((1, 7, "774", "908376"), (2, 8, "2095", "910809")):
            row = lot("Clean Sweep Auctions", f"2027-01-0{date}T05:45", number, sale,
                      f"https://marketplace.cleansweepauctions.com/item-{item}")
            row.source_lot_id = item
            row.sale_title = f"Double Play Auction — Session {session}"
            self.assertEqual(direct_schedule(row)["kind"], "scheduled_close")
            row.source_lot_id = "0"
            self.assertIsNone(direct_schedule(row))
            row.source_lot_id = item
            row.event_at += timedelta(days=1)
            self.assertIsNone(direct_schedule(row))

    def test_december_30_ebth_close_includes_published_seconds(self):
        row = lot("EBTH", "2026-12-31T02:41", "ITMGV18936", "https://www.ebth.com/sales/90298-literary-grand-tour",
                  "https://www.ebth.com/items/14693968-after-rembrandt")
        row.source_lot_id = "14693968"
        self.assertEqual(direct_schedule(row)["at"], "2026-12-31T02:41:40+00:00")

    def test_january_4_pacific_ebth_clocks_are_bound_to_the_item_code_and_sale(self):
        wanderlust = "https://www.ebth.com/sales/91050-wanderlust-curio-wonders"
        retro = "https://www.ebth.com/sales/91387-retro-grooves-modern-moves"
        for sale, item, code, minute, seconds in (
            (wanderlust, "14707355", "ITMGV76752", 31, 20),
            (wanderlust, "14708941", "ITMA000OX8", 37, 40),
            (wanderlust, "14700473", "ITMGV76555", 41, 40),
            (wanderlust, "14701347", "ITMGV78006", 42, 0),
            (retro, "14708189", "ITMA000OV5", 50, 40),
            (retro, "14698933", "ITMGV78880", 54, 20),
            (retro, "14698937", "ITMGV78893", 54, 40),
        ):
            with self.subTest(item=item):
                row = lot("EBTH", f"2027-01-05T00:{minute}", code, sale, f"https://www.ebth.com/items/{item}-print")
                row.source_lot_id = item
                self.assertEqual(direct_schedule(row), {
                    "kind": "published_closing", "at": f"2027-01-05T00:{minute}:{seconds:02d}+00:00",
                    "lot_number": code, "source_url": row.lot_url,
                })
                self.assertEqual(row.event_at.second, 0)
                for change in (dict(source_lot_id="0"), dict(lot_number="ITM000"),
                               dict(sale_url=retro if sale == wanderlust else wanderlust),
                               dict(lot_url="https://www.ebth.com/items/0-print"),
                               dict(event_at=row.event_at + timedelta(days=1))):
                    self.assertIsNone(direct_schedule(SimpleNamespace(**(vars(row) | change))))
                row.event_at += timedelta(minutes=3, seconds=9)
                self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())

    def test_session_starts_position_and_pace(self):
        for row, opening, later, pace in (
            (lot("Fernando Durán", "2026-12-23T10:00", "2000",
                 "https://fernandoduran.com/es/auctions/current-upcoming-auctions/subasta-de-ocasion-127.html",
                 house="Fernando Duran"), 2000, 2164, 60),
            (lot("Tiroche Auction House", "2027-01-03T17:00", "300",
                 "https://www.tiroche.co.il/auction/369-israeli-international-art-en/part/2"), 300, 525, 60),
            (lot("Heritage", "2027-01-12T17:00", "42001", "https://fineart.ha.com/c/search.zx?saleNo=16247",
                 house="Heritage Auctions"), 42001, 42123, 77),
            (lot("Heritage", "2027-01-13T19:00", "38001", "https://fineart.ha.com/c/search.zx?saleNo=14244",
                 house="Heritage Auctions"), 38001, 38114, 99),
            (lot("Heritage", "2027-01-20T18:00", "18001", "https://fineart.ha.com/c/search.zx?saleNo=15279",
                 house="Heritage Auctions"), 18001, 18167, 70),
        ):
            with self.subTest(source=row.source):
                for number in (opening, opening + 1, later):
                    row.lot_number = str(number)
                    estimate = direct_estimate(row)
                    self.assertEqual(estimate["kind"], "catalog_estimate")
                    self.assertEqual(estimate["session_start_at"], row.event_at.isoformat())
                    self.assertEqual(estimate["first_lot"], str(opening))
                    self.assertEqual(estimate["lot_number"], str(number))
                    self.assertEqual(estimate["preceding_lots"], number - opening)
                    self.assertEqual(estimate["lots_per_hour"], pace)
                    self.assertIsNone(direct_schedule(row))
                for change in (dict(lot_number=str(opening - 1)), dict(lot_number=str(later) + "A"),
                               dict(sale_url=row.sale_url + "0"), dict(source="Other"),
                               dict(event_at=row.event_at - timedelta(minutes=10)), dict(is_all_day=True)):
                    self.assertIsNone(direct_estimate(SimpleNamespace(**(vars(row) | change))))

    def test_tiroche_known_date_only_entries_use_part_b_start(self):
        row = lot("Tiroche Auction House", "2027-01-03T08:00", "323",
                  "https://www.tiroche.co.il/auction/369-israeli-international-art-en/part/2", all_day=True)
        estimate = direct_estimate(row)
        self.assertEqual(estimate["session_start_at"], "2027-01-03T17:00:00+00:00")
        self.assertEqual(estimate["preceding_lots"], 23)
        self.assertEqual(row.event_at, datetime(2027, 1, 3, 8, tzinfo=timezone.utc))
        self.assertTrue(row.is_all_day)
        row.sale_url = row.sale_url.replace("part/2", "part/1")
        self.assertIsNone(direct_estimate(row))

    def test_cuxhaven_uses_the_house_call_for_each_day_and_source(self):
        house = "Auktionshalle Cuxhaven"
        sale = "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html"
        for number, listed, expected in (("3009", "11:10", "14:33"), ("5027", "10:00", "15:10"), ("5028", "10:00", "11:32")):
            row = lot("Drouot", f"2026-12-29T{listed}", number, "https://drouot.com/en/v/189387", house=house)
            self.assertEqual(direct_schedule(row), {
                "kind": "house_call", "at": f"2026-12-29T{expected}:00+00:00",
                "lot_number": number, "source_url": sale,
            })
            self.assertEqual(row.event_at.strftime("%H:%M"), listed)
            row.sale_url = "https://drouot.com/en/v/189388"
            self.assertIsNone(direct_schedule(row))
        row = lot(house, "2026-12-30T11:59", "5007", sale)
        self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())
        row.event_at -= timedelta(days=1)
        self.assertIsNone(direct_schedule(row))
        for number in ("5067", "5068"):
            row = lot(house, "2026-12-29T15:33", number, sale)
            self.assertEqual(direct_schedule(row)["at"], "2026-12-29T15:35:00+00:00")
            self.assertEqual(row.event_at.minute, 33)
            row.event_at += timedelta(minutes=2)
            self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())
            row.event_at += timedelta(minutes=1)
            self.assertIsNone(direct_schedule(row))

    def test_franke_timetable_restarts_on_saturday_and_preserves_the_friday_block(self):
        house = "Auktionshaus Franke"
        for day, catalog, number, item, first, last, clock in (
            (15, "en/v/189678", 838, 36553659, 838, 845, "09:00"),
            (15, "en/v/189678", 850, 36553671, 846, 895, "09:10"),
            (15, "en/v/189678", 1294, 36554055, 1181, 1294, "11:00"),
            (15, "en/v/189678", 1465, 36554226, 1331, 1499, "13:30"),
            (16, "de/v/189679", 1508, 36603342, 1508, 1763, "09:00"),
            (16, "de/v/189679", 2425, 36604259, 2222, 2443, "14:15"),
            (16, "de/v/189679", 2471, 36604305, 2444, 2489, "15:30"),
        ):
            with self.subTest(number=number):
                row = lot("Drouot", f"2027-01-{day}T09:00", str(number), f"https://drouot.com/{catalog}",
                          f"https://drouot.com/en/l/{item}-example", house=house)
                row.source_lot_id = str(item)
                self.assertEqual(direct_schedule(row), {
                    "kind": "published_timetable", "session_start_at": row.event_at.isoformat(),
                    "at": f"2027-01-{day}T{clock}:00+00:00", "first_lot": first, "last_lot": last,
                    "source_url": "https://www.auktionshaus-franke.de/de/Zeitplan",
                })
                for change in (dict(event_at=row.event_at + timedelta(days=1)), dict(sale_url=row.sale_url + "1"),
                               dict(lot_number="1180A"), dict(source_lot_id="123"), dict(is_all_day=True)):
                    self.assertIsNone(direct_schedule(SimpleNamespace(**(vars(row) | change))))
        row = lot(house, "2027-01-15T10:40", "1180",
                  "https://www.auktionshaus-franke.de/de/objekte/au-75/ac-103/winterauktion_2027/historika-militaria?Lstatus=1")
        self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())
        self.assertEqual(direct_schedule(row)["session_start_at"], "2027-01-15T09:00:00+00:00")
        row.lot_number = "1181"
        self.assertIsNone(direct_schedule(row))

    def test_published_item_clocks_are_scoped_to_the_correct_sale_and_time(self):
        row = lot("Drouot", "2027-01-13T11:30", "424", "https://drouot.com/en/v/190148",
                  "https://drouot.com/en/l/12345678", house="Setdart.com")
        row.source_lot_id = "12345678"
        self.assertEqual(direct_schedule(row)["at"], "2027-01-13T17:22:00+00:00")
        row.sale_url = "https://drouot.com/en/v/189865"
        self.assertIsNone(direct_schedule(row))
        row.event_at = datetime(2026, 12, 30, 15, tzinfo=timezone.utc)
        row.lot_number = "6"
        self.assertEqual(direct_schedule(row), {"kind": "unavailable"})

        row = lot("EBTH", "2026-12-26T00:56", "ITMGK59788", "https://www.ebth.com/sales/89788-the-modern-mix",
                  "https://www.ebth.com/items/14698814-alexander-calder")
        row.source_lot_id = "14698814"
        self.assertEqual(direct_schedule(row)["at"], "2026-12-26T00:56:20+00:00")
        row.event_at += timedelta(minutes=1)
        self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())

        row = lot("Dorotheum", "2027-01-05T13:00", "15", "https://www.dorotheum.com/en/a/128185",
                  "https://www.dorotheum.com/en/l/10453798", house="Dorotheum · online print auctions")
        row.source_lot_id = "10453798"
        self.assertEqual(direct_schedule(row)["at"], "2027-01-05T13:05:00+00:00")
        row.event_at += timedelta(minutes=7)
        self.assertEqual(direct_schedule(row)["at"], row.event_at.isoformat())

    def test_timed_lots_are_not_running_order_estimates(self):
        for row, kind in (
            (lot("Fuji Arts", "2026-12-30T19:54", "1232858", "https://www.fujiarts.com/japanese-print-auctions",
                 "https://www.fujiarts.com/clearance-japanese-prints/2999/other/1232858-example"), "published_closing"),
            (lot("Fuji Arts", "2026-12-30T20:45", "1232909", "https://www.fujiarts.com/japanese-print-auctions",
                 "https://www.fujiarts.com/meiji-era-japanese-prints/kunichika/1232909-example"), "published_closing"),
            (lot("Pristine Auction", "2026-12-25T03:00", "13719838", "https://www.pristineauction.com/auction/type/daily",
                 "https://www.pristineauction.com/a13719838-example"), "scheduled_close"),
            (lot("Pristine Auction", "2026-12-27T03:00", "13302875", "https://www.pristineauction.com/auction/type/classic",
                 "https://www.pristineauction.com/a13302875-example"), "scheduled_close"),
            (lot("Fuji Arts", "2026-12-30T20:20", "1232884", "https://www.fujiarts.com/japanese-print-auctions",
                 "https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1232884-evening-cool"), "published_closing"),
            (lot("Fuji Arts", "2026-12-30T19:17", "1232805", "https://www.fujiarts.com/japanese-print-auctions",
                 "https://www.fujiarts.com/contemporary-japanese-prints/masao-ido/1232805-ine-no-funaya"), "published_closing"),
            (lot("EBTH", "2026-12-30T00:40:40", "ITMGV78874", "https://www.ebth.com/sales/89937-passport-stories",
                 "https://www.ebth.com/items/14698718-utagawa-kunisada"), "published_closing"),
            (lot("EBTH", "2026-12-30T01:13:40", "ITMGV76932", "https://www.ebth.com/sales/90131-grand-estates",
                 "https://www.ebth.com/items/14705141-offset-lithograph"), "published_closing"),
            (lot("Bukowskis", "2026-12-30T10:03", "1756208", "https://www.bukowskis.com/en/lots",
                 "https://www.bukowskis.com/en/lots/1756208-jean-hans-arp-untitled"), "published_closing"),
            (lot("Pristine Auction", "2026-12-24T03:00", "13666369", "https://www.pristineauction.com/auction/type/daily",
                 "https://www.pristineauction.com/a13666369-Joshua-Barton"), "scheduled_close"),
            (lot("Pristine Auction", "2026-12-30T03:00", "13716151", "https://www.pristineauction.com/auction/type/tristar",
                 "https://www.pristineauction.com/a13716151-Larry-Walker"), "scheduled_close"),
            (lot("Fuji Arts", "2026-12-23T19:37", "1231608", "https://www.fujiarts.com/japanese-print-auctions",
                 "https://www.fujiarts.com/edo-era-japanese-prints/hiroshige/1231608-mishima"), "published_closing"),
            (lot("Bruun Rasmussen", "2027-01-05T18:03:40", "2701/511", "https://bruun-rasmussen.dk/m/auctions/1008845",
                 "https://bruun-rasmussen.dk/m/lots/C71092DC8B6B"), "published_closing"),
            (lot("EBTH", "2026-12-24T00:52", "ITMA000OLT", "https://www.ebth.com/sales/89787-curated-modern-gallery",
                 "https://www.ebth.com/items/14691749-after-shepard-fairey-digital-print-proud-parents"), "published_closing"),
            (lot("Bukowskis", "2026-12-29T20:16", "1734305", "https://www.bukowskis.com/en/auctions/online/F947/lots",
                 "https://www.bukowskis.com/en/lots/1734305", house="Bukowskis · themed online auctions"), "published_closing"),
            (lot("Dorotheum", "2027-01-05T13:38", "116", "https://www.dorotheum.com/en/a/128185",
                 "https://www.dorotheum.com/en/l/10454101", house="Dorotheum · online print auctions"), "published_closing"),
            (lot("Strauss & Co", "2027-01-12T12:07", "7", "https://www.straussart.co.za/auctions/details/552-11-jan-2027",
                 "https://www.straussart.co.za/auctions/lot/552-11-jan-2027/7"), "published_closing"),
            (lot("Gardner Galleries", "2027-01-11T17:00", "3670", "https://www.gardnergalleries.com/auctions/227-holiday-art-auction",
                 "https://www.gardnergalleries.com/auctions/227/lot/29225-pablo-picasso-and-fernand-leger-poster-prints"), "scheduled_close"),
            (lot("Pristine Auction", "2026-12-25T03:00", "13302278", "https://www.pristineauction.com/auction/type/fine-art",
                 "https://www.pristineauction.com/a13302278-Monroe-POP-folio"), "scheduled_close"),
            (lot("Goldin", "2027-01-08T03:00", "41",
                 "https://goldin.co/buy?Auctions=202603-0420-4511-f6f2a533-81c2-4087-a247-6652bb57dd86",
                 "https://goldin.co/item/andy-warhols-signed-kiku-1983-feldman-schellmann-ii-307-screenprint-21ytlef"), "extended_bidding"),
            (lot("Heffel", "2027-01-29T00:00", "701", "https://www.heffel.com/online",
                 "https://www.heffel.com/online/LotDetails_E.aspx?Request=example"), "scheduled_close"),
        ):
            with self.subTest(source=row.source):
                self.assertIsNone(direct_estimate(row))
                self.assertEqual(direct_schedule(row), {
                    "kind": kind, "at": row.event_at.isoformat(), "lot_number": row.lot_number, "source_url": row.lot_url,
                })
                for change in (dict(lot_url="https://example.com/lot"), dict(auction_house="Another house"),
                               dict(event_at=row.event_at + timedelta(days=7)), dict(is_all_day=True)):
                    self.assertIsNone(direct_schedule(SimpleNamespace(**(vars(row) | change))))
