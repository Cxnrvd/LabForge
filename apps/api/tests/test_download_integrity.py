"""Guard against the silent-404 download class (A5).

`curl -sLo foo URL` with no `-f`/`--fail` exits 0 on an HTTP 404 and
writes the 9-byte "Not Found" body to `foo`, so the role reports success
while installing a text file as a program (the velociraptor bug). This
test walks every role installer, finds curl invocations in command
position, and requires each to pass `-f`/`--fail`.

It does not fetch anything — it is a static check over the snippet text.
"""

from __future__ import annotations

import re

import pytest

from labforge_core.provisioners.role_installers import (
    LINUX_INSTALLERS,
    WINDOWS_INSTALLERS,
)

# A curl invocation in command position: at the start of a (stripped) line,
# or right after a shell connector. Captures the flags/args up to the next
# pipe, semicolon, connector, or redirection so we only inspect this call.
_CURL_CMD = re.compile(r"(?:^|[|&;]|\$\(|\(|&&|\|\|)\s*curl\s+([^|;&\n]*)")


def _curl_calls(script: str) -> list[str]:
    calls = []
    for line in script.splitlines():
        stripped = line.lstrip()
        if stripped.startswith("#"):
            continue
        for m in _CURL_CMD.finditer(line):
            calls.append(m.group(1))
    return calls


def _has_fail_flag(args: str) -> bool:
    if "--fail" in args:
        return True
    # A short-flag cluster like -fsSL, -sf, -fsSLO. Only the clusters, not
    # a long flag that merely contains 'f'.
    for tok in args.split():
        if tok.startswith("-") and not tok.startswith("--") and "f" in tok:
            return True
    return False


def _all_roles():
    for reg, platform in ((LINUX_INSTALLERS, "linux"), (WINDOWS_INSTALLERS, "windows")):
        for role_id, snip in reg.items():
            yield f"{platform}:{role_id}", snip.script


@pytest.mark.parametrize("role_id,script", list(_all_roles()))
def test_curl_invocations_fail_on_http_error(role_id, script):
    offenders = [c.strip() for c in _curl_calls(script) if not _has_fail_flag(c)]
    assert not offenders, (
        f"{role_id} has curl without -f/--fail (a 404 would be saved as the "
        f"downloaded file and the build would still report success): {offenders}"
    )


def test_detector_catches_a_bare_curl():
    """Sanity: the detector flags the exact pre-A5 velociraptor line."""
    bad = 'curl -sLo velociraptor "https://example/releases/download/v0.73.3/x"'
    assert _curl_calls(bad)
    assert not _has_fail_flag(_curl_calls(bad)[0])
