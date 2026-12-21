"""Labs list chips, template diff, lab sheet, bundles and the evidence pack."""

from __future__ import annotations

import io
import json
import time
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from labforge_core.api.routers import lab_insights as router
from labforge_core.models import Lab, get_session
from labforge_core.services import evidence_store
from labforge_core.services import lab_insights as svc
from labforge_core.services.template_loader import get_template

TEMPLATE = "basic-ad"


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("LABFORGE_CONFIG_DIR", str(tmp_path / "cfg"))
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(engine)
    app = FastAPI()
    app.include_router(router.router, prefix="/api/v1")

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    with Session(engine) as session:
        yield TestClient(app), session, tmp_path
    engine.dispose()


def _lab(session, tmp_path, *, topo=None, status="running", age_days=0, name="Acme lab") -> Lab:
    topo = topo or get_template(TEMPLATE)
    ws = tmp_path / f"ws{int(time.time() * 1000)}{age_days}"
    ws.mkdir()
    (ws / "topology.json").write_text(topo.model_dump_json(), encoding="utf-8")
    lab = Lab(
        topology_slug="x", name=name, provider="docker", status=status, workspace_path=str(ws),
        created_at=datetime.now(UTC) - timedelta(days=age_days), updated_at=datetime.now(UTC),
    )
    session.add(lab)
    session.commit()
    session.refresh(lab)
    return lab


def test_windows_eval_countdown_and_expiry():
    topo = get_template(TEMPLATE)
    now = datetime(2026, 12, 21, tzinfo=UTC)
    soon = svc.eval_expiry(topo, now - timedelta(days=81), now)
    assert soon and soon["days_left"] == 9 and soon["show"] and not soon["expired"]
    assert svc.eval_expiry(topo, now - timedelta(days=5), now)["show"] is False
    gone = svc.eval_expiry(topo, now - timedelta(days=95), now)
    assert gone["expired"] and gone["days_left"] == 0


def test_no_windows_machine_means_no_expiry(env):
    client, session, tmp = env
    topo = get_template("account-compromise-chain")
    lab = _lab(session, tmp, topo=topo)
    assert client.get("/api/v1/lab-insights").json()[0]["eval_expiry"] is None
    assert lab.id == client.get("/api/v1/lab-insights").json()[0]["id"]


def test_template_update_and_diff(env):
    client, session, tmp = env
    current = get_template(TEMPLATE)
    old = current.model_copy(deep=True)
    old.version = "0.1"
    removed = old.nodes[-1]
    old.nodes = old.nodes[:-1]
    old.nodes[0].config.memory_mb = current.nodes[0].config.memory_mb + 512
    gone = old.nodes[0].model_copy(deep=True)
    gone.id = "ghost"
    gone.config.hostname = "ghost01"
    old.nodes.append(gone)
    lab = _lab(session, tmp, topo=old)
    info = client.get("/api/v1/lab-insights").json()[0]["template"]
    assert info["update_available"] and info["version"] == "0.1" and info["latest_version"] == current.version
    diff = client.get(f"/api/v1/lab-insights/{lab.id}/template-diff").json()
    kinds = {(c["machine"], c["type"]) for c in diff["changes"]}
    assert (removed.config.hostname, "added") in kinds
    assert ("ghost01", "removed") in kinds
    assert (current.nodes[0].config.hostname, "changed") in kinds
    states = {m["hostname"]: m["state"] for m in diff["new_machines"]}
    assert states[removed.config.hostname] == "added"
    assert {m["hostname"]: m["state"] for m in diff["old_machines"]}["ghost01"] == "removed"


def test_template_diff_without_template_is_404(env):
    client, session, tmp = env
    topo = get_template(TEMPLATE).model_copy(update={"id": "not-a-template"})
    lab = _lab(session, tmp, topo=topo)
    assert client.get(f"/api/v1/lab-insights/{lab.id}/template-diff").status_code == 404
    assert client.get("/api/v1/lab-insights").json()[0]["template"] is None


def test_idle_chip_and_keep_running(env):
    client, session, tmp = env
    lab = _lab(session, tmp)
    assert client.get("/api/v1/lab-insights/idle-policy").json() == {"pause_after_minutes": None}
    assert client.get("/api/v1/lab-insights").json()[0]["pauses_in_minutes"] is None
    client.put("/api/v1/lab-insights/idle-policy", json={"pause_after_minutes": 30})
    svc.activity.touch(lab.id)
    svc.activity.last[lab.id] = time.time() - 18 * 60
    row = client.get("/api/v1/lab-insights").json()[0]
    assert row["pauses_in_minutes"] == 12
    # a connected console or monitor counts as activity
    svc.activity.opened(lab.id)
    assert client.get("/api/v1/lab-insights").json()[0]["pauses_in_minutes"] is None
    svc.activity.closed(lab.id)
    svc.activity.last[lab.id] = time.time() - 18 * 60
    out = client.post(f"/api/v1/lab-insights/{lab.id}/keep-running", json={"on": True}).json()
    assert out["keep_running"] is True and out["pauses_in_minutes"] is None
    assert client.put("/api/v1/lab-insights/idle-policy", json={"pause_after_minutes": 0}).status_code == 422


def test_stopped_lab_never_pauses(env):
    client, session, tmp = env
    _lab(session, tmp, status="halted")
    client.put("/api/v1/lab-insights/idle-policy", json={"pause_after_minutes": 5})
    assert client.get("/api/v1/lab-insights").json()[0]["pauses_in_minutes"] is None


def test_idle_loop_pauses_only_idle_labs(env, monkeypatch):
    import threading

    client, session, tmp = env
    lab = _lab(session, tmp)
    other = _lab(session, tmp, name="Busy")
    client.put("/api/v1/lab-insights/idle-policy", json={"pause_after_minutes": 5})
    svc.activity.touch(lab.id)
    svc.activity.last[lab.id] = time.time() - 600
    svc.activity.opened(other.id)
    paused: list[int] = []
    stop = threading.Event()
    monkeypatch.setattr("labforge_core.models.get_engine", lambda: session.get_bind())

    def pause(lab_id: int) -> None:
        paused.append(lab_id)
        stop.set()

    svc.idle_loop(stop, pause, interval=0.01)
    assert paused == [lab.id]
    svc.activity.closed(other.id)


def test_sheet_has_real_data_and_can_hide_passwords(env):
    client, session, tmp = env
    lab = _lab(session, tmp, name="Sheet lab")
    topo = get_template(TEMPLATE)
    data = client.get(f"/api/v1/lab-insights/{lab.id}/sheet").json()
    assert data["name"] == "Sheet lab" and data["network_cidr"] == topo.network_cidr
    assert [m["hostname"] for m in data["machines"]] == [n.config.hostname for n in topo.nodes]
    assert all(m["password"] for m in data["machines"])
    hidden = client.get(f"/api/v1/lab-insights/{lab.id}/sheet?hide_passwords=true").json()
    assert all(m["password"] is None for m in hidden["machines"]) and hidden["hide_passwords"]
    assert client.get("/api/v1/lab-insights/999/sheet").status_code == 404


def test_bundle_round_trip_plain_and_encrypted(env):
    client, session, tmp = env
    lab = _lab(session, tmp, name="Bundle lab")
    plain = client.post(f"/api/v1/lab-insights/{lab.id}/export-bundle", json={})
    assert plain.status_code == 200 and "labforge" in plain.headers["content-disposition"]
    assert zipfile.ZipFile(io.BytesIO(plain.content)).namelist().count("topology.json") == 1
    r = client.post("/api/v1/lab-insights/import-bundle", content=plain.content)
    assert r.status_code == 200, r.text
    assert r.json()["name"] == get_template(TEMPLATE).name
    enc = client.post(f"/api/v1/lab-insights/{lab.id}/export-bundle", json={"password": "pw-one"}).content
    assert enc.startswith(b"LFENC1") and b"topology" not in enc
    assert client.post("/api/v1/lab-insights/import-bundle", content=enc).status_code == 400
    wrong = client.post("/api/v1/lab-insights/import-bundle", content=enc, headers={"X-Bundle-Password": "nope"})
    assert wrong.status_code == 400 and "password" in wrong.json()["detail"]["detail"]
    ok = client.post("/api/v1/lab-insights/import-bundle", content=enc, headers={"X-Bundle-Password": "pw-one"})
    assert ok.status_code == 200


def test_import_rejects_junk(env):
    client, _, _ = env
    assert client.post("/api/v1/lab-insights/import-bundle", content=b"not a zip").status_code == 400
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("topology.json", "{}")
        z.writestr("manifest.json", "{}")
    assert client.post("/api/v1/lab-insights/import-bundle", content=buf.getvalue()).status_code == 400


def test_evidence_pack_contains_only_chosen_kinds_with_hashes(env):
    client, session, tmp = env
    lab = _lab(session, tmp)
    ws = Path(lab.workspace_path)
    evidence_store.add(ws, "web01", "processes", "Process list", "processes.json", b"[1]")
    evidence_store.add(ws, "web01", "triage", "Triage collection", "triage.tar.gz", b"zzzz")
    opts = {o["id"]: o for o in client.get(f"/api/v1/lab-insights/{lab.id}/evidence-options").json()}
    assert opts["processes"]["count"] == 1 and opts["triage"]["size"] == 4 and opts["capture"]["count"] == 0
    r = client.post(f"/api/v1/lab-insights/{lab.id}/evidence-pack", json={"include": ["processes"], "hash_files": True})
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert any(n.startswith("processes/") for n in names)
    assert not any(n.startswith("triage/") for n in names) and "manifest.sha256" in names
    r2 = client.post(f"/api/v1/lab-insights/{lab.id}/evidence-pack", json={"include": ["processes"], "hash_files": False})
    assert "manifest.sha256" not in zipfile.ZipFile(io.BytesIO(r2.content)).namelist()
    assert json.loads(json.dumps(opts))["readme"]["count"] == 1
