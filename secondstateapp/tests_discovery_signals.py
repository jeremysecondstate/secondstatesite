from types import SimpleNamespace
from unittest import TestCase

from .calendar_discoveries import catalog_signals


class DiscoverySignalTests(TestCase):
    def test_signals_are_ordered_unique_and_use_only_the_catalog_fields(self):
        lot = SimpleNamespace(title="Hand‑signed lithograph", medium="No. 8/30, pencil signed")
        self.assertEqual(catalog_signals(lot), ["signed", "numbered"])
        lot = SimpleNamespace(medium=None, title=123, artist="Pencil signed", notes="numbered 7/40")
        self.assertEqual(catalog_signals(lot), [])
        self.assertEqual(catalog_signals(SimpleNamespace(medium="Signed", title="in pencil")), [])

    def test_signature_needs_a_writing_method(self):
        for text in (
            "Print signed and dated in pencil", "Ink signed lower right", "Signed in black ink",
            "Signed by hand", "Pencil-signed lithograph", "Photograph signed in felt-tip pen",
            "Signée en bas à droite au graphite", "Firmata a matita", "Mit Bleistift signiert",
        ):
            with self.subTest(text=text):
                self.assertEqual(catalog_signals(SimpleNamespace(medium=text)), ["signed"])

    def test_explicit_catalog_numbering_and_edition_fractions(self):
        for text in (
            "Print, signed and numbered", "Lithograph, 26/250", "Etching, numbered 7/15",
            "Impression 1 / 10", "Screenprint, number 46 of 270", "No. 8/30",
            "Numbered 14/2000", "Numbered 38/125 in pencil", "Ed. 3/10",
            "Signed on the plate, numbered in pencil", "Signed with estate stamp (not hand-signed), 200/300",
        ):
            with self.subTest(text=text):
                self.assertEqual(catalog_signals(SimpleNamespace(medium=text)), ["numbered"])

    def test_joint_descriptions(self):
        for text in (
            "Signed and numbered in pencil", "Pencil signed lower right, edition 3/35",
            "Signée et numérotée au crayon", "Firmado y numerado a lápiz",
            "Handsigniert und nummeriert", "In potlood gesigneerd en genummerd",
        ):
            with self.subTest(text=text):
                self.assertEqual(catalog_signals(SimpleNamespace(title=text)), ["signed", "numbered"])

    def test_negative_or_ambiguous_descriptions(self):
        for text in (
            "Signed lithograph, edition of 100", "Signed and dated in plate", "Plate-signed",
            "Unsigned and unnumbered", "Not signed in ink. Not numbered.", "Not signed or numbered",
            "No pencil signature", "Non signée au crayon, non numérotée", "Not hand-signed",
            "Certificate signed in pencil", "Signed in pencil on a certificate",
            "Hand-signed letter", "Clipped ink signature",
            "Neither hand-signed nor numbered", "Non signée ni numérotée", "Printed signature", "Facsimile of a pencil signature", "Reproduced ink signature",
            "After a drawing, pencil signature printed in the plate", "Pencil inscription",
            "Numbered lithographic plates", "Numbered pages", "Pages numbered 12/50",
            "Page 2/150", "p. 40 / 50", "Plate 2/100", "Lot 15/100", "15/100 pages",
            "12/18/1990", "1788/1792", "1961 / 1964", "12/2026", "Dated 12/85", "3/4", "110/100",
            '8 3/4" x 11 1/2"', "23/50 cm", "Dimensions: 33/50", "12 × 40/50 mm",
        ):
            with self.subTest(text=text):
                self.assertEqual(catalog_signals(SimpleNamespace(medium=text)), [])

    def test_conflicting_fields_suppress_only_the_disputed_signal(self):
        lot = SimpleNamespace(title="Hand-signed print 21/50", medium="Signed in the plate only")
        self.assertEqual(catalog_signals(lot), ["numbered"])
        lot = SimpleNamespace(title="Numbered 25/75", medium="Signed in ink, unnumbered")
        self.assertEqual(catalog_signals(lot), ["signed"])
