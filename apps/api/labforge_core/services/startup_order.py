"""Start order: which machines wait for which, grouped into waves, and loop detection."""

from __future__ import annotations

from itertools import pairwise

from labforge_schema import LabConfig


def waves(topology: LabConfig) -> tuple[list[list[str]], list[str] | None]:
    """Hostnames grouped so every machine comes after the ones it waits for.

    Returns (waves, loop). ``loop`` is the hostnames in a cycle (first repeated at the end), or None.
    Waits on unknown machines are ignored here; the validator reports them.
    """
    names = [n.config.hostname for n in topology.nodes]
    known = set(names)
    after = {n.config.hostname: [d for d in n.config.start_after if d in known and d != n.config.hostname] for n in topology.nodes}
    loop = _find_loop(after)
    if loop:
        return [], loop
    level: dict[str, int] = {}

    def depth(h: str) -> int:
        if h not in level:
            level[h] = 1 + max((depth(d) for d in after[h]), default=0)
        return level[h]

    for h in names:
        depth(h)
    out: list[list[str]] = [[] for _ in range(max(level.values(), default=0))]
    for h in names:
        out[level[h] - 1].append(h)
    return out, None


def _find_loop(after: dict[str, list[str]]) -> list[str] | None:
    state: dict[str, int] = {}
    stack: list[str] = []

    def visit(h: str) -> list[str] | None:
        state[h] = 1
        stack.append(h)
        for d in after[h]:
            if state.get(d) == 1:
                return [*stack[stack.index(d):], d]
            if d not in state:
                found = visit(d)
                if found:
                    return found
        stack.pop()
        state[h] = 2
        return None

    for h in after:
        if h not in state:
            found = visit(h)
            if found:
                return found
    return None


def loop_message(loop: list[str]) -> str:
    """`ws01 waits for dc01 and dc01 waits for ws01. Remove one of them.`"""
    parts = [f"{a} waits for {b}" for a, b in pairwise(loop)]
    return "Start order loops: " + " and ".join(parts) + ". Remove one of them."
