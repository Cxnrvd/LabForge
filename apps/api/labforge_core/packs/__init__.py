"""Vulnerability Packs: pinned, parameterised software states for lab machines.

See docs/proposals/vuln-packs-and-ir-workshop.md (section 2) for the design, and
``library/README.md`` for how to write a pack.
"""

from labforge_core.packs.registry import (
    Pack,
    PackError,
    PackRegistry,
    get_registry,
    reload_registry,
)

__all__ = ["Pack", "PackError", "PackRegistry", "get_registry", "reload_registry"]
