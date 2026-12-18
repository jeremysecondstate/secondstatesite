"""Match changed Invaluable primary photos without changing imported lot evidence."""

import json
import re

import requests

from .calendar_linked_sales import invaluable_catalog_ref


_CDN = "https://image.invaluable.com/housePhotos/"
_PHOTO = re.compile(r"([A-Za-z0-9_-]+/[0-9]+/[0-9]+/H[0-9]+)-([A-Za-z0-9_-]+\.(?i:jpg))")
_LOT = re.compile(r"https://www\.invaluable\.com/auction-lot/[^/?#]+-([0-9]+[a-zA-Z]?)-c-([a-fA-F0-9]{10})/?")

# https://www.invaluable.com/catalog/Y8ZYNEMTZL, December 18 Gallery Auction.
# Some CDN locations still serve the superseded files. Use the current photo on
# cards too, only for the exact object, number, lotRef and former filename.
_CLARS_PREFIX = _CDN + "clars/70/824070/H0054-"
_CLARS_PHOTOS = {
    ("208081538", "7213", "d783dcc2e7", "LxGOCOGILSoQgB.jpg"): "L7byhya2w9F84x.jpg",
    ("208082010", "7217", "72ab41567b", "L7vYpfrNSXUQ0d.jpg"): "Lj9rmIHbuniwjK.jpg",
    ("208081674", "7220", "523881a1f4", "LrstgLF8ZyeLn1.jpg"): "LyNJ2uoWBghsHk.jpg",
    ("208081570", "7229", "60db62e2ae", "LAtX14YoAjkEQy.jpg"): "LUqzhxrB2f4E95.jpg",
    ("208081853", "7230", "1256ca566f", "LTVJJe5TSCNqJM.jpg"): "Lr2j8AkgOOg9ZU.jpg",
    ("208081693", "7232", "eabaeb3d39", "LFYrW3s2Qur2Vr.jpg"): "LEcXdX3nA68ujg.jpg",
    ("208081682", "7232A", "ffee28c24b", "LKwnjSqrWBtdxA.jpg"): "LzmpAyPgWJFTaq.jpg",
    ("208081698", "7237", "fd8dda4d43", "L8Ri4IS7KMRy27.jpg"): "LXDas2daBQQfup.jpg",
    ("208081437", "7238", "62f61e500e", "LsaJ8rePi5izCK.jpg"): "LfwhzUDhEhdaQt.jpg",
    ("208081425", "7239", "2b2a0a45ab", "LGOIxuHFQFXjZ8.jpg"): "LRmjSHGsE3Odjc.jpg",
    ("208081433", "7240", "b004c28a1c", "LvBfynWAW9aB3w.jpg"): "LGRF0mxnxpXcGr.jpg",
    ("208081510", "7241", "379ca4d0bb", "L8eBmeLokrAqrL.jpg"): "LAgI9qCtEbVbuO.jpg",
    ("208081654", "7242", "5de5e91712", "LL5AuvzoqVYr1o.jpg"): "L6piJMZ8RQEtlt.jpg",
    ("208081663", "7243", "bdce0f1bb4", "LMGxZZvmrJqjA6.jpg"): "LNb01FSEwmqBam.jpg",
    ("208081441", "7244", "8bc449fcb5", "Lvvxat664AWCDl.jpg"): "Lk8vcfl0dILeYy.jpg",
    ("208082020", "7252", "a4dbed2621", "LTNqf1EFGynt7n.jpg"): "LyP0qlh5X0sMc7.jpg",
    ("208081922", "7253", "189636ef76", "Ln7RJTs6YXhupz.jpg"): "L3o2oyRxoUQPBK.jpg",
    ("208081913", "7255", "6d4931f9ff", "LhRUAZGvfGpxix.jpg"): "LrHYZFy4TZYMbT.jpg",
    ("208082022", "7256", "d54c4747b5", "LZKFHT8fBdytUJ.jpg"): "LVwQf8PgYgIbIc.jpg",
    ("208082028", "7260", "86c14ebcb2", "L75SzSoaZm3ArG.jpg"): "LcIQEajKkelikv.jpg",
    ("208082030", "7261", "606d590366", "Lohejbez8zpQES.jpg"): "LvjpY6kJh5V0og.jpg",
    ("208082033", "7262", "71116f02cc", "L3ZRvYETOHLRRW.jpg"): "LMtI2qJToAyoXu.jpg",
    ("208081696", "7263", "56400dd89c", "Ljqrj6gsHK53P7.jpg"): "LZdUqXd7DDrOBa.jpg",
    ("208081736", "7275", "90f3c2a6a9", "LSXCRIjqKbyaTr.jpg"): "L3yGEImQxYcYr2.jpg",
}


def catalog_photo(lot, url):
    """No network calls on card render. A new source observation takes precedence."""
    if not url.startswith(_CLARS_PREFIX) or lot.source != "Invaluable" or lot.auction_house != "Clars Auctions":
        return url
    if lot.sale_url and invaluable_catalog_ref(lot.sale_url) != "y8zynemtzl":
        return url
    match = _LOT.fullmatch(lot.lot_url)
    if not match or match[1].upper() != lot.lot_number.upper():
        return url
    key = (lot.source_lot_id, lot.lot_number, match[2].lower(), url.removeprefix(_CLARS_PREFIX))
    return _CLARS_PREFIX + _CLARS_PHOTOS[key] if key in _CLARS_PHOTOS else url


def _catalog_hit(object_id):
    """Read one public catalog entry. Neither the old URL nor any pixels are sent."""
    params = {
        "filters": f"channelIDs:1 AND objectID:{object_id}",
        "attributesToRetrieve": ["objectID", "lotNumber", "lotRef", "catalogRef", "houseName", "photoPath"],
        "attributesToHighlight": [], "hitsPerPage": 1, "analytics": False,
    }
    payload = {"requests": [{"indexName": "upcoming_lots_prod", "params": params}], "isCatalogPageRequest": True}
    with requests.Session() as session:
        session.trust_env = False
        with session.post(
            "https://www.invaluable.com/catResults", json=payload, timeout=(2, 3),
            headers={"User-Agent": "SecondState/1.0 (Calendar lot photo, +https://secondstate.art/)"},
            allow_redirects=False, stream=True,
        ) as response:
            if response.status_code != 200:
                return None
            data = bytearray()
            for block in response.iter_content(16384):
                if len(data) + len(block) > 64 * 1024:
                    return None
                data.extend(block)
    try:
        result, = json.loads(data)["results"]
        hit, = result["hits"]
        if result["nbHits"] == 1 and isinstance(hit, dict):
            return hit
    except (ValueError, KeyError, TypeError, RecursionError):
        pass
    return None


def replacement_photo(lot, url):
    """Resolve a retired photo only within the same Invaluable lot and sale folder."""
    if lot.source != "Invaluable" or not url.startswith(_CDN) or not re.fullmatch(r"[0-9]{1,16}", lot.source_lot_id):
        return ""
    photo = _PHOTO.fullmatch(url.removeprefix(_CDN))
    listing = _LOT.fullmatch(lot.lot_url)
    if not photo or not listing or listing[1].upper() != lot.lot_number.upper():
        return ""
    catalog = invaluable_catalog_ref(lot.sale_url)
    if lot.sale_url and not catalog:
        return ""
    hit = _catalog_hit(lot.source_lot_id)
    if (not hit or hit.get("objectID") != lot.source_lot_id or hit.get("lotNumber") != lot.lot_number
            or hit.get("houseName") != lot.auction_house or str(hit.get("lotRef")).lower() != listing[2].lower()
            or (catalog and str(hit.get("catalogRef")).lower() != catalog)):
        return ""
    # Never follow a URL from the response. Only a filename in the original
    # house's exact catalog directory with the same house code is eligible.
    path = str(hit.get("photoPath", ""))
    candidate = _PHOTO.fullmatch(path)
    if not candidate or candidate[1] != photo[1] or _CDN + path == url:
        return ""
    return _CDN + path
