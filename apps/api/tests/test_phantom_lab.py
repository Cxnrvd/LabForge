"""The Phantom lab's alerts, beacon and checks have to agree with each other across four places:
the victim image, the Wazuh manager's rule file, the packs and the steps of its exercise."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from labforge_core.packs.registry import get_registry
from labforge_core.services import hostenv

ROLES = Path(__file__).resolve().parents[1] / "labforge_core" / "docker_roles"
TEMPLATE = (
    Path(__file__).resolve().parents[3] / "packages" / "schema" / "templates" / "linux-kill-chain-phantom.json"
)
VICTIM = ROLES / "phantom-victim"
STEPS = Path(__file__).resolve().parents[3] / "scripts" / "e2e" / "steps" / TEMPLATE.name


def _template() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(TEMPLATE.read_text(encoding="utf-8"))
    return data


def _steps() -> list[dict[str, Any]]:
    steps: list[dict[str, Any]] = json.loads(STEPS.read_text(encoding="utf-8"))["steps"]
    return steps


def test_beacon_calls_the_c2_container() -> None:
    beacon = (VICTIM / "beacon.sh").read_text(encoding="utf-8")
    assert re.search(r"curl .*\"\$url\"", beacon)
    assert "http://${C2_HOST:-benign-c2}" in beacon


def test_masquerade_rule_matches_what_the_victim_sends() -> None:
    rules = (ROLES / "wazuh-manager" / "labforge_rules.xml").read_text(encoding="utf-8")
    script = (VICTIM / "process-names.sh").read_text(encoding="utf-8")
    match = re.search(r'<rule id="100210".*?<match>(.*?)</match>', rules, re.S)
    assert match and f'echo "{match[1]} ' in script
    assert '"id":"100210"' in json.dumps(_steps()).replace('\\"', '"')


def test_every_replant_helper_is_handled() -> None:
    entrypoint = (VICTIM / "entrypoint.sh").read_text(encoding="utf-8")
    assert '"--replant"' in entrypoint
    for helper in VICTIM.glob("stage-*.sh"):
        assert re.search(r"--replant [123]$", helper.read_text(encoding="utf-8").strip())


def test_every_step_has_a_check_on_a_real_machine() -> None:
    data = _template()
    hosts = {node["config"]["hostname"] for node in data["nodes"]}
    for step in _steps():
        assert step["verify"]["on_node"] in hosts, step["title"]


def test_attached_packs_can_earn_proven() -> None:
    packs = {
        ref["id"] for node in _template()["nodes"] for ref in node["config"].get("packs", [])
    }
    assert packs == {"phantom-victim-ready", "wazuh-masquerade-rule"}
    for pack_id in packs:
        spec = get_registry().get(pack_id).spec
        assert all(check.proof_level == "version_confirmed" for check in spec.verify), pack_id


def test_scripts_get_unix_line_endings_on_a_windows_checkout() -> None:
    for path in [*VICTIM.iterdir(), *(ROLES / "wazuh-manager").iterdir()]:
        assert hostenv.looks_like_text(path.name, path.read_bytes()), path.name
