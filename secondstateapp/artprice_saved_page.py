"""Read artwork thumbnails from a browser's saved Artprice page and companion files."""

import base64
from pathlib import PurePosixPath
import re
from urllib.parse import unquote
from zipfile import BadZipFile, ZipFile
from zlib import error as ZlibError

from bs4 import BeautifulSoup

from .artprice_max_bid import VISUAL_LOT_URL_PREFIX, parse_auction_results, visual_sale_cards
from .calendar_images import MAX_SAVED_IMAGE_BYTES, prepare_saved_calendar_image


MAX_ARTPRICE_HTML_BYTES = 5 * 1024 * 1024
MAX_ARTPRICE_ARCHIVE_BYTES = 25 * 1024 * 1024
MAX_ARTPRICE_UNPACKED_BYTES = 100 * 1024 * 1024
_LOT_ID = re.compile(r"lot-([0-9]+)\Z")
_IMAGE_SUFFIXES = {"", ".jpg", ".jpeg", ".png", ".webp"}


def _safe_member_name(name):
    return (
        name
        and "\\" not in name and ":" not in name and "\0" not in name
        and all(part not in {"", ".", ".."} for part in name.split("/"))
    )


def _archive_members(archive):
    members = {}
    seen = set()
    entries = archive.infolist()
    if len(entries) > 4096 or sum(entry.file_size for entry in entries) > MAX_ARTPRICE_UNPACKED_BYTES:
        raise ValueError("The saved Artprice ZIP exceeds the unpacked size or file count limit.")
    for entry in entries:
        name = entry.orig_filename.removesuffix("/")
        if not _safe_member_name(name) or name in seen:
            raise ValueError("The saved Artprice ZIP contains an invalid or duplicate path.")
        seen.add(name)
        if not entry.is_dir():
            members[name] = entry
    return members


def _read_member(archive, member, limit, label):
    if member.file_size > limit:
        raise ValueError(f"The saved Artprice {label} exceeds its size limit.")
    with archive.open(member) as stream:
        content = stream.read(limit + 1)
    if len(content) != member.file_size or len(content) > limit:
        raise ValueError(f"The saved Artprice {label} has an invalid size.")
    return content


def _companion_image_path(page, src):
    # Saved browser URLs can escape spaces and parentheses. Look up only a
    # relative member of this page's own companion folder.
    if not isinstance(src, str) or "?" in src or "#" in src:
        return None
    name = unquote(src).removeprefix("./")
    if not _safe_member_name(name) or not name.startswith(page.stem + "_files/"):
        return None
    path = page.parent / name
    if path.suffix.lower() not in _IMAGE_SUFFIXES or path.stem.casefold() == "img-non-dispo":
        return None
    return str(path)


def visual_sales_without_photos(html: str) -> set[str]:
    """Only an explicit Artprice placeholder rules out recovering a companion file."""
    if "ai-result-card__no-pict" not in html:
        return set()
    placeholders, pictured = set(), set()
    for provider_id, _, _, link in visual_sale_cards(BeautifulSoup(html, "html.parser")):
        if link.select_one(".ai-result-card__image img[src]"):
            pictured.add(provider_id)
        elif link.select_one(".ai-result-card__no-pict"):
            placeholders.add(provider_id)
    return placeholders - pictured


def _sale_image_sources(soup, visual):
    if visual:
        for provider_id, _, _, link in visual_sale_cards(soup):
            for image in link.select(".ai-result-card__image img[src]"):
                yield provider_id, image["src"]
        return
    for tile in soup.find_all("div", id=_LOT_ID):
        for image in tile.select(".lot-img img[src]"):
            if image.find_parent("div", id=_LOT_ID) is tile:
                yield tile["id"][4:], image["src"]


def _read_sale_images(page, html, read_image):
    sales = parse_auction_results(html)
    sold_ids = {sale.provider_id for sale in sales}
    visual = (sales[0].provider_url or "").startswith(VISUAL_LOT_URL_PREFIX)
    images = {}
    decoded = {}
    decoded_size = 0
    soup = BeautifulSoup(html, "html.parser")
    for provider_id, src in _sale_image_sources(soup, visual):
        if provider_id not in sold_ids or provider_id in images:
            continue
        path = _companion_image_path(page, src)
        if path is None:
            continue
        if path not in decoded:
            raw = read_image(path)
            if raw is None:
                continue
            try:
                jpeg = prepare_saved_calendar_image(base64.b64encode(raw).decode("ascii"))
            except ValueError as exc:
                raise ValueError(f"The saved artwork image for Artprice sale {provider_id} is invalid.") from exc
            decoded_size += len(jpeg)
            if decoded_size > MAX_ARTPRICE_ARCHIVE_BYTES:
                raise ValueError("The saved Artprice artwork exceeds the total image size limit.")
            decoded[path] = jpeg
        images[provider_id] = decoded[path]
    return images


def read_artprice_companion_images(filename, html, files):
    """Read matching raster uploads using the same sale mapping as ZIP imports."""
    def read_image(path):
        upload = files.get(path)
        if upload is None:
            return None
        if upload.size > MAX_SAVED_IMAGE_BYTES:
            raise ValueError("The saved Artprice artwork image exceeds its size limit.")
        try:
            content = upload.read(MAX_SAVED_IMAGE_BYTES + 1)
        except (OSError, ValueError):
            raise ValueError("The saved Artprice artwork image could not be read.") from None
        if len(content) != upload.size or len(content) > MAX_SAVED_IMAGE_BYTES:
            raise ValueError("The saved Artprice artwork image has an invalid size.")
        return content

    return _read_sale_images(PurePosixPath(filename), html, read_image)


def read_artprice_saved_page(upload) -> tuple[str, bytes, dict[str, bytes]]:
    """Return HTML basename, original HTML bytes, and clean JPEGs keyed by sold Artprice lot ID."""
    try:
        upload.seek(0, 2)
        if upload.tell() > MAX_ARTPRICE_ARCHIVE_BYTES:
            raise ValueError("The saved Artprice ZIP must be 25 MB or smaller.")
        upload.seek(0)
        with ZipFile(upload) as archive:
            members = _archive_members(archive)
            pages = []
            for name in members:
                path = PurePosixPath(name)
                if (path.suffix.lower() in {".html", ".htm"}
                        and "__MACOSX" not in path.parts and not path.name.startswith("._")
                        and not any(part.casefold().endswith("_files") for part in path.parts[:-1])):
                    pages.append(path)
            if len(pages) != 1:
                raise ValueError("Include one saved Artprice HTML page and its companion folder in each ZIP.")
            page = pages[0]
            companion = str(page.with_name(page.stem + "_files")) + "/"
            if not any(name.startswith(companion) for name in members):
                raise ValueError("Include the saved HTML page's matching _files folder in the Artprice ZIP.")
            raw_html = _read_member(archive, members[str(page)], MAX_ARTPRICE_HTML_BYTES, "HTML page")
            def read_image(path):
                member = members.get(path)
                if member is not None:
                    return _read_member(archive, member, MAX_SAVED_IMAGE_BYTES, "artwork image")
                return None

            images = _read_sale_images(page, raw_html.decode("utf-8", errors="replace"), read_image)
            return page.name, raw_html, images
    except (BadZipFile, EOFError, OSError, RuntimeError, ZlibError) as exc:
        raise ValueError("The saved Artprice ZIP could not be read.") from exc
