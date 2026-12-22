"""Resolve Calendar credits against the artist table shared by all sources."""

from collections.abc import Iterable, Mapping
from functools import lru_cache
from pathlib import Path
import re
from types import MappingProxyType
import unicodedata

from .artprice_artist_links import artist_identity_key, normalize_artist_name
from .calendar_credit_evidence import verified_contributor
from .watchlist_drouot_pages import _SOURCE_CREDIT_ALIASES


CALENDAR_ROSTER = Path(__file__).resolve().parents[1] / "docs" / "invaluable-bulk-artists.md"

# The Invaluable artist filter uses Wassily, even on Vassily-titled lots.
# https://www.invaluable.com/artist/kandinsky-wassily-ooin3brqad/
# https://www.centrepompidou.fr/en/ressources/personne/co46yKq
_SEARCH_SPELLINGS = {"Wassily Kandinsky": ("Vassily Kandinsky",)}
_SEARCH_NAMES = {
    artist_identity_key(spelling): name
    for name, variants in _SEARCH_SPELLINGS.items()
    for spelling in (name, *variants)
}

# Confirmed alternate names seen on sale records. Enable each alias only
# while the corresponding artist is on the roster.
_ALIASES = {
    **_SEARCH_SPELLINGS,
    # Giraudeau 31–32, Rey & Guinot 256 and Flanders 329 all give 1886–1968.
    # https://www.centrepompidou.fr/fr/ressources/personne/cKxeGkM
    "Léonard Tsuguharu Foujita": ("Léonard Foujita", "Tsuguharu Foujita"),
    "Romare Howard Bearden": ("Romare Bearden",),
    # Michaan's lot 4071 names the Estate of Roy Lichtenstein in the description.
    # https://auction.michaans.com/online-auctions/michaans/roy-lichenstein-mirror-screenprint-9627826
    "Roy Lichtenstein": ("Roy Lichenstein",),
    # Cuxhaven 378 lot 5030 gives 1904–1989 and the 1958 Place des Vosges print (M&L 63).
    # https://www.artcurial.com/en/sales/IT6271/lots/71-a
    "Salvador Dalí": ("Salvatore Dali",),
    # Tiroche 369 lot 525, Composition with Dominoes, 1947 (Saphire E20).
    # https://www.tiroche.co.il/auction/369-israeli-international-art-en/lot-525-fernand-leger
    "Fernand Léger": ("Fernand Le'ger",),
    # Case Auctions, January 31, 2027. Lot 947 spells Laurent "Lauent" (1888–1950).
    # https://auction.caseantiques.com/online-auctions/case-antiques/10-signed-icart-erotica-prints-incl-rare-9181726
    "Louis Icart": ("Louis Justin Lauent Icart",),
    # Lot 1142 names Karel Appel in the heading and gives his full name (1921–2006).
    # https://auction.caseantiques.com/online-auctions/case-antiques/2-karel-appel-signed-modernist-color-serigraphs-9222079
    "Karel Appel": ("Karel Christiaan Appel",),
    # Red Finch 21, Les Demeures d'Hypnos (1976), edition of 99.
    # https://auctionet.com/en/2995114-wifredo-lam-cuba-1902-82-les-demeures-d-hypnos-1976-signed-and-numbered-10-99
    "Wifredo Lam": ("Wilfredo Lam",),
    # Red Finch 131 (Drouot 36570683), Mallarmé's 1992 edition with 11 lithographs.
    # https://www.moma.org/collection/works/17985
    "Ellsworth Kelly": ("Elsworth Kelly",),
    # Red Finch 193 and 258, Maeght's Théogonie and Sauret's Braque Lithographe.
    # https://goulandris.gr/en/artwork/braque-georges-theogony
    # https://www.metmuseum.org/art/collection/search/427331
    "Georges Braque": ("George Braque",),
    # Setdart 17, Barcelona 1893–1983, XVII Salón de la Infancia y de la Juventud.
    # https://www.setdart.com/lote/obra-grafica/joan-miro-351438971/
    "Joan Miró": ("Joan Miró i Ferrà",),
    # Clars lot 9082, Anais, 1890–1978. https://www.nationalgalleries.org/art-and-artists/102739
    "Gerald Leslie Brockhurst": ("Gerald Brockhurst",),
    "Will Barnet": ("Will R. Barnet", "Will Barnett"),
    "Leroy Neimann": ("LeRoy Neiman",),
    "John W Nieto": ("John Nieto",),
    "Friedensreich Hundertwasser": ("Friedrich Hundertwasser",),
    "Albrecht Dürer": ("Albrecht Duerer", "Albert Dürer"),
    "Alexander (1898) Calder": ("Alexandre Calder",),
    "Antoni Tàpies": ("Antoni Tàpies Puig",),
    # Red Finch 213, frontispiece for Yvette Guilbert, Bliss, Sands & Co., 1898.
    # https://onlineonly.christies.com/s/modern-edition/henri-de-toulouse-lautrec-1864-1901-31/69501
    "Henri de Toulouse-Lautrec": ("Henri Marie Raymond de Toulouse-Lautrec-Monfa", "Toulouse Lautrec"),
    "Sonia Delaunay": ("Sonia Delaunay-Terk",),
    "Yoshitomo Nara": ("Yoshimoto Nara",),
    "Christo": ("Christo-Jeanne Claude",),
    "Auguste Renoir": ("Pierre-Auguste Renoir", "August Renoir"),
    "Francisco de Goya": ("Goya",),
    "Giovanni Battista Piranesi": ("Giovanni Battista Piranèse", "Jean-Baptiste Piranèse"),
    "Rembrandt": ("Rembrandt Harmensz. van Rijn",),
    "Alphonse Mucha": ("Alfons Mucha",),
    # Invaluable indexes Clifton Karhu's works under this spelling.
    "Clifton Carhu": ("Clifton Karhu",),
    "Hiroshige (1797)": ("Ando Hiroshige", "Utagawa Hiroshige", "Utagawa Hiroshige I"),
    "Tsuchiya Koitsu": ("Tuschiya Koitsu",),
    "David Hockney": ("David Hockney R.A.",),
    "Shepard Fairey": ("Shepard Fairey (Obey)",),
    "Mary Corita Kent": ("Corita Kent (Sister Mary Corita)", "Corita Kent"),
    "Arthur Dow": ("Arthur Wesley Dow",),
}

# Match complete credits against the current roster without changing the
# displayed credit or accepting the same surname or typo in other contexts.
_VERIFIED_CONTRIBUTORS = {
    # Akiba 460, Flowers in a Vase. Retain the reproduction credit and publisher.
    # https://www.invaluable.com/auction-lot/after-pierre-auguste-renoir-french-18411919-flowers-in-a-vase-embellished-giclee-460-c-3533d9947c
    "After Pierre-Auguste Renoir by Fine Art Inc., Canada": ("Auguste Renoir",),
    # ABC 218–228, after Banksy (1974), including Girl with Balloon and Love Is in the Air.
    # https://www.sdvabc.com/catalogue/184645?lang=fr&max=50&offset=200&search=
    # https://www.christies.com/artists/banksy
    "D’après Bansky": ("Banksy",),
    # Setdart 75 includes 14 reproductions of Salvador Dalí's Divine Comedy illustrations.
    # https://www.setdart.com/lote/obra-grafica/josep-valles-351453650/
    # https://exhibitions.salvador-dali.org/es/la-divina-comedia-de-dante-alighieri-ilustrada-por-salvador-dali/
    "JOSEP VALLÈS I ROVIRA, with reproductions after DALÍ": ("Salvador Dalí",),
    # Red Finch, Rare Illustrated Books & Fine Prints
    # 24 · https://catalogue.bnf.fr/ark:/12148/cb30663461p
    "Cézanne, Bonnard, Denis, Roussel, Matisse, Vuillard and Maillol": (
        "Pierre Bonnard", "Henri Matisse", "Aristide Maillol",
    ),
    # 34 · https://www.bibliorare.com/wp-content/uploads/catalogue/pdf/catalogue-livres_ill-2017_03_31-LD.pdf#page=40
    "Matisse, Vlaminck, Derain, Van Dongen, Bonnard and others": (
        "Henri Matisse", "Pierre Bonnard",
    ),
    # 35 · https://www.michelfillion.com/detail.php?titre=chagall-verve-27-28
    "Braque, Chagall, Giacometti, Léger, Matisse, Masson, Miró and others": (
        "Marc Chagall", "Alberto Giacometti", "Henri Matisse", "Joan Miró",
    ),
    # 43 and 140 · https://www.gonnelli.it/it/asta-0058/duret-theodore-histoire-des-peintres-impressio.asp
    "Renoir and Guillaumin": (
        "Auguste Renoir",
    ),
    # 67 · https://www.artcurial.com/ventes/3298/lots/28-a
    "Chagall and Soulages": (
        "Marc Chagall", "Pierre Soulages",
    ),
    # 106 · https://www.artcurial.com/ventes/3298/lots/28-a
    "Soulages, Music, Consagra, Matisse, Kandinsky, Magnelli, Arp, Ernst, Miro and Laurens": (
        "Pierre Soulages", "Henri Matisse", "Max Ernst", "Joan Miró",
    ),
    # 120 · https://www.mchampetier.com/Joan-Miro-dlm-107-108-109-111382-revue-derriere-le-miroir.html
    "Miro, Chagall, Giacometti and Tal-Coat": (
        "Joan Miró", "Marc Chagall", "Alberto Giacometti",
    ),
    # 130 · https://www.schorr-collection.com/works-on-paper/baigneuse-assise-seated-bather
    "Callot, Corott, Besnard, Diaz, Millet, Lebourg, Pissarro, Roll, Renoir, Rodin, Sisley and others": (
        "Auguste Renoir",
    ),
    # 132 · https://apicefront.pico.promemoriagroup.com/wp/wp-content/uploads/2020/06/1956_1957_08.pdf#page=5
    "Arp, Miró and Dubuffet": (
        "Joan Miró",
    ),
    # 135 and 249, Duret, Die Impressionisten (also https://id.rijksmuseum.nl/300263458) · https://www.reiss-sohn.de/wp-content/uploads/auction-pdf/200.pdf#page=244
    "Renoir and after Cézanne": (
        "Auguste Renoir",
    ),
    # 136 · https://www.christies.com/en/lot/lot-5396012
    "Adami, Calder, Camacho, Cárdenas, César, Corneille, Erró, Jorn, Kowalski, Lam, Miró, Pignon, Rebeyrolle, Tàpies and Vedova": (
        "Alexander Calder", "Wifredo Lam", "Joan Miró", "Antoni Tàpies",
    ),
    # 143 · https://en.amorosart.com/artwork-matisse-derri%C3%88re_le_miroir_n_363738_sur_quatre_murs_lithographies_de_matisse_mir%C3%B3_chagall_l%C3%A9ger_1951-149931.html
    "After Braque, Matisse, Miró, Chagall, Léger and Bazaine": (
        "Henri Matisse", "Joan Miró", "Marc Chagall", "Fernand Léger",
    ),
    # 166 · https://www.ursusbooks.com/pages/books/173353/fernand-leger-aragon/contrastes
    "Daniel Jacomet after Léger": (
        "Fernand Léger",
    ),
    # 174 · https://www.bibliorare.com/wp-content/uploads/catalogue/pdf/alde-30-nov-2018.pdf#page=19
    "Pissarro, Renoir, Cézanne, Guillaumin, Monet and Sisley": (
        "Auguste Renoir",
    ),
    # 198 · https://www.bernettrarebooks.com/pages/books/53372/banner-multiples-calendar-1969
    "J. Dine, R. Indiana, N. Krushenick, R. Lichtenstein, A. Warhol and T. Wesselmann": (
        "Jim Dine", "Robert Indiana", "Roy Lichtenstein", "Andy Warhol",
    ),
    # 235, Lauzet after Renoir (the two Degas plates are missing) · https://www.metmuseum.org/art/collection/search/371202
    "Auguste-Marie Lauzet after Degas, Manet, Monet, Pissarro, Renoir, Sisley, Morisot, Cassatt and others": (
        "Auguste Renoir",
    ),
    # 256 · https://drouot.com/en/l/36570805-verve-5-6-7-8-1939-1940-braque-matisse-leger-and-othersthree
    "Braque, Rouault, Derain, Léger, Matisse and others": (
        "Henri Matisse",
    ),
    # 280 · https://www.gazette-drouot.com/en/lots/13302994-rene-magritte-1898-1967
    "Magritte, Braumer and Cesar": (
        "René Magritte",
    ),
}

_QUALIFIER = re.compile(
    r"^\(?(?:after|nach|naar|después de|attributed to|d['’]après|attribuée? à|"
    r"based on(?: (?:a work|works) by)?|according to)\)?\s+", re.I
)
_END_QUALIFIER = re.compile(
    r"(?:[, ]+|\s*\()(?:after|copy after|based on|attributed(?: to)?|despu[eé]s|d['’]après|attribuée? à)[.)]*$", re.I
)
# Keep a spaced lifespan such as (1797 - 1858) intact for _LIFESPAN
# when it belongs to one of several credited artists.
_CONTRIBUTORS = re.compile(
    r"\s*;\s*|\s+(?:and|et|und|&|\+|×|x|/|-(?!\s+\d{4}\s*\))|with|after\.?|d['’]après)\s+", re.I
)
_CREDIT_ROLE = re.compile(
    r"\s*\((?:lithographs?|etchings?|screenprints?|illus\.|as catalogued|signature attributed|"
    r"ink drawing|bois gravés|reproductions?|reprint|catalogue|collotype after his drawing|"
    r"sculptor, signatory and attributed photographer|catalogued as [^()]+|"
    r"(?:engraved|interpretive engraving) by [^()]+)\)(?=$|[,;]|\s)", re.I
)
_PORTFOLIO_LEAD = re.compile(r"^various artists,?\s+including\s+", re.I)
_SLEEVE_CREDIT = re.compile(r"^(?:a )?record sleeve by\s+", re.I)
_GROUP_CREDIT = re.compile(r"(?:d['’]après )?plusieurs artistes,\s+de (\S+) à (\S+)", re.I)
_NATIONALITY = (
    r"American|Argentine|Australian|Austrian|Belgian|Brazilian|British|Canadian|Chilean|Chinese|"
    r"Colombian|Cuban|Czech|Danish|Dutch|Egyptian|English|Finnish|French|German|Greek|Hungarian|"
    r"Indian|Irish|Israeli|Italian|Japanese|Korean|Mexican|Norwegian|Polish|Portuguese|Romanian|"
    r"Russian|Scottish|South African|Spanish|Swedish|Swiss|Turkish|Ukrainian|Uruguayan|Venezuelan|Welsh"
)
_LIFESPAN = re.compile(
    rf"\s*\(\s*(?:(?:{_NATIONALITY})(?:[- /]+(?:{_NATIONALITY}))?[,\s]+)?"
    r"(?:(?:b\.|born)\s*\d{4}|(?:c\.\s*)?\d{4}\s*[-–—]\s*(?:\d{4})?)\s*\)$", re.I
)
_REFERENCE_ONLY = re.compile(
    r"\b(?:inspired by|(?:in (?:the )?)?(?:style|manner|taste) of|school of|circle of|follower of|"
    r"homage to|hommage à|portrait of|subject of|depicting|exhibitions? of|école de|"
    r"dans (?:le style|la manière) de)\b", re.I
)


# Invaluable distinguishes these two Hiroshige credits by year. Preserve
# the 1826 label before general normalization drops parenthetical dates.
_HIROSHIGE_1826 = re.compile(
    r"(\bHiroshige)\s*\(\s*(?:Japanese[,\s]+)?(?:(?:born|b\.|c\.)\s*)?"
    r"1826(?:\s*[-–—]\s*(?:\d{4})?)?\s*\)", re.I,
)


def _distinguish_hiroshige(value: str) -> str:
    return _HIROSHIGE_1826.sub(r"\1 1826", value)


def calendar_artist_keys(*, staff_identities: Iterable[str] = ()) -> frozenset[str]:
    """Include explicit staff additions with the same aliases as the desktop roster."""
    published = tracked_artist_keys(CALENDAR_ROSTER)
    additions = set(staff_identities) - published
    if not additions:
        return published
    aliases = _roster_aliases()
    variants = (artist_identity_key(alias) for key in additions for alias in aliases.get(key, ()))
    return published.union(additions, variants)


def tracked_artist_keys(bookmark_path: Path) -> frozenset[str]:
    return frozenset(tracked_artist_names(bookmark_path))


def tracked_artist_names(bookmark_path: Path) -> Mapping[str, str]:
    path = Path(bookmark_path)
    # Older workers and migration 0060 supply the bookmarks path. Those searches
    # can cover any number of artists, so only read the adjacent roster.
    if path.suffix.lower() == ".html":
        path = path.with_name(CALENDAR_ROSTER.name)
    stat = path.stat()
    return _load_names(path, stat.st_mtime_ns, stat.st_size)


@lru_cache(maxsize=4)
def _load_names(path: Path, modified_ns: int, size: int) -> Mapping[str, str]:
    # The optional last column adds Calendar artists independently of intake searches.
    # Only numbered rows under an exact roster header can supply artist credits.
    # Discovery searches such as BULK-3B can overlap several roster columns.
    # The table schema is independent of the collector's list of searches.
    bulk_header = ("#", "BULK-1A", "BULK-1B", "BULK-2A", "BULK-2B", "BULK-3A")
    lines = iter(path.read_text(encoding="utf-8-sig").splitlines())
    for line in lines:
        header = tuple(re.sub(r"\s+\(\d+\)$", "", cell.strip()) for cell in line.strip().split("|")[1:-1])
        if header in (bulk_header, (*bulk_header, "Calendar additions")):
            break
    else:
        raise ValueError(f"Missing Calendar artist table in {path}.")
    separator = next(lines, "").strip().split("|")[1:-1]
    if len(separator) != len(header) or not all(re.fullmatch(r":?-+:?", cell.strip()) for cell in separator):
        raise ValueError(f"Missing Calendar table separator in {path}.")
    names = {}
    for line in lines:
        if not line.strip().startswith("|"):
            break
        cells = [cell.strip() for cell in line.strip().split("|")[1:-1]]
        if len(cells) != len(header) or not cells[0].isdigit():
            raise ValueError(f"Invalid Calendar artist row in {path}: {line}")
        for name in cells[1:]:
            if name:
                key = artist_identity_key(_distinguish_hiroshige(name))
                if not key or key in names:
                    raise ValueError(f"Invalid or duplicate Calendar artist in {path}: {name}")
                names[key] = name
    if not names:
        raise ValueError(f"Empty Calendar artist table in {path}.")
    aliases = _roster_aliases()
    for key, name in list(names.items()):
        for alias in aliases.get(key, ()):
            names.setdefault(artist_identity_key(alias), name)
    return MappingProxyType(names)


@lru_cache(maxsize=1)
def _roster_aliases():
    aliases = dict(_SOURCE_CREDIT_ALIASES)
    for name, variants in _ALIASES.items():
        key = artist_identity_key(name)
        aliases[key] = (*aliases.get(key, ()), *variants)
    # A staff addition or older table may have used the alternate spelling first.
    for name, variants in _SEARCH_SPELLINGS.items():
        for variant in variants:
            aliases[artist_identity_key(variant)] = (name,)
    return aliases


def separate_after_credit(credit: str) -> str:
    # Roland 677 describes two prints. The style reference applies only to
    # the first, and the second has its own explicit After credit.
    # https://www.invaluable.com/auction-lot/2-japanese-woodblock-prints-677-c-c259da330c
    match = re.fullmatch(
        r"In the style of Utagawa Kuniyoshi and (after Utagawa Hiroshige)", credit.strip(), re.I,
    )
    return match[1] if match else ""


def expand_calendar_credit(credit: str) -> str:
    # Cnock 438 (Drouot 36444786) names Takashi Murakami on the reverse of 115/300.
    # Match the whole credit before stripping dates or splitting contributors.
    if (credit or "").strip().casefold() == "murakami":
        return "Takashi Murakami"
    return credit


# A full Calendar currently has over 20,000 distinct credits. Cache their
# normalized keys, never the result of checking a particular roster.
@lru_cache(maxsize=32768)
def _credit_keys(credit: str) -> tuple[str, ...]:
    verified = _VERIFIED_CONTRIBUTORS.get(credit.strip(), ())
    credit = expand_calendar_credit(credit)
    credit = _distinguish_hiroshige(separate_after_credit(credit) or credit)

    def identity(value):
        value = _LIFESPAN.sub("", _SLEEVE_CREDIT.sub("", value.strip()))
        value = re.sub(r"\s+for Artika$", "", value, flags=re.I)
        return artist_identity_key(_END_QUALIFIER.sub("", _QUALIFIER.sub("", value)))

    # Remove only known role notes before splitting a credit. A note can
    # contain commas, "after" or "and" without naming another contributor.
    credit = _PORTFOLIO_LEAD.sub("", _CREDIT_ROLE.sub("", credit.strip()))
    # An inspiration or subject clause can name several artists. Its scope
    # extends over those names even when they are joined by "and".
    parts = _REFERENCE_ONLY.split(credit, maxsplit=1)
    if len(parts) == 2 and not re.sub(r"^\s*\([^()]*\)$", "", parts[1]).strip(" .,;-)"):
        # "Picasso, Pablo (style of)" describes a reference as well.
        return ()
    credit = parts[0].rstrip(" ,;-(")
    contributors = _CONTRIBUTORS.split(credit)
    keys = [artist_identity_key(name) for name in verified]
    if len(contributors) > 1:
        keys.append(identity(credit))
    for part in contributors:
        keys.append(identity(part))
        # A two-part credit may be surname-first. In longer lists a mononym
        # can lead the list or follow a full name, but "Vahanyan, Arman"
        # must never qualify through the forename alone.
        if "," in part:
            items = [identity(name) for name in part.split(",") if name.strip()]
            for index, key in enumerate(items):
                if " " in key or (len(items) >= 3 and (index == 0 or " " in items[index - 1])):
                    keys.append(key)
    return tuple(dict.fromkeys(filter(None, keys)))


def is_tracked_credit(credit: str, tracked_keys: frozenset[str]) -> bool:
    return bool(credit) and not tracked_keys.isdisjoint(_credit_keys(credit))


_UNNAMED = re.compile(
    r"\b(?:unknown|unidentified|uncredited|unsigned|illegible|anonymous|anon|anonyme|inconnu|"
    r"unbekannt|various|multiple|assorted|miscellaneous|artists?|artistes?|school|collection|"
    r"portfolio|unattributed|unlisted|untitled|motifs by|workshop|studio of|attributed|possibly)\b"
    r"|^(?:n[. ]?a|none|null|tbd|not listed|not provided|not specified)\.?$", re.I
)


def is_tracking_name(name: str) -> bool:
    """Require an individual name safe in both the search and Markdown table."""
    return (
        2 <= len(name) <= 160 and name[0].isalpha()
        and not (_REFERENCE_ONLY.search(name) or _UNNAMED.search(name) or _CONTRIBUTORS.search(name))
        and all(c.isalpha() or c in " .-'’" or unicodedata.category(c).startswith("M") for c in name)
    )


def tracking_search_name(name: str) -> str:
    """Use the verified artist filter for an already validated individual name."""
    return _SEARCH_NAMES.get(artist_identity_key(name), name)


def trackable_artist_name(credit: str) -> str:
    """Only promote a single named creator that will match the original lot."""
    if not credit or any(unicodedata.category(c).startswith("C") for c in credit):
        return ""
    name = unicodedata.normalize("NFC", " ".join(credit.split()))
    name = _END_QUALIFIER.sub("", _QUALIFIER.sub("", _LIFESPAN.sub("", _CREDIT_ROLE.sub("", name))))
    if "," in name:
        parts = [part.strip() for part in name.split(",")]
        if len(parts) != 2 or not all(parts) or all(" " in part for part in parts):
            return ""
        if parts[1].lower().rstrip(".") not in {"jr", "sr", "ii", "iii", "iv"}:
            parts.reverse()
        name = " ".join(parts)
    if not is_tracking_name(name):
        return ""
    name = " ".join(word.title() if word.isupper() and word not in {"II", "III", "IV"} else word
                    for word in name.split())
    key = artist_identity_key(name)
    if not key or len(key) > 320 or not is_tracked_credit(credit, frozenset({key})):
        return ""
    return tracking_search_name(name)


def allows_watchlist_credit(source_credit: str) -> bool:
    """Legacy predicate for records that may need a retained attribution."""
    return _GROUP_CREDIT.fullmatch((source_credit or "").strip()) is not None


def is_calendar_artist(artist: str, artist_watchlist_name: str, keys: frozenset[str], *,
                       source: str = "", source_lot_id: str = "") -> bool:
    """Require a credited roster artist. Search labels cannot override a different creator."""
    if is_tracked_credit(artist, keys):
        return True
    # A surname or abbreviated group credit needs a documented listing,
    # an unchanged source credit and a contributor on the current roster.
    if source_lot_id and is_tracked_credit(verified_contributor(source, source_lot_id, artist), keys):
        return True
    if not artist_watchlist_name:
        return False
    # Accept only a single exact identity as a retained label. For abbreviated
    # group credits (e.g. "de Dürer à Dufy"), corroborate its surname too.
    group = _GROUP_CREDIT.fullmatch((artist or "").strip())
    if not group or artist_identity_key(_distinguish_hiroshige(artist_watchlist_name)) not in keys:
        return False
    name = normalize_artist_name(artist_watchlist_name.split(",")[0]).split()
    return bool(name) and name[-1] in {normalize_artist_name(surname) for surname in group.groups()}


def tracked_artist_match(credit: str, roster: Mapping[str, str]) -> str:
    return next((roster[key] for key in _credit_keys(credit or "") if key in roster), "")
