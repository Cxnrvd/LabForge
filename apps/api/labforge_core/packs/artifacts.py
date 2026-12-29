"""Pinned downloads for packs: a lock file of url + sha256, and a local mirror.

``library/artifacts.lock.json`` (and an ``artifacts.lock.json`` next to any extra pack folder)
lists every file a pack may download. ``python -m labforge_core.packs fetch`` copies them into
the mirror (``Settings.artifact_mirror_dir``). At build time the generator ships the mirrored
files with the lab, so the machine installs from them; anything not mirrored is downloaded by
the machine itself from the pinned URL. Either way the sha256 is checked and a mismatch fails
the install instead of silently carrying on.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from labforge_core.packs.registry import LIBRARY_DIR, PackError

_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,159}$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
LOCK_NAME = "artifacts.lock.json"


@dataclass(frozen=True)
class Artifact:
    name: str
    url: str
    sha256: str
    size: int | None = None
    other_urls: tuple[str, ...] = ()  # the same file elsewhere, tried when url does not answer


def _lock_files() -> list[Path]:
    from labforge_core.settings import get_settings

    out = [LIBRARY_DIR / LOCK_NAME]
    out += [Path(d) / LOCK_NAME for d in get_settings().pack_dirs]
    return [p for p in out if p.exists()]


def load_lock(paths: Iterable[Path] | None = None) -> dict[str, Artifact]:
    entries: dict[str, Artifact] = {}
    for path in paths if paths is not None else _lock_files():
        data = json.loads(path.read_text(encoding="utf-8"))
        for name, row in (data.get("artifacts") or {}).items():
            if not _NAME_RE.match(name):
                raise PackError(f"{path}: bad artifact name {name!r}")
            sha = str(row.get("sha256", "")).lower()
            if not _SHA_RE.match(sha):
                raise PackError(f"{path}: artifact {name} has no valid sha256")
            url = str(row.get("url", ""))
            if not url.startswith("https://"):
                raise PackError(f"{path}: artifact {name} must use an https:// url")
            others = tuple(str(other) for other in row.get("other_urls") or ())
            if not all(other.startswith("https://") for other in others):
                raise PackError(f"{path}: artifact {name} must use an https:// url")
            entries[name] = Artifact(name=name, url=url, sha256=sha, size=row.get("size"), other_urls=others)
    return entries


def lookup(name: str, lock: dict[str, Artifact] | None = None) -> Artifact:
    lock = lock if lock is not None else load_lock()
    try:
        return lock[name]
    except KeyError:
        raise PackError(
            f"artifact {name!r} is not in any {LOCK_NAME}; add it with "
            f"`python -m labforge_core.packs lock {name} <https-url>`"
        ) from None


def mirror_dir() -> Path:
    from labforge_core.settings import get_settings

    return Path(get_settings().artifact_mirror_dir)


def mirror_path(name: str) -> Path:
    return mirror_dir() / name


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_mirrored(art: Artifact, *, deep: bool = False) -> bool:
    path = mirror_path(art.name)
    if not path.is_file():
        return False
    if art.size is not None and path.stat().st_size != art.size:
        return False
    return sha256_file(path) == art.sha256 if deep else True


def _download(url: str, dest: Path, progress: Callable[[str], None] | None = None) -> str:
    import httpx

    from labforge_core.services.air_gap import require_network

    require_network("Downloading a file")
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=".part-")
    digest = hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as out, httpx.stream("GET", url, follow_redirects=True, timeout=60) as resp:
            resp.raise_for_status()
            for chunk in resp.iter_bytes(1 << 20):
                out.write(chunk)
                digest.update(chunk)
        os.replace(tmp_name, dest)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise
    if progress:
        progress(f"downloaded {dest.name}")
    return digest.hexdigest()


def fetch(names: Iterable[str] | None = None, progress: Callable[[str], None] | None = None) -> dict[str, str]:
    """Mirror the named artifacts (all when ``names`` is None). Returns name -> status."""
    lock = load_lock()
    wanted = sorted(lock) if names is None else sorted(set(names))
    status: dict[str, str] = {}
    for name in wanted:
        art = lookup(name, lock)
        if is_mirrored(art, deep=True):
            status[name] = "ok"
            continue
        try:
            sha = _download(art.url, mirror_path(name), progress)
        except Exception as exc:  # network errors are reported, not raised, so one bad URL
            status[name] = f"failed: {exc}"  # doesn't stop the rest of the mirror
            continue
        if sha != art.sha256:
            mirror_path(name).unlink(missing_ok=True)
            status[name] = f"failed: sha256 mismatch (got {sha})"
        else:
            status[name] = "fetched"
    return status


def add_to_lock(name: str, url: str, lock_path: Path | None = None) -> Artifact:
    """Download ``url`` once, record its sha256 and size under ``name``, and keep the copy."""
    if not _NAME_RE.match(name):
        raise PackError(f"bad artifact name {name!r}")
    if not url.startswith("https://"):
        raise PackError("artifact urls must be https://")
    dest = mirror_path(name)
    sha = _download(url, dest)
    art = Artifact(name=name, url=url, sha256=sha, size=dest.stat().st_size)
    path = lock_path or (LIBRARY_DIR / LOCK_NAME)
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"artifacts": {}}
    data.setdefault("artifacts", {})[name] = {"url": art.url, "sha256": art.sha256, "size": art.size}
    data["artifacts"] = dict(sorted(data["artifacts"].items()))
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return art


def kind_of(name: str) -> str:
    """What sort of file an artifact is, for the mirror table."""
    lower = name.lower()
    if lower.endswith(".box"):
        return "box"
    if lower.endswith((".tar", ".tar.gz", ".tgz", ".tar.xz", ".zip", ".jar", ".war", ".gz")):
        return "archive"
    return "file"


def verify(name: str, lock: dict[str, Artifact] | None = None) -> dict[str, str | None]:
    """Hash one mirrored file against its pin. Status: ok, missing, mismatch or unpinned."""
    lock = lock if lock is not None else load_lock()
    art = lock.get(name)
    if art is None:
        return {"name": name, "status": "unpinned", "sha256": None}
    path = mirror_path(name)
    if not path.is_file():
        return {"name": name, "status": "missing", "sha256": None}
    actual = sha256_file(path)
    return {"name": name, "status": "ok" if actual == art.sha256 else "mismatch", "sha256": actual}


def remove(name: str) -> bool:
    """Delete a mirrored copy. The pin stays, so the file can be downloaded again."""
    if not _NAME_RE.match(name):
        raise PackError(f"bad artifact name {name!r}")
    path = mirror_path(name)
    if not path.is_file():
        return False
    path.unlink()
    return True


def mirror_usage() -> dict[str, int]:
    """Bytes the mirror holds, and what is free on its disk."""
    import shutil

    root = mirror_dir()
    used = sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) if root.is_dir() else 0
    probe = root
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    return {"used_bytes": used, "free_bytes": shutil.disk_usage(probe).free}
