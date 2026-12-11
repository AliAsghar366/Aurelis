from backend.app.db import SessionLocal
from backend.app import models as m


def test_teams_seeded_and_filter(as_):
    ts = as_("ops", "GET", "/api/teams").json()
    assert len(ts) == 3 and sum(t["people"] for t in ts) == len(as_("ops", "GET", "/api/employees").json())
    t = ts[0]
    only = as_("ops", "GET", f"/api/employees?team={t['id']}").json()
    assert len(only) == t["people"] and all(e["team_id"] == t["id"] for e in only)
    ps = as_("ops", "GET", f"/api/projects?team={t['id']}").json()
    assert len(ps) == t["projects"]


def test_team_permissions_and_assign(as_):
    assert as_("finance", "POST", "/api/teams", json={"name": "Labs"}).status_code == 403
    r = as_("ops", "POST", "/api/teams", json={"name": "Labs", "kind": "client_team"})
    assert r.status_code == 201
    assert as_("ops", "POST", "/api/teams", json={"name": "labs"}).status_code == 409
    tid = r.json()["id"]
    assert as_("ops", "PUT", "/api/projects/1/team", json={"team_id": tid}).status_code == 200
    assert as_("ops", "PUT", "/api/projects/1/team", json={"team_id": 999}).status_code == 404
    assert as_("hr", "PUT", "/api/employees/1/team", json={"team_id": tid}).status_code == 403
    assert any(p["id"] == 1 for p in as_("ops", "GET", f"/api/projects?team={tid}").json())
    assert as_("founder", "GET", "/api/audit?limit=20").json()


def _make(as_, kind="accounting"):
    r = as_("founder", "POST", "/api/integrations", json={"kind": kind, "name": "Xero production"})
    assert r.status_code == 201
    return r.json()


def test_integration_webhook_flow(as_, client):
    assert as_("ops", "POST", "/api/integrations", json={"kind": "git", "name": "GitHub"}).status_code == 403
    i = _make(as_)
    url = f"/api/integrations/{i['id']}/webhook"
    assert client.post(url, json={"event": "invoice.paid"}).status_code == 401
    assert client.post(url, json={"event": "invoice.paid"}, headers={"X-Integration-Token": "wrong"}).status_code == 401
    h = {"X-Integration-Token": i["token"]}
    assert client.post(url, json={"event": "nope"}, headers=h).status_code == 422
    assert client.post(url, content=b"not json", headers=h).status_code == 400
    with SessionLocal() as db:
        inv = db.query(m.Invoice).filter(m.Invoice.status != "paid").first()
        iid = inv.id
    r = client.post(url, json={"event": "invoice.paid", "data": {"invoice_id": iid}}, headers=h)
    assert r.status_code == 202 and r.json()["applied"] == f"invoice {iid} marked paid"
    with SessionLocal() as db:
        assert db.get(m.Invoice, iid).status == "paid"
        assert db.query(m.BusEvent).filter(m.BusEvent.type == "integration.accounting.invoice.paid").count() == 1
    listed = as_("founder", "GET", "/api/integrations").json()["items"][0]
    assert listed["event_count"] == 1 and "token" not in listed and "token_hash" not in listed


def test_pause_rotate_test(as_, client):
    i = _make(as_, "git")
    url = f"/api/integrations/{i['id']}/webhook"
    h = {"X-Integration-Token": i["token"]}
    assert as_("founder", "POST", f"/api/integrations/{i['id']}/test").json()["accepted"]
    as_("founder", "PATCH", f"/api/integrations/{i['id']}", json={"status": "paused"})
    assert client.post(url, json={"event": "push"}, headers=h).status_code == 409
    as_("founder", "PATCH", f"/api/integrations/{i['id']}", json={"status": "active"})
    new = as_("founder", "POST", f"/api/integrations/{i['id']}/rotate").json()["token"]
    assert client.post(url, json={"event": "push"}, headers=h).status_code == 401
    assert client.post(url, json={"event": "push"}, headers={"X-Integration-Token": new}).status_code == 202
    assert as_("hr", "GET", "/api/integrations").status_code == 403


def test_security_headers(client):
    r = client.get("/api/meta")
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert "script-src 'self'" in r.headers["content-security-policy"] and r.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in client.get("/").headers["content-security-policy"]


def test_demo_accounts_cannot_do_dangerous_things_when_signin_is_on(as_, monkeypatch):
    monkeypatch.setenv("AURELIS_COGNITO_CLIENT_ID", "x")
    assert as_("founder", "POST", "/api/admin/reset").status_code == 403
    assert as_("founder", "POST", "/api/admin/export").status_code == 403
    assert as_("founder", "POST", "/api/admin/settings", json={}).status_code == 403
    assert as_("founder", "POST", "/api/integrations", json={"kind": "git", "name": "GitHub"}).status_code == 403
    assert as_("founder", "GET", "/api/dashboard").status_code == 200  # reading and normal work stay available
    monkeypatch.delenv("AURELIS_COGNITO_CLIENT_ID")
    assert as_("founder", "POST", "/api/integrations", json={"kind": "git", "name": "GitHub"}).status_code == 201


def test_task_patch_rejects_nulls_and_huge_ids(as_):
    assert as_("ops", "PATCH", "/api/tasks/1", json={"title": None}).status_code == 422
    assert as_("ops", "PATCH", "/api/tasks/1", json={"title": ""}).status_code == 422
    assert as_("ops", "PATCH", "/api/tasks/1", json={"priority": None}).status_code == 422
    assert as_("ops", "GET", "/api/projects/99999999999999999999").status_code in (404, 422)


def test_database_overload_answers_503_not_500(client, monkeypatch):
    from sqlalchemy.exc import OperationalError
    from backend.app import api
    def boom(*a, **k):
        raise OperationalError("select", {}, Exception("FATAL: remaining connection slots are reserved"))
    monkeypatch.setattr(api, "get_setting", boom)
    r = client.get("/api/meta")
    assert r.status_code == 503 and r.headers["retry-after"] == "2"


def test_rds_sessions_close_when_idle(monkeypatch):
    import sys, types
    from backend.app import db
    seen = {}
    fake = types.SimpleNamespace(connect=lambda **kw: seen.update(kw) or object())
    monkeypatch.setitem(sys.modules, "psycopg", fake)
    monkeypatch.setattr("backend.app.aws.secret_json", lambda arn: {"username": "u", "password": "p"})
    monkeypatch.setenv("AURELIS_DB_SECRET_ARN", "arn:x")
    monkeypatch.setenv("AURELIS_DB_HOST", "h")
    db._rds_connect()
    assert "idle_session_timeout" in seen["options"] and seen["sslmode"] == "require"
