"""Lab lifecycle records + heartbeat ingest from the agent."""

from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import json
import logging
import os
import re
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi import Path as PathParam
from labforge_schema import LabConfig, Provider
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from labforge_core.api.rate_limit import limit, rate_limited
from labforge_core.api.security import require_agent_token, require_agent_token_ws
from labforge_core.models import Lab, LabHeartbeat, get_engine, get_session
from labforge_core.packs import PackError
from labforge_core.schemas.api import (
    ActivityEntry,
    BuildLogChunk,
    BuildPhases,
    BuildRequest,
    BuildResponse,
    BuildStatus,
    HeartbeatPayload,
    LabCreateRequest,
    LabSummary,
)
from labforge_core.services import (
    atomics,
    chaos,
    docker_runtime,
    evidence,
    evidence_store,
    faults,
    guide,
    hostenv,
    images,
    journal,
    limits,
    live_edit,
    machine_ops,
    pack_verify,
    plant,
    snapshot_diff,
    snapshots,
)
from labforge_core.services import (
    capture as capture_service,
)
from labforge_core.services import console as console_service
from labforge_core.services import lab_events as lab_events_service
from labforge_core.services import workspace as workspace_store
from labforge_core.services.build_runner import (
    ALL_WIFI_SCENARIOS,
    NODE_FILES,
    BuildPrereqError,
    DestroyFailed,
    HaltFailed,
    LabExistsError,
    NodeNotFound,
    SubnetConflictError,
    apply_wifi_scenario,
    destroy_lab,
    fetch_node_file,
    fetch_wazuh_password,
    halt_lab,
    node_log,
    parse_per_vm_phases,
    pause_lab,
    pause_node,
    read_build_status,
    read_log_chunk,
    resume_lab,
    start_build,
    start_node,
    stop_build,
    stop_node,
)
from labforge_core.services.compose_generator import endpoints_from_workspace
from labforge_core.services.lab_insights import activity as idle_activity
from labforge_core.services.live_bus import bus
from labforge_core.services.template_loader import TemplateNotFound, get_template

_LOGGER = logging.getLogger("labforge.labs")

router = APIRouter(prefix="/labs", tags=["labs"])
# Real ids are small positive integers; anything larger overflows SQLite and used to be a 500.
LabId = Annotated[int, PathParam(ge=1, le=2_147_483_647)]

_AUTH = [Depends(require_agent_token)]
# Lifecycle calls shell out to Docker or Vagrant, so a loop of them can pin the machine.
_BUILD_LIMIT = [*_AUTH, rate_limited("lab_build", capacity=6, per_seconds=60.0)]
_LIFECYCLE_LIMIT = [*_AUTH, rate_limited("lab_lifecycle", capacity=20, per_seconds=60.0)]


@router.get("", response_model=list[LabSummary])
def list_labs(
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[LabSummary]:
    """Most-recently-updated first; pagination caps the response so a long
    history doesn't blow out the dashboard's initial render."""
    rows = session.exec(
        select(Lab).order_by(Lab.updated_at.desc()).offset(offset).limit(limit)
    ).all()
    _reconcile_stale_statuses(session, rows)
    return [LabSummary.model_validate(r, from_attributes=True) for r in rows]


def _reconcile_stale_statuses(session: Session, rows: Sequence[Lab]) -> None:
    """Promote a lab out of "stopped" or "building" when its containers are actually running.

    A Windows guest install takes a long time, during which something earlier in the session
    may have set a stale status (an interrupted halt, a cancelled teardown); this makes /labs
    self-heal without waiting for the next /build/status poll.
    """
    from labforge_core.services.build_runner import _live_lab_status, reconcile_if_dead, runtime_of

    changed = False
    for lab in rows:
        if not lab.workspace_path or lab.status not in ("stopped", "building", "partial"):
            continue
        workspace = Path(lab.workspace_path)
        if not workspace.exists():
            continue

        # When the build hasn't finished yet, the build sentinels are the only
        # signal. A crashed or failed build must surface instead of sitting on
        # 'building' or 'unknown'; reconcile_if_dead synthesizes a sentinel for a
        # dead shim so that transition happens here, not only on /build/status.
        # reconcile_if_dead only reads sentinel files, so it runs no vagrant.
        build_done_status: str | None = None
        if lab.status == "building":
            snap = reconcile_if_dead(workspace)
            if snap["phase"] in ("failed", "aborted"):
                lab.status = "failed"
                lab.updated_at = datetime.now(UTC)
                session.add(lab)
                changed = True
                continue
            if snap["phase"] not in ("succeeded", "partial"):
                continue  # still building; nothing to reconcile yet
            # Build finished. A VM lab must still leave 'building' here; remember what
            # the build claimed so it does, without reading the live runtime below.
            build_done_status = "running" if snap["phase"] == "succeeded" else "partial"

        # A GET must never run `vagrant status`: it blocks for seconds per lab, and
        # the dashboard polls /labs every few seconds (retest item 3). So read the
        # live runtime only for Docker labs, where it is a quick `docker compose ps`.
        # runtime_of only inspects the workspace, so it starts no process. For a VM
        # lab the heartbeat and explicit per-node actions keep lab.status current;
        # here it moves only on the build sentinel (building -> running/partial).
        if runtime_of(workspace) == "docker":
            live = _live_lab_status(workspace)
            new_status = live if (live and live != "unknown") else build_done_status
        else:
            new_status = build_done_status
        if new_status and new_status != lab.status:
            lab.status = new_status
            lab.updated_at = datetime.now(UTC)
            session.add(lab)
            changed = True
    if changed:
        session.commit()


@router.post(
    "",
    response_model=LabSummary,
    status_code=status.HTTP_201_CREATED,
    dependencies=_AUTH,
)
def create_lab(
    payload: LabCreateRequest,
    session: Annotated[Session, Depends(get_session)],
) -> LabSummary:
    row = Lab(
        topology_slug=payload.topology_slug,
        name=payload.name,
        provider=payload.provider,
        status="pending",
        workspace_path=payload.workspace_path,
        created_at=datetime.now(UTC),
        updated_at=datetime.now(UTC),
    )
    session.add(row)
    session.commit()
    session.refresh(row)
    return LabSummary.model_validate(row, from_attributes=True)


@router.get("/{lab_id}", response_model=LabSummary)
def get_lab(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> LabSummary:
    row = session.get(Lab, lab_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    _reconcile_stale_statuses(session, [row])
    return LabSummary.model_validate(row, from_attributes=True)


@router.patch("/{lab_id}/status", response_model=LabSummary, dependencies=_AUTH)
def update_status(
    lab_id: LabId,
    new_status: str,
    session: Annotated[Session, Depends(get_session)],
) -> LabSummary:
    row = session.get(Lab, lab_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    row.status = new_status
    row.updated_at = datetime.now(UTC)
    session.add(row)
    session.commit()
    session.refresh(row)
    return LabSummary.model_validate(row, from_attributes=True)


@router.delete("/{lab_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=_LIFECYCLE_LIMIT)
def delete_lab(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
    force: Annotated[
        bool,
        Query(description="Remove the record even if the VMs/containers could not be torn down."),
    ] = False,
) -> None:
    """Destroy a lab: remove its VMs / containers, verify, then delete the record.

    Unlike a plain row delete this tears the infrastructure down first. If that
    fails the lab is kept (status ``destroy_failed``) and a 502 explains why, so
    nothing is orphaned silently. ``?force=true`` removes the record anyway.
    """
    row = session.get(Lab, lab_id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    try:
        destroy_lab(row, session, force=force)
    except DestroyFailed as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "detail": f"Could not tear lab {lab_id} down: {exc}. "
                "The lab was kept; fix the problem and retry, or force-delete the record.",
                "code": "destroy_failed",
            },
        ) from exc


# ---------------------------------------------------------------- heartbeat

@router.post("/{lab_id}/heartbeat", response_model=LabSummary, dependencies=_AUTH)
@limit("heartbeat", capacity=60, per_seconds=60.0)
async def post_heartbeat(
    request: Request,
    lab_id: LabId,
    payload: HeartbeatPayload,
    session: Annotated[Session, Depends(get_session)],
) -> LabSummary:
    """Agent posts this every ~10 s while a lab workspace is alive.

    Rate-limited to 60/min per IP — a runaway agent shouldn't be able to
    starve other tenants. The payload is persisted and also broadcast on
    the live bus so any WebSocket subscribers see it without polling.
    """
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )

    captured_at = payload.captured_at or datetime.now(UTC)
    serialized = payload.model_dump(mode="json")
    serialized["captured_at"] = captured_at.isoformat()
    hb = LabHeartbeat(
        lab_id=lab_id,
        captured_at=captured_at,
        payload_json=json.dumps(
            {k: v for k, v in serialized.items() if k != "captured_at"},
            separators=(",", ":"),
        ),
    )
    session.add(hb)

    # `pause_lab`/`resume_lab`/`halt_lab` set `lab.status` explicitly and bump
    # `updated_at` at the moment they act. The daemon they just told to stop
    # (or restart) can still have one heartbeat in flight sampled a moment
    # earlier, reporting the pre-transition state — most visibly, a sample
    # taken just before `vagrant suspend` finishes can still read "running"
    # and would otherwise stomp the "paused" this request just set. Give an
    # explicit transition a short grace window to win over a stale,
    # contradicting heartbeat instead of unconditionally overwriting it.
    def _aware(dt: datetime) -> datetime:
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)

    stale_grace = (
        lab.status in ("paused", "building")
        and payload.lab_status
        and payload.lab_status != lab.status
        and (_aware(captured_at) - _aware(lab.updated_at)).total_seconds() < 20
    )
    # A heartbeat whose lab_status is "unknown" (the field's default when the daemon has no
    # reading, e.g. docker not reachable, no containers yet) carries no information and used
    # to stomp a terminal 'failed' back to 'unknown' on the next poll. Treat "unknown" as
    # no-info. Same for the terminal 'failed' and 'destroy_failed' states: an explicit next
    # step (rebuild, delete) clears those, never a heartbeat.
    #
    # Partial is different. A build whose exit sentinel says 0 is a healthy lab; if the
    # agent later samples a brief outage (one VM briefly off) that transient "partial"
    # must be allowed to clear back to "running" when the agent sees everything up again.
    # Only hold partial over a heartbeat when the build itself did not succeed, so the
    # read_build_status result isn't silently overwritten on the next poll.
    try:
        build_snap = read_build_status(_resolve_workspace(lab))
        build_succeeded = build_snap.get("phase") == "succeeded"
    except Exception:
        build_succeeded = False
    partial_to_running_allowed = (
        lab.status == "partial"
        and payload.lab_status == "running"
        and build_succeeded
    )
    heartbeat_downgrade = (
        lab.status in ("failed", "partial", "destroy_failed")
        and payload.lab_status
        and payload.lab_status in ("unknown", "building", "stopped", "running")
        and not partial_to_running_allowed
    )
    uninformative = payload.lab_status == "unknown"
    if not stale_grace and not heartbeat_downgrade and not uninformative:
        lab.status = payload.lab_status or lab.status
        lab.updated_at = captured_at
    session.add(lab)
    session.commit()
    session.refresh(lab)

    # Best-effort broadcast — broker errors must not fail the ingest path.
    try:
        await bus.publish(lab_id, {"type": "heartbeat", "data": serialized})
    except Exception as exc:
        _LOGGER.warning("bus_publish_failed", extra={"lab_id": lab_id, "error": str(exc)})

    return LabSummary.model_validate(lab, from_attributes=True)


@router.get("/{lab_id}/heartbeat", response_model=HeartbeatPayload)
def latest_heartbeat(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> HeartbeatPayload:
    row = session.exec(
        select(LabHeartbeat)
        .where(LabHeartbeat.lab_id == lab_id)
        .order_by(LabHeartbeat.captured_at.desc())
    ).first()
    if row is None:
        # Empty heartbeat — dashboard can render "no telemetry yet".
        return HeartbeatPayload(lab_status="unknown", vms=[], log_tail=[])
    data = json.loads(row.payload_json)
    data["captured_at"] = row.captured_at
    return HeartbeatPayload.model_validate(data)


_TRANSIENT_PROBE_RE = re.compile(
    r"(Connection refused|connect: Connection refused|curl:\s*\(7\)|wget:\s*unable to connect"
    r"|ssh:\s*connect to host .* port \d+: Connection refused|No route to host"
    r"|dial tcp .*: connect: connection refused|Could not resolve host"
    r"|Temporary failure in name resolution|handshake failed|context deadline exceeded"
    r"|retry \d+/\d+|waiting for \S+ to become ready)",
    re.IGNORECASE,
)


def _fold_transient_probes(lines: list[str]) -> list[str]:
    """Collapse runs of early-boot probe failures into a single marker line.

    The lab log is a stitched tail of heartbeats whose log_tail is written by a
    healthcheck probe loop on the daemon side. Before a service binds its port, the
    probe fails on every tick and fills the Monitor view with 'Connection refused'
    / 'curl: (7)' / 'ssh: connect to host X port 22: Connection refused'. Fold a
    consecutive run of those into one line so the real events stay readable.
    """
    out: list[str] = []
    run: list[str] = []

    def flush() -> None:
        if not run:
            return
        if len(run) <= 2:
            out.extend(run)
        else:
            out.append(run[0])
            out.append(f"... folded {len(run) - 2} probe lines (same pattern)")
            out.append(run[-1])
        run.clear()

    for ln in lines:
        if _TRANSIENT_PROBE_RE.search(ln):
            run.append(ln)
            continue
        flush()
        out.append(ln)
    flush()
    return out


@router.get("/{lab_id}/log", response_model=list[str])
def lab_log(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
    lines: int = Query(default=200, ge=1, le=2000),
) -> list[str]:
    """Concatenate `log_tail` from the last few heartbeats so the dashboard
    can show a rolling tail. Newest entry last. Transient early-boot probe
    failures are folded to one marker line per run."""
    rows = session.exec(
        select(LabHeartbeat)
        .where(LabHeartbeat.lab_id == lab_id)
        .order_by(LabHeartbeat.captured_at.desc())
        .limit(20)
    ).all()
    rows.reverse()  # oldest → newest
    out: list[str] = []
    seen: set[str] = set()
    for row in rows:
        payload = json.loads(row.payload_json)
        for line in payload.get("log_tail") or []:
            if line in seen:
                continue
            seen.add(line)
            out.append(line)
    return _fold_transient_probes(out)[-lines:]


def _lookup_lab(lab_id: int) -> Lab:
    """Fetch a Lab row through a short-lived session that releases its pooled
    connection immediately, instead of one held open (via ``Depends(get_session)``)
    for the full duration of a slow ``vagrant ssh`` call below. Holding a pool
    connection across a 60-90s subprocess starves the shared pool (5 + 10
    overflow) and cascades into unrelated endpoints failing with
    ``QueuePool ... timed out`` once a couple of these stack up against an
    unreachable VM."""
    with Session(get_engine()) as session:
        lab = session.get(Lab, lab_id)
        if lab is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab not found")
        _reconcile_stale_statuses(session, [lab])
        session.expunge(lab)
        return lab


@router.get("/{lab_id}/node-log/{hostname}", response_model=list[str])
def node_log_endpoint(
    lab_id: LabId,
    hostname: str,
    service: str = Query(default="hostapd"),
    lines: int = Query(default=100, ge=1, le=500),
) -> list[str]:
    """Best-effort live tail of a service's journal inside one guest VM —
    used by the webinar dashboard to show hostapd's own log (association,
    deauth, EAPOL activity) without wiring up a real SIEM query. Never
    errors the request; a VM that isn't reachable yet just comes back as a
    single explanatory line."""
    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    out, err = node_log(workspace, hostname, lab.provider == "docker", service, lines)
    return out if err is None else [f"[{err}]"]


@router.get("/{lab_id}/wazuh-password/{hostname}")
def wazuh_password_endpoint(lab_id: LabId, hostname: str) -> dict[str, object]:
    """Read the Wazuh dashboard admin password straight off the manager VM.

    Deliberately not a log lookup: the install step that generates this
    password only ever runs once, on the VM's first `vagrant up` — asking
    a user to go find that line in build.log breaks the moment the lab is
    resumed/rebuilt after it already scrolled past, or the log itself was
    rotated. This re-reads the fixed file the wazuh-manager role drops on
    disk, live, every time it's called, so the UI's AccessPanel can just
    offer a button instead of a "search the log" instruction that cannot
    be guaranteed to work.
    """
    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    password, err = fetch_wazuh_password(workspace, hostname, lab.provider == "docker")
    return {"ok": password is not None, "password": password, "error": err}


@router.get("/{lab_id}/packs")
def lab_packs_endpoint(lab_id: LabId) -> dict[str, object]:
    """The Vulnerability Packs each machine runs, and the last check results."""
    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    topology_file = workspace / "topology.json"
    packs: dict[str, object] = {}
    machines: dict[str, object] = {}
    if topology_file.exists():
        try:
            topology = LabConfig.model_validate_json(topology_file.read_text(encoding="utf-8"))
            packs = dict(pack_verify.pack_summary(topology))
            machines = dict(pack_verify.machine_info(topology))
        except (OSError, ValueError, PackError) as exc:
            _LOGGER.warning("lab_pack_summary_failed lab=%s %s", lab_id, exc)
    return {"packs": packs, "machines": machines, "verify": pack_verify.read_verify(workspace)}


@router.post("/{lab_id}/verify", dependencies=_LIFECYCLE_LIMIT)
def lab_verify_endpoint(
    lab_id: LabId,
    hostname: Annotated[list[str] | None, Query()] = None,
    pack: Annotated[str | None, Query(max_length=64)] = None,
    check: Annotated[str | None, Query(max_length=300)] = None,
) -> dict[str, object]:
    """Run the pack checks inside the lab's machines now (all, or the hostnames given).

    Read-only checks: each proves a pack's state (version, config, listening port) without
    exploiting anything. Takes up to a few minutes on a large lab.
    """
    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    if lab.status not in ("running", "partial"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": f"Lab is {lab.status}; start it before running checks", "code": "lab_not_running"},
        )
    only = (pack, check) if pack and check and hostname and len(hostname) == 1 else None
    return pack_verify.run_verify(workspace, use_docker=lab.provider == "docker", hostnames=hostname, only=only)


@router.post("/{lab_id}/snapshot", dependencies=_LIFECYCLE_LIMIT)
def lab_snapshot(
    lab_id: LabId,
    label: Annotated[str, Query(min_length=1, max_length=40)] = "stage",
) -> dict[str, object]:
    """Snapshot every running container of this lab as a labforge-snap/* docker image.

    Pass label=stage-3 (or anything alphanumeric with -/./_) to tag the snapshots. Returns
    the list of snapshots taken and any per-service errors. Docker labs only; a VM lab
    gets a 409.
    """
    lab = _lookup_lab(lab_id)
    if lab.provider != "docker":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": "Snapshots are docker-only for now; VM snapshots coming next.", "code": "vm_snapshot_todo"},
        )
    workspace = _resolve_workspace(lab)
    return docker_runtime.snapshot_lab(workspace, label)


def _closed_ports_only(verify: dict[str, object]) -> bool:
    """True when the only failed checks are ports that are not listening yet."""
    hosts = verify.get("hosts", {}) if isinstance(verify, dict) else {}
    bad = [c for h in hosts.values() for c in (h.get("checks") or []) if c.get("status") != "ok"]
    return bool(bad) and all("closed" in str(c.get("detail", "")) for c in bad)


@router.post("/{lab_id}/proof", dependencies=_LIFECYCLE_LIMIT)
def lab_proof(lab_id: LabId) -> dict[str, object]:
    """Run every pack check, then give one answer: is this lab really what was asked for?"""
    from labforge_core.services import lab_health, proof

    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    if lab.status not in ("running", "partial"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": f"Lab is {lab.status}; start it before proving it", "code": "lab_not_running"},
        )
    use_docker = lab.provider == "docker"
    verify = pack_verify.run_verify(workspace, use_docker=use_docker)
    # A service can need a quarter of a minute to start (Java ones under emulation), so a port that is
    # not open yet is given a few more chances before the lab is called not proven.
    for _ in range(3):
        if not _closed_ports_only(verify):
            break
        time.sleep(10)
        verify = pack_verify.run_verify(workspace, use_docker=use_docker)
    health = lab_health.detail(workspace) if use_docker and docker_runtime.is_docker_workspace(workspace) else None
    packs: dict[str, list[dict[str, object]]] = {}
    levels: dict[tuple[str, str], str] | None = None
    topology_file = workspace / "topology.json"
    if topology_file.exists():
        try:
            topo = LabConfig.model_validate_json(topology_file.read_text(encoding="utf-8"))
            packs = dict(pack_verify.pack_summary(topo))
            levels = pack_verify.check_level_map(topo)
        except (OSError, ValueError, PackError) as exc:
            _LOGGER.warning("lab_proof_pack_summary_failed lab=%s %s", lab_id, exc)
    agents: list[dict[str, object]] = []
    if use_docker:
        agents = atomics.siem_agents(workspace)  # type: ignore[assignment]
        # An agent that has just enrolled shows as "disconnected" until its connection to the manager
        # is back, which takes seconds. One that is really down is still down after these tries.
        for _ in range(3):
            if all(str(a.get("status", "")) == "active" for a in agents):
                break
            time.sleep(10)
            agents = atomics.siem_agents(workspace)  # type: ignore[assignment]
    return proof.build(health=health, verify=verify, packs=packs, agents=agents, levels=levels)  # type: ignore[arg-type]


@router.post("/{lab_id}/wifi-scenario/{hostname}", dependencies=_LIFECYCLE_LIMIT)
def wifi_scenario_endpoint(
    lab_id: LabId,
    hostname: str,
    scenario: str = Query(description=f"One of: {', '.join(sorted(ALL_WIFI_SCENARIOS))}"),
) -> dict[str, object]:
    """Switch a hostapd node to a named demo scenario (open/wep/wpa2/wpa3) and
    restart hostapd — the webinar dashboard's segment switcher. Returns
    ``{ok, message}`` with a 200 either way; the caller checks ``ok``, since
    a VM that isn't reachable is an expected, recoverable state here, not a
    server error."""
    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    ok, message = apply_wifi_scenario(workspace, hostname, lab.provider == "docker", scenario)
    return {"ok": ok, "message": message}


@router.get("/{lab_id}/node-file/{hostname}")
def node_file_endpoint(
    lab_id: LabId,
    hostname: str,
    file: str = Query(description=f"One of: {', '.join(sorted(NODE_FILES))}"),
) -> Response:
    """Download one allowlisted file out of a guest VM — today, the hostapd
    role's rolling capture.pcap, so a webinar segment's traffic can be
    reviewed after the fact instead of only watched scroll by in the log."""
    if file not in NODE_FILES:
        raise HTTPException(status_code=400, detail=f"Unknown file {file!r}")
    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    data, err = fetch_node_file(workspace, hostname, lab.provider == "docker", NODE_FILES[file])
    if err is not None:
        raise HTTPException(status_code=502, detail=err)
    return Response(
        content=data,
        media_type="application/vnd.tcpdump.pcap",
        headers={"Content-Disposition": f'attachment; filename="{hostname}-{file}"'},
    )


# ---------------------------------------------------------------- build

@router.post(
    "/build",
    response_model=BuildResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=_BUILD_LIMIT,
)
def trigger_build(
    payload: BuildRequest,
    session: Annotated[Session, Depends(get_session)],
) -> BuildResponse:
    """Generate a workspace + run `vagrant up` in the background.

    Returns immediately with a lab id the UI can poll
    (``GET /labs/{id}/build/log`` and ``/build/status``).
    """
    from labforge_core.services import lab_gateway

    own = payload.own_machine is not None and payload.own_machine.enabled
    built = lab_gateway.replace_attacker(payload.topology) if own else payload.topology
    over = limits.check_launch(session, built, replacing=payload.replace)
    if over:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": f"This would go over a limit set in Settings, Limits. {over}", "code": "over_limit"},
        )
    try:
        lab, workspace = start_build(
            payload.topology,
            session,
            replace=payload.replace,
            publish=payload.publish,
            own_machine=payload.own_machine,
        )
    except BuildPrereqError as exc:
        raise HTTPException(
            status_code=status.HTTP_412_PRECONDITION_FAILED,
            detail={"detail": str(exc), "code": exc.code},
        ) from exc
    except LabExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": str(exc), "code": "lab_exists", "lab_ids": exc.lab_ids},
        ) from exc
    except SubnetConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": str(exc), "code": "subnet_conflict"},
        ) from exc
    except DestroyFailed as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail={
                "detail": f"Could not replace the existing lab: {exc}",
                "code": "destroy_failed",
            },
        ) from exc
    except PackError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"detail": str(exc), "code": "pack_error"},
        ) from exc
    pid_file = workspace / ".build.pid"
    pid = int(pid_file.read_text().strip()) if pid_file.exists() else None
    return BuildResponse(
        lab_id=lab.id or 0,
        workspace_path=str(workspace),
        pid=pid,
    )


def _resolve_workspace(lab: Lab) -> Path:
    if not lab.workspace_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "Lab has no workspace recorded", "code": "no_workspace"},
        )
    return Path(lab.workspace_path)


@router.get("/{lab_id}/build/log", response_model=BuildLogChunk)
def build_log(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
    since: int = Query(default=0, ge=0),
) -> BuildLogChunk:
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    workspace = _resolve_workspace(lab)
    chunk = read_log_chunk(workspace, since=since)
    return BuildLogChunk(**chunk)


_PREPARE_LIMIT = timedelta(minutes=10)
"""Writing a lab's files takes seconds. A lab with no build after this long never got one."""


def _waited_too_long(lab: Lab) -> bool:
    since = lab.updated_at if lab.updated_at.tzinfo else lab.updated_at.replace(tzinfo=UTC)
    return datetime.now(UTC) - since > _PREPARE_LIMIT


@router.get("/{lab_id}/build/status", response_model=BuildStatus)
def build_status(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> BuildStatus:
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    workspace = _resolve_workspace(lab)
    from labforge_core.services.build_runner import (
        _live_lab_status,
        reconcile_if_dead,
        runtime_of,
    )

    # If the lab says it is building but the shim has died without writing an exit
    # sentinel, synthesize one here so the status moves off 'building' instead of sitting
    # on an eternal 'running' or 'unknown' until the next API restart's orphan sweep.
    snap = reconcile_if_dead(workspace) if lab.status == "building" else read_build_status(workspace)
    # Reflect terminal state into the persisted lab status the dashboard
    # already shows on /labs.
    #   succeeded → running       (everything came up clean)
    #   partial   → partial       (build exited non-zero but at least one
    #                              VM is alive — common when one VM's SSH
    #                              hand-shake times out but the others
    #                              are reachable; user can still poke
    #                              the live ones)
    #   failed    → failed        (build exited non-zero AND no VMs alive)
    #   aborted   → failed        (treated as a hard stop for the lab row)
    new_status: str | None = None
    if snap["phase"] == "succeeded" and lab.status in ("building", "partial", "failed"):
        # The build sentinel said succeeded. Don't take that as "running"
        # on its own: a container can exit at once and leave the build
        # happy. Ask the real runtime.
        #   Docker: `docker compose ps` reads in milliseconds.
        #   VM:     the heartbeat is the only cheap source; promote only
        #           when its latest payload agrees. Without a heartbeat
        #           yet, leave the status where it is.
        if runtime_of(workspace) == "docker":
            live = _live_lab_status(workspace)
            new_status = live if live else None
        else:
            hb = session.exec(
                select(LabHeartbeat)
                .where(LabHeartbeat.lab_id == lab.id)
                .order_by(LabHeartbeat.captured_at.desc())
            ).first()
            if hb is not None:
                hb_status = json.loads(hb.payload_json).get("lab_status")
                if hb_status == "running":
                    new_status = "running"
        if new_status is None and lab.status == "building":
            # No live answer yet: a succeeded build still has to move off
            # "building", or /labs sits on it forever.
            new_status = "partial"
    elif snap["phase"] == "partial" and lab.status in ("building", "failed"):
        # Allow promotion FROM failed too — a prior status poll may have
        # written `failed` before all VMs finished hand-shake.
        new_status = "partial"
    elif snap["phase"] in ("failed", "aborted") and lab.status in ("building", "partial", "running"):
        # Promote FROM partial/running too: an image-pull failure for one service can leave
        # earlier ones running, which otherwise kept the lab stuck on partial or running
        # even after the build exited non-zero.
        new_status = "failed"
    elif snap["phase"] == "unknown" and lab.status == "building" and _waited_too_long(lab):
        # No pid file, no exit sentinel: the shim never got as far as writing either (a
        # broken workspace, a host restart between the build dispatch and the shim start).
        # The lab is not actually building, so surface it as failed instead of leaving it
        # stuck on 'building' until the next API restart's orphan sweep. A new lab looks the
        # same for the moments in which its files are written, so that gets its time first.
        new_status = "failed"
    if new_status is not None and new_status != lab.status:
        lab.status = new_status
        lab.updated_at = datetime.now(UTC)
        session.add(lab)
        session.commit()
    return BuildStatus(**snap)


@router.get("/{lab_id}/build/phases", response_model=BuildPhases)
def build_phases(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> BuildPhases:
    """Per-VM phase snapshot driven by parsing ``build.log``.

    The /monitor topology view polls this every few seconds to colour
    each node's status ring. Cheap regex scan — see
    ``services.build_runner.parse_per_vm_phases`` for the markers.
    """
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    workspace = _resolve_workspace(lab)
    per_vm = parse_per_vm_phases(workspace)
    snap = read_build_status(workspace)
    if snap.get("phase") == "succeeded":
        # Log parsing can leave a late machine at "provisioning"; a succeeded build means all are up.
        per_vm = dict.fromkeys(per_vm, "ready")
    return BuildPhases(per_vm=per_vm, overall=snap.get("phase", "unknown"))


@router.get("/{lab_id}/gateway")
def lab_gateway_info(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, object]:
    """How to connect your own machine to this lab, or 404 when a Docker lab was launched without a gateway."""
    from labforge_core.services import lab_gateway

    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    workspace = _resolve_workspace(lab)
    info = lab_gateway.connect_info(workspace) if lab.provider == "docker" else lab_gateway.vm_connect_info(workspace)
    if info is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "This lab was launched without a gateway for your own machine", "code": "no_gateway"},
        )
    return info


@router.get("/{lab_id}/gateway/key", dependencies=_AUTH)
def lab_gateway_key(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """The private key LabForge made for the gateway (only when you did not paste your own public key)."""
    from labforge_core.services import lab_gateway

    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    path = lab_gateway.key_path(_resolve_workspace(lab))
    if not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "No key was made for this lab. You gave your own public key, so use your own private key.", "code": "no_key"},
        )
    return Response(
        path.read_bytes(),
        media_type="text/plain",
        headers={"Content-Disposition": 'attachment; filename="labforge_gateway_key"', "Cache-Control": "no-store"},
    )


@router.get("/{lab_id}/gateway/checks", dependencies=_AUTH)
def lab_own_machine_checks(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> Response:
    """The checks a VM lab launched without its attacker leaves to your own machine, as a script."""
    from labforge_core.services import lab_gateway

    lab = session.get(Lab, lab_id)
    path = _resolve_workspace(lab) / lab_gateway.CHECKS_FILE if lab is not None else None
    if path is None or not path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": "This lab has no checks for your own machine", "code": "no_checks"},
        )
    return Response(
        path.read_bytes(),
        media_type="text/plain",
        headers={"Content-Disposition": 'attachment; filename="labforge-checks.sh"', "Cache-Control": "no-store"},
    )


@router.get("/{lab_id}/health-detail")
def lab_health_detail(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, object]:
    """Which container is ready, still starting or stuck, and how long a slow role usually takes."""
    from labforge_core.services import lab_health

    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    workspace = _resolve_workspace(lab)
    if not docker_runtime.is_docker_workspace(workspace):
        return {"kind": "vm", "services": [], "counts": {}}
    return {"kind": "docker", **lab_health.detail(workspace)}


@router.get("/{lab_id}/topology", response_model=LabConfig)
def get_lab_topology(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> LabConfig:
    """Return the topology JSON that was frozen into the workspace.

    The build runner writes ``topology.json`` into the workspace dir at
    build time. Serving it back here lets the live-topology view on
    /monitor render the same canvas the user designed, without needing
    a separate persisted-topology slug.
    """
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    workspace = _resolve_workspace(lab)
    topology_file = workspace / "topology.json"
    if not topology_file.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "detail": f"Lab {lab_id} has no topology.json in its workspace",
                "code": "no_topology",
            },
        )
    try:
        return LabConfig.model_validate_json(topology_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"detail": f"Could not parse topology.json: {exc}", "code": "bad_topology"},
        ) from exc


@router.post(
    "/{lab_id}/build/stop",
    response_model=BuildStatus,
    dependencies=_LIFECYCLE_LIMIT,
)
def stop_lab_build(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> BuildStatus:
    """User-initiated abort of an in-flight build.

    Idempotent: calling this on an already-terminal build returns the
    current phase without re-signalling anything.
    """
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    workspace = _resolve_workspace(lab)
    result = stop_build(workspace)
    if result["phase"] == "aborted" and lab.status == "building":
        lab.status = "failed"
        lab.updated_at = datetime.now(UTC)
        session.add(lab)
        session.commit()
    return BuildStatus(**read_build_status(workspace))


@router.post("/{lab_id}/halt", response_model=LabSummary, dependencies=_LIFECYCLE_LIMIT)
def halt_lab_route(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> LabSummary:
    """Stop a lab's containers/VMs and keep its data, network and workspace.

    Docker: ``compose stop``. Vagrant: ``vagrant halt`` (full poweroff —
    for a faster round-trip, use POST /{lab_id}/pause instead)."""
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    try:
        halt_lab(lab, session)
    except HaltFailed as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": str(exc), "code": "halt_failed"},
        ) from exc
    session.refresh(lab)
    return LabSummary.model_validate(lab, from_attributes=True)


@router.post("/{lab_id}/pause", response_model=LabSummary, dependencies=_LIFECYCLE_LIMIT)
def pause_lab_route(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> LabSummary:
    """Pause a running lab without tearing it down — available for every
    runtime. Vagrant: ``vagrant suspend`` (RAM state saved to disk, VM
    powered off). Docker: ``docker compose pause`` (containers frozen via
    the cgroup freezer, stay resident in memory). Either way, POST
    /{lab_id}/resume afterward is faster than Stop + Start."""
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    try:
        pause_lab(lab, session)
    except HaltFailed as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": str(exc), "code": "pause_failed"},
        ) from exc
    session.refresh(lab)
    return LabSummary.model_validate(lab, from_attributes=True)


@router.post("/{lab_id}/resume", response_model=LabSummary, dependencies=_BUILD_LIMIT)
def resume_lab_route(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> LabSummary:
    """Start a stopped or paused lab again. Progress shows up in /build/status and /build/log."""
    return _start_again(lab_id, session, code="resume_failed")


@router.post("/{lab_id}/rebuild", response_model=LabSummary, dependencies=_BUILD_LIMIT)
def rebuild_lab_route(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
    hostname: str | None = None,
) -> LabSummary:
    """Run the setup again on every machine, or only on ``hostname``, and create what is missing.

    Works in the background like a build. Progress shows up in /build/status and /build/log."""
    return _start_again(lab_id, session, code="rebuild_failed", rebuild=True, only=hostname)


def _start_again(
    lab_id: int, session: Session, *, code: str, rebuild: bool = False, only: str | None = None,
) -> LabSummary:
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    try:
        resume_lab(lab, session, rebuild=rebuild, only=only)
    except BuildPrereqError as exc:
        raise HTTPException(
            status_code=status.HTTP_412_PRECONDITION_FAILED,
            detail={"detail": str(exc), "code": exc.code},
        ) from exc
    except NodeNotFound as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": str(exc), "code": "not_found"},
        ) from exc
    except HaltFailed as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"detail": str(exc), "code": code},
        ) from exc
    session.refresh(lab)
    return LabSummary.model_validate(lab, from_attributes=True)


def _node_action_error(exc: Exception, code: str) -> HTTPException:
    if isinstance(exc, NodeNotFound):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": str(exc), "code": "node_not_found"},
        )
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={"detail": str(exc), "code": code},
    )


@router.post("/{lab_id}/nodes/{hostname}/stop", dependencies=_LIFECYCLE_LIMIT)
def stop_node_route(
    lab_id: LabId,
    hostname: str,
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, str]:
    """Power off one VM (``vagrant halt <hostname>``), leaving the rest of the lab running."""
    lab = _lookup_lab(lab_id)
    try:
        stop_node(lab, session, hostname)
    except (HaltFailed, NodeNotFound) as exc:
        raise _node_action_error(exc, "node_stop_failed") from exc
    return {"hostname": hostname, "action": "stop"}


@router.post("/{lab_id}/nodes/{hostname}/pause", dependencies=_LIFECYCLE_LIMIT)
def pause_node_route(
    lab_id: LabId,
    hostname: str,
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, str]:
    """Suspend one VM (``vagrant suspend <hostname>``), leaving the rest of the lab running."""
    lab = _lookup_lab(lab_id)
    try:
        pause_node(lab, session, hostname)
    except (HaltFailed, NodeNotFound) as exc:
        raise _node_action_error(exc, "node_pause_failed") from exc
    return {"hostname": hostname, "action": "pause"}


@router.post("/{lab_id}/nodes/{hostname}/start", dependencies=_BUILD_LIMIT)
def start_node_route(
    lab_id: LabId,
    hostname: str,
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, str]:
    """Bring one VM up (``vagrant up <hostname>``) from halted, suspended, or
    an externally-killed state — the same verb covers all three."""
    lab = _lookup_lab(lab_id)
    try:
        start_node(lab, session, hostname)
    except (HaltFailed, NodeNotFound) as exc:
        raise _node_action_error(exc, "node_start_failed") from exc
    return {"hostname": hostname, "action": "start"}


@router.post("/{lab_id}/nodes/{hostname}/resume", dependencies=_BUILD_LIMIT)
def resume_node_route(
    lab_id: LabId,
    hostname: str,
    session: Annotated[Session, Depends(get_session)],
) -> dict[str, str]:
    """Alias of start for a suspended VM — ``vagrant up <hostname>`` is the
    right verb either way, kept as a separate route so the UI can show a
    Resume label instead of Start when the VM is suspended rather than off."""
    lab = _lookup_lab(lab_id)
    try:
        start_node(lab, session, hostname)
    except (HaltFailed, NodeNotFound) as exc:
        raise _node_action_error(exc, "node_resume_failed") from exc
    return {"hostname": hostname, "action": "resume"}


class FileDrop(BaseModel):
    directory: str = Field(default="/tmp", max_length=400)
    name: str = Field(min_length=1, max_length=200)
    # The file, base64 encoded. Small files only (see machine_ops.MAX_UPLOAD_BYTES).
    content_base64: str = Field(max_length=800_000)


def _machine_op(
    lab_id: int,
    hostname: str,
    work: Callable[[Path, bool], object],
    states: tuple[str, ...] = ("running", "partial"),
) -> object:
    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    if lab.status not in states:
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail={"detail": f"Lab is {lab.status}; start it first", "code": "lab_not_running"})
    try:
        return work(workspace, lab.provider == "docker")
    except machine_ops.MachineOpError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"detail": str(exc), "code": "machine_op_failed"}) from exc


@router.post("/{lab_id}/nodes/{hostname}/restart", dependencies=_LIFECYCLE_LIMIT)
def restart_node_route(lab_id: LabId, hostname: str) -> dict[str, str]:
    """Restart one machine, leaving the rest of the lab running."""
    _machine_op(lab_id, hostname, lambda ws, d: machine_ops.restart(ws, hostname, use_docker=d))
    return {"hostname": hostname, "action": "restart"}


@router.post("/{lab_id}/nodes/{hostname}/reprovision", dependencies=_BUILD_LIMIT)
def reprovision_node_route(lab_id: LabId, hostname: str) -> dict[str, str]:
    """Run one machine's setup again from the files already in the lab's workspace."""
    _machine_op(lab_id, hostname, lambda ws, d: machine_ops.reprovision(ws, hostname, use_docker=d), ("running", "partial", "failed"))
    return {"hostname": hostname, "action": "reprovision"}


@router.get("/{lab_id}/nodes/{hostname}/processes", dependencies=_AUTH)
def processes_route(lab_id: LabId, hostname: str) -> dict[str, object]:
    """Running processes on one machine, busiest first."""
    rows = _machine_op(lab_id, hostname, lambda ws, d: evidence.processes(ws, hostname, use_docker=d))
    return {"hostname": hostname, "processes": rows}


@router.get("/{lab_id}/nodes/{hostname}/triage", dependencies=_AUTH)
def triage_route(lab_id: LabId, hostname: str) -> Response:
    """A first-look evidence bundle (.tar.gz) from one machine."""
    data = _machine_op(lab_id, hostname, lambda ws, d: evidence.triage(ws, hostname, use_docker=d))
    assert isinstance(data, bytes)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", hostname)
    return Response(content=data, media_type="application/gzip",
                    headers={"Content-Disposition": f'attachment; filename="triage-{safe}.tar.gz"'})


def _op_error(exc: machine_ops.MachineOpError) -> HTTPException:
    return HTTPException(status.HTTP_409_CONFLICT, detail={"detail": str(exc), "code": "machine_op_failed"})


class RunCommand(BaseModel):
    command: str = Field(min_length=1, max_length=2000)


@router.post("/{lab_id}/nodes/{hostname}/run", dependencies=_LIFECYCLE_LIMIT)
def run_command_route(lab_id: LabId, hostname: str, body: RunCommand) -> object:
    """Run one command on a machine and return its output."""
    return _machine_op(lab_id, hostname, lambda ws, d: machine_ops.run_command(ws, hostname, body.command, use_docker=d))


class CaptureRequest(BaseModel):
    filter: str = Field(default="", max_length=200)
    seconds: int = Field(default=10, ge=1, le=60)
    peer: str | None = Field(default=None, max_length=63)


@router.post("/{lab_id}/nodes/{hostname}/capture", dependencies=_BUILD_LIMIT)
def capture_route(lab_id: LabId, hostname: str, body: CaptureRequest) -> object:
    """Capture packets on a machine for a few seconds and keep the pcap as evidence."""
    return _machine_op(lab_id, hostname, lambda ws, d: capture_service.capture(ws, hostname, body.filter, body.seconds, use_docker=d, peer=body.peer))


class GuideStep(BaseModel):
    done: bool = True


@router.get("/{lab_id}/guide", dependencies=_AUTH)
def get_guide_route(lab_id: LabId) -> dict[str, object]:
    """The lab's guided walkthrough, or ``guide: null`` when it has none."""
    return {"guide": guide.load(_resolve_workspace(_lookup_lab(lab_id)))}


@router.put("/{lab_id}/guide/{step_id}", dependencies=_LIFECYCLE_LIMIT)
def mark_guide_step_route(lab_id: LabId, step_id: str, body: GuideStep) -> dict[str, object]:
    done = guide.set_done(_resolve_workspace(_lookup_lab(lab_id)), step_id, body.done)
    if done is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No such guide step", "code": "not_found"})
    return {"done": done}


class EvidenceRequest(BaseModel):
    host: str = Field(min_length=1, max_length=63)
    kind: str = Field(min_length=1, max_length=20)


@router.get("/{lab_id}/evidence", dependencies=_AUTH)
def list_evidence_route(lab_id: LabId, host: str | None = None, kind: str | None = None) -> dict[str, object]:
    return {"items": evidence_store.list_items(_resolve_workspace(_lookup_lab(lab_id)), host, kind)}


@router.post("/{lab_id}/evidence", dependencies=_LIFECYCLE_LIMIT)
def collect_evidence_route(lab_id: LabId, body: EvidenceRequest) -> object:
    return _machine_op(lab_id, body.host, lambda ws, d: evidence_store.collect(ws, body.host, body.kind, use_docker=d))


@router.get("/{lab_id}/evidence/{eid}/file", dependencies=_AUTH)
def evidence_file_route(lab_id: LabId, eid: str) -> Response:
    try:
        rec, data = evidence_store.read(_resolve_workspace(_lookup_lab(lab_id)), eid)
    except machine_ops.MachineOpError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "not_found"}) from exc
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", rec["file"])
    return Response(content=data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe}"'})


@router.get("/{lab_id}/evidence/{eid}/cast", dependencies=_AUTH)
def evidence_cast_route(lab_id: LabId, eid: str) -> dict[str, object]:
    """A terminal recording as header and timed output, for the player."""
    try:
        rec, data = evidence_store.read(_resolve_workspace(_lookup_lab(lab_id)), eid)
        if rec["kind"] != "recording":
            raise machine_ops.MachineOpError("That item is not a recording")
        return {"host": rec["host"], "collected": rec["collected"], **console_service.parse_cast(data)}
    except machine_ops.MachineOpError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": str(exc), "code": "not_found"}) from exc


@router.delete("/{lab_id}/evidence/{eid}", dependencies=_LIFECYCLE_LIMIT)
def delete_evidence_route(lab_id: LabId, eid: str) -> dict[str, bool]:
    if not evidence_store.delete(_resolve_workspace(_lookup_lab(lab_id)), eid):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No such evidence item", "code": "not_found"})
    return {"deleted": True}


class JournalEntry(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(default="", max_length=journal.MAX_BODY)
    machine: str | None = Field(default=None, max_length=63)
    techniques: list[str] = Field(default_factory=list, max_length=20)


@router.get("/{lab_id}/journal", dependencies=_AUTH)
def list_journal_route(lab_id: LabId) -> dict[str, object]:
    return {"entries": journal.list_entries(_resolve_workspace(_lookup_lab(lab_id)))}


@router.post("/{lab_id}/journal", dependencies=_LIFECYCLE_LIMIT)
def create_journal_route(lab_id: LabId, body: JournalEntry) -> object:
    try:
        return journal.create(_resolve_workspace(_lookup_lab(lab_id)), body.title, body.body, body.machine, body.techniques)
    except machine_ops.MachineOpError as exc:
        raise _op_error(exc) from exc


@router.put("/{lab_id}/journal/{eid}", dependencies=_LIFECYCLE_LIMIT)
def update_journal_route(lab_id: LabId, eid: str, body: JournalEntry) -> object:
    try:
        entry = journal.update(_resolve_workspace(_lookup_lab(lab_id)), eid, body.title, body.body, body.machine, body.techniques)
    except machine_ops.MachineOpError as exc:
        raise _op_error(exc) from exc
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No such entry", "code": "not_found"})
    return entry


@router.delete("/{lab_id}/journal/{eid}", dependencies=_LIFECYCLE_LIMIT)
def delete_journal_route(lab_id: LabId, eid: str) -> dict[str, bool]:
    if not journal.delete(_resolve_workspace(_lookup_lab(lab_id)), eid):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "No such entry", "code": "not_found"})
    return {"deleted": True}


@router.get("/{lab_id}/journal/export", dependencies=_AUTH)
def export_journal_route(lab_id: LabId) -> Response:
    lab = _lookup_lab(lab_id)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", lab.name)
    return Response(content=journal.to_markdown(_resolve_workspace(lab), lab.name), media_type="text/markdown",
                    headers={"Content-Disposition": f'attachment; filename="{safe}-journal.md"'})


class AtomicRun(BaseModel):
    test_id: str = Field(min_length=1, max_length=40)
    inputs: dict[str, str] = Field(default_factory=dict, max_length=20)
    cleanup: bool = True


@router.get("/atomics/catalog", dependencies=_AUTH)
def list_atomics_route(
    platform: Annotated[str, Query(max_length=20)] = "linux",
    q: Annotated[str, Query(max_length=80)] = "",
) -> dict[str, object]:
    """Atomic tests that run on a platform, optionally filtered by technique id or name."""
    return {"tests": atomics.search(platform.lower(), q)}


@router.post("/{lab_id}/nodes/{hostname}/atomic", dependencies=_LIFECYCLE_LIMIT)
def run_atomic_route(lab_id: LabId, hostname: str, body: AtomicRun) -> object:
    """Run one Atomic test on a machine, then (optionally) its cleanup."""
    return _machine_op(lab_id, hostname, lambda ws, d: atomics.run(ws, hostname, body.test_id, body.inputs, cleanup=body.cleanup, use_docker=d))


@router.get("/{lab_id}/nodes/{hostname}/atomic/history", dependencies=_AUTH)
def atomic_history_route(lab_id: LabId, hostname: str) -> dict[str, object]:
    """Past Atomic runs on a machine. Runs that are still being watched get their detection result refreshed."""
    rows = _machine_op(lab_id, hostname, lambda ws, d: atomics.history(ws, hostname, use_docker=d),
                       ("running", "partial", "stopped", "paused", "failed"))
    return {"runs": rows}


class FaultRequest(BaseModel):
    kind: str = Field(min_length=1, max_length=40)
    value: str | None = Field(default=None, max_length=64)
    seconds: int = Field(default=60, ge=1, le=100_000)


@router.get("/{lab_id}/faults", dependencies=_AUTH)
def list_faults_route(lab_id: LabId) -> dict[str, object]:
    """The kinds of fault you can inject, and the ones running now, by machine."""
    lab = _lookup_lab(lab_id)
    return {"kinds": faults.catalog(), "active": faults.active(_resolve_workspace(lab))}


@router.post("/{lab_id}/nodes/{hostname}/faults", dependencies=_LIFECYCLE_LIMIT)
def inject_fault_route(lab_id: LabId, hostname: str, body: FaultRequest) -> object:
    return _machine_op(lab_id, hostname, lambda ws, d: faults.inject(ws, hostname, body.kind, body.value, body.seconds, use_docker=d))


@router.delete("/{lab_id}/nodes/{hostname}/faults", dependencies=_LIFECYCLE_LIMIT)
def undo_faults_route(lab_id: LabId, hostname: str) -> dict[str, object]:
    count = _machine_op(lab_id, hostname, lambda ws, d: faults.undo(ws, hostname, use_docker=d))
    return {"hostname": hostname, "undone": count}


class ChaosStep(BaseModel):
    id: str | None = Field(default=None, max_length=16)
    at: int = Field(ge=0, le=86_400)
    host: str = Field(min_length=1, max_length=63)
    kind: str = Field(min_length=1, max_length=40)
    value: str | None = Field(default=None, max_length=64)
    seconds: int = Field(ge=1, le=100_000)


class ChaosPlanBody(BaseModel):
    steps: list[ChaosStep] = Field(max_length=chaos.MAX_STEPS)


def _chaos_call(lab_id: int, work: Callable[[Path, str], object]) -> object:
    lab = _lookup_lab(lab_id)
    workspace = _resolve_workspace(lab)
    try:
        return work(workspace, lab.status)
    except machine_ops.MachineOpError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"detail": str(exc), "code": "chaos_failed"}) from exc


@router.get("/{lab_id}/chaos", dependencies=_AUTH)
def chaos_get_route(lab_id: LabId) -> object:
    """The chaos plan and how far a run has got."""
    return _chaos_call(lab_id, lambda ws, st: chaos.get(ws))


@router.put("/{lab_id}/chaos", dependencies=_LIFECYCLE_LIMIT)
def chaos_put_route(lab_id: LabId, body: ChaosPlanBody) -> object:
    def work(ws: Path, st: str) -> object:
        chaos.set_steps(ws, [s.model_dump() for s in body.steps], chaos.hosts_in(ws))
        return chaos.get(ws)

    return _chaos_call(lab_id, work)


@router.post("/{lab_id}/chaos/start", dependencies=_LIFECYCLE_LIMIT)
def chaos_start_route(lab_id: LabId) -> object:
    lab = _lookup_lab(lab_id)

    def work(ws: Path, st: str) -> object:
        if st not in ("running", "partial"):
            raise machine_ops.MachineOpError(f"Lab is {st}; start it first")
        return chaos.start(ws, use_docker=lab.provider == "docker")

    return _chaos_call(lab_id, work)


@router.post("/{lab_id}/chaos/stop", dependencies=_LIFECYCLE_LIMIT)
def chaos_stop_route(lab_id: LabId) -> object:
    return _chaos_call(lab_id, lambda ws, st: chaos.stop(ws))


class SnapshotName(BaseModel):
    name: str = Field(min_length=1, max_length=41)


@router.get("/{lab_id}/nodes/{hostname}/snapshots", dependencies=_AUTH)
def list_snapshots_route(lab_id: LabId, hostname: str) -> dict[str, object]:
    """Snapshots saved for one machine."""
    lab = _lookup_lab(lab_id)
    try:
        rows = snapshots.list_snapshots(_resolve_workspace(lab), hostname, use_docker=lab.provider == "docker")
    except machine_ops.MachineOpError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"detail": str(exc), "code": "machine_op_failed"}) from exc
    return {"snapshots": rows, "memory": lab.provider != "docker"}


@router.get("/{lab_id}/nodes/{hostname}/snapshots/compare", dependencies=_BUILD_LIMIT)
def compare_snapshots_route(lab_id: LabId, hostname: str, before: str, after: str = "current") -> object:
    """Files and accounts that differ between two snapshots (or a snapshot and the machine now)."""
    def work(ws: Path, d: bool) -> dict[str, object]:
        res = snapshot_diff.compare(ws, hostname, before, after, use_docker=d)
        return {**res, "ioc": snapshot_diff.ioc_list(res)}

    return _machine_op(lab_id, hostname, work, ("running", "partial", "stopped", "paused", "failed"))


@router.post("/{lab_id}/nodes/{hostname}/snapshots", dependencies=_LIFECYCLE_LIMIT)
def take_snapshot_route(lab_id: LabId, hostname: str, body: SnapshotName) -> dict[str, str]:
    _machine_op(lab_id, hostname, lambda ws, d: snapshots.take(ws, hostname, body.name, use_docker=d))
    return {"hostname": hostname, "name": body.name}


@router.post("/{lab_id}/nodes/{hostname}/snapshots/restore", dependencies=_BUILD_LIMIT)
def restore_snapshot_route(lab_id: LabId, hostname: str, body: SnapshotName) -> dict[str, str]:
    _machine_op(lab_id, hostname, lambda ws, d: snapshots.restore(ws, hostname, body.name, use_docker=d))
    return {"hostname": hostname, "name": body.name}


@router.delete("/{lab_id}/nodes/{hostname}/snapshots/{name}", dependencies=_LIFECYCLE_LIMIT)
def delete_snapshot_route(lab_id: LabId, hostname: str, name: str) -> dict[str, str]:
    _machine_op(lab_id, hostname, lambda ws, d: snapshots.delete(ws, hostname, name, use_docker=d), ("running", "partial", "stopped", "paused", "failed"))
    return {"hostname": hostname, "name": name}


@router.delete("/{lab_id}/nodes/{hostname}", dependencies=_LIFECYCLE_LIMIT)
def remove_node_route(lab_id: LabId, hostname: str) -> dict[str, str]:
    """Destroy one machine and take it out of the lab's topology."""
    lab = _lookup_lab(lab_id)
    ws = _resolve_workspace(lab)
    if lab.status not in ("running", "partial", "failed"):
        raise HTTPException(status.HTTP_409_CONFLICT,
                            detail={"detail": f"Lab is {lab.status}; start it first", "code": "lab_not_running"})
    try:
        machine_ops.check_hostname(hostname)
        if not snapshots.drop_from_topology(ws, hostname, dry_run=True):
            raise HTTPException(status.HTTP_404_NOT_FOUND,
                                detail={"detail": f"{hostname} is not in this lab", "code": "not_found"})
        snapshots.remove_machine(ws, hostname, use_docker=lab.provider == "docker")
        snapshots.drop_from_topology(ws, hostname)
    except machine_ops.MachineOpError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail={"detail": str(exc), "code": "machine_op_failed"}) from exc
    return {"hostname": hostname, "action": "remove"}


@router.post("/{lab_id}/nodes/{hostname}/files", dependencies=_LIFECYCLE_LIMIT)
def upload_file_route(lab_id: LabId, hostname: str, body: FileDrop) -> dict[str, str]:
    """Put a small file on a machine (drag a file onto its card)."""
    try:
        data = base64.b64decode(body.content_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail={"detail": "The file was not sent correctly", "code": "bad_file"}) from exc
    path = _machine_op(lab_id, hostname, lambda ws, d: machine_ops.upload(ws, hostname, body.directory, body.name, data, use_docker=d))
    return {"hostname": hostname, "path": str(path)}


@router.get("/{lab_id}/nodes/{hostname}/file", dependencies=_AUTH)
def download_file_route(lab_id: LabId, hostname: str, path: Annotated[str, Query(min_length=1, max_length=400)]) -> Response:
    """Read one file out of a machine."""
    data = _machine_op(lab_id, hostname, lambda ws, d: machine_ops.download(ws, hostname, path, use_docker=d))
    assert isinstance(data, bytes)
    name = path.rsplit("/", 1)[-1] or "file"
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    return Response(content=data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{safe}"'})


@router.get("/{lab_id}/load")
def lab_load(lab_id: LabId) -> dict[str, object]:
    """CPU and RAM percent per machine. Docker labs use docker stats; VM labs are read over SSH (Linux only)."""
    lab = _lookup_lab(lab_id)
    if lab.status not in ("running", "partial"):
        return {"machines": {}, "available": False}
    ws = _resolve_workspace(lab)
    if lab.provider == "docker":
        return {"machines": machine_ops.docker_load(ws), "available": True}
    hosts = atomics.topology_hosts(ws)
    return {"machines": machine_ops.vm_load(ws, hosts), "available": True}


@router.get("/{lab_id}/events")
def lab_events(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> dict[str, object]:
    """What changed in this lab lately: machines going down or coming back, restarts, build done."""
    if session.get(Lab, lab_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": f"Lab {lab_id} not found", "code": "not_found"})
    rows = list(session.exec(
        select(LabHeartbeat).where(LabHeartbeat.lab_id == lab_id).order_by(LabHeartbeat.captured_at.desc()).limit(600)  # type: ignore[attr-defined]
    ))
    rows.reverse()
    result = lab_events_service.events_from_heartbeats([(r.captured_at, r.payload()) for r in rows], limit=limit)
    lab = session.get(Lab, lab_id)
    if lab is not None and lab.status in ("running", "partial"):
        try:
            found = atomics.detection_events(_resolve_workspace(lab), use_docker=lab.provider == "docker")
        except (OSError, HTTPException):
            found = []
        if found:
            merged = [*result["events"], *found]  # type: ignore[misc]
            merged.sort(key=lambda e: str(e["at"]), reverse=True)
            result["events"] = merged[:limit]
    return result


@router.get("/{lab_id}/endpoints")
def lab_endpoints(
    lab_id: LabId,
    session: Annotated[Session, Depends(get_session)],
) -> list[dict[str, object]]:
    """Addresses a running Docker lab publishes on this computer (Kibana, consoles, RDP)."""
    lab = session.get(Lab, lab_id)
    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"detail": f"Lab {lab_id} not found", "code": "not_found"},
        )
    workspace = _resolve_workspace(lab)
    return endpoints_from_workspace(workspace)


@router.get("/build/preflight")
def build_preflight(
    provider: Annotated[str | None, Query(description="Topology provider to check, e.g. virtualbox")] = None,
    template_id: Annotated[
        str | None, Query(description="Bundled template to report per-image readiness for")
    ] = None,
) -> dict[str, object]:
    """Cheap probe so the UI can disable / warn on the Build button.

    ``vagrant_available`` / ``vagrant_version`` / ``default_provider`` describe
    the VM providers; the ``docker_*`` and ``compose_*`` keys describe the
    docker runtime. Both sets are always present so the UI can pick the check
    that matches the topology's provider. Pass ``provider`` to also get
    ``provider_problem`` (blocks a build) and ``provider_warnings`` (advice)
    for that provider on this host.
    """
    status = hostenv.vm_runtime_status()
    payload: dict[str, object] = {
        "vagrant_available": bool(status["vagrant_version"]),
        "vagrant_version": status["vagrant_version"],
        "virtualbox_version": status["virtualbox_version"],
        "virtualbox_extpack": status["virtualbox_extpack"],
        "vmware_available": bool(status["vmware_vmrun"]),
        "vmware_plugin": status["vmware_plugin"],
        "hypervisor_present": status["hypervisor_present"],
        "host_os": status["host_os"],
        "host_arch": status["host_arch"],
        "host_memory_mb": status["memory_mb"],
    }
    default_provider = os.environ.get("VAGRANT_DEFAULT_PROVIDER")
    if default_provider:
        payload["default_provider"] = default_provider
    payload.update(docker_runtime.runtime_status())
    payload["workspace"] = workspace_store.status()
    if template_id:
        try:
            payload["images"] = images.plan(get_template(template_id))
        except TemplateNotFound:
            raise HTTPException(
                status_code=404,
                detail={"detail": "Unknown template", "code": "not_found"},
            ) from None
    if provider:
        try:
            prov = Provider(provider)
        except ValueError:
            prov = None
        if prov is not None:
            problem = hostenv.provider_problem(prov, status) if prov is not Provider.DOCKER else None
            payload["provider_problem"] = {"code": problem[0], "message": problem[1]} if problem else None
            payload["provider_warnings"] = hostenv.provider_warnings(prov, status)
    return payload


@router.websocket("/{lab_id}/nodes/{hostname}/console")
async def machine_console(websocket: WebSocket, lab_id: LabId, hostname: str) -> None:
    """A shell in one machine. Binary frames carry the terminal's bytes both ways; a text frame
    ``{"type": "resize", "rows": 24, "cols": 80}`` changes its size."""
    # A console is a root shell on the box: require a launch-level token,
    # not labs:read (B2).
    if not await require_agent_token_ws(websocket, scope_method="POST"):
        return
    subprotos = websocket.headers.get("sec-websocket-protocol", "")
    picked = "labforge.v1" if "labforge.v1" in subprotos else None
    await websocket.accept(subprotocol=picked)
    try:
        lab = _lookup_lab(lab_id)
        if lab.status not in ("running", "partial"):
            raise machine_ops.MachineOpError(f"Lab is {lab.status}; start it first")
        argv = console_service.console_argv(_resolve_workspace(lab), hostname, use_docker=lab.provider == "docker")
    except (machine_ops.MachineOpError, HTTPException) as exc:
        why = exc.detail["detail"] if isinstance(exc, HTTPException) and isinstance(exc.detail, dict) else str(exc)
        await websocket.send_json({"type": "error", "message": why})
        await websocket.close(code=1011)
        return
    term = console_service.Terminal(argv, cwd=_resolve_workspace(lab))
    recorder = console_service.Recorder()

    async def pump() -> None:
        while True:
            data = await asyncio.to_thread(term.read, 0.1)
            if data is None:
                await websocket.send_json({"type": "exit"})
                return
            if data:
                recorder.output(data)
                await websocket.send_bytes(data)

    reader = asyncio.create_task(pump())
    idle_activity.opened(lab_id)
    try:
        while not reader.done():
            receive = asyncio.create_task(websocket.receive())
            done, _ = await asyncio.wait({receive, reader}, return_when=asyncio.FIRST_COMPLETED)
            if receive not in done:
                receive.cancel()
                break
            message = receive.result()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("bytes"):
                term.write(message["bytes"])
            elif message.get("text"):
                try:
                    control = json.loads(message["text"])
                except ValueError:
                    continue
                if control.get("type") == "resize":
                    rows, cols = int(control.get("rows", 24)), int(control.get("cols", 80))
                    term.resize(rows, cols)
                    if not recorder:
                        recorder.rows, recorder.cols = rows, cols
    except WebSocketDisconnect:
        pass
    finally:
        idle_activity.closed(lab_id)
        reader.cancel()
        await asyncio.to_thread(term.close)
        if recorder and recorder.duration >= 1:
            with contextlib.suppress(Exception):
                evidence_store.add(_resolve_workspace(lab), hostname, "recording", "Terminal recording", "session.cast", recorder.to_bytes(), extra={"note": f"{recorder.duration:.0f} s"})
        with contextlib.suppress(Exception):
            await websocket.close()


@router.websocket("/{lab_id}/ws")
async def live_stream(websocket: WebSocket, lab_id: LabId) -> None:
    """Live telemetry stream for a single lab.

    The dashboard opens this on mount and consumes one JSON envelope
    per heartbeat. Each envelope looks like::

        {"type": "heartbeat", "data": {...HeartbeatPayload...}}

    The stream also sends an initial ``{"type": "hello", "lab_id": N}``
    so the client can confirm the connection without waiting for the
    next agent tick.
    """
    if not await require_agent_token_ws(websocket):
        return
    subprotos = websocket.headers.get("sec-websocket-protocol", "")
    picked = "labforge.v1" if "labforge.v1" in subprotos else None
    await websocket.accept(subprotocol=picked)
    queue = await bus.subscribe(lab_id)
    idle_activity.opened(lab_id)
    try:
        await websocket.send_json({"type": "hello", "lab_id": lab_id})
        while True:
            # Race a read against a get(): client disconnect surfaces
            # as a WebSocketDisconnect from receive; new telemetry as
            # the next queue item.
            receive_task = asyncio.create_task(websocket.receive_text())
            queue_task = asyncio.create_task(queue.get())
            done, pending = await asyncio.wait(
                {receive_task, queue_task},
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            if receive_task in done:
                # Inbound message from client — currently only used as
                # an opaque keep-alive. We don't expect a payload but
                # consume gracefully.
                try:
                    receive_task.result()
                except WebSocketDisconnect:
                    break
                continue
            message = queue_task.result()
            await websocket.send_json(message)
    except WebSocketDisconnect:
        pass
    finally:
        idle_activity.closed(lab_id)
        await bus.unsubscribe(lab_id, queue)


@router.get("/activity/recent", response_model=list[ActivityEntry])
def recent_activity(
    session: Annotated[Session, Depends(get_session)],
    limit: int = Query(default=30, ge=1, le=200),
) -> list[ActivityEntry]:
    """Cross-lab activity feed for the dashboard."""
    since = datetime.now(UTC) - timedelta(hours=24)
    rows = session.exec(
        select(LabHeartbeat, Lab)
        .where(LabHeartbeat.lab_id == Lab.id, LabHeartbeat.captured_at >= since)
        .order_by(LabHeartbeat.captured_at.desc())
        .limit(limit)
    ).all()
    out: list[ActivityEntry] = []
    for hb, lab in rows:
        payload = json.loads(hb.payload_json)
        vms = payload.get("vms") or []
        running = sum(1 for v in vms if v.get("state") == "running")
        log_tail = payload.get("log_tail") or []
        out.append(
            ActivityEntry(
                lab_id=lab.id or 0,
                lab_name=lab.name,
                captured_at=hb.captured_at,
                lab_status=payload.get("lab_status", lab.status),
                running_vms=running,
                total_vms=len(vms),
                log_snippet=log_tail[-1] if log_tail else None,
            )
        )
    return out


class PlantCommand(BaseModel):
    pump: bool | None = None
    valve: float | None = Field(default=None, ge=0, le=100)


@router.post("/{lab_id}/live-edit/plan", dependencies=_AUTH)
def live_edit_plan_route(lab_id: LabId, edited: LabConfig) -> dict[str, object]:
    """What an edited topology would change in this lab (nothing is applied)."""
    ws = _resolve_workspace(_lookup_lab(lab_id))
    try:
        current = LabConfig.model_validate_json((ws / "topology.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail={"detail": "This lab has no saved topology", "code": "not_found"}) from exc
    return live_edit.plan(current, edited)


@router.get("/{lab_id}/plant", dependencies=_AUTH)
def plant_state_route(lab_id: LabId) -> dict[str, object]:
    """Readings of the simulated plant (OT labs)."""
    return plant.state(_resolve_workspace(_lookup_lab(lab_id)))


@router.post("/{lab_id}/plant/command", dependencies=_LIFECYCLE_LIMIT)
def plant_command_route(lab_id: LabId, body: PlantCommand) -> dict[str, object]:
    """Take manual control of the plant and force the pump or the valve."""
    try:
        return plant.command(_resolve_workspace(_lookup_lab(lab_id)), pump=body.pump, valve=body.valve)
    except machine_ops.MachineOpError as exc:
        raise _op_error(exc) from exc


@router.post("/{lab_id}/plant/reset", dependencies=_LIFECYCLE_LIMIT)
def plant_reset_route(lab_id: LabId) -> dict[str, object]:
    return plant.reset(_resolve_workspace(_lookup_lab(lab_id)))
