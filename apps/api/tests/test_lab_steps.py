"""The lab exercises that scripts/e2e/play_steps.js plays must match the templates."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
TEMPLATES = REPO / "packages" / "schema" / "templates"
STEPS = sorted((REPO / "scripts" / "e2e" / "steps").glob("*.json"))
PLAYER = REPO / "scripts" / "e2e" / "play_steps.js"


@pytest.mark.parametrize("path", STEPS, ids=lambda p: p.stem)
def test_every_step_names_a_machine_of_its_lab(path: Path) -> None:
    template = json.loads((TEMPLATES / path.name).read_text(encoding="utf-8"))
    hosts = {node["config"]["hostname"] for node in template["nodes"]}
    # Splunk labs get one extra container per victim, which sends its logs.
    hosts |= {f"{host}-shipper" for host in hosts}
    extra = json.loads(path.read_text(encoding="utf-8"))
    story = (template.get("story") or {}).get("stages") or []
    steps = [step for stage in story for step in stage.get("steps", [])] + extra["steps"]
    for step in steps:
        if step.get("command") and not step.get("on_node"):
            assert step["command"].startswith("docker compose "), step["title"]
        for part in (step, step.get("verify") or {}):
            if part.get("on_node"):
                assert part["on_node"] in hosts, step["title"]
    broken = extra["break"]
    assert broken.get("stop", broken.get("on_node")) in hosts
    # Stopping the only machine stops the whole lab, and Prove it needs a running one.
    assert len(template["nodes"]) > 1 or "command" in broken


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_player_starts() -> None:
    done = subprocess.run(["node", str(PLAYER)], capture_output=True, text=True, timeout=30)
    assert done.returncode == 2 and "usage" in done.stderr
