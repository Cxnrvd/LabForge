"""``python -m labforge_core.packs <command>``

  list                 every pack, its kind, fidelity and CVEs
  check                load every pack and render it against a sample node; non-zero on errors
  artifacts [PACK...]  the artifacts packs need and whether each is mirrored
  fetch [NAME...]      download artifacts into the mirror (all when no names), sha256-checked
  lock NAME URL        download URL once and record it in the bundled artifacts.lock.json
"""

from __future__ import annotations

import sys

from labforge_core.packs import artifacts
from labforge_core.packs.registry import PackError, get_registry


def _list() -> int:
    reg = get_registry()
    for pack in reg.all():
        s = pack.spec
        plats = ",".join(k for k in ("docker", "linux", "windows") if getattr(s.platforms, k))
        cves = ",".join(s.cves) or "-"
        print(f"{s.id:32} {s.kind:9} {s.fidelity:14} {plats:20} {cves}")
    for pack_id, err in sorted(reg.errors.items()):
        print(f"{pack_id:32} INVALID  {err}", file=sys.stderr)
    return 1 if reg.errors else 0


def _check() -> int:
    from labforge_core.packs.selftest import check_all

    problems = check_all()
    for line in problems:
        print(line, file=sys.stderr)
    print(f"{len(get_registry().all())} packs, {len(problems)} problem(s)")
    return 1 if problems else 0


def _artifacts(pack_ids: list[str]) -> int:
    from labforge_core.packs.selftest import artifacts_needed

    lock = artifacts.load_lock()
    for name in sorted(artifacts_needed(pack_ids or None)):
        art = lock.get(name)
        if art is None:
            print(f"MISSING-FROM-LOCK  {name}")
        else:
            state = "mirrored" if artifacts.is_mirrored(art) else "not mirrored"
            print(f"{state:13}  {name}  {art.url}")
    return 0


def _fetch(names: list[str]) -> int:
    status = artifacts.fetch(names or None, progress=print)
    bad = 0
    for name, st in status.items():
        print(f"{st:10}  {name}")
        bad += st.startswith("failed")
    print(f"mirror: {artifacts.mirror_dir()}")
    return 1 if bad else 0


def _lock(name: str, url: str) -> int:
    art = artifacts.add_to_lock(name, url)
    print(f"{art.name}  sha256={art.sha256}  size={art.size}")
    return 0


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd == "list":
            return _list()
        if cmd == "check":
            return _check()
        if cmd == "artifacts":
            return _artifacts(rest)
        if cmd == "fetch":
            return _fetch(rest)
        if cmd == "lock" and len(rest) == 2:
            return _lock(rest[0], rest[1])
    except PackError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
