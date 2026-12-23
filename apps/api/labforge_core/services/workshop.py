"""Workshop mode: a saved set of labs for one session, a fit check and image warm-up.

The set is stored as a small file in the config folder, like tabletop exercises. A check says whether
this computer can run the whole set at once or one lab at a time, and which images are still missing.
Starter workshops ship read-only under ``packages/schema/workshops/`` and are cloned into the user's
own space with :func:`clone_bundled`.
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Any

from labforge_schema import LabConfig, Provider
from sqlmodel import Session, select

from labforge_core.models import StoredTopology
from labforge_core.services import estimate as estimate_service
from labforge_core.services import images, preflight, provider_check, workspace
from labforge_core.services.template_loader import TemplateNotFound, get_template

MAX_ITEMS = 30
_ID = re.compile(r"^[0-9a-f]{12}$")
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
_BUNDLED_DIR = Path(__file__).resolve().parents[3].parent / "packages" / "schema" / "workshops"
# The same safety margin the Launch dialog uses: leave a quarter of the memory to the computer itself.
RAM_SHARE = 0.75


class WorkshopError(ValueError):
    pass


class NotFound(LookupError):
    pass


def _dir():
    return workspace.config_dir() / "workshops"


def _path(wid: str):
    if not _ID.match(wid):
        raise NotFound(wid)
    return _dir() / f"{wid}.json"


def _read(wid: str) -> dict[str, Any]:
    try:
        doc = json.loads(_path(wid).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NotFound(wid) from exc
    if not isinstance(doc, dict):
        raise NotFound(wid)
    return doc


def _write(doc: dict[str, Any]) -> None:
    _dir().mkdir(parents=True, exist_ok=True)
    tmp = _path(doc["id"]).with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    tmp.replace(_path(doc["id"]))


def _clean_items(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list) or not raw:
        raise WorkshopError("Add at least one lab")
    if len(raw) > MAX_ITEMS:
        raise WorkshopError(f"At most {MAX_ITEMS} labs")
    out: list[dict[str, str]] = []
    for item in raw:
        kind = str(item.get("kind", "")) if isinstance(item, dict) else ""
        ref = str(item.get("ref", "")).strip() if isinstance(item, dict) else ""
        if kind not in ("template", "topology") or not ref or len(ref) > 120:
            raise WorkshopError("Each lab needs a kind (template or topology) and an id")
        out.append({"kind": kind, "ref": ref})
    return out


def list_all() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if _dir().is_dir():
        for p in sorted(_dir().glob("*.json")):
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(doc, dict) and "id" in doc:
                rows.append({"id": doc["id"], "name": doc.get("name", ""), "labs": len(doc.get("items", []))})
    return rows


def get(wid: str) -> dict[str, Any]:
    return _read(wid)


def save(name: str, items: Any, wid: str | None = None) -> dict[str, Any]:
    name = str(name or "").strip()
    if not name:
        raise WorkshopError("Give the workshop a name")
    if len(name) > 80:
        raise WorkshopError("The name is too long (limit 80 characters)")
    doc = {"id": wid or uuid.uuid4().hex[:12], "name": name, "items": _clean_items(items)}
    if wid:
        _read(wid)  # must exist
    _write(doc)
    return doc


def delete(wid: str) -> None:
    try:
        _path(wid).unlink()
    except OSError as exc:
        raise NotFound(wid) from exc


def _load_bundled(slug: str) -> dict[str, Any]:
    if not _SLUG.match(slug):
        raise NotFound(slug)
    path = _BUNDLED_DIR / f"{slug}.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise NotFound(slug) from exc
    if not isinstance(doc, dict) or doc.get("slug") != slug:
        raise NotFound(slug)
    return doc


def list_bundled() -> list[dict[str, Any]]:
    """Starter workshops shipped in-tree; read-only. The UI clones one into a draft."""
    out: list[dict[str, Any]] = []
    if not _BUNDLED_DIR.is_dir():
        return out
    for f in sorted(_BUNDLED_DIR.glob("*.json")):
        try:
            doc = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(doc, dict) and _SLUG.match(str(doc.get("slug", ""))):
            out.append({
                "slug": doc["slug"],
                "name": str(doc.get("name", "")),
                "description": str(doc.get("description", "")),
                "labs": len(doc.get("items") or []),
            })
    return out


def clone_bundled(slug: str) -> dict[str, Any]:
    """Create an editable workshop from a bundled starter and return it."""
    src = _load_bundled(slug)
    return save(
        name=str(src.get("name", "Untitled")),
        items=src.get("items") or [],
    )


def load_topology(session: Session, item: dict[str, str]) -> LabConfig:
    if item["kind"] == "template":
        try:
            return get_template(item["ref"])
        except TemplateNotFound as exc:
            raise WorkshopError(f"No template called {item['ref']}") from exc
    row = session.exec(select(StoredTopology).where(StoredTopology.slug == item["ref"])).first()
    if row is None:
        raise WorkshopError(f"No saved lab called {item['ref']}")
    return LabConfig.model_validate(row.payload())


def _for_this_computer(topo: LabConfig, usable: dict[str, bool], best: str | None) -> LabConfig:
    """A template carries the provider it was saved with. Plan for one this computer can run, so a
    Docker-capable machine without VirtualBox is not told to download VirtualBox boxes."""
    if best is None or usable.get(topo.provider.value, False):
        return topo
    return topo.model_copy(update={"provider": Provider(best)})


def _provider_choice() -> tuple[dict[str, bool], str | None]:
    rows = provider_check.providers()
    usable = {r["id"]: bool(r["usable"]) for r in rows}
    best = next((r["id"] for r in rows if r["recommended"]), None)
    return usable, best


def check(session: Session, wid: str) -> dict[str, Any]:
    """Can this computer run the set, and what still has to be downloaded?"""
    doc = _read(wid)
    labs: list[dict[str, Any]] = []
    missing: dict[str, float] = {}
    engine_known = True
    host: dict[str, Any] = {}
    uses_docker = False
    usable, best = _provider_choice()
    for item in doc["items"]:
        try:
            topo = _for_this_computer(load_topology(session, item), usable, best)
        except WorkshopError as exc:
            labs.append({**item, "name": item["ref"], "error": str(exc)})
            continue
        uses_docker = uses_docker or topo.provider is Provider.DOCKER
        est = estimate_service.estimate(topo, workspace.root())
        host = est["host"]
        plan = images.plan(topo)
        engine_known = engine_known and bool(plan["engine"])
        for req in plan["requirements"]:
            if req["status"] not in ("ready", "unknown"):
                for image_id in req["missing_ids"]:
                    missing[image_id] = max(missing.get(image_id, 0), req["size_mb"])
        labs.append({**item, "name": topo.name, "machines": len(est["machines"]), "ram_mb": est["ram_mb"],
                     "disk_gb": est["disk_gb"], "download_mb": round(plan["download_mb"]),
                     "engine_known": plan["engine"], "error": None})
    ok = [lab for lab in labs if not lab.get("error")]
    total_ram = sum(lab["ram_mb"] for lab in ok)
    biggest = max((lab["ram_mb"] for lab in ok), default=0)
    host_ram = host.get("ram_total_mb")
    ram_basis = "installed"
    # Containers can only use what the Docker engine was given (Docker Desktop caps it), not all the RAM.
    if uses_docker:
        docker_ram = preflight.docker_memory_mb()
        if docker_ram and (host_ram is None or docker_ram < host_ram):
            host_ram, ram_basis = docker_ram, "docker"
            host = {**host, "ram_total_mb": docker_ram}
    disk_free = host.get("disk_free_gb")
    limit = host_ram * RAM_SHARE if host_ram else None
    return {
        "id": doc["id"], "name": doc["name"], "labs": labs,
        "totals": {"machines": sum(lab["machines"] for lab in ok), "ram_mb": total_ram,
                   "disk_gb": round(sum(lab["disk_gb"] for lab in ok), 1)},
        "host": host,
        "ram_basis": ram_basis,
        "fits_together": None if limit is None else total_ram <= limit,
        "fits_one_at_a_time": None if limit is None else biggest <= limit,
        "disk_ok": None if disk_free is None else sum(lab["disk_gb"] for lab in ok) <= disk_free,
        "engine_known": engine_known,
        "missing_images": sorted(missing),
        "download_mb": round(sum(missing.values())),
        "has_errors": len(ok) != len(labs),
    }


def warm(session: Session, wid: str) -> dict[str, Any]:
    """Start downloading every image the set still needs. Each starts once and runs in the background."""
    doc = _read(wid)
    queued: list[str] = []
    usable, best = _provider_choice()
    for item in doc["items"]:
        topo = _for_this_computer(load_topology(session, item), usable, best)
        for image_id in images.plan(topo)["missing_ids"]:
            if image_id not in queued:
                images.pull(image_id)
                queued.append(image_id)
    return {"queued": queued}
