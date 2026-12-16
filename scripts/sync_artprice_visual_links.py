"""Refresh the generated ARTPRICE VISUAL SEARCH folder without making network requests."""

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from catalogapp.artprice_link_backfill import atomic_write_text
from catalogapp.artprice_visual_links import sync_artprice_visual_links


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Exit nonzero if the folder needs updating.")
    parser.add_argument("--file", type=Path, default=ROOT / "docs" / "artist-links.html")
    args = parser.parse_args()
    original = args.file.read_bytes()
    updated = sync_artprice_visual_links(original.decode("utf-8"))
    if updated.encode("utf-8") == original:
        print("Artprice visual searches are current.")
        return 0
    if args.check:
        print("Run scripts/sync_artprice_visual_links.py to refresh Artprice visual searches.", file=sys.stderr)
        return 1
    if args.file.read_bytes() != original:
        parser.error("The bookmark file changed during generation. Retry from the current copy.")
    atomic_write_text(args.file, updated)
    print(f"Updated Artprice visual searches in {args.file}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
