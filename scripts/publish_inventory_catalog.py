"""Check the private inventory archive. Only --publish sends it to secondstate.art."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys
import time

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "secondstate.settings")
    import django
    django.setup()
    from django.urls import reverse
    from secondstateapp import capital_snapshot, inventory_publication as sync, inventory_proposals

    path = inventory_proposals.catalog_path()
    body = path.read_bytes()
    if len(body) > sync.MAX_BYTES:
        raise ValueError("Inventory archive exceeds upload limit")
    expected = sync._preflight(body)
    digest = sha256(body).hexdigest()
    print("Prepared", digest, expected)
    if not args.publish:
        return
    key_path = path.parent.parent / "capital_sync" / "publisher.key"
    signer = Ed25519PrivateKey.from_private_bytes(key_path.read_bytes())
    if signer.public_key().public_bytes_raw().hex() != os.environ.get("CAPITAL_PUBLIC_KEY", capital_snapshot.PUBLIC_KEY):
        raise ValueError("Unrecognized books publisher")
    timestamp = int(time.time())
    signature = signer.sign(sync.signed_message(timestamp, digest)).hex()
    response = requests.post(
        "https://secondstate.art" + reverse("inventory_proposal_sync"),
        data=body, timeout=(12, 90), allow_redirects=False,
        headers={"Content-Type": "application/zip", "X-Catalog-SHA256": digest,
                 "X-Catalog-Time": str(timestamp), "X-Catalog-Signature": signature},
    )
    if response.status_code != 200:
        raise RuntimeError(f"Publication not verified. HTTP {response.status_code}")
    receipt = response.json()
    if (receipt.get("sha256") != digest or not receipt.get("pdf_bytes")
            or any(receipt.get(k) != expected[k] for k in ("works", "reviewed", "photos"))):
        raise RuntimeError("Private storage or Fall Inventory differs from the local package")
    print("Verified on secondstate.art", receipt)


if __name__ == "__main__":
    main()
