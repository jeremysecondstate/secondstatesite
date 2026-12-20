"""Refresh local BULK-3A bookmarks and the Calendar artist table before collection."""

import argparse
import json
from pathlib import Path
import sys
from urllib.parse import urljoin

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalogapp.artist_tracking_exports import render_tracking_files
from catalogapp.artprice_artist_links import artist_identity_key
from catalogapp.artprice_link_backfill import atomic_write_text
from scripts.calendar_reconciliation import connection


def fetch_artists():
    endpoint, headers = connection()
    response = requests.get(
        urljoin(endpoint, "../tracked-artists/"), headers=headers, timeout=(10, 60), allow_redirects=False,
    )
    if response.status_code != 200:
        raise RuntimeError(f"Calendar returned HTTP {response.status_code}.")
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise ValueError("Invalid Calendar response.")
    names = payload.get("artists")
    if not isinstance(names, list) or not names:
        raise ValueError("Missing Calendar artist list.")
    seen = set()
    for name in names:
        if not isinstance(name, str) or not 2 <= len(name) <= 160 or name != name.strip() or not name.isprintable():
            raise ValueError("Invalid artist name.")
        key = artist_identity_key(name)
        if not key or key in seen:
            raise ValueError("Empty or duplicate artist identity.")
        seen.add(key)
    return names


def refresh(docs, *, check):
    paths = (docs / "artist-links.html", docs / "invaluable-bulk-artists.md")
    before = tuple(path.read_bytes() for path in paths)
    names = fetch_artists()
    after = render_tracking_files(*before, names)
    changed = [path.name for path, old, new in zip(paths, before, after) if old != new]
    if tuple(path.read_bytes() for path in paths) != before:
        raise RuntimeError("Local artist files changed during preflight. Retry with the latest copies.")
    if changed and not check:
        written = []
        try:
            for path, old, new in zip(paths, before, after):
                if old == new:
                    continue
                if path.read_bytes() != old:
                    raise RuntimeError("A local artist file changed before replacement.")
                atomic_write_text(path, new.decode("utf-8"))
                written.append((path, old, new))
            if tuple(path.read_bytes() for path in paths) != after:
                raise RuntimeError("Artist file verification failed.")
        except (OSError, RuntimeError, ValueError):
            # Never undo another editor's changes if the second replacement fails.
            for path, old, new in reversed(written):
                if path.read_bytes() == new:
                    atomic_write_text(path, old.decode("utf-8"))
            raise
    return {"artists": names, "count": len(names), "noop": not changed, "check": check, "changed": changed}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="Leave both files alone. Exit 1 for drift, 2 for preflight errors.")
    args = parser.parse_args(argv)
    try:
        result = refresh(ROOT / "docs", check=args.check)
    except (requests.RequestException, UnicodeError):
        print("Calendar request failed. Check connectivity and retry.", file=sys.stderr)
        return 2
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"Artist preflight failed. {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True))
    return int(args.check and not result["noop"])


if __name__ == "__main__":
    sys.exit(main())
