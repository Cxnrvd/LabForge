"""Leftovers LabForge made: snapshot images, built role images and lab folders no lab owns.

Only things that are clearly LabForge's and clearly unused are offered for removal. Containers,
networks and volumes are never listed: a Docker project that is not in this database may belong to
someone else's lab, and removing it from a button would be a mistake.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

from sqlmodel import Session, select

from labforge_core.models.db import Lab
from labforge_core.services import docker_runtime, workspace

_SNAP_PREFIX = "labforge-snap/"
_BUILT_PREFIX = "labforge/"


def _images() -> list[dict[str, str]]:
    try:
        proc = docker_runtime._run(
            ["docker", "image", "ls", "--format", "{{.Repository}}\t{{.Tag}}\t{{.ID}}\t{{.Size}}"], timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return []
    if proc.returncode != 0:
        return []
    rows = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) == 4 and parts[0].startswith((_SNAP_PREFIX, _BUILT_PREFIX)):
            rows.append({"repo": parts[0], "tag": parts[1], "id": parts[2], "size": parts[3]})
    return rows


def _in_use_images() -> set[str]:
    try:
        proc = docker_runtime._run(["docker", "ps", "-a", "--format", "{{.Image}}"], timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return set()
    return {ln.strip() for ln in proc.stdout.splitlines() if ln.strip()}


def _dir_bytes(path: Path) -> int:
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            continue
    return total


def scan(session: Session) -> dict[str, Any]:
    """``{items: [...]}``. Each item has ``id``, ``kind``, ``label``, ``detail``, ``size``,
    ``removable`` and, when it is not removable, ``why_not``."""
    labs = list(session.exec(select(Lab)).all())
    projects: dict[str, str] = {}
    lab_dirs: list[Path] = []
    for lab in labs:
        if not lab.workspace_path:
            continue
        ws = Path(lab.workspace_path)
        lab_dirs.append(ws)
        project = docker_runtime.read_project(ws)
        if project:
            projects[project.lower()] = lab.name
    items: list[dict[str, Any]] = []

    used = _in_use_images()
    for img in _images():
        ref = f"{img['repo']}:{img['tag']}"
        owner = None
        if img["repo"].startswith(_SNAP_PREFIX):
            rest = img["repo"][len(_SNAP_PREFIX):]
            owner = next((name for proj, name in projects.items() if rest.startswith(proj + "-")), None)
        if img["repo"].startswith(_SNAP_PREFIX):
            kind, detail = "snapshot", ("Snapshot of a lab that no longer exists" if owner is None
                                        else f"Snapshot of lab {owner}")
        else:
            kind, detail = "image", "Image LabForge built. It is rebuilt the next time a lab needs it"
        item: dict[str, Any] = {"id": f"image:{ref}", "kind": kind, "label": ref, "detail": detail,
                                "size": img["size"], "removable": True}
        if owner is not None:
            item.update(removable=False, why_not=f"Belongs to lab {owner}. Remove it from that lab's snapshots.")
        elif ref in used or img["id"] in used:
            item.update(removable=False, why_not="A container is using it.")
        items.append(item)

    root = workspace.root()
    if root.is_dir():
        known = {d.resolve() for d in lab_dirs if d.exists()}
        for child in sorted(root.iterdir()):
            if not child.is_dir() or child.name.startswith("."):
                continue
            if child.resolve() in known:
                continue
            files = [p for p in child.rglob("*") if p.is_file()]
            is_lab_like = (child / "topology.json").exists() or (child / "docker-compose.yml").exists() \
                or (child / "Vagrantfile").exists()
            if files and not is_lab_like:
                continue  # someone's own folder: not ours to offer
            item = {"id": f"workspace:{child.name}", "kind": "workspace", "label": child.name,
                    "detail": "Empty folder" if not files else "Lab folder that no lab here points at",
                    "size": f"{_dir_bytes(child) / 1048576:.1f} MB", "removable": True}
            project = docker_runtime.read_project(child)
            if project:
                left = docker_runtime.resources_left(project)
                if any(left.values()):
                    item.update(removable=False,
                                why_not="Its containers, networks or volumes still exist. Destroy it from the lab it came from.")
            items.append(item)
    return {"items": items, "removable": sum(1 for i in items if i["removable"])}


def remove(session: Session, ids: list[str]) -> dict[str, Any]:
    """Remove the chosen items, but only those the scan says are removable right now."""
    current = {i["id"]: i for i in scan(session)["items"]}
    removed: list[str] = []
    skipped: list[dict[str, str]] = []
    root = workspace.root().resolve()
    for item_id in ids:
        item = current.get(item_id)
        if item is None:
            skipped.append({"id": item_id, "why": "Not found any more."})
            continue
        if not item["removable"]:
            skipped.append({"id": item_id, "why": item.get("why_not", "Not removable.")})
            continue
        kind, _, name = item_id.partition(":")
        if kind == "image":
            proc = docker_runtime._run(["docker", "rmi", name], timeout=60)
            if proc.returncode == 0:
                removed.append(item_id)
            else:
                skipped.append({"id": item_id, "why": (proc.stderr or "Docker refused.").strip()[-200:]})
        elif kind == "workspace":
            target = (root / name).resolve()
            if target.parent != root:
                skipped.append({"id": item_id, "why": "Outside the workspace folder."})
                continue
            try:
                shutil.rmtree(target)
                removed.append(item_id)
            except OSError as exc:
                skipped.append({"id": item_id, "why": str(exc)})
    return {"removed": removed, "skipped": skipped}
