"""Check the params a node passes to a pack against the pack's spec.

Every value that leaves here ends up inside a shell or PowerShell script, a Dockerfile or a
compose file, so strings are restricted to a conservative character set even before the
renderer quotes them.
"""

from __future__ import annotations

import re
from typing import Any

from labforge_schema import TopologyNode

from labforge_core.packs.model import ParamSpec
from labforge_core.packs.registry import Pack, PackError

_SAFE_STR = re.compile(r"^[A-Za-z0-9 ._:/@+=,%-]{0,256}$")
_VERSION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$")
_SECRET = re.compile(r"^[^\"'`$;\\\r\n]{1,128}$")


def _scalar(name: str, kind: str, value: Any) -> Any:
    if kind == "bool":
        if isinstance(value, bool):
            return value
        raise PackError(f"param {name!r} must be true or false")
    if kind == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise PackError(f"param {name!r} must be an integer")
        return value
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise PackError(f"param {name!r} must be a string")
    text = str(value)
    if kind == "version":
        if not _VERSION.match(text):
            raise PackError(f"param {name!r}: {text!r} is not a version string")
        return text
    if not _SAFE_STR.match(text):
        raise PackError(
            f"param {name!r}: only letters, digits, spaces and . _ : / @ + = , % - are allowed"
        )
    return text


def _check(name: str, spec: ParamSpec, value: Any) -> Any:
    if spec.type == "enum":
        if value not in spec.values:
            raise PackError(f"param {name!r} must be one of {spec.values}, got {value!r}")
        return value
    if spec.type == "secret":
        if not isinstance(value, str) or not _SECRET.match(value):
            raise PackError(f"param {name!r} must be 1-128 characters without \" ' ` $ ; \\ or newlines")
        return value
    if spec.type == "version":
        text = _scalar(name, "version", value)
        if spec.values and text not in [str(v) for v in spec.values]:
            raise PackError(f"param {name!r}: version {text} is not one this pack can install ({spec.values})")
        return text
    if spec.type == "list":
        if not isinstance(value, list):
            raise PackError(f"param {name!r} must be a list")
        if len(value) > spec.max_items:
            raise PackError(f"param {name!r} takes at most {spec.max_items} items")
        out = []
        for i, item in enumerate(value):
            if not isinstance(item, dict):
                raise PackError(f"param {name}[{i}] must be a mapping of {sorted(spec.items)}")
            extra = set(item) - set(spec.items)
            if extra:
                raise PackError(f"param {name}[{i}] has unknown fields {sorted(extra)}")
            missing = set(spec.items) - set(item)
            if missing:
                raise PackError(f"param {name}[{i}] is missing {sorted(missing)}")
            out.append({k: _scalar(f"{name}[{i}].{k}", t, item[k]) for k, t in spec.items.items()})
        return out
    return _scalar(name, spec.type, value)


def resolve_params(pack: Pack, given: dict[str, Any] | None, node: TopologyNode | None = None) -> dict[str, Any]:
    """Defaults, then the pack's fixed values, then the node's own params, all validated."""
    given = dict(given or {})
    specs = pack.spec.params
    unknown = set(given) - set(specs)
    if unknown:
        raise PackError(f"pack {pack.id}: unknown params {sorted(unknown)} (accepts {sorted(specs)})")
    for key, fixed in pack.fixed.items():
        if key in given and given[key] != fixed:
            raise PackError(
                f"pack {pack.id}: param {key!r} is fixed to {fixed!r} (that is what makes it "
                f"{', '.join(pack.spec.cves) or 'this state'}); use the base pack to choose it"
            )
    values: dict[str, Any] = {}
    for name, spec in specs.items():
        if name in given:
            raw = given[name]
        elif name in pack.fixed:
            raw = pack.fixed[name]
        elif spec.default is not None:
            raw = spec.default
        elif spec.default_from and node is not None:
            attr = spec.default_from.split(".", 1)[1]
            raw = getattr(node.config.credentials, attr)
        elif spec.type == "list":
            raw = []
        elif spec.required:
            raise PackError(f"pack {pack.id}: param {name!r} is required")
        else:
            continue
        values[name] = _check(name, spec, raw)
    return values


def installable_versions(pack: Pack, version_param: str) -> list[str]:
    spec = pack.spec.params.get(version_param)
    if spec is None:
        return []
    if version_param in pack.fixed:
        return [str(pack.fixed[version_param])]
    if spec.values:
        return [str(v) for v in spec.values]
    return [str(spec.default)] if spec.default is not None else []
