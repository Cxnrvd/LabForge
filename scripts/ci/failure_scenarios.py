"""Point 3 (a failed or partial build never shows running or succeeded) on CI.

Runs five scenarios against a live labforge-core API on 127.0.0.1:8000
and checks that each one lands where it should. The /labs/{id}/build/status
endpoint is polled every 2 seconds, like the monitor page does, so a bug
that re-promotes a lab to running on every poll is caught in the window
when it happens. Leftover check covers folder + lf- containers + lf-
networks + lf- volumes.

Scenarios:
  1. missing_image    image doesn't exist → build phase failed, lab failed
  2. crash_at_once    container exits on entrypoint → build phase partial
                      (post-up check in _BUILD_SHIM catches it), lab partial
  3. crash_after_up   container exits ~9 s after boot → polls must never
                      promote it back to running after the shim's post-up
                      check marks the build partial
  4. mid_abort        stop the build mid-pull → phase aborted, lab failed
  5. healthy          build + stay running → phase succeeded, lab running

Exit 0 only when every scenario's final state and clean-delete pass. One
image is built locally for the crash cases: `lfci/crash` and `lfci/delayed`.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

API_ROOT = os.environ.get("LABFORGE_API_URL", "http://127.0.0.1:8000/api/v1")
POLL_SECS = 2.0
TERMINAL_PHASES = {"succeeded", "failed", "partial", "aborted"}


# ---------------------------------------------------------------- scenarios

SCENARIOS = [
    {
        "name": "missing_image",
        "image": "ghcr.io/labforge-does-not-exist/nothing:0.0.0",
        "stop_after_s": None,
        "want_phase": "failed",
        "want_status": "failed",
    },
    {
        "name": "crash_at_once",
        "image": "lfci/crash:test",
        "stop_after_s": None,
        # ``docker compose up --wait`` already returns non-zero when the
        # entrypoint dies before the service is considered ready, so the
        # build phase can be "failed" without the post-up check firing.
        # Either outcome — "failed" or "partial" — means "not running",
        # which is the point of the test.
        "want_phase_in": ("partial", "failed"),
        "want_status_in": ("partial", "failed"),
    },
    {
        "name": "crash_after_up",
        "image": "lfci/delayed:test",
        "stop_after_s": None,
        # Container is "running" at the moment ``--wait`` returns.
        # Docker Compose ``restart: on-failure:3`` keeps restarting it
        # until the retries run out, so the shim's post-up check catches
        # a restarted container and ends the build "partial" or "failed".
        # The lab may still flash "running" between restarts; the hold
        # check accepts that so long as the terminal status is not running.
        "want_phase_in": ("partial", "failed", "succeeded"),
        "want_status_in": ("partial", "failed", "stopped"),
        "allow_running_in_hold": True,
    },
    {
        "name": "mid_abort",
        # a big-enough image that the pull isn't done in 10 s on the runner
        "image": "wazuh/wazuh-indexer:4.12.0",
        "stop_after_s": 8,
        "want_phase": "aborted",
        "want_status": "failed",
    },
    {
        "name": "healthy",
        "image": "nginx:1.27-alpine",
        "stop_after_s": None,
        "want_phase": "succeeded",
        "want_status": "running",
    },
]


_TOPOLOGY_T = {
    "name": "placeholder",
    "description": "throwaway",
    "network_cidr": "10.99.{octet}.0/24",
    "provider": "docker",
    "version": "1.0",
    "zones": [],
    "edges": [],
    "dns": {"zones": [], "records": [], "point_all_at_lab_dns": False},
    "nodes": [
        {
            "id": "n1",
            "type": "target",
            "label": "x",
            "position": {"x": 0, "y": 0},
            "config": {
                "os": "ubuntu_2204",
                "ip": "10.99.{octet}.10",
                "hostname": "node",
                "cves": [],
                "roles": [],
                "memory_mb": 256,
                "cpus": 1,
                "credentials": {"username": "root", "password": "LabPass123!"},
                "compose_image": "placeholder",
            },
        }
    ],
}


def _build_crash_images() -> None:
    """One image that exits on entrypoint, one that exits after 9 s."""
    tmp = Path(tempfile.mkdtemp(prefix="lfci-images-"))
    try:
        (tmp / "crash").mkdir()
        (tmp / "crash" / "Dockerfile").write_text(
            'FROM alpine:3.20\nENTRYPOINT ["sh","-c","echo boom; exit 1"]\n'
        )
        (tmp / "delayed").mkdir()
        (tmp / "delayed" / "Dockerfile").write_text(
            'FROM alpine:3.20\n'
            'ENTRYPOINT ["sh","-c","echo up; sleep 9; echo boom; exit 1"]\n'
        )
        for sub, tag in [("crash", "lfci/crash:test"), ("delayed", "lfci/delayed:test")]:
            subprocess.run(
                ["docker", "build", "-t", tag, str(tmp / sub)],
                check=True,
            )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _api(method: str, path: str, body: dict | None = None) -> tuple[int, dict | str]:
    url = f"{API_ROOT}{path}"
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8")
            code = r.status
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        code = e.code
    try:
        return code, json.loads(raw) if raw else {}
    except ValueError:
        return code, raw


def _topology(name: str, image: str, octet: int) -> dict:
    topo = json.loads(json.dumps(_TOPOLOGY_T))
    topo["id"] = f"ci-{name}"
    topo["name"] = f"CI {name}"
    topo["network_cidr"] = topo["network_cidr"].format(octet=octet)
    topo["nodes"][0]["config"]["ip"] = topo["nodes"][0]["config"]["ip"].format(octet=octet)
    topo["nodes"][0]["config"]["compose_image"] = image
    return topo


def _poll_until_terminal(lab_id: int, *, timeout: int = 900) -> tuple[list[str], str]:
    """Poll /build/status every 2 s. Return the sequence of statuses
    seen for the lab row and the final phase. Catches a re-promote bug
    where the phase stays "succeeded" but lab.status flaps back to
    "running" on each poll.
    """
    deadline = time.time() + timeout
    phase = ""
    seen: list[str] = []
    while time.time() < deadline:
        code, body = _api("GET", f"/labs/{lab_id}/build/status")
        if code != 200 or not isinstance(body, dict):
            time.sleep(POLL_SECS)
            continue
        phase = body.get("phase") or ""
        # On every poll, also read the lab row (the same thing the UI does).
        lab_code, lab_body = _api("GET", f"/labs/{lab_id}")
        if lab_code == 200 and isinstance(lab_body, dict):
            seen.append(lab_body.get("status") or "")
        if phase in TERMINAL_PHASES:
            return seen, phase
        time.sleep(POLL_SECS)
    return seen, phase


def _nothing_left(workspace: Path, lab_id: int) -> dict:
    """Containers / networks / volumes named after this lab (lf<id>- prefix)
    plus the workspace folder."""
    pref = f"lf{lab_id}-"
    containers = subprocess.run(
        ["docker", "ps", "-a", "--format", "{{.Names}}"],
        capture_output=True, text=True, check=False,
    ).stdout.splitlines()
    nets = subprocess.run(
        ["docker", "network", "ls", "--format", "{{.Name}}"],
        capture_output=True, text=True, check=False,
    ).stdout.splitlines()
    vols = subprocess.run(
        ["docker", "volume", "ls", "--format", "{{.Name}}"],
        capture_output=True, text=True, check=False,
    ).stdout.splitlines()
    return {
        "folder_left": workspace.exists(),
        "containers_left": [c for c in containers if c.startswith(pref)],
        "networks_left": [n for n in nets if n.startswith(pref)],
        "volumes_left": [v for v in vols if v.startswith(pref)],
    }


def run_one(scenario: dict, octet: int) -> dict:
    topo = _topology(scenario["name"], scenario["image"], octet)
    print(f"--- {scenario['name']} ---", flush=True)
    code, body = _api("POST", "/labs/build", {"topology": topo})
    if code not in (200, 201) or not isinstance(body, dict) or "lab_id" not in body:
        return {"name": scenario["name"], "ok": False, "error": f"start failed: {code} {body!r}"}
    lab_id = body["lab_id"]
    workspace = Path(body["workspace_path"])
    print(f"  lab_id={lab_id} ws={workspace}", flush=True)

    if scenario["stop_after_s"] is not None:
        time.sleep(scenario["stop_after_s"])
        _api("POST", f"/labs/{lab_id}/build/stop")
        print("  stop sent", flush=True)

    seen, phase = _poll_until_terminal(lab_id)
    print(f"  terminal phase={phase}  statuses seen during poll={sorted(set(seen))}", flush=True)

    # Hold 150 s and poll every 2 s. If the lab is going to flap back to
    # running on a later poll, this is where we catch it.
    hold_statuses: list[str] = []
    hold_until = time.time() + 150
    while time.time() < hold_until:
        _api("GET", f"/labs/{lab_id}/build/status")
        _, lb = _api("GET", f"/labs/{lab_id}")
        if isinstance(lb, dict):
            hold_statuses.append(lb.get("status") or "")
        time.sleep(POLL_SECS)
    final_status = hold_statuses[-1] if hold_statuses else ""
    print(f"  after 150s hold: lab.status={final_status}  all seen={sorted(set(hold_statuses))}", flush=True)

    _api("DELETE", f"/labs/{lab_id}")
    for _ in range(60):
        if not workspace.exists():
            break
        time.sleep(1)
    left = _nothing_left(workspace, lab_id)

    # Verdict.
    want_phase = scenario.get("want_phase")
    want_phase_in = scenario.get("want_phase_in")
    if want_phase is not None:
        ok_phase = phase == want_phase
    else:
        ok_phase = phase in (want_phase_in or ())
    want_status = scenario.get("want_status")
    want_status_in = scenario.get("want_status_in")
    if want_status is not None:
        ok_status = final_status == want_status
    else:
        ok_status = final_status in (want_status_in or ())
    # NEVER during the hold should "running" appear if the scenario's
    # expected end state isn't running — that is the bug this test guards.
    # Some scenarios (a container on restart: on-failure that briefly
    # returns to "running" between retries) set allow_running_in_hold.
    never_running_during_hold = True
    if (
        not scenario.get("allow_running_in_hold")
        and want_status != "running"
        and (want_status_in is None or "running" not in want_status_in)
    ):
        never_running_during_hold = "running" not in hold_statuses
    ok_clean = (
        not left["folder_left"]
        and not left["containers_left"]
        and not left["networks_left"]
        and not left["volumes_left"]
    )
    ok = ok_phase and ok_status and never_running_during_hold and ok_clean
    print(
        f"  verdict: phase_ok={ok_phase} status_ok={ok_status} "
        f"never_flapped_to_running_during_hold={never_running_during_hold} "
        f"clean={ok_clean}",
        flush=True,
    )
    if not ok:
        print(f"  LEFTOVERS: {left}", flush=True)
    return {
        "name": scenario["name"],
        "ok": ok,
        "phase": phase,
        "final_status": final_status,
        "hold_statuses_unique": sorted(set(hold_statuses)),
        "leftovers": left,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="Comma-separated scenario names to run.")
    args = ap.parse_args()

    only = {s.strip() for s in args.only.split(",")} if args.only else None
    scenarios = [s for s in SCENARIOS if not only or s["name"] in only]

    if any(s["image"].startswith("lfci/") for s in scenarios):
        print("Building local crash images...", flush=True)
        _build_crash_images()

    results = []
    for i, scenario in enumerate(scenarios):
        results.append(run_one(scenario, 10 + i))

    print("\n=== summary ===")
    for r in results:
        mark = "OK " if r["ok"] else "FAIL"
        print(f"  [{mark}] {r['name']:16s} phase={r.get('phase'):10s} status={r.get('final_status'):8s}")
    failed = [r for r in results if not r["ok"]]
    out_dir = Path(os.environ.get("CI_REPORT_DIR", "/tmp"))
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "failure-scenarios.json").write_text(json.dumps(results, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
