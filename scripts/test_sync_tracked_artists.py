"""Offline checks for the tracked artist worker preflight."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import requests

if __package__:
    from . import sync_tracked_artists as sync
else:
    import sync_tracked_artists as sync


class TrackingPreflightTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        docs = root / "docs"
        docs.mkdir()
        self.files = (docs / "artist-links.html", docs / "invaluable-bulk-artists.md")
        self.old = (b"old html\r\n", b"old roster\r\n")
        self.new = (b"new html\r\n", b"new roster\r\n")
        for path, data in zip(self.files, self.old):
            path.write_bytes(data)
        self.names = ["Man Ray", "Marino Marini"]
        self.enterContext(patch.object(sync, "ROOT", root))
        self.enterContext(patch.object(sync, "connection", return_value=(
            "https://site.example/calendar/reconciliation/", {"X-API-KEY": "private-test-value"},
        )))
        self.get = self.enterContext(patch.object(sync.requests, "get"))
        self.get.return_value.status_code = 200
        self.get.return_value.json.return_value = {"ok": True, "artists": self.names}
        self.render = self.enterContext(patch.object(sync, "render_tracking_files", return_value=self.new))

    def run_cli(self, *args):
        stdout, stderr = StringIO(), StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = sync.main(args)
        self.assertNotIn("private-test-value", stdout.getvalue() + stderr.getvalue())
        return code, json.loads(stdout.getvalue()) if stdout.getvalue() else None

    def snapshot(self):
        return tuple(p.read_bytes() for p in self.files)

    def test_check_then_refresh_and_noop(self):
        code, report = self.run_cli("--check")
        self.assertEqual(code, 1)
        self.assertEqual(self.snapshot(), self.old)
        self.assertEqual(report["artists"], self.names)
        self.assertEqual(report["count"], 2)
        self.assertFalse(report["noop"])
        self.get.assert_called_once_with(
            "https://site.example/calendar/tracked-artists/", headers={"X-API-KEY": "private-test-value"},
            timeout=(10, 60), allow_redirects=False,
        )
        self.render.assert_called_once_with(*self.old, self.names)
        self.assertEqual(self.run_cli()[0], 0)
        self.assertEqual(self.snapshot(), self.new)
        self.render.return_value = self.new
        with patch.object(sync, "atomic_write_text") as write:
            self.assertEqual(self.run_cli("--check")[0], 0)
            self.assertTrue(self.run_cli()[1]["noop"])
            write.assert_not_called()

    def test_bad_response_cannot_overwrite_files_or_leak_credentials(self):
        for payload in [[], {"ok": 1, "artists": self.names}, {"ok": True},
                        *({"ok": True, "artists": x} for x in (
                            [], "Man Ray", [1], [" "], ["Man\nRay"], ["Man Ray", "Ray, Man"],
                        ))]:
            with self.subTest(payload=payload):
                self.get.return_value.json.return_value = payload
                self.assertEqual(self.run_cli(), (2, None))
        self.get.return_value.status_code = 302
        self.assertEqual(self.run_cli(), (2, None))
        self.get.side_effect = requests.RequestException("private-test-value")
        self.assertEqual(self.run_cli(), (2, None))
        self.render.assert_not_called()
        self.assertEqual(self.snapshot(), self.old)

    def test_concurrent_edit_is_preserved(self):
        def edit(*args):
            self.files[0].write_bytes(b"separate changes")
            return self.new

        self.render.side_effect = edit
        self.assertEqual(self.run_cli(), (2, None))
        self.assertEqual(self.snapshot(), (b"separate changes", self.old[1]))

    def test_second_write_failure_restores_first(self):
        write = sync.atomic_write_text

        def fail_on_roster(path, text):
            if path == self.files[1]:
                raise OSError("write failed")
            write(path, text)

        with patch.object(sync, "atomic_write_text", side_effect=fail_on_roster):
            self.assertEqual(self.run_cli(), (2, None))
        self.assertEqual(self.snapshot(), self.old)


if __name__ == "__main__":
    unittest.main()
