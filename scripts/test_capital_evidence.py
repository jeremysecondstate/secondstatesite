from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import capital_evidence as evidence


class EvidenceTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.books = Path(tmp.name, "books")
        self.books.mkdir()
        self.cache = Path(tmp.name, "cache")
        self.cache.mkdir()

    def put(self, name, body):
        path = self.books / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        return sha256(body).hexdigest()

    def scan(self):
        result = evidence.build_evidence(self.books, self.cache)
        json.dumps(result, allow_nan=False)
        return result

    def test_archive_scope_and_byte_duplicates(self):
        for path in ("SUPREME.xlsm", "SS TRANSACTIONS.gsheet", "Second State Books — General Ledger.xlsm",
                     "_BOOKKEEPING/backups/old.xlsm", "_BOOKKEEPING/runs/a/b.csv", "MISC/page_files/icon.png"):
            self.put(path, b"ignored")
        self.put("MISC/page.html", b"<p>example</p>")
        self.put("_BOOKKEEPING/evidence/notes.json", b'{"record": "private value"}')
        self.put("EXPENSES/other.txt", b"same receipt")
        self.put("EXPENSES/copy.txt", b"same receipt")
        result = self.scan()
        self.assertEqual((result["total"], result["unique"], result["duplicates"]), (4, 3, 1))
        self.assertEqual(sum(result["excluded"].values()), 6)
        other = next(r for r in result["files"] if r["duplicate_of"])
        self.assertEqual(other["duplicate_of"], "EXPENSES/copy.txt")
        self.assertNotIn("private value", json.dumps(result))
        self.assertNotIn("private value", (self.cache / "cache.json").read_text())

    def test_email_amount_date_and_cache_invalidation(self):
        msg = (b"Subject: Receipt\nContent-Type: text/plain\n\n"
               b"ChatGPT Pro\nDate paid April 3, 2026\nAmount paid $123.00\n")
        key = self.put("EXPENSES/billing.eml", msg)
        row = self.scan()["files"][0]
        self.assertEqual((row["date"], row["amount"], row["currency"]), ("2026-04-03", 123, "USD"))
        self.assertEqual(row["purpose"], "ChatGPT Pro subscription")
        (self.cache / "reviewed.json").write_text(json.dumps({key: {"purpose": "Verified service"}}))
        with patch.object(evidence, "_read_document", side_effect=AssertionError):
            self.assertEqual(self.scan()["files"][0]["purpose"], "Verified service")
        self.put("EXPENSES/billing.eml", msg.replace(b"123", b"125"))
        changed = self.scan()["files"][0]
        self.assertFalse(changed["reviewed"])
        self.assertEqual(changed["amount"], 125)

    def test_unknown_or_ambiguous_totals_are_not_billed(self):
        for source in ("Total $1.00\nAmount paid $2.00", "Total: $90.00 CAD", "Amount due $0.00",
                       "Total $25.00 GBP", "Subtotal $120.00", "USD 12.00"):
            self.assertEqual(evidence._billed_amount(source), (None, None))
        self.assertEqual(evidence._billed_amount("Invoice Total £1,234.56"), (1234.56, "GBP"))
        self.assertEqual(evidence._billed_amount("Total €20.01"), (20.01, "EUR"))

    def test_sensitive_source_and_copy_are_protected(self):
        body = b"one private record"
        digest = self.put("LLC STUFF/original.txt", body)
        self.put("EXPENSES/copy.txt", body)
        url = "https://drive.google.com/file/d/example/view"
        source = [{"relative": r"EXPENSES\copy.txt", "drive_url": url, "drive_id": "example", "sha256": digest}]
        self.put("_BOOKKEEPING/source-register.json", json.dumps(source).encode())
        (self.cache / "reviewed.json").write_text(json.dumps({digest: {"restricted": False, "url": url}}))
        result = self.scan()
        self.assertEqual(result["register_matches"], 1)
        self.assertEqual(result["restricted_count"], 2)
        self.assertTrue(all(row["url"] is None for row in result["files"]))
        self.assertNotIn(body.decode(), json.dumps(result))

    def test_register_only_matches_exact_versions_and_valid_google_links(self):
        digest = self.put("MISC/invoice.txt", b"Invoice")
        record = {"relative": "MISC/invoice.txt", "sha256": digest, "drive_id": "demo",
                  "drive_url": "https://drive.google.com.example.net/file/d/demo/view"}
        self.put("_BOOKKEEPING/source-register.json", json.dumps([record]).encode())
        self.assertIsNone(self.scan()["files"][0]["url"])
        record["drive_url"] = "https://drive.google.com/file/d/demo/view?usp=drivesdk"
        self.put("_BOOKKEEPING/source-register.json", json.dumps([record]).encode())
        self.assertEqual(self.scan()["files"][0]["url"], record["drive_url"])
        self.put("MISC/invoice.txt", b"Revised invoice")
        self.assertIsNone(self.scan()["files"][0]["url"])

    def test_parser_failure_is_visible_and_retries(self):
        self.put("MISC/scan.txt", b"document")
        with patch.object(evidence, "_read_document", side_effect=ValueError("sensitive reason")):
            failed = self.scan()["files"][0]
        self.assertEqual(failed["kind"], "Unverified")
        self.assertNotIn("sensitive reason", json.dumps(failed))
        self.assertTrue(failed["flags"])
        self.assertEqual(self.scan()["files"][0]["method"], "TXT")

    def test_disconnected_mount_and_cache_in_books_fail_closed(self):
        with self.assertRaises(ValueError):
            self.scan()
        self.put("MISC/reference.txt", b"record")
        with self.assertRaises(ValueError):
            evidence.build_evidence(self.books, self.books / "output")

    def test_native_pointer_and_source_export_are_distinct(self):
        self.put("VENMO/period.gsheet", b"opaque")
        self.put("VENMO/period.csv", b"Date,Type,Amount (total)\n01/02/2026,Payment,+ $100.00\n")
        rows = self.scan()["files"]
        self.assertEqual(rows[1]["flags"], ["Check native document"])
        self.assertFalse(rows[0]["flags"])
        self.assertIsNone(rows[0]["amount"])
