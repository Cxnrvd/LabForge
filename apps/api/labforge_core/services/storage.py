"""Cache manager: what LabForge keeps on this computer, and removing what is not needed.

Categories: Vagrant boxes, Docker images (the ones LabForge's templates use), lab folders,
evidence and the download mirror. Boxes, Docker images and lab folders that belong to no lab can
be removed here. Evidence and the mirror are listed with the page that manages them.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlmodel import Session, select

from labforge_core.models import Lab
from labforge_core.services import images
from labforge_core.settings import get_settings

CATEGORIES = ("boxes", "docker", "labs", "evidence", "mirror")
LABELS = {"boxes": "Vagrant boxes", "docker": "Docker images", "labs": "Lab folders", "evidence": "Evidence", "mirror": "Mirror"}
REMOVABLE = ("boxes", "docker", "labs")
_BOX_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,120}$")
_MB = 1024 * 1024


class StorageError(ValueError):
    def __init__(self, message: str, code: str = "invalid_item", status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def folder_size(path: Path) -> int:
    """Bytes under ``path`` (files only, symlinks not followed)."""
    total = 0
    stack = [str(path)]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for e in it:
                    try:
                        if e.is_symlink():
                            continue
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        else:
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return total


def _latest_mtime(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, UTC)
    except OSError:
        return None


def _iso(d: datetime | None) -> str | None:
    return d.isoformat() if d else None



def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def _lab_texts(labs: list[Lab]) -> list[tuple[Lab, str]]:
    """Each lab with the text of its Vagrantfile and compose file, to see which boxes and images it names."""
    out: list[tuple[Lab, str]] = []
    for lab in labs:
        text = ""
        if lab.workspace_path:
            for name in ("Vagrantfile", "docker-compose.yml", "compose.yaml"):
                f = Path(lab.workspace_path) / name
                try:
                    if f.is_file() and f.stat().st_size < 2_000_000:
                        text += f.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
        out.append((lab, text))
    return out


def _used_by(token: str, texts: list[tuple[Lab, str]]) -> tuple[list[str], datetime | None]:
    names: list[str] = []
    last: datetime | None = None
    for lab, text in texts:
        if token and token in text:
            names.append(lab.name)
            u = _aware(lab.updated_at)
            last = u if last is None or u > last else last
    return names, last


def _boxes(texts: list[tuple[Lab, str]]) -> list[dict[str, Any]]:
    root = images.vagrant_home() / "boxes"
    rows: list[dict[str, Any]] = []
    if not root.is_dir():
        return rows
    for d in sorted(root.iterdir()):
        if not d.is_dir():
            continue
        name = d.name.replace("-VAGRANTSLASH-", "/")
        used, last = _used_by(name, texts)
        mtime = _latest_mtime(d)
        rows.append({
            "id": f"boxes:{name}", "name": name, "size_bytes": folder_size(d),
            "last_used": _iso(last or mtime),
            "in_use_by": used, "removable": True, "manage": None,
        })
    return rows


def _docker_rows(texts: list[tuple[Lab, str]]) -> list[dict[str, Any]]:
    if not shutil.which("docker"):
        return []
    wanted = {spec.name for spec in images.catalog().values() if spec.kind in ("docker", "windows-base")}
    try:
        proc = subprocess.run(
            ["docker", "image", "ls", "--format", "{{json .}}"], capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return []
    if proc.returncode != 0:
        return []
    import json

    rows: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        repo, tag = str(r.get("Repository", "")), str(r.get("Tag", ""))
        if repo == "<none>" or repo not in wanted:
            continue
        ref = f"{repo}:{tag}"
        used, last = _used_by(repo, texts)
        rows.append({
            "id": f"docker:{ref}", "name": ref, "size_bytes": int(images._parse_size_mb(r.get("Size")) * 1e6),
            "last_used": last.isoformat() if last else None, "in_use_by": used, "removable": True, "manage": None,
        })
    return rows


def _lab_folders(labs: list[Lab]) -> list[dict[str, Any]]:
    root = get_settings().workspace_root
    rows: list[dict[str, Any]] = []
    if not root.is_dir():
        return rows
    owner = {str(Path(lab.workspace_path)): lab for lab in labs if lab.workspace_path}
    for d in sorted(root.iterdir()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        lab = owner.get(str(d))
        mtime = _latest_mtime(d)
        rows.append({
            "id": f"labs:{d.name}", "name": d.name, "size_bytes": folder_size(d),
            "last_used": _iso(_aware(lab.updated_at) if lab else mtime),
            "in_use_by": [lab.name] if lab else [], "removable": lab is None,
            "manage": f"/labs/{lab.id}" if lab else None,
        })
    return rows


def _evidence(labs: list[Lab]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for lab in labs:
        if not lab.workspace_path:
            continue
        d = Path(lab.workspace_path) / "evidence"
        if d.is_dir():
            size = folder_size(d)
            if size:
                rows.append({"id": f"evidence:{lab.id}", "name": f"{lab.name} evidence", "size_bytes": size,
                             "last_used": (_latest_mtime(d) or _aware(lab.updated_at)).isoformat(),
                             "in_use_by": [lab.name], "removable": False, "manage": f"/monitor/{lab.id}"})
    return rows


def _mirror() -> list[dict[str, Any]]:
    d = Path(get_settings().artifact_mirror_dir)
    rows: list[dict[str, Any]] = []
    if not d.is_dir():
        return rows
    for f in sorted(d.iterdir()):
        if f.is_file() and not f.name.startswith("."):
            m = _latest_mtime(f)
            rows.append({"id": f"mirror:{f.name}", "name": f.name, "size_bytes": f.stat().st_size,
                         "last_used": m.isoformat() if m else None, "in_use_by": [], "removable": False,
                         "manage": "/settings/mirror"})
    return rows


def report(session: Session) -> dict[str, Any]:
    labs = list(session.exec(select(Lab)).all())
    texts = _lab_texts(labs)
    cats = {
        "boxes": _boxes(texts), "docker": _docker_rows(texts), "labs": _lab_folders(labs),
        "evidence": _evidence(labs), "mirror": _mirror(),
    }
    root = get_settings().workspace_root
    probe = root
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        disk = shutil.disk_usage(probe)
        total = disk.total
    except OSError:
        total = 0
    out_cats = []
    for key in CATEGORIES:
        items = cats[key]
        out_cats.append({"id": key, "label": LABELS[key], "size_bytes": sum(i["size_bytes"] for i in items), "items": items})
    return {
        "used_bytes": sum(c["size_bytes"] for c in out_cats),
        "disk_total_bytes": total,
        "categories": out_cats,
    }


# ------------------------------------------------------------------ removing


def _remove_box(name: str) -> str | None:
    if not _BOX_RE.match(name):
        return "Not a valid box name"
    if shutil.which("vagrant"):
        proc = subprocess.run(
            ["vagrant", "box", "remove", name, "--all", "--force"], capture_output=True, text=True, timeout=120, check=False,
        )
        if proc.returncode == 0:
            return None
        return (proc.stderr or proc.stdout).strip().splitlines()[-1][:200] if (proc.stderr or proc.stdout).strip() else "vagrant could not remove it"
    d = images.vagrant_home() / "boxes" / name.replace("/", "-VAGRANTSLASH-")
    shutil.rmtree(d, ignore_errors=True)
    return None if not d.exists() else "Could not delete the folder"


def _remove_docker(ref: str) -> str | None:
    if not re.match(r"^[A-Za-z0-9][A-Za-z0-9._/:-]{0,200}$", ref):
        return "Not a valid image name"
    proc = subprocess.run(["docker", "image", "rm", ref], capture_output=True, text=True, timeout=120, check=False)
    if proc.returncode == 0:
        return None
    return (proc.stderr.strip().splitlines() or ["docker could not remove it"])[-1][:200]


def _remove_lab_folder(name: str) -> str | None:
    root = get_settings().workspace_root.resolve()
    target = (root / name).resolve()
    if target.parent != root or not target.is_dir():
        return "Not a lab folder"
    shutil.rmtree(target, ignore_errors=True)
    return None if not target.exists() else "Could not delete the folder"


def remove(session: Session, ids: list[str]) -> dict[str, Any]:
    """Remove the listed items. Each id must be in the current report and removable; others are refused."""
    if not ids:
        raise StorageError("Choose at least one item.")
    if len(ids) > 200:
        raise StorageError("Too many items at once.")
    current = {i["id"]: i for c in report(session)["categories"] for i in c["items"]}
    removed: list[str] = []
    failed: list[dict[str, str]] = []
    freed = 0
    for item_id in dict.fromkeys(ids):
        item = current.get(item_id)
        if item is None:
            failed.append({"id": item_id, "error": "It is no longer there"})
            continue
        if not item["removable"] or (item["in_use_by"] and item_id.startswith(("docker:", "labs:"))):
            failed.append({"id": item_id, "error": "It is in use by a lab" if item["in_use_by"] else "It cannot be removed here"})
            continue
        kind, _, name = item_id.partition(":")
        error = {"boxes": _remove_box, "docker": _remove_docker, "labs": _remove_lab_folder}[kind](name)
        if error:
            failed.append({"id": item_id, "error": error})
        else:
            removed.append(item_id)
            freed += int(item["size_bytes"])
    if any(i.startswith(("boxes:", "docker:")) for i in removed):
        images.clear_cache()
    return {"removed": removed, "failed": failed, "freed_bytes": freed}
