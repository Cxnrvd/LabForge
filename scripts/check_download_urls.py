#!/usr/bin/env python3
"""Check every pinned download URL in the role installers is still live.

Walks LINUX_INSTALLERS and WINDOWS_INSTALLERS, pulls out fully-literal
https URLs used by curl / wget / Invoke-WebRequest (skipping any with a
shell `${var}` or Jinja `{{ }}` placeholder, which can't be resolved
statically), and sends a HEAD (then a ranged GET fallback) to each.

Exit non-zero if any returns an HTTP error. Run weekly in CI so a dead
release asset (the Rapid SCADA v6.1.0 / velociraptor v0.73.3 class of
bug) is caught before a user hits it.

Usage: python scripts/check_download_urls.py
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
import urllib.request

sys.path.insert(0, "apps/api")

from labforge_core.provisioners.role_installers import (  # noqa: E402
    LINUX_INSTALLERS,
    WINDOWS_INSTALLERS,
)
from labforge_core.services.docker_roles import DOCKER_ROLES, image_platform  # noqa: E402

_URL = re.compile(r"https://[^\s\"'`)]+")
# A template value, or an address on the lab machine itself (a health check, not a download).
_PLACEHOLDER = re.compile(r"\$\{|\{\{|%[A-Za-z]|^https://127\.0\.0\.1[:/]")


def _literal_urls() -> dict[str, set[str]]:
    """Map each literal URL to the role ids that reference it."""
    found: dict[str, set[str]] = {}
    for reg in (LINUX_INSTALLERS, WINDOWS_INSTALLERS):
        for role_id, snip in reg.items():
            for line in snip.script.splitlines():
                s = line.strip()
                if s.startswith("#"):
                    continue
                # apt source lines ("deb [signed-by=...] <repo> stable main")
                # point at a repo root that 403s on a bare HEAD; apt itself
                # fetches dists/… under it. Not a download URL to check.
                if "deb [" in line or "sources.list" in line:
                    continue
                for url in _URL.findall(line):
                    url = url.rstrip(".,;")
                    if _PLACEHOLDER.search(url):
                        continue
                    # Only download endpoints, not key servers / repo index
                    # lines that are expected to 200 only via apt.
                    found.setdefault(url, set()).add(role_id)
    return found


def _check(url: str, waits: tuple[int, ...] = (10, 30, 60)) -> tuple[bool, str]:
    """Ask again after a short wait if the server itself has a problem. A missing file fails at once."""
    ok, detail = _check_once(url)
    for wait in waits:
        if ok or not re.match(r"HTTP (429|5\d\d)", detail):
            break
        time.sleep(wait)
        ok, detail = _check_once(url)
    return ok, detail


def _check_once(url: str) -> tuple[bool, str]:
    for method in ("HEAD", "GET"):
        req = urllib.request.Request(url, method=method, headers={"User-Agent": "labforge-url-check"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return True, str(resp.status)
        except urllib.error.HTTPError as exc:  # type: ignore[attr-defined]
            if method == "HEAD" and exc.code in (403, 405):
                continue  # some CDNs reject HEAD; retry with GET
            return False, f"HTTP {exc.code}"
        except Exception as exc:  # noqa: BLE001
            if method == "HEAD":
                continue
            return False, f"{type(exc).__name__}: {exc}"
    return False, "unreachable"


def _docker_images() -> dict[str, set[str]]:
    """Map each registry image reference to the role ids that use it."""
    found: dict[str, set[str]] = {}
    for role_id, role in DOCKER_ROLES.items():
        if role.image:  # build_dir roles have no image to check upstream.
            found.setdefault(role.image, set()).add(role_id)
    return found


def _check_image(image: str) -> tuple[bool, str]:
    """`docker manifest inspect` returns non-zero for denied / missing tags.

    This catches the Sliver / OpenPLC / stale-velociraptor class of bug that a
    literal-URL check cannot see.
    """
    if not shutil.which("docker"):
        return False, "docker CLI unavailable"
    try:
        result = subprocess.run(
            ["docker", "manifest", "inspect", image],
            capture_output=True, text=True, timeout=60,
        )
    except subprocess.TimeoutExpired:
        return False, "timeout"
    if result.returncode == 0:
        built_for = {m.get("platform", {}).get("architecture") for m in json.loads(result.stdout).get("manifests", [])}
        if built_for and "arm64" not in built_for and not image_platform(image):
            return False, "not built for Apple chips: set platform on its role"
        return True, "ok"
    err = (result.stderr or result.stdout or "").strip().splitlines()
    tail = err[-1] if err else f"rc={result.returncode}"
    return False, tail[:120]


def main() -> int:
    urls = _literal_urls()
    images = _docker_images()
    failures: list[str] = []
    for url in sorted(urls):
        ok, detail = _check(url)
        roles = ", ".join(sorted(urls[url]))
        mark = "ok " if ok else "DEAD"
        print(f"[{mark}] {detail:>12}  {url}  ({roles})")
        if not ok:
            failures.append(f"{url} -> {detail} (used by {roles})")
    print()
    for image in sorted(images):
        ok, detail = _check_image(image)
        roles = ", ".join(sorted(images[image]))
        mark = "ok " if ok else "DEAD"
        print(f"[{mark}] image: {image}  ({roles})  {detail}")
        if not ok:
            failures.append(f"image {image} -> {detail} (used by {roles})")
    if failures:
        print("\nDEAD assets:", file=sys.stderr)
        for f in failures:
            print("  " + f, file=sys.stderr)
        return 1
    print(f"\nAll {len(urls)} literal download URLs and {len(images)} docker images are live.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
