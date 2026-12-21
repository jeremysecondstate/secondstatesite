"""Combine conservative catalog evidence and current staff reviews before paging."""

from dataclasses import dataclass
import re
import unicodedata


LIMITED_EDITION_MAX = 25
PICK_ORDER = ("mismatch", "priority", "market", "curatorial", "limited")

# A bare "signed" may refer to a printed mark. Require a writing method.
_SIGNED = re.compile(
    r"\b(?:"
    r"handsigned|(?:hand|handwritten|pencil|graphite|ink|pen)[ -](?:signed|signature)|"
    r"(?:signed|signature)(?:,? (?:and|&) (?:dated|titled|numbered(?: \d+ */ *\d+)?))? "
    r"(?:by hand|in (?:black |blue |red |colored )?(?:pencil|ink|graphite|pen|felt-tip pen))|"
    r"signee?s?(?: et (?:numerote|date)e?s?)?(?: au revers)?(?: en bas a (?:droite|gauche))? "
    r"(?:au crayon|au graphite|a la main|a la mine de plomb|a l['’]encre)|"
    r"firmad[oa]s?(?: y numerad[oa]s?)? a (?:mano|lapiz|tinta)|"
    r"firmat[oaie](?: e numerat[oaie])? a (?:mano|matita|inchiostro)|"
    r"handsigniert|bleistift[ -]?signiert|potlood gesigneerd"
    r")\b"
)
_NEGATIVE = r"\b(?:no|not|neither|nor|without|non|ni|sans|pas|sin|nicht|niet|un)[ -]"
_NOT_SIGNED = re.compile(
    _NEGATIVE + r"(?:a |the )?(?:(?:hand|handwritten|pencil|graphite|ink|pen|bleistift|potlood)[ -])?"
    r"(?:sign|firm|handsign|gesigne)|"
    r"\b(?:certificate|letter|clipped|facsimile|reproduction|reproduced|printed|plate|stamp)[ -]"
    r"(?:of (?:a |the )?)?"
    r"(?:(?:hand|handwritten|pencil|graphite|ink|pen)[ -])?sign|"
    r"\b(?:unsigned|(?:signed|on) (?:a |the )?(?:certificate|letter|coa)|signature (?:is )?not visible)\b|"
    r"\b(?:certificate|coa) (?:is )?(?:hand[ -])?signed\b|"
    r"\bsigned(?: in (?:pencil|ink|pen|graphite))? by (?:the )?(?:estate|publisher|printer|widow|heirs?)\b|"
    r"\b(?:signed|signature) (?:printed|reproduced|(?:in|on) (?:the )?(?:plate|stone|block))\b"
)

_REPRODUCTION = re.compile(r"\b(?:facsimile|reproduction|reprint|restrike|posthumous|after the artist)\b")
# A lifespan, year in a title, or Old Master name cannot date the offered sheet.
_HISTORICAL = re.compile(
    r"\b(?:printed|published|issued|imprimee?|tiree?|stampat[ao]) (?:in |en |nel |c\. ?)?"
    r"(?:1[4-8]\d{2}|19[0-2]\d|193[0-8])\b"
)
_LATER_YEAR = re.compile(r"\b(?:1939|19[4-9]\d|20\d{2})\b")

# Reject date, page, plate and measurement contexts, including mixed inch fractions.
_FRACTION = re.compile(r"(?<![\w/×])(\d{1,5})(?: */ *| (?:out )?of )(\d{1,5})(?![\w/])")
_REFERENCE = re.compile(
    r"(?:\b(?:p{1,2}|pages?|plate|pl|fig|lot|dated?|size|sheet|image|dimensions?|vol|x|proof|a\.?p|e\.?a)\b"
    r"[ .:#-]*(?:(?:(?:are )?numbered|no\.?|on) *)?|[\d/×] |/|\.)$"
)
_MEASURE = re.compile(
    r' *(?:["″/×]|[-–]\s*\d|(?:x|by(?! hand)|cm|mm|in(?! (?:pencil|ink|the|lower|upper))|inches|pages?|pp)\b)'
)
_EDITION = re.compile(
    r"\b(?:edition|ed\.|impression|copy|number(?:ed)?|justified|no\.?|numerotee?|numerad[oa]|"
    r"numerat[oa]|nummeriert|genummerd)[ :#]*$"
)
_PRINT = re.compile(r"\b(?:\w*print|etching|lithograph|serigraph|woodcut|engraving|aquatint|linocut|edition)\b")
_NOT_EDITION = re.compile(
    _NEGATIVE + r"(?:(?:a|an|the|hand) )?(?:limited |numbered )?(?:edition|numbered)\b"
)
_RUN = re.compile(
    r"\b(?:edition (?:of|limited to|limitee a|de)|limited to|tirage (?:de|a)|tirada de|"
    r"tiratura (?:di|limitata a)|auflage (?:von|auf)) (?:only |just )?(\d{1,6})"
    r"(?![\w/]|[,.]\d| (?:out )?of \d| *(?:pages?|plates?|figures?|sheets?)\b)"
)


def _edition_size(text):
    """Require a single consistent run size. An impression number is never the size."""
    if _NOT_EDITION.search(text):
        return None
    sizes = {int(m[1]) for m in _RUN.finditer(text) if not _MEASURE.match(text[m.end():])}
    for match in _FRACTION.finditer(text):
        before, after = text[:match.start()], text[match.end():]
        if _REFERENCE.search(before) or _MEASURE.match(after):
            continue
        number, total = map(int, match.groups())
        if not 0 < number <= total:
            continue
        # Common inch fractions and year pairs need explicit edition context.
        if _EDITION.search(before) or ("/" in match[0] and total > 8 and total not in (16, 32, 64)
                                       and not 1800 <= total <= 2100 and _PRINT.search(text)):
            sizes.add(total)
    if len(sizes) == 1:
        return sizes.pop()


@dataclass(frozen=True)
class DiscoveryMatch:
    signals: list[str]
    labels: list[str]
    rank: int | None
    edition_size: int | None


def discovery_match(lot, *, attribution="", mismatch=None, market_object_sources=(), review=None) -> DiscoveryMatch:
    """Only a current reviewed finding or an eligible small run promotes a lot."""
    fields = (getattr(lot, attr, None) for attr in ("medium", "title"))
    text = "; ".join(" ".join(value.split()) for value in fields if isinstance(value, str))
    text = unicodedata.normalize("NFD", text.casefold()).replace("‑", "-")
    text = "".join(c for c in text if not unicodedata.combining(c))
    labels = review["labels"] if review else []
    evidence = []
    if labels:
        evidence.extend(source["object_evidence"] for source in review["sources"] if "object_evidence" in source)
    # A reviewer may verify a signed small edition even when there is no
    # demonstrated market. Use that evidence independently of the market flag.
    for source in mismatch["sources"] if mismatch else market_object_sources:
        for key in ("artist_signature", "historical_exception"):
            obj = source.get(key)
            if isinstance(obj, dict) and type(obj.get("edition_size")) is int:
                evidence.append(obj)
    signed = _SIGNED.search(text) and not _NOT_SIGNED.search(text)
    historical = _HISTORICAL.search(text) and not _LATER_YEAR.search(text)
    catalog_evidence = (signed or historical) and not _REPRODUCTION.search(text)
    eligible = mismatch or (attribution not in ("After", "Attributed to") and (evidence or catalog_evidence))
    signals = ["mismatch"] if mismatch else []
    size = rank = None
    if eligible:
        sizes = {item["edition_size"] for item in evidence if "edition_size" in item}
        total = _edition_size(text) if not sizes else None
        if len(sizes) == 1:
            total = sizes.pop()
        if total and 1 <= total <= LIMITED_EDITION_MAX:
            size = total
            signals.append("limited")
        rank = next((i for i, key in enumerate(PICK_ORDER) if key in signals or key in labels), None)
    return DiscoveryMatch(signals, labels, rank, size)
