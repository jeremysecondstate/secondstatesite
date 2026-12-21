"""Evidence checks shared by the Calendar and the offline market-review ledger."""

from datetime import date
import re

from urllib.parse import urlsplit


def resale_auction_houses(sources):
    houses = []
    for source in sources or ():
        if not isinstance(source, dict):
            continue
        label = source.get("label")
        if not isinstance(label, str) or not label.startswith("Resale auction house · "):
            continue
        fields = label.split(" · ")
        if len(fields) != 3:
            continue
        name, location = (field.strip() for field in fields[1:])
        places = location.split(",")
        if not name or len(places) < 2 or not all(place.strip() for place in places):
            continue
        url = source.get("url")
        if not isinstance(url, str):
            continue
        try:
            link = urlsplit(url)
            if link.scheme not in {"http", "https"} or not link.hostname or link.username is not None or link.password is not None:
                continue
        except ValueError:
            continue
        houses.append({"name": name, "location": location, "url": url})
    return houses


def _text(value, size):
    return (isinstance(value, str) and 0 < len(value) <= size and value == value.strip()
            and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]", value))


def valid_object_evidence(evidence):
    """A documented period exception dates this impression, not just its design."""
    if not isinstance(evidence, dict) or not _text(evidence.get("observation"), 1000):
        return False
    if "edition_size" in evidence:
        size = evidence["edition_size"]
        if type(size) is not int or not 0 < size <= 1_000_000:
            return False
    fields = {"kind", "observation", "edition_size"}
    if evidence.get("kind") == "historical":
        year = evidence.get("year")
        return type(year) is int and 0 < year < 1939 and set(evidence) <= fields | {"year"}
    return evidence.get("kind") == "hand_signed" and set(evidence) <= fields


def object_artist(source):
    """Return the artist identified on the offered object, including for a historical exception."""
    for field, kind in (("artist_signature", "hand_signed"), ("historical_exception", "historical")):
        evidence = source.get(field)
        if not isinstance(evidence, dict) or "kind" in evidence:
            continue
        data = dict(evidence)
        artist = data.pop("artist", None)
        if _text(artist, 250) and valid_object_evidence({**data, "kind": kind}):
            return artist
    return ""


_RESULT_TEXT = {
    "artist": 250, "work": 300, "medium": 200, "house": 200, "location": 200,
    "lot": 60, "date": 10, "price": 20, "currency": 3, "comparison": 800,
}


def valid_sold_result(result):
    if not isinstance(result, dict) or set(result) != _RESULT_TEXT.keys() | {"basis", "match", "target_market"}:
        return False
    if not all(_text(result[key], size) for key, size in _RESULT_TEXT.items()):
        return False
    try:
        sold = date.fromisoformat(result["date"])
    except ValueError:
        return False
    return bool(
        sold.isoformat() == result["date"]
        and result["basis"] in ("hammer", "incl_premium", "reported")
        and result["match"] in ("same_work", "comparable")
        and type(result["target_market"]) is bool
        and re.fullmatch(r"[A-Z]{3}", result["currency"])
        and re.fullmatch(r"[0-9]+(?:\.[0-9]{1,4})?", result["price"])
        and re.search("[1-9]", result["price"])
    )


def _identity(text):
    return re.sub(r"[\W_]+", "", text.casefold())


def has_sold_market(sources, before):
    """Require two independent auction lots, not two links to a single transaction."""
    artists = {_identity(object_artist(s)) for s in sources if isinstance(s, dict) and s.get("url")}
    artists.discard("")
    if len(artists) != 1:
        return False
    records, urls = set(), set()
    target = False
    for source in sources:
        if not isinstance(source, dict):
            return False
        if "sold_result" not in source:
            continue
        sale = source["sold_result"]
        if (not valid_sold_result(sale) or _identity(sale["artist"]) not in artists
                or date.fromisoformat(sale["date"]) >= before):
            return False
        try:
            link = urlsplit(source.get("url") or "")
            if (link.scheme not in ("http", "https") or not link.hostname or link.username is not None
                    or link.password is not None):
                return False
        except (TypeError, ValueError):
            return False
        url = (link.hostname, link.path.rstrip("/"), link.query)
        house = _identity(sale["house"])
        lot = _identity(re.sub(r"^lot\b", "", sale["lot"], flags=re.I)).lstrip("0")
        identity = (house, sale["date"], lot)
        if not house or not lot or identity in records or url in urls:
            return False
        records.add(identity)
        urls.add(url)
        target |= sale["target_market"]
    return len(records) >= 2 and target
