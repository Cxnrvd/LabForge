"""Parse every rendered provisioner script, from every bundled template, as the box will.

The older ``test_script_escaping.py`` tests role bodies in isolation, before
the Jinja template wraps them in ``try { ... }`` with extra indentation. On
41adc60 the AD-Domain-Services role shipped a PowerShell here-string with
``'@`` at column 0 inside the role body; the Windows template then indented
that line, which PowerShell rejects as "White space is not allowed before
the string terminator". The role-body test passed; the final file did not.

This module closes that gap: for each bundled template it calls
``generate_artifacts`` and parses every ``.ps1`` with ``pwsh`` and every
``.sh`` with ``bash -n``. In CI (``CI`` is set) a missing interpreter is a
hard failure, not a skip.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from labforge_schema import LabConfig, Provider

from labforge_core.services.generator import generate_artifacts
from tests.shell_helpers import working_posix_sh

_TEMPLATES_DIR = Path(__file__).resolve().parent.parent.parent.parent / "packages" / "schema" / "templates"
_TEMPLATES = sorted(p for p in _TEMPLATES_DIR.glob("*.json"))
assert _TEMPLATES, f"no templates under {_TEMPLATES_DIR}"

PWSH = shutil.which("pwsh")
BASH = working_posix_sh()
IN_CI = os.environ.get("CI") == "true"


def _render_template(path: Path) -> dict[str, str] | None:
    """Return provisioner_scripts for a template, or None if provider is docker."""
    raw = json.loads(path.read_text())
    topo = LabConfig.model_validate(raw)
    if topo.provider is Provider.DOCKER:
        return None
    arts = generate_artifacts(topo)
    return dict(arts.provisioner_scripts)


_PS_PARSE_SCRIPT = (
    "$ErrorActionPreference='Stop';"
    "$src=[Console]::In.ReadToEnd();"
    "$tokens=$null;$errors=$null;"
    "[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors) | Out-Null;"
    "if ($errors.Count -gt 0) { $errors | ForEach-Object { $_.Message } ; exit 1 }"
)


@pytest.mark.parametrize("template_path", _TEMPLATES, ids=lambda p: p.name)
def test_generated_scripts_parse_for_template(template_path: Path):
    scripts = _render_template(template_path)
    if scripts is None:
        pytest.skip(f"{template_path.name}: docker provider, no provisioner scripts")

    ps1_files = {n: b for n, b in scripts.items() if n.endswith(".ps1")}
    sh_files = {n: b for n, b in scripts.items() if n.endswith(".sh")}

    if ps1_files:
        if PWSH is None:
            if IN_CI:
                pytest.fail(
                    f"pwsh not on PATH in CI, cannot parse {len(ps1_files)} .ps1 file(s) from "
                    f"{template_path.name}. Install PowerShell on the runner."
                )
            pytest.skip("pwsh not on PATH; local run")
        for fname, body in ps1_files.items():
            rc = subprocess.run(
                [PWSH, "-NoProfile", "-Command", _PS_PARSE_SCRIPT],
                input=body, capture_output=True, text=True, timeout=30,
            )
            assert rc.returncode == 0, (
                f"{template_path.name}/{fname}: PowerShell parse failed\n"
                f"stdout={rc.stdout!r}\nstderr={rc.stderr!r}"
            )

    if sh_files:
        if BASH is None:
            if IN_CI:
                pytest.fail(
                    f"no usable POSIX bash in CI, cannot parse {len(sh_files)} .sh file(s) from "
                    f"{template_path.name}."
                )
            pytest.skip("no usable POSIX bash; local run")
        for fname, body in sh_files.items():
            rc = subprocess.run(
                [BASH, "-n"], input=body, capture_output=True, text=True, timeout=15
            )
            assert rc.returncode == 0, (
                f"{template_path.name}/{fname}: bash -n failed\nstderr={rc.stderr!r}"
            )
