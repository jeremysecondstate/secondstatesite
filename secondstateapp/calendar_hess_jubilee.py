"""Hess moved the January Jubilee sale one week after listing it.

Keep the original and revised clocks separate from per-lot arrival estimates.
The provider IDs, printed numbers and public lot tokens match the January 28
catalog at https://www.auctionzip.com/auction-catalog/lot_NK6S29TI69.
Shared with migration 0068. Keep this historical mapping stable.
"""

from datetime import datetime, timezone
import re


ORIGINAL = datetime(2027, 1, 21, 23, tzinfo=timezone.utc)
RESCHEDULED = datetime(2027, 1, 28, 23, tzinfo=timezone.utc)
CATALOG = "https://www.invaluable.com/catalog/NK6S29TI69"
LISTINGS = {
    "208175619": ("1306", "eea9fcdcd5"),
    "208175620": ("1309", "8adc888247"),
    "208241835": ("1313", "efe10239a9"),
    "208175626": ("1327", "c0156d8255"),
    "208181896": ("1331", "57b9e64043"),
    "208175636": ("1357", "ec7894fe3c"),
    "208175638": ("1363", "3d30b969ac"),
    "208175641": ("1372", "f6947a55e7"),
    "208175644": ("1381", "4c44ba1a92"),
    "208175646": ("1387", "74328eb3ad"),
    "208175647": ("1390", "b4f1ab3d11"),
    "208175649": ("1396", "a4e8ee7c88"),
    "208175650": ("1399", "143f38f4ce"),
    "208175653": ("1408", "e09901d2e7"),
    "208175664": ("1441", "6a01dc81a9"),
    "208175672": ("1465", "4f48159923"),
    "208175674": ("1471", "bdeb2bd196"),
}


def matches_listing(source_lot_id, lot_number, lot_url):
    listing = LISTINGS.get(source_lot_id)
    if not listing or lot_number != listing[0]:
        return False
    return bool(re.fullmatch(
        rf"https://www\.invaluable\.com/auction-lot/[^/]+-{listing[0]}-c-{listing[1]}", lot_url or ""
    ))
