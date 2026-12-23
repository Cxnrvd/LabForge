"""Walkthrough services: load a story's steps, run verify checks on them, track progress.

A walkthrough is a ScenarioStory where stages carry WalkthroughSteps. Each step may have a
`verify` block the lab API can run to confirm the step landed. Supported checks:

- ``kind: exec``: ``docker exec <node> sh -c <command>``; passes when exit == 0 and, if
  ``match`` is set, the output matches that regex.
- ``kind: file``: passes when ``<path>`` exists inside ``<node>`` (``test -f`` inside the
  container).

HTTP and Wazuh-indexer checks are reserved for later shapes; an unknown ``kind`` returns a
"no verify handler" result rather than raising, so the UI can still mark the step done by
hand.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from labforge_schema import LabConfig, ScenarioStory, WalkthroughStep


@dataclass
class VerifyResult:
    ok: bool
    detail: str
    output: str = ""


def current_step(story: ScenarioStory, stage_index: int, step_index: int) -> WalkthroughStep | None:
    """Return the step at (stage_index, step_index), or None if out of range."""
    for stage in story.stages:
        if stage.index == stage_index:
            if 0 <= step_index < len(stage.steps):
                return stage.steps[step_index]
            return None
    return None


def _docker_exec(workspace: Path, node: str, argv: list[str], timeout: int = 20) -> subprocess.CompletedProcess[str]:
    """Run ``docker compose exec -T <node> <argv>`` in the lab's workspace. The workspace
    holds the generated compose file so the node name matches the service name."""
    cmd = ["docker", "compose", "exec", "-T", node, *argv]
    return subprocess.run(cmd, cwd=workspace, capture_output=True, text=True, timeout=timeout, check=False)


def _service_down(proc: subprocess.CompletedProcess[str]) -> bool:
    """`docker compose exec` returns a non-zero exit when the service is not up, with the
    message on stderr. Surface that as its own error instead of folding it into the
    verify-failed path, which otherwise reads 'file is not present' when the file could
    not be looked at at all."""
    err = (proc.stderr or "").lower()
    return "is not running" in err or "no such service" in err


def run_verify(workspace: Path, step: WalkthroughStep) -> VerifyResult:
    """Run the step's verify check, if any. A step with no verify block is treated as
    informational: the caller marks it done directly."""
    verify = step.verify or {}
    kind = verify.get("kind") if isinstance(verify, dict) else None
    if not kind:
        return VerifyResult(False, "no verify handler on this step")
    # The step's on_node is where the operator runs the command; the verify's on_node is
    # where the lab checks the result. For steps where the command is a shell on an
    # attacker box that lands a file on a victim, these differ, so the verify's value
    # wins. When only one is set, that one is used.
    node = verify.get("on_node") or step.on_node
    if not node:
        return VerifyResult(False, "verify needs on_node")

    if kind == "exec":
        command = verify.get("command") or step.command
        if not command:
            return VerifyResult(False, "exec verify needs a command")
        proc = _docker_exec(workspace, node, ["sh", "-c", command])
        if _service_down(proc):
            return VerifyResult(False, f"{node} is not running", (proc.stderr or "")[-256:])
        out = (proc.stdout or "") + (proc.stderr or "")
        if proc.returncode != 0:
            return VerifyResult(False, f"command exit {proc.returncode}", out[-512:])
        match = verify.get("match")
        if match and not re.search(match, out):
            return VerifyResult(False, "output did not match", out[-512:])
        return VerifyResult(True, "command passed", out[-512:])

    if kind == "file":
        path = verify.get("path")
        if not path:
            return VerifyResult(False, "file verify needs a path")
        proc = _docker_exec(workspace, node, ["test", "-f", path])
        if _service_down(proc):
            return VerifyResult(False, f"{node} is not running", (proc.stderr or "")[-256:])
        if proc.returncode == 0:
            return VerifyResult(True, f"{path} exists")
        return VerifyResult(False, f"{path} is not present", (proc.stderr or "")[-256:])

    return VerifyResult(False, f"unknown verify kind {kind!r}")


def story_summary(config: LabConfig) -> dict[str, Any]:
    """Serialise a LabConfig's story for the walkthrough endpoint."""
    if config.story is None:
        return {}
    return config.story.model_dump()
