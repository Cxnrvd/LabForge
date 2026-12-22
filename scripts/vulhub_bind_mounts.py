"""Gives the Vulhub packs the demo content their compose files mounted from the repository.

Many Vulhub environments mount a web root, a CGI script or a config file next to the compose file.
The first import kept only the image, so those packs ran the right software without the vulnerable
page. For each such pack this copies the mounted files into the pack folder (Vulhub is MIT, (c) phith0n,
and the pack notes already say so) and switches the pack to a tiny build: the pinned image plus COPY lines.
A compose `command` and `working_dir` are carried over too. Safe to re-run.

    cd apps/api && .venv/bin/python ../../scripts/vulhub_bind_mounts.py <vulhub checkout>
"""
from __future__ import annotations

import re
import shlex
import shutil
import sys
from pathlib import Path

import yaml

LIBRARY = Path(__file__).resolve().parents[1] / "apps/api/labforge_core/packs/library"
MAX_BYTES = 5 * 1024 * 1024


def size_of(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    root = Path(sys.argv[1]).expanduser()
    done, skipped = [], []
    for pack in sorted(LIBRARY.glob("vulhub-*/pack.yaml")):
        data = yaml.safe_load(pack.read_text(encoding="utf-8"))
        m = re.search(r"From Vulhub \(([^)]+)\)", data.get("notes", ""))
        docker = (data.get("platforms") or {}).get("docker") or {}
        image = docker.get("image")
        existing = pack.parent / "docker" / "Dockerfile"
        if not image and docker.get("build") == "docker" and existing.exists():
            # Already converted: take the pinned image from its own Dockerfile, so a re-run restores the files.
            image = next((ln[5:].strip() for ln in existing.read_text().splitlines() if ln.startswith("FROM ")), None)
        if not m or not image or not (image.startswith("vulhub/") or "@sha256:" in image):
            continue
        if docker.get("build") == "docker" and not (pack.parent / "docker" / "files").exists():
            continue  # a hand-written build pack, not one of ours
        env_dir = root / m.group(1)
        compose = env_dir / "docker-compose.yml"
        if not compose.exists():
            compose = env_dir / "docker-compose.yaml"
        if not compose.exists():
            continue
        svc = next(iter((yaml.safe_load(compose.read_text(encoding="utf-8")).get("services") or {}).values()))
        copies: list[tuple[str, str]] = []
        for vol in svc.get("volumes") or []:
            text = vol if isinstance(vol, str) else f"{vol.get('source', '')}:{vol.get('target', '')}"
            parts = text.split(":")
            if len(parts) < 2 or not parts[0].startswith("."):
                continue  # a named volume holds data the container creates itself
            src = (env_dir / parts[0]).resolve()
            if not src.exists():
                skipped.append((pack.parent.name, f"{parts[0]} is not in the checkout"))
                copies = []
                break
            if size_of(src) > MAX_BYTES:
                skipped.append((pack.parent.name, f"{parts[0]} is larger than 5 MB"))
                copies = []
                break
            copies.append((parts[0], parts[1]))
        command = svc.get("command")
        workdir = svc.get("working_dir")
        if not copies and not command and not workdir:
            continue
        if any(skip[0] == pack.parent.name for skip in skipped):
            continue
        folder = pack.parent / "docker"
        files = folder / "files"
        if files.exists():
            shutil.rmtree(files)
        files.mkdir(parents=True, exist_ok=True)
        lines = [f"# Vulhub {m.group(1)} (MIT, (c) phith0n): the pinned image plus the files its compose file mounted.",
                 f"FROM {image}"]
        if workdir:
            lines.append(f"WORKDIR {workdir}")
        for i, (src_rel, dst) in enumerate(copies):
            src = (env_dir / src_rel).resolve()
            target = files / f"{i}-{src.name}"
            if src.is_dir():
                shutil.copytree(src, target)
                lines.append(f"COPY files/{target.name} {dst}")
                # The staged build context keeps file contents but not modes, so say which files are executable.
                for f in sorted(target.rglob("*")):
                    if f.is_file() and f.stat().st_mode & 0o111:
                        lines.append(f"RUN chmod +x '{dst.rstrip('/')}/{f.relative_to(target).as_posix()}'")
            else:
                shutil.copy2(src, target)
                chmod = "--chmod=755 " if target.stat().st_mode & 0o111 else ""
                lines.append(f"COPY {chmod}files/{target.name} {dst}")
        (folder / "Dockerfile").write_text("\n".join(lines) + "\n", encoding="utf-8")
        docker.pop("image", None)
        docker["build"] = "docker"
        if command:
            docker["command"] = shlex.split(command) if isinstance(command, str) else [str(c) for c in command]
        data["platforms"]["docker"] = docker
        pack.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        done.append(pack.parent.name)
    print(f"{len(done)} packs now build with their mounted files")
    for name, why in skipped:
        print(f"  left alone: {name}: {why}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
