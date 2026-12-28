"""The checks run with sh. In dash, echo turns the \\a of LAB\\alice into a bell character."""

from __future__ import annotations

import shutil
import subprocess

import pytest

from labforge_core.packs.render import _BASH_VERIFY_LIB, parse_verify_output

SHELLS = [s for s in ("dash", "bash") if shutil.which(s)]


@pytest.mark.skipif(not SHELLS, reason="no shell to run the checks with")
@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize("user", ["alice", "bob", "nina", "tom", "carol"])
def test_a_domain_login_keeps_its_backslash(shell: str, user: str) -> None:
    script = _BASH_VERIFY_LIB + rf"""
login() {{ lf_cmd "printf '%s\n' '[+] lab.local\{user}:Pass'" 'lab\.local.{user}' 10; }}
wrong() {{ lf_cmd "printf '%s\n' '[-] lab.local\{user}:Pass'" 'no such text' 10; }}
lf_check pack good login
lf_check pack bad wrong
"""
    out = subprocess.run([shell, "-s"], input=script, capture_output=True, text=True, timeout=60, check=False).stdout
    good, bad = out.splitlines()
    assert "\tok\t" in good and rf"lab.local\{user}:Pass" in good
    assert "\tfail\t" in bad and rf"lab.local\{user}:Pass" in bad
    assert len(parse_verify_output(out)) == 2
