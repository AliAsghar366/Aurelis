"""People & HR, procurement, risk & compliance, objectives, invoice extraction, PKR display."""
from sqlalchemy import select
from backend.app import models as m
from backend.app.api_extra import extract_invoice


def _approve(as_, ap_id, role="founder"):
    return as_(role, "POST", f"/api/approvals/{ap_id}/decide", json={"approve": True, "note": "ok"})


# ---------------------------------------------------------------- HR
def test_attendance_summary_and_recording(as_):
    a = as_("hr", "GET", "/api/hr/attendance?days=14").json()
    assert len(a["days"]) == 14 and a["rows"]
    row = a["rows"][0]
    assert len(row["cells"]) == 14 and (row["attendance_pct"] is None or 0 <= row["attendance_pct"] <= 100)
    emp = row["employee_id"]
    r = as_("hr", "POST", "/api/hr/attendance", json={"employee_id": emp, "day": "2027-01-04", "status": "remote", "shift": "evening"})
    assert r.status_code == 201
    again = as_("hr", "POST", "/api/hr/attendance", json={"employee_id": emp, "day": "2027-01-04", "status": "present"})
    assert again.status_code == 201 and again.json()["id"] == r.json()["id"]  # upsert, not duplicate
    assert as_("hr", "POST", "/api/hr/attendance", json={"employee_id": emp, "day": "2027-02-01", "status": "present"}).status_code == 422
    assert as_("growth", "GET", "/api/hr/attendance").status_code == 403
    assert as_("ops", "POST", "/api/hr/attendance", json={"employee_id": emp, "day": "2027-01-04", "status": "present"}).status_code == 403


def test_rejecting_applicant_requires_founder_approval(as_, db):
    c = db.scalars(select(m.Candidate).where(m.Candidate.stage == "screen")).first()
    assert as_("hr", "POST", f"/api/hr/candidates/{c.id}/decision", json={"action": "reject", "reason": ""}).status_code == 422
    r = as_("hr", "POST", f"/api/hr/candidates/{c.id}/decision", json={"action": "reject", "reason": "Skills do not match the role"})
    assert r.status_code == 201
    db.expire_all()
    assert db.get(m.Candidate, c.id).stage == "screen"  # nothing happens before approval
    assert as_("hr", "POST", f"/api/hr/candidates/{c.id}/decision", json={"action": "reject", "reason": "duplicate request"}).status_code == 409
    assert _approve(as_, r.json()["id"], role="hr").status_code == 403  # HR cannot approve its own sensitive action
    assert _approve(as_, r.json()["id"]).status_code == 200
    db.expire_all()
    assert db.get(m.Candidate, c.id).stage == "rejected"


def test_hire_creates_employee_with_onboarding_after_approval(as_, db):
    c = db.scalars(select(m.Candidate).where(m.Candidate.stage == "interview")).first()
    assert as_("hr", "POST", f"/api/hr/candidates/{c.id}/decision", json={"action": "hire"}).status_code == 409  # not at offer
    assert as_("hr", "POST", f"/api/hr/candidates/{c.id}/advance", json={"score": 8}).json()["stage"] == "offer"
    n_before = db.scalar(select(m.Employee.id).order_by(m.Employee.id.desc()))
    ap = as_("hr", "POST", f"/api/hr/candidates/{c.id}/decision", json={"action": "hire"}).json()
    assert ap["evidence"]["monthly_payroll_usd"] > 0
    res = _approve(as_, ap["id"]).json()
    db.expire_all()
    e = db.get(m.Employee, res["result"]["employee_id"])
    assert e.id > n_before and e.name == c.name and e.skills == c.skills
    assert len(db.scalars(select(m.OnboardingItem).where(m.OnboardingItem.employee_id == e.id)).all()) == res["result"]["onboarding_items"]
    ob = as_("hr", "GET", "/api/hr/onboarding").json()
    assert any(g["employee_id"] == e.id for g in ob)


def test_training_completion_raises_skill(as_, db):
    t = db.scalars(select(m.Training).where(m.Training.status != "completed", m.Training.skill != "")).first()
    before = (db.get(m.Employee, t.employee_id).skills or {}).get(t.skill, 1)
    r = as_("hr", "PATCH", f"/api/hr/training/{t.id}", json={"status": "completed"}).json()
    assert r["skill_raised"][t.skill] == min(5, before + 1)
    db.expire_all()
    assert db.get(m.Employee, t.employee_id).skills[t.skill] == min(5, before + 1)
    assert as_("hr", "PATCH", f"/api/hr/training/{t.id}", json={"status": "in_progress"}).status_code == 409


# ---------------------------------------------------------------- procurement
def test_purchase_order_needs_approval_before_receipt(as_, db):
    p = as_("ops", "GET", "/api/procurement").json()
    item = next(i for i in p["inventory"] if i["low_stock"])
    po = as_("ops", "POST", "/api/procurement/orders", json={"vendor_id": p["vendors"][0]["id"], "item_id": item["id"], "quantity": 2}).json()
    assert po["status"] == "pending" and po["total_usd"] == round(item["unit_cost_usd"] * 2, 2)
    assert as_("ops", "POST", f"/api/procurement/orders/{po['id']}/receive").status_code == 409
    ap = db.scalars(select(m.Approval).where(m.Approval.kind == "purchase_order", m.Approval.entity_id == po["id"])).one()
    assert _approve(as_, ap.id, role="ops").status_code == 403
    assert _approve(as_, ap.id, role="finance").status_code == 200
    rec = as_("ops", "POST", f"/api/procurement/orders/{po['id']}/receive").json()
    assert rec["stock_now"] == item["quantity"] + 2
    exp = db.get(m.Expense, rec["expense_id"])
    assert exp.category == "Procurement" and exp.amount_usd == po["total_usd"]
    assert as_("growth", "POST", "/api/procurement/orders", json={"vendor_id": 1, "item_id": 1, "quantity": 1}).status_code == 403


def test_rejected_purchase_order(as_, db):
    p = as_("ops", "GET", "/api/procurement").json()
    po = as_("ops", "POST", "/api/procurement/orders", json={"vendor_id": p["vendors"][0]["id"], "item_id": p["inventory"][0]["id"], "quantity": 1}).json()
    ap = db.scalars(select(m.Approval).where(m.Approval.kind == "purchase_order", m.Approval.entity_id == po["id"])).one()
    as_("finance", "POST", f"/api/approvals/{ap.id}/decide", json={"approve": False, "note": "not now"})
    db.expire_all()
    assert db.get(m.PurchaseOrder, po["id"]).status == "rejected"


# ---------------------------------------------------------------- compliance
def test_compliance_overview_and_actions(as_, db):
    c = as_("finance", "GET", "/api/compliance").json()
    assert all(r["score"] == r["likelihood"] * r["impact"] for r in c["risks"])
    assert c["summary"]["high_risks"] == sum(1 for r in c["risks"] if r["score"] >= 15 and r["status"] != "closed")
    no_mit = next(r for r in c["risks"] if not r["mitigation"])
    assert as_("finance", "PATCH", f"/api/compliance/risks/{no_mit['id']}", json={"status": "closed"}).status_code == 422
    assert as_("finance", "PATCH", f"/api/compliance/risks/{no_mit['id']}", json={"status": "closed", "mitigation": "DPA signed"}).json()["status"] == "closed"
    new = as_("ops", "POST", "/api/compliance/risks", json={"title": "Single region hosting", "category": "security", "likelihood": 3, "impact": 5, "owner_role": "ops"}).json()
    assert new["score"] == 15 and new["level"] == "high"
    task = next(t for t in c["tasks"] if t["status"] == "open")
    assert as_("ops", "POST", f"/api/compliance/tasks/{task['id']}/complete", json={"evidence": ""}).status_code == 422
    assert as_("ops", "POST", f"/api/compliance/tasks/{task['id']}/complete", json={"evidence": "Signed copies in drive"}).json()["status"] == "done"
    assert as_("growth", "GET", "/api/compliance").status_code == 403
    assert as_("hr", "POST", "/api/compliance/risks", json={"title": "x" * 5, "category": "people", "likelihood": 1, "impact": 1, "owner_role": "hr"}).status_code == 403


def test_access_review_records_finding_without_changing_permissions(as_, db):
    before = as_("founder", "GET", "/api/admin/permissions").json()
    assert as_("ops", "POST", "/api/compliance/access-reviews", json={"user_id": 7, "outcome": "flagged"}).status_code == 201
    acc = {a["user_id"]: a for a in as_("ops", "GET", "/api/compliance").json()["access"]}
    assert acc[7]["outcome"] == "flagged" and acc[7]["due"] is False
    assert as_("founder", "GET", "/api/admin/permissions").json() == before


def test_retention_is_dry_run(as_, db):
    n = db.scalar(select(m.AuditEvent.id).order_by(m.AuditEvent.id.desc()))
    ret = as_("founder", "GET", "/api/compliance").json()["retention"]
    assert {r["dataset"] for r in ret} == {"bus_events", "time_entries", "attendance", "audit_events"}
    assert all(r["eligible_for_purge"] <= r["records"] for r in ret)
    assert db.scalar(select(m.AuditEvent.id).order_by(m.AuditEvent.id.desc())) == n


def test_policy_acknowledgement_once_per_user(as_):
    pols = as_("cs", "GET", "/api/policies").json()
    pending = next(p for p in pols if not p["acknowledged"])
    assert as_("cs", "POST", f"/api/policies/{pending['id']}/ack").status_code == 201
    assert as_("cs", "POST", f"/api/policies/{pending['id']}/ack").status_code == 409
    after = next(p for p in as_("cs", "GET", "/api/policies").json() if p["id"] == pending["id"])
    assert after["acknowledged"] and after["acks"] == pending["acks"] + 1


# ---------------------------------------------------------------- objectives
def test_objectives_live_krs_match_records_and_are_read_only(as_):
    objs = as_("growth", "GET", "/api/objectives").json()
    dash = as_("founder", "GET", "/api/dashboard").json()
    live = [k for o in objs for k in o["key_results"] if k["metric"] == "live:monthly_revenue_usd"][0]
    assert abs(live["current"] - dash["run_rate"]["monthly_revenue_usd"]) < 1
    oid = next(o["id"] for o in objs if any(k["metric"].startswith("live:") for k in o["key_results"]))
    assert as_("founder", "PATCH", f"/api/objectives/{oid}/kr/0", json={"current": 1}).status_code == 409
    manual = next(o for o in objs if o["key_results"][0]["metric"] == "manual")
    r = as_("ops", "PATCH", f"/api/objectives/{manual['id']}/kr/0", json={"current": 12})
    assert r.status_code == 200
    assert as_("growth", "PATCH", f"/api/objectives/{manual['id']}/kr/0", json={"current": 1}).status_code == 403


# ---------------------------------------------------------------- invoice extraction & PKR
def test_invoice_extraction_usd_and_pkr():
    usd = extract_invoice("CloudCore Hosting\nInvoice No: INV-2027-0042\nDate: 2027-01-02\nGPU hosting January\nSubtotal 3,000.00\nTotal: $3,240.50", 280)
    d = usd["draft"]
    assert d["vendor"] == "CloudCore Hosting" and d["invoice_number"] == "INV-2027-0042" and d["date"] == "2027-01-02"
    assert d["amount"] == 3240.50 and d["currency"] == "USD" and d["category"] == "Cloud" and not usd["missing"]
    pkr = extract_invoice("From: LegalEase Advisors\nInvoice # LE-88\n12 Dec 2026\nAmount due: Rs. 140,000", 280)
    p = pkr["draft"]
    assert p["currency"] == "PKR" and p["amount"] == 140000 and p["amount_usd"] == 500.0 and p["date"] == "2026-12-12" and p["category"] == "Legal"
    bad = extract_invoice("hello there this has no numbers", 280)
    assert set(bad["missing"]) >= {"amount", "date"}


def test_extraction_endpoint_creates_no_records(as_, db):
    n = db.scalar(select(m.Expense.id).order_by(m.Expense.id.desc()))
    r = as_("finance", "POST", "/api/finance/extract-invoice", json={"text": "Vendor: X Ltd\nInvoice 77A\nTotal 100"})
    assert r.status_code == 200 and r.json()["status"] == "needs_review"
    assert db.scalar(select(m.Expense.id).order_by(m.Expense.id.desc())) == n
    assert as_("growth", "POST", "/api/finance/extract-invoice", json={"text": "Vendor: X Ltd\nTotal 100"}).status_code == 403


def test_pkr_rate_in_meta_and_founder_only(as_):
    assert as_("cs", "GET", "/api/meta").json()["pkr_per_usd"] == 280
    assert as_("finance", "POST", "/api/admin/settings", json={"pkr_per_usd": 300}).status_code == 403
    assert as_("founder", "POST", "/api/admin/settings", json={"pkr_per_usd": 300}).status_code == 200
    assert as_("cs", "GET", "/api/meta").json()["pkr_per_usd"] == 300
