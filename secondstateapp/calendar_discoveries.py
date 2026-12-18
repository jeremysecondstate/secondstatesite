"""Discovery filters describe catalog wording only. They do not authenticate the work."""

import re
import unicodedata


# A bare "signed" may refer to a printed mark. Require a writing method.
_SIGNED = re.compile(
    r"\b(?:"
    r"handsigned|(?:hand|handwritten|pencil|ink|pen)[ -](?:signed|signature)|"
    r"(?:signed|signature)(?:,? and (?:dated|titled|numbered))? "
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
    _NEGATIVE + r"(?:a |the )?(?:(?:hand|handwritten|pencil|ink|pen|bleistift|potlood)[ -])?"
    r"(?:sign|firm|handsign|gesigne)|"
    r"\b(?:certificate|letter|clipped|facsimile|reproduction|reproduced|printed|plate|stamp)[ -]"
    r"(?:of (?:a |the )?)?"
    r"(?:(?:hand|handwritten|pencil|ink|pen)[ -])?sign|"
    r"\b(?:unsigned|(?:signed|on) (?:a |the )?(?:certificate|letter)|signature (?:is )?not visible)\b|"
    r"\b(?:signed|signature) (?:printed|reproduced|(?:in|on) (?:the )?(?:plate|stone|block))\b"
)

_NUMBERED = re.compile(
    r"\b(?:"
    r"(?:hand[ -]|signed (?:and|&) |signed, dated and )numbered|"
    r"numbered (?:(?:in|by) (?:hand|ink|pencil)|edition|out of|from (?:an? |the )?edition)|"
    r"(?:number(?:ed)?|copy|edition) \d+ (?:out )?of \d+|"
    r"numbered(?=[,.;]|$)|numerotee?s?|numerad[oa]s?|numerat[oaie]|nummeriert|genummerd"
    r")\b(?! (?:pages?|plates?|figures?|sheets?)\b)"
)
_NOT_NUMBERED = re.compile(
    _NEGATIVE + r"(?:(?:hand[ -])?signed (?:and|or|nor) )?(?:hand[ -])?(?:number|numer|nummer|genummer)|"
    r"\bunnumbered\b|\b(?:pages?|plates?|figures?) (?:are )?numbered\b"
)

# Reject date, page, plate and measurement contexts, including mixed inch fractions.
_FRACTION = re.compile(r"(?<![\w/×])(\d{1,4}) */ *(\d{1,4})(?![\w/])")
_REFERENCE = re.compile(
    r"(?:\b(?:p{1,2}|pages?|plate|pl|fig|lot|dated?|size|sheet|image|dimensions?|vol|x)\b"
    r"[ .:#-]*(?:no\.? *)?|[\d/×] |/|\.)$"
)
_MEASURE = re.compile(r' *(?:["″/×]|(?:x|by|cm|mm|in(?! (?:pencil|ink|the|lower|upper))|inches|pages?|pp)\b)')
_EDITION = re.compile(r"\b(?:edition|ed\.|proof|impression|copy|numbered|justified|no\.?|ea|ap)[ :#]*$")


def _edition_fraction(text):
    for match in _FRACTION.finditer(text):
        before, after = text[:match.start()], text[match.end():]
        if _REFERENCE.search(before) or _MEASURE.match(after):
            continue
        number, total = map(int, match.groups())
        if not 0 < number <= total:
            continue
        # Small fractions and year pairs need explicit edition context.
        if _EDITION.search(before):
            return True
        if number < 1000 and not 1800 <= total <= 2100 and (total > 31 or number > 12):
            return True
    return False


def catalog_signals(lot) -> list[str]:
    """Return positive, non-conflicting evidence from the two catalog fields."""
    fields = (getattr(lot, attr, None) for attr in ("medium", "title"))
    text = "; ".join(" ".join(value.split()) for value in fields if isinstance(value, str))
    text = unicodedata.normalize("NFD", text.casefold()).replace("‑", "-")
    text = "".join(c for c in text if not unicodedata.combining(c))
    signals = []
    if _SIGNED.search(text) and not _NOT_SIGNED.search(text):
        signals.append("signed")
    if (_NUMBERED.search(text) or _edition_fraction(text)) and not _NOT_NUMBERED.search(text):
        signals.append("numbered")
    return signals
