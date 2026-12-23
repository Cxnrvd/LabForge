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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from labforge_schema import LabConfig, ScenarioStory, WalkthroughStep


@dataclass
class VerifyResult:
    ok: bool
    detail: str
    output: str = ""


def _append_custody(
    workspace: Path, stage_index: int, step_index: int, step: WalkthroughStep, result: VerifyResult
) -> None:
    """Append a timestamped line to the lab's chain-of-custody audit trail.

    One ISO-timestamped line per verify attempt, pass or fail, so a student can download the
    whole chain at the end of the lab as proof of what they ran, when, and what each step
    confirmed. The file lives in the lab's workspace (evidence/chain.txt) and is append-only
    from this process; nothing inside the lab network sees it. We never raise from here: a
    broken audit trail must not block a legitimate verify.
    """
    try:
        evidence = workspace / "evidence"
        evidence.mkdir(exist_ok=True)
        chain = evidence / "chain.txt"
        line = (
            f"{datetime.now(timezone.utc).isoformat(timespec='seconds')}"
            f" stage={stage_index + 1} step={step_index + 1}"
            f" verdict={'pass' if result.ok else 'fail'}"
            f" title={step.title!r}"
            f" detail={result.detail!r}\n"
        )
        with chain.open("a", encoding="utf-8") as fh:
            fh.write(line)
    except OSError:
        return


def current_step(story: ScenarioStory, stage_index: int, step_index: int) -> WalkthroughStep | None:
    """Return the step at (stage_index, step_index), or None if out of range."""
    for stage in story.stages:
        if stage.index == stage_index:
            if 0 <= step_index < len(stage.steps):
                return stage.steps[step_index]
            return None
    return None


class _ExecTimeout(Exception):
    """Raised when docker compose exec took longer than its timeout.

    Caught at the run_verify call boundary and reported as a soft verdict ("timed out
    waiting for the container") rather than an uncaught 500. Students expect a slow
    container (first boot, big apt layer, Wazuh enrolment) to show a readable message,
    not the API falling over.
    """


def _docker_exec(workspace: Path, node: str, argv: list[str], timeout: int = 20) -> subprocess.CompletedProcess[str]:
    """Run ``docker compose exec -T <node> <argv>`` in the lab's workspace. The workspace
    holds the generated compose file so the node name matches the service name. Raises
    ``_ExecTimeout`` instead of letting ``subprocess.TimeoutExpired`` bubble up; the caller
    reports that as a soft fail rather than a 500."""
    cmd = ["docker", "compose", "exec", "-T", node, *argv]
    try:
        return subprocess.run(cmd, cwd=workspace, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise _ExecTimeout(f"docker compose exec {node} timed out after {timeout}s") from exc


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
    try:
        return _run_verify(workspace, step)
    except _ExecTimeout as exc:
        return VerifyResult(False, "timed out waiting for the container", str(exc))


def _run_verify(workspace: Path, step: WalkthroughStep) -> VerifyResult:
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
