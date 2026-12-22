#!/usr/bin/env python3
"""Generate built-in Vulnerability Packs from a Vulhub checkout, with every image pinned by digest.

    git clone --depth 1 https://github.com/vulhub/vulhub.git /some/empty/folder/vulhub
    cd apps/api && uv run python ../../scripts/build_vulhub_library.py /some/empty/folder/vulhub

Only single-image environments that name a CVE are used. Each image is looked up on Docker Hub and
written as ``name@sha256:<digest>`` so a later build gets exactly the image checked here. An
environment whose image cannot be pinned is listed and left out. Nothing is run or pulled; the
only requests are read-only manifest lookups. Existing packs are not overwritten.

Vulhub is MIT licensed (c) phith0n, https://vulhub.org. Each generated pack says where it came from.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from labforge_core.services import vulhub_import
from vulhub_titles import nice_title

LIBRARY = Path(__file__).resolve().parent.parent / "apps" / "api" / "labforge_core" / "packs" / "library"
ACCEPT = ",".join([
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
    "application/vnd.oci.image.manifest.v1+json",
    "application/vnd.docker.distribution.manifest.v2+json",
])
_TOKENS: dict[str, str] = {}


def split_image(image: str) -> tuple[str, str] | None:
    """``(repository, tag)`` for a Docker Hub image, or None for any other registry."""
    if "@" in image:
        return None
    name, _, tag = image.partition(":")
    tag = tag or "latest"
    first = name.split("/")[0]
    if "." in first or ":" in first or first == "localhost":
        return None
    return (name if "/" in name else f"library/{name}"), tag


def digest_of(repo: str, tag: str) -> str | None:
    try:
        if repo not in _TOKENS:
            url = f"https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull"
            with urllib.request.urlopen(url, timeout=20) as r:
                _TOKENS[repo] = json.load(r)["token"]
        req = urllib.request.Request(
            f"https://registry-1.docker.io/v2/{repo}/manifests/{tag}", method="HEAD",
            headers={"Authorization": f"Bearer {_TOKENS[repo]}", "Accept": ACCEPT},
        )
        with urllib.request.urlopen(req, timeout=20) as r:
            d = r.headers.get("Docker-Content-Digest")
        return d if d and d.startswith("sha256:") else None
    except (urllib.error.URLError, OSError, KeyError, ValueError):
        return None


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    root = Path(sys.argv[1]).expanduser()
    entries = [e for e in vulhub_import.scan(root)["entries"] if e["status"] == "ready" and e["cves"]]
    plan = []
    for e in entries:
        spec = vulhub_import.build_spec(root, e["path"])
        image = spec.platforms.docker.image if spec.platforms.docker else None
        plan.append((e, spec, image, split_image(image) if image else None))

    def pin(item):  # noqa: ANN001, ANN202
        _, _, _, parts = item
        return digest_of(*parts) if parts else None

    with ThreadPoolExecutor(max_workers=8) as pool:
        digests = list(pool.map(pin, plan))

    written, skipped = [], []
    for (e, spec, image, parts), digest in zip(plan, digests, strict=True):
        folder = LIBRARY / spec.id
        if folder.exists():
            skipped.append((e["path"], "a pack with that id exists"))
            continue
        if parts is None or digest is None:
            skipped.append((e["path"], "image is not on Docker Hub or could not be pinned"))
            continue
        data = spec.model_dump(mode="json", exclude_defaults=True)
        data["platforms"]["docker"]["image"] = f"{image.split(':')[0]}@{digest}"
        # The README's first line is often a machine-translated product blurb. Say what the pack is instead.
        data["description"] = (
            f"The Vulhub environment for {', '.join(spec.cves)} ({e['product']}): a container running the vulnerable "
            f"release ({image}) with its published port{'s' if len(e['ports']) != 1 else ''} {', '.join(map(str, e['ports']))}."
        )
        data["notes"] = (
            f"From Vulhub ({e['path']}), MIT licensed, (c) phith0n. Image {image} pinned to {digest}. "
            "The check only proves the service is listening; read the Vulhub page for the request that shows the flaw."
        )
        data["tags"] = ["vulhub"]
        parts_path = e["path"].split("/")
        data["title"] = nice_title(parts_path[0], parts_path[-1], list(spec.cves), image)
        folder.mkdir()
        (folder / "pack.yaml").write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        written.append(spec.id)
    print(f"wrote {len(written)} packs, skipped {len(skipped)}")
    for path, why in skipped:
        print(f"  skipped {path}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
