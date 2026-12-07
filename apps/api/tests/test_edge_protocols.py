"""A connection can carry several protocols; ``protocol`` stays the main one."""

from __future__ import annotations

from labforge_schema import NodeType, Protocol, TopologyEdge

from labforge_core.services.validator import validate_topology


def _edge(**kw):
    return TopologyEdge(id="e1", source="a", target="b", **kw)


def test_old_files_without_extras_still_load():
    e = TopologyEdge.model_validate({"id": "e1", "source": "a", "target": "b", "protocol": "ssh"})
    assert e.extra_protocols == []


def test_extras_drop_duplicates_and_the_main_protocol():
    e = _edge(protocol=Protocol.HTTPS, extra_protocols=["ssh", "https", "ssh", "rdp"])
    assert e.extra_protocols == [Protocol.SSH, Protocol.RDP]


def test_extras_survive_a_json_round_trip():
    e = _edge(protocol=Protocol.HTTPS, extra_protocols=["ssh"])
    assert TopologyEdge.model_validate_json(e.model_dump_json()).extra_protocols == [Protocol.SSH]


def test_ics_extra_protocol_is_still_checked(two_node_topology):
    topo = two_node_topology
    topo.nodes[1].type = NodeType.SERVER  # not an attacker, so a Modbus link needs a PLC/HMI end
    topo.edges = [
        TopologyEdge(id="e1", source="kali", target="srv", protocol=Protocol.HTTPS, extra_protocols=[Protocol.MODBUS])
    ]
    msgs = [i.message for i in validate_topology(topo).issues if i.edge_id == "e1"]
    assert any("modbus" in m for m in msgs), msgs
