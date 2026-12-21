"""Guided templates: the chip, the copy into a lab, and the bundled guide itself."""

from __future__ import annotations

import json

from labforge_core.services import guide, template_guide
from labforge_core.services.template_chips import chips
from labforge_core.services.template_loader import get_template, list_templates


def test_a_template_with_a_guide_gets_the_chip():
    assert "Guided" in chips(get_template("cve-lab-log4shell"))
    assert "Guided" not in chips(get_template("basic-ad"))


def test_every_bundled_guide_has_a_matching_template_and_loads(tmp_path):
    ids = {t.id for t in list_templates()}
    folder = template_guide._path("x").parent  # type: ignore[union-attr]
    files = sorted(folder.glob("*.guide.json"))
    assert files
    for f in files:
        tid = f.name.removesuffix(".guide.json")
        assert tid in ids, f"{f.name} has no template"
        ws = tmp_path / tid
        ws.mkdir()
        assert template_guide.copy_into(tid, ws)
        loaded = guide.load(ws)
        assert loaded and loaded["steps"] and all(s["title"] for s in loaded["steps"])


def test_machines_named_in_a_guide_exist_in_its_template():
    folder = template_guide._path("x").parent  # type: ignore[union-attr]
    for f in folder.glob("*.guide.json"):
        tid = f.name.removesuffix(".guide.json")
        hosts = {n.config.hostname for n in get_template(tid).nodes}
        for step in json.loads(f.read_text(encoding="utf-8"))["steps"]:
            for c in step.get("commands", []):
                assert c["host"] in hosts, f"{tid}: {c['host']}"


def test_no_guide_means_nothing_is_copied(tmp_path):
    assert template_guide.copy_into("basic-ad", tmp_path) is False
    assert not (tmp_path / "guide.json").exists()


def test_odd_template_ids_are_refused(tmp_path):
    for bad in ("", "../etc/passwd", "a/b", ".hidden"):
        assert template_guide.has_guide(bad) is False
