"""CVE id -> what LabForge can set up for it, now backed by Vulnerability Packs.

Kept for the callers that predate packs (the /cves API, README status, coverage warnings).
A CVE is "known" when a pack lists it in ``cves:``; it is fully provisioned when that pack's
fidelity is ``real`` or ``equivalent``. Anything else gets a stub comment as before.
"""

from __future__ import annotations

from dataclasses import dataclass

from labforge_core.packs import get_registry
from labforge_core.packs.registry import Pack


@dataclass(frozen=True)
class CVEProvisioner:
    cve_id: str
    description: str
    script: str
    known: bool
    # True only when the pack leaves something actually exploitable reachable on the lab
    # network (fidelity real or equivalent). False for notes-only packs and for stubs.
    fully_provisioned: bool
    pack_id: str | None = None
    fidelity: str | None = None


# Descriptions for CVEs people often ask for that have no pack yet, so the stub says what it is.
_UNPACKED_DESCRIPTIONS: dict[str, str] = {
    "CVE-2017-0144": "Windows SMBv1 EternalBlue RCE",
    "CVE-2021-34527": "Windows Print Spooler RCE (PrintNightmare)",
    "CVE-2023-4966": "Citrix NetScaler ADC / Gateway buffer overflow (CitrixBleed)",
}

_PROVISIONED = ("real", "equivalent")


def _pack(cve_id: str) -> Pack | None:
    packs = get_registry().for_cve(cve_id)
    return packs[0] if packs else None


def _pack_script(pack: Pack) -> str:
    """The pack's install source, unrendered, for display: Linux script, else Dockerfile."""
    plats = pack.spec.platforms
    candidates: list[str] = []
    if plats.linux:
        candidates.append(plats.linux.script)
    if plats.docker and plats.docker.build:
        candidates += [f"{plats.docker.build}/Dockerfile.j2", f"{plats.docker.build}/Dockerfile"]
    if plats.windows:
        candidates.append(plats.windows.script)
    for rel in candidates:
        try:
            return pack.file(rel).read_text(encoding="utf-8")
        except Exception:
            continue
    if plats.docker and plats.docker.image:
        return f"# Runs the image {plats.docker.image}\n"
    return f"# {pack.id}: see packs/library/{pack.id}/pack.yaml\n"


def resolve_cve_payload(cve_id: str) -> CVEProvisioner:
    normalized = cve_id.upper()
    pack = _pack(normalized)
    if pack is not None:
        return CVEProvisioner(
            cve_id=normalized,
            description=pack.spec.title,
            script=_pack_script(pack),
            known=True,
            fully_provisioned=pack.spec.fidelity in _PROVISIONED,
            pack_id=pack.id,
            fidelity=pack.spec.fidelity,
        )
    description = _UNPACKED_DESCRIPTIONS.get(normalized, f"Provisioner stub for {normalized}")
    stub = (
        f"# {normalized}: no curated provisioner is bundled.\n"
        f"# Edit this block to install the vulnerable software stack for {normalized},\n"
        f"# or write a Vulnerability Pack for it (apps/api/labforge_core/packs/library/README.md).\n"
        f"# Description: {description}\n"
        f"# See https://nvd.nist.gov/vuln/detail/{normalized} for affected versions.\n"
    )
    return CVEProvisioner(
        cve_id=normalized,
        description=description,
        script=stub,
        known=False,
        fully_provisioned=False,
    )


def list_known_cves() -> list[str]:
    return get_registry().known_cves()


def known_cve_descriptions() -> dict[str, str]:
    out = dict(_UNPACKED_DESCRIPTIONS)
    for cve in list_known_cves():
        pack = _pack(cve)
        if pack is not None:
            out[cve] = pack.spec.title
    return out


def is_fully_provisioned(cve_id: str) -> bool:
    pack = _pack(cve_id)
    return pack is not None and pack.spec.fidelity in _PROVISIONED


def notes_only_cves() -> frozenset[str]:
    return frozenset(c for c in list_known_cves() if not is_fully_provisioned(c))


_NOTES_ONLY: frozenset[str] = notes_only_cves()
