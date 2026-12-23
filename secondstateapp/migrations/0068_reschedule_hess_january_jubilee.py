"""Use the new January Jubilee sale day without refreshing source or saved fields."""

from django.db import migrations, transaction

from secondstateapp import calendar_hess_jubilee as jubilee


def reschedule(apps, schema_editor):
    alias = schema_editor.connection.alias
    lots = apps.get_model("secondstateapp", "AuctionWatchLot").objects.using(alias)
    with transaction.atomic(using=alias):
        original = lots.filter(
            source="Invaluable", auction_house="Hess Fine Art", sale_url=jubilee.CATALOG,
            event_at=jubilee.ORIGINAL, is_all_day=False, superseded_by__isnull=True,
            source_lot_id__in=jubilee.LISTINGS,
        )
        locked = original.select_for_update().order_by("pk").values_list(
            "pk", "source_lot_id", "lot_number", "lot_url",
        )
        ids = [pk for pk, *fields in locked if jubilee.matches_listing(*fields)]
        if ids:
            original.filter(pk__in=ids).update(event_at=jubilee.RESCHEDULED)


class Migration(migrations.Migration):
    dependencies = [("secondstateapp", "0067_restore_tiroche_photos")]
    # A code rollback must not move an independently refreshed auction back a week.
    operations = [migrations.RunPython(reschedule, migrations.RunPython.noop)]
