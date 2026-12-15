"""Restore missing Clark's Holiday Auction photos for December 15, 2026."""

from datetime import datetime, timezone
import re

from django.db import migrations


CATALOG = "https://www.invaluable.com/catalog/TT1M1GGG05"
PHOTO_BASE = "https://image.invaluable.com/housePhotos/Cierlak/30/823830/"
# Invaluable catalog objectID -> printed number, public lotRef, primary photo.
PHOTOS = {
    "207985056": ("6", "3414c20ab6", "H0344-LmK7lrlODsXqrD.jpg"),
    "207985061": ("11", "ed78824a2a", "H0344-LZXR4BiLHwkoWl.jpg"),
    "207985064": ("14", "43a49538e8", "H0344-Lrd03uaLICNhFu.jpg"),
    "207985092": ("42", "f66e8f2257", "H0344-LxaHizamSZtMO8.jpg"),
    "207985093": ("43", "06ebd040aa", "H0344-Lal0iZ15teWa5S.jpg"),
    "207985094": ("44", "4e595f8f25", "H0344-L7SKwdZBcLa07I.jpg"),
    "207985104": ("54", "69db18b1d7", "H0344-LbBonrT1axBvJ5.jpg"),
    "207985105": ("55", "db9e539a5d", "H0344-Ljdv0VdlUe5Dcw.jpg"),
    "207985107": ("57", "7dda18a676", "H0344-LKzabgy1Pj8plQ.jpg"),
    "207985112": ("62", "48bda02866", "H0344-Lm4q9xTFe7RBK5.jpg"),
    "207985124": ("74", "e6d380745d", "H0344-LjblQEw4X6d8Bs.jpg"),
    "207985137": ("87", "ad06da9e20", "H0344-LQ0D2NjtAvToww.jpg"),
    "207985150": ("100", "f566501342", "H0344-LcbuRyOEv3WT6S.jpg"),
    "207985155": ("105", "4e4a3ec86d", "H0344-LnT67cRGro3Xwb.jpg"),
    "207985162": ("112", "e258770c3b", "H0344-LUy8RiZTV6BAyQ.jpg"),
    "207985172": ("122", "a9dcec5639", "H0344-LLGrmhtmupRa42.jpg"),
    "207985174": ("124", "5daa24b12a", "H0344-L5jdAaDornlgfr.jpg"),
}


def restore_clarks_photos(apps, schema_editor):
    alias = schema_editor.connection.alias
    lots = apps.get_model("secondstateapp", "AuctionWatchLot").objects.using(alias)
    candidates = lots.select_for_update().filter(
        source="Invaluable",
        source_lot_id__in=PHOTOS,
        auction_house="Clark's Fine Art & Auctioneers Inc.",
        event_at=datetime(2026, 12, 15, 19, tzinfo=timezone.utc),
        superseded_by__isnull=True,
        image_url="",
    ).order_by("pk")
    for lot in candidates:
        number, token, filename = PHOTOS[lot.source_lot_id]
        # Lots 11 and 112 were first saved without a catalog URL.
        if lot.sale_url != CATALOG and not (number in {"11", "112"} and not lot.sale_url):
            continue
        if lot.lot_number != number or not re.fullmatch(
            rf"https://www\.invaluable\.com/auction-lot/[^/?#]+-{number}-c-{token}/?", lot.lot_url
        ):
            continue
        lot.image_url = PHOTO_BASE + filename
        lot.save(using=alias, update_fields=["image_url"])


class Migration(migrations.Migration):
    dependencies = [("secondstateapp", "0061_restore_roland_photos")]
    # A rollback must not erase a later image observation.
    operations = [migrations.RunPython(restore_clarks_photos, migrations.RunPython.noop, atomic=True)]
