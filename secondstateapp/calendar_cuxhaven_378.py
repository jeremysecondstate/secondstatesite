"""Verified Tuesday listings in Cuxhaven sale 378, shared with migration 0069.

The auction notice assigns Grafiken and lots 15500–15700 to December 29.
The item pages confirm the auction ended. Only the three sold lots have
2026 expiration times. The other pages have placeholder dates in 2036.
Keep the imported Wednesday clocks here to recognize stale reimports.
"""

from datetime import datetime, timezone
import re


HOUSE = "Auktionshalle Cuxhaven"
SALE = "https://www.auktionshalle-cuxhaven.com/378-varia-versteigerung--search-1-block-145-browse.html"
OPENING = datetime(2026, 12, 29, 10, tzinfo=timezone.utc)  # 11:00 CET
# Source ID, printed number, original UTC time, confirmed UTC end if published.
LISTINGS = {
    "77670": ("5007", "11:59", None),
    "62544": ("5009", "12:00", None),
    "62543": ("5010", "12:00", None),
    "62541": ("5011", "12:01", None),
    "62539": ("5012", "12:01", None),
    "62542": ("5013", "12:02", None),
    "108488": ("15511", "11:38", "16:24:43"),
    "108582": ("15557", "12:35", "17:12:57"),
    "108730": ("15570", "13:03", None),
    "108731": ("15571", "13:04", "17:21:45"),
}


def listing_times(item, number, url):
    entry = LISTINGS.get(item)
    if not entry or entry[0] != number:
        return None
    category = "grafik-gerahmtes" if number.startswith("5") else "uebersee-asiatike-afrika-suedamerika-etc-"
    if not re.fullmatch(rf"https://www\.auktionshalle-cuxhaven\.com/{category}/[^/?#]+--id-{item}-item\.html", url or ""):
        return None
    original = datetime.fromisoformat(f"2026-12-30T{entry[1]}+00:00")
    corrected = datetime.fromisoformat(f"2026-12-29T{entry[2]}+00:00") if entry[2] else OPENING
    return original, corrected
