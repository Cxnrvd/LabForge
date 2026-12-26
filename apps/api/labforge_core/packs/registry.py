"""Load packs from disk, resolve ``extends``, and index them by id, CVE and product.

Packs live in ``labforge_core/packs/library/<id>/pack.yaml`` (bundled) and in any extra
directories listed in ``LABFORGE_PACK_DIRS`` (a JSON list), so a team can keep its own packs
outside the repo. A later directory overrides an earlier one with the same pack id.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from labforge_schema import OsType, Provider
from pydantic import ValidationError

from labforge_core.packs.model import PackSpec

_LOGGER = logging.getLogger("labforge.packs")

LIBRARY_DIR = Path(__file__).parent / "library"

# Fields that are merged (base + child) instead of replaced when a pack extends another.
_CONCAT_FIELDS = ("artifacts", "verify", "telemetry", "requires_absent", "attack_tags", "tags",
                  "provided_by_roles", "exposes")


class PackError(ValueError):
    """A pack is malformed, missing, or used with params it does not accept."""


@dataclass(frozen=True)
class Pack:
    """A loaded pack with ``extends`` already applied."""

    spec: PackSpec
    # The pack's own directory first, then its bases', for file lookups.
    dirs: tuple[Path, ...]
    # Param values fixed by ``extends.with`` (a CVE pack pins the vulnerable version).
    fixed: dict[str, Any] = field(default_factory=dict)
    chain: tuple[str, ...] = ()

    @property
    def id(self) -> str:
        return self.spec.id

    def file(self, rel: str) -> Path:
        for root in self.dirs:
            candidate = (root / rel).resolve()
            if not candidate.is_relative_to(root.resolve()):
                raise PackError(f"pack {self.id}: path {rel!r} escapes the pack directory")
            if candidate.exists():
                return candidate
        raise PackError(f"pack {self.id}: file {rel!r} not found in {[str(d) for d in self.dirs]}")

    def supports_docker(self) -> bool:
        return self.spec.platforms.docker is not None

    def supports_os(self, os: OsType) -> bool:
        p = self.spec.platforms
        for plat in (p.linux, p.windows):
            if plat is not None and (not plat.os or os in plat.os):
                return True
        return False

    def supports(self, os: OsType, provider: Provider) -> bool:
        # A check_only pack has no platform of its own; it attaches to a role's
        # container and runs its verify checks via `docker compose exec`.
        if self.spec.check_only:
            return True
        if provider is Provider.DOCKER:
            # A Windows guest runs as the dockur/windows service, not a pack image, so a pack with a
            # Windows platform attaches to it for its oem content and win_fact checks even when it
            # declares no docker image of its own.
            if self.supports_docker():
                return True
            from labforge_schema.topology import OsType as _OsType  # local import to avoid cycles

            return os in (_OsType.WINDOWS_10, _OsType.WINDOWS_11, _OsType.WINDOWS_SERVER_2019,
                          _OsType.WINDOWS_SERVER_2022) and self.spec.platforms.windows is not None
        return self.supports_os(os)


def _read_spec(path: Path) -> dict[str, Any]:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise PackError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise PackError(f"{path}: expected a mapping at the top level")
    return data


def _merge(base: Pack, child_raw: dict[str, Any], child_dir: Path) -> Pack:
    child = PackSpec.model_validate(child_raw)
    assert child.extends is not None
    merged: dict[str, Any] = base.spec.model_dump(by_alias=True)
    child_dump = child.model_dump(by_alias=True)
    for key in child.model_fields_set:
        if key == "params":
            merged["params"] = {**merged.get("params", {}), **child_dump["params"]}
        elif key in _CONCAT_FIELDS:
            merged[key] = [*merged.get(key, []), *child_dump[key]]
        elif key == "platforms":
            plats = dict(merged.get("platforms") or {})
            for name, value in (child_dump["platforms"] or {}).items():
                if name in child.platforms.model_fields_set:
                    plats[name] = value
            merged["platforms"] = plats
        else:
            merged[key] = child_dump[key]
    merged["extends"] = child_dump["extends"]
    spec = PackSpec.model_validate(merged)
    fixed = {**base.fixed, **child.extends.with_}
    unknown = set(child.extends.with_) - set(spec.params)
    if unknown:
        raise PackError(f"pack {child.id}: 'with' sets unknown params {sorted(unknown)} of {base.id}")
    return Pack(spec=spec, dirs=(child_dir, *base.dirs), fixed=fixed, chain=(child.id, *base.chain))


class PackRegistry:
    def __init__(self, roots: Iterable[Path]) -> None:
        self.roots = [Path(r) for r in roots]
        self.packs: dict[str, Pack] = {}
        self.errors: dict[str, str] = {}
        self._load()

    # ---------------------------------------------------------------- loading

    def _load(self) -> None:
        raw: dict[str, tuple[dict[str, Any], Path]] = {}
        for root in self.roots:
            if not root.is_dir():
                continue
            for spec_path in sorted(root.glob("*/pack.yaml")):
                try:
                    data = _read_spec(spec_path)
                except PackError as exc:
                    self.errors[spec_path.parent.name] = str(exc)
                    continue
                pack_id = str(data.get("id", spec_path.parent.name))
                raw[pack_id] = (data, spec_path.parent)

        resolving: set[str] = set()

        def build(pack_id: str) -> Pack:
            if pack_id in self.packs:
                return self.packs[pack_id]
            if pack_id not in raw:
                raise PackError(f"unknown pack {pack_id!r}")
            if pack_id in resolving:
                raise PackError(f"pack {pack_id!r}: 'extends' cycle")
            resolving.add(pack_id)
            try:
                data, directory = raw[pack_id]
                base_id = (data.get("extends") or {}).get("pack") if isinstance(data.get("extends"), dict) else None
                if base_id:
                    pack = _merge(build(str(base_id)), data, directory)
                else:
                    spec = PackSpec.model_validate(data)
                    pack = Pack(spec=spec, dirs=(directory,), chain=(spec.id,))
                if pack.spec.id != directory.name:
                    raise PackError(f"pack id {pack.spec.id!r} must match its folder name {directory.name!r}")
                self.packs[pack_id] = pack
                return pack
            finally:
                resolving.discard(pack_id)

        for pack_id in sorted(raw):
            try:
                build(pack_id)
            except (PackError, ValidationError) as exc:
                self.errors[pack_id] = str(exc)
                _LOGGER.warning("pack_invalid", extra={"pack": pack_id, "error": str(exc)})

    # ---------------------------------------------------------------- lookups

    def get(self, pack_id: str) -> Pack:
        try:
            return self.packs[pack_id]
        except KeyError:
            hint = f" ({self.errors[pack_id]})" if pack_id in self.errors else ""
            raise PackError(f"unknown pack {pack_id!r}{hint}") from None

    def all(self) -> list[Pack]:
        return [self.packs[k] for k in sorted(self.packs)]

    def for_cve(self, cve_id: str) -> list[Pack]:
        """Packs that declare this CVE, most faithful first (real, equivalent, ...)."""
        order = {"real": 0, "equivalent": 1, "artifacts-only": 2, "notes-only": 3}
        cve = cve_id.upper()
        hits = [p for p in self.packs.values() if cve in p.spec.cves]
        return sorted(hits, key=lambda p: (order[p.spec.fidelity], p.id))

    def for_product(self, vendor: str, product: str) -> list[Pack]:
        out = []
        for pack in self.packs.values():
            for m in pack.spec.matches:
                if m.vendor.lower() in (vendor.lower(), "*") and m.product.lower() == product.lower():
                    out.append(pack)
                    break
        return sorted(out, key=lambda p: p.id)

    def known_cves(self) -> list[str]:
        return sorted({c for p in self.packs.values() for c in p.spec.cves})


_lock = threading.Lock()
_registry: PackRegistry | None = None


def _roots() -> list[Path]:
    from labforge_core.services.workspace import config_dir
    from labforge_core.settings import get_settings

    return [LIBRARY_DIR, *get_settings().pack_dirs, config_dir() / "packs"]


def get_registry() -> PackRegistry:
    global _registry
    with _lock:
        if _registry is None:
            _registry = PackRegistry(_roots())
        return _registry


def reload_registry() -> PackRegistry:
    global _registry
    with _lock:
        _registry = PackRegistry(_roots())
        return _registry
