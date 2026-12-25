#!/usr/bin/env python3
"""Drive one Docker lab template through two full build + Prove it + Delete cycles.

Called by .github/workflows/docker-labs.yml. Starts the LabForge API locally
(already running when this script fires: the workflow starts uvicorn before
calling it), posts the named template, waits for the build to settle, requires
phase == "succeeded" and lab status == "running", calls /proof and records the
verdict + any failed checks, deletes the lab, and asserts there are no
Docker containers / networks / volumes left with an lf<id>- prefix. Does it
twice. Exits non-zero on any failure.

No retries. A lab that needs a retry is a finding.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib import error, request


API_ROOT = "http://127.0.0.1:8000/api/v1"
BUILD_POLL_SECONDS = 5
BUILD_WALL_SECONDS = 25 * 60  # Per attempt. Generous; k8s-attack-range can be slow.


def _call(method: str, path: str, body: dict | None = None, timeout: int = 60) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = request.Request(
        API_ROOT + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data else {},
    )
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
    except error.HTTPError as exc:
        raw = exc.read()
        return {"_status": exc.code, "_body": raw.decode("utf-8", "replace")}
    if not raw:
        return {}
    return json.loads(raw.decode("utf-8"))


def _template(slug: str) -> dict:
    tpl_path = (
        Path(__file__).resolve().parents[2]
        / "packages"
        / "schema"
        / "templates"
        / f"{slug}.json"
    )
    return json.loads(tpl_path.read_text(encoding="utf-8"))


def _wait_for_terminal(lab_id: int) -> dict:
    deadline = time.monotonic() + BUILD_WALL_SECONDS
    while time.monotonic() < deadline:
        snap = _call("GET", f"/labs/{lab_id}/build/status")
        phase = snap.get("phase")
        if phase in ("succeeded", "failed", "partial"):
            return snap
        time.sleep(BUILD_POLL_SECONDS)
    raise TimeoutError(f"build/status never reached terminal within {BUILD_WALL_SECONDS}s: {snap}")


def _lf_prefix(lab_id: int) -> re.Pattern[str]:
    return re.compile(rf"lf{lab_id}[a-z0-9-]*")


def _docker_leftovers(lab_id: int) -> list[str]:
    """Return any Docker resources whose name matches lf<id>- after a delete."""
    if shutil.which("docker") is None:
        return []
    leftover = []
    pat = _lf_prefix(lab_id)
    for subcmd, flag in (
        (["container", "ls", "-a"], "--format={{.Names}}"),
        (["network", "ls"], "--format={{.Name}}"),
        (["volume", "ls"], "--format={{.Name}}"),
    ):
        proc = subprocess.run(
            ["docker", *subcmd, flag],
            capture_output=True,
            text=True,
            check=False,
        )
        for name in proc.stdout.splitlines():
            name = name.strip()
            if name and pat.match(name):
                leftover.append(f"{subcmd[0]}/{name}")
    return leftover


def _run_once(slug: str, attempt: int) -> dict:
    """One build + proof + delete cycle. Returns a dict describing the run."""
    report: dict = {"attempt": attempt, "slug": slug}
    print(f"=== attempt {attempt}: POST /labs/build with {slug} ===", flush=True)
    body = {"topology": _template(slug)}
    build_resp = _call("POST", "/build" if False else "/labs/build", body=body)
    if "_status" in build_resp:
        raise RuntimeError(f"build start refused: {build_resp}")
    lab_id = build_resp.get("lab_id")
    assert isinstance(lab_id, int), f"no lab_id in build response: {build_resp}"
    report["lab_id"] = lab_id
    print(f"    lab_id={lab_id}, waiting for build to finish", flush=True)
    snap = _wait_for_terminal(lab_id)
    report["build_snap"] = snap
    if snap.get("phase") != "succeeded":
        report["ok"] = False
        report["failure"] = f"build phase {snap.get('phase')!r}, exit={snap.get('exit_code')}"
        return report
    # Lab status should be "running" once a Docker build succeeds; give the
    # agent one heartbeat cycle to post if it has not already.
    for _ in range(12):  # 12 x 5s = 60s
        lab = _call("GET", f"/labs/{lab_id}")
        if lab.get("status") == "running":
            break
        time.sleep(5)
    report["lab_status"] = lab.get("status")
    if lab.get("status") != "running":
        report["ok"] = False
        report["failure"] = f"lab status {lab.get('status')!r} after build succeeded"
        return report
    # Prove it.
    print("    POST /proof", flush=True)
    proof = _call("POST", f"/labs/{lab_id}/proof", body={}, timeout=600)
    report["proof"] = proof
    failing = [c for c in proof.get("checks") or [] if not c.get("passed", False)]
    if failing:
        report["failing_checks"] = failing
    # Delete (teardown).
    print("    DELETE /labs/{id}", flush=True)
    delete = _call("DELETE", f"/labs/{lab_id}", timeout=600)
    report["delete"] = delete
    leftover = _docker_leftovers(lab_id)
    report["docker_leftovers"] = leftover
    report["ok"] = (
        proof.get("verdict") == "pass"
        and not failing
        and not leftover
    )
    if not report["ok"] and "failure" not in report:
        why = []
        if proof.get("verdict") != "pass":
            why.append(f"proof verdict {proof.get('verdict')!r}")
        if failing:
            why.append(f"{len(failing)} failing proof checks")
        if leftover:
            why.append(f"docker leftovers: {leftover}")
        report["failure"] = "; ".join(why)
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", help="Docker template id, e.g. frr-smoke-lab")
    ap.add_argument(
        "--out",
        type=Path,
        default=Path("lab-run-report.json"),
        help="Where to write the per-attempt JSON report (artifact-bound).",
    )
    args = ap.parse_args()

    runs: list[dict] = []
    overall_ok = True
    for attempt in (1, 2):
        try:
            report = _run_once(args.slug, attempt)
        except Exception as exc:  # noqa: BLE001 - we want to record and fail
            report = {"attempt": attempt, "slug": args.slug, "ok": False, "failure": f"driver crashed: {exc!r}"}
        runs.append(report)
        print(json.dumps(report, indent=2, default=str), flush=True)
        if not report.get("ok", False):
            overall_ok = False
            # Skip the second attempt on a failure: no retries.
            break
    args.out.write_text(json.dumps({"slug": args.slug, "runs": runs, "ok": overall_ok}, indent=2, default=str))
    return 0 if overall_ok else 1


if __name__ == "__main__":
    sys.exit(main())
