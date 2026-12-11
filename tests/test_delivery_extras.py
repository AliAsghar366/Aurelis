"""Sprint plan, timesheets, compute cost per customer, measured impact, editable workflow re-gating."""
from datetime import date, timedelta
from sqlalchemy import select
from backend.app import models as m


def test_sprint_plan_covers_project_window_and_all_dated_tasks(as_, db):
    p = as_("founder", "GET", "/api/projects/1").json()
    sp = p["sprints"]
    assert sp[0]["start"] == p["start"] and sp[-1]["end"] == p["end"]
    for a, b in zip(sp, sp[1:]):
        assert date.fromisoformat(b["start"]) == date.fromisoformat(a["end"]) + timedelta(days=1)
    tasks = db.scalars(select(m.Task).where(m.Task.project_id == 1)).all()
    ms = {x.id: x.due for x in db.scalars(select(m.Milestone).where(m.Milestone.project_id == 1))}
    dated = [t for t in tasks if t.due or ms.get(t.milestone_id)]
    assert sum(s["tasks"] for s in sp) == len(dated)
    assert sum(1 for s in sp if s["status"] == "current") <= 1


def test_timesheet_logging_validation_and_permissions(as_):
    day = "2027-01-04"
    ok = as_("ops", "POST", "/api/time-entries", json={"employee_id": 1, "project_id": 1, "day": day, "hours": 6})
    assert ok.status_code == 201
    ts = as_("ops", "GET", "/api/timesheets?week_start=2027-01-04").json()
    assert ts["total_hours"] >= 6 and any(r["days"][0] >= 6 for r in ts["rows"])
    assert as_("ops", "POST", "/api/time-entries", json={"employee_id": 1, "project_id": 1, "day": "2027-02-01", "hours": 2}).status_code == 422
    assert as_("ops", "POST", "/api/time-entries", json={"employee_id": 1, "project_id": 1, "day": day, "hours": 13}).status_code == 422
    for _ in range(2):
        as_("ops", "POST", "/api/time-entries", json={"employee_id": 1, "project_id": 1, "day": day, "hours": 4})
    over = as_("ops", "POST", "/api/time-entries", json={"employee_id": 1, "project_id": 1, "day": day, "hours": 4})
    assert over.status_code == 422 and "Daily limit" in over.json()["detail"]
    assert as_("growth", "POST", "/api/time-entries", json={"employee_id": 1, "project_id": 1, "day": day, "hours": 1}).status_code == 403


def test_compute_cost_per_customer_reconciles_with_usage(as_):
    c = as_("founder", "GET", "/api/compute").json()
    assert c["customers"]
    total = sum(x["compute_usd"] for x in c["customers"])
    proj_usage = c["spend_30d_usd"]
    assert total <= proj_usage + 0.05  # unattributed usage (no project) is excluded
    for x in c["customers"]:
        if x["compute_pct_of_revenue"] is not None:
            assert abs(x["compute_pct_of_revenue"] - x["compute_usd"] / x["monthly_revenue_usd"] * 100) < 0.1


def test_impact_metrics_are_measured_and_read_only(as_, db):
    before = db.scalar(select(m.AuditEvent.id).order_by(m.AuditEvent.id.desc()))
    im = as_("founder", "GET", "/api/impact").json()
    assert im["commitment_check"]["elapsed_ms"] >= 0 and im["commitment_check"]["checks"] > 0
    assert 0 <= im["tasks"]["owner_and_date_pct"] <= 100
    db.expire_all()
    assert db.scalar(select(m.AuditEvent.id).order_by(m.AuditEvent.id.desc())) == before


def test_edited_workflow_is_regated_on_save(as_):
    d = as_("founder", "POST", "/api/workflows/compile", json={"text": "When a lead is created, assign growth, then notify the customer"}).json()["definition"]
    d["steps"].append({"type": "notify", "label": "Email the customer a quotation", "owner_role": "growth", "requires_approval": False})
    d["steps"].append({"type": "action", "label": "Purchase extra GPU hours", "owner_role": "ops", "requires_approval": False})
    saved = as_("founder", "POST", "/api/workflows", json={"description": "edited", "definition": d}).json()
    steps = saved["definition"]["steps"]
    assert steps[-1]["requires_approval"] and steps[-2]["requires_approval"]
    bad = dict(d, steps=[{"type": "condition", "label": "x", "owner_role": "ops"}])
    assert as_("founder", "POST", "/api/workflows", json={"description": "bad", "definition": bad}).status_code == 422
