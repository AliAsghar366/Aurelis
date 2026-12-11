"""Blueprint section 13: minimum test scenarios (commitment logic, permissions, approval gates)."""
from datetime import timedelta
from backend.app import models as m
from backend.app.core import today, verify_audit_chain
from backend.app.services import commitment, capacity, compute as compute_svc
from sqlalchemy import select


def opp(db):
    return db.scalars(select(m.Opportunity).where(m.Opportunity.title.like("Document-processing%"))).one()


# ---- opportunity / customer -------------------------------------------------
def test_opportunity_create_edit_link_customer(as_):
    cid = as_("growth", "GET", "/api/customers").json()[1]["id"]
    r = as_("growth", "POST", "/api/opportunities", json={"customer_id": cid, "title": "New demo deal", "value_usd": 9000,
                                                          "target_date": str(today() + timedelta(weeks=8)), "effort": {"nlp": 40}})
    assert r.status_code == 201 and r.json()["customer_id"] == cid
    oid = r.json()["id"]
    r = as_("growth", "PATCH", f"/api/opportunities/{oid}", json={"value_usd": 12000})
    assert r.json()["value_usd"] == 12000


def test_invalid_opportunity_rejected(as_):
    r = as_("growth", "POST", "/api/opportunities", json={"customer_id": 1, "title": "x", "value_usd": -5, "target_date": "2020-01-01"})
    assert r.status_code == 422
    r = as_("growth", "POST", "/api/opportunities", json={"customer_id": 999, "title": "Valid title", "value_usd": 5, "target_date": str(today() + timedelta(days=60))})
    assert r.status_code == 404


# ---- commitment engine ------------------------------------------------------
def test_commitment_baseline_is_deterministic_with_evidence(db):
    a = commitment.evaluate(db, opp(db))
    b = commitment.evaluate(db, opp(db))
    assert a == b
    assert a["recommendation"] == "accept_with_conditions"
    assert a["rule_ids"] == ["R4"] and a["assumptions"]["utilization_target"] == 0.85
    assert a["financials"]["margin_pct"] > 12 and a["checks"]


def test_recommendation_changes_when_capacity_changes(db):
    base = commitment.evaluate(db, opp(db))
    bilal = db.scalars(select(m.Employee).where(m.Employee.name == "Bilal Raza")).one()
    leave = [(bilal.id, today() + timedelta(days=14), today() + timedelta(days=35))]
    after = commitment.evaluate(db, opp(db), extra_leave=leave)
    assert after["coverage"]["nlp"]["ratio"] < base["coverage"]["nlp"]["ratio"]
    assert after["recommendation"] == "reschedule" and after["suggested_date"]


def test_recommendation_changes_with_deadline_and_cost_assumptions(db):
    o = opp(db)
    tight = commitment.evaluate(db, o, {"target_date": today() + timedelta(weeks=4)})
    assert tight["recommendation"] in ("decline", "reschedule")
    pricey = commitment.evaluate(db, o, {"gpu_rate_multiplier": 6, "api_rate_multiplier": 6})
    assert pricey["financials"]["compute_usd"] > 5 * commitment.evaluate(db, o)["financials"]["compute_usd"] * .9
    assert any("Compute" in c for c in pricey["conditions"]) or pricey["recommendation"] == "decline"


def test_effort_overload_declines(db):
    r = commitment.evaluate(db, opp(db), {"effort_multiplier": 3})
    assert r["recommendation"] == "decline" and r["rule_ids"] == ["R1"]


# ---- approval gates ---------------------------------------------------------
def _request(as_, oid, decision="accept_with_conditions"):
    assert as_("growth", "POST", f"/api/opportunities/{oid}/commitment-check").status_code == 200
    r = as_("growth", "POST", f"/api/opportunities/{oid}/request-decision", json={"decision": decision})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_unapproved_action_cannot_execute(as_, db):
    oid = opp(db).id
    aid = _request(as_, oid)
    # project cannot be created before approval
    assert as_("ops", "POST", f"/api/opportunities/{oid}/create-project").status_code == 409
    # non-founder cannot decide
    assert as_("growth", "POST", f"/api/approvals/{aid}/decide", json={"approve": True}).status_code == 403
    assert as_("finance", "POST", f"/api/approvals/{aid}/decide", json={"approve": True}).status_code == 403
    db.expire_all()
    assert db.get(m.Opportunity, oid).stage == "review"


def test_full_flow_opportunity_to_project_with_audit(as_, db):
    oid = opp(db).id
    aid = _request(as_, oid)
    r = as_("founder", "POST", f"/api/approvals/{aid}/decide", json={"approve": True, "note": "ok"})
    assert r.json()["status"] == "executed"
    plan = as_("growth", "POST", f"/api/opportunities/{oid}/draft-plan")
    assert plan.status_code == 200 and plan.json()["label"].startswith("Template")
    p = as_("ops", "POST", f"/api/opportunities/{oid}/create-project")
    assert p.status_code == 201
    pid = p.json()["id"]
    prop = as_("ops", "POST", f"/api/projects/{pid}/propose-allocation").json()
    assert prop["assignments"]
    assert as_("ops", "POST", f"/api/projects/{pid}/confirm-allocation").json()["tasks_assigned"] > 0
    detail = as_("founder", "GET", f"/api/projects/{pid}").json()
    assert detail["milestones"] and detail["tasks"] and detail["financials"]
    assert all(t["assignee_id"] for t in detail["tasks"] if t["skill"])
    actions = [a["action"] for a in as_("founder", "GET", "/api/audit?limit=200").json()]
    for needed in ("recommendation.generated", "approval.requested", "approval.approved", "approval.executed", "project.created", "allocation.confirmed"):
        assert needed in actions
    assert as_("founder", "GET", "/api/audit/verify").json()["valid"] is True


def test_rejection_creates_audit_and_blocks(as_, db):
    oid = opp(db).id
    aid = _request(as_, oid)
    r = as_("founder", "POST", f"/api/approvals/{aid}/decide", json={"approve": False, "note": "too risky"})
    assert r.json()["status"] == "rejected"
    assert as_("ops", "POST", f"/api/opportunities/{oid}/create-project").status_code == 409
    assert as_("founder", "POST", f"/api/approvals/{aid}/decide", json={"approve": True}).status_code == 409  # already decided
    acts = [a["action"] for a in as_("founder", "GET", "/api/audit").json()]
    assert "approval.rejected" in acts


def test_decision_requires_evidence_first(as_, db):
    oid = opp(db).id
    r = as_("growth", "POST", f"/api/opportunities/{oid}/request-decision", json={"decision": "accept"})
    assert r.status_code == 409


def test_customer_message_needs_approval(as_, db):
    oid = opp(db).id
    msg = as_("growth", "POST", f"/api/opportunities/{oid}/draft-quote").json()
    assert msg["status"] == "draft"
    ap = as_("growth", "POST", f"/api/messages/{msg['id']}/submit").json()
    db.expire_all()
    assert db.get(m.Message, msg["id"]).status == "pending_approval"
    as_("founder", "POST", f"/api/approvals/{ap['id']}/decide", json={"approve": True})
    db.expire_all()
    assert db.get(m.Message, msg["id"]).status == "sent"


def test_compute_purchase_needs_approval_then_records(as_, db):
    before = db.scalars(select(m.ComputeUsage)).all().__len__()
    ap = as_("ai_lead", "POST", "/api/compute/purchase-request", json={"resource": "gpu_a100_hour", "quantity": 100, "project_id": 1}).json()
    db.expire_all()
    assert len(db.scalars(select(m.ComputeUsage)).all()) == before  # nothing executed yet
    assert as_("ai_lead", "POST", f"/api/approvals/{ap['id']}/decide", json={"approve": True}).status_code == 403
    assert as_("finance", "POST", f"/api/approvals/{ap['id']}/decide", json={"approve": True}).json()["status"] == "executed"
    db.expire_all()
    assert len(db.scalars(select(m.ComputeUsage)).all()) == before + 1


# ---- tasks / kanban ---------------------------------------------------------
def test_tasks_assign_and_move_kanban(as_):
    pid = 1
    tasks = as_("ops", "GET", f"/api/projects/{pid}").json()["tasks"]
    todo = [t for t in tasks if t["status"] == "todo" and not t["depends_on"]] or [t for t in tasks if t["status"] == "todo"]
    t = as_("ops", "POST", f"/api/projects/{pid}/tasks", json={"title": "Write handover notes", "est_hours": 4}).json()
    assert as_("ops", "PATCH", f"/api/tasks/{t['id']}", json={"assignee_id": 2, "status": "in_progress"}).json()["status"] == "in_progress"
    assert as_("ops", "PATCH", f"/api/tasks/{t['id']}", json={"status": "done"}).json()["status"] == "done"
    assert as_("ops", "PATCH", f"/api/tasks/{t['id']}", json={"status": "bogus"}).status_code == 422


def test_dependency_blocks_task(as_, db):
    t = db.scalars(select(m.Task).where(m.Task.depends_on.is_not(None), m.Task.status == "todo")).first()
    dep = db.get(m.Task, t.depends_on)
    assert dep.status != "done"
    assert as_("ops", "PATCH", f"/api/tasks/{t.id}", json={"status": "done"}).status_code == 409


# ---- capacity / absence event ----------------------------------------------
def test_capacity_changes_with_availability(as_, db):
    from backend.app.services import capacity as cap
    e = db.scalars(select(m.Employee).where(m.Employee.name == "Hamza Khan")).one()
    s, f = today(), today() + timedelta(weeks=4)
    before = cap.available_hours(db, e, s, f)
    after = cap.available_hours(db, e, s, f, extra_leave=[(e.id, s, f)])
    assert before > 0 and after == 0


def test_absence_event_triggers_workload_review(as_, db):
    pending = [l for l in as_("hr", "GET", "/api/leaves").json() if l["status"] == "pending"][0]
    n0 = len([a for a in as_("founder", "GET", "/api/approvals?status=pending").json()])
    assert as_("growth", "POST", f"/api/leaves/{pending['id']}/decide", json={"approve": True}).status_code == 403
    r = as_("hr", "POST", f"/api/leaves/{pending['id']}/decide", json={"approve": True})
    assert r.status_code == 200
    reviews = [a for a in as_("ops", "GET", "/api/approvals?status=pending").json() if a["kind"] == "capacity_review"]
    assert reviews and reviews[0]["evidence"]["trigger"].startswith("event leave.approved")
    ev = as_("founder", "GET", "/api/events").json()
    assert ev[0]["type"] == "leave.approved" and ev[0]["handled"] is True
    # ops (not hr) approves and tasks are reassigned
    ap = reviews[0]
    out = as_("ops", "POST", f"/api/approvals/{ap['id']}/decide", json={"approve": True}).json()
    assert out["status"] == "executed"
    for rr in ap["payload"]["reassignments"]:
        assert as_("ops", "GET", "/api/projects/1").status_code == 200
    db.expire_all()
    for rr in ap["payload"]["reassignments"]:
        assert db.get(m.Task, rr["task_id"]).assignee_id == rr["to_employee_id"]


# ---- compute economics ------------------------------------------------------
def test_compute_cost_is_usage_times_rate(db):
    p = db.get(m.Project, 1)
    expected = sum(u.quantity * {"gpu_a100_hour": 3.2, "api_mtokens": 9.0}[u.resource] for u in db.scalars(select(m.ComputeUsage).where(m.ComputeUsage.project_id == 1)))
    assert abs(compute_svc.project_compute(db, p)["spent_usd"] - round(expected, 2)) < 0.01
    r = db.scalars(select(m.ComputeRate).where(m.ComputeRate.resource == "gpu_a100_hour")).one()
    r.rate_usd = 6.4
    db.flush()
    assert compute_svc.project_compute(db, p)["spent_usd"] > expected
    db.rollback()


# ---- dashboard reconciliation ----------------------------------------------
def test_dashboard_reconciles_with_records(as_, db):
    d = as_("founder", "GET", "/api/dashboard").json()
    open_val = sum(o.value_usd for o in db.scalars(select(m.Opportunity)) if o.stage in ("lead", "qualified", "review", "committed"))
    assert d["kpis"]["pipeline_open_usd"]["value"] == round(open_val)
    assert d["kpis"]["active_projects"]["value"] == db.scalars(select(m.Project).where(m.Project.status == "active")).all().__len__()
    assert d["kpis"]["forecast_accuracy"]["value"] is None  # never fabricated
    bi = as_("finance", "GET", "/api/bi").json()
    assert abs(sum(p["value_usd"] for p in bi["pipeline"]) - sum(o.value_usd for o in db.scalars(select(m.Opportunity)))) < 0.01


# ---- permissions ------------------------------------------------------------
def test_restricted_roles_cannot_access(as_):
    assert as_("researcher", "GET", "/api/finance").status_code == 403
    assert as_("hr", "GET", "/api/finance").status_code == 403
    assert as_("cs", "POST", "/api/opportunities", json={}).status_code == 403
    assert as_("growth", "POST", "/api/finance/expenses", json={"category": "x", "amount_usd": 1}).status_code == 403
    assert as_("researcher", "GET", "/api/audit").status_code == 403
    assert as_("ops", "POST", "/api/admin/settings", json={"autonomy_mode": "bounded"}).status_code == 403
    assert as_("hr", "POST", "/api/leaves", json={"employee_id": 1, "start": "2027-02-01", "end": "2027-01-01"}).status_code == 422


def test_no_persona_is_unauthorised(client):
    assert client.get("/api/dashboard").status_code == 401
    assert client.get("/api/dashboard", headers={"X-Persona": "999"}).status_code == 401


def test_internal_event_endpoint_needs_secret(client):
    assert client.post("/api/internal/events/1/process").status_code == 403


# ---- simulator --------------------------------------------------------------
def test_simulator_is_read_only_and_exposes_assumptions(as_, db):
    snap = lambda: (db.scalars(select(m.Assignment)).all().__len__(), db.scalars(select(m.AuditEvent)).all().__len__(), db.scalars(select(m.Invoice)).all().__len__())
    s0 = snap()
    for body in [{"scenario": "gpu_price", "params": {"pct": 50}}, {"scenario": "api_usage", "params": {"multiplier": 2}},
                 {"scenario": "lose_customer", "params": {"customer_id": 5}}, {"scenario": "delay_project", "params": {"project_id": 1, "weeks": 6}},
                 {"scenario": "employee_unavailable", "params": {"employee_id": 2, "weeks": 4}}]:
        r = as_("founder", "POST", "/api/simulate", json=body)
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["read_only"] and j["assumptions"] and j["before"] and j["after"]
    db.expire_all()
    assert snap() == s0
    g = as_("founder", "POST", "/api/simulate", json={"scenario": "gpu_price", "params": {"pct": 100}}).json()
    assert g["after"]["monthly_costs_usd"] > g["before"]["monthly_costs_usd"]
    c = as_("founder", "POST", "/api/simulate", json={"scenario": "lose_customer", "params": {"customer_id": 5}}).json()
    assert c["after"]["monthly_revenue_usd"] < c["before"]["monthly_revenue_usd"]
    assert as_("founder", "POST", "/api/simulate", json={"scenario": "lose_customer", "params": {"customer_id": 9999}}).status_code == 422
    assert as_("cs", "POST", "/api/simulate", json={"scenario": "gpu_price"}).status_code == 403


# ---- AI boundaries ---------------------------------------------------------
def test_ai_output_is_validated_and_gates_enforced():
    from backend.app.services import ai
    wf = ai.compile_workflow("When a customer deployment goes degraded, create a support task, then send an email to the customer, then approve a refund over $500.")
    steps = wf["definition"]["steps"]
    assert wf["ai_generated"] is False
    assert any(s["type"] == "notify" and s["requires_approval"] for s in steps)  # customer-facing => gated
    import pytest
    with pytest.raises(Exception):
        ai.WorkflowDef.model_validate({"name": "x", "trigger": "y", "steps": [{"type": "hack", "label": "z"}]})


def test_workflow_must_be_tested_before_activation(as_):
    comp = as_("ops", "POST", "/api/workflows/compile", json={"text": "When a new lead is created, assign it to growth, then notify the customer with a quotation."}).json()
    wf = as_("ops", "POST", "/api/workflows", json={"description": "x", "definition": comp["definition"]}).json()
    assert as_("ops", "POST", f"/api/workflows/{wf['id']}/request-activation").status_code == 409
    t = as_("ops", "POST", f"/api/workflows/{wf['id']}/test").json()
    assert t["dry_run"] and t["approval_gates"] >= 1
    ap = as_("ops", "POST", f"/api/workflows/{wf['id']}/request-activation").json()
    assert as_("ops", "POST", f"/api/approvals/{ap['id']}/decide", json={"approve": True}).status_code == 200


def test_manual_autonomy_mode_disables_ai(as_):
    assert as_("founder", "POST", "/api/admin/settings", json={"autonomy_mode": "manual"}).status_code == 200
    assert as_("ops", "POST", "/api/workflows/compile", json={"text": "When something happens do a thing please."}).status_code == 409


def test_model_release_needs_approved_dataset(as_, db):
    # Logistics Doc Parser 0.1 uses the unapproved dataset
    v = db.scalars(select(m.ModelVersion).where(m.ModelVersion.version == "0.1")).one()
    assert as_("ai_lead", "POST", f"/api/ai/model-versions/{v.id}/request-release").status_code == 409


def test_reproducibility_required_for_handoff(as_, db):
    e = db.scalars(select(m.Experiment).where(m.Experiment.reproducible == False, m.Experiment.stage == "experiment")).first()  # noqa: E712
    assert as_("researcher", "POST", f"/api/research/{e.id}/advance").status_code in (200,)  # experiment -> finding ok
    for _ in range(3):
        r = as_("researcher", "POST", f"/api/research/{e.id}/advance")
    assert r.status_code == 409


# ---- empty / failure states -------------------------------------------------
def test_empty_and_missing_states(as_):
    assert as_("founder", "GET", "/api/projects/9999").status_code == 404
    assert as_("founder", "GET", "/api/knowledge?q=zzzzzzzz").json() == []
    assert as_("founder", "GET", "/api/search?q=zzzzzzzz").json() == []
    assert as_("ops", "POST", "/api/projects/9999/propose-allocation").status_code == 404


def test_audit_chain_detects_tampering(as_, db):
    assert verify_audit_chain(db)["valid"]
    ev = db.scalars(select(m.AuditEvent)).first()
    ev.detail = {"tampered": True}
    db.commit()
    assert verify_audit_chain(db)["valid"] is False
