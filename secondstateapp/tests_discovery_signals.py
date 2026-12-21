from types import SimpleNamespace
from unittest import TestCase

from .calendar_discoveries import discovery_match


class DiscoverySignalTests(TestCase):
    def test_signature_or_numbering_alone_never_promotes_a_lot(self):
        for text in (
            "Hand-signed lithograph", "Numbered 7/15", "Print signed and numbered in pencil",
            "Hand-signed, limited edition", "Hand-signed 20/500", "Hand-signed, numbered 26/250",
            "Hand-signed, not an edition of 20", "Hand-signed etching, not numbered 5/22",
            "Hand-signed edition of 20–30", "Hand signed print, part 2 of 20",
            "Lithograph, pencil signed 264/595", "Pencil signed edition of 26",
            "Hand-signed limited-edition woodcut artist's proof", "Pencil signed print, AP 1/20",
            "Pencil signed, edition of 20, numbered 3/50", "Hand-signed print, edition of 1,500",
        ):
            with self.subTest(text=text):
                match = discovery_match(SimpleNamespace(title=text))
                self.assertEqual(match.signals, [])
                self.assertIsNone(match.rank)

    def test_qualified_small_run_from_catalog_title_and_medium(self):
        for text, size in (
            ("Hand‑signed lithograph, No. 8/20", 20),
            ("Print signed and dated in pencil, edition of 10", 10),
            ("Ink signed lower right, 5/22", 22),
            ("Signed in black ink, numbered 3/25", 25),
            ("Signed by hand, copy 4 of 5", 5),
            ("Signed and numbered 1/10 in pencil", 10),
            ("Signed and numbered 3/15 by hand", 15),
            ("Pencil-signed lithograph, edition of only 18", 18),
            ("Photograph signed in felt-tip pen, limited to 20", 20),
            ("Signée et numérotée au crayon, tirage à 15 exemplaires", 15),
            ("Firmado y numerado a lápiz, tirada de 22", 22),
            ("Firmata a matita, tiratura di 2", 2),
            ("Mit Bleistift signiert, Auflage von 12", 12),
            ("In potlood gesigneerd en genummerd 2/3", 3),
            ("Hand signed, numbered 4/5", 5),
            ("Hand signed, unnumbered, edition of 20", 20),
        ):
            with self.subTest(text=text):
                match = discovery_match(SimpleNamespace(title=text, medium="Etching"))
                self.assertEqual(match.signals, ["limited"])
                self.assertEqual(match.edition_size, size)
                self.assertIsNotNone(match.rank)

    def test_negative_or_ambiguous_signatures_do_not_qualify_small_editions(self):
        for text in (
            "Signed lithograph", "Signed and dated in plate", "Plate-signed",
            "Unsigned and unnumbered", "Not signed in ink.", "Not signed or numbered",
            "No pencil signature", "No graphite signature", "Non signée au crayon", "Not hand-signed",
            "Signed in pencil by the publisher", "Hand-signed by the estate",
            "Certificate signed in pencil", "Signed in pencil on a certificate",
            "Hand-signed letter", "Clipped ink signature", "Hand signed COA",
            "Neither hand-signed nor numbered", "Printed signature", "Facsimile of a pencil signature",
            "After a drawing, pencil signature printed in the plate", "Pencil inscription",
            "Reproduced ink signature", "Hand signed print, plate signed", "Hand-signed reproduction",
        ):
            with self.subTest(text=text):
                self.assertEqual(discovery_match(SimpleNamespace(title=text, medium="Edition of 20")).signals, [])
        lot = SimpleNamespace(medium=None, title=123, artist="Pencil signed", notes="numbered 7/20")
        self.assertEqual(discovery_match(lot).signals, [])
        self.assertEqual(discovery_match(SimpleNamespace(medium="Signed", title="in pencil, edition of 20")).signals, [])

    def test_dates_references_and_measurements_are_not_editions(self):
        for text in (
            "Numbered lithographic plates", "Numbered pages", "Pages numbered 12/20",
            "Page 2/15", "p. 4 / 20", "Plate 2/10", "Lot 15/20", "15/20 pages",
            "12/18/1990", "1788/1792", "1961 / 1964", "12/2026", "Dated 12/20", "Dated on 5/22", "3/4", "11/10",
            '8 3/4" x 11 1/2"', "12/20 cm", "Dimensions: 3/20", "12 × 4/20 mm", "Edition of 20 plates",
        ):
            with self.subTest(text=text):
                self.assertEqual(discovery_match(SimpleNamespace(medium="Hand signed etching", title=text)).signals, [])

    def test_historical_exception_dates_the_actual_impression(self):
        for text in ("Old Master", "Kollwitz (1867–1945)", "Rembrandt, 1640", "Printed in 1939",
                     "Printed in 1925, restrike", "First published in 1850, 2025", "Issued 1917, facsimile"):
            with self.subTest(text=text):
                self.assertEqual(discovery_match(SimpleNamespace(medium="Etching, edition of 20", title=text)).signals, [])
        for text in ("Printed in 1918", "Published 1897", "Issued 1938"):
            with self.subTest(text=text):
                match = discovery_match(SimpleNamespace(medium="Unsigned etching, edition of 20", title=text))
                self.assertEqual(match.signals, ["limited"])
