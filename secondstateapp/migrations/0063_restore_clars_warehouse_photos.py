"""Restore missing Clars photos from the house's December 19, 2026 catalog."""

from datetime import datetime, timezone
import re

from django.db import migrations


CATALOG = "https://www.invaluable.com/catalog/C2QRGQTXV3"
EMPTY_FOLDER = "https://image.invaluable.com/housePhotos/"
PHOTO_BASE = "https://images-cdn.auctionmobility.com/is3/auctionmobility-static/"
# https://live.clars.com/auctions/1-DQO75C/the-warehouse-auction-december-2026
# Invaluable object ID -> printed number, lotRef, Clars cover_thumbnail path.
PHOTOS = {
    "208138908": ("9086", "844f9b1b09", "Q7Bf-1-OJD2F/1-DQOFIX/9086_1.jpg"),
    "208138827": ("9087", "1df220b1e4", "IpWA-1-OJD2F/1-DQOFIZ/9087_1.jpg"),
    "208138924": ("9089", "2bd0b4d801", "JbTI-1-OJD2F/1-DQOENX/9089_1.jpg"),
    "208138933": ("9111", "eedbddacbe", "cHg2-1-OJD2F/1-DQOEMB/9111_1.jpg"),
    "208139193": ("9152", "c7991aa66b", "QxoF-1-OJD2F/1-DQOEP5/9152_1.jpg"),
    "208138928": ("9305", "a28996dfa6", "OSJQ-1-OJD2F/1-DQOEYT/9305_1.jpg"),
    "208138936": ("9306", "0b608c6f1c", "dBd5-1-OJD2F/1-DQOEYV/9306_1.jpg"),
    "208139219": ("9307", "ba52686e02", "JiDH-1-OJD2F/1-DQOEYX/9307_1.jpg"),
    "208139220": ("9308", "5698bebec1", "S2z4-1-OJD2F/1-DQOEYZ/9308_1.jpg"),
    "208138945": ("9309", "6daa96b1a6", "cFd6-1-OJD2F/1-DQOEZ1/9309_1.jpg"),
    "208138953": ("9310", "cd781060aa", "ZZ8n-1-OJD2F/1-DQOEZ3/9310_1.jpg"),
    "208138961": ("9311", "7dfa165e28", "BQwh-1-OJD2F/1-DQOEZ5/9311_1.jpg"),
    "208138970": ("9312", "fc66f31e9a", "T3cV-1-OJD2F/1-DQOEZ7/9312_1.jpg"),
    "208139221": ("9313", "d8a304656a", "4PwO-1-OJD2F/1-DQOF6P/9313_1.jpg"),
    "208139222": ("9314", "52879b8e13", "7dDl-1-OJD2F/1-DQOEZ9/9314_1.jpg"),
    "208139223": ("9315", "393516ca30", "9kjM-1-OJD2F/1-DQOFCR/9315_1.jpg"),
    "208139224": ("9316", "6c904a02e2", "6dnX-1-OJD2F/1-DQOFCT/9316_1.jpg"),
    "208138978": ("9317", "bcf56c604b", "kEw2-1-OJD2F/1-DQOEZB/9317_1.jpg"),
    "208139225": ("9318", "6eb50df4b4", "SjDb-1-OJD2F/1-DQOEZD/9318_1.jpg"),
    "208139226": ("9319", "591fdd0844", "404y-1-OJD2F/1-DQOFCV/9319_1.jpg"),
    "208139227": ("9320", "4d4ab497bf", "ocfA-1-OJD2F/1-DQOF6R/9320_1.jpg"),
    "208139228": ("9321", "199c90945a", "Cezj-1-OJD2F/1-DQOF6T/9321_1.jpg"),
    "208139229": ("9322", "5ee462cccb", "1iXU-1-OJD2F/1-DQOF6V/9322_1.jpg"),
    "208138949": ("9323", "ef028e84c7", "UUam-1-OJD2F/1-DQOF6X/9323_1.jpg"),
    "208139041": ("9324", "490acfa7fa", "4rkc-1-OJD2F/1-DQOEZF/9324_1.jpg"),
    "208139047": ("9325", "6fd5cc6dc9", "81e8-1-OJD2F/1-DQOF6Z/9325_1.jpg"),
    "208138730": ("9753", "1edee27fe0", "Y3K0-1-OJD2F/1-DQOF41/9753_1.jpg"),
}


def restore_clars_photos(apps, schema_editor):
    alias = schema_editor.connection.alias
    lots = apps.get_model("secondstateapp", "AuctionWatchLot").objects.using(alias)
    candidates = lots.select_for_update().filter(
        source="Invaluable",
        source_lot_id__in=PHOTOS,
        auction_house="Clars Auctions",
        event_at=datetime(2026, 12, 19, 17, 30, tzinfo=timezone.utc),
        superseded_by__isnull=True,
        image_url__in=("", EMPTY_FOLDER),
    ).order_by("pk")
    for lot in candidates:
        number, token, path = PHOTOS[lot.source_lot_id]
        # The two original single-lot imports had neither a photo nor a sale URL.
        if lot.sale_url != CATALOG and not (number in {"9086", "9089"} and not lot.sale_url):
            continue
        if lot.lot_number != number or not re.fullmatch(
            rf"https://www\.invaluable\.com/auction-lot/[^/?#]+-{number}-c-{token}/?", lot.lot_url
        ):
            continue
        lot.image_url = PHOTO_BASE + path
        lot.save(using=alias, update_fields=["image_url"])


class Migration(migrations.Migration):
    dependencies = [("secondstateapp", "0062_restore_clarks_photos")]
    # Reversing a release must not remove photos or replace newer observations.
    operations = [migrations.RunPython(restore_clars_photos, migrations.RunPython.noop, atomic=True)]
