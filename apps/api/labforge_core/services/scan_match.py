"""Match what an nmap scan found to Vulnerability Packs, so an imported host can be rebuilt.

nmap reports, per open port, a product and version and often a CPE
(``cpe:/a:apache:http_server:2.4.49``). Packs say which CPE products they can install and which
versions (``matches`` and the version param's ``values``). This joins the two:

* ``reproducible``: a pack installs exactly the scanned version. A pack built for one CVE at that
  exact version wins, because it also sets the conditions that make the version exploitable.
* ``approximate``: a pack installs the same product, but not that version. The nearest installable
  version is used and the difference is stated.
* ``stub``: the product and version are known, but no pack installs it. Nothing real is built.
* ``unknown``: nmap could not tell what the service is.

Nothing here runs a scan or reaches the network.
"""

from __future__ import annotations

import re
from typing import Any

from labforge_core.packs import get_registry
from labforge_core.packs.params import installable_versions
from labforge_core.packs.resolve import version_key

# nmap product text -> (vendor, product) in CPE terms, for results that come without a CPE.
_ALIASES: dict[str, tuple[str, str]] = {
    "apache httpd": ("apache", "http_server"),
    "apache http server": ("apache", "http_server"),
    "wordpress": ("wordpress", "wordpress"),
    "keycloak": ("redhat", "keycloak"),
    "apache tomcat": ("apache", "tomcat"),
    "apache struts": ("apache", "struts"),
    "openssl": ("openssl", "openssl"),
    "gnu bash": ("gnu", "bash"),
}
_CPE = re.compile(r"^cpe:/[aho]:([^:]+):([^:]+)(?::([^:]+))?")
_RANK = {"reproducible": 0, "approximate": 1, "stub": 2, "unknown": 3}


def _identify(service: dict[str, Any]) -> tuple[str, str, str] | None:
    """``(vendor, product, version)`` in lower case, or None when the service tells us nothing."""
    version = str(service.get("version") or "").strip()
    for cpe in service.get("cpes", []):
        m = _CPE.match(str(cpe).lower())
        if m and m.group(3):
            return m.group(1), m.group(2), m.group(3)
    product = str(service.get("product") or "").strip().lower()
    alias = _ALIASES.get(product)
    if alias and version:
        return alias[0], alias[1], re.split(r"[\s(]", version)[0]
    return None


def _closest(versions: list[str], wanted: str) -> str:
    key = version_key(wanted)
    return min(versions, key=lambda v: (abs(_flat(version_key(v)) - _flat(key)), version_key(v)))


def _flat(key: tuple[tuple[int, int | str], ...]) -> float:
    """A rough number for a version so 'closest' means something. Only used to rank candidates."""
    total, scale = 0.0, 1.0
    for _, part in key[:4]:
        total += (part if isinstance(part, int) else 0) * scale
        scale /= 1000
    return total


def match_service(service: dict[str, Any]) -> dict[str, Any]:
    port = int(service.get("port", 0))
    shown = " ".join(x for x in (str(service.get("product") or ""), str(service.get("version") or "")) if x) or str(service.get("name") or "")
    base: dict[str, Any] = {"port": port, "service": shown, "status": "unknown", "pack_id": None, "params": {}, "cve_pack_id": None, "note": ""}
    ident = _identify(service)
    if ident is None:
        base["note"] = "nmap could not tell which product this is"
        return base
    vendor, product, version = ident
    registry = get_registry()
    candidates = [p for p in registry.for_product(vendor, product) if p.spec.kind == "product"]
    for pack in candidates:
        for m in pack.spec.matches:
            if m.product.lower() != product:
                continue
            versions = installable_versions(pack, m.version_param)
            if not versions:
                continue
            if version in versions:
                # A CVE pack built on this pack at exactly this version brings the vulnerable setup too.
                cve_pack = next(
                    (c for c in registry.all() if c.spec.kind == "cve" and pack.id in c.chain and str(c.fixed.get(m.version_param)) == version),
                    None,
                )
                chosen = cve_pack or pack
                return {**base, "status": "reproducible", "pack_id": chosen.id,
                        "params": {} if cve_pack else {m.version_param: version},
                        "cve_pack_id": cve_pack.id if cve_pack else None,
                        "note": f"{chosen.id} installs {product} {version}"
                                + (f" and sets up {', '.join(cve_pack.spec.cves)}" if cve_pack else "")}
            nearest = _closest(versions, version)
            return {**base, "status": "approximate", "pack_id": pack.id, "params": {m.version_param: nearest},
                    "note": f"Scanned {version}. {pack.id} can install {', '.join(versions)}, so it uses {nearest}"}
    base["status"] = "stub"
    base["note"] = f"No pack installs {vendor} {product} {version} yet. The machine is created without it"
    return base


def match_host(services: list[dict[str, Any]]) -> dict[str, Any]:
    """Per-service matches plus the packs worth attaching to the host and its overall status."""
    rows = [match_service(s) for s in services]
    attach: list[dict[str, Any]] = []
    for r in rows:
        if r["pack_id"] and r["status"] in ("reproducible", "approximate") and all(a["id"] != r["pack_id"] for a in attach):
            attach.append({"id": r["pack_id"], "params": r["params"]})
    known = [r for r in rows if r["status"] != "unknown"]
    best = min((r["status"] for r in known), key=lambda s: _RANK[s], default="unknown")
    # A host is only as reproducible as its weakest identified service.
    worst = max((r["status"] for r in known), key=lambda s: _RANK[s], default="unknown")
    return {"services": rows, "packs": attach, "status": worst if known else "unknown", "best": best}
