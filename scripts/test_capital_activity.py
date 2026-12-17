from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from scripts import capital_activity as activity


def _fixture():
    """Small synthetic OOXML parts, no downloaded ledger, live IDs or sheet URLs."""
    ns = activity._NS[1:-1]
    rel = activity._RID[1:-3]
    account = "Test checking 0001"
    transactions = {
        "checked": "2026-01-24T11:11:00Z",
        "rows": [
            ["", "Stationery", 7, "USD", account, "alias", "Posted", "office"],
            ["2026-01-22", "Transfer", -25, "USD", account, "pending", "Pending", "transfer"],
        ],
    }
    archive = BytesIO()
    with ZipFile(archive, "w", ZIP_DEFLATED) as pkg:
        pkg.writestr("xl/workbook.xml", f"""
          <workbook xmlns="{ns}" xmlns:r="{rel}">
            <sheets><sheet name="Chase Activity Raw" r:id="rId1"/></sheets>
            <definedNames><definedName name="view">'Chase Activity Raw'!$A$8:$AG$10</definedName></definedNames>
          </workbook>""")
        pkg.writestr("xl/_rels/workbook.xml.rels",
                     '<Relationships><Relationship Id="rId1" Target="worksheets/sheet3.xml"/></Relationships>')
        pkg.writestr("xl/worksheets/_rels/sheet3.xml.rels",
                     '<Relationships><Relationship Id="rId2" Target="../tables/table4.xml"/></Relationships>')
        pkg.writestr("xl/tables/table4.xml", f"""
          <table xmlns="{ns}" name="ChaseActivitySource" ref="A8:AG10"><autoFilter ref="A8:AG10"/></table>""")
        cells = {
            3: dict(A="archive counts"),
            6: dict(A="source notes"),
            8: dict(G="Transaction ID", S="Amount Raw", AE="Duplicate Review"),
            9: dict(A="key1", F="0001", G="original", K="posted", L="2026-01-10", Q="Stationery",
                    S=7, T="USD", AE="Current source ID alias matches. Retained as an alias."),
            10: dict(A="key2", E=account, F="0001", G="pending", K="pending", L="2026-01-22",
                     Q="Transfer", S=-25, T="USD", AE="Keep this note.",
                     AA="https://docs.google.com/spreadsheets/d/example/edit#gid=0&amp;range=A3:H3"),
            11: {},
        }
        body = ""
        for n, values in cells.items():
            body += f'<row r="{n}">'
            for k, v in values.items():
                if isinstance(v, str):
                    body += f'<c r="{k}{n}" t="inlineStr"><is><t>{v}</t></is></c>'
                else:
                    body += f'<c r="{k}{n}"><v>{v}</v></c>'
            body += "</row>"
        pkg.writestr("xl/worksheets/sheet3.xml", f"""
          <worksheet xmlns="{ns}" xmlns:r="{rel}">
            <sheetData>{body}</sheetData><autoFilter ref="$A$8:$AG$10"/>
            <tableParts><tablePart r:id="rId2"/></tableParts>
          </worksheet>""")
        pkg.writestr("xl/worksheets/sheet1.xml", b"unrelated journal")
        pkg.writestr("xl/vbaProject.bin", b"unchanged macro bytes")
    return archive.getvalue(), transactions


class ChaseStagingTests(TestCase):
    def setUp(self):
        self.raw, self.data = _fixture()

    def test_alias_legacy_blank_date_and_noop(self):
        counts = activity.audit_coverage(BytesIO(self.raw), self.data)
        self.assertEqual(counts["aliases"], 1)
        self.assertEqual(counts["matched"], 2)
        self.assertEqual(counts["missing"], 0)
        self.assertIsNone(activity._staged_bytes(self.raw, self.data, "hash")[1])

    def test_posted_and_pending_with_provider_link_are_idempotent(self):
        posted = self.data["rows"][1]
        posted[5:7] = ["new-id", "Posted"]
        self.data["links"] = {"new-id": "pending"}
        self.data["rows"].append([46045, "=Test & store", 3.50, "USD", posted[4], "newer", "Pending", "other"])
        counts, result = activity._staged_bytes(self.raw, self.data, "digest")
        self.assertEqual(counts["missing"], 2)
        with ZipFile(BytesIO(result)) as package:
            archive = activity._Archive(package)
            self.assertEqual(archive.end, 12)
            self.assertEqual(archive.records[10]["K"], "pending")
            self.assertIn("Superseded", archive.records[10]["AC"])
            self.assertIn("Keep this note.", archive.records[10]["AE"])
            self.assertEqual(archive.records[10]["AD"], archive.records[11]["A"])
            self.assertEqual(archive.records[11]["AD"], "key2")
            self.assertEqual(archive.records[11]["H"], "pending")
            self.assertEqual(archive.records[12]["AB"], "digest")
            self.assertEqual(archive.records[12]["Q"], "=Test & store")
            self.assertNotIn(b"<f>", package.read(archive.sheet_path))
            self.assertIn(b"$A$8:$AG$12", package.read(archive.sheet_path))
            self.assertIn(b"$A$8:$AG$12", package.read("xl/workbook.xml"))
            self.assertEqual(package.read(archive.table_path).count(b"A8:AG12"), 2)
            self.assertEqual(package.read("xl/vbaProject.bin"), b"unchanged macro bytes")
            self.assertEqual(package.read("xl/worksheets/sheet1.xml"), b"unrelated journal")
        verified, second = activity._staged_bytes(result, self.data, "digest")
        self.assertEqual(verified["matched"], 3)
        self.assertIsNone(second)

    def test_reject_truncation_ambiguous_links_and_conflicts(self):
        for column, value in ((2, -24), (3, "EUR"), (4, "Different account"), (5, "alias"),
                              (5, "changed-id"), (6, "Posted")):
            with self.subTest(column=column, value=value):
                _, data = _fixture()
                data["rows"][1][column] = value
                with self.assertRaises(ValueError):
                    activity._staged_bytes(self.raw, data, "digest")
        self.data["rows"].pop()
        with self.assertRaises(ValueError):
            activity._staged_bytes(self.raw, self.data, "digest")

    def test_staged_file_only_and_source_hashes(self):
        with TemporaryDirectory() as directory:
            base = Path(directory).resolve()
            private = base / "private_data"
            private.mkdir()
            ledger, snapshot, output = base / "original.xlsm", base / "source.json", private / "staged.xlsm"
            ledger.write_bytes(self.raw)
            snapshot.write_text(json.dumps(self.data), encoding="utf-8")
            with patch.object(activity, "_STAGING", private):
                self.assertIsNone(activity.stage(ledger, snapshot, output)["staged_sha256"])
                self.assertFalse(output.exists())
                self.data["rows"].append(["2026-01-23", "Paper", 12, "USD", self.data["rows"][0][4],
                                          "another", "Posted", "office"])
                snapshot.write_text(json.dumps(self.data), encoding="utf-8")
                with self.assertRaises(ValueError):
                    activity.stage(ledger, snapshot, base / "outside.xlsm")
                summary = activity.stage(ledger, snapshot, output)
                self.assertEqual(ledger.read_bytes(), self.raw)
                self.assertEqual(summary["ledger_sha256"], sha256(self.raw).hexdigest())
                self.assertEqual(summary["transactions_sha256"], sha256(snapshot.read_bytes()).hexdigest())
                self.assertEqual(summary["staged_sha256"], sha256(output.read_bytes()).hexdigest())
                with self.assertRaises(ValueError):
                    activity.stage(ledger, snapshot, output)
