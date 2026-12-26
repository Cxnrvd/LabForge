#!/usr/bin/env python3
"""Verify the Wazuh dashboard's half-made-index recovery (S61).

The real failure that ended Phantom "partial" twice on Windows: during the
dashboard's first start, if the indexer stalls while .kibana_1 is being
created, the dashboard logs "Creating index .kibana_1", the request times
out, the retry finds .kibana_1 there but no .kibana alias, and the dashboard
waits forever for "another instance" to finish.

docker_roles/wazuh-dashboard/entrypoint.sh now wraps the image's own
entrypoint: it watches for that half-made state and, if it persists, deletes
.kibana_1 and starts the dashboard again, logging
"[labforge] the first start left a half-made index".

This script reproduces the stall by pausing the wazuh-indexer container for
40 s as soon as the dashboard logs "Creating index .kibana_1", and asserts:

* the build ends with phase=succeeded and lab.status=running;
* the dashboard's logs include "[labforge] the first start left" (the
  recovery actually ran). Without this line the test passed by luck -- the
  pause missed the window -- so the case is forced to fail.
"""

from __future__ import annotations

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
TRIGGER_MARKER = "Creating index .kibana_1"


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


def _pause_on_trigger(lab_id: int, stop_event: threading.Event) -> dict:
    """Watch the dashboard logs; on the trigger line, pause the indexer 40 s."""
    result = {"triggered": False, "paused_at": None, "dashboard_name": None,
              "indexer_name": None, "err": None}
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
            if TRIGGER_MARKER in line:
                result["triggered"] = True
                result["paused_at"] = time.time()
                indexer = _find_container(lab_id, "wazuh-indexer")
                result["indexer_name"] = indexer
                if indexer:
                    subprocess.run(["docker", "pause", indexer], timeout=20)
                    print(f"[test] paused {indexer} for 40s", flush=True)
                    time.sleep(40)
                    subprocess.run(["docker", "unpause", indexer], timeout=20)
                    print(f"[test] unpaused {indexer}", flush=True)
                break
    finally:
        try:
            proc.terminate()
        except Exception:
            pass
    return result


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


def main() -> int:
    tpl = _template()
    body = {"topology": tpl["topology"] if "topology" in tpl else tpl}
    body["topology"] = dict(body["topology"])
    body["topology"]["name"] = "wazuh-recovery-ci"

    print(f"[test] starting build of {TEMPLATE_SLUG}", flush=True)
    r = _api("POST", "/labs/build", body)
    if "lab_id" not in r:
        print(f"[test] /labs/build failed: {r}", flush=True)
        return 2
    lab_id = r["lab_id"]
    print(f"[test] lab_id={lab_id}", flush=True)

    stop = threading.Event()
    watcher_result: dict = {}

    def watcher() -> None:
        watcher_result.update(_pause_on_trigger(lab_id, stop))

    t = threading.Thread(target=watcher, daemon=True)
    t.start()

    try:
        snap = _wait_terminal(lab_id)
        stop.set()
        t.join(timeout=15)

        hold_until = time.monotonic() + POST_BUILD_HOLD_SECONDS
        lab_statuses: list[str] = []
        while time.monotonic() < hold_until:
            listing = _api("GET", "/labs")
            labs = listing.get("labs", []) if isinstance(listing, dict) else []
            for lab in labs:
                if lab.get("id") == lab_id:
                    st = lab.get("status")
                    if st not in lab_statuses:
                        lab_statuses.append(st)
            time.sleep(2)

        logs = _dashboard_logs(lab_id)
        recovery_fired = RECOVERY_MARKER in logs
        trigger_seen = watcher_result.get("triggered", False)
        last_status = lab_statuses[-1] if lab_statuses else None

        verdict = {
            "lab_id": lab_id,
            "build_phase": snap.get("phase"),
            "last_status": last_status,
            "statuses_seen": lab_statuses,
            "trigger_seen_by_watcher": trigger_seen,
            "recovery_line_in_dashboard_log": recovery_fired,
            "dashboard": watcher_result.get("dashboard_name"),
            "indexer": watcher_result.get("indexer_name"),
        }
        print("[test] verdict=" + json.dumps(verdict), flush=True)

        ok = (
            snap.get("phase") == "succeeded"
            and last_status == "running"
            and recovery_fired
        )
        return 0 if ok else 1
    finally:
        _api("DELETE", f"/labs/{lab_id}", timeout=180)


if __name__ == "__main__":
    sys.exit(main())
