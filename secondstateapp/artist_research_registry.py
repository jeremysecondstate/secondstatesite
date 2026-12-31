"""Offline artist links shared by whole-sale and watchlist Calendar lots."""

from collections import defaultdict
from functools import cached_property, lru_cache
import json
from pathlib import Path
import re
from urllib.parse import parse_qs, urlsplit

from django.conf import settings

from catalogapp.artprice_artist_links import (
    _valid_artprice_artist_url,
    artist_identity_key,
    extract_artprice_bookmarks,
    normalize_artist_name,
)
from catalogapp.bookmark_watchlist import parse_netscape_bookmarks, repeatedly_decode
from catalogapp.artprice_link_backfill import _validate_records
from catalogapp.tracked_artists import trackable_artist_name

from .liveart_artist import liveart_artist_search_name


# Verified auction-source credits and spellings used only for offline bookmark lookup.
# Forum's November 4, 2026 catalogue supplied the qualified credits below.
# In particular, Jacques Villon is the printmaker in these explicit After credits,
# and a collaborative credit must not silently resolve to just one contributor.
_RESEARCH_CREDIT_ALIASES = {
    normalize_artist_name(credit): artist
    for credit, artist in (
        ("Lucio Fontana after.", "Lucio Fontana"),
        ("Roy Lichtenstein after.", "Roy Lichtenstein"),
        ("Marc Chagall after.", "Marc Chagall"),
        ("Gaston Bernheim de Villers after. Jacques Villon", "Gaston Bernheim de Villers"),
        ("Marcel Duchamp after. Jacques Villon", "Marcel Duchamp"),
        ("Marcel Gromaire after. Jacques Villon", "Marcel Gromaire"),
        ("Marie Laurencin after. Jacques Villon", "Marie Laurencin"),
        ("Joan Miró after.", "Joan Miró"),
        ("Pablo Picasso after.", "Pablo Picasso"),
        ("Pablo Picasso after. Jacques Villon", "Pablo Picasso"),
        ("Pierre-Auguste Renoir after. Jacques Villon", "Pierre-Auguste Renoir"),
        ("Rembrandt Harmensz. van Rijn", "Rembrandt van Rijn"),
        ("Clifton Carhu", "Clifton Karhu"),
        ("Carhu, Clifton", "Clifton Karhu"),
        ("Corita Kent", "Mary Corita Kent"),
        ("Vassily Kandinsky", "Wassily Kandinsky"),
        ("Kandinsky, Vassily", "Wassily Kandinsky"),
        ("Salvatore Dali", "Salvador Dalí"),
        ("Fernand Le'ger", "Fernand Léger"),
        ("Louis Justin Lauent Icart", "Louis Icart"),
        ("Karel Christiaan Appel", "Karel Appel"),
        ("Corita Kent (Sister Mary Corita)", "Mary Corita Kent"),
        ("R. C. Gorman", "Rudolph Carl Gorman"),
        ("RC Gorman", "Rudolph Carl Gorman"),
        ("Gorman, R. C.", "Rudolph Carl Gorman"),
        ("Gorman, RC", "Rudolph Carl Gorman"),
        ("Hiroshige", "Ando Hiroshige"),
        ("Hiroshige Utagawa", "Ando Hiroshige"),
        ("Utagawa Hiroshige", "Ando Hiroshige"),
        ("Utagawa Hiroshige I", "Ando Hiroshige"),
        ("Tuschiya Koitsu", "Tsuchiya Koitsu"),
        ("Takahashi (Hiroaki) Shotei", "Hiroaki Takahashi"),
        ("Hiroaki Takahashi (Shōtei), published by S. Watanabe", "Hiroaki Takahashi"),
    )
}


# Match the complete credit including any dates and qualifiers. For example,
# the Tiberius reprint names Hiroshige (1797–1858).
# These fallbacks only select existing Artprice bookmarks.
_ARTPRICE_CREDIT_BOOKMARKS = {
    "After Pierre-Auguste Renoir by Fine Art Inc., Canada": "Pierre-Auguste Renoir",  # Akiba 460
    "Léonard FOUJITA": "Léonard Tsuguharu Foujita",  # Giraudeau 31
    "Léonard FOUJITA, d'après": "Léonard Tsuguharu Foujita",  # Giraudeau 32
    "Leonard Foujita": "Léonard Tsuguharu Foujita",  # Flanders 329
    "After Tsuguharu Foujita": "Léonard Tsuguharu Foujita",  # Rey & Guinot 256
    "After FOUJITA Tsuguharu Léonard": "Léonard Tsuguharu Foujita",  # Bedot 83, 115, 216
    "Léonard Tsuguharu FOUJITA (after)": "Léonard Tsuguharu Foujita",  # Pastor 314
    "After Paul Klee": "Paul Klee",  # Red Finch 192, Faksimile der Moderne 6
    "Signed Pablo Picasso": "Pablo Picasso",  # Twents 1040
    "Vassily KANDINSKY (after)": "Wassily Kandinsky",  # Pastor 7, Toward Blue
    "Wassily KANDINSKY (after)": "Wassily Kandinsky",  # Le Mouel 201
    "Wassily Kandinsky (After)": "Wassily Kandinsky",  # ODE 15, 36, 58, 88, 176
    "D’après Wassily Kandinsky": "Wassily Kandinsky",  # ODE 207
    "After Wassily Kandinsky": "Wassily Kandinsky",  # Williamson 572
    "Alexandre CALDER": "Alexander Calder",  # Cannes 832–834, 1898–1976
    "Gerald Brockhurst": "Gerald Leslie Brockhurst",  # Clars 9082, Anais
    "Elsworth Kelly": "Ellsworth Kelly",  # Red Finch 131
    "Wilfredo Lam": "Wifredo Lam",  # Red Finch 21
    "Toulouse Lautrec": "Henri de Toulouse-Lautrec",  # Red Finch 213
    "George Braque": "Georges Braque",  # Red Finch 193 and 258
    "JOAN MIRÓ I FERRÀ": "Joan Miró",  # Setdart 17
    "D’après Bansky": "Banksy",  # ABC 218–228, born 1974
    "D’après Yoshimoto Nara": "Yoshitomo Nara",  # ABC 229–231, born 1959
    "After Francisco de Goya": "Francisco de Goya",  # Durán 410, La Tauromaquia
    "After Utagawa Hiroshige (reprint)": "Ando Hiroshige",  # Tiberius 1511
    "After Andy Warhol; published by teNeues, 2000": "Andy Warhol",  # Sofe 12029
    # The dates and alternate name distinguish Kunisada I from his successors.
    # https://daytonart.emuseum.com/people/819/utagawa-kunisada-i-toyokuni-iii/objects
    "Kunisada (1786 - 1864)": "Utagawa, Kunisada I",
    "Utagawa Kunisada / Toyokuni III": "Utagawa, Kunisada I",
    "Toyokuni III (Utagawa Kunisada)": "Utagawa, Kunisada I",
    "Utagawa Kunisada (Toyokuni III)": "Utagawa, Kunisada I",
    "Sharaku (active 1794 - 1795)": "Toshusai Sharaku",  # Fuji Arts 1231773, 1231778, 1232047
    "Arthur Dow": "Arthur Wesley Dow",  # Willow 37, Modern Art, Les Maîtres de l'Affiche 36
    "Thomas McKnight": "Thomas Frederick McKnight",  # https://www.swanngalleries.com/profile/thomas-frederick-mcknight/
    "Thomas Mcknight": "Thomas Frederick McKnight",  # Pristine, Westport and other serigraphs
    "Zoran Music": "Antonio Zoran Music",  # Cadastre de Cadavres, Willow 574–575 and Red Finch 13
    "Georg PFAHLER": "Georg Karl Pfahler",  # Schwab 452012, 1970 Venice Biennale
    "Charles DUFRESNE (after)": "Charles George Dufresne",  # Pastor 247, 1876–1938
    "HERGÉ (after)": "Hergé",  # Pastor 449, The Calculus Affair
}

# These short credits identify an artist only in the context of this edition.
# Keep them out of the roster and the general name index.
_LISTING_ARTPRICE_BOOKMARKS = {
    # Sworders 78–79 and Auction Partners 3444, 3450. See calendar_credit_evidence.
    ("Invaluable", "208204938", "Patrick Caulfield RA"): "Patrick Caulfield",
    ("Invaluable", "208204939", "Patrick Caulfield RA"): "Patrick Caulfield",
    ("Drouot", "36639613", "Georges Grosz"): "George Grosz",
    ("Drouot", "36639619", "Georges Grosz"): "George Grosz",
    # Rhoswens 536, Minerve 29–31 and Akiba 440. See calendar_credit_evidence.
    ("Drouot", "36316611", "After Chagall"): "Marc Chagall",
    ("Drouot", "36629990", "SPACE INVADER"): "Invader",
    ("Drouot", "36629991", "SPACE INVADER"): "Invader",
    ("Drouot", "36629992", "SPACE INVADER"): "Invader",
    ("Invaluable", "208269066", "After Bansky, P.O.W. Printmaking"): "Banksy",
    # Yellow Peacock 80, after Piranesi. See calendar_credit_evidence.
    ("Drouot", "36566601", "PIRANESE, D'après - XXe SIECLE"): "Giovanni Battista Piranesi",
    # Hannam's 950 and Rossini 12. Listing evidence is in calendar_credit_evidence.
    ("Drouot", "36587776", "Kiyoshi Sato"): "Kiyoshi Saito",
    ("Drouot", "36597854", "ARMAN Fernandez, d'après"): "Arman",
    # Rossini 50, Asymétrie, 1972. Preserve the auctioneer's after credit.
    # https://www.rossini.fr/lot/189757/36597892-calder-alexandre-dapres-asymetrie-1972-lithographie-originale
    ("Drouot", "36597892", "CALDER Alexandre, d'après"): "Alexander Calder",
    # Rossini 75. Keep the after credit and resolve only the original artist.
    # https://www.rossini.fr/lot/190492/36645248
    ("Drouot", "36645248", "George Braque d'après"): "Georges Braque",
    # Templum 336, Cuerpos y flores. https://artikabooks.com/obras/cuerpos-y-flores/
    ("Invaluable", "208140665", "Antonio López"): "Antonio López García",
    # Mytika 167, Paul Poiret, Deauville, Trémois, 1931.
    # https://parismuseescollections.paris.fr/en/node/263054
    ("Drouot", "36466749", "Van Dongen"): "Kees van Dongen",
    # Red Finch 204, Faksimile der Moderne 2. https://www.dorotheum.com/de/l/6406709/
    ("Drouot", "36570753", "After Klimt"): "Gustav Klimt",
}


def _signature(path: Path) -> tuple[str, int, int]:
    try:
        stat = path.stat()
        return str(path), stat.st_mtime_ns, stat.st_size
    except OSError:
        return str(path), 0, 0


def _read_text(signature: tuple[str, int, int]) -> str:
    try:
        return Path(signature[0]).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""


def _invaluable_name(url: str) -> str:
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or parsed.hostname not in {"invaluable.com", "www.invaluable.com"}
            or parsed.username or parsed.password or parsed.port not in {None, 443}
            or parsed.path.rstrip("/") != "/search"
        ):
            return ""
        return repeatedly_decode(parse_qs(parsed.query).get("artistName", [""])[0])
    except ValueError:
        return ""


def _liveart_artist(value: str) -> tuple[str, str] | None:
    if (
        not value or value != value.strip() or len(value) > 2000
        or "\\" in value or any(character.isspace() or ord(character) < 32 for character in value)
    ):
        return None
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https" or parsed.hostname != "www.liveart.ai"
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in {None, 443} or parsed.query or parsed.fragment
        ):
            return None
    except ValueError:
        return None
    match = re.fullmatch(r"/artists/([A-Za-z0-9]+)/([A-Za-z0-9][A-Za-z0-9-]*)/?", parsed.path)
    if match is None:
        return None
    return match.group(1), match.group(2).replace("-", " ")


def _without_initials(words):
    """Each form with exactly one single-letter word omitted."""
    return (words - {word} for word in words if len(word) == 1)


def _alias_index(records, *, liveart=False):
    index = defaultdict(list)
    for position, (provider_or_id, url, aliases) in enumerate(records):
        keys = set()
        for alias in aliases:
            if liveart:
                alias = liveart_artist_search_name(alias)
            name = artist_identity_key(alias)
            if not name:
                continue
            keys.add(name)
            surname = alias.split(",", 1)[0] if "," in alias else alias.split()[-1]
            surname = normalize_artist_name(surname)
            if len(surname.split()) == 1:
                keys.add(surname)
            # LiveArt full names require exact or explicitly verified aliases.
            # Other providers also allow one missing middle initial in either direction.
            if not liveart and len(name.split()) >= 2:
                words = frozenset(name.split())
                keys.add(("full", words))
                keys.update(("shortened", shorter) for shorter in _without_initials(words))
        for key in keys:
            index[key].append((position, provider_or_id, url))
    return index


@lru_cache(maxsize=8)
def _liveart_registry(bookmarks_signature):
    records = []
    for bookmark in parse_netscape_bookmarks(_read_text(bookmarks_signature)):
        if not any(folder.casefold() == "liveart" for folder in bookmark.folder_path):
            continue
        parsed = _liveart_artist(bookmark.url)
        if parsed is None:
            continue
        title = re.sub(r"\s*[-\u2013\u2014]\s*LiveArt\s*$", "", bookmark.title, flags=re.IGNORECASE)
        records.append((parsed[0], bookmark.url, (title, parsed[1])))
    return _alias_index(records, liveart=True)


@lru_cache(maxsize=8)
def _registry(bookmarks_signature, generated_signature):
    html = _read_text(bookmarks_signature)
    records = []
    for bookmark in extract_artprice_bookmarks(html):
        records.append(("artprice", bookmark.url, (
            bookmark.title.split(":", 1)[0], bookmark.slug_name,
        )))
    for bookmark in parse_netscape_bookmarks(html):
        if not any(folder.casefold() == "artists invaluable" for folder in bookmark.folder_path):
            continue
        name = _invaluable_name(bookmark.url)
        if name:
            records.append(("invaluable", bookmark.url, (name, bookmark.title.split(":", 1)[0])))

    # Generated links are secondary to curated bookmarks. They never trigger a
    # network request here; discovery is an explicit management command.
    try:
        generated = json.loads(_read_text(generated_signature)) if generated_signature is not None else {}
    except (ValueError, TypeError):
        generated = {}
    if isinstance(generated, dict) and generated.get("version") == 1:
        rows = generated.get("artists", [])
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or not isinstance(row.get("name"), str):
                continue
            url = row.get("url", "")
            if not isinstance(url, str):
                continue
            try:
                _validate_records([row])
            except ValueError:
                continue
            parsed = _valid_artprice_artist_url(url)
            records.append(("generated_artprice", url, (row["name"], parsed[1])))
    return _alias_index(records)


@lru_cache(maxsize=4096)
def _lookup(name, bookmarks_signature, generated_signature):
    name = _RESEARCH_CREDIT_ALIASES.get(normalize_artist_name(name), name)
    key = artist_identity_key(name)
    words = key.split()
    index = _registry(bookmarks_signature, generated_signature)
    candidates = set(index.get(key, ()))
    if len(words) >= 2:
        word_set = frozenset(words)
        candidates.update(index.get(("shortened", word_set), ()))
        for shorter in _without_initials(word_set):
            candidates.update(index.get(("full", shorter), ()))

    matches = {"artprice": {}, "invaluable": {}, "generated_artprice": {}}
    # A bookmark can match through several aliases. Keep its original position
    # so the first URL for each provider identity retains precedence.
    for _, provider, url in sorted(candidates):
        identity = _valid_artprice_artist_url(url)[0] if "artprice" in provider else artist_identity_key(_invaluable_name(url))
        matches[provider].setdefault(identity, url)
    if len(words) == 1:
        # A surname must identify one artist across both sources, even when
        # one candidate was curated and the other was discovered later.
        artprice = {**matches["generated_artprice"], **matches["artprice"]}
        # Caudron 142 credits an 1822 lithograph to Villeneuve. The surname
        # alone cannot identify the modern photographer Justin de Villeneuve.
        # https://www.interencheres.com/en-US/art-decoration/epiphanies-estampes-et-dessins-697238/lot-90553007.html
        if key == "villeneuve":
            artprice = {}
    else:
        artprice = matches["artprice"] or matches["generated_artprice"]
    invaluable = matches["invaluable"]
    artist_url = next(iter(artprice.values())) if len(artprice) == 1 else ""
    if not artprice and name in _ARTPRICE_CREDIT_BOOKMARKS:
        artist_url, _ = _lookup(_ARTPRICE_CREDIT_BOOKMARKS[name], bookmarks_signature, None)
    return (
        artist_url,
        next(iter(invaluable.values())) if len(invaluable) == 1 else "",
    )


@lru_cache(maxsize=4096)
def _liveart_lookup(name, bookmarks_signature):
    matches = {}
    name = liveart_artist_search_name(name)
    key = artist_identity_key(name)
    if not key:
        return ""
    for _, identity, url in _liveart_registry(bookmarks_signature).get(key, ()):
        matches.setdefault(identity, url)
    return next(iter(matches.values())) if len(matches) == 1 else ""


class ArtistResearchRegistry:
    """Check each local file once per batch, even when every artist is different."""

    @cached_property
    def _bookmarks(self):
        return _signature(Path(settings.BASE_DIR) / "docs" / "artist-links.html")

    @cached_property
    def _generated(self):
        return _signature(Path(settings.BASE_DIR) / "docs" / "artprice-artist-links.json")

    def research_urls(self, name: str, *, bookmarks_only: bool = False) -> tuple[str, str]:
        return _lookup(str(name or "").strip(), self._bookmarks, None if bookmarks_only else self._generated)

    def qualified_artprice_url(self, credit: str, *, source: str = "", source_lot_id: str = "") -> str:
        """Match a documented edition or one qualified full name to a unique bookmark."""
        verified = _LISTING_ARTPRICE_BOOKMARKS.get((source, source_lot_id, credit))
        name = verified or trackable_artist_name(credit)
        key = artist_identity_key(name)
        # A documented listing can identify a mononym. Keep the full-name
        # requirement for all other matches and reject competing bookmark IDs.
        if (not verified and len(key.split()) < 2) or key == artist_identity_key(credit):
            return ""
        index = _registry(self._bookmarks, None)
        matches = {}
        for _, provider, url in index.get(key, ()):
            if provider == "artprice":
                matches.setdefault(_valid_artprice_artist_url(url)[0], url)
        return next(iter(matches.values())) if len(matches) == 1 else ""

    def liveart_url(self, name: str) -> str:
        return _liveart_lookup(str(name or "").strip(), self._bookmarks)


def artist_research_urls(name: str, *, bookmarks_only: bool = False) -> tuple[str, str]:
    """Resolve artist links, optionally restricting the sources to artist-links.html."""
    return ArtistResearchRegistry().research_urls(name, bookmarks_only=bookmarks_only)


def artist_liveart_url(name: str) -> str:
    """Return one unambiguous saved LiveArt artist URL without a provider lookup."""
    return ArtistResearchRegistry().liveart_url(name)
