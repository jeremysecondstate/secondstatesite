"""HTTP and storage checks with a disposable signing key, private root and no DB."""
import hashlib
import json
import os
import re
import time
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth.models import AnonymousUser
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase
from django.urls import reverse

from . import capital_snapshot as snapshot


def _user(staff=True, active=True):
    return SimpleNamespace(is_authenticated=True, is_staff=staff, is_active=active, username="tester")


class CapitalSyncTests(SimpleTestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.private = root / "private"
        self.old = self.private / "supreme" / "legacy.xlsx"
        self.key = Ed25519PrivateKey.generate()
        self.enterContext(patch.dict(os.environ, {
            "CAPITAL_PUBLIC_KEY": self.key.public_key().public_bytes_raw().hex(),
            "SUPREME_PRIVATE_DATA_ROOT": str(self.private),
            "SUPREME_WORKBOOK_PATH": str(self.old),
        }))
        static = root / "static"
        static.mkdir()
        self.enterContext(self.settings(STATIC_ROOT=static, MEDIA_ROOT=root / "media"))
        self.path = self.private / "capital" / "books.json"
        self.assertEqual(snapshot.location(), self.path)
        self.dashboard = reverse("capital_dashboard")
        self.sync = reverse("capital_sync")
        self.signer_client = Client(enforce_csrf_checks=True)
        partner = {"name": "Private fixture", "capital": 10, "capital_share": 1, "profit": 2,
                   "contributions": 8, "adjustments": 0, "payouts": 0}
        self.payload = {
            "schema": 1,
            "generated": int(time.time()),
            "internal": {
                "partners": [partner], "cycles": [{"name": "Winter", "partners": [partner.copy()]}],
                "inventories": [{"sheet": "Winter Inventory", "items": [{"id": "art"}], "count": 1}],
                "sales": [{"date": "2024-01-01", "cycle": "Winter", "net": 10, "profit": 2,
                           "allocations": {"Private fixture": 2}}], "contributions": [],
                "payouts": [], "subscriptions": [], "warnings": [],
                "totals": {"capital": 10, "profit": 2, "contributions": 8, "adjustments": 0,
                           "payouts": 0, "net": 10, "hammer": 10, "commission": 0, "basis": 8, "restoration": 0},
            },
            "ledger": {
                "journal": [{"id": "JE", "debit": 1, "credit": 0}, {"id": "JE", "debit": 0, "credit": 1}],
                "accounts": [{"name": "Cash", "debit": 1, "credit": 0, "balance": 1},
                             {"name": "Income", "debit": 0, "credit": 1, "balance": 1}],
                "monthly": [{"month": "2024-01", "sales": 1, "cogs": 0, "expenses": 0,
                             "other_income": 0, "net_income": 1}], "inventory": [], "sales": [],
                "receipts": [], "spending": [], "activity": [], "platforms": [], "reconciliation": [],
                "warnings": [], "unbalanced": [],
                "totals": {"assets": 1, "cash": 1, "inventory": 0, "receivables": 0,
                           "liabilities": 0, "clearing": 0, "equity": 1, "debits": 1, "credits": 1,
                           "journal_lines": 2, "journal_entries": 1, "receipts": 0, "posted": 0, "pending": 0,
                           "sales_count": 0, "inventory_count": 0, "receipt_gaps": 0, "superseded": 0,
                           "posted_after_cash": 0, "posted_after_cash_net": 0, "unreconciled_months": 0,
                           "sales": 1, "cogs": 0, "gross_profit": 1, "expenses": 0, "other_income": 0,
                           "net_income": 1, "unbalanced_entries": 0,
                           "trial_difference": 0, "balance_difference": 0, "saved_mismatches": 0},
            },
            "evidence": {"files": [{"path": "fixture.pdf", "flags": [], "restricted": True}],
                         "categories": {}, "total": 1, "unique": 1, "duplicates": 0,
                         "restricted_count": 1, "review_count": 0},
            "coverage": {"rows": 0, "posted": 0, "pending": 0, "matched": 0, "aliases": 0,
                         "missing": 0, "conflicts": 0, "absent": 0, "checked": "2024-01-01T10:00:00Z"},
            "confirmations": [],
            "sources": {k: {"name": k, "url": f"https://drive.google.com/file/d/{k}/view"}
                        for k in ("internal", "ledger", "transactions", "folder")},
        }

    def body(self, **changes):
        return json.dumps({**self.payload, **changes}, ensure_ascii=False).encode()

    def sign(self, body):
        return self.key.sign(snapshot.DOMAIN + body).hex()

    def post(self, body, signature=None, content_type="application/json"):
        return self.signer_client.post(
            self.sync, data=body, content_type=content_type,
            HTTP_X_CAPITAL_SIGNATURE=self.sign(body) if signature is None else signature,
        )

    def assert_private(self, response, status=200):
        self.assertEqual(response.status_code, status)
        directives = response["Cache-Control"].split(", ")
        self.assertIn("private", directives)
        self.assertIn("no-store", directives)

    def test_only_active_staff_can_read_before_or_after_sync(self):
        for synced in (False, True):
            if synced:
                self.assert_private(self.post(self.body()))
            for user in (AnonymousUser(), _user(staff=False), _user(active=False)):
                with self.subTest(synced=synced, user=user), patch(
                    "django.contrib.auth.middleware.get_user", return_value=user
                ), patch.object(snapshot, "read") as read:
                    for method in (self.client.get, self.client.post):
                        response = method(self.dashboard)
                        self.assert_private(response, 302)
                        self.assertIn(reverse("admin:login"), response.url)
                        self.assertNotIn(b"Private fixture", response.content)
                    read.assert_not_called()

    def test_legacy_upload_is_retired_as_soon_as_a_snapshot_exists(self):
        with patch("django.contrib.auth.middleware.get_user", return_value=_user()), patch(
            "secondstateapp.capital_dashboard_views.build_dashboard", return_value=None
        ) as build:
            response = self.client.get(self.dashboard)
            self.assert_private(response)
            self.assertTemplateUsed(response, "capital/dashboard_supreme.html")
            self.assertContains(response, 'name="workbook"')
            response = self.client.post(self.dashboard, {
                "workbook": SimpleUploadedFile("sample.xlsx", b"legacy"),
            })
            self.assert_private(response)
            build.assert_called_with(workbook_path=self.old)
            self.assertEqual(self.old.read_bytes(), b"legacy")
            self.assert_private(self.post(self.body()))
            response = self.client.post(self.dashboard, {
                "workbook": SimpleUploadedFile("sample.xlsx", b"replacement"),
            })
            self.assert_private(response, 405)
            self.assertEqual(self.old.read_bytes(), b"legacy")
            self.assertEqual(self.path.read_bytes(), self.body())

    def test_staff_page_escapes_workbook_strings_and_forbids_external_scripts(self):
        marker = '</script><script>alert("A&B")</script><img src=x onerror=alert(1)>'
        self.payload["ledger"]["journal"][0]["description"] = marker
        self.assert_private(self.post(self.body()))
        with patch("django.contrib.auth.middleware.get_user", return_value=_user()):
            response = self.client.get(self.dashboard)
            self.assert_private(response)
            self.assert_private(self.client.head(self.dashboard))
        self.assertTemplateUsed(response, "capital/books.html")
        self.assertNotContains(response, marker)
        self.assertNotContains(response, 'name="workbook"')
        self.assertContains(response, 'data-book="internal"')
        self.assertContains(response, 'data-book="ledger"')
        self.assertEqual(response["Referrer-Policy"], "no-referrer")
        self.assertIn("noindex", response["X-Robots-Tag"])
        directives = response["Content-Security-Policy"].split("; ")
        for required in ("script-src 'self'", "object-src 'none'", "frame-ancestors 'none'"):
            self.assertIn(required, directives)
        block = re.search(r'<script id="book-data" type="application/json">(.*?)</script>',
                          response.content.decode(), re.S)
        self.assertIsNotNone(block)
        self.assertEqual(json.loads(block[1]), self.payload)

    def test_write_only_endpoint_requires_signature_even_for_staff(self):
        body = self.body()
        self.assert_private(self.signer_client.get(self.sync), 405)
        self.assert_private(self.post(body, content_type="text/plain"), 415)
        wrong = Ed25519PrivateKey.generate().sign(snapshot.DOMAIN + body).hex()
        with patch("django.contrib.auth.middleware.get_user", return_value=_user()):
            for signature in ("", "!", "z" * 128, self.sign(body + b" "), self.key.sign(body).hex(), wrong):
                with self.subTest(signature=signature[:4]):
                    response = self.post(body, signature)
                    self.assert_private(response, 403)
                    self.assertNotIn(b"Private fixture", response.content)
        self.assertFalse(self.path.exists())
        # An anonymous signed request succeeds with CSRF checks enabled.
        response = self.post(body)
        self.assert_private(response)
        self.assertEqual(response.json(), {"sha256": hashlib.sha256(body).hexdigest()})
        self.assertEqual(self.path.read_bytes(), body)
        self.assert_private(self.signer_client.get(self.sync), 405)

    def test_retries_are_idempotent_and_older_snapshots_cannot_replace_newer_ones(self):
        first = self.body()
        second = self.body(generated=self.payload["generated"] + 1)
        previous = self.path.with_suffix(".previous")
        self.assert_private(self.post(first))
        self.assert_private(self.post(first))
        self.assertFalse(previous.exists())
        self.assert_private(self.post(first + b" "), 409)
        self.assert_private(self.post(second))
        self.assert_private(self.post(first), 409)
        self.assert_private(self.post(second))
        self.assertEqual(previous.read_bytes(), first)
        self.assertEqual(self.path.read_bytes(), second)

    def test_invalid_signed_payloads_preserve_last_good_snapshot(self):
        original = self.body()
        self.assert_private(self.post(original))
        now = self.payload["generated"]
        self.assert_private(self.post(self.body(generated=now - 600)), 403)
        self.assert_private(self.post(self.body(generated=now + 600)), 403)
        self.payload["generated"] += 1
        for body in (b"{", b"{}", self.body(schema=2), self.body(evidence={"files": []}),
                     self.body(sources={}), self.body(generated="today")):
            with self.subTest(body=body[:20]):
                self.assert_private(self.post(body), 400)
        self.payload["ledger"]["totals"]["assets"] = float("nan")
        self.assert_private(self.post(self.body()), 400)
        with patch.object(snapshot, "LIMIT", 8):
            self.assert_private(self.post(self.body()), 413)
        with self.settings(DATA_UPLOAD_MAX_MEMORY_SIZE=8):
            self.assert_private(self.post(self.body()), 413)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(self.path.with_suffix(".previous").exists())

    def test_signed_incomplete_or_unsafe_snapshots_cannot_displace_working_views(self):
        original = self.body()
        self.assert_private(self.post(original))
        invalid = [
            (("schema",), True),
            (("internal", "partners", 0, "capital"), False),
            (("internal", "sales", 0, "allocations"), {"Unknown": 2}),
            (("internal", "cycles", 0, "partners"), []),
            (("internal", "inventories", 0, "items"), []),
            (("internal", "payouts"), [{"payments": "wrong"}]),
            (("internal", "subscriptions"), [None]),
            (("internal", "contributions"), [{"date": 42100}]),
            (("ledger", "journal"), [{"debit": 1, "credit": 0}]),
            (("ledger", "monthly", 0, "sales"), "1"),
            (("ledger", "activity"), [{"amount": float("inf")}]),
            (("evidence", "files", 0, "flags"), [None]),
            (("evidence", "files", 0, "amount"), "invalid"),
            (("evidence", "files", 0, "url"), "https://drive.google.com/file/d/restricted/view"),
            (("sources", "folder", "url"), "https://drive.google.com.example.com/drive/folders/abc"),
            (("confirmations",), [{"url": "javascript:alert(1)"}]),
        ]
        for keys, value in invalid:
            with self.subTest(keys=keys):
                candidate = deepcopy(self.payload)
                candidate["generated"] += 1
                target = candidate
                for key in keys[:-1]:
                    target = target[key]
                target[keys[-1]] = value
                self.assert_private(self.post(json.dumps(candidate).encode()), 400)
        for section, key in [(None, "confirmations"), (None, "coverage"), ("internal", "sales"),
                             ("ledger", "receipts"), ("sources", "transactions")]:
            with self.subTest(section=section, key=key):
                candidate = deepcopy(self.payload)
                candidate["generated"] += 1
                del (candidate[section] if section else candidate)[key]
                self.assert_private(self.post(json.dumps(candidate).encode()), 400)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(self.path.with_suffix(".previous").exists())

    def test_failed_atomic_replace_keeps_original_and_releases_lock_for_retry(self):
        original = self.body()
        update = self.body(generated=self.payload["generated"] + 1)
        self.assert_private(self.post(original))
        replace = os.replace

        def fail_current(src, dest):
            if dest == self.path:
                raise OSError("Simulated disk failure")
            return replace(src, dest)

        with patch.object(snapshot.os, "replace", side_effect=fail_current):
            with self.assertRaisesRegex(OSError, "Simulated disk failure"):
                snapshot.accept(update, self.sign(update))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.path.with_suffix(".previous").read_bytes(), original)
        self.assertFalse(list(self.path.parent.glob("tmp*")))
        self.assert_private(self.post(update))
        self.assertEqual(self.path.read_bytes(), update)
