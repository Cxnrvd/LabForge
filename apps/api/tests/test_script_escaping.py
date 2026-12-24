"""Every role installer must render without HTML-escaping.

The Jinja env used by the generator renders role snippets through
``env.from_string``. If autoescape is left on for strings, any value
interpolated into a role script (the box password, the Wazuh manager IP)
comes out HTML-escaped: a password of ``p@ss & <x>`` reaches the box as
``p@ss &amp; &lt;x&gt;``. That silently breaks AD DSRM SecureString
setup, MySQL root passwords and Wazuh enrollment.

The schema allows ``&``, ``<`` and ``>`` in a password (it only forbids
quotes, backtick, dollar, semicolon, backslash and newlines), so these
are the characters that can legitimately reach a script and must survive
rendering untouched.

This test renders every LINUX_INSTALLERS and WINDOWS_INSTALLERS snippet
with such a password and asserts no HTML entities appear, then runs
``bash -n`` over the assembled Linux output and (if ``pwsh`` is present)
the PowerShell parser over the Windows output.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest
from labforge_schema import LabConfig

from labforge_core.provisioners.role_installers import (
    LINUX_INSTALLERS,
    WINDOWS_INSTALLERS,
)
from labforge_core.services.generator import _jinja_env, _render_role_block

# A password with every HTML-significant character the schema permits.
# Schema regex: ^[^"'`$;\\\r\n]+$ — so quotes/backtick/$/;/backslash are
# out, but &, <, > are in and are exactly what autoescape would mangle.
_TRICKY_PASSWORD = "Lab & <pw> 1!"

_HTML_ENTITIES = ("&amp;", "&lt;", "&gt;", "&#39;", "&#34;", "&quot;", "&#x27;")


def _find_bash() -> str | None:
    for path in filter(None, [shutil.which("bash"), "/bin/bash", "/usr/bin/bash"]):
        if Path(path).exists():
            try:
                if subprocess.run([path, "-c", ":"], capture_output=True, timeout=5).returncode == 0:
                    return path
            except OSError:
                continue
    return None


BASH = _find_bash()
PWSH = shutil.which("pwsh")


def _node_with_tricky_password(*, windows: bool):
    topo = LabConfig.model_validate(
        {
            "name": "Escape Lab",
            "description": "",
            "network_cidr": "192.168.55.0/24",
            "provider": "virtualbox",
            "version": "1.0",
            "nodes": [
                {
                    "id": "n1",
                    "type": "server",
                    "label": "Server 1",
                    "position": {"x": 0, "y": 0},
                    "config": {
                        "os": "windows_server_2022" if windows else "ubuntu_2204",
                        "ip": "192.168.55.10",
                        "hostname": "n1",
                        "cves": [],
                        "roles": [],
                        "memory_mb": 2048,
                        "cpus": 2,
                        "credentials": {"username": "labadmin", "password": _TRICKY_PASSWORD},
                        "vlan": None,
                        "gateway": None,
                    },
                    "attack_tags": [],
                }
            ],
            "edges": [],
            "zones": [],
        }
    )
    return topo, topo.nodes[0]


def _render_all(registry: dict, *, windows: bool) -> dict[str, str]:
    env = _jinja_env()
    topo, node = _node_with_tricky_password(windows=windows)
    # A fully-populated endpoints dict so no snippet trips StrictUndefined.
    endpoints = {k: "192.168.55.30" for k in (
        "wazuh_manager_ip", "splunk_indexer_ip", "elastic_ip", "kibana_ip",
        "grafana_ip", "ollama_ip", "mongodb_ip", "openplc_ip",
        "mediamtx_ip", "radius_server_ip",
    )}
    out: dict[str, str] = {}
    for role_id in registry:
        block = _render_role_block(
            env, role_id, node=node, topology=topo, endpoints=endpoints, is_windows_node=windows
        )
        out[role_id] = block["body"]
    return out


@pytest.mark.parametrize("role_id", sorted(LINUX_INSTALLERS))
def test_linux_role_has_no_html_entities(role_id):
    body = _render_all(LINUX_INSTALLERS, windows=False)[role_id]
    hits = [e for e in _HTML_ENTITIES if e in body]
    assert not hits, f"{role_id} Linux script has HTML entities {hits}; password was {_TRICKY_PASSWORD!r}"


@pytest.mark.parametrize("role_id", sorted(WINDOWS_INSTALLERS))
def test_windows_role_has_no_html_entities(role_id):
    body = _render_all(WINDOWS_INSTALLERS, windows=True)[role_id]
    hits = [e for e in _HTML_ENTITIES if e in body]
    assert not hits, f"{role_id} Windows script has HTML entities {hits}; password was {_TRICKY_PASSWORD!r}"


def test_assembled_linux_scripts_parse():
    """bash -n every rendered Linux role body. Catches stray quoting such as
    an apostrophe inside a single-quoted echo (the rtl8188fu-wifi-driver AP
    firmware message), which visual inspection misses."""
    if BASH is None:
        pytest.skip("no usable bash")
    bodies = _render_all(LINUX_INSTALLERS, windows=False)
    for role_id, body in bodies.items():
        rc = subprocess.run([BASH, "-n"], input=body, capture_output=True, text=True, timeout=15)
        assert rc.returncode == 0, f"bash -n failed for {role_id}: {rc.stderr!r}"


def test_assembled_windows_scripts_parse():
    """PowerShell parser over every rendered Windows role body, if pwsh is present."""
    if PWSH is None:
        pytest.skip("pwsh not on PATH — PowerShell parse not verified")
    bodies = _render_all(WINDOWS_INSTALLERS, windows=True)
    for role_id, body in bodies.items():
        checker = (
            "$ErrorActionPreference='Stop';"
            "$src=[Console]::In.ReadToEnd();"
            "$tokens=$null;$errors=$null;"
            "[System.Management.Automation.Language.Parser]::ParseInput($src,[ref]$tokens,[ref]$errors) | Out-Null;"
            "if ($errors.Count -gt 0) { $errors | ForEach-Object { $_.Message } ; exit 1 }"
        )
        rc = subprocess.run([PWSH, "-NoProfile", "-Command", checker], input=body, capture_output=True, text=True, timeout=30)
        assert rc.returncode == 0, f"PowerShell parse failed for {role_id}: {rc.stdout!r} {rc.stderr!r}"
