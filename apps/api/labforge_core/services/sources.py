"""Local sources: folders on this computer that hold templates, roles, scenarios or packs.

Nothing is cloned or downloaded. A source is a path. If the folder is a Git repository, the
signature of its last commit is read with ``git log`` (no network). Layout inside a folder:

* ``templates/<id>.json``  topology templates (the same format as the bundled ones);
* ``roles/<id>/role.yaml`` role folders;
* ``scenarios/<id>.yaml``  scenarios;
* ``packs/<id>/pack.yaml`` vulnerability packs.

When there is no ``templates`` folder, ``*.json`` files at the top of the folder are tried as
templates, so a plain folder of exported labs works too.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from labforge_schema import LabConfig
from sqlmodel import Session, select

from labforge_core.models import LocalSource

MAX_FILE_BYTES = 2_000_000
MAX_ITEMS = 500
KINDS = ("templates", "roles", "scenarios", "packs")
_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
# Git settings forced on the command line so a folder's own config cannot run a program.
_GIT = [
    "git", "-c", "core.fsmonitor=false", "-c", "gpg.program=gpg", "-c", "gpg.ssh.program=ssh-keygen",
    "-c", "core.hooksPath=/dev/null", "-c", "protocol.allow=never",
]


class SourceError(ValueError):
    def __init__(self, message: str, code: str = "invalid_source", status: int = 422) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


def normalise_path(raw: str) -> Path:
    """The folder as an absolute path. URLs and anything that is not a folder are refused."""
    text = (raw or "").strip()
    if not text:
        raise SourceError("Enter the path of a folder on this computer.")
    if "://" in text or re.match(r"^[\w.-]+@[\w.-]+:", text):
        raise SourceError("LabForge reads folders on this computer only. It does not download from a URL.", "not_local")
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise SourceError("Use the full path of the folder, for example /Users/you/labs.")
    try:
        resolved = path.resolve(strict=True)
    except OSError as exc:
        raise SourceError("That folder does not exist.", "missing") from exc
    if not resolved.is_dir():
        raise SourceError("That path is a file, not a folder.")
    return resolved


# ------------------------------------------------------------------ scanning


def _template_dir(root: Path) -> Path:
    return root / "templates" if (root / "templates").is_dir() else root


def _files(folder: Path, patterns: tuple[str, ...]) -> list[Path]:
    out: list[Path] = []
    if not folder.is_dir():
        return out
    for pattern in patterns:
        for p in sorted(folder.glob(pattern)):
            if p.name.startswith(".") or p.is_symlink() or not p.is_file():
                continue
            out.append(p)
    return out[:MAX_ITEMS]


def _read_json(path: Path) -> Any:
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("file is larger than 2 MB")
    return json.loads(path.read_text(encoding="utf-8"))


def scan_templates(root: Path) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for path in _files(_template_dir(root), ("*.json",)):
        item: dict[str, Any] = {"id": path.stem, "file": str(path.relative_to(root)), "valid": True, "error": ""}
        try:
            cfg = LabConfig.model_validate(_read_json(path))
        except (ValueError, OSError) as exc:
            if _template_dir(root) == root:
                continue  # a loose .json at the top is probably not a template
            item.update(valid=False, error=str(exc).splitlines()[0][:200], name=path.stem)
            items.append(item)
            continue
        item.update(
            name=cfg.name,
            description=cfg.description or "",
            category=getattr(cfg, "category", "") or "",
            difficulty=getattr(cfg, "difficulty", "") or "",
            machines=len(cfg.nodes),
            provider=str(getattr(cfg.provider, "value", cfg.provider)),
        )
        items.append(item)
    return items


def scan_roles(root: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    base = root / "roles"
    if not base.is_dir():
        return out
    import yaml

    for folder in sorted(base.iterdir())[:MAX_ITEMS]:
        meta_path = folder / "role.yaml"
        if not folder.is_dir() or folder.is_symlink() or not meta_path.is_file():
            continue
        try:
            meta = yaml.safe_load(meta_path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            meta = {}
        meta = meta if isinstance(meta, dict) else {}
        out.append({
            "id": str(meta.get("id", folder.name)),
            "name": str(meta.get("name", meta.get("id", folder.name))),
            "category": str(meta.get("category", "")),
            "os": str(meta.get("os", "linux")),
            "file": str(meta_path.relative_to(root)),
        })
    return out


def scan_scenarios(root: Path) -> list[dict[str, Any]]:
    import yaml

    out: list[dict[str, Any]] = []
    for path in _files(root / "scenarios", ("*.yaml", "*.yml")):
        try:
            meta = yaml.safe_load(path.read_text(encoding="utf-8")) if path.stat().st_size <= MAX_FILE_BYTES else {}
        except (OSError, yaml.YAMLError):
            meta = {}
        meta = meta if isinstance(meta, dict) else {}
        out.append({
            "id": path.stem,
            "name": str(meta.get("name", meta.get("title", path.stem))),
            "file": str(path.relative_to(root)),
        })
    return out


def scan_packs(root: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    base = root / "packs"
    if not base.is_dir():
        return out
    for folder in sorted(base.iterdir())[:MAX_ITEMS]:
        if folder.is_dir() and not folder.is_symlink() and (folder / "pack.yaml").is_file():
            out.append({"id": folder.name, "name": folder.name, "file": str((folder / "pack.yaml").relative_to(root))})
    return out


def scan(root: Path) -> dict[str, list[dict[str, Any]]]:
    return {
        "templates": scan_templates(root),
        "roles": scan_roles(root),
        "scenarios": scan_scenarios(root),
        "packs": scan_packs(root),
    }


# ------------------------------------------------------------------ git signature


def git_info(root: Path) -> dict[str, str]:
    """``{branch, signature, signer}`` for a folder that is a Git repository, else signature ``none``.

    Reads local data only: ``git log`` asks the local keyring about the last commit.
    """
    empty = {"branch": "", "signature": "none", "signer": ""}
    if not (root / ".git").exists() or not shutil.which("git"):
        return empty
    try:
        head = subprocess.run(
            [*_GIT, "-C", str(root), "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, timeout=10, check=False,
        )
        log = subprocess.run(
            [*_GIT, "-C", str(root), "log", "-1", "--format=%G?%n%GS"],
            capture_output=True, text=True, timeout=15, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return empty
    if log.returncode != 0:
        return {**empty, "branch": head.stdout.strip() if head.returncode == 0 else ""}
    lines = log.stdout.splitlines()
    flag = lines[0].strip() if lines else "N"
    signer = lines[1].strip() if len(lines) > 1 else ""
    signature = {"G": "signed", "U": "signed", "B": "bad", "R": "bad", "X": "bad", "Y": "bad"}.get(flag, "unsigned")
    return {
        "branch": head.stdout.strip() if head.returncode == 0 else "",
        "signature": signature,
        "signer": signer,
    }


# ------------------------------------------------------------------ database


def counts_of(src: LocalSource) -> dict[str, int]:
    try:
        raw = json.loads(src.counts_json or "{}")
    except ValueError:
        raw = {}
    return {k: int(raw.get(k, 0)) for k in KINDS}


def loaded(src: LocalSource) -> bool:
    """Whether the source's content is offered: enabled, and signed when a signature is required."""
    if not src.enabled or src.problem:
        return False
    if src.signature == "bad":
        return False
    return not (src.require_signed and src.signature != "signed")


def _apply_scan(src: LocalSource) -> None:
    root = Path(src.path)
    now = datetime.now(UTC)
    if not root.is_dir():
        src.problem = "The folder is not there any more."
        src.last_sync_at = now
        return
    src.problem = ""
    info = git_info(root)
    src.branch, src.signature, src.signer = info["branch"], info["signature"], info["signer"]
    found = scan(root)
    src.counts_json = json.dumps({k: len(v) for k, v in found.items()})
    src.last_sync_at = now


def add(session: Session, path: str, *, name: str | None = None, require_signed: bool = False) -> LocalSource:
    root = normalise_path(path)
    if session.exec(select(LocalSource).where(LocalSource.path == str(root))).first():
        raise SourceError("That folder is already a source.", "duplicate", 409)
    src = LocalSource(name=(name or root.name or str(root)).strip()[:120], path=str(root), require_signed=require_signed)
    _apply_scan(src)
    session.add(src)
    session.commit()
    session.refresh(src)
    return src


def sync(session: Session, src: LocalSource) -> LocalSource:
    _apply_scan(src)
    session.add(src)
    session.commit()
    session.refresh(src)
    return src


def update(
    session: Session, src: LocalSource, *, name: str | None = None, enabled: bool | None = None,
    require_signed: bool | None = None,
) -> LocalSource:
    if name is not None and name.strip():
        src.name = name.strip()[:120]
    if enabled is not None:
        src.enabled = enabled
    if require_signed is not None:
        src.require_signed = require_signed
    session.add(src)
    session.commit()
    session.refresh(src)
    return src


def describe(src: LocalSource) -> dict[str, Any]:
    state = "ok"
    if src.problem:
        state = "missing"
    elif src.signature == "bad":
        state = "bad"
    elif src.require_signed and src.signature != "signed":
        state = "unsigned_blocked"
    return {
        "id": src.id,
        "name": src.name,
        "path": src.path,
        "branch": src.branch,
        "enabled": src.enabled,
        "require_signed": src.require_signed,
        "signature": src.signature,
        "signer": src.signer,
        "state": state,
        "problem": src.problem,
        "loaded": loaded(src),
        "counts": counts_of(src),
        "last_sync_at": src.last_sync_at.isoformat() if src.last_sync_at else None,
    }


def loaded_sources(session: Session) -> list[LocalSource]:
    return [s for s in session.exec(select(LocalSource).order_by(LocalSource.id)).all() if loaded(s)]  # type: ignore[arg-type]


def community_templates(session: Session) -> list[dict[str, Any]]:
    """Valid templates from every loaded source, for the Templates page.

    ``ref`` (``<source id>/<template id>``) is what the detail endpoint takes.
    """
    out: list[dict[str, Any]] = []
    for src in loaded_sources(session):
        for item in scan_templates(Path(src.path)):
            if not item["valid"]:
                continue
            out.append({**item, "ref": f"{src.id}/{item['id']}", "source_id": src.id, "source_name": src.name,
                        "signature": src.signature, "signer": src.signer})
    return out


def template_payload(session: Session, source_id: int, template_id: str) -> dict[str, Any]:
    """The full template JSON from a loaded source. Only a file the scan found can be read."""
    src = session.get(LocalSource, source_id)
    if src is None or not loaded(src):
        raise SourceError("That source is not available.", "not_found", 404)
    if not _ID_RE.match(template_id):
        raise SourceError("That template does not exist.", "not_found", 404)
    root = Path(src.path)
    for path in _files(_template_dir(root), ("*.json",)):
        if path.stem == template_id:
            try:
                return LabConfig.model_validate(_read_json(path)).model_dump(mode="json")
            except (ValueError, OSError) as exc:
                raise SourceError(f"That template is not valid: {str(exc).splitlines()[0][:200]}", "invalid_template") from exc
    raise SourceError("That template does not exist.", "not_found", 404)


def community_items(session: Session, kind: str) -> list[dict[str, Any]]:
    """Roles, scenarios or packs from every loaded source."""
    scanner = {"roles": scan_roles, "scenarios": scan_scenarios, "packs": scan_packs}[kind]
    out: list[dict[str, Any]] = []
    for src in loaded_sources(session):
        for item in scanner(Path(src.path)):
            out.append({**item, "source_id": src.id, "source_name": src.name})
    return out
