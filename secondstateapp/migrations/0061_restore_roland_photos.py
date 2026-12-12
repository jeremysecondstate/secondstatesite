"""Fill missing photos from Roland's December 12, 2026 Estates Sale."""

from datetime import datetime, timezone
import re

from django.db import migrations


CATALOG = "https://www.invaluable.com/catalog/ABC4DWZRQP"
PHOTO_BASE = "https://image.invaluable.com/housePhotos/rolandny/18/823118/"
# Invaluable objectID -> printed lot number, public lotRef, primary photo filename.
# Both the upcoming and archive indexes for this catalog supplied the same paths.
PHOTOS = {
    "207750202": ("227", "8bf4c29a5d", "H4294-LUygik0aA1wqM4.jpg"),
    "207750224": ("249", "45159849cb", "H4294-LGO01rjVnNbYOY.jpg"),
    "207750225": ("250", "bc8eae218b", "H4294-L2jhuxK93npUhB.jpg"),
    "207750227": ("252", "d9d616ad08", "H4294-LlunzvQSHqowdu.jpg"),
    "207750229": ("254", "8fa8aca045", "H4294-LezymPcnv3sUDj.jpg"),
    "207750234": ("259", "d8a93d1807", "H4294-Ln0gz2ukustGX4.jpg"),
    "207750237": ("262", "2af1f04a38", "H4294-LhOovp7BHX9fdM.jpg"),
    "207750239": ("264", "448c144ef4", "H4294-LZ5QP7NKK9SXGi.jpg"),
    "207750241": ("266", "675487a122", "H4294-LDJrlHECueN5cf.jpg"),
    "207750243": ("268", "4f9dfecbc1", "H4294-LfkTxlJYTc7Xdy.jpg"),
    "207750244": ("269", "c22d5f5d1c", "H4294-LzJjTUd26tLm8Z.jpg"),
    "207750246": ("271", "524c2a8679", "H4294-Lbtqaz5THrw4ux.jpg"),
    "207750248": ("273", "9a633dea5f", "H4294-LvgZxJ6iUrrPxo.jpg"),
    "207750250": ("275", "a1abf949bc", "H4294-LAFhiPwy8eOiRO.jpg"),
    "207750251": ("276", "a9cf6eebab", "H4294-L72I7YxEKoY1xv.jpg"),
    "207750252": ("277", "9a5e10b4d4", "H4294-LIhFyOfSe6WpGW.jpg"),
    "207750253": ("278", "1af28425d5", "H4294-L1xK2bWUwLT1fF.jpg"),
    "207750254": ("279", "9ad248b81f", "H4294-LXExzYlU7j03AO.jpg"),
    "207750261": ("285", "7a5739fca0", "H4294-LuUvqzbiOGI22s.jpg"),
    "207750262": ("286", "24890eb516", "H4294-LxaloACbAqcyJZ.jpg"),
    "207750264": ("288", "dd1fde8e3a", "H4294-L1r0qob5Epnk2p.jpg"),
    "207750265": ("289", "b791f05ac9", "H4294-LszBtn47MUCkjU.jpg"),
    "208002209": ("381", "f3bdb1af54", "H4294-LodGnmBMc0eD9d.jpg"),
    "208002213": ("385", "4a339927b5", "H4294-L1iUzdZ390rLzT.jpg"),
    "208002214": ("386", "a1f0b01f6e", "H4294-LgxAJ3vGN3TLAO.jpg"),
    "208002215": ("387", "aca8ece810", "H4294-LhqHzg5uXHrXXx.jpg"),
    "207750330": ("534", "4a5eb33a69", "H4294-LF60SUvWRvdytq.jpg"),
    "207946923": ("541", "c68156887b", "H4294-LEAddmLhxSritU.jpg"),
    "207946924": ("542", "d167fcb6a0", "H4294-Ld9Pliw1mhjTbk.jpg"),
    "207946925": ("543", "b0694fe374", "H4294-Le8FY9bpsThDPO.jpg"),
    "207946926": ("544", "83b5f6c405", "H4294-LdysjL1jy6PYbo.jpg"),
    "207946928": ("546", "34cd99bf6a", "H4294-LiCNe3Jkgm8Dgr.jpg"),
    "207946930": ("548", "2e2dbb8a81", "H4294-LB3UYP2ayonuMf.jpg"),
    "207946931": ("549", "71b97e7def", "H4294-LxHtNl71AZo0Kk.jpg"),
    "207946932": ("550", "29a3541947", "H4294-LiQVhEqsw3CsxO.jpg"),
    "207946933": ("551", "9843e31472", "H4294-LyCaQrCPPdyUm3.jpg"),
    "207946934": ("552", "c2e4d154c9", "H4294-L5ceF49YLwnKeL.jpg"),
    "207946935": ("553", "bb3dd2f6c9", "H4294-Lnf826qWVHiXcc.jpg"),
    "207750363": ("706", "c5797b7531", "H4294-LBcHsTZ2xOmyZi.jpg"),
    "207750364": ("707", "a0a54aec29", "H4294-Ln7XELId1afIkn.jpg"),
    "207946973": ("710", "29aa24e20f", "H4294-LBjK7ql8urRfHH.jpg"),
    "207830618": ("712", "9a970c6bdf", "H4294-LohivykM6okjqm.jpg"),
    "207830619": ("713", "5d2b55cdf0", "H4294-LlLKXhrYpQXvlb.jpg"),
    "207830656": ("750", "7592379c57", "H4294-LdZD34c7Y3UX5z.jpg"),
    "207830658": ("752", "5673342a5f", "H4294-LhtQ8WtWSiHMer.jpg"),
    "207830678": ("773", "deee239f2b", "H4294-LNrbcRHt7Ew8ML.jpg"),
}


def restore_roland_photos(apps, schema_editor):
    alias = schema_editor.connection.alias
    lots = apps.get_model("secondstateapp", "AuctionWatchLot").objects.using(alias)
    candidates = lots.select_for_update().filter(
        source="Invaluable",
        source_lot_id__in=PHOTOS,
        auction_house="Roland Auctions NY",
        event_at=datetime(2026, 12, 12, 15, tzinfo=timezone.utc),
        superseded_by__isnull=True,
        image_url="",
    ).order_by("pk")
    for lot in candidates:
        number, token, filename = PHOTOS[lot.source_lot_id]
        # The original observation of lot 268 has no catalog link.
        expected_catalog = "" if number == "268" else CATALOG
        if lot.lot_number != number or lot.sale_url not in (expected_catalog, CATALOG):
            continue
        if not re.fullmatch(
            rf"https://www\.invaluable\.com/auction-lot/[^/?#]+-{number}-c-{token}/?", lot.lot_url
        ):
            continue
        lot.image_url = PHOTO_BASE + filename
        lot.save(using=alias, update_fields=["image_url"])


class Migration(migrations.Migration):
    dependencies = [("secondstateapp", "0060_remove_catalog_random_lot_membership")]
    # Preserve later image observations if the deployment is rolled back.
    operations = [migrations.RunPython(restore_roland_photos, migrations.RunPython.noop, atomic=True)]
