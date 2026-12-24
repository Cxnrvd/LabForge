"""smart-factory must not claim to come up when it cannot (retest item 6).

hmi01 carries the rapidscada role, which has no pinnable Linux installer and
stops its provisioner with an error on purpose. The template used to call
itself "ready to vagrant up end-to-end" and say the HMI was "running Rapid
SCADA", neither of which is true. It is now marked experimental and its
description says so.
"""

from __future__ import annotations

from labforge_core.services.template_loader import get_template


def test_smart_factory_is_marked_experimental_and_honest():
    t = get_template("smart-factory")
    assert "experimental" in t.name.lower()
    desc = t.description.lower()
    assert "experimental" in desc
    # It no longer promises an end-to-end bring-up...
    assert "ready to `vagrant up` end-to-end" not in desc
    # ...and it says why hmi01 cannot provision.
    assert "hmi01" in desc and "rapid scada" in desc


def test_smart_factory_hmi_still_carries_the_rapidscada_role():
    # The node is kept (topology and CVE matching); the description, not a
    # silent role swap, is what carries the honesty.
    t = get_template("smart-factory")
    hmi = next(n for n in t.nodes if n.id == "hmi01")
    assert any(r.startswith("rapidscada") for r in hmi.config.roles)
