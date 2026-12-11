"""Approval executors and event handlers: the only code paths that perform consequential actions."""
from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import models as m
from .core import executor, rejector, on_event, audit, request_approval, today
from .services import capacity as cap, commitment as commit_svc, compute as compute_svc


# ------------------------------------------------------------------ approval executors
@executor("commitment")
def _commitment(db: Session, ap: m.Approval, actor):
    opp = db.get(m.Opportunity, ap.entity_id)
    decision = ap.payload["decision"]
    if decision in ("accept", "accept_with_conditions"):
        opp.stage = "committed"
    elif decision == "reschedule":
        new = ap.payload.get("suggested_date")
        if new:
            opp.target_date = date.fromisoformat(new)
        opp.stage = "qualified"  # needs re-check against the proposed date
    else:
        opp.stage = "declined"
    audit(db, actor.label, "opportunity.decision", "opportunity", opp.id, {"decision": decision, "stage": opp.stage})
    return {"opportunity_id": opp.id, "decision": decision, "stage": opp.stage}


@rejector("commitment")
def _commitment_rej(db, ap, actor):
    opp = db.get(m.Opportunity, ap.entity_id)
    if opp and opp.stage == "review":
        opp.stage = "qualified"


@executor("capacity_review")
def _capacity(db: Session, ap: m.Approval, actor):
    applied = []
    for r in ap.payload.get("reassignments", []):
        t = db.get(m.Task, r["task_id"])
        if t and t.status != "done":
            t.assignee_id = r["to_employee_id"]
            applied.append({"task_id": t.id, "to": r["to_employee_name"]})
    audit(db, actor.label, "tasks.reassigned", "leave", ap.entity_id, {"applied": applied})
    return {"reassigned": applied}


@executor("spend")
def _spend(db: Session, ap: m.Approval, actor):
    p = ap.payload
    db.add(m.ComputeUsage(project_id=p.get("project_id"), resource=p["resource"], quantity=p["quantity"],
                          day=today(), note=f"Approved purchase #{ap.id}: {p.get('note', '')}"[:200]))
    audit(db, actor.label, "compute.purchase.executed", "approval", ap.id, p)
    return {"recorded": True, "cost_usd": p.get("cost_usd")}


@executor("customer_message")
def _message(db: Session, ap: m.Approval, actor):
    msg = db.get(m.Message, ap.entity_id)
    msg.status = "sent"  # demo: marks as sent; no real email is transmitted
    audit(db, actor.label, "message.sent", "message", msg.id, {"customer_id": msg.customer_id, "simulated": True})
    return {"sent": True, "simulated": True}


@rejector("customer_message")
def _message_rej(db, ap, actor):
    msg = db.get(m.Message, ap.entity_id)
    if msg:
        msg.status = "rejected"


@executor("model_release")
def _release(db: Session, ap: m.Approval, actor):
    mv = db.get(m.ModelVersion, ap.entity_id)
    mv.status = "released"
    mv.model.status = "production"
    return {"released": f"{mv.model.name} {mv.version}"}


@executor("workflow_activation")
def _wf(db: Session, ap: m.Approval, actor):
    wf = db.get(m.Workflow, ap.entity_id)
    wf.status = "active"
    return {"workflow": wf.name, "status": "active"}


# ------------------------------------------------------------------ event handlers
@on_event("leave.approved")
def capacity_review_on_leave(db: Session, ev: m.BusEvent):
    """Event-driven example from the blueprint: approved absence -> capacity analysis -> recommendation."""
    d = ev.detail
    leave = db.get(m.Leave, d["leave_id"])
    emp = leave.employee
    affected_tasks, affected_projects = [], {}
    window_end = leave.end
    for a in db.scalars(select(m.Assignment).where(m.Assignment.employee_id == emp.id, m.Assignment.status == "confirmed")):
        if a.end >= leave.start and a.start <= leave.end:
            affected_projects[a.project_id] = db.get(m.Project, a.project_id)
    reassign, unresolved = [], []
    for t in db.scalars(select(m.Task).where(m.Task.assignee_id == emp.id, m.Task.status != "done")):
        if t.project_id in affected_projects and (t.due is None or t.due >= leave.start):
            affected_tasks.append(t)
    for t in affected_tasks:
        subs = [e for e in db.scalars(select(m.Employee).where(m.Employee.status == "active", m.Employee.id != emp.id))
                if (e.skills or {}).get(t.skill, 0) >= cap.MIN_SKILL_LEVEL]
        subs = sorted(subs, key=lambda e: -cap.available_hours(db, e, leave.start, max(leave.end, leave.start + timedelta(days=14))))
        best = subs[0] if subs else None
        if best and cap.available_hours(db, best, leave.start, window_end) >= t.est_hours * 0.5:
            reassign.append({"task_id": t.id, "task": t.title, "project": affected_projects[t.project_id].name,
                             "from": emp.name, "to_employee_id": best.id, "to_employee_name": best.name})
        else:
            unresolved.append({"task_id": t.id, "task": t.title, "skill": t.skill})
    util = cap.utilization(db, leave.start, window_end)
    if not affected_tasks and not affected_projects:
        audit(db, "system", "capacity.review.none", "leave", leave.id, {"employee": emp.name, "note": "no confirmed work affected"})
        return
    summary = (f"{emp.name} is absent {leave.start} to {leave.end}. {len(affected_projects)} project(s) and "
               f"{len(affected_tasks)} open task(s) affected; {len(reassign)} can be reassigned, {len(unresolved)} have no cover. "
               f"Team utilisation in the window: {round((util['utilization'] or 0) * 100)}%.")
    request_approval(db, "capacity_review", f"Workload review: {emp.name} absence", summary,
                     {"leave_id": leave.id, "reassignments": reassign, "unresolved": unresolved,
                      "projects": [p.name for p in affected_projects.values()]},
                     {"trigger": f"event leave.approved #{ev.id}", "inputs": {"employee": emp.name, "start": str(leave.start), "end": str(leave.end)},
                      "rationale": "Deterministic: substitutes ranked by skill match and available hours in the window.",
                      "rule": "Reassign only when substitute has >=50% of the task's hours free."},
                     "leave", leave.id, "system")


# ------------------------------------------------------------------ HR & procurement gates
ONBOARDING_TEMPLATE = [("Laptop, accounts and access provisioned", "ops", 0), ("Sign contract and policy acknowledgements", "hr", 1),
                       ("Security & data-handling training", "hr", 3), ("Meet the team and assigned buddy", "ops", 3),
                       ("First project allocation reviewed", "ops", 7), ("30-day check-in", "hr", 30)]


@executor("hr_action")
def _hr_action(db: Session, ap: m.Approval, actor):
    c = db.get(m.Candidate, ap.entity_id)
    action = ap.payload["action"]
    if action == "reject":
        c.stage = "rejected"
        audit(db, actor.label, "candidate.rejected", "candidate", c.id, {"reason": ap.payload.get("reason", "")})
        return {"candidate_id": c.id, "stage": c.stage}
    # hire: create the employee record and a dated onboarding checklist
    e = m.Employee(name=c.name, title=c.role, department_id=c.department_id, skills=c.skills or {},
                   hourly_cost_usd=c.expected_hourly_usd, status="active")
    db.add(e)
    db.flush()
    start = today()
    for title, role, offset in ONBOARDING_TEMPLATE:
        db.add(m.OnboardingItem(employee_id=e.id, title=title, owner_role=role, due=start + timedelta(days=offset)))
    c.stage = "hired"
    audit(db, actor.label, "employee.hired", "employee", e.id, {"candidate_id": c.id, "title": c.role})
    return {"candidate_id": c.id, "employee_id": e.id, "onboarding_items": len(ONBOARDING_TEMPLATE)}


@rejector("hr_action")
def _hr_action_rej(db, ap, actor):
    audit(db, actor.label, "hr_action.declined", "candidate", ap.entity_id, {"action": ap.payload.get("action")})


@executor("purchase_order")
def _po(db: Session, ap: m.Approval, actor):
    po = db.get(m.PurchaseOrder, ap.entity_id)
    po.status = "approved"
    audit(db, actor.label, "purchase_order.approved", "purchase_order", po.id, {"total_usd": po.total_usd})
    return {"purchase_order_id": po.id, "status": po.status}


@rejector("purchase_order")
def _po_rej(db, ap, actor):
    po = db.get(m.PurchaseOrder, ap.entity_id)
    if po and po.status == "pending":
        po.status = "rejected"
