"""Artprice print visual searches, generated offline from trusted artist links."""

from html import escape
import re

from catalogapp.artprice_artist_links import _valid_artprice_artist_url, extract_artprice_bookmarks


VISUAL_FOLDER = "ARTPRICE VISUAL SEARCH"


def visual_url_for_id(artist_id: str) -> str:
    if not re.fullmatch(r"[1-9][0-9]*", artist_id):
        return ""
    return f"https://www.artprice.com/visual-search/search?filter_idartists={artist_id}&filter_idcategories=2"


def artprice_visual_url(artist_url: str) -> str:
    """Use an artist's ID only. Searches, artwork titles and saved lot IDs are not artist IDs."""
    parsed = _valid_artprice_artist_url(artist_url)
    return visual_url_for_id(parsed[0]) if parsed else ""


def bookmark_folder(html: str, name: str) -> tuple[re.Match, re.Match] | None:
    """Locate one Netscape bookmark folder without serializing the rest of the export."""
    headings = list(re.finditer(
        rf"(?P<indent>[ \t]*)(?:<DT>\s*)?<H3\b[^>]*>\s*{re.escape(name)}\s*</H3>\s*<DL\b[^>]*>(?:<p>)?",
        html, re.I,
    ))
    if not headings:
        return None
    if len(headings) != 1:
        raise ValueError(f"Expected one {name} folder.")
    heading, = headings
    depth = 1
    for tag in re.compile(r"</?DL\b[^>]*>(?:<p>)?", re.I).finditer(html, heading.end()):
        depth += -1 if tag[0].startswith("</") else 1
        if not depth:
            return heading, tag
    raise ValueError(f"The {name} folder is not closed.")


def sync_artprice_visual_links(html: str) -> str:
    """Maintain one sibling folder in source order, keeping the first label for each artist ID."""
    source = bookmark_folder(html, "ARTPRICE")
    if not source:
        raise ValueError("The bookmarks file must contain an ARTPRICE folder.")
    heading, end = source
    indent = heading["indent"]
    newline = "\r\n" if "\r\n" in html else "\n"
    entries = {}
    for artist in extract_artprice_bookmarks(html):
        url = visual_url_for_id(artist.artist_id)
        if url:
            name = artist.title.partition(":")[0].strip() or artist.slug_name
            entries.setdefault(url, name)
    lines = [f"{indent}<DT><H3>{VISUAL_FOLDER}</H3>", f"{indent}<DL><p>"]
    for url, name in entries.items():
        lines.append(f'{indent}    <DT><A HREF="{escape(url)}">{escape(name)}: Artprice — Visual search (Prints/Multiples)</A>')
    lines.append(f"{indent}</DL><p>")
    block = newline.join(lines)
    existing = bookmark_folder(html, VISUAL_FOLDER)
    if existing:
        start, stop = existing
        if start.start() < end.end() and stop.end() > heading.start():
            raise ValueError("Keep the visual search and artist folders separate.")
        return html[:start.start()] + block + html[stop.end():]
    return html[:end.end()] + newline + block + html[end.end():]
