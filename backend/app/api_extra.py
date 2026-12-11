"""People & HR, procurement & inventory, risk & compliance, strategic objectives, invoice extraction.

Same rules as the core API: backend permission check -> validation -> deterministic rule -> audit.
Consequential actions (hiring, rejecting applicants, purchases) only happen through approval executors.
"""
import re
from datetime import date, datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from . import models as m
from .core import Actor, require, current_actor, has_perm, audit, today, get_setting, request_approval, ROLE_PERMS
from .db import get_db
from .services import finance as fin

router = APIRouter(prefix="/api")


def _d(o, **extra):
    from .api import to_dict
    return to_dict(o, extra or None)


def _get(db, model, id_, lock=False):
    o = db.get(model, id_, with_for_update=lock)
    if not o:
        raise HTTPException(404, f"{model.__name__} {id_} not found")
    return o


def _pending(db, kind: str, entity: str, entity_id: int) -> bool:
    return db.scalar(select(func.count()).select_from(m.Approval).where(
        m.Approval.kind == kind, m.Approval.entity == entity, m.Approval.entity_id == entity_id,
        m.Approval.status == "pending")) > 0


# ================================================================== People & HR
ATT_STATUSES = ("present", "remote", "absent", "leave")
SHIFTS = ("day", "evening", "support")
STAGES = ["applied", "screen", "interview", "offer"]


@router.get("/hr/attendance")
def attendance(days: int = 14, actor: Actor = Depends(require("view.hr")), db: Session = Depends(get_db)):
    days = max(1, min(days, 31))
    t = today()
    start = t - timedelta(days=days - 1)
    emps = list(db.scalars(select(m.Employee).where(m.Employee.status == "active").order_by(m.Employee.name)))
    recs = {(a.employee_id, a.day): a for a in db.scalars(select(m.Attendance).where(m.Attendance.day >= start, m.Attendance.day <= t))}
    day_list = [start + timedelta(days=i) for i in range(days)]
    rows = []
    for e in emps:
        cells = []
        for d in day_list:
            a = recs.get((e.id, d))
            cells.append({"day": d.isoformat(), "status": a.status if a else ("weekend" if d.weekday() >= 5 else "missing"),
                          "shift": a.shift if a else None})
        worked = [c for c in cells if c["status"] in ("present", "remote")]
        expected = [c for c in cells if c["status"] != "weekend"]
        rows.append({"employee_id": e.id, "employee": e.name, "cells": cells,
                     "attendance_pct": round(len(worked) / len(expected) * 100, 1) if expected else None,
                     "absences": sum(1 for c in cells if c["status"] == "absent")})
    today_cells = [r["cells"][-1] for r in rows]
    summary = {s: sum(1 for c in today_cells if c["status"] == s) for s in ATT_STATUSES + ("missing", "weekend")}
    shifts = {s: sum(1 for c in today_cells if c["shift"] == s and c["status"] in ("present", "remote")) for s in SHIFTS}
    return {"days": [d.isoformat() for d in day_list], "rows": rows, "today": summary, "shifts_today": shifts,
            "missing_today": summary["missing"], "source": "attendance records"}


class AttendanceIn(BaseModel):
    employee_id: int
    day: date
    status: str = Field(pattern="^(present|remote|absent|leave)$")
    shift: str = Field(default="day", pattern="^(day|evening|support)$")
    hours: float = Field(default=8, ge=0, le=16)


@router.post("/hr/attendance", status_code=201)
def mark_attendance(body: AttendanceIn, actor: Actor = Depends(require("people.write")), db: Session = Depends(get_db)):
    _get(db, m.Employee, body.employee_id)
    if body.day > today():
        raise HTTPException(422, "Attendance cannot be recorded for a future day")
    a = db.scalars(select(m.Attendance).where(m.Attendance.employee_id == body.employee_id, m.Attendance.day == body.day)).first()
    if a:
        a.status, a.shift, a.hours = body.status, body.shift, body.hours
    else:
        a = m.Attendance(**body.model_dump())
        db.add(a)
    db.flush()
    audit(db, actor.label, "attendance.recorded", "attendance", a.id, body.model_dump())
    db.commit()
    return _d(a)


@router.get("/hr/onboarding")
def onboarding(actor: Actor = Depends(require("view.hr")), db: Session = Depends(get_db)):
    t = today()
    out = {}
    for it in db.scalars(select(m.OnboardingItem).order_by(m.OnboardingItem.due)):
        e = db.get(m.Employee, it.employee_id)
        g = out.setdefault(it.employee_id, {"employee_id": e.id, "employee": e.name, "title": e.title, "items": []})
        g["items"].append(_d(it, overdue=(not it.done and it.due < t)))
    res = []
    for g in out.values():
        done = sum(1 for i in g["items"] if i["done"])
        res.append({**g, "done": done, "total": len(g["items"]), "progress_pct": round(done / len(g["items"]) * 100)})
    return sorted(res, key=lambda g: g["progress_pct"])


@router.post("/hr/onboarding/{iid}/toggle")
def toggle_onboarding(iid: int, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    it = _get(db, m.OnboardingItem, iid)
    if not (has_perm(actor.role, "people.write") or (it.owner_role == actor.role and has_perm(actor.role, "view.hr"))):
        raise HTTPException(403, "Only HR or the item's owner role can update onboarding")
    it.done = not it.done
    audit(db, actor.label, "onboarding.updated", "onboarding_item", it.id, {"done": it.done})
    db.commit()
    return _d(it)


@router.get("/hr/training")
def training(actor: Actor = Depends(require("view.hr")), db: Session = Depends(get_db)):
    t = today()
    emp = {e.id: e.name for e in db.scalars(select(m.Employee))}
    items = [_d(x, employee=emp.get(x.employee_id), overdue=(x.status != "completed" and x.due < t))
             for x in db.scalars(select(m.Training).order_by(m.Training.due))]
    done = sum(1 for x in items if x["status"] == "completed")
    return {"items": items, "completion_pct": round(done / len(items) * 100, 1) if items else None,
            "overdue": sum(1 for x in items if x["overdue"])}


class TrainingIn(BaseModel):
    employee_id: int
    course: str = Field(min_length=3, max_length=160)
    skill: str = Field(default="", max_length=40)
    due: date


@router.post("/hr/training", status_code=201)
def assign_training(body: TrainingIn, actor: Actor = Depends(require("people.write")), db: Session = Depends(get_db)):
    _get(db, m.Employee, body.employee_id)
    x = m.Training(**body.model_dump())
    db.add(x)
    db.flush()
    audit(db, actor.label, "training.assigned", "training", x.id, body.model_dump())
    db.commit()
    return _d(x)


class TrainingPatch(BaseModel):
    status: str = Field(pattern="^(assigned|in_progress|completed)$")


@router.patch("/hr/training/{tid}")
def update_training(tid: int, body: TrainingPatch, actor: Actor = Depends(require("people.write")), db: Session = Depends(get_db)):
    x = _get(db, m.Training, tid, lock=True)
    if x.status == "completed":
        raise HTTPException(409, "Training already completed")
    x.status = body.status
    raised = None
    if body.status == "completed":
        x.completed = today()
        if x.skill:  # completing skill training raises the recorded level by one (max 5) -> capacity sees it
            e = db.get(m.Employee, x.employee_id)
            skills = dict(e.skills or {})
            skills[x.skill] = min(5, skills.get(x.skill, 1) + 1)
            e.skills = skills
            raised = {x.skill: skills[x.skill]}
    audit(db, actor.label, "training.updated", "training", x.id, {"status": x.status, "skill_raised": raised})
    db.commit()
    return _d(x, skill_raised=raised)


@router.get("/hr/candidates")
def candidates(actor: Actor = Depends(require("view.hr")), db: Session = Depends(get_db)):
    dept = {d.id: d.name for d in db.scalars(select(m.Department))}
    pend = {a.entity_id: a.payload.get("action") for a in db.scalars(select(m.Approval).where(
        m.Approval.kind == "hr_action", m.Approval.status == "pending"))}
    return {"stages": STAGES + ["hired", "rejected"],
            "candidates": [_d(c, department=dept.get(c.department_id), pending_decision=pend.get(c.id))
                           for c in db.scalars(select(m.Candidate).order_by(m.Candidate.id))]}


class CandidateIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    role: str = Field(min_length=2, max_length=80)
    department_id: int
    skills: dict = {}
    expected_hourly_usd: float = Field(default=20, gt=0, le=500)


@router.post("/hr/candidates", status_code=201)
def add_candidate(body: CandidateIn, actor: Actor = Depends(require("people.write")), db: Session = Depends(get_db)):
    _get(db, m.Department, body.department_id)
    for k, v in body.skills.items():
        if not isinstance(v, int) or not 1 <= v <= 5:
            raise HTTPException(422, f"Skill level for '{k}' must be 1-5")
    c = m.Candidate(**body.model_dump())
    db.add(c)
    db.flush()
    audit(db, actor.label, "candidate.created", "candidate", c.id, {"role": c.role})
    db.commit()
    return _d(c)


class AdvanceIn(BaseModel):
    score: Optional[float] = Field(default=None, ge=0, le=10)
    note: str = ""


@router.post("/hr/candidates/{cid}/advance")
def advance_candidate(cid: int, body: AdvanceIn = AdvanceIn(), actor: Actor = Depends(require("people.write")), db: Session = Depends(get_db)):
    c = _get(db, m.Candidate, cid)
    if c.stage not in STAGES[:-1]:
        raise HTTPException(409, f"Cannot advance a candidate at stage '{c.stage}'")
    c.stage = STAGES[STAGES.index(c.stage) + 1]
    if body.score is not None:
        c.score = body.score
    if body.note:
        c.notes = (c.notes + "\n" if c.notes else "") + body.note
    audit(db, actor.label, "candidate.advanced", "candidate", c.id, {"stage": c.stage, "score": c.score})
    db.commit()
    return _d(c)


class HrDecisionIn(BaseModel):
    action: str = Field(pattern="^(hire|reject)$")
    reason: str = Field(default="", max_length=300)


@router.post("/hr/candidates/{cid}/decision", status_code=201)
def candidate_decision(cid: int, body: HrDecisionIn, actor: Actor = Depends(require("people.write")), db: Session = Depends(get_db)):
    """Hiring and rejecting applicants are mandatory approval gates (blueprint section 11)."""
    c = _get(db, m.Candidate, cid, lock=True)
    if c.stage in ("hired", "rejected"):
        raise HTTPException(409, f"Candidate already {c.stage}")
    if body.action == "hire" and c.stage != "offer":
        raise HTTPException(409, "Only a candidate at the offer stage can be hired")
    if body.action == "reject" and len(body.reason.strip()) < 5:
        raise HTTPException(422, "A rejection needs a recorded reason (at least 5 characters)")
    if _pending(db, "hr_action", "candidate", c.id):
        raise HTTPException(409, "A decision for this candidate is already awaiting approval")
    cost_month = round(c.expected_hourly_usd * 40 * 52 / 12, 2)
    ap = request_approval(db, "hr_action", f"{'Hire' if body.action == 'hire' else 'Reject'} {c.name} — {c.role}",
                          f"{body.action.title()} {c.name} for {c.role}. " + (f"Adds ~${cost_month:,.0f}/month payroll." if body.action == "hire" else f"Reason: {body.reason}"),
                          {"action": body.action, "reason": body.reason},
                          {"stage": c.stage, "score": c.score, "skills": c.skills, "monthly_payroll_usd": cost_month if body.action == "hire" else 0,
                           "rule": "Hiring and applicant rejection always require founder approval"},
                          "candidate", c.id, actor.label)
    db.commit()
    return _d(ap)


# ================================================================== Procurement & inventory
@router.get("/procurement")
def procurement(actor: Actor = Depends(require("view.ops")), db: Session = Depends(get_db)):
    vend = {v.id: v.name for v in db.scalars(select(m.Vendor))}
    items = list(db.scalars(select(m.InventoryItem).order_by(m.InventoryItem.name)))
    names = {i.id: i.name for i in items}
    orders = [_d(o, vendor=vend.get(o.vendor_id), item=names.get(o.item_id))
              for o in db.scalars(select(m.PurchaseOrder).order_by(m.PurchaseOrder.id.desc()))]
    return {"inventory": [_d(i, low_stock=i.quantity <= i.reorder_level, value_usd=round(i.quantity * i.unit_cost_usd, 2)) for i in items],
            "orders": orders, "vendors": [{"id": k, "name": v} for k, v in vend.items()],
            "pending_value_usd": round(sum(o["total_usd"] for o in orders if o["status"] == "pending"), 2),
            "low_stock": sum(1 for i in items if i.quantity <= i.reorder_level)}


class POIn(BaseModel):
    vendor_id: int
    item_id: int
    quantity: float = Field(gt=0, le=10_000)
    unit_cost_usd: Optional[float] = Field(default=None, gt=0, le=1_000_000)
    project_id: Optional[int] = None
    note: str = Field(default="", max_length=200)


@router.post("/procurement/orders", status_code=201)
def create_po(body: POIn, actor: Actor = Depends(require("ops.write")), db: Session = Depends(get_db)):
    v = _get(db, m.Vendor, body.vendor_id)
    it = _get(db, m.InventoryItem, body.item_id)
    if body.project_id:
        _get(db, m.Project, body.project_id)
    unit = body.unit_cost_usd or it.unit_cost_usd
    total = round(unit * body.quantity, 2)
    po = m.PurchaseOrder(vendor_id=v.id, item_id=it.id, quantity=body.quantity, unit_cost_usd=unit, total_usd=total,
                         project_id=body.project_id, requested_by=actor.label, created=today(), note=body.note)
    db.add(po)
    db.flush()
    request_approval(db, "purchase_order", f"Purchase {body.quantity:g} × {it.name} from {v.name}",
                     f"Total ${total:,.2f}. Stock {it.quantity:g} (reorder at {it.reorder_level:g}).",
                     {"purchase_order_id": po.id, "total_usd": total},
                     {"vendor_rating": v.rating, "vendor_contract_end": v.contract_end.isoformat(), "stock": it.quantity,
                      "reorder_level": it.reorder_level, "unit_cost_usd": unit, "rule": "Every purchase requires finance approval"},
                     "purchase_order", po.id, actor.label)
    audit(db, actor.label, "purchase_order.requested", "purchase_order", po.id, {"total_usd": total})
    db.commit()
    return _d(po)


@router.post("/procurement/orders/{pid}/receive")
def receive_po(pid: int, actor: Actor = Depends(require("ops.write")), db: Session = Depends(get_db)):
    po = _get(db, m.PurchaseOrder, pid, lock=True)
    if po.status != "approved":
        raise HTTPException(409, f"Only approved orders can be received (status: {po.status})")
    it = db.get(m.InventoryItem, po.item_id)
    it.quantity += po.quantity
    po.status = "received"
    e = m.Expense(project_id=po.project_id, category="Procurement", amount_usd=po.total_usd, day=today(),
                  description=f"PO #{po.id}: {po.quantity:g} × {it.name}"[:200])
    db.add(e)
    db.flush()
    audit(db, actor.label, "purchase_order.received", "purchase_order", po.id, {"stock_now": it.quantity, "expense_id": e.id})
    db.commit()
    return _d(po, stock_now=it.quantity, expense_id=e.id)


# ================================================================== Risk, compliance & legal
RETENTION_DAYS = {"bus_events": 90, "time_entries": 3 * 365, "attendance": 2 * 365, "audit_events": 7 * 365}
RETENTION_MODELS = {"bus_events": (m.BusEvent, "ts"), "time_entries": (m.TimeEntry, "day"),
                    "attendance": (m.Attendance, "day"), "audit_events": (m.AuditEvent, "ts")}


def risk_level(score: int) -> str:
    return "high" if score >= 15 else "medium" if score >= 8 else "low"


@router.get("/compliance")
def compliance(actor: Actor = Depends(require("view.compliance")), db: Session = Depends(get_db)):
    t = today()
    risks = [_d(r, score=r.likelihood * r.impact, level=risk_level(r.likelihood * r.impact))
             for r in db.scalars(select(m.Risk))]
    risks.sort(key=lambda r: (r["status"] == "closed", -r["score"]))
    tasks = [_d(x, overdue=(x.status != "done" and x.due < t), days_left=(x.due - t).days)
             for x in db.scalars(select(m.ComplianceTask).order_by(m.ComplianceTask.due))]
    contracts = []
    for c in db.scalars(select(m.Contract).order_by(m.Contract.end)):
        obl = c.obligations or []
        contracts.append(_d(c, days_to_end=(c.end - t).days, renewal_due=(0 <= (c.end - t).days <= 60),
                            open_obligations=sum(1 for o in obl if not o.get("done"))))
    users = list(db.scalars(select(m.User).order_by(m.User.id)))
    last = {}
    for r in db.scalars(select(m.AccessReview).order_by(m.AccessReview.day)):
        last[r.user_id] = r
    access = [{"user_id": u.id, "name": u.name, "role": u.role,
               "permissions": "all" if "*" in ROLE_PERMS.get(u.role, set()) else len(ROLE_PERMS.get(u.role, set())),
               "last_review": last[u.id].day.isoformat() if u.id in last else None,
               "outcome": last[u.id].outcome if u.id in last else None,
               "due": (u.id not in last) or (t - last[u.id].day).days > 90} for u in users]
    retention = []
    for k, (model, col) in RETENTION_MODELS.items():
        cutoff = t - timedelta(days=RETENTION_DAYS[k])
        if col == "ts":
            cutoff = datetime.combine(cutoff, datetime.min.time())
        colattr = getattr(model, col)
        total = db.scalar(select(func.count()).select_from(model))
        eligible = db.scalar(select(func.count()).select_from(model).where(colattr < cutoff))
        retention.append({"dataset": k, "keep_days": RETENTION_DAYS[k], "records": total, "eligible_for_purge": eligible,
                          "action": "dry run only — purging requires founder approval"})
    return {"risks": risks, "tasks": tasks, "contracts": contracts, "access": access, "retention": retention,
            "summary": {"high_risks": sum(1 for r in risks if r["level"] == "high" and r["status"] != "closed"),
                        "overdue_tasks": sum(1 for x in tasks if x["overdue"]),
                        "renewals_60d": sum(1 for c in contracts if c["renewal_due"]),
                        "access_reviews_due": sum(1 for a in access if a["due"])}}


class RiskIn(BaseModel):
    title: str = Field(min_length=4, max_length=160)
    category: str = Field(pattern="^(delivery|financial|security|compliance|people|vendor)$")
    likelihood: int = Field(ge=1, le=5)
    impact: int = Field(ge=1, le=5)
    owner_role: str = Field(pattern="^(founder|ops|ai_lead|researcher|hr|finance|growth|cs)$")
    mitigation: str = Field(default="", max_length=500)


@router.post("/compliance/risks", status_code=201)
def add_risk(body: RiskIn, actor: Actor = Depends(require("compliance.write")), db: Session = Depends(get_db)):
    r = m.Risk(**body.model_dump())
    db.add(r)
    db.flush()
    audit(db, actor.label, "risk.created", "risk", r.id, {"score": r.likelihood * r.impact})
    db.commit()
    return _d(r, score=r.likelihood * r.impact, level=risk_level(r.likelihood * r.impact))


class RiskPatch(BaseModel):
    status: Optional[str] = Field(default=None, pattern="^(open|mitigating|closed)$")
    likelihood: Optional[int] = Field(default=None, ge=1, le=5)
    impact: Optional[int] = Field(default=None, ge=1, le=5)
    mitigation: Optional[str] = Field(default=None, max_length=500)


@router.patch("/compliance/risks/{rid}")
def update_risk(rid: int, body: RiskPatch, actor: Actor = Depends(require("compliance.write")), db: Session = Depends(get_db)):
    r = _get(db, m.Risk, rid)
    d = body.model_dump(exclude_none=True)
    if d.get("status") == "closed" and not (d.get("mitigation") or r.mitigation):
        raise HTTPException(422, "Record a mitigation before closing a risk")
    for k, v in d.items():
        setattr(r, k, v)
    audit(db, actor.label, "risk.updated", "risk", r.id, d)
    db.commit()
    return _d(r, score=r.likelihood * r.impact, level=risk_level(r.likelihood * r.impact))


class EvidenceIn(BaseModel):
    evidence: str = Field(min_length=3, max_length=200)


@router.post("/compliance/tasks/{tid}/complete")
def complete_task(tid: int, body: EvidenceIn, actor: Actor = Depends(require("compliance.write")), db: Session = Depends(get_db)):
    x = _get(db, m.ComplianceTask, tid)
    if x.status == "done":
        raise HTTPException(409, "Already completed")
    x.status, x.evidence = "done", body.evidence
    audit(db, actor.label, "compliance.task.completed", "compliance_task", x.id, {"evidence": body.evidence})
    db.commit()
    return _d(x)


@router.post("/compliance/contracts/{cid}/obligations/{idx}/toggle")
def toggle_obligation(cid: int, idx: int, actor: Actor = Depends(require("compliance.write")), db: Session = Depends(get_db)):
    c = _get(db, m.Contract, cid)
    obl = [dict(o) for o in (c.obligations or [])]
    if not 0 <= idx < len(obl):
        raise HTTPException(404, "Obligation not found")
    obl[idx]["done"] = not obl[idx].get("done")
    c.obligations = obl
    audit(db, actor.label, "contract.obligation.updated", "contract", c.id, {"index": idx, "done": obl[idx]["done"]})
    db.commit()
    return _d(c)


class AccessReviewIn(BaseModel):
    user_id: int
    outcome: str = Field(pattern="^(confirmed|flagged)$")


@router.post("/compliance/access-reviews", status_code=201)
def access_review(body: AccessReviewIn, actor: Actor = Depends(require("compliance.write")), db: Session = Depends(get_db)):
    u = _get(db, m.User, body.user_id)
    r = m.AccessReview(user_id=u.id, reviewer=actor.label, day=today(), outcome=body.outcome)
    db.add(r)
    db.flush()
    # A review records the finding only; changing someone's permissions stays a founder action.
    audit(db, actor.label, "access.reviewed", "user", u.id, {"role": u.role, "outcome": body.outcome})
    db.commit()
    return _d(r)


@router.get("/policies")
def policies(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    n_users = db.scalar(select(func.count()).select_from(m.User))
    out = []
    for p in db.scalars(select(m.Policy).order_by(m.Policy.id)):
        acks = list(db.scalars(select(m.PolicyAck).where(m.PolicyAck.policy_id == p.id)))
        mine = next((a for a in acks if a.user_id == actor.id), None)
        out.append(_d(p, acks=len(acks), users=n_users, acknowledged=mine.day.isoformat() if mine else None))
    return out


@router.post("/policies/{pid}/ack", status_code=201)
def ack_policy(pid: int, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    p = _get(db, m.Policy, pid)
    if db.scalars(select(m.PolicyAck).where(m.PolicyAck.policy_id == p.id, m.PolicyAck.user_id == actor.id)).first():
        raise HTTPException(409, "Already acknowledged")
    a = m.PolicyAck(policy_id=p.id, user_id=actor.id, day=today())
    db.add(a)
    db.flush()
    audit(db, actor.label, "policy.acknowledged", "policy", p.id, {"version": p.version})
    db.commit()
    return _d(a)


# ================================================================== Strategic objectives
def _live_metrics(db: Session) -> dict:
    rr = fin.run_rate(db)
    pipeline = sum(o.value_usd for o in db.scalars(select(m.Opportunity).where(m.Opportunity.stage.in_(["lead", "qualified", "review", "committed"]))))
    return {"runway_months": rr.get("runway_months"), "monthly_revenue_usd": rr.get("monthly_revenue_usd"),
            "active_customers": db.scalar(select(func.count()).select_from(m.Customer).where(m.Customer.status == "active")),
            "open_pipeline_usd": pipeline}


@router.get("/objectives")
def objectives(actor: Actor = Depends(require("view.knowledge")), db: Session = Depends(get_db)):
    live = _live_metrics(db)
    out = []
    for o in db.scalars(select(m.Objective).order_by(m.Objective.id)):
        krs = []
        for kr in o.key_results or []:
            cur = live.get(kr["metric"][5:]) if kr.get("metric", "").startswith("live:") else kr.get("current")
            prog = None
            if cur is not None and kr.get("target"):
                base = kr.get("baseline", 0)
                prog = max(0.0, min(100.0, (cur - base) / (kr["target"] - base) * 100)) if kr["target"] != base else 100.0
            krs.append({**kr, "current": cur, "progress_pct": round(prog, 1) if prog is not None else None,
                        "source": "live from stored records" if kr.get("metric", "").startswith("live:") else "manual update"})
        vals = [k["progress_pct"] for k in krs if k["progress_pct"] is not None]
        out.append(_d(o, key_results=krs, progress_pct=round(sum(vals) / len(vals), 1) if vals else None))
    return out


class KrIn(BaseModel):
    current: float


@router.patch("/objectives/{oid}/kr/{idx}")
def update_kr(oid: int, idx: int, body: KrIn, actor: Actor = Depends(require("strategy.write")), db: Session = Depends(get_db)):
    o = _get(db, m.Objective, oid)
    krs = [dict(k) for k in (o.key_results or [])]
    if not 0 <= idx < len(krs):
        raise HTTPException(404, "Key result not found")
    if krs[idx].get("metric", "").startswith("live:"):
        raise HTTPException(409, "This key result is computed from live records and cannot be edited by hand")
    krs[idx]["current"] = body.current
    o.key_results = krs
    audit(db, actor.label, "objective.kr.updated", "objective", o.id, {"index": idx, "current": body.current})
    db.commit()
    return _d(o)


# ================================================================== Invoice extraction (document -> draft, never auto-saved)
CATEGORY_RULES = [(r"gpu|cloud|aws|hosting|compute|server", "Cloud"), (r"label", "Data labelling"),
                  (r"legal|advis|counsel|attorney", "Legal"), (r"\brent\b|office|\blease\b|electric", "Facilities"),
                  (r"licen|software|subscription|saas", "Software"), (r"travel|flight|hotel", "Travel")]
MONTHS = {m_: i for i, m_ in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _num(s: str) -> Optional[float]:
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def extract_invoice(text: str, pkr_rate: float) -> dict:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    low = text.lower()
    found, missing = {}, []
    # vendor: "From:" / "Vendor:" / "Supplier:" line, else first line
    vm = re.search(r"^(?:from|vendor|supplier|billed by)\s*[:\-]\s*(.+)$", text, re.I | re.M)
    found["vendor"] = (vm.group(1).strip() if vm else (lines[0] if lines else ""))[:120]
    im = re.search(r"invoice\s*(?:no\.?|number|#|id)?\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-/]{2,})", text, re.I)
    found["invoice_number"] = im.group(1) if im else None
    day = None
    dm = re.search(r"(\d{4})-(\d{2})-(\d{2})", text) or None
    if dm:
        day = f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}"
    else:
        dm = re.search(r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", text)
        if dm:
            day = f"{dm.group(3)}-{int(dm.group(2)):02d}-{int(dm.group(1)):02d}"
        else:
            dm = re.search(r"(\d{1,2})\s+([A-Za-z]{3})[a-z]*\.?\s+(\d{4})", text)
            if dm and dm.group(2).lower() in MONTHS:
                day = f"{dm.group(3)}-{MONTHS[dm.group(2).lower()]:02d}-{int(dm.group(1)):02d}"
    try:
        found["date"] = date.fromisoformat(day).isoformat() if day else None
    except ValueError:
        found["date"] = None
    currency = "PKR" if re.search(r"\bpkr\b|\brs\.?\s|₨", low) else "USD"
    amount = None
    for pat in (r"(?:grand total|amount due|total due|balance due)[^\d\n]*([\d,]+(?:\.\d{1,2})?)",
                r"\btotal\b[^\d\n]*([\d,]+(?:\.\d{1,2})?)"):
        mm = re.findall(pat, text, re.I)
        if mm:
            amount = _num(mm[-1])
            break
    found["currency"] = currency
    found["amount"] = amount
    found["amount_usd"] = round(amount / pkr_rate, 2) if (amount is not None and currency == "PKR") else amount
    cat = "Other"
    for pat, name in CATEGORY_RULES:
        if re.search(pat, low):
            cat = name
            break
    found["category"] = cat
    for k in ("vendor", "invoice_number", "date", "amount"):
        if not found.get(k):
            missing.append(k)
    return {"draft": found, "missing": missing, "status": "needs_review",
            "label": "Extracted draft — review every field; nothing is saved until you create the expense",
            "method": "rule-based parser (deterministic)", "fx": {"pkr_per_usd": pkr_rate} if currency == "PKR" else None}


class ExtractIn(BaseModel):
    text: str = Field(min_length=10, max_length=20_000)


@router.post("/finance/extract-invoice")
def extract(body: ExtractIn, actor: Actor = Depends(require("finance.write")), db: Session = Depends(get_db)):
    res = extract_invoice(body.text, float(get_setting(db, "pkr_per_usd")["value"]))
    audit(db, actor.label, "invoice.extracted", "document", None, {"missing": res["missing"], "category": res["draft"]["category"]})
    db.commit()
    return res
