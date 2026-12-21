"""Launch estimates: totals, Docker versus VM time, and the over-capacity advice."""

from __future__ import annotations

from labforge_schema.topology import LabConfig

from labforge_core.services.estimate import estimate
from tests.test_scenarios import FULL_LAB


def _lab(provider="docker"):
    data = FULL_LAB.model_dump(mode="json")
    data["provider"] = provider
    return LabConfig.model_validate(data)


def test_totals_add_up_and_rows_skip_the_internet_node(tmp_path):
    lab = _lab()
    e = estimate(lab, tmp_path, ram_total_mb=65536, disk_free_gb=500)
    assert e["ram_mb"] == sum(r["ram_mb"] for r in e["machines"]) and len(e["machines"]) <= len(lab.nodes)
    assert e["disk_gb"] == round(sum(r["disk_gb"] for r in e["machines"]), 1)
    assert not e["over_capacity"] and e["suggestions"] == [] and e["cache_checked"] is False


def test_vm_labs_take_longer_than_docker_labs(tmp_path):
    d = estimate(_lab("docker"), tmp_path, ram_total_mb=65536, disk_free_gb=500)["minutes"]
    v = estimate(_lab("virtualbox"), tmp_path, ram_total_mb=65536, disk_free_gb=500)["minutes"]
    assert v > d


def test_over_capacity_is_flagged_with_advice(tmp_path):
    e = estimate(_lab("virtualbox"), tmp_path, ram_total_mb=1024, disk_free_gb=1)
    assert e["over_ram"] and e["over_disk"] and e["over_capacity"]
    assert any("Lower the memory" in s for s in e["suggestions"])


def _windows_lab(roles=None):
    data = FULL_LAB.model_dump(mode="json")
    data["provider"] = "docker"
    data["nodes"][1]["config"]["os"] = "windows_server_2019"
    data["nodes"][1]["config"]["roles"] = roles or []
    return LabConfig.model_validate(data)


def test_golden_images_are_offered_for_matching_windows_machines(tmp_path):
    lab = _windows_lab()
    host = lab.nodes[1].config.hostname
    e = estimate(lab, tmp_path, ram_total_mb=65536, disk_free_gb=500, goldens=[{"name": "ad-base", "os": "windows-2019"}, {"name": "other", "os": "windows-11"}])
    assert e["golden_options"] == [{"name": "ad-base", "os": "windows-2019", "machines": [host]}]
    assert e["golden_in_use"] is False


def test_a_machine_on_a_golden_image_downloads_nothing_and_starts_sooner(tmp_path):
    plain = estimate(_windows_lab(), tmp_path, ram_total_mb=65536, disk_free_gb=500)
    golden = estimate(_windows_lab(["golden-image@ad-base"]), tmp_path, ram_total_mb=65536, disk_free_gb=500)
    row = next(r for r in golden["machines"] if r["golden"])
    assert row["golden"] == "ad-base" and row["download_gb"] == 0
    assert golden["download_gb"] < plain["download_gb"] and golden["minutes"] <= plain["minutes"]
    assert golden["golden_in_use"] is True
