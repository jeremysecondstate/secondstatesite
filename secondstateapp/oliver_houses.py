"""House roster and sale-specific lot membership for Oliver's Calendar."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
import unicodedata

from .calendar_featured_sales import CAZA, SOULIS
from .lot_presentation import clean_display_text


@lru_cache(maxsize=512)
def _house_key(value: str) -> str:
    # Keep every letter and number. Do not drop house-name words or use fuzzy
    # matching: a separately named affiliate is not automatically a partner.
    normalized = unicodedata.normalize("NFKC", clean_display_text(value)).casefold().replace("\u02bc", "'")
    return "".join(character for character in normalized if character.isalnum())


_DATA_PATH = Path(__file__).with_name("data") / "oliver_auction_houses.json"
_REGISTRY = json.loads(_DATA_PATH.read_text(encoding="utf-8"))
_HOUSE_NAMES = tuple(house["name"] for house in _REGISTRY["houses"])
_HOUSE_NAMES_BY_KEY = {
    _house_key(name): house["name"]
    for house in _REGISTRY["houses"]
    for name in (house["name"], *house["aliases"])
}


def oliver_house_name(name: str) -> str:
    """Return the workbook label for a recognized house or its verified alias."""

    if not isinstance(name, str) or not name.strip():
        return ""
    return _HOUSE_NAMES_BY_KEY.get(_house_key(name), "")


def is_oliver_house(name: str) -> bool:
    """Match one supplied house name or an explicit, verified display alias."""

    return bool(oliver_house_name(name))


def oliver_lot_house(lot) -> str:
    """Return the house label for a lot shown on Oliver's Calendar."""
    if SOULIS.lot(lot.source, lot.source_lot_id, lot.event_at):
        return "Soulis Auctions"
    if CAZA.lot(lot.source, lot.source_lot_id, lot.event_at):
        return "Caza Sikes"
    return oliver_house_name(lot.auction_house)


def oliver_house_names() -> tuple[str, ...]:
    """Return the workbook's house labels in their original row order."""

    return _HOUSE_NAMES
