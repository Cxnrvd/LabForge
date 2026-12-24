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
#: nftables+dnsmasq box; pfsense-emulator is the same container stand-in.
_STAND_IN: frozenset[str] = frozenset({
    "pfsense", "opnsense", "pfsense-emulator", "openwrt",
})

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


def fidelity_of(role_id: str, script: str | None, *, is_docker: bool = False) -> str:
    """Classify one role. ``script`` is its install snippet (None for a
    docker-only or folder role)."""
    if role_id in _STAND_IN:
        return STAND_IN
    if role_id in _LABEL_ONLY:
        return LABEL_ONLY
    if script is not None and is_label_only_script(script):
        return LABEL_ONLY
    return REAL
