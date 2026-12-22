"""User-placed bootable media: ISOs, Vagrant boxes, OVAs, saved Docker images.

Everything heavy the user already has on disk lives under ``<data_dir>/images`` (default
``~/LabForge/images``). The folder is organised by format so a resolver can look up
``custom-iso@windows-2019.iso`` against ``images/isos/windows-2019.iso``, ``vagrant box add``
can reuse ``images/vagrant-boxes/bento-ubuntu-22.04.box``, and so on.

This module is the one place that reads that folder. It creates the folder on first use with a
short README explaining each subfolder, scans it, and exposes a cached catalog.
"""

from __future__ import annotations

import contextlib
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from labforge_core import settings as _settings

# ---------------------------------------------------------------- layout

# kind -> (folder name, file extensions matched)
KINDS: dict[str, tuple[str, tuple[str, ...]]] = {
    "iso": ("isos", (".iso",)),
    "vagrant_box": ("vagrant-boxes", (".box",)),
    "vmware": ("vmware", (".ova", ".ovf", ".vmdk", ".vmx")),
    "virtualbox": ("virtualbox", (".ova", ".vdi")),
    "vulnhub": ("vulnhub", (".ova", ".zip", ".7z")),
    "docker": ("docker", (".tar", ".tar.gz", ".tgz")),
}

README = """\
# LabForge image library

Drop files here and LabForge picks them up. Subfolders:

- `isos/`: bootable ISOs (Windows, Kali, Debian, anything with a standard installer).
- `vagrant-boxes/`: `.box` files. `vagrant box add` reuses these before downloading.
- `vmware/`: `.ova`, `.ovf`, `.vmdk`, `.vmx` for VMware.
- `virtualbox/`: `.ova`, `.vdi` for VirtualBox.
- `vulnhub/`: downloaded Vulnhub challenges, usually `.ova` or an archive.
- `docker/`: `docker save` tarballs, loaded with `docker load` when needed offline.

Rename files to something short and memorable, for example `windows-2019.iso`, and reference
them by that bare name (for example `custom-iso@windows-2019.iso`) in a lab topology.
"""


# ---------------------------------------------------------------- catalog


@dataclass(frozen=True)
class LocalImage:
    kind: str
    name: str
    path: Path
    size_bytes: int
    modified: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "name": self.name,
            "path": str(self.path),
            "size_bytes": self.size_bytes,
            "size_mb": round(self.size_bytes / (1024 * 1024), 1),
            "modified": self.modified,
        }


_CACHE: list[LocalImage] | None = None
_CACHE_TIME: float = 0.0
_LOCK = threading.Lock()


def images_dir() -> Path:
    # Resolved each call so tests that swap the settings instance see the new value.
    return Path(_settings.get_settings().images_dir)


def _ensure_layout() -> Path:
    root = images_dir()
    root.mkdir(parents=True, exist_ok=True)
    # Each subfolder in its own try so a weird state in one (a stray file with the same name,
    # a permission glitch from an antivirus scanner) doesn't block the others.
    # Each subfolder in its own suppress-OSError so a weird state in one (a stray file with the
    # same name, an antivirus-held handle) doesn't block the others. Any missing folder is
    # retried on the next scan.
    for _kind, (folder, _ext) in KINDS.items():
        with contextlib.suppress(OSError):
            (root / folder).mkdir(parents=True, exist_ok=True)
    readme = root / "README.md"
    if not readme.exists():
        with contextlib.suppress(OSError):
            readme.write_text(README, encoding="utf-8")
    return root


def _kind_for(path: Path) -> str | None:
    name = path.name.lower()
    # Prefer the subfolder as the source of truth: a .ova in virtualbox/ is virtualbox.
    parts = path.parts
    try:
        idx = parts.index(images_dir().name)
    except ValueError:
        idx = -1
    if idx >= 0 and idx + 1 < len(parts):
        sub = parts[idx + 1]
        for kind, (folder, _ext) in KINDS.items():
            if folder == sub:
                return kind
    # Fallback by extension.
    for kind, (_folder, exts) in KINDS.items():
        for ext in exts:
            if name.endswith(ext):
                return kind
    return None


def _scan_once() -> list[LocalImage]:
    root = _ensure_layout()
    out: list[LocalImage] = []
    for kind, (folder, exts) in KINDS.items():
        base = root / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.name.startswith("."):
                continue
            if not any(path.name.lower().endswith(ext) for ext in exts):
                continue
            try:
                stat = path.stat()
            except OSError:
                continue
            out.append(
                LocalImage(
                    kind=kind,
                    name=path.name,
                    path=path,
                    size_bytes=stat.st_size,
                    modified=stat.st_mtime,
                )
            )
    return out


def scan(force: bool = False) -> list[LocalImage]:
    """Return the local image catalog. Cached for 15 s unless ``force`` is set."""
    global _CACHE, _CACHE_TIME
    with _LOCK:
        if not force and _CACHE is not None and (time.monotonic() - _CACHE_TIME) < 15.0:
            return _CACHE
        _CACHE = _scan_once()
        _CACHE_TIME = time.monotonic()
        return _CACHE


def find(kind: str, name: str) -> Path | None:
    """The absolute path of a local image for ``kind`` whose filename matches ``name``.

    The match is a basename comparison, case-insensitive. Returns ``None`` when nothing matches,
    so the caller can fall back to its download path.

    Drops the 15 s cache and rescans when a cached miss would be the answer, because the user
    may have just dropped the file and the install flow should not fail for 15 s.
    """
    if not name:
        return None
    needle = os.path.basename(name).lower()
    for item in scan():
        if item.kind == kind and item.name.lower() == needle:
            return item.path
    for item in scan(force=True):
        if item.kind == kind and item.name.lower() == needle:
            return item.path
    return None


def catalog() -> dict[str, Any]:
    """Full catalog payload for the API."""
    items = scan()
    by_kind: dict[str, list[dict[str, Any]]] = {kind: [] for kind in KINDS}
    for item in items:
        by_kind[item.kind].append(item.as_dict())
    return {
        "root": str(images_dir()),
        "exists": images_dir().is_dir(),
        "count": len(items),
        "total_bytes": sum(i.size_bytes for i in items),
        "kinds": by_kind,
    }
