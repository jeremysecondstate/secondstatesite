"""Verified source identities and official links for the complete Prints Unlimited sale."""

from datetime import datetime, timezone
from pathlib import Path

from .calendar_featured_sales import FeaturedSale


SALE_START = datetime(2026, 12, 3, 16, tzinfo=timezone.utc)
SALE_URL = "https://www.ragoarts.com/auctions/2026/12/prints-unlimited"
MANIFEST = Path(__file__).with_name("data") / "rago_prints_unlimited_20261203.json"


RAGO = FeaturedSale(SALE_START, "Prints Unlimited", SALE_URL, MANIFEST)
