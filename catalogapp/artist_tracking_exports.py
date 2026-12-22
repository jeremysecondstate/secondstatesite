"""Project tracked artists into the existing Invaluable and Calendar documents."""

from __future__ import annotations

from functools import lru_cache
from html import unescape
from pathlib import Path
import re
from unicodedata import normalize
from urllib.parse import parse_qsl, quote, unquote, urlsplit

from .artprice_artist_links import artist_identity_key
from .bookmark_watchlist import invaluable_search_artists, is_archived_bookmark, parse_netscape_bookmarks
from .tracked_artists import (
    _ALIASES, _distinguish_hiroshige, expand_calendar_credit, is_tracking_name, tracking_search_name,
)
from .watchlist_drouot_pages import _SOURCE_CREDIT_ALIASES


BOOKMARKS = Path(__file__).resolve().parents[1] / "docs" / "artist-links.html"
_BULKS = ("BULK-1A", "BULK-1B", "BULK-2A", "BULK-2B", "BULK-3A")
_CAPACITY = "BULK-3A is full. Adding this artist would exceed the 8192-character URL limit."
_ALIAS_KEYS = {
    artist_identity_key(alias): artist_identity_key(name)
    for aliases in (_SOURCE_CREDIT_ALIASES, _ALIASES)
    for name, variants in aliases.items()
    for alias in variants
}


def _key(name):
    key = artist_identity_key(_distinguish_hiroshige(expand_calendar_credit(name)))
    return _ALIAS_KEYS.get(key, key)


def _additions(names, existing):
    if not isinstance(names, (list, tuple)):
        raise ValueError("Supply a list of artist names.")
    seen = {_key(name) for name in existing}
    for name in names:
        if not isinstance(name, str) or not name.isprintable() or len(name) > 160:
            raise ValueError("Use an artist name of up to 160 characters without markup or control characters.")
        name = normalize("NFC", " ".join(name.split()))
        if not is_tracking_name(name.replace(",", " ")):
            raise ValueError("Supply a single named artist.")
        key = _key(name)
        if key in seen:
            continue
        if "," in name:
            raise ValueError("Supply a single artist in canonical name order.")
        seen.add(key)
        yield tracking_search_name(name)


def bulk_3a_names(url: str) -> tuple[str, ...]:
    """Read artistName facets in bookmark order, retaining the exact display spelling."""
    if not isinstance(url, str):
        raise ValueError("Missing BULK-3A bookmark URL.")
    if len(url) > 8192:
        raise ValueError(_CAPACITY)
    parts = urlsplit(url)
    if (parts.scheme != "https" or parts.hostname not in {"www.invaluable.com", "invaluable.com"}
            or parts.username is not None or parts.password is not None or parts.port not in (None, 443)
            or parts.path.rstrip("/") != "/search" or parts.fragment or re.search(r"[\\\x00-\x1f\x7f]", url)):
        raise ValueError("BULK-3A must be a public Invaluable search.")
    query = parse_qsl(parts.query, keep_blank_values=True, errors="strict")
    names = tuple(unquote(value, errors="strict") for key, value in query if key.casefold() == "artistname")
    if not names or not all(name.strip() for name in names):
        raise ValueError("BULK-3A must have nonempty artistName facets.")
    return names


def _source(html):
    entries = [entry for entry in parse_netscape_bookmarks(html)
               if entry.title.upper() in _BULKS and not is_archived_bookmark(entry.folder_path)]
    urls = [entry.url for entry in entries if entry.title.upper() == "BULK-3A"]
    if len(urls) != 1:
        raise ValueError("Expected exactly one active BULK-3A bookmark.")
    existing = [name for entry in entries if entry.title.upper() != "BULK-3A"
                for name in invaluable_search_artists(entry.url)]
    return urls[0], (*existing, *bulk_3a_names(urls[0]))


@lru_cache(maxsize=2)
def _default_source(path, modified_ns, size):
    return _source(path.read_text(encoding="utf-8-sig"))


def _project(url, existing, names):
    # Insert after the last artist, leaving every category, filter and sort byte alone.
    end = max((m.end() for m in re.finditer(r"[?&]artistName=[^&]*", url, re.I)), default=0)
    if not end:
        raise ValueError("Cannot locate the BULK-3A artistName facets.")
    extra = ""
    for name in _additions(names, existing):
        extra += "&artistName=" + quote(quote(name, safe=""), safe="")
        if len(url) + len(extra) > 8192:
            raise ValueError(_CAPACITY)
    return url[:end] + extra + url[end:]


def bulk_3a_url(names: list[str]) -> str:
    """Return the active, projected search without reading the full export on every request."""
    try:
        stat = BOOKMARKS.stat()
        source = _default_source(BOOKMARKS, stat.st_mtime_ns, stat.st_size)
    except OSError as exc:
        raise ValueError("Cannot read the BULK-3A bookmark export.") from exc
    return _project(*source, names)


def _render_html(html, names):
    url, existing = _source(html)
    projected = _project(url, existing, names)
    if projected == url:
        return html
    # Never serialize the bookmark tree. Other bookmarks, including the overlapping
    # Asian Art search, may contain the very same names or filters.
    anchors = re.finditer(r"""<a\b[^>]*?\shref\s*=\s*(["'])([^<>]*?)\1[^>]*>\s*BULK-3A\s*</a\s*>""", html, re.I)
    targets = [m for m in anchors if unescape(m[2]) == url]
    if len(targets) != 1:
        raise ValueError("Cannot uniquely locate the BULK-3A bookmark URL.")
    target = targets[0]
    if target[2] == url.replace("&", "&amp;"):
        projected = projected.replace("&", "&amp;")
    elif target[2] != url:
        raise ValueError("Unsupported BULK-3A bookmark escaping.")
    return html[:target.start(2)] + projected + html[target.end(2):]


def _render_roster(text, names):
    lines = text.splitlines(keepends=True)
    headers = [i for i, line in enumerate(lines) if re.match(r"^\s*\|\s*#\s*\|\s*BULK-1A\b", line)]
    if len(headers) != 1:
        raise ValueError("Expected one Calendar artist table.")
    header = headers[0]
    labels = [re.sub(r" \(\d+\)$", "", cell.strip()) for cell in lines[header].split("|")[1:-1]]
    if labels not in (["#", *_BULKS], ["#", *_BULKS, "Calendar additions"]):
        raise ValueError("Unexpected Calendar artist columns.")
    start = header + 2
    separator = lines[header + 1].split("|")[1:-1] if start < len(lines) else []
    if len(separator) != len(labels) or not all(re.fullmatch(r":?-+:?", cell.strip()) for cell in separator):
        raise ValueError("Missing Calendar table separator or rows.")
    rows = []
    for line in lines[start:]:
        if not line.lstrip().startswith("|"):
            break
        row = line.split("|")
        if len(row) != len(labels) + 2 or row[1].strip() != str(len(rows) + 1) or row[-1].strip():
            raise ValueError("Invalid Calendar artist row.")
        rows.append(row)
    if not rows:
        raise ValueError("Missing Calendar artist rows.")
    end = start + len(rows)
    existing = [cell.strip() for row in rows for cell in row[2:-1] if cell.strip()]
    additions = list(_additions(names, existing))
    if not additions:
        return text
    column = labels.index("BULK-3A") + 1
    index = max((i + 1 for i, row in enumerate(rows) if row[column].strip()), default=0)
    for name in additions:
        if index == len(rows):
            previous = rows[-1]
            row = [previous[0], str(index + 1).rjust(len(previous[1]) - 1) + " "]
            row.extend(" " * len(cell) for cell in previous[2:-1])
            row.append(previous[-1])
            if not previous[-1].endswith("\n"):
                previous[-1] += "\r\n" if lines[header].endswith("\r\n") else "\n"
            rows.append(row)
        rows[index][column] = f" {name} ".ljust(len(rows[index][column]))
        index += 1
    count = sum(bool(row[column].strip()) for row in rows)
    lines[header] = re.sub(r"BULK-3A \(\d+\)", f"BULK-3A ({count})", lines[header])
    lines[start:end] = ["|".join(row) for row in rows]
    total = len(existing) + len(additions)
    intro = re.sub(r"\*\*\d+ artists\*\*", f"**{total} artists**", "".join(lines[:header]), count=1)
    return intro + "".join(lines[header:])


def render_tracking_files(html: bytes, roster: bytes, names: list[str]) -> tuple[bytes, bytes]:
    """Update each document independently, including a partially refreshed local copy."""
    updated_html = _render_html(html.decode("utf-8"), names)
    updated_roster = _render_roster(roster.decode("utf-8"), names)
    return updated_html.encode("utf-8"), updated_roster.encode("utf-8")
