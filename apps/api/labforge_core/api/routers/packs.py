"""Vulnerability Pack catalog: list, detail, CVE suggestions, and the artifact mirror."""

from __future__ import annotations

import logging
import re
import threading
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from labforge_schema import OsType, Provider
from pydantic import BaseModel

from labforge_core.api.security import require_agent_token
from labforge_core.packs import PackError, get_registry, reload_registry
from labforge_core.packs import artifacts as pack_artifacts
from labforge_core.packs.registry import Pack
from labforge_core.packs.resolve import nvd_record, suggest, suggest_for_node
from labforge_core.packs.selftest import artifacts_needed, check_all, check_pack
from labforge_core.services import vulhub_import
from labforge_core.services.air_gap import is_air_gapped, set_air_gapped
from labforge_core.services.pack_usage import pack_usage

_LOGGER = logging.getLogger("labforge.packs.api")

router = APIRouter(prefix="/packs", tags=["packs"])
_CVE_ID_RE = re.compile(r"^CVE-\d{4}-\d{4,7}$", re.IGNORECASE)


def _summary(pack: Pack) -> dict[str, Any]:
    s = pack.spec
    return {
        "id": s.id,
        "version": s.version,
        "kind": s.kind,
        "title": s.title,
        "description": s.description.strip(),
        "cves": s.cves,
        "fidelity": s.fidelity,
        "extends": s.extends.pack if s.extends else None,
        "platforms": {
            "docker": s.platforms.docker is not None,
            "linux": [o.value for o in s.platforms.linux.os] if s.platforms.linux else None,
            "windows": [o.value for o in s.platforms.windows.os] if s.platforms.windows else None,
        },
        # Params a node may set: everything except what this pack fixes (a CVE pack pins its
        # vulnerable version), with the spec the canvas needs to draw a form.
        "params": {
            name: spec.model_dump()
            for name, spec in s.params.items()
            if name not in pack.fixed
        },
        "fixed": pack.fixed,
        "exposes": [e.model_dump() for e in s.exposes],
        "attack_tags": [t.model_dump() for t in s.attack_tags],
        "telemetry": s.telemetry,
        "checks": len(s.verify),
        "notes": s.notes.strip(),
        "tags": s.tags,
    }


@router.get("")
def list_packs(
    q: str | None = Query(default=None, max_length=80),
    kind: str | None = Query(default=None, max_length=16),
) -> dict[str, Any]:
    reg = get_registry()
    rows = [_summary(p) for p in reg.all()]
    if kind:
        rows = [r for r in rows if r["kind"] == kind]
    if q:
        needle = q.lower()
        rows = [
            r for r in rows
            if needle in r["id"] or needle in r["title"].lower()
            or any(needle in c.lower() for c in r["cves"]) or any(needle in t for t in r["tags"])
        ]
    return {"packs": rows, "invalid": reg.errors}


class VulhubScan(BaseModel):
    path: str


class VulhubImport(BaseModel):
    path: str
    selected: list[str]


@router.post("/import/vulhub/scan", dependencies=[Depends(require_agent_token)])
def scan_vulhub(body: VulhubScan) -> dict[str, Any]:
    """List the environments in a Vulhub folder on this computer. Nothing is downloaded."""
    try:
        return vulhub_import.scan(Path(body.path).expanduser())
    except vulhub_import.VulhubError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"detail": str(exc), "code": "bad_folder"}) from exc


@router.post("/import/vulhub", dependencies=[Depends(require_agent_token)])
def import_vulhub(body: VulhubImport) -> dict[str, Any]:
    """Make packs from the chosen environments and reload the library."""
    from labforge_core.services.workspace import config_dir

    root = Path(body.path).expanduser()
    if not root.is_dir():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"detail": "That folder does not exist.", "code": "bad_folder"})
    result = vulhub_import.import_selected(root, body.selected, config_dir() / "packs")
    reload_registry()
    return result


@router.post("/reload", dependencies=[Depends(require_agent_token)])
def reload_packs() -> dict[str, Any]:
    """Re-read the pack folders (after adding or editing a pack) without restarting the API."""
    reg = reload_registry()
    return {"count": len(reg.packs), "invalid": reg.errors}


@router.get("/suggest")
async def suggest_packs(
    cve: str = Query(min_length=9, max_length=20),
    online: bool = Query(default=True, description="Also match NVD CPE ranges (needs internet)"),
) -> dict[str, Any]:
    """Which packs can put a machine into the vulnerable state for this CVE.

    Exact matches come from the packs themselves. With ``online``, the CVE's NVD record is read
    and its vulnerable version ranges are matched against what each product pack can install.
    """
    if not _CVE_ID_RE.match(cve):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail={"detail": "Expected CVE-YYYY-NNNN", "code": "bad_cve_id"})
    record = None
    nvd_error = None
    if online and is_air_gapped():
        online = False
        nvd_error = "air-gapped mode is on"
    if online:
        try:
            record = await nvd_record(cve)
        except Exception as exc:  # offline or NVD down: exact matches still work
            nvd_error = str(exc) or exc.__class__.__name__
    rows = suggest(cve, record)
    return {
        "cve": cve.upper(),
        "suggestions": [s.__dict__ for s in rows],
        "nvd_checked": record is not None,
        "nvd_error": nvd_error,
    }


@router.get("/usage")
def packs_usage() -> dict[str, Any]:
    """For each pack, the saved labs and bundled templates that attach it."""
    return {"usage": pack_usage()}


@router.post("/check")
def check_library(pack: str | None = Query(default=None, max_length=64)) -> dict[str, Any]:
    """Render packs against a throwaway machine to catch broken ones before a build does.

    Checks the whole library, or one pack when ``pack`` is given. Takes a few seconds. Returns
    the pack count and one message per problem; an empty list means the pack or library is sound.
    """
    registry = get_registry()
    if pack:
        return {"packs": 1, "problems": check_pack(_get_or_404(pack))}
    return {"packs": len(registry.packs), "problems": check_all(registry)}


# ------------------------------------------------------------------ artifact mirror

_fetch_lock = threading.Lock()
_fetch_state: dict[str, Any] = {"running": False, "status": {}, "error": None}


@router.get("/artifacts")
def artifact_status() -> dict[str, Any]:
    lock = pack_artifacts.load_lock()
    needed = artifacts_needed()
    used_by: dict[str, list[str]] = {}
    for pack in get_registry().all():
        for artifact_name in artifacts_needed([pack.id]):
            used_by.setdefault(artifact_name, []).append(pack.id)
    rows = []
    for name in sorted(set(lock) | needed):
        art = lock.get(name)
        rows.append({
            "name": name,
            "url": art.url if art else None,
            "size": art.size if art else None,
            "sha256": art.sha256 if art else None,
            "kind": pack_artifacts.kind_of(name),
            "in_lock": art is not None,
            "mirrored": bool(art and pack_artifacts.is_mirrored(art)),
            "on_disk": pack_artifacts.mirror_path(name).is_file(),
            "used_by_packs": name in needed,
            "packs": sorted(used_by.get(name, [])),
        })
    return {
        "mirror_dir": str(pack_artifacts.mirror_dir()),
        "artifacts": rows,
        "fetch": dict(_fetch_state),
        "air_gapped": is_air_gapped(),
        **pack_artifacts.mirror_usage(),
    }


@router.post("/artifacts/verify")
def verify_all_artifacts() -> dict[str, Any]:
    """Hash every mirrored file against its pin. Can take a while for large files."""
    lock = pack_artifacts.load_lock()
    results = [pack_artifacts.verify(name, lock) for name in sorted(lock) if pack_artifacts.mirror_path(name).is_file()]
    return {"results": results}


@router.post("/artifacts/{name}/verify")
def verify_artifact(name: str) -> dict[str, Any]:
    return pack_artifacts.verify(name)


@router.delete("/artifacts/{name}", dependencies=[Depends(require_agent_token)])
def remove_artifact(name: str) -> dict[str, Any]:
    """Delete one mirrored file. Its pin stays, so it can be downloaded again."""
    try:
        removed = pack_artifacts.remove(name)
    except PackError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail={"detail": str(exc), "code": "bad_artifact_name"}) from exc
    return {"removed": removed}


class AirGapBody(BaseModel):
    enabled: bool


@router.put("/air-gapped", dependencies=[Depends(require_agent_token)])
def set_air_gap(body: AirGapBody) -> dict[str, Any]:
    """Turn air-gapped mode on or off: no downloads, no NVD calls, builds use only the mirror."""
    set_air_gapped(body.enabled)
    return {"air_gapped": is_air_gapped()}


@router.post("/artifacts/fetch", status_code=status.HTTP_202_ACCEPTED,
             dependencies=[Depends(require_agent_token)])
def fetch_artifacts(names: list[str] | None = None) -> dict[str, Any]:
    """Mirror pinned artifacts in the background (all, or the names given)."""
    if is_air_gapped():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail={"detail": "Air-gapped mode is on, so nothing can be downloaded",
                                    "code": "air_gapped"})
    with _fetch_lock:
        if _fetch_state["running"]:
            return {"started": False, "fetch": dict(_fetch_state)}
        _fetch_state.update(running=True, status={}, error=None)

    def work() -> None:
        try:
            _fetch_state["status"] = pack_artifacts.fetch(names)
        except Exception as exc:
            _LOGGER.warning("artifact_fetch_failed", exc_info=True)
            _fetch_state["error"] = str(exc)
        finally:
            _fetch_state["running"] = False

    threading.Thread(target=work, name="pack-artifact-fetch", daemon=True).start()
    return {"started": True, "fetch": dict(_fetch_state)}


def _get_or_404(pack_id: str) -> Pack:
    try:
        return get_registry().get(pack_id)
    except PackError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail={"detail": str(exc), "code": "unknown_pack"}) from exc


@router.get("/{pack_id}")
def get_pack(pack_id: str) -> dict[str, Any]:
    pack = _get_or_404(pack_id)
    out = _summary(pack)
    out["verify"] = [c.model_dump(exclude_none=True) for c in pack.spec.verify]
    out["requires"] = pack.spec.requires.model_dump(mode="json")
    out["requires_absent"] = pack.spec.requires_absent
    out["provided_by_roles"] = pack.spec.provided_by_roles
    out["artifacts"] = sorted(artifacts_needed([pack.id]))
    return out


# ------------------------------------------------------------------ read-only file viewer

_MAX_FILE_BYTES = 200_000


def _own_dir(pack: Pack) -> Path:
    return pack.dirs[0]


@router.get("/{pack_id}/files")
def pack_files(pack_id: str) -> dict[str, Any]:
    """The files in a pack's own folder (not its base packs'), for the read-only viewer."""
    root = _own_dir(_get_or_404(pack_id)).resolve()
    rows = [
        {"path": p.relative_to(root).as_posix(), "size": p.stat().st_size}
        for p in sorted(root.rglob("*"))
        if p.is_file() and not p.is_symlink()
    ]
    return {"files": rows}


@router.get("/{pack_id}/files/{rel_path:path}")
def pack_file(pack_id: str, rel_path: str) -> dict[str, Any]:
    root = _own_dir(_get_or_404(pack_id)).resolve()
    target = (root / rel_path).resolve()
    if not target.is_relative_to(root) or not target.is_file() or target.is_symlink():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND,
                            detail={"detail": "No such file in this pack", "code": "unknown_pack_file"})
    size = target.stat().st_size
    if size > _MAX_FILE_BYTES:
        return {"path": rel_path, "size": size, "text": None, "truncated": True}
    try:
        text = target.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return {"path": rel_path, "size": size, "text": None, "truncated": False}
    return {"path": rel_path, "size": size, "text": text, "truncated": False}


class NodeSuggestBody(BaseModel):
    cves: list[str] = []
    roles: list[str] = []
    attached: list[str] = []
    os: OsType
    provider: Provider


@router.post("/suggest-for-node")
def suggest_for_machine(body: NodeSuggestBody) -> dict[str, Any]:
    """Packs worth offering on one machine, from its pinned CVEs and its roles (works offline)."""
    cves = [c for c in body.cves if _CVE_ID_RE.match(c)]
    rows = suggest_for_node(cves, body.roles, body.attached, body.os, body.provider)
    return {"suggestions": [s.__dict__ for s in rows]}
