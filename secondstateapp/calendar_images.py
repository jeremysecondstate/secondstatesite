"""Read, validate, and store calendar lot photographs."""

from __future__ import annotations

import base64
import binascii
import hashlib
from io import BytesIO
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
import warnings

from django.conf import settings
from PIL import Image, ImageOps, UnidentifiedImageError
import requests


MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_SAVED_IMAGE_BYTES = 512 * 1024
MAX_SAVED_IMAGE_PIXELS = 4_000_000
MAX_SAVED_IMAGE_EDGE = 1600
MAX_ENCODED_IMAGE_LENGTH = 4 * ((MAX_SAVED_IMAGE_BYTES + 2) // 3)
SAVED_IMAGE_URL_PATTERN = re.compile(r"/media/calendar-lots/[0-9a-f]{64}\.jpg\Z")
BUKOWSKIS_PHOTO = re.compile(
    r"https://d3tj81smxskx4e\.cloudfront\.net/[A-Za-z0-9_-]{43}/"
    r"s:(?P<size>350|768|2000):(?P=size)/rt:fit/sm:1/scp:1/q:75/"
    r"fn:(?P<lot>[0-9]+)-(?P<photo>[0-9]+)_(?P<view>object|fullscreen|fullsize)/"
    r"(?P<asset>[A-Za-z0-9_/-]+)"
)


def bukowskis_photo_matches(url, source, source_lot_id, lot_number, lot_url):
    """Check both item references in the public gallery URL against the listing."""
    match = BUKOWSKIS_PHOTO.fullmatch(url)
    if not match or source != "Bukowskis" or match["lot"] != lot_number:
        return False
    if {"350": "object", "768": "fullscreen", "2000": "fullsize"}[match["size"]] != match["view"]:
        return False
    if not re.fullmatch(r"(?:online-[0-9]{4}-[0-9]{2}-[0-9]{2}/)?" + lot_number, source_lot_id):
        return False
    if not re.fullmatch(
        r"https://www\.bukowskis\.com/en/(?:auctions/[A-Za-z0-9]+/)?lots/"
        + lot_number + r"(?:-[^/?#]+)?/?", lot_url,
    ):
        return False
    # The CDN splits the encoded original file path into 16-character segments.
    original = f"s3://auktion-production/item_images/{lot_number}/{match['photo']}_original.jpg"
    asset = base64.urlsafe_b64encode(original.encode()).decode().rstrip("=")
    return match["asset"] == "/".join(asset[i:i + 16] for i in range(0, len(asset), 16))


def is_saved_calendar_image_url(value) -> bool:
    return isinstance(value, str) and SAVED_IMAGE_URL_PATTERN.fullmatch(value) is not None


class RetiredPhoto(ValueError):
    """The provider denied or removed this specific file."""


def read_auction_photo(url: str) -> bytes:
    """Download one photograph after the calendar has vetted its host and path."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not re.fullmatch(r"[a-zA-Z0-9.-]+(?::443)?", parts.netloc):
        raise ValueError("Unsupported photograph address.")
    headers = {"Accept": "image/*", "User-Agent": "SecondState/1.0 (Calendar lot photo, +https://secondstate.art/)"}
    with requests.Session() as session:
        session.trust_env = False  # Never forward .netrc credentials to a photo host.
        with session.get(url, timeout=(3, 6), allow_redirects=False, stream=True, headers=headers) as response:
            if response.status_code in (403, 404, 410):
                raise RetiredPhoto("The source photograph is unavailable.")
            if response.status_code != 200:
                raise ValueError("The source photograph is unavailable.")
            data = bytearray()
            for block in response.iter_content(64 * 1024):
                if len(data) + len(block) > MAX_PHOTO_BYTES:
                    raise ValueError("The source photograph is too large.")
                data.extend(block)
            return bytes(data)


def clipboard_png(content: bytes) -> bytes:
    """Expose only decoded still-image pixels, never a provider's raw response."""
    try:
        with Image.open(BytesIO(content), formats=("JPEG", "PNG", "WEBP")) as source:
            if (source.width * source.height > 20_000_000 or min(source.size) < 9
                    or getattr(source, "is_animated", False)):
                raise ValueError("Unsupported photograph.")
            source.thumbnail((MAX_SAVED_IMAGE_EDGE, MAX_SAVED_IMAGE_EDGE), Image.Resampling.LANCZOS)
            image = ImageOps.exif_transpose(source).convert("RGBA")
            image.info.clear()
            output = BytesIO()
            image.save(output, format="PNG", compress_level=2)
            return output.getvalue()
    except (Image.DecompressionBombError, SyntaxError) as exc:
        raise ValueError("Invalid photograph.") from exc


def prepare_saved_calendar_image(value) -> bytes:
    """Decode in memory; do not write anything until all sync records are valid."""

    if not isinstance(value, str) or not value:
        raise ValueError("saved_image_base64 must contain a base64 JPEG, PNG, or WebP image")
    if len(value) > MAX_ENCODED_IMAGE_LENGTH:
        raise ValueError("saved_image_base64 exceeds the 512 KiB image limit")
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("saved_image_base64 must be valid base64") from exc
    if len(raw) > MAX_SAVED_IMAGE_BYTES:
        raise ValueError("saved_image_base64 exceeds the 512 KiB image limit")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw)) as probe:
                if probe.format not in {"JPEG", "PNG", "WEBP"}:
                    raise ValueError("saved_image_base64 must be a JPEG, PNG, or WebP image")
                width, height = probe.size
                if min(width, height) <= 8 or width * height > MAX_SAVED_IMAGE_PIXELS:
                    raise ValueError("saved_image_base64 dimensions must exceed 8 pixels and contain at most 4 million pixels")
                if getattr(probe, "is_animated", False):
                    raise ValueError("saved_image_base64 must be a still image")
                probe.verify()
            with Image.open(BytesIO(raw)) as source:
                source.load()
                oriented = ImageOps.exif_transpose(source)
                oriented.thumbnail((MAX_SAVED_IMAGE_EDGE, MAX_SAVED_IMAGE_EDGE), Image.Resampling.LANCZOS)
                rgba = oriented.convert("RGBA")
                clean = Image.new("RGB", rgba.size, "white")
                clean.paste(rgba, mask=rgba.getchannel("A"))
                output = BytesIO()
                # A new image removes EXIF, comments, and other source metadata.
                clean.save(output, format="JPEG", quality=85, optimize=True)
                return output.getvalue()
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValueError("saved_image_base64 contains an invalid image") from exc


def store_normalized_jpeg(content: bytes, directory: Path) -> str:
    """Write normalized bytes atomically and return the content digest."""

    digest = hashlib.sha256(content).hexdigest()
    directory.mkdir(parents=True, exist_ok=True)
    destination = directory / f"{digest}.jpg"
    if not destination.is_file():
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=directory, prefix=".upload-", delete=False) as upload:
                temporary = Path(upload.name)
                upload.write(content)
                upload.flush()
                os.fsync(upload.fileno())
            os.replace(temporary, destination)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return digest


def store_saved_calendar_image(content: bytes) -> str:
    digest = store_normalized_jpeg(content, Path(settings.MEDIA_ROOT) / "calendar-lots")
    return f"/media/calendar-lots/{digest}.jpg"
