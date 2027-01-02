"""A guide file next to a template: the chip and the copy into a lab. The bundled labs have none."""

from __future__ import annotations

import json

from labforge_core.services import guide, template_guide
from labforge_core.services.template_chips import chips
from labforge_core.services.template_loader import get_template, list_templates


def test_bundled_labs_have_no_guide():
    assert not [t.id for t in list_templates() if "Guided" in chips(t)]


def test_a_template_with_a_guide_gets_the_chip_and_the_copy(tmp_path, monkeypatch):
    file = tmp_path / "basic-ad.guide.json"
    file.write_text(json.dumps({"title": "G", "steps": [{"id": "a", "title": "Look around"}]}), encoding="utf-8")
    monkeypatch.setattr(template_guide, "_path", lambda tid: tmp_path / f"{tid}.guide.json")
    assert "Guided" in chips(get_template("basic-ad"))
    assert "Guided" not in chips(get_template("dfir-lab"))
    lab = tmp_path / "lab"
    lab.mkdir()
    assert template_guide.copy_into("basic-ad", lab)
    loaded = guide.load(lab)
    assert loaded and [s["title"] for s in loaded["steps"]] == ["Look around"]


def test_no_guide_means_nothing_is_copied(tmp_path):
    assert template_guide.copy_into("basic-ad", tmp_path) is False
    assert not (tmp_path / "guide.json").exists()


def test_odd_template_ids_are_refused(tmp_path):
    for bad in ("", "../etc/passwd", "a/b", ".hidden"):
        assert template_guide.has_guide(bad) is False
