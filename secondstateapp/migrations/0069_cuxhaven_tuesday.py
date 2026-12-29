"""Put ten concluded Cuxhaven listings on their verified sale day."""

from django.db import migrations, transaction

from secondstateapp import calendar_cuxhaven_378 as sale


def correct_day(apps, schema_editor):
    alias = schema_editor.connection.alias
    lots = apps.get_model("secondstateapp", "AuctionWatchLot").objects.using(alias)
    with transaction.atomic(using=alias):
        candidates = lots.filter(
            source=sale.HOUSE, auction_house=sale.HOUSE, sale_url=sale.SALE,
            source_lot_id__in=sale.LISTINGS, superseded_by__isnull=True, is_all_day=False,
        )
        for row in candidates.select_for_update().order_by("pk"):
            times = sale.listing_times(row.source_lot_id, row.lot_number, row.lot_url)
            if times and row.event_at == times[0]:
                candidates.filter(pk=row.pk, event_at=times[0]).update(event_at=times[1])


class Migration(migrations.Migration):
    dependencies = [("secondstateapp", "0068_reschedule_hess_january_jubilee")]
    operations = [migrations.RunPython(correct_day, migrations.RunPython.noop)]
