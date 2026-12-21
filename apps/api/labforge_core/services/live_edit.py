"""What changes between a running lab and an edited copy of its topology, and what can happen live.

Adding, removing or editing any setting of a machine needs that machine to be started, stopped or rebuilt.
Edge rules, labels and zones are only drawn on the canvas unless rules are enforced, so they can
be applied without touching machines. Nothing here changes a running lab: it only plans.
"""

from __future__ import annotations

from typing import Any

from labforge_schema import LabConfig


def _key(n: Any) -> dict[str, Any]:
    return n.model_dump(mode="json")


def plan(old: LabConfig, new: LabConfig) -> dict[str, Any]:
    old_nodes = {n.id: n for n in old.nodes}
    new_nodes = {n.id: n for n in new.nodes}
    added = [{"id": i, "hostname": new_nodes[i].config.hostname, "action": "start"} for i in new_nodes if i not in old_nodes]
    removed = [{"id": i, "hostname": old_nodes[i].config.hostname, "action": "stop and remove"} for i in old_nodes if i not in new_nodes]
    changed: list[dict[str, Any]] = []
    for i in old_nodes.keys() & new_nodes.keys():
        a, b = old_nodes[i].config.model_dump(mode="json"), new_nodes[i].config.model_dump(mode="json")
        diff = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))
        if diff:
            changed.append({"id": i, "hostname": new_nodes[i].config.hostname, "fields": diff,
                            "action": "rebuild"})
    old_edges = {e.id: _key(e) for e in old.edges}
    new_edges = {e.id: _key(e) for e in new.edges}
    edges = {
        "added": sorted(set(new_edges) - set(old_edges)),
        "removed": sorted(set(old_edges) - set(new_edges)),
        "changed": sorted(i for i in old_edges.keys() & new_edges.keys() if old_edges[i] != new_edges[i]),
    }
    edges_matter = bool(old.enforce_edges or new.enforce_edges) and any(edges.values())
    steps = len(added) + len(removed) + len(changed) + (1 if edges_matter else 0)
    return {
        "added": added, "removed": removed, "changed": changed, "edges": edges,
        "edges_need_firewall_update": edges_matter,
        "empty": steps == 0 and not any(edges.values()),
        "needs_rebuild": bool(added or removed or changed),
    }


def summarize(old: LabConfig | None, new: LabConfig) -> str:
    """One plain line for the history list, for example "Added ws02, changed web01"."""
    if old is None:
        return f"Saved with {len(new.nodes)} machine{'' if len(new.nodes) == 1 else 's'}"
    p = plan(old, new)
    bits = []
    if p["added"]:
        bits.append("Added " + ", ".join(a["hostname"] for a in p["added"][:3]))
    if p["removed"]:
        bits.append("removed " + ", ".join(r["hostname"] for r in p["removed"][:3]))
    if p["changed"]:
        bits.append("changed " + ", ".join(c["hostname"] for c in p["changed"][:3]))
    e = p["edges"]
    if e["added"] or e["removed"] or e["changed"]:
        bits.append(f"{len(e['added']) + len(e['removed']) + len(e['changed'])} connection edits")
    if old.dns != new.dns:
        bits.append("changed DNS")
    if not bits:
        return "Layout or settings changed"
    text = ", ".join(bits)
    return text[0].upper() + text[1:]
