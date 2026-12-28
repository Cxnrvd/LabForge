"""Run the Vulnerability Pack checks (verify/<host>.sh) inside a built lab's machines.

The scripts are written by the generators next to the Vagrantfile / compose file. Each check
is read-only (an HTTP request to localhost, a file or version check, a port probe); none of
them exploits anything. Results are kept in ``<workspace>/.labforge-verify.json`` so the
monitor can show them without re-running.
"""

from __future__ import annotations

import base64
import gzip
import json
import shlex
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labforge_schema import LabConfig

from labforge_core.packs.render import (
    check_levels,
    check_names,
    parse_verify_output,
    plan_topology,
    win_fact_checks,
)

RESULTS_FILE = ".labforge-verify.json"


def _run_docker(workspace: Path, host: str, script: str, timeout: int) -> subprocess.CompletedProcess[str]:
    from labforge_core.services import docker_runtime

    project = docker_runtime.read_project(workspace) or ""
    argv = ["docker", "compose", "-p", project, "exec", "-T", "-u", "0", host, "sh", "-s"]
    # Send bytes: in text mode Windows turns every "\n" into "\r\n", and the shell in the
    # container then trips over the carriage returns.
    raw = subprocess.run(argv, input=script.encode("utf-8"), cwd=str(workspace), capture_output=True,
                         timeout=timeout, check=False)
    return subprocess.CompletedProcess(
        raw.args, raw.returncode,
        raw.stdout.decode("utf-8", errors="replace"), raw.stderr.decode("utf-8", errors="replace"))


def _run_vm(workspace: Path, host: str, script: str, timeout: int) -> subprocess.CompletedProcess[str]:
    from labforge_core.services.build_runner import guest_exec

    # Packed, because the script travels on the command line: the ssh of Git for Windows cut a command
    # of 9,440 characters short, and the machine then got half a script.
    encoded = base64.b64encode(gzip.compress(script.encode(), mtime=0)).decode()
    return guest_exec(workspace, host, f"echo {encoded} | base64 -d | gzip -d | sudo sh", timeout=timeout)


def run_in_machine(workspace: Path, host: str, script: str, *, use_docker: bool,
                   timeout: int) -> subprocess.CompletedProcess[str]:
    """Run a POSIX sh script as root inside a lab machine (container exec or SSH)."""
    runner = _run_docker if use_docker else _run_vm
    return runner(workspace, host, script, timeout)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _run_win_fact_checks(workspace: Path, host: str, uses: list[Any], topology: LabConfig, timeout: int = 10) -> dict[str, Any]:
    """Read the Windows guest's report service (loopback) and judge each win_fact check."""
    from labforge_core.services import docker_runtime, windows_report
    from labforge_core.services.compose_generator import WINDOWS_REPORT_PORT

    node = next((n for n in topology.nodes if n.config.hostname == host), None)
    if node is None:
        return {"status": "error", "checks": [], "ran_at": _now(), "error": f"no node named {host}"}
    checks = win_fact_checks(node, topology, uses)
    if not checks:
        return {}
    port = docker_runtime.published_port(workspace, host, WINDOWS_REPORT_PORT)
    if port is None:
        return {"status": "error", "checks": [], "ran_at": _now(),
                "error": f"Report service for {host} is not published on loopback"}
    import urllib.error
    import urllib.request
    url = f"http://127.0.0.1:{port}/report"
    started = time.monotonic()
    ran_at = _now()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError) as exc:
        return {"status": "error", "checks": [], "ran_at": ran_at,
                "error": f"The Windows guest has not started its report service yet ({exc}). "
                         "On a fresh install this can take a long time."}
    report = windows_report.parse_report(body)
    if not report:
        return {"status": "error", "checks": [], "ran_at": ran_at, "error": "The report was not valid JSON"}
    took_ms = int((time.monotonic() - started) * 1000)
    out_checks: list[dict[str, Any]] = []
    for row in checks:
        out_checks.append(_judge_win_fact(row, report, ran_at))
    failed = any(c["status"] != "ok" for c in out_checks)
    return {"status": "failed" if failed else "ok", "checks": out_checks, "error": None,
            "ran_at": ran_at, "took_ms": took_ms}


def _judge_win_fact(row: dict[str, Any], report: dict[str, Any], ran_at: str) -> dict[str, Any]:
    """One check against the report; the answer stays small and easy to show."""
    import re

    fact = str(row.get("fact") or "")
    want = row.get("value")
    base: dict[str, Any] = {"pack": row["pack"], "check": row["check"], "tries": 1,
                            "took_ms": 0, "ran_at": ran_at}
    def ok(detail: str) -> dict[str, Any]:
        return {**base, "status": "ok", "detail": detail}
    def fail(detail: str) -> dict[str, Any]:
        return {**base, "status": "fail", "detail": detail}

    if fact == "build":
        got = int(report.get("build") or 0)
        want_int = int(want) if want is not None else None
        if want_int is not None and got != want_int:
            return fail(f"build {got} (wanted {want_int})")
        return ok(f"build {got}")
    if fact == "ubr_at_most":
        got = int(report.get("ubr") or 0)
        want_int = int(want) if want is not None else -1
        return ok(f"UBR {got}") if got <= want_int else fail(f"UBR {got} is past {want_int}")
    if fact == "hotfix_missing":
        kb = str(want or "").upper()
        return ok(f"{kb} not installed") if kb not in {str(h).upper() for h in report.get("hotfixes") or []} else fail(f"{kb} is installed")
    if fact == "hotfix_present":
        kb = str(want or "").upper()
        return ok(f"{kb} installed") if kb in {str(h).upper() for h in report.get("hotfixes") or []} else fail(f"{kb} not installed")
    if fact == "netlogon_not_enforced":
        # True iff the Netlogon full-secure-channel key is unset or explicitly 0. A missing
        # value is the pre-August-2020 default, which is the vulnerable state for CVE-2020-1472.
        got_raw = report.get("netlogon_full_secure_channel")
        not_enforced = (got_raw is None) or not bool(got_raw)
        return ok("Netlogon enforcement is off") if not_enforced else fail(
            "Netlogon enforcement is on (FullSecureChannelProtection = 1)")
    if fact in {"nla_enabled", "rdp_disabled", "rdp_port_listening", "netlogon_full_secure_channel"}:
        got_any = report.get(fact)
        if got_any is None:
            return fail(f"{fact}: not reported by the guest")
        want_b = bool(want) if want is not None else True
        return ok(f"{fact}={got_any}") if bool(got_any) == want_b else fail(f"{fact}={got_any}, wanted {want_b}")
    if fact == "product_regex":
        pattern = str(row.get("expect_regex") or want or "")
        product = str(report.get("product") or "")
        return ok(product) if pattern and re.search(pattern, product) else fail(f"product {product!r} did not match {pattern!r}")
    return fail(f"Unknown fact {fact!r}")


def run_verify(workspace: Path, *, use_docker: bool, hostnames: list[str] | None = None,
               only: tuple[str, str] | None = None, timeout: int = 240) -> dict[str, Any]:
    """Run the checks on all machines, on some, or (with ``only`` = (pack, check)) on one check.

    Each result carries when it ran, how long it took and how many tries a failure got. A run
    of part of the lab keeps the other results as they were.
    """
    verify_dir = workspace / "verify"
    hosts: dict[str, Any] = {}
    previous = read_verify(workspace) or {}
    prev_hosts: dict[str, Any] = dict(previous.get("hosts") or {})
    if hostnames:
        hosts.update({h: v for h, v in prev_hosts.items() if h not in hostnames})
    for path in sorted(verify_dir.glob("*.sh")) if verify_dir.is_dir() else []:
        host = path.stem
        if hostnames and host not in hostnames:
            continue
        script = path.read_text(encoding="utf-8")
        if only:
            script = f"LF_ONLY={shlex.quote(only[0] + chr(9) + only[1])}\nexport LF_ONLY\n{script}"
        started = time.monotonic()
        ran_at = _now()
        try:
            runner = _run_docker if use_docker else _run_vm
            proc = runner(workspace, host, script, timeout)
        except subprocess.TimeoutExpired:
            hosts[host] = {"status": "error", "checks": [], "ran_at": ran_at,
                           "error": f"checks did not finish within {timeout}s"}
            continue
        except OSError as exc:
            hosts[host] = {"status": "error", "checks": [], "ran_at": ran_at, "error": str(exc)}
            continue
        took_ms = int((time.monotonic() - started) * 1000)
        checks = parse_verify_output(proc.stdout or "")
        for c in checks:
            c["ran_at"] = ran_at
        if not checks:
            tail = ((proc.stderr or "") + (proc.stdout or "")).strip()[-400:]
            hosts[host] = {"status": "error", "checks": [], "ran_at": ran_at,
                           "error": tail or f"could not run checks (exit {proc.returncode})"}
            continue
        if only:
            # Replace just that check in the last results for this machine.
            old = [c for c in (prev_hosts.get(host) or {}).get("checks", [])
                   if (c["pack"], c["check"]) != only]
            checks = old + checks
        failed = any(c["status"] != "ok" for c in checks)
        hosts[host] = {"status": "failed" if failed else "ok", "checks": checks, "error": None,
                       "ran_at": ran_at, "took_ms": took_ms}
    # Windows nodes have no verify/*.sh; their win_fact checks are read over HTTP instead.
    if use_docker:
        topology = _load_topology(workspace)
        if topology is not None:
            plans = plan_topology(topology)
            for node in topology.nodes:
                host = node.config.hostname
                if hostnames and host not in hostnames:
                    continue
                plan = plans.get(node.id)
                if plan is None or not plan.uses:
                    continue
                row = _run_win_fact_checks(workspace, host, plan.uses, topology)
                if row:
                    hosts[host] = row
    result = {"ran_at": _now(), "hosts": hosts}
    (workspace / RESULTS_FILE).write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def _load_topology(workspace: Path) -> LabConfig | None:
    path = workspace / "topology.json"
    if not path.exists():
        return None
    try:
        return LabConfig.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def read_verify(workspace: Path) -> dict[str, Any] | None:
    path = workspace / RESULTS_FILE
    if not path.exists():
        return None
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def pack_summary(topology: LabConfig) -> dict[str, list[dict[str, Any]]]:
    """hostname -> the packs it runs, for the monitor (no params with secrets)."""
    out: dict[str, list[dict[str, Any]]] = {}
    plans = plan_topology(topology)
    for node in topology.nodes:
        plan = plans.get(node.id)
        if plan is None or not plan.uses:
            continue
        rows = []
        for use in plan.uses:
            spec = use.pack.spec
            secret = {k for k, v in spec.params.items() if v.type == "secret"}
            rows.append({
                "pack_id": spec.id,
                "title": spec.title,
                "kind": spec.kind,
                "fidelity": spec.fidelity,
                "cves": spec.cves,
                "source": use.source,
                "provided_by_role": use.satisfied_by_role,
                "params": {k: v for k, v in use.params.items() if k not in secret},
                "exposes": [e.model_dump() for e in spec.exposes],
                "telemetry": spec.telemetry,
                "notes": spec.notes,
                "checks": len(spec.verify),
                "check_names": check_names(node, topology, use),
            })
        out[node.config.hostname] = rows
    return out


def check_level_map(topology: LabConfig) -> dict[tuple[str, str], str]:
    """{(pack id, check name) -> proof level} for every pack check in the lab
    (C-b), so proof can grade each result by the evidence it earned."""
    levels: dict[tuple[str, str], str] = {}
    plans = plan_topology(topology)
    for node in topology.nodes:
        plan = plans.get(node.id)
        if plan is None or not plan.uses:
            continue
        for use in plan.uses:
            for name, level in check_levels(node, topology, use).items():
                levels[(use.pack.id, name)] = level
            # win_fact checks confirm a real OS fact (version-level evidence).
            for row in win_fact_checks(node, topology, [use]):
                levels[(str(row["pack"]), str(row["check"]))] = "version_confirmed"
    return levels


def machine_info(topology: LabConfig) -> dict[str, dict[str, Any]]:
    """hostname -> address and whether checks can run there (Windows machines report through evidence)."""
    from labforge_core.packs.render import is_windows_node

    return {
        n.config.hostname: {"ip": n.config.ip, "windows": is_windows_node(n)}
        for n in topology.nodes
    }
