"""Golden images report which Windows version they were made from."""

from __future__ import annotations

from labforge_core.services import images


def test_golden_entry_carries_its_os_when_labelled(monkeypatch):
    monkeypatch.setattr(images, "engine_up", lambda: True)
    monkeypatch.setattr(images, "_docker_images", lambda: {})
    monkeypatch.setattr(images, "_vagrant_boxes", lambda: {})
    monkeypatch.setattr(images, "_box_requirements", lambda: {})
    monkeypatch.setattr(images, "catalog", lambda: {})
    monkeypatch.setattr(
        images,
        "_volumes",
        lambda: {
            "labforge-golden-a": {"labels": {"labforge.golden": "true", "labforge.golden.name": "a", "labforge.golden.os": "windows-11"}, "size_mb": 100},
            "labforge-golden-b": {"labels": {"labforge.golden": "true", "labforge.golden.name": "b"}, "size_mb": 100},
        },
    )
    by = {e["name"]: e for e in images.list_images()["images"] if e["kind"] == "golden"}
    assert by["a"]["os"] == "windows-11" and "os" not in by["b"]
