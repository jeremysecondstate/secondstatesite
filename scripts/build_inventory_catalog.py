"""Package reviewed copy and print photos outside the public media tree.

Use private_data/inventory/source/entries.json, keyed by the book's Artwork ID.
Each record needs source_artist and source_title exactly as synced. Optional
fields are listed below. Place one original <ID>.jpg, .png or .webp alongside.
New Fall Inventory records appear even before their photos and copy are ready.
"""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from secondstateapp import capital_snapshot


def photograph(path):
    with Image.open(path, formats=("JPEG", "PNG", "WEBP")) as original:
        if min(original.size) < 9 or getattr(original, "is_animated", False):
            raise ValueError(f"Invalid photograph for {path.stem}")
        original.thumbnail((920, 920), Image.Resampling.LANCZOS)
        pixels = ImageOps.exif_transpose(original).convert("RGBA")
        clean = Image.new("RGB", pixels.size, "white")
        clean.paste(pixels, mask=pixels.getchannel("A"))
        output = BytesIO()
        clean.save(output, format="JPEG", quality=80, optimize=True)
        return output.getvalue()


def build(source, destination, rows):
    from secondstateapp.inventory_publication import FIELDS

    approved = json.loads((source / "entries.json").read_text(encoding="utf-8-sig"))
    if not isinstance(approved, dict):
        raise ValueError("Expected a dictionary of reviewed artwork entries")
    entries = {}
    missing = []
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        staging = Path(temp) / "catalog.zip"
        with ZipFile(staging, "w") as package:
            for row in rows:
                key = row["id"]
                if key not in approved:
                    missing.append(key)
                    continue
                entry = approved[key]
                if (not isinstance(entry, dict) or not entry.keys() <= FIELDS
                        or any(not isinstance(v, str) for v in entry.values())
                        or (entry.get("source_artist"), entry.get("source_title")) != (row["artist"], row["title"])):
                    raise ValueError(f"Review catalog copy for {key} against Fall Inventory")
                entries[key] = entry
                images = [p for p in source.glob(f"{key}.*") if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}]
                if len(images) > 1:
                    raise ValueError(f"Choose one photograph for {key}")
                if images:
                    package.writestr(f"{key}.jpg", photograph(images[0]))
                else:
                    missing.append(key)
            if not entries:
                raise ValueError("No reviewed entries match Fall Inventory")
            package.writestr("entries.json", json.dumps(entries, ensure_ascii=False).encode())
        os.replace(staging, destination)
    print(f"{len(rows)} works, {len(entries)} reviewed, {len(rows)-len(missing)} photographs")
    if missing:
        print("Without photographs:", ", ".join(missing))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--pdf", type=Path, help="Also write the full recipient PDF")
    parser.add_argument("--individual", type=Path, help="Also write a ZIP of individual proposals")
    args = parser.parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "secondstate.settings")
    import django
    django.setup()
    from secondstateapp import inventory_proposals as catalog
    target = catalog.catalog_path()
    rows = catalog._roster()
    build(args.source or target.parent / "source", target, rows)
    if args.pdf or args.individual:
        with ZipFile(target) as package:
            entries = catalog._entries(rows, package, export=True)
    if args.pdf:
        pdf = catalog._build_pdf(catalog.pdf_context(entries))
        args.pdf.parent.mkdir(parents=True, exist_ok=True)
        capital_snapshot._commit(args.pdf, pdf.getvalue())
    if args.individual:
        args.individual.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.individual.parent) as temp:
            path = Path(temp) / "prints.zip"
            with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
                for position, entry in enumerate(entries, 1):
                    label = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", f"{entry.artist} - {entry.title}")
                    pdf = catalog._build_pdf(catalog.pdf_context([entry]))
                    archive.writestr(f"{position:02d} {label[:130].rstrip()}.pdf", pdf.getvalue())
            os.replace(path, args.individual)


if __name__ == "__main__":
    main()
