"""How honestly a role delivers what its name claims (C-a).

Every role gets one of three types:

- ``real``        installs and runs the genuine software the name implies.
- ``stand-in``    runs a deliberate substitute (an nftables box for a
                  pfSense firewall, dnsmasq for a router): a real, reachable
                  service, but not the named product and without its config
                  surface.
- ``label-only``  installs nothing. The script is a comment or a marker, so
                  the node exists in the topology (and its name drives NVD
                  CVE matching) but no software is present.

The classification is evidence-led: a script whose every effective line is
a comment or a bare print is detected as ``label-only`` automatically, so a
role cannot quietly claim more than it does. Two curated sets override the
default where the truth is semantic rather than visible in the script: the
stand-ins (a real substitute) and a few markers the detector would
otherwise have to guess at.
"""

from __future__ import annotations

REAL = "real"
STAND_IN = "stand-in"
LABEL_ONLY = "label-only"

#: Roles that run a substitute for the named product. They install real,
#: reachable software, so the detector would call them ``real``; the truth
#: is that they stand in for something else. pfSense/OPNsense/OpenWrt are an
#: nftables+dnsmasq box; pfsense-emulator is the same container stand-in;
#: orion-standin is a hand-built SolarWinds Orion stand-in (its name says so).
_STAND_IN: frozenset[str] = frozenset({
    "pfsense", "opnsense", "pfsense-emulator", "openwrt", "orion-standin",
    # benign-c2 is a toy Python HTTP server the victim beacons to, not a real
    # C2 framework (its own note calls it a "Teaching C2 stand-in"). fakenet is
    # a minimal DNS-sinkhole + HTTP logger standing in for a real fake-internet
    # appliance (FakeNet-NG / INetSim): a real reachable service, not that tool.
    "benign-c2", "fakenet",
    # A few small Python programs that behave like an ATM switch and its security module.
    "atm-switch",
})

#: A few roles are honest on one platform and a substitute on another, so the
#: curated sets above (which apply to every platform) cannot capture them.
#: ``(role_id, platform) -> fidelity`` wins over everything else.
_PLATFORM_OVERRIDES: dict[tuple[str, str], str] = {
    # The accounts are real; the domain controller's own role creates them after its restart.
    ("weak-ad-accounts", "windows"): REAL,
    ("help-desk-accounts", "windows"): REAL,
    ("office-staff", "windows"): REAL,
    ("harbour-staff", "windows"): REAL,
    ("affiliate-accounts", "windows"): REAL,
    ("project-share", "windows"): REAL,
    ("telecom-accounts", "windows"): REAL,
    # Joins the computer to the domain; on Linux it is only a marker.
    ("domain-joined", "windows"): REAL,
}

#: Roles whose install script does nothing real (a marker/comment). The
#: detector catches these too; listing them makes the intent explicit and
#: keeps the type stable even if a script later gains a stray echo. rapidscada
#: now exits with an error (no pinnable artifact exists), which installs
#: nothing either.
_LABEL_ONLY: frozenset[str] = frozenset({
    "siemens-simatic", "schneider-modicon", "rockwell-allenbradley",
    "hikvision", "dahua", "office", "domain-joined", "DNS", "burpsuite",
    "rtsp-server", "external", "rapidscada",
})

_HARMLESS_PREFIXES = (
    "echo ", "echo\t", "echo'", 'echo"',
    "write-host", "write-output", "write-warning", "write-error",
    "printf ", "print ", "set -e", "set -eu", "set -euo",
    "export debian_frontend",
)
_HARMLESS_EXACT = {":", "true", "exit 0", "exit 1", "echo", "set -e"}


def is_label_only_script(script: str) -> bool:
    """True when every effective line is a comment or a bare print/no-op, so
    the script installs or starts nothing."""
    for raw in script.splitlines():
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        low = s.lower()
        if low in _HARMLESS_EXACT:
            continue
        if low.startswith(_HARMLESS_PREFIXES):
            continue
        return False
    # Reached only when no line does real work (comments, prints, no-ops, or
    # an empty script) — nothing is installed.
    return True


_RANK = {REAL: 2, STAND_IN: 1, LABEL_ONLY: 0}


def fidelity_of(role_id: str, script: str | None, *, platform: str = "linux", is_docker: bool = False) -> str:
    """Classify one role on one platform. ``script`` is that platform's install
    snippet (None for Docker and folder roles). The same role can be real on one
    platform and a marker or stand-in on another — e.g. AD-Domain-Services is a
    real forest promotion on Windows but only a marker comment on Linux — so the
    platform matters and must be passed."""
    override = _PLATFORM_OVERRIDES.get((role_id, platform))
    if override is not None:
        return override
    if role_id in _STAND_IN:
        return STAND_IN
    if role_id in _LABEL_ONLY:
        return LABEL_ONLY
    if script is not None and is_label_only_script(script):
        return LABEL_ONLY
    return REAL


def headline_fidelity(by_platform: dict[str, str]) -> str:
    """The single badge for a role shown across its platforms: the most honest
    level it reaches anywhere (real beats stand-in beats label-only). The
    per-platform detail still shows where it is only a marker or a stand-in."""
    if not by_platform:
        return REAL
    return max(by_platform.values(), key=lambda f: _RANK.get(f, 0))
