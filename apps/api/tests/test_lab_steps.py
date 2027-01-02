"""The lab exercises that scripts/e2e/play_steps.js plays must match the templates."""

from __future__ import annotations

import json
import os
import re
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
    exercise = json.loads(path.read_text(encoding="utf-8"))
    for step in exercise["steps"]:
        if step.get("command") and not step.get("on_node"):
            assert step["command"].startswith("docker compose "), step["title"]
        for part in (step, step.get("verify") or {}):
            if part.get("on_node"):
                assert part["on_node"] in hosts, step["title"]
    broken = exercise["break"]
    assert broken.get("stop", broken.get("on_node")) in hosts
    # Stopping the only machine stops the whole lab, and Prove it needs a running one.
    assert len(template["nodes"]) > 1 or "command" in broken


def test_bundled_labs_have_no_walkthrough() -> None:
    for path in TEMPLATES.glob("*.json"):
        assert not json.loads(path.read_text(encoding="utf-8")).get("story"), path.name


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_player_starts() -> None:
    done = subprocess.run(["node", str(PLAYER)], capture_output=True, text=True, timeout=30)
    assert done.returncode == 2 and "usage" in done.stderr


@pytest.mark.skipif(shutil.which("node") is None or os.name == "nt", reason="needs node and a Unix shell")
def test_steps_go_over_plain_ssh_and_use_vagrant_when_that_gets_no_answer(tmp_path) -> None:
    lab, tools = tmp_path / "lab", tmp_path / "bin"
    lab.mkdir()
    tools.mkdir()
    (lab / "Vagrantfile").write_text("")
    at = {"HostName": "here", "Port": "22", "User": "vagrant", "IdentityFile": "key"}
    (lab / ".labforge-ssh.json").write_text(json.dumps({"up": at, "silent": {**at, "HostName": "gone"}}))
    (lab / "build.log").write_text("    built: SSH address: old:22\n    built: SSH address: here:22\r\n    built: SSH username: vagrant\r\n")
    (lab / ".vagrant/machines/built/vmware_desktop").mkdir(parents=True)
    (lab / ".vagrant/machines/built/vmware_desktop/private_key").write_text("")
    # Each stand-in notes that it was asked, then runs the command it was given (the last argument).
    last = 'for a; do :; done; '
    fakes = {
        "ssh": 'case "$*" in *vagrant@gone*) exit 255;; esac; ' + last + f'echo ssh >> {tmp_path}/asked; sh -c "$a"',
        "vagrant": f'if [ "$1" = ssh-config ]; then echo "config $2" >> {tmp_path}/asked; [ "$2" = asked ] || exit 1; '
                   """printf 'Host asked\\n  HostName here\\n  User vagrant\\n  Port 22\\n  IdentityFile "C:/a b/key"\\n'; exit 0; fi; """
                   + last + f'echo "vagrant $2" >> {tmp_path}/asked; sh -c "$a"',
        "sudo": '"$@"',
    }
    for name, text in fakes.items():
        (tools / name).write_text(f"#!/bin/sh\n{text}\n")
        (tools / name).chmod(0o755)
    script = (
        f"const p = require({json.dumps(str(PLAYER))}); const lab = p.makeVmLab({json.dumps(str(lab))});"
        "for (const h of ['up', 'built', 'silent', 'asked', 'asked', 'unknown'])"
        " { const r = lab.inside(h, 'echo \"it is $((1+1))\"; exit 3'); console.log(h, r.status, r.stdout.trim()); }"
    )
    done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30,
                          env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}"})
    said = [line for line in done.stdout.splitlines() if "slower" not in line]
    assert said == [f"{h} 3 it is 2" for h in ("up", "built", "silent", "asked", "asked", "unknown")], done.stderr
    assert (tmp_path / "asked").read_text().splitlines() == [
        "ssh", "ssh", "ssh", "ssh", "config silent", "vagrant silent", "config asked", "ssh", "ssh", "ssh", "config unknown", "vagrant unknown"]


def test_no_check_wants_zero_from_grep_c() -> None:
    """grep -c ends with an error when it counts 0, and a command that ends with an error fails its check."""
    import yaml

    library = Path(__file__).resolve().parents[1] / "labforge_core" / "packs" / "library"
    for path in library.glob("*/pack.yaml"):
        for check in yaml.safe_load(path.read_text(encoding="utf-8")).get("verify") or []:
            last = str(check.get("command") or "").rsplit("|", 1)[-1]
            wants_zero = re.fullmatch(str(check.get("expect_regex") or "x"), "0")
            assert not (wants_zero and "grep -c" in last), f"{path.parent.name}: {check.get('name')}"
