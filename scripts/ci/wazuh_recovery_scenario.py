#!/usr/bin/env python3
"""Verify the Wazuh dashboard's recoveries (S61 half-made + S62 crash).

Two modes, each run as its own matrix leg of .github/workflows/wazuh-recovery.yml:

"half-made" (S61). The real failure was: if the indexer stalls during the
dashboard's first start, the dashboard creates .kibana_1 but never gets the
.kibana alias, then on retry waits forever for "another instance" to finish.
S61 wraps the image's own entrypoint so that if the half-made state persists
it deletes .kibana_1 and starts the dashboard again, logging
"[labforge] the first start left a half-made index". This script forces the
same state deterministically instead of racing a log line: as soon as the
build starts, it polls the indexer container with a PUT that creates
.kibana_1 as an empty index (no .kibana alias), so the dashboard's first
start sees exactly the half-made state the fix is meant to repair.

"crash" (S62). docker compose up --wait flags a container "is unhealthy" the
moment it exits, so one crash of the dashboard's Node process was enough to
end the build Partial. S62 wraps the image's own entrypoint again: an
unclean exit is caught inside the container and the entrypoint runs it
again, so Docker sees one long process rather than a restart. This script
kills the Node process once from inside the container as soon as the real
dashboard logs "http server running", then asserts the recovery line is in
the log and RestartCount stayed at 0 (Docker's own restart policy never had
to kick in).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib import error, request

API_ROOT = os.environ.get("LABFORGE_API_URL", "http://127.0.0.1:8000/api/v1")
TEMPLATE_SLUG = "linux-kill-chain-phantom"
BUILD_WALL_SECONDS = 40 * 60
POST_BUILD_HOLD_SECONDS = 30
RECOVERY_MARKER = "[labforge] the first start left"
CRASH_RESTART_MARKER = "[labforge] the dashboard stopped with exit code"
NODE_START_HINT = "http server running"


def _api(method: str, path: str, body: dict | None = None, timeout: int = 60) -> dict:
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


def _template() -> dict:
    tpl_path = (
        Path(__file__).resolve().parents[2]
        / "packages" / "schema" / "templates" / f"{TEMPLATE_SLUG}.json"
    )
    return json.loads(tpl_path.read_text(encoding="utf-8"))


def _find_container(lab_id: int, role_hint: str) -> str | None:
    out = subprocess.run(
        ["docker", "ps", "--format", "{{.Names}}"],
        capture_output=True, text=True, timeout=10,
    ).stdout
    want = f"lf{lab_id}-"
    for name in out.splitlines():
        if name.startswith(want) and role_hint in name:
            return name
    return None


def _find_any_container(lab_id: int, role_hint: str) -> str | None:
    """Like _find_container but includes containers in state 'created'."""
    out = subprocess.run(
        ["docker", "ps", "-a", "--format", "{{.Names}}"],
        capture_output=True, text=True, timeout=10,
    ).stdout
    want = f"lf{lab_id}-"
    for name in out.splitlines():
        if name.startswith(want) and role_hint in name:
            return name
    return None


def _dashboard_state(container: str) -> str:
    out = subprocess.run(
        ["docker", "inspect", "--format", "{{.State.Status}}", container],
        capture_output=True, text=True, timeout=10,
    )
    return out.stdout.strip()


def _dashboard_credentials(container: str) -> tuple[str, str]:
    """Read DASHBOARD_USERNAME / DASHBOARD_PASSWORD from the container env."""
    user = "kibanaserver"
    pwd = "kibanaserver"
    out = subprocess.run(
        ["docker", "inspect", "--format", "{{json .Config.Env}}", container],
        capture_output=True, text=True, timeout=10,
    )
    try:
        env_list = json.loads(out.stdout or "[]") or []
    except json.JSONDecodeError:
        env_list = []
    for line in env_list:
        if not isinstance(line, str) or "=" not in line:
            continue
        k, _, v = line.partition("=")
        if k == "DASHBOARD_USERNAME" and v:
            user = v
        elif k == "DASHBOARD_PASSWORD" and v:
            pwd = v
    return user, pwd


def _force_half_made(lab_id: int, stop_event: threading.Event) -> dict:
    """Create .kibana_1 in the indexer BEFORE the dashboard first starts.

    The dashboard sits in state "created" for a while before compose brings
    it up, so a PUT into the indexer during that window leaves exactly the
    half-made shape (.kibana_1 exists, no .kibana alias) that the fix is
    meant to repair. That window can be under a second long, so if the
    dashboard has started by then it is paused until the PUT is through and
    goes on afterwards. A 200 also proves that the dashboard had not made
    the index itself: it would be a 400 then.
    """
    result = {
        "put_status": None,
        "put_landed_before_dashboard_ran": False,
        "dashboard_name": None,
        "indexer_name": None,
        "dashboard_state_at_put": None,
        "err": None,
    }
    deadline = time.monotonic() + 15 * 60  # enough for image pulls + create
    while time.monotonic() < deadline and not stop_event.is_set():
        dash = _find_any_container(lab_id, "wazuh-dashboard")
        idx = _find_any_container(lab_id, "wazuh-indexer")
        if dash and idx:
            result["dashboard_name"] = dash
            result["indexer_name"] = idx
            break
        time.sleep(1)
    else:
        result["err"] = "wazuh-dashboard/indexer containers never appeared"
        return result

    user, pwd = _dashboard_credentials(result["dashboard_name"])

    cmd = [
        "docker", "exec", result["indexer_name"],
        "curl", "-sk", "-m", "3",
        "-w", "\n%{http_code}",
        "-u", f"{user}:{pwd}",
        "-X", "PUT",
        "https://localhost:9200/.kibana_1",
        "-H", "Content-Type: application/json",
        "-d", '{"settings":{"number_of_replicas":0}}',
    ]
    dashboard = result["dashboard_name"]
    last_code = None
    try:
        while time.monotonic() < deadline and not stop_event.is_set():
            if _dashboard_state(dashboard) == "running":
                subprocess.run(["docker", "pause", dashboard], capture_output=True, timeout=20)
            state = _dashboard_state(dashboard)
            try:
                out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            except subprocess.TimeoutExpired:
                continue
            answer, _, code = (out.stdout or "").strip().rpartition("\n")
            if code != last_code:
                print(f"[test] PUT .kibana_1 -> {code} while dashboard state={state!r}: {answer[:300]}", flush=True)
                last_code = code
            if code == "200":
                result["put_status"] = 200
                result["dashboard_state_at_put"] = state
                result["put_landed_before_dashboard_ran"] = state in ("created", "paused")
                return result
            if code == "400":
                result["put_status"] = 400
                result["err"] = "the dashboard had already made .kibana_1"
                return result
            time.sleep(0.2)
    finally:
        if _dashboard_state(dashboard) == "paused":
            subprocess.run(["docker", "unpause", dashboard], capture_output=True, timeout=20)

    result["err"] = "PUT .kibana_1 never returned 200 before the deadline"
    return result


def _kill_node_on_first_start(lab_id: int, stop_event: threading.Event) -> dict:
    """Watch the dashboard logs; on first sign of the node HTTP server, kill it once."""
    result = {"killed": False, "dashboard_name": None, "err": None}
    deadline = time.monotonic() + BUILD_WALL_SECONDS
    while time.monotonic() < deadline and not stop_event.is_set():
        dash = _find_container(lab_id, "wazuh-dashboard")
        if dash:
            result["dashboard_name"] = dash
            break
        time.sleep(2)
    else:
        result["err"] = "wazuh-dashboard container never appeared"
        return result

    proc = subprocess.Popen(
        ["docker", "logs", "-f", "--tail", "0", result["dashboard_name"]],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        assert proc.stdout is not None
        while not stop_event.is_set():
            line = proc.stdout.readline()
            if not line:
                if proc.poll() is not None:
                    break
                continue
            if NODE_START_HINT in line.lower() or '"listening' in line.lower():
                # The image has no pkill/pidof/ps. Walk /proc/<pid>/comm and
                # kill the one called "node". Echo "killed <pid>" so we can
                # tell a real kill from a silent failure.
                script = (
                    "for p in /proc/[0-9]*; do "
                    "[ \"$(cat $p/comm 2>/dev/null)\" = node ] && "
                    "kill -9 ${p#/proc/} && echo killed ${p#/proc/}; "
                    "done; true"
                )
                out = subprocess.run(
                    ["docker", "exec", result["dashboard_name"],
                     "bash", "-c", script],
                    capture_output=True, text=True, timeout=15,
                )
                stdout = out.stdout or ""
                result["kill_stdout"] = stdout
                if "killed" in stdout:
                    result["killed"] = True
                    print(f"[test] killed node in {result['dashboard_name']}: "
                          f"{stdout.strip()}", flush=True)
                else:
                    print(f"[test] kill attempt produced no 'killed' line: "
                          f"stdout={stdout!r} stderr={out.stderr!r}", flush=True)
                break
    finally:
        try:
            proc.terminate()
        except Exception:
            pass
    return result


def _dashboard_restart_count(lab_id: int) -> int | None:
    name = _find_container(lab_id, "wazuh-dashboard")
    if not name:
        return None
    out = subprocess.run(
        ["docker", "inspect", "--format", "{{.RestartCount}}", name],
        capture_output=True, text=True, timeout=10,
    )
    try:
        return int(out.stdout.strip())
    except ValueError:
        return None


def _wait_terminal(lab_id: int) -> dict:
    deadline = time.monotonic() + BUILD_WALL_SECONDS
    snap: dict = {}
    while time.monotonic() < deadline:
        snap = _api("GET", f"/labs/{lab_id}/build/status")
        if snap.get("phase") in ("succeeded", "failed", "partial", "aborted"):
            return snap
        time.sleep(5)
    snap["_timeout"] = True
    return snap


def _dashboard_logs(lab_id: int) -> str:
    name = _find_container(lab_id, "wazuh-dashboard")
    if not name:
        return ""
    out = subprocess.run(
        ["docker", "logs", "--tail", "10000", name],
        capture_output=True, text=True, timeout=30,
    )
    return (out.stdout or "") + (out.stderr or "")


def _save_evidence(lab_id: int) -> None:
    """Keep what explains a failure. The lab is deleted right after this."""
    folder = Path("ci-logs")
    folder.mkdir(exist_ok=True)
    listing = subprocess.run(
        ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Status}}"],
        capture_output=True, text=True, timeout=30,
    ).stdout
    print("[test] containers at the end:\n" + listing, flush=True)
    for name in (row.split("\t")[0] for row in listing.splitlines()):
        if not name.startswith(f"lf{lab_id}-"):
            continue
        for kind, cmd in (("log", ["logs", "--timestamps", name]), ("inspect", ["inspect", name])):
            out = subprocess.run(["docker", *cmd], capture_output=True, text=True, timeout=60)
            (folder / f"{name}.{kind}.txt").write_text(out.stdout + out.stderr, encoding="utf-8")
    root = Path(os.environ.get("LABFORGE_WORKSPACE_ROOT", "/tmp/labforge-workspaces"))
    for log in root.glob("*/build.log"):
        text = log.read_text(encoding="utf-8", errors="replace")
        (folder / f"{log.parent.name}-build.log").write_text(text, encoding="utf-8")
        print("[test] end of the build log:\n" + text[-4000:], flush=True)


def _run_case(mode: str) -> int:
    tpl = _template()
    body = {"topology": tpl["topology"] if "topology" in tpl else tpl}
    body["topology"] = dict(body["topology"])
    body["topology"]["name"] = f"wazuh-{mode}-ci"

    print(f"[test] mode={mode}: starting build of {TEMPLATE_SLUG}", flush=True)
    r = _api("POST", "/labs/build", body)
    if "lab_id" not in r:
        print(f"[test] /labs/build failed: {r}", flush=True)
        return 2
    lab_id = r["lab_id"]
    print(f"[test] lab_id={lab_id}", flush=True)

    stop = threading.Event()
    watcher_result: dict = {}

    def watcher() -> None:
        if mode == "half-made":
            watcher_result.update(_force_half_made(lab_id, stop))
        else:
            watcher_result.update(_kill_node_on_first_start(lab_id, stop))

    t = threading.Thread(target=watcher, daemon=True)
    t.start()

    try:
        snap = _wait_terminal(lab_id)
        stop.set()
        t.join(timeout=15)

        hold_until = time.monotonic() + POST_BUILD_HOLD_SECONDS
        lab_statuses: list[str] = []
        while time.monotonic() < hold_until:
            # GET /labs/{id} returns the lab dict directly; GET /labs returns
            # a plain list, not {"labs": [...]} -- the earlier version read
            # the wrong shape and always saw last_status = null.
            lab = _api("GET", f"/labs/{lab_id}")
            if isinstance(lab, dict):
                st = lab.get("status")
                if st and st not in lab_statuses:
                    lab_statuses.append(st)
            time.sleep(2)

        logs = _dashboard_logs(lab_id)
        last_status = lab_statuses[-1] if lab_statuses else None
        restart_count = _dashboard_restart_count(lab_id)

        if mode == "half-made":
            recovery_fired = RECOVERY_MARKER in logs
            put_status = watcher_result.get("put_status")
            put_in_window = watcher_result.get(
                "put_landed_before_dashboard_ran", False,
            )
            verdict = {
                "mode": mode, "lab_id": lab_id,
                "build_phase": snap.get("phase"),
                "last_status": last_status,
                "statuses_seen": lab_statuses,
                "put_status": put_status,
                "put_landed_before_dashboard_ran": put_in_window,
                "dashboard_state_at_put": watcher_result.get(
                    "dashboard_state_at_put",
                ),
                "recovery_line_in_dashboard_log": recovery_fired,
                "test_error": watcher_result.get("err"),
                "container_RestartCount": restart_count,
            }
            print("[test] verdict=" + json.dumps(verdict), flush=True)
            ok = (
                put_status == 200
                and put_in_window
                and snap.get("phase") == "succeeded"
                and last_status == "running"
                and recovery_fired
                and restart_count == 0
            )
        else:  # crash mode
            restart_line_seen = CRASH_RESTART_MARKER in logs
            killed = watcher_result.get("killed", False)
            verdict = {
                "mode": mode, "lab_id": lab_id,
                "build_phase": snap.get("phase"),
                "last_status": last_status,
                "statuses_seen": lab_statuses,
                "node_killed_by_test": killed,
                "restart_line_in_dashboard_log": restart_line_seen,
                "container_RestartCount": restart_count,
            }
            print("[test] verdict=" + json.dumps(verdict), flush=True)
            # RestartCount must be 0: the fix starts the dashboard inside the
            # container, not via Docker's restart policy. Without the kill
            # firing, this would pass by luck; require the restart-line too.
            ok = (
                snap.get("phase") == "succeeded"
                and last_status == "running"
                and killed
                and restart_line_seen
                and restart_count == 0
            )
        if not ok:
            _save_evidence(lab_id)
        return 0 if ok else 1
    finally:
        _api("DELETE", f"/labs/{lab_id}", timeout=180)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--mode", choices=("half-made", "crash", "both"), default="both",
    )
    args = ap.parse_args()

    rc = 0
    if args.mode in ("half-made", "both"):
        rc |= _run_case("half-made")
    if args.mode in ("crash", "both"):
        rc |= _run_case("crash")
    return rc


if __name__ == "__main__":
    sys.exit(main())
