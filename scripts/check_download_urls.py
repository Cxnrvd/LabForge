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

import re
import sys
import urllib.request

sys.path.insert(0, "apps/api")

from labforge_core.provisioners.role_installers import (  # noqa: E402
    LINUX_INSTALLERS,
    WINDOWS_INSTALLERS,
)

_URL = re.compile(r"https://[^\s\"'`)]+")
_PLACEHOLDER = re.compile(r"\$\{|\{\{|%[A-Za-z]")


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


def _check(url: str) -> tuple[bool, str]:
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


def main() -> int:
    urls = _literal_urls()
    failures: list[str] = []
    for url in sorted(urls):
        ok, detail = _check(url)
        roles = ", ".join(sorted(urls[url]))
        mark = "ok " if ok else "DEAD"
        print(f"[{mark}] {detail:>12}  {url}  ({roles})")
        if not ok:
            failures.append(f"{url} -> {detail} (used by {roles})")
    if failures:
        print("\nDEAD download URLs:", file=sys.stderr)
        for f in failures:
            print("  " + f, file=sys.stderr)
        return 1
    print(f"\nAll {len(urls)} literal download URLs are live.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
