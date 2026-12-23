"""Restore Tiroche's primary lot photos for Israeli & International Art, Part 2."""

from datetime import datetime, timezone

from django.db import migrations


SALE = "369-israeli-international-art-en"
CATALOG = "https://www.tiroche.co.il/auction/" + SALE
PHOTO_BASE = "https://bidspirit-images.global.ssl.fastly.net/tiroche/cloned-images/"

# First gallery image on each numbered listing under CATALOG. The cover is
# not always image 001, even for consecutive lots by the same artist.
PHOTOS = {
    "323": ("lot-323-marc-chagall", "113693/006/a_ignore_q_80_w_1000_c_limit_006.jpg"),
    "326": ("lot-326-aaron-abadi", "113696/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
    "327": ("lot-327-paul-kor", "113697/002/a_ignore_q_80_w_1000_c_limit_002.jpg"),
    "456": ("lot-456-yaacov-agam", "113826/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
    "466": ("lot-466-paul-kor", "113836/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
    "471": ("lot-471-uri-lifshitz", "113841/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
    "508": ("lot-508-yaacov-agam", "113878/007/a_ignore_q_80_w_1000_c_limit_007.jpg"),
    "509": ("lot-509-yaacov-agam", "113879/002/a_ignore_q_80_w_1000_c_limit_002.jpg"),
    "510": ("lot-510-yaacov-agam", "113880/007/a_ignore_q_80_w_1000_c_limit_007.jpg"),
    "511": ("lot-511-taryn-treisman", "113881/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
    "517": ("lot-517-yaacov-agam", "113887/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
    "518": ("lot-518-yaacov-agam", "113888/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
    "519": ("lot-519-richard-avedon", "113889/001/a_ignore_q_80_w_1000_c_limit_001.png"),
    "520": ("lot-520-mr-brainwash-2", "113890/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
    "521": ("lot-521-mr-brainwash-2", "113891/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
    "524": ("lot-524-utagawa-kunisada", "113894/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
    "525": ("lot-525-fernand-leger", "113895/002/a_ignore_q_80_w_1000_c_limit_002.jpg"),
    "526": ("lot-526-marc-chagall", "113896/001/a_ignore_q_80_w_1000_c_limit_001.jpg"),
}


def restore_photos(apps, schema_editor):
    alias = schema_editor.connection.alias
    lots = apps.get_model("secondstateapp", "AuctionWatchLot").objects.using(alias)
    candidates = lots.select_for_update().filter(
        source="Tiroche Auction House", auction_house="Tiroche Auction House",
        sale_url=CATALOG + "/part/2", lot_number__in=PHOTOS,
        event_at__gte=datetime(2027, 1, 3, 8, tzinfo=timezone.utc),
        event_at__lt=datetime(2027, 1, 4, 8, tzinfo=timezone.utc),
        superseded_by__isnull=True, image_url="",
    ).order_by("pk")
    for lot in candidates:
        slug, path = PHOTOS[lot.lot_number]
        if lot.source_lot_id != f"{SALE}/{slug}" or lot.lot_url != f"{CATALOG}/{slug}":
            continue
        lot.image_url = PHOTO_BASE + path
        lot.save(using=alias, update_fields=["image_url"])


class Migration(migrations.Migration):
    dependencies = [("secondstateapp", "0066_restore_december_21_photos")]
    operations = [migrations.RunPython(restore_photos, migrations.RunPython.noop, atomic=True)]
