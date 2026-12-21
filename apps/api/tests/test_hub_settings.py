"""Settings sub-pages: local sources, API tokens and webhooks, limits, notifications, storage, providers."""

from __future__ import annotations

import json
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import ClassVar

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from labforge_core.api.routers import hub
from labforge_core.api.security import require_agent_token
from labforge_core.models import Lab, get_session
from labforge_core.services import api_tokens, events, hub_settings, limits, sources, storage
from labforge_core.services.template_loader import get_template
from labforge_core.settings import Settings, get_settings

TEMPLATE_DIR = Path(__file__).resolve().parents[3] / "packages" / "schema" / "templates"


@pytest.fixture
def engine(monkeypatch):
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SQLModel.metadata.create_all(eng)
    monkeypatch.setattr(events, "get_engine", lambda: eng)
    monkeypatch.setattr(hub, "get_engine", lambda: eng)
    return eng


@pytest.fixture
def db(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture
def client(engine, db):
    app = FastAPI()
    for r in (hub.sources_router, hub.tokens_router, hub.events_router, hub.limits_router, hub.storage_router, hub.providers_router):
        app.include_router(r, prefix="/api/v1")
    app.dependency_overrides[get_session] = lambda: db
    return TestClient(app)


@pytest.fixture
def source_dir(tmp_path):
    root = tmp_path / "kenya-labs"
    (root / "templates").mkdir(parents=True)
    (root / "templates" / "basic-ad.json").write_text((TEMPLATE_DIR / "basic-ad.json").read_text())
    (root / "templates" / "broken.json").write_text("{not json")
    (root / "roles" / "my-role").mkdir(parents=True)
    (root / "roles" / "my-role" / "role.yaml").write_text("id: my-role\nname: My role\ncategory: Web\nos: linux\n")
    (root / "scenarios").mkdir()
    (root / "scenarios" / "one.yaml").write_text("name: One\n")
    return root


# ------------------------------------------------------------------ sources


def test_source_rejects_urls_files_and_missing_folders(client, tmp_path):
    for bad in ("https://github.com/a/b", "git@github.com:a/b.git", "relative/path", str(tmp_path / "nope")):
        assert client.post("/api/v1/sources", json={"path": bad}).status_code == 422
    f = tmp_path / "file.txt"
    f.write_text("x")
    assert client.post("/api/v1/sources", json={"path": str(f)}).status_code == 422
    assert client.post("/api/v1/sources", json={"path": "https://x.example/y"}).json()["detail"]["code"] == "not_local"


def test_add_scan_and_list_templates(client, source_dir):
    r = client.post("/api/v1/sources", json={"path": str(source_dir)})
    assert r.status_code == 201
    body = r.json()
    assert body["counts"] == {"templates": 2, "roles": 1, "scenarios": 1, "packs": 0}
    assert body["signature"] == "none" and body["loaded"] is True
    assert client.post("/api/v1/sources", json={"path": str(source_dir)}).status_code == 409
    listing = client.get("/api/v1/sources/templates").json()["templates"]
    assert [t["id"] for t in listing] == ["basic-ad"]  # the broken file is not offered
    assert listing[0]["ref"] == f"{body['id']}/basic-ad" and listing[0]["machines"] > 0
    full = client.get(f"/api/v1/sources/templates/{body['id']}/basic-ad").json()
    assert full["id"] == "basic-ad" and full["nodes"]
    assert client.get(f"/api/v1/sources/templates/{body['id']}/..%2Fx").status_code == 404
    assert client.get("/api/v1/sources/roles").json()["roles"][0]["id"] == "my-role"
    assert client.get("/api/v1/sources/scenarios").json()["scenarios"][0]["id"] == "one"


def test_disabled_source_offers_nothing_and_remove_keeps_the_folder(client, source_dir):
    sid = client.post("/api/v1/sources", json={"path": str(source_dir)}).json()["id"]
    assert client.patch(f"/api/v1/sources/{sid}", json={"enabled": False}).json()["loaded"] is False
    assert client.get("/api/v1/sources/templates").json()["templates"] == []
    assert client.delete(f"/api/v1/sources/{sid}").status_code == 204
    assert source_dir.exists() and client.get("/api/v1/sources").json()["sources"] == []


def test_sync_sees_new_files_and_a_missing_folder(client, source_dir):
    sid = client.post("/api/v1/sources", json={"path": str(source_dir)}).json()["id"]
    (source_dir / "scenarios" / "two.yaml").write_text("name: Two\n")
    assert client.post(f"/api/v1/sources/{sid}/sync").json()["counts"]["scenarios"] == 2
    for p in sorted(source_dir.rglob("*"), reverse=True):
        p.unlink() if p.is_file() else p.rmdir()
    source_dir.rmdir()
    body = client.post(f"/api/v1/sources/{sid}/sync").json()
    assert body["state"] == "missing" and body["loaded"] is False


def _git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True,
                   env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                        "GIT_COMMITTER_EMAIL": "t@t", "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin", "HOME": str(path)})


def test_git_folder_is_unsigned_and_require_signed_blocks_it(client, source_dir):
    _git(source_dir, "init", "-q", "-b", "main")
    _git(source_dir, "add", ".")
    _git(source_dir, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "first")
    body = client.post("/api/v1/sources", json={"path": str(source_dir), "require_signed": True}).json()
    assert body["signature"] == "unsigned" and body["branch"] == "main"
    assert body["loaded"] is False and body["state"] == "unsigned_blocked"
    assert client.get("/api/v1/sources/templates").json()["templates"] == []
    assert client.patch(f"/api/v1/sources/{body['id']}", json={"require_signed": False}).json()["loaded"] is True


def test_bad_signature_loads_nothing(db, source_dir):
    src = sources.add(db, str(source_dir))
    src.signature = "bad"
    assert sources.loaded(src) is False and sources.describe(src)["state"] == "bad"


# ------------------------------------------------------------------ tokens


def test_token_is_shown_once_and_stored_hashed(client, db):
    r = client.post("/api/v1/api-access/tokens", json={"name": "CI", "scopes": ["labs:read"], "expires": "30 days"})
    assert r.status_code == 201
    token = r.json()["token"]
    assert token.startswith("lf_live_")
    row = db.get(api_tokens.ApiToken, r.json()["id"])
    assert row.token_hash != token and token not in row.token_hash
    listed = client.get("/api/v1/api-access/tokens").json()["tokens"][0]
    assert "token" not in listed and listed["hint"] == token[-4:] and listed["expires_at"]
    bad = client.post("/api/v1/api-access/tokens", json={"name": " ", "scopes": ["labs:read"]})
    assert bad.status_code == 422
    assert client.post("/api/v1/api-access/tokens", json={"name": "x", "scopes": ["nope"]}).status_code == 422


def test_token_auth_checks_scope_expiry_and_revocation(client, db, monkeypatch):
    created = client.post("/api/v1/api-access/tokens", json={"name": "CI", "scopes": ["labs:read", "labs:launch"], "expires": "Never"}).json()
    token = created["token"]
    assert api_tokens.authenticate(db, token, "GET", "/api/v1/labs") is None
    assert api_tokens.authenticate(db, token, "POST", "/api/v1/labs/build") is None
    assert api_tokens.authenticate(db, token, "DELETE", "/api/v1/labs/3") == "scope"
    assert api_tokens.authenticate(db, token, "PUT", "/api/v1/settings") == "scope"
    assert api_tokens.authenticate(db, "lf_live_unknown", "GET", "/api/v1/labs") == "invalid"
    assert client.get("/api/v1/api-access/tokens").json()["tokens"][0]["last_used_at"]
    assert client.delete(f"/api/v1/api-access/tokens/{created['id']}").json()["state"] == "revoked"
    assert api_tokens.authenticate(db, token, "GET", "/api/v1/labs") == "revoked"


def test_require_agent_token_accepts_a_scoped_token(engine, db, monkeypatch):
    monkeypatch.setattr("labforge_core.api.security.get_engine", lambda: engine)
    app = FastAPI()

    @app.post("/api/v1/labs/build", dependencies=[__import__("fastapi").Depends(require_agent_token)])
    def build() -> dict[str, bool]:
        return {"ok": True}

    @app.put("/api/v1/settings", dependencies=[__import__("fastapi").Depends(require_agent_token)])
    def settings_put() -> dict[str, bool]:
        return {"ok": True}

    app.dependency_overrides[get_settings] = lambda: Settings(agent_token="master")
    c = TestClient(app)
    _, token = api_tokens.create(db, "CI", ["labs:launch"], "Never")
    assert c.post("/api/v1/labs/build", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    assert c.post("/api/v1/labs/build", headers={"Authorization": "Bearer master"}).status_code == 200
    assert c.put("/api/v1/settings", headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert c.post("/api/v1/labs/build", headers={"Authorization": "Bearer lf_live_nope"}).status_code == 401
    assert c.post("/api/v1/labs/build").status_code == 401


# ------------------------------------------------------------------ webhooks


class _Receiver(BaseHTTPRequestHandler):
    seen: ClassVar[list[dict]] = []
    code = 200

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        type(self).seen.append({"event": self.headers.get("X-LabForge-Event"), "body": json.loads(body)})
        self.send_response(type(self).code)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


@pytest.fixture
def receiver():
    _Receiver.seen, _Receiver.code = [], 200
    srv = HTTPServer(("127.0.0.1", 0), _Receiver)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}/hook"
    srv.shutdown()


def test_webhook_must_be_local(client):
    for url in ("https://example.com/hook", "http://192.168.1.5/x", "ftp://127.0.0.1/x", "http://user:pw@127.0.0.1/x"):
        r = client.post("/api/v1/api-access/webhooks", json={"url": url, "events": ["build.failed"]})
        assert r.status_code == 422, url
    assert client.post("/api/v1/api-access/webhooks", json={"url": "http://127.0.0.1:9/x", "events": []}).status_code == 422
    assert client.post("/api/v1/api-access/webhooks", json={"url": "http://127.0.0.1:9/x", "events": ["nope"]}).status_code == 422


def test_send_test_and_delivery_log(client, receiver):
    hid = client.post("/api/v1/api-access/webhooks", json={"url": receiver, "events": ["build.failed"]}).json()["id"]
    res = client.post(f"/api/v1/api-access/webhooks/{hid}/test").json()
    assert res["status"] == 200 and res["ok"] is True
    assert _Receiver.seen[0]["event"] == "test"
    log = client.get(f"/api/v1/api-access/webhooks/{hid}/deliveries").json()["deliveries"]
    assert len(log) == 1 and '"event": "test"' in log[0]["request"] and log[0]["response"] == "ok"
    _Receiver.code = 500
    assert client.post(f"/api/v1/api-access/webhooks/{hid}/test").json()["ok"] is False
    assert client.get("/api/v1/api-access/webhooks").json()["webhooks"][0]["last_delivery"]["status"] == 500


def test_connection_refused_is_recorded_not_raised(client):
    hid = client.post("/api/v1/api-access/webhooks", json={"url": "http://127.0.0.1:1/x", "events": ["build.failed"]}).json()["id"]
    res = client.post(f"/api/v1/api-access/webhooks/{hid}/test").json()
    assert res["ok"] is False and res["status"] is None and res["error"]


def test_emit_records_event_and_delivers_when_matrix_allows(client, db, receiver):
    client.post("/api/v1/api-access/webhooks", json={"url": receiver, "events": ["build.failed", "build.finished"]})
    events.emit("build.failed", "Build failed: Acme", lab_id=3, link="/monitor/3", wait=True)
    assert [s["event"] for s in _Receiver.seen] == ["build.failed"]  # webhook is on for failed, off for finished
    events.emit("build.finished", "Build finished: Acme", wait=True)
    assert len(_Receiver.seen) == 1
    note = client.get("/api/v1/notifications").json()
    assert [i["title"] for i in note["items"]] == ["Build finished: Acme", "Build failed: Acme"] and note["unread"] == 2
    assert client.post("/api/v1/notifications/read").json()["marked"] == 2
    assert client.get("/api/v1/notifications").json()["unread"] == 0
    stream = client.get("/api/v1/events?limit=1").json()["events"]
    assert stream[0]["event"] == "build.finished"
    assert [e["event"] for e in client.get(f"/api/v1/events?after={stream[0]['id'] - 1}").json()["events"]] == ["build.finished"]


def test_in_app_off_keeps_the_event_out_of_the_bell(client):
    matrix = client.get("/api/v1/notifications").json()["matrix"]
    matrix["machine_down"]["in_app"] = False
    assert client.put("/api/v1/notifications/settings", json={"matrix": matrix}).json()["matrix"]["machine_down"]["in_app"] is False
    events.emit("machine.down", "A machine is down", wait=True)
    assert client.get("/api/v1/notifications").json()["items"] == []
    assert len(client.get("/api/v1/events").json()["events"]) == 1


def test_email_cannot_be_turned_on(client):
    matrix = client.get("/api/v1/notifications").json()["matrix"]
    assert all(row["email"] is False for row in matrix.values())
    r = client.put("/api/v1/notifications/settings", json={"matrix": {"build_failed": {"email": True}}})
    assert r.status_code == 422
    assert client.put("/api/v1/notifications/settings", json={"matrix": {"nope": {"in_app": True}}}).status_code == 422


def test_lab_transitions_become_events():
    def lab(i, status):
        return Lab(id=i, topology_slug="x", name=f"L{i}", status=status)

    out = events.transitions({1: "building", 2: "building", 3: "running", 4: "running"},
                             [lab(1, "running"), lab(2, "failed"), lab(3, "partial"), lab(4, "running"), lab(5, "building")])
    assert [(e, lb.id) for e, lb in out] == [("build.finished", 1), ("build.failed", 2), ("machine.down", 3)]


# ------------------------------------------------------------------ limits


def test_limits_round_trip_and_validation(client, monkeypatch, tmp_path):
    body = {"idle": {"enabled": True, "minutes": 45, "delete_stopped_days": 30, "exclude_lab_ids": []},
            "quota": {"max_labs": 2, "max_machines": 6, "max_cpu": 8, "max_ram_gb": 16, "max_disk_gb": None}}
    saved = client.put("/api/v1/limits", json=body).json()
    assert saved["idle"]["enabled"] is True and saved["idle"]["minutes"] == 45 and saved["quota"]["max_labs"] == 2
    again = client.get("/api/v1/limits").json()
    assert again["idle"]["delete_stopped_days"] == 30 and again["quota"]["max_disk_gb"] is None
    body["idle"]["minutes"] = 1
    assert client.put("/api/v1/limits", json=body).status_code == 422
    body["idle"]["minutes"] = 45
    body["quota"]["max_labs"] = -1
    assert client.put("/api/v1/limits", json=body).status_code == 422


def test_quota_blocks_launch(db):
    topo = get_template("basic-ad")
    machines = len([n for n in topo.nodes if n.type.value != "internet"])
    assert limits.check_launch(db, topo) is None
    hub_settings.put_limits(db, hub_settings.LimitSettings(quota=hub_settings.Quota(max_machines=machines - 1)))
    assert "machines" in (limits.check_launch(db, topo) or "")
    hub_settings.put_limits(db, hub_settings.LimitSettings(quota=hub_settings.Quota(max_labs=1)))
    assert limits.check_launch(db, topo) is None
    db.add(Lab(topology_slug="x", name="Busy", status="running"))
    db.commit()
    assert "limit is 1" in (limits.check_launch(db, topo) or "")
    assert limits.check_launch(db, topo, replacing=True) is None


def test_old_stopped_labs_are_deleted_only_when_asked(db, monkeypatch):
    from datetime import UTC, datetime, timedelta

    removed: list[int] = []
    monkeypatch.setattr("labforge_core.services.build_runner.destroy_lab", lambda lab, s: removed.append(lab.id))
    old = datetime.now(UTC) - timedelta(days=40)
    db.add(Lab(id=1, topology_slug="x", name="Old", status="stopped", updated_at=old))
    db.add(Lab(id=2, topology_slug="x", name="New", status="stopped"))
    db.commit()
    assert limits.sweep(db) == []
    hub_settings.put_limits(db, hub_settings.LimitSettings(idle=hub_settings.IdleLimits(delete_stopped_days=30)))
    assert limits.sweep(db) == [1] and removed == [1]


# ------------------------------------------------------------------ storage and providers


def test_storage_report_lists_categories_and_removes_orphan_folders(client, db, tmp_path, monkeypatch):
    root = tmp_path / "ws"
    (root / "orphan").mkdir(parents=True)
    (root / "orphan" / "f").write_bytes(b"x" * 2048)
    (root / "mine").mkdir()
    db.add(Lab(id=1, topology_slug="x", name="Mine", status="stopped", workspace_path=str(root / "mine")))
    db.commit()
    s = get_settings()
    # Setting a field marks it as "set", which other tests read as an explicit choice. Undo that afterwards.
    monkeypatch.setattr(s, "__pydantic_fields_set__", set(s.model_fields_set))
    monkeypatch.setattr(s, "workspace_root", root)
    monkeypatch.setattr(s, "artifact_mirror_dir", tmp_path / "mirror")
    monkeypatch.setattr(storage, "_boxes", lambda texts: [])
    monkeypatch.setattr(storage, "_docker_rows", lambda texts: [])
    rep = client.get("/api/v1/storage").json()
    assert [c["id"] for c in rep["categories"]] == ["boxes", "docker", "labs", "evidence", "mirror"]
    labs = {i["id"]: i for i in rep["categories"][2]["items"]}
    assert labs["labs:orphan"]["removable"] is True and labs["labs:mine"]["removable"] is False
    assert labs["labs:mine"]["in_use_by"] == ["Mine"]
    res = client.post("/api/v1/storage/remove", json={"ids": ["labs:orphan", "labs:mine", "labs:../etc", "nope"]}).json()
    assert res["removed"] == ["labs:orphan"] and res["freed_bytes"] == 2048
    assert {f["id"] for f in res["failed"]} == {"labs:mine", "labs:../etc", "nope"}
    assert not (root / "orphan").exists() and (root / "mine").exists()
    assert client.post("/api/v1/storage/remove", json={"ids": []}).status_code == 422


def test_providers_list_local_and_unbuilt_remote(client):
    items = {p["id"]: p for p in client.get("/api/v1/providers").json()["providers"]}
    assert set(items) == {"virtualbox", "vmware", "libvirt", "docker", "proxmox", "aws", "azure", "kubevirt"}
    assert all(items[k]["status"] == "not_built" for k in ("proxmox", "aws", "azure", "kubevirt"))
    assert items["docker"]["status"] in ("installed", "not_found")
    remote = client.post("/api/v1/providers/proxmox/test").json()
    assert remote["ok"] is False and "Not built" in remote["message"]
    assert client.post("/api/v1/providers/nope/test").status_code == 404
