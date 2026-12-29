#!/usr/bin/env python3
"""Drive one Docker lab template through two full build + Prove it + Delete cycles.

Called by .github/workflows/docker-labs.yml. The workflow starts uvicorn first.
This script posts the named template to /labs/build, waits for the build to
reach a terminal phase (succeeded / failed / partial / aborted), requires
"succeeded" + lab status "running", holds 60 s and checks every machine stays
up, calls /proof, records the verdict as LabForge gives it
(proven / partly / not_proven / nothing_to_check), deletes the lab, fails loud
if DELETE returns an error, and asserts Docker has no containers, networks or
volumes left whose name starts with ``lf<id>-``.

Done TWICE. No retries. A lab that needs a retry is a finding. The script
tears a lab down on failure too, so the runner doesn't leak Docker state.

Two kinds of pass: BUILDS (succeeded + running + every machine up after hold
+ clean delete, twice in a row) and PROVEN (proof verdict is "proven"). The
job exits non-zero on a BUILDS failure; the PROVEN verdict is written into
the per-run report either way so docs/guide/testing.md can fill in what Prove it said.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib import error, request


API_ROOT = "http://127.0.0.1:8000/api/v1"
BUILD_POLL_SECONDS = 5
BUILD_WALL_SECONDS = int(os.environ.get("LAB_BUILD_MINUTES", "25")) * 60
POST_BUILD_HOLD_SECONDS = 60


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
    try:
        return json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError:
        return {}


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
    snap: dict = {}
    while time.monotonic() < deadline:
        snap = _call("GET", f"/labs/{lab_id}/build/status")
        if snap.get("phase") in ("succeeded", "failed", "partial", "aborted"):
            return snap
        time.sleep(BUILD_POLL_SECONDS)
    raise TimeoutError(
        f"build/status never reached terminal within {BUILD_WALL_SECONDS}s: {snap}"
    )


def _lf_prefix(lab_id: int) -> re.Pattern[str]:
    # Anchor on the trailing hyphen so lab 1's check doesn't flag lab 10, 100, etc.
    return re.compile(rf"^lf{lab_id}-")


def _docker_leftovers(lab_id: int) -> list[str]:
    if shutil.which("docker") is None:
        return []
    pat = _lf_prefix(lab_id)
    leftover: list[str] = []
    for subcmd, fmt in (
        (["container", "ls", "-a"], "--format={{.Names}}"),
        (["network", "ls"], "--format={{.Name}}"),
        (["volume", "ls"], "--format={{.Name}}"),
    ):
        proc = subprocess.run(
            ["docker", *subcmd, fmt],
            capture_output=True,
            text=True,
            check=False,
        )
        for name in proc.stdout.splitlines():
            name = name.strip()
            if name and pat.match(name):
                leftover.append(f"{subcmd[0]}/{name}")
    return leftover


def _failing_machines(proof: dict) -> list[dict]:
    """Machines that don't look right in /proof.

    LabForge's proof response has "machines" (not "checks") — each with
    ``up``, ``failed`` (list of failed check ids), ``error``, ``state`` and
    ``hostname``. A machine counts as failing when it isn't up, when its
    state is "failed" or "error", when ``error`` is truthy, or when ``failed``
    is non-empty.
    """
    bad: list[dict] = []
    for m in proof.get("machines") or []:
        if (
            not m.get("up", False)
            or m.get("state") in ("failed", "error")
            or m.get("error")
            or m.get("failed")
        ):
            bad.append({
                "hostname": m.get("hostname"),
                "up": m.get("up"),
                "state": m.get("state"),
                "error": m.get("error"),
                "failed_checks": m.get("failed") or [],
            })
    return bad


def _collect_failure_logs(lab_id: int, report: dict) -> None:
    """Copy the lab's build.log and container logs into ci-logs/ BEFORE delete.

    The workflow's upload step can't reach workspace files that have already
    been removed. Called on any failure path, before _safe_delete. Harmless
    if the lab or the files aren't there.
    """
    out = Path("ci-logs/pre-delete")
    out.mkdir(parents=True, exist_ok=True)
    # Workspace path from the lab GET: build.log lives at the top.
    try:
        lab = _call("GET", f"/labs/{lab_id}")
        ws = lab.get("workspace_path")
    except Exception:  # noqa: BLE001
        ws = None
    report["workspace_path"] = ws
    if ws:
        ws_path = Path(ws)
        if (ws_path / "build.log").exists():
            shutil.copy2(ws_path / "build.log", out / f"lab{lab_id}-build.log")
        # Compose file + daemon log help diagnose rebuilds.
        for name in ("docker-compose.yml", ".labforge-project", ".labforge-agent.log"):
            src = ws_path / name
            if src.exists():
                shutil.copy2(src, out / f"lab{lab_id}-{name}")
    # Container logs by lf<id>- prefix.
    if shutil.which("docker") is not None:
        pat = _lf_prefix(lab_id)
        proc = subprocess.run(
            ["docker", "ps", "-a", "--format={{.Names}}"],
            capture_output=True,
            text=True,
            check=False,
        )
        for name in proc.stdout.splitlines():
            name = name.strip()
            if name and pat.match(name):
                with (out / f"lab{lab_id}-container-{name}.log").open("w") as fh:
                    subprocess.run(
                        ["docker", "logs", name],
                        stdout=fh,
                        stderr=subprocess.STDOUT,
                        check=False,
                    )


def _safe_delete(lab_id: int, report: dict) -> list[str]:
    """DELETE the lab and record any error. Returns the Docker leftover list.

    Also records whether the workspace folder was removed. If it is still
    there after DELETE, that's a destroy_failed condition (the Wazuh /
    samba root-owned files case). The caller uses this to fail BUILDS.
    """
    ws = report.get("workspace_path")
    if ws is None:
        try:
            lab = _call("GET", f"/labs/{lab_id}")
            ws = lab.get("workspace_path")
            report["workspace_path"] = ws
        except Exception:  # noqa: BLE001
            pass
    delete = _call("DELETE", f"/labs/{lab_id}", timeout=600)
    report["delete"] = delete
    if isinstance(delete, dict) and "_status" in delete:
        report["delete_error"] = (
            f"HTTP {delete['_status']}: {str(delete.get('_body', ''))[:500]}"
        )
    if ws:
        if Path(ws).exists():
            report["workspace_folder_left"] = ws
    return _docker_leftovers(lab_id)


STEPS_DIR = Path(__file__).resolve().parents[1] / "e2e" / "steps"
PLAYER = STEPS_DIR.parent / "play_steps.js"


def _play(slug: str, workspace: str, *extra: str) -> dict:
    """Run the lab's exercise (or, with --break, its break-it step) on the running lab."""
    out = Path(f"steps-{slug}.json")
    out.unlink(missing_ok=True)
    proc = subprocess.run(
        ["node", str(PLAYER), "--slug", slug, "--workspace", workspace, "--out", str(out), *extra],
        capture_output=True, text=True, check=False, timeout=30 * 60,
    )
    print(proc.stdout + proc.stderr, flush=True)
    steps = json.loads(out.read_text()) if out.exists() else []
    return {"ok": proc.returncode == 0 and bool(steps), "steps": steps, "stderr": proc.stderr[-600:]}


def _exercise_and_break(slug: str, lab_id: int, last: bool, report: dict) -> None:
    """Labs with a steps file must be Proven, pass their exercise, and notice being broken."""
    if not (STEPS_DIR / f"{slug}.json").exists():
        return
    problems: list[str] = []
    if report["verdict"] != "proven":
        problems.append(f"verdict {report['verdict']!r}: {report['proof'].get('summary')}")
    workspace = _call("GET", f"/labs/{lab_id}").get("workspace_path")
    report["exercise"] = _play(slug, workspace)
    if not report["exercise"]["ok"]:
        problems.append("exercise failed: " + ", ".join(
            x["title"] for x in report["exercise"]["steps"] if not x["ok"]) + report["exercise"]["stderr"])
    if last:
        report["break"] = _play(slug, workspace, "--break")
        after = _call("POST", f"/labs/{lab_id}/proof", body={}, timeout=600)
        report["verdict_when_broken"] = after.get("verdict")
        report["summary_when_broken"] = after.get("summary")
        if not report["break"]["ok"] or after.get("verdict") not in ("partly", "not_proven"):
            problems.append(f"break-it: verdict {after.get('verdict')!r} after the break")
    report["lab_problems"] = problems
    if problems:
        _collect_failure_logs(lab_id, report)


def _take_pictures(slug: str, lab_id: int, report: dict) -> None:
    """Run the exercise, so the dashboards have something to show, and photograph the lab."""
    if (STEPS_DIR / f"{slug}.json").exists():
        report["exercise"] = _play(slug, _call("GET", f"/labs/{lab_id}").get("workspace_path"))
        time.sleep(30)  # the last alerts still have to reach the dashboard
    script = Path(__file__).with_name("lab_screens.js")
    done = subprocess.run(["node", str(script), slug, "lab-screens"], check=False, timeout=40 * 60)
    report["pictures_ok"] = done.returncode == 0


def _run_once(slug: str, attempt: int, last: bool, pictures: bool = False) -> dict:
    report: dict = {"attempt": attempt, "slug": slug}
    print(f"=== attempt {attempt}: POST /labs/build with {slug} ===", flush=True)
    build_resp = _call("POST", "/labs/build", body={"topology": _template(slug)})
    if "_status" in build_resp:
        raise RuntimeError(f"build start refused: {build_resp}")
    lab_id = build_resp.get("lab_id")
    assert isinstance(lab_id, int), f"no lab_id in build response: {build_resp}"
    report["lab_id"] = lab_id
    print(f"    lab_id={lab_id}, waiting for build to finish", flush=True)
    snap = _wait_for_terminal(lab_id)
    report["build_snap"] = snap
    if snap.get("phase") != "succeeded":
        report["builds_ok"] = False
        report["failure"] = (
            f"build phase {snap.get('phase')!r}, exit={snap.get('exit_code')}"
        )
        _collect_failure_logs(lab_id, report)
        report["docker_leftovers_after_failed_build"] = _safe_delete(lab_id, report)
        return report
    for _ in range(12):  # 60 s
        lab = _call("GET", f"/labs/{lab_id}")
        if lab.get("status") == "running":
            break
        time.sleep(5)
    report["lab_status"] = lab.get("status")
    if lab.get("status") != "running":
        report["builds_ok"] = False
        report["failure"] = f"lab status {lab.get('status')!r} after build succeeded"
        _collect_failure_logs(lab_id, report)
        report["docker_leftovers_after_failed_build"] = _safe_delete(lab_id, report)
        return report
    time.sleep(POST_BUILD_HOLD_SECONDS)
    proof = _call("POST", f"/labs/{lab_id}/proof", body={}, timeout=600)
    report["proof"] = proof
    report["verdict"] = proof.get("verdict")
    report["failing_machines"] = _failing_machines(proof)
    down_after_hold = [m for m in report["failing_machines"] if not m.get("up", False)]
    # Collect logs BEFORE delete so the workflow's upload step sees them
    # even on a clean run (useful for diagnosing a passed-BUILDS-but-weak-
    # PROVEN lab). On the success path we keep them for a few files only.
    if down_after_hold:
        _collect_failure_logs(lab_id, report)
    if pictures:
        _take_pictures(slug, lab_id, report)
    else:
        _exercise_and_break(slug, lab_id, last, report)
    print("    DELETE /labs/{id}", flush=True)
    leftover = _safe_delete(lab_id, report)
    report["docker_leftovers"] = leftover
    # The Wazuh / samba case: DELETE returned ok but the workspace folder is
    # still there (root-owned files left). build.log and the compose file are
    # still readable since the folder survived; pull them for the artifact.
    if "workspace_folder_left" in report:
        _collect_failure_logs(lab_id, report)
    builds_ok = (
        not down_after_hold
        and "delete_error" not in report
        and not leftover
        and "workspace_folder_left" not in report
    )
    report["builds_ok"] = builds_ok
    report["proven_ok"] = report["verdict"] == "proven"
    if not builds_ok and "failure" not in report:
        why = []
        if down_after_hold:
            why.append(f"{len(down_after_hold)} machine(s) not up after 60s hold")
        if "delete_error" in report:
            why.append(report["delete_error"])
        if leftover:
            why.append(f"docker leftovers: {leftover}")
        if "workspace_folder_left" in report:
            why.append(f"workspace folder left on disk: {report['workspace_folder_left']}")
        report["failure"] = "; ".join(why)
    return report


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("slug")
    ap.add_argument("--out", type=Path, default=Path("lab-run-report.json"))
    ap.add_argument("--cycles", type=int, default=2, help="1 only for labs that install Windows")
    ap.add_argument("--pictures", action="store_true", help="photograph the running lab instead of breaking it")
    args = ap.parse_args()

    runs: list[dict] = []
    builds_ok_overall = True
    for attempt in range(1, args.cycles + 1):
        try:
            report = _run_once(args.slug, attempt, attempt == args.cycles, args.pictures)
        except Exception as exc:  # noqa: BLE001
            report = {
                "attempt": attempt,
                "slug": args.slug,
                "builds_ok": False,
                "failure": f"driver crashed: {exc!r}",
            }
        runs.append(report)
        print(json.dumps(report, indent=2, default=str), flush=True)
        if not report.get("builds_ok", False):
            builds_ok_overall = False
            break
        if report.get("lab_problems"):
            print("LAB PROBLEMS: " + " | ".join(report["lab_problems"]), flush=True)

    out = {
        "slug": args.slug,
        "runs": runs,
        "builds_ok": builds_ok_overall,
        "verdicts": [r.get("verdict") for r in runs],
    }
    args.out.write_text(json.dumps(out, indent=2, default=str))
    lab_ok = not any(r.get("lab_problems") for r in runs)
    return 0 if builds_ok_overall and lab_ok else 1


if __name__ == "__main__":
    sys.exit(main())
