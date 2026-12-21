"""CVE -> pack, by plain rules (no AI).

1. Exact: a pack lists the CVE in ``cves:``.
2. CPE: the CVE's NVD record lists vulnerable ``vendor:product`` version ranges. A product pack
   that declares ``matches: [{vendor, product, version_param}]`` and can install a version
   inside one of those ranges is proposed with that version as its param. The newest such
   version wins, so the lab runs the most recent still-vulnerable release.
3. Otherwise nothing: the node keeps a stub and a coverage warning, as before.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from labforge_core.packs.params import installable_versions
from labforge_core.packs.registry import PackRegistry, get_registry

_TOKEN = re.compile(r"\d+|[A-Za-z]+")


def version_key(version: str) -> tuple[tuple[int, int | str], ...]:
    """Order versions the way release numbers usually go: 2.4.9 < 2.4.10, 1.0-rc1 < 1.0.

    Numbers compare numerically, words alphabetically, and a pre-release word (alpha, beta,
    rc...) sorts before the bare release it belongs to.
    """
    parts: list[tuple[int, int | str]] = []
    for tok in _TOKEN.findall(version):
        if tok.isdigit():
            parts.append((1, int(tok)))
        else:
            parts.append((0, tok.lower()))
    # A trailing marker so "1.0" > "1.0rc1": end-of-version ranks above a word.
    parts.append((0, "~"))
    return tuple(parts)


def _cmp(a: str, b: str) -> int:
    ka, kb = version_key(a), version_key(b)
    return (ka > kb) - (ka < kb)


@dataclass(frozen=True)
class CpeRange:
    vendor: str
    product: str
    exact: str | None = None
    start_incl: str | None = None
    start_excl: str | None = None
    end_incl: str | None = None
    end_excl: str | None = None

    def contains(self, version: str) -> bool:
        if self.exact is not None and self.exact not in ("*", "-"):
            return _cmp(version, self.exact) == 0
        if self.start_incl and _cmp(version, self.start_incl) < 0:
            return False
        if self.start_excl and _cmp(version, self.start_excl) <= 0:
            return False
        if self.end_incl and _cmp(version, self.end_incl) > 0:
            return False
        if self.end_excl and _cmp(version, self.end_excl) >= 0:
            return False
        # A bare "product:*" with no bounds means every version, which is too vague to act on.
        return any((self.start_incl, self.start_excl, self.end_incl, self.end_excl))


def cpe_ranges(cve_json: dict[str, Any]) -> list[CpeRange]:
    """Vulnerable CPE ranges from an NVD 2.0 ``cve`` object."""
    out: list[CpeRange] = []
    for config in cve_json.get("configurations") or []:
        for node in config.get("nodes") or []:
            if node.get("negate"):
                continue
            for match in node.get("cpeMatch") or []:
                if not match.get("vulnerable"):
                    continue
                parts = str(match.get("criteria", "")).split(":")
                if len(parts) < 6 or parts[2] not in ("a", "o", "h"):
                    continue
                out.append(
                    CpeRange(
                        vendor=parts[3],
                        product=parts[4],
                        exact=parts[5],
                        start_incl=match.get("versionStartIncluding"),
                        start_excl=match.get("versionStartExcluding"),
                        end_incl=match.get("versionEndIncluding"),
                        end_excl=match.get("versionEndExcluding"),
                    )
                )
    return out


@dataclass(frozen=True)
class Suggestion:
    pack_id: str
    params: dict[str, Any]
    how: str  # "exact" | "cpe"
    fidelity: str
    title: str
    detail: str


def suggest(cve_id: str, cve_json: dict[str, Any] | None = None,
            registry: PackRegistry | None = None) -> list[Suggestion]:
    registry = registry or get_registry()
    cve = cve_id.upper()
    out: list[Suggestion] = []
    for pack in registry.for_cve(cve):
        out.append(Suggestion(pack.id, {}, "exact", pack.spec.fidelity, pack.spec.title,
                              f"{pack.id} is built for {cve}"))
    if cve_json is None:
        return out
    seen = {s.pack_id for s in out}
    for rng in cpe_ranges(cve_json):
        for pack in registry.for_product(rng.vendor, rng.product):
            # Only product packs match by version range. A CVE pack inherits its base's
            # ``matches`` but is about one specific CVE, so it is only ever an exact match.
            if pack.id in seen or pack.spec.kind != "product":
                continue
            for m in pack.spec.matches:
                if m.product.lower() != rng.product.lower():
                    continue
                versions = [v for v in installable_versions(pack, m.version_param) if rng.contains(v)]
                if not versions:
                    continue
                best = max(versions, key=version_key)
                params = {} if m.version_param in pack.fixed else {m.version_param: best}
                out.append(Suggestion(
                    pack.id, params, "cpe", pack.spec.fidelity, pack.spec.title,
                    f"NVD lists {rng.vendor}:{rng.product} as vulnerable; {pack.id} installs {best}",
                ))
                seen.add(pack.id)
                break
    return out


async def nvd_record(cve_id: str) -> dict[str, Any] | None:
    """The raw NVD ``cve`` object (with configurations), or None when NVD has no such CVE."""
    from labforge_core.services.cve_client import _fetch_nvd

    data = await _fetch_nvd({"cveId": cve_id.upper()})
    for vuln in data.get("vulnerabilities") or []:
        if "cve" in vuln:
            return dict(vuln["cve"])
    return None


def suggest_for_node(
    cves: list[str],
    roles: list[str],
    attached: list[str],
    os: Any,
    provider: Any,
    registry: PackRegistry | None = None,
) -> list[Suggestion]:
    """Packs worth offering on one machine, from what is already on it. Works offline.

    A pinned CVE with a pack built for it comes first. Then a product pack whose product the
    machine already installs through a role ("apache", "apache@2.4.49"). Packs already attached,
    and packs the machine's OS or provider can't run, are left out.
    """
    registry = registry or get_registry()
    skip = set(attached)
    out: list[Suggestion] = []

    def add(s: Suggestion) -> None:
        pack = registry.packs.get(s.pack_id)
        if s.pack_id in skip or pack is None or not pack.supports(os, provider):
            return
        skip.add(s.pack_id)
        out.append(s)

    for cve in cves:
        for s in suggest(cve, None, registry):
            add(Suggestion(s.pack_id, s.params, "cve", s.fidelity, s.title, f"Matches {cve.upper()} on this machine"))
    for role in roles:
        name, _, version = role.partition("@")
        name = name.lower()
        for pack in registry.all():
            if pack.spec.kind != "product":
                continue
            products = {m.product.lower() for m in pack.spec.matches}
            if name == pack.id or name in products:
                tail = f" {version}" if version else ""
                add(Suggestion(pack.id, {}, "role", pack.spec.fidelity, pack.spec.title,
                               f"Role {name}{tail} installs this product"))
    return out
