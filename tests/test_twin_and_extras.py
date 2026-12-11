"""Digital twin (Business Execution Graph), planning board, investor readiness, reliability centre."""
from sqlalchemy import select
from backend.app import models as m


def test_twin_graph_built_from_records(as_, db):
    g = as_("founder", "GET", "/api/twin").json()
    ids = {n["id"] for n in g["nodes"]}
    active = db.scalars(select(m.Project).where(m.Project.status == "active")).all()
    assert {f"project:{p.id}" for p in active} <= ids
    assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])
    kinds = {e["kind"] for e in g["edges"]}
    assert {"contract", "assignment", "skill", "deployment", "model", "pipeline"} <= kinds
    # assignment edge weights equal stored confirmed hours
    a = db.scalars(select(m.Assignment).where(m.Assignment.status == "confirmed", m.Assignment.project_id == 1)).all()
    w = sum(e["weight"] for e in g["edges"] if e["kind"] == "assignment" and e["source"] == "project:1")
    assert abs(w - sum(x.hours_per_week for x in a)) < 1e-6


def test_twin_impact_of_employee_reaches_projects_and_customers(as_, db):
    bilal = db.scalars(select(m.Employee).where(m.Employee.name == "Bilal Raza")).one()
    r = as_("founder", "GET", f"/api/twin/impact?node=employee:{bilal.id}").json()
    types = {a["type"] for a in r["affected"]}
    assert "project" in types and "customer" in types
    assert r["metrics"]["hours_per_week_committed"] > 0 and r["simulate"]["scenario"] == "employee_unavailable"
    assert r["read_only"] is True


def test_twin_impact_reflects_live_changes(as_, db):
    before = as_("founder", "GET", "/api/twin/impact?node=project:1").json()["metrics"]["people"]
    a = db.scalars(select(m.Assignment).where(m.Assignment.project_id == 1, m.Assignment.status == "confirmed")).first()
    a.status = "cancelled"
    db.commit()
    after = as_("founder", "GET", "/api/twin/impact?node=project:1").json()["metrics"]["people"]
    assert after == before - 1


def test_twin_permissions_and_missing_node(as_):
    assert as_("researcher", "GET", "/api/twin").status_code == 403
    assert as_("founder", "GET", "/api/twin/impact?node=project:9999").status_code == 404


def test_sticky_notes(as_):
    n = as_("researcher", "POST", "/api/notes", json={"board": "ideas", "text": "Try distillation", "color": "blue"}).json()
    assert as_("researcher", "PATCH", f"/api/notes/{n['id']}", json={"x": 300, "y": 120}).json()["x"] == 300
    assert as_("growth", "DELETE", f"/api/notes/{n['id']}").status_code == 403
    assert as_("researcher", "DELETE", f"/api/notes/{n['id']}").status_code == 200


def test_investor_readiness_flags_missing(as_):
    r = as_("finance", "GET", "/api/investor").json()
    assert r["missing"] >= 1 and all(i["value"] is None for i in r["items"] if i["status"] == "missing")
    assert as_("growth", "GET", "/api/investor").status_code == 403


def test_prompt_promotion_gate(as_, db):
    bad = db.scalars(select(m.PromptVersion).where(m.PromptVersion.version == "v3", m.PromptVersion.name == "support-triage-router")).one()
    assert as_("ai_lead", "POST", f"/api/ai/prompts/{bad.id}/promote").status_code == 409
    good = db.scalars(select(m.PromptVersion).where(m.PromptVersion.version == "v5")).one()
    assert as_("ai_lead", "POST", f"/api/ai/prompts/{good.id}/promote").json()["status"] == "released"
    db.expire_all()
    v4 = db.scalars(select(m.PromptVersion).where(m.PromptVersion.version == "v4")).one()
    assert v4.status == "retired"


def test_incident_timeline(as_):
    inc = as_("ai_lead", "GET", "/api/ai/reliability").json()["incidents"][0]
    r = as_("ai_lead", "POST", f"/api/ai/incidents/{inc['id']}/update", json={"note": "RCA published", "status": "resolved"}).json()
    assert r["status"] == "resolved" and r["timeline"][-1]["note"] == "RCA published"
