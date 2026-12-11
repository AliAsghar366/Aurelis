"""REST API. Every mutation: permission check (backend) -> validation -> audit."""
import hmac
import os
import re
from datetime import date, datetime, timedelta
from typing import Optional

from .services import auth as auth_svc
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select, func, or_
from sqlalchemy.orm import Session
from sqlalchemy.inspection import inspect

from . import models as m, actions  # noqa: F401  (actions registers executors/handlers)
from .core import (Actor, current_actor, require, has_perm, audit, verify_audit_chain, today, get_setting, set_setting,
                   request_approval, decide_approval, emit, process_event, ROLE_PERMS, APPROVAL_ROLES, aws_enabled)
from .db import get_db
from .services import capacity as cap, commitment as commit_svc, compute as compute_svc, finance as fin, ai, simulator

router = APIRouter(prefix="/api")

STAGES = ["lead", "qualified", "review", "committed", "won", "declined", "lost"]
STAGE_PROB = {"lead": 0.1, "qualified": 0.3, "review": 0.5, "committed": 0.8}
TASK_STATUSES = ["todo", "in_progress", "review", "done"]


# ------------------------------------------------------------------ helpers
def to_dict(o, extra: Optional[dict] = None) -> dict:
    d = {}
    for c in inspect(o).mapper.column_attrs:
        v = getattr(o, c.key)
        d[c.key] = v.isoformat() if isinstance(v, (date, datetime)) else v
    if extra:
        d.update(extra)
    return d


def get_or_404(db: Session, model, id_: int, lock: bool = False):
    o = db.get(model, id_, with_for_update=lock)
    if not o:
        raise HTTPException(404, f"{model.__name__} {id_} not found")
    return o


def pending_count(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(m.Approval).where(m.Approval.status == "pending")) or 0


# ------------------------------------------------------------------ meta / personas
@router.get("/meta")
def meta(db: Session = Depends(get_db)):
    return {"app": "AURELIS", "company": "NUVIO AI",
            "today": today().isoformat(), "ai_provider": ai.provider_name(), "aws_enabled": aws_enabled(),
            "s3_export": aws_enabled() and bool(os.environ.get("AURELIS_EXPORT_BUCKET")),
            "cognito": auth_svc.enabled(),
            "autonomy_mode": get_setting(db, "autonomy_mode")["mode"],
            "pkr_per_usd": get_setting(db, "pkr_per_usd")["value"]}


@router.get("/features")
def features():
    from .features import catalogue
    return catalogue()


SIGNUP_ROLES = {"ops": "Operations Lead", "ai_lead": "AI Engineering Lead", "researcher": "Researcher", "hr": "People & HR",
                "finance": "Finance Lead", "growth": "Growth Lead", "cs": "Customer Success"}
MAX_SIGNUPS = 300


class SignupIn(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    email: str = Field(min_length=5, max_length=120, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    company: str = Field(default="", max_length=80)
    role: str


@router.get("/signup/roles")
def signup_roles():
    return [{"role": r, "title": t, "permissions": len(ROLE_PERMS[r])} for r, t in SIGNUP_ROLES.items()]


@router.post("/signup", status_code=201)
def signup(body: SignupIn, db: Session = Depends(get_db)):
    """Create a workspace member. The founder role is not self-service; every role is still enforced by the API.
    The account is identified by its id (no password is collected)."""
    if auth_svc.enabled():
        raise HTTPException(409, "Create your account with a password (email verification is on)")
    if body.role not in SIGNUP_ROLES:
        raise HTTPException(422, "Choose one of the available roles")
    name = " ".join(body.name.split())
    email = body.email.strip().lower()
    if db.scalar(select(m.User).where(m.User.email == email)):
        raise HTTPException(409, "An account with this email already exists")
    if db.scalar(select(func.count(m.User.id))) >= MAX_SIGNUPS + 8:
        raise HTTPException(429, "Sign-ups are paused for this workspace")
    user = m.User(name=name, role=body.role, title=SIGNUP_ROLES[body.role], email=email)
    db.add(user)
    db.flush()
    audit(db, f"{name} ({body.role})", "account.signed_up", "user", user.id,
          {"email": email, "company": " ".join(body.company.split()), "role": body.role})
    db.commit()
    return {k: v for k, v in to_dict(user).items() if k != "email"}


class PasswordSignupIn(SignupIn):
    password: str = Field(min_length=8, max_length=128)


class ConfirmIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=120)
    code: str = Field(min_length=4, max_length=12, pattern=r"^[0-9]+$")


class LoginIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=120)
    password: str = Field(min_length=1, max_length=128)


class EmailIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=120)


@router.post("/auth/signup", status_code=201)
def auth_signup(body: PasswordSignupIn, db: Session = Depends(get_db)):
    """Create the account in Amazon Cognito (sends a verification code) and the matching workspace member."""
    if not auth_svc.enabled():
        raise HTTPException(409, "Password sign-up is not connected on this deployment")
    if body.role not in SIGNUP_ROLES:
        raise HTTPException(422, "Choose one of the available roles")
    name = " ".join(body.name.split())
    email = body.email.strip().lower()
    if db.scalar(select(m.User).where(m.User.email == email)):
        raise HTTPException(409, "An account with this email already exists. Sign in instead.")
    if db.scalar(select(func.count(m.User.id))) >= MAX_SIGNUPS + 8:
        raise HTTPException(429, "Sign-ups are paused for this workspace")
    auth_svc.sign_up(email, body.password, name)
    user = m.User(name=name, role=body.role, title=SIGNUP_ROLES[body.role], email=email)
    db.add(user)
    db.flush()
    audit(db, f"{name} ({body.role})", "account.signed_up", "user", user.id,
          {"email": email, "company": " ".join(body.company.split()), "role": body.role, "via": "cognito"})
    db.commit()
    return {"status": "confirmation_required", "email": email}


@router.post("/auth/confirm")
def auth_confirm(body: ConfirmIn):
    auth_svc.confirm(body.email.strip().lower(), body.code)
    return {"status": "confirmed"}


@router.post("/auth/resend")
def auth_resend(body: EmailIn):
    auth_svc.resend(body.email.strip().lower())
    return {"status": "sent"}


@router.post("/auth/login")
def auth_login(body: LoginIn, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    tokens = auth_svc.login(email, body.password)
    user = db.scalar(select(m.User).where(m.User.email == email))
    if not user:
        raise HTTPException(401, "No workspace member for this account.")
    audit(db, f"{user.name} ({user.role})", "account.signed_in", "user", user.id, {"via": "cognito"})
    db.commit()
    return {**tokens, "user": {k: v for k, v in to_dict(user).items() if k != "email"}}


@router.get("/personas")
def personas(db: Session = Depends(get_db)):
    cognito = auth_svc.enabled()
    return [{k: v for k, v in to_dict(u).items() if k != "email"} for u in db.scalars(select(m.User).order_by(m.User.id))
            if not (cognito and u.email)]


@router.get("/me")
def me(actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    perms = ROLE_PERMS[actor.role]
    return {**to_dict(actor.user), "permissions": sorted(perms), "pending_approvals": pending_count(db),
            "can_decide": [k for k, r in APPROVAL_ROLES.items() if actor.role in r]}


# ------------------------------------------------------------------ dashboard / BI
def build_dashboard(db: Session) -> dict:
    t = today()
    projects = []
    for p in db.scalars(select(m.Project).where(m.Project.status == "active")):
        h = fin.project_health(db, p)
        projects.append({"id": p.id, "name": p.name, "customer": p.customer.name, "end": p.end.isoformat(),
                         "health": h["level"], "progress_pct": h["progress_pct"], "reasons": h["reasons"]})
    opps = list(db.scalars(select(m.Opportunity).where(m.Opportunity.stage.in_(list(STAGE_PROB)))))
    open_value = sum(o.value_usd for o in opps)
    weighted = sum(o.value_usd * STAGE_PROB[o.stage] for o in opps)
    rr = fin.run_rate(db)
    utilz = cap.utilization(db, t, t + timedelta(weeks=4))
    risk = {"sla_breaches": 0, "critical_cases": 0}
    for d in db.scalars(select(m.Deployment).where(m.Deployment.status.in_(["live", "degraded"]))):
        if d.uptime_30d is not None and d.uptime_30d < d.sla_uptime_target:
            risk["sla_breaches"] += 1
    risk["critical_cases"] = db.scalar(select(func.count()).select_from(m.SupportCase).where(
        m.SupportCase.status != "closed", m.SupportCase.severity.in_(["critical", "high"]))) or 0
    tech = {"degraded_deployments": db.scalar(select(func.count()).select_from(m.Deployment).where(m.Deployment.status == "degraded")) or 0}
    over = [e for e in utilz["employees"] if e["utilization"] and e["utilization"] > 1.0]
    risks = []
    for p in projects:
        if p["health"] != "green":
            risks.append({"type": "project", "severity": "high" if p["health"] == "red" else "medium",
                          "text": f"{p['name']}: " + "; ".join(p["reasons"]), "ref": f"project:{p['id']}"})
    for e in over:
        risks.append({"type": "capacity", "severity": "medium", "text": f"{e['name']} is over-allocated ({round(e['utilization'] * 100)}% next 4 weeks)", "ref": "workforce"})
    for d in db.scalars(select(m.Deployment)):
        if d.uptime_30d is not None and d.uptime_30d < d.sla_uptime_target:
            risks.append({"type": "sla", "severity": "high", "text": f"SLA at risk: {d.customer_id and db.get(m.Customer, d.customer_id).name} uptime {d.uptime_30d}% < {d.sla_uptime_target}%", "ref": "customers"})
    for v in db.scalars(select(m.Vendor)):
        if (v.contract_end - t).days <= 45:
            risks.append({"type": "vendor", "severity": "low", "text": f"Vendor contract {v.name} ends {v.contract_end}", "ref": "ops"})
    conc = fin.customer_concentration(db)
    if conc["top_share_pct"] and conc["top_share_pct"] > 30:
        risks.append({"type": "concentration", "severity": "medium", "text": f"{conc['top_customer']} is {conc['top_share_pct']}% of monthly revenue", "ref": "growth"})
    dash = {"projects": projects, "run_rate": rr, "capacity": {k: utilz[k] for k in ("capacity_h", "committed_h", "utilization")},
            "customer_risk": risk, "technical": tech}
    return {
        "kpis": {
            "pipeline_open_usd": {"value": round(open_value), "source": "opportunities in lead/qualified/review/committed"},
            "pipeline_weighted_usd": {"value": round(weighted), "source": "stage probabilities: lead 10%, qualified 30%, review 50%, committed 80% (fixed assumptions)"},
            "active_projects": {"value": len(projects), "source": "projects with status active"},
            "utilization_4w": {"value": utilz["utilization"], "source": "confirmed assignments / capacity net of approved leave, next 4 weeks"},
            "monthly_revenue_usd": {"value": rr["monthly_revenue_usd"], "source": rr["basis"]},
            "compute_spend_30d_usd": {"value": compute_svc.usage_cost(db, since=t - timedelta(days=30)), "source": "compute_usage x configured rates, last 30 days"},
            "runway_months": {"value": rr["runway_months"], "note": rr["runway_note"], "source": "cash balance setting / monthly net burn"},
            "pending_approvals": {"value": pending_count(db), "source": "approvals awaiting decision"},
            "forecast_accuracy": {"value": None, "note": "not available — requires historical forecasts"},
        },
        "run_rate": rr, "projects": projects, "risks": risks[:12], "capacity": dash["capacity"],
        "concentration": conc, "health_index": fin.health_index(db, dash),
        "recent_activity": [to_dict(a) for a in db.scalars(select(m.AuditEvent).order_by(m.AuditEvent.id.desc()).limit(8))],
    }


@router.get("/dashboard")
def dashboard(actor: Actor = Depends(require("view.overview")), db: Session = Depends(get_db)):
    return build_dashboard(db)


@router.get("/bi")
def bi(actor: Actor = Depends(require("view.bi")), db: Session = Depends(get_db)):
    t = today()
    pipeline = {}
    for o in db.scalars(select(m.Opportunity)):
        b = pipeline.setdefault(o.stage, {"stage": o.stage, "count": 0, "value_usd": 0})
        b["count"] += 1
        b["value_usd"] += o.value_usd
    pm = []
    for p in db.scalars(select(m.Project)):
        f = fin.project_financials(db, p)
        pm.append({"id": p.id, "name": p.name, "customer": p.customer.name, "contract_usd": p.contract_value_usd,
                   "cost_usd": f["projected_cost_usd"], "margin_pct": f["projected_margin_pct"]})
    return {"revenue_series": fin.monthly_revenue_series(db), "compute_series": compute_svc.monthly_series(db),
            "pipeline": [pipeline[s] for s in STAGES if s in pipeline],
            "utilization": cap.utilization(db, t, t + timedelta(weeks=4))["employees"],
            "project_margins": pm, "concentration": fin.customer_concentration(db),
            "source": "all series computed from stored invoices, usage, assignments and opportunities"}


# ------------------------------------------------------------------ CRM / opportunities
class CustomerIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    industry: str = "Other"
    contact: str = ""


@router.get("/customers")
def customers(actor: Actor = Depends(require("view.crm")), db: Session = Depends(get_db)):
    out = []
    for c in db.scalars(select(m.Customer).order_by(m.Customer.name)):
        deps = list(db.scalars(select(m.Deployment).where(m.Deployment.customer_id == c.id)))
        cases = db.scalar(select(func.count()).select_from(m.SupportCase).where(m.SupportCase.customer_id == c.id, m.SupportCase.status != "closed"))
        out.append(to_dict(c, {"monthly_revenue_usd": fin.customer_monthly_revenue(db, c), "deployments": len(deps), "open_cases": cases}))
    return out


@router.post("/customers", status_code=201)
def create_customer(body: CustomerIn, actor: Actor = Depends(require("crm.write")), db: Session = Depends(get_db)):
    c = m.Customer(name=body.name, industry=body.industry, contact=body.contact, status="lead")
    db.add(c)
    db.flush()
    audit(db, actor.label, "customer.created", "customer", c.id, {"name": c.name})
    db.commit()
    return to_dict(c)


@router.get("/customers/{cid}")
def customer_detail(cid: int, actor: Actor = Depends(require("view.crm")), db: Session = Depends(get_db)):
    c = get_or_404(db, m.Customer, cid)
    return {**to_dict(c, {"monthly_revenue_usd": fin.customer_monthly_revenue(db, c)}),
            "opportunities": [to_dict(o) for o in db.scalars(select(m.Opportunity).where(m.Opportunity.customer_id == cid))],
            "projects": [to_dict(p) for p in db.scalars(select(m.Project).where(m.Project.customer_id == cid))],
            "deployments": [to_dict(d) for d in db.scalars(select(m.Deployment).where(m.Deployment.customer_id == cid))],
            "cases": [to_dict(x) for x in db.scalars(select(m.SupportCase).where(m.SupportCase.customer_id == cid))],
            "messages": [to_dict(x) for x in db.scalars(select(m.Message).where(m.Message.customer_id == cid))]}


class OppIn(BaseModel):
    customer_id: int
    title: str = Field(min_length=3, max_length=160)
    requirements: str = ""
    value_usd: float = Field(gt=0, le=10_000_000)
    target_date: date
    effort: dict[str, float] = {}
    est_gpu_hours: float = Field(default=0, ge=0)
    est_api_mtokens: float = Field(default=0, ge=0)


class OppPatch(BaseModel):
    title: Optional[str] = None
    requirements: Optional[str] = None
    value_usd: Optional[float] = Field(default=None, gt=0)
    target_date: Optional[date] = None
    effort: Optional[dict[str, float]] = None
    est_gpu_hours: Optional[float] = Field(default=None, ge=0)
    est_api_mtokens: Optional[float] = Field(default=None, ge=0)
    stage: Optional[str] = None


def _validate_effort(effort: dict):
    for k, v in effort.items():
        if v <= 0 or v > 5000:
            raise HTTPException(422, f"Effort for '{k}' must be between 0 and 5000 hours")


@router.get("/opportunities")
def opportunities(actor: Actor = Depends(require("view.crm")), db: Session = Depends(get_db)):
    return [to_dict(o, {"customer": o.customer.name}) for o in db.scalars(select(m.Opportunity).order_by(m.Opportunity.id.desc()))]


@router.post("/opportunities", status_code=201)
def create_opportunity(body: OppIn, actor: Actor = Depends(require("crm.write")), db: Session = Depends(get_db)):
    get_or_404(db, m.Customer, body.customer_id)
    _validate_effort(body.effort)
    if body.target_date <= today():
        raise HTTPException(422, "Target date must be in the future")
    o = m.Opportunity(**body.model_dump(), owner_id=actor.id, stage="lead")
    db.add(o)
    db.flush()
    audit(db, actor.label, "opportunity.created", "opportunity", o.id, {"title": o.title, "value_usd": o.value_usd})
    db.commit()
    return to_dict(o, {"customer": o.customer.name})


@router.patch("/opportunities/{oid}")
def patch_opportunity(oid: int, body: OppPatch, actor: Actor = Depends(require("crm.write")), db: Session = Depends(get_db)):
    o = get_or_404(db, m.Opportunity, oid)
    data = body.model_dump(exclude_unset=True)
    if "stage" in data:
        if data["stage"] not in ("lead", "qualified", "lost"):
            raise HTTPException(422, "Stage can only be set to lead/qualified/lost here; later stages require the approval flow")
        if o.stage in ("committed", "won"):
            raise HTTPException(409, "Committed opportunities can't be moved manually")
    if "effort" in data:
        _validate_effort(data["effort"])
    for k, v in data.items():
        setattr(o, k, v)
    if set(data) & {"value_usd", "target_date", "effort", "est_gpu_hours", "est_api_mtokens"}:
        o.assessment = None  # stale
    audit(db, actor.label, "opportunity.updated", "opportunity", o.id, data)
    db.commit()
    return to_dict(o, {"customer": o.customer.name})


class AssumptionsIn(BaseModel):
    effort_multiplier: Optional[float] = Field(default=None, gt=0, le=3)
    target_date: Optional[date] = None
    gpu_rate_multiplier: Optional[float] = Field(default=None, gt=0, le=10)
    api_rate_multiplier: Optional[float] = Field(default=None, gt=0, le=10)
    persist: bool = True


@router.post("/opportunities/{oid}/commitment-check")
def commitment_check(oid: int, body: AssumptionsIn = AssumptionsIn(), actor: Actor = Depends(require("commitment.read")),
                     db: Session = Depends(get_db)):
    o = get_or_404(db, m.Opportunity, oid)
    res = commit_svc.evaluate(db, o, body.model_dump(exclude={"persist"}))
    if body.persist:  # saved checks get the Bedrock narration; what-if slider previews stay instant
        res["explanation"], res["explanation_source"] = ai.narrate_assessment_ai(res, o.title)
    else:
        res["explanation"] = ai.narrate_assessment(res, o.title)
        res["explanation_source"] = "template summary of deterministic result"
    if body.persist and o.stage in ("lead", "qualified", "review"):
        o.assessment = res
        audit(db, actor.label, "recommendation.generated", "opportunity", o.id,
              {"recommendation": res["recommendation"], "rules": res["rule_ids"], "assumptions": res["assumptions"]})
        db.commit()
    return res


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(accept|accept_with_conditions|reschedule|decline)$")
    note: str = ""


@router.post("/opportunities/{oid}/request-decision", status_code=201)
def request_decision(oid: int, body: DecisionIn, actor: Actor = Depends(require("commitment.request")), db: Session = Depends(get_db)):
    o = get_or_404(db, m.Opportunity, oid, lock=True)
    if not o.assessment:
        raise HTTPException(409, "Run the commitment check first so the decision carries evidence")
    if o.stage not in ("lead", "qualified", "review"):
        raise HTTPException(409, f"Opportunity is already '{o.stage}'")
    if db.scalar(select(func.count()).select_from(m.Approval).where(m.Approval.kind == "commitment", m.Approval.entity_id == oid, m.Approval.status == "pending")):
        raise HTTPException(409, "A decision is already pending for this opportunity")
    a = o.assessment
    o.stage = "review"
    ap = request_approval(db, "commitment", f"Commit to '{o.title}' ({body.decision.replace('_', ' ')})",
                          ai.narrate_assessment(a, o.title),
                          {"opportunity_id": oid, "decision": body.decision, "suggested_date": a.get("suggested_date"), "note": body.note},
                          {"trigger": f"{actor.name} requested a decision on opportunity #{oid}", "inputs": a["assumptions"],
                           "rationale": a["reasons"], "rule": a.get("rule_text"), "recommendation": a["recommendation"],
                           "checks": a["checks"], "financials": a["financials"], "conditions": a["conditions"],
                           "confidence": "deterministic rules over stored records; estimates are user-provided"},
                          "opportunity", oid, actor.label)
    db.commit()
    return to_dict(ap)


@router.post("/opportunities/{oid}/draft-plan")
def draft_plan(oid: int, actor: Actor = Depends(require("ai.assist")), db: Session = Depends(get_db)):
    if get_setting(db, "autonomy_mode")["mode"] == "manual":
        raise HTTPException(409, "Autonomy mode is 'manual': AI drafting is disabled")
    o = get_or_404(db, m.Opportunity, oid)
    res = ai.draft_plan(o)
    res["label"] = "AI-generated draft" if res["ai_generated"] else "Template-generated draft"
    o.plan_draft = res
    audit(db, actor.label, "plan.drafted", "opportunity", o.id, {"source": res["source"]})
    db.commit()
    return res


def _create_project(db: Session, o: m.Opportunity, actor: Actor) -> m.Project:
    plan = (o.plan_draft or ai.draft_plan(o))["plan"]
    start = today() + timedelta(days=commit_svc.START_LEAD_DAYS)
    end = o.target_date
    a = o.assessment or {}
    f = a.get("financials") or {}
    p = m.Project(name=o.title, customer_id=o.customer_id, opportunity_id=o.id, status="active", start=start, end=end,
                  contract_value_usd=o.value_usd,
                  compute_budget_usd=round((f.get("compute_usd") or compute_svc.estimate_cost(db, o.est_gpu_hours, o.est_api_mtokens)["total_usd"]) * 1.1, 2),
                  budget_usd=round((f.get("total_cost_usd") or o.value_usd * 0.8) * 1.05, 2), description=o.requirements)
    db.add(p)
    db.flush()
    span = (end - start).days
    mids = []
    for ms in plan["milestones"]:
        mm = m.Milestone(project_id=p.id, name=ms["name"], due=start + timedelta(days=int(span * ms["week_fraction"])))
        db.add(mm)
        mids.append(mm)
    db.flush()
    last_by_skill: dict[str, m.Task] = {}
    for t in sorted(plan["tasks"], key=lambda x: x["milestone"]):
        tk = m.Task(project_id=p.id, milestone_id=mids[t["milestone"]].id, title=t["title"], skill=t["skill"], est_hours=t["est_hours"],
                    due=mids[t["milestone"]].due, depends_on=last_by_skill[t["skill"]].id if t["skill"] in last_by_skill else None)
        db.add(tk)
        db.flush()
        last_by_skill[t["skill"]] = tk
    for i, (label, pct, when) in enumerate([("Kick-off", .3, start), ("Midpoint", .4, start + timedelta(days=span // 2)), ("Delivery", .3, end)]):
        db.add(m.Invoice(customer_id=o.customer_id, project_id=p.id, amount_usd=round(o.value_usd * pct, 2), status="scheduled",
                         issue_date=when, due_date=when + timedelta(days=30)))
    db.add(m.Deployment(customer_id=o.customer_id, project_id=p.id, environment="staging", status="planned", sla_uptime_target=99.5))
    o.stage = "won"
    audit(db, actor.label, "project.created", "project", p.id, {"opportunity_id": o.id, "plan_source": (o.plan_draft or {}).get("source", "template")})
    emit(db, "project.created", {"project_id": p.id}, actor.label)
    return p


@router.post("/opportunities/{oid}/create-project", status_code=201)
def create_project(oid: int, actor: Actor = Depends(require("project.write")), db: Session = Depends(get_db)):
    o = get_or_404(db, m.Opportunity, oid)
    if o.stage != "committed":
        raise HTTPException(409, "Project can only be created from an approved (committed) opportunity")
    p = _create_project(db, o, actor)
    db.commit()
    return to_dict(p)


@router.post("/opportunities/{oid}/draft-quote", status_code=201)
def draft_quote(oid: int, actor: Actor = Depends(require("message.draft")), db: Session = Depends(get_db)):
    o = get_or_404(db, m.Opportunity, oid)
    q = ai.draft_quote(o.customer.name, o, o.assessment)
    msg = m.Message(customer_id=o.customer_id, subject=q["subject"], body=q["body"], status="draft", ai_drafted=True)
    db.add(msg)
    db.flush()
    audit(db, actor.label, "message.drafted", "message", msg.id, {"opportunity_id": oid})
    db.commit()
    return to_dict(msg)


@router.post("/messages/{mid}/submit", status_code=201)
def submit_message(mid: int, actor: Actor = Depends(require("message.draft")), db: Session = Depends(get_db)):
    msg = get_or_404(db, m.Message, mid)
    if msg.status != "draft":
        raise HTTPException(409, f"Message is {msg.status}")
    msg.status = "pending_approval"
    ap = request_approval(db, "customer_message", f"Send to customer: {msg.subject}", msg.body[:400], {"message_id": msg.id},
                          {"trigger": f"{actor.name} submitted a customer-facing message", "rule": "Customer-facing messages and quotations always need founder approval",
                           "ai_drafted": msg.ai_drafted}, "message", msg.id, actor.label)
    db.commit()
    return to_dict(ap)


# ------------------------------------------------------------------ projects / tasks
@router.get("/projects")
def projects(team: Optional[int] = None, actor: Actor = Depends(require("view.projects")), db: Session = Depends(get_db)):
    out = []
    q = select(m.Project).order_by(m.Project.id)
    if team:
        q = q.where(m.Project.team_id == team)
    for p in db.scalars(q):
        h = fin.project_health(db, p)
        out.append(to_dict(p, {"customer": p.customer.name, "health": h["level"], "progress_pct": h["progress_pct"]}))
    return out


@router.get("/projects/{pid}")
def project_detail(pid: int, actor: Actor = Depends(require("view.projects")), db: Session = Depends(get_db)):
    p = get_or_404(db, m.Project, pid)
    emp = {e.id: e.name for e in db.scalars(select(m.Employee))}
    can_fin = has_perm(actor.role, "view.finance") or actor.role in ("founder", "ops")
    return {**to_dict(p, {"customer": p.customer.name}), "health": fin.project_health(db, p),
            "milestones": [to_dict(x) for x in db.scalars(select(m.Milestone).where(m.Milestone.project_id == pid).order_by(m.Milestone.due))],
            "tasks": [to_dict(t, {"assignee": emp.get(t.assignee_id)}) for t in db.scalars(select(m.Task).where(m.Task.project_id == pid).order_by(m.Task.id))],
            "assignments": [to_dict(a, {"employee": emp.get(a.employee_id)}) for a in db.scalars(select(m.Assignment).where(m.Assignment.project_id == pid, m.Assignment.status != "cancelled"))],
            "financials": fin.project_financials(db, p) if can_fin else None,
            "compute": compute_svc.project_compute(db, p) if can_fin or actor.role == "ai_lead" else None,
            "sprints": sprint_plan(db, p)}


SPRINT_DAYS = 14


def sprint_plan(db: Session, p: m.Project) -> list[dict]:
    """Deterministic 2-week sprints across the project window; a task belongs to the sprint containing its
    due date (or its milestone's due date)."""
    ms_due = {x.id: x.due for x in db.scalars(select(m.Milestone).where(m.Milestone.project_id == p.id))}
    tasks = list(db.scalars(select(m.Task).where(m.Task.project_id == p.id)))
    out, start, n, t = [], p.start, 1, today()
    while start <= p.end:
        end = min(start + timedelta(days=SPRINT_DAYS - 1), p.end)
        inside = [x for x in tasks if (x.due or ms_due.get(x.milestone_id)) and start <= (x.due or ms_due.get(x.milestone_id)) <= end]
        done = sum(1 for x in inside if x.status == "done")
        out.append({"n": n, "start": start.isoformat(), "end": end.isoformat(), "tasks": len(inside), "done": done,
                    "hours": round(sum(x.est_hours for x in inside), 1),
                    "status": "done" if end < t else "current" if start <= t <= end else "planned"})
        start, n = end + timedelta(days=1), n + 1
    return out


class TaskIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    milestone_id: Optional[int] = None
    assignee_id: Optional[int] = None
    skill: str = ""
    priority: str = Field(default="medium", pattern="^(low|medium|high)$")
    est_hours: float = Field(default=8, gt=0, le=2000)
    due: Optional[date] = None
    depends_on: Optional[int] = None


class TaskPatch(BaseModel):
    status: Optional[str] = None
    assignee_id: Optional[int] = None
    priority: Optional[str] = Field(default=None, pattern="^(low|medium|high)$")
    due: Optional[date] = None
    title: Optional[str] = Field(default=None, min_length=2, max_length=200)
    est_hours: Optional[float] = Field(default=None, gt=0, le=2000)


@router.post("/projects/{pid}/tasks", status_code=201)
def add_task(pid: int, body: TaskIn, actor: Actor = Depends(require("task.write")), db: Session = Depends(get_db)):
    get_or_404(db, m.Project, pid)
    if body.assignee_id:
        get_or_404(db, m.Employee, body.assignee_id)
    t = m.Task(project_id=pid, **body.model_dump())
    db.add(t)
    db.flush()
    audit(db, actor.label, "task.created", "task", t.id, {"project_id": pid, "title": t.title})
    db.commit()
    return to_dict(t)


@router.patch("/tasks/{tid}")
def patch_task(tid: int, body: TaskPatch, actor: Actor = Depends(require("task.write")), db: Session = Depends(get_db)):
    t = get_or_404(db, m.Task, tid)
    data = body.model_dump(exclude_unset=True)
    for k in ("title", "priority", "est_hours", "status"):
        if k in data and data[k] is None:
            raise HTTPException(422, f"{k} cannot be empty")
    if "status" in data:
        if data["status"] not in TASK_STATUSES:
            raise HTTPException(422, f"status must be one of {TASK_STATUSES}")
        if data["status"] in ("in_progress", "review", "done") and t.depends_on:
            dep = db.get(m.Task, t.depends_on)
            if dep and dep.status != "done":
                raise HTTPException(409, f"Blocked by dependency: '{dep.title}' is not done")
    if data.get("assignee_id"):
        get_or_404(db, m.Employee, data["assignee_id"])
    for k, v in data.items():
        setattr(t, k, v)
    audit(db, actor.label, "task.updated", "task", t.id, data)
    db.commit()
    return to_dict(t)


@router.post("/projects/{pid}/propose-allocation")
def propose_allocation(pid: int, actor: Actor = Depends(require("allocation.confirm")), db: Session = Depends(get_db)):
    p = get_or_404(db, m.Project, pid)
    needs: dict[str, float] = {}
    for t in db.scalars(select(m.Task).where(m.Task.project_id == pid, m.Task.status != "done")):
        if t.skill:
            needs[t.skill] = needs.get(t.skill, 0) + t.est_hours
    if not needs:
        raise HTTPException(409, "No open skilled tasks to allocate")
    for a in db.scalars(select(m.Assignment).where(m.Assignment.project_id == pid, m.Assignment.status == "proposed")):
        db.delete(a)
    db.flush()
    start = max(p.start, today())
    coverage, alloc = cap.skill_supply(db, needs, start, p.end, exclude_project=pid)
    weeks = max((p.end - start).days / 7, 1)
    rows = []
    for x in alloc:
        a = m.Assignment(project_id=pid, employee_id=x["employee_id"], skill=x["skill"], hours_per_week=round(x["hours"] / weeks, 1),
                         start=start, end=p.end, status="proposed")
        db.add(a)
        rows.append(a)
    audit(db, actor.label, "allocation.proposed", "project", pid, {"coverage": {k: v["ratio"] for k, v in coverage.items()}})
    db.commit()
    return {"coverage": coverage, "assignments": [to_dict(a, {"employee": db.get(m.Employee, a.employee_id).name}) for a in rows],
            "note": "Proposal only. A manager must confirm."}


@router.post("/projects/{pid}/confirm-allocation")
def confirm_allocation(pid: int, actor: Actor = Depends(require("allocation.confirm")), db: Session = Depends(get_db)):
    get_or_404(db, m.Project, pid)
    props = list(db.scalars(select(m.Assignment).where(m.Assignment.project_id == pid, m.Assignment.status == "proposed")))
    if not props:
        raise HTTPException(409, "No proposed assignments to confirm")
    quota = {}
    for a in props:
        a.status = "confirmed"
        quota.setdefault(a.skill, []).append([a.employee_id, a.hours_per_week * max((a.end - a.start).days / 7, 1)])
    assigned = 0
    for t in db.scalars(select(m.Task).where(m.Task.project_id == pid, m.Task.assignee_id.is_(None), m.Task.status != "done")):
        pool = quota.get(t.skill)
        if pool:
            slot = max(pool, key=lambda s: s[1])
            t.assignee_id = slot[0]
            slot[1] -= t.est_hours
            assigned += 1
    audit(db, actor.label, "allocation.confirmed", "project", pid, {"assignments": len(props), "tasks_assigned": assigned})
    db.commit()
    return {"confirmed": len(props), "tasks_assigned": assigned}


# ------------------------------------------------------------------ workforce
@router.get("/employees")
def employees(team: Optional[int] = None, actor: Actor = Depends(require("view.workforce")), db: Session = Depends(get_db)):
    t = today()
    out = []
    util = {e["employee_id"]: e for e in cap.utilization(db, t, t + timedelta(weeks=4))["employees"]}
    eq = select(m.Employee).order_by(m.Employee.id)
    if team:
        eq = eq.where(m.Employee.team_id == team)
    for e in db.scalars(eq):
        leaves = [to_dict(l) for l in db.scalars(select(m.Leave).where(m.Leave.employee_id == e.id, m.Leave.end >= t, m.Leave.status != "rejected"))]
        out.append(to_dict(e, {"department": e.department.name, "utilization_4w": util[e.id]["utilization"], "leaves": leaves,
                               "hourly_cost_usd": e.hourly_cost_usd if has_perm(actor.role, "finance.write") or actor.role in ("founder", "hr") else None}))
    return out


@router.get("/capacity")
def capacity(weeks: int = 8, actor: Actor = Depends(require("view.workforce")), db: Session = Depends(get_db)):
    t = today()
    series = []
    for w in range(min(weeks, 16)):
        s, e = t + timedelta(weeks=w), t + timedelta(weeks=w + 1) - timedelta(days=1)
        u = cap.utilization(db, s, e)
        series.append({"week_start": s.isoformat(), "capacity_h": u["capacity_h"], "committed_h": u["committed_h"], "utilization": u["utilization"]})
    return {"series": series, "source": "employee hours net of approved leave vs confirmed assignments"}


@router.get("/leaves")
def leaves(actor: Actor = Depends(require("view.workforce")), db: Session = Depends(get_db)):
    return [to_dict(l, {"employee": l.employee.name}) for l in db.scalars(select(m.Leave).order_by(m.Leave.id.desc()))]


class LeaveIn(BaseModel):
    employee_id: int
    start: date
    end: date
    reason: str = ""


@router.post("/leaves", status_code=201)
def create_leave(body: LeaveIn, actor: Actor = Depends(require("people.write")), db: Session = Depends(get_db)):
    get_or_404(db, m.Employee, body.employee_id)
    if body.end < body.start:
        raise HTTPException(422, "End date is before start date")
    l = m.Leave(**body.model_dump())
    db.add(l)
    db.flush()
    audit(db, actor.label, "leave.requested", "leave", l.id, body.model_dump())
    db.commit()
    return to_dict(l)


class LeaveDecision(BaseModel):
    approve: bool


@router.post("/leaves/{lid}/decide")
def decide_leave(lid: int, body: LeaveDecision, actor: Actor = Depends(require("people.write")), db: Session = Depends(get_db)):
    l = get_or_404(db, m.Leave, lid, lock=True)
    if l.status != "pending":
        raise HTTPException(409, f"Leave already {l.status}")
    l.status = "approved" if body.approve else "rejected"
    audit(db, actor.label, f"leave.{l.status}", "leave", l.id, {"employee": l.employee.name})
    if body.approve:
        emit(db, "leave.approved", {"leave_id": l.id, "employee_id": l.employee_id}, actor.label)
    db.commit()
    return to_dict(l, {"pending_approvals": pending_count(db)})


# ------------------------------------------------------------------ AI engineering
@router.get("/ai/overview")
def ai_overview(actor: Actor = Depends(require("view.ai")), db: Session = Depends(get_db)):
    ds = {d.id: d for d in db.scalars(select(m.Dataset))}
    models_out = []
    for mod in db.scalars(select(m.ModelRecord)):
        versions = []
        for v in db.scalars(select(m.ModelVersion).where(m.ModelVersion.model_id == mod.id).order_by(m.ModelVersion.id)):
            evals = [to_dict(e) for e in db.scalars(select(m.EvalRun).where(m.EvalRun.model_version_id == v.id).order_by(m.EvalRun.day))]
            versions.append(to_dict(v, {"dataset": ds[v.dataset_id].name + " " + ds[v.dataset_id].version if v.dataset_id in ds else None,
                                        "dataset_approved": ds[v.dataset_id].approved if v.dataset_id in ds else None, "evals": evals}))
        models_out.append(to_dict(mod, {"versions": versions}))
    cust = {c.id: c.name for c in db.scalars(select(m.Customer))}
    return {"models": models_out, "datasets": [to_dict(d) for d in ds.values()],
            "deployments": [to_dict(d, {"customer": cust.get(d.customer_id)}) for d in db.scalars(select(m.Deployment))],
            "cases": [to_dict(c, {"customer": cust.get(c.customer_id)}) for c in db.scalars(select(m.SupportCase).order_by(m.SupportCase.opened.desc()))],
            "note": "Evaluation metrics come from recorded benchmark runs."}


@router.post("/ai/model-versions/{vid}/request-release", status_code=201)
def request_release(vid: int, actor: Actor = Depends(require("ai.write")), db: Session = Depends(get_db)):
    v = get_or_404(db, m.ModelVersion, vid)
    ds = db.get(m.Dataset, v.dataset_id) if v.dataset_id else None
    evals = list(db.scalars(select(m.EvalRun).where(m.EvalRun.model_version_id == vid)))
    problems = []
    if not ds or not ds.approved:
        problems.append("Linked dataset is missing or not approved")
    if not evals:
        problems.append("No evaluation runs recorded")
    if problems:
        raise HTTPException(409, "Not ready for release: " + "; ".join(problems))
    best = max(evals, key=lambda e: e.quality)
    ap = request_approval(db, "model_release", f"Release {v.model.name} {v.version}", f"Best eval {best.benchmark}: quality {best.quality}, latency {best.latency_ms}ms, ${best.cost_per_1k_usd}/1k requests.",
                          {"model_version_id": vid}, {"trigger": f"{actor.name} requested release", "rule": "Production release needs approved dataset + evaluation evidence",
                                                      "evals": [to_dict(e) for e in evals]}, "model_version", vid, actor.label)
    db.commit()
    return to_dict(ap)


# ------------------------------------------------------------------ compute
@router.get("/compute")
def compute_overview(actor: Actor = Depends(require("view.ai")), db: Session = Depends(get_db)):
    t = today()
    return {"rates": [to_dict(r) for r in db.scalars(select(m.ComputeRate))], "series": compute_svc.monthly_series(db),
            "projects": [{"project": p.name, **compute_svc.project_compute(db, p)} for p in db.scalars(select(m.Project).where(m.Project.status == "active"))],
            "spend_30d_usd": compute_svc.usage_cost(db, since=t - timedelta(days=30)),
            "customers": compute_svc.customer_compute(db, since=t - timedelta(days=30)),
            "source": "compute_usage records x configured rates"}


class UsageIn(BaseModel):
    project_id: Optional[int] = None
    resource: str
    quantity: float = Field(gt=0, le=1_000_000)
    note: str = ""


@router.post("/compute/usage", status_code=201)
def record_usage(body: UsageIn, actor: Actor = Depends(require("compute.write")), db: Session = Depends(get_db)):
    if not db.get(m.ComputeRate, db.scalar(select(m.ComputeRate.id).where(m.ComputeRate.resource == body.resource)) or 0):
        raise HTTPException(422, "Unknown resource")
    if body.project_id:
        get_or_404(db, m.Project, body.project_id)
    u = m.ComputeUsage(day=today(), **body.model_dump())
    db.add(u)
    db.flush()
    audit(db, actor.label, "compute.usage.recorded", "compute_usage", u.id, body.model_dump())
    alert = None
    if body.project_id:
        pc = compute_svc.project_compute(db, db.get(m.Project, body.project_id))
        if pc["status"] != "ok":
            alert = f"Compute budget {pc['status'].replace('_', ' ')}: {pc['pct_of_budget']}% used. No automatic spend; further purchases need approval."
            audit(db, "system", "compute.budget.alert", "project", body.project_id, {"pct": pc["pct_of_budget"]})
    db.commit()
    return {"id": u.id, "alert": alert}


class PurchaseIn(BaseModel):
    project_id: Optional[int] = None
    resource: str
    quantity: float = Field(gt=0, le=1_000_000)
    note: str = ""


@router.post("/compute/purchase-request", status_code=201)
def purchase_request(body: PurchaseIn, actor: Actor = Depends(require("compute.write")), db: Session = Depends(get_db)):
    r = db.scalar(select(m.ComputeRate).where(m.ComputeRate.resource == body.resource))
    if not r:
        raise HTTPException(422, "Unknown resource")
    cost = round(body.quantity * r.rate_usd, 2)
    ap = request_approval(db, "spend", f"Compute purchase: {body.quantity:g} {r.unit} of {r.resource} (${cost:,.2f})", body.note,
                          {**body.model_dump(), "cost_usd": cost}, {"trigger": f"{actor.name} requested compute spend",
                                                                    "inputs": {"quantity": body.quantity, "rate_usd": r.rate_usd}, "rule": "All spending needs approval", "calculation": f"{body.quantity} x ${r.rate_usd} = ${cost}"},
                          "project", body.project_id, actor.label)
    db.commit()
    return to_dict(ap)


# ------------------------------------------------------------------ finance
@router.get("/finance")
def finance(actor: Actor = Depends(require("view.finance")), db: Session = Depends(get_db)):
    cust = {c.id: c.name for c in db.scalars(select(m.Customer))}
    return {"run_rate": fin.run_rate(db), "concentration": fin.customer_concentration(db), "revenue_series": fin.monthly_revenue_series(db),
            "invoices": [to_dict(i, {"customer": cust.get(i.customer_id)}) for i in db.scalars(select(m.Invoice).order_by(m.Invoice.issue_date.desc()))],
            "expenses": [to_dict(e) for e in db.scalars(select(m.Expense).order_by(m.Expense.day.desc()).limit(30))],
            "projects": [{"project": p.name, **fin.project_financials(db, p)} for p in db.scalars(select(m.Project).where(m.Project.status == "active"))],
            "currency": "USD (PKR display not implemented in demo)"}


class ExpenseIn(BaseModel):
    project_id: Optional[int] = None
    category: str = Field(min_length=2, max_length=40)
    amount_usd: float = Field(gt=0, le=1_000_000)
    description: str = ""


@router.post("/finance/expenses", status_code=201)
def add_expense(body: ExpenseIn, actor: Actor = Depends(require("finance.write")), db: Session = Depends(get_db)):
    e = m.Expense(day=today(), **body.model_dump())
    db.add(e)
    db.flush()
    audit(db, actor.label, "expense.recorded", "expense", e.id, body.model_dump())
    db.commit()
    return to_dict(e)


# ------------------------------------------------------------------ research / ops / growth / knowledge
@router.get("/research")
def research(actor: Actor = Depends(require("view.research")), db: Session = Depends(get_db)):
    return {"stages": ["hypothesis", "experiment", "finding", "prototype", "review", "handoff"],
            "experiments": [to_dict(e) for e in db.scalars(select(m.Experiment))]}


@router.post("/research/{eid}/advance")
def advance_experiment(eid: int, actor: Actor = Depends(require("research.write")), db: Session = Depends(get_db)):
    e = get_or_404(db, m.Experiment, eid)
    stages = ["hypothesis", "experiment", "finding", "prototype", "review", "handoff"]
    i = stages.index(e.stage)
    if i == len(stages) - 1:
        raise HTTPException(409, "Already handed off")
    if stages[i + 1] in ("review", "handoff") and not e.reproducible:
        raise HTTPException(409, "Reproducibility evidence is required before review/handoff")
    e.stage = stages[i + 1]
    audit(db, actor.label, "experiment.advanced", "experiment", e.id, {"stage": e.stage})
    db.commit()
    return to_dict(e)


@router.get("/ops")
def ops(actor: Actor = Depends(require("view.ops")), db: Session = Depends(get_db)):
    t = today()
    return {"vendors": [to_dict(v, {"days_to_renewal": (v.contract_end - t).days,
                                    "flag": "renew_soon" if (v.contract_end - t).days <= 45 else ("low_rating" if v.rating < 3.5 else None)})
                        for v in db.scalars(select(m.Vendor).order_by(m.Vendor.contract_end))],
            "checklist": [{"item": "Review expiring vendor contracts", "done": False}, {"item": "Confirm GPU reservations vs forecast", "done": False},
                          {"item": "Check pending compute purchase approvals", "done": pending_count(db) == 0}]}


@router.get("/growth")
def growth(actor: Actor = Depends(require("view.growth")), db: Session = Depends(get_db)):
    funnel = {}
    for o in db.scalars(select(m.Opportunity)):
        f = funnel.setdefault(o.stage, {"stage": o.stage, "count": 0, "value_usd": 0})
        f["count"] += 1
        f["value_usd"] += o.value_usd
    return {"funnel": [funnel[s] for s in STAGES if s in funnel], "campaigns": [to_dict(c) for c in db.scalars(select(m.Campaign))],
            "concentration": fin.customer_concentration(db), "run_rate": fin.run_rate(db)}


@router.get("/knowledge")
def knowledge(q: str = "", actor: Actor = Depends(require("view.knowledge")), db: Session = Depends(get_db)):
    stmt = select(m.KnowledgeItem)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(m.KnowledgeItem.title.ilike(like), m.KnowledgeItem.body.ilike(like), m.KnowledgeItem.tags.ilike(like)))
    return [to_dict(k) for k in db.scalars(stmt.order_by(m.KnowledgeItem.id.desc()))]


class KnowledgeIn(BaseModel):
    kind: str = Field(pattern="^(sop|decision|lesson|customer_pref)$")
    title: str = Field(min_length=3, max_length=160)
    body: str = Field(min_length=3)
    tags: str = ""


@router.post("/knowledge", status_code=201)
def add_knowledge(body: KnowledgeIn, actor: Actor = Depends(require("knowledge.write")), db: Session = Depends(get_db)):
    k = m.KnowledgeItem(**body.model_dump())
    db.add(k)
    db.flush()
    audit(db, actor.label, "knowledge.added", "knowledge", k.id, {"title": k.title})
    db.commit()
    return to_dict(k)


# ------------------------------------------------------------------ automation studio
class CompileIn(BaseModel):
    text: str = Field(min_length=10, max_length=2000)


@router.get("/workflows")
def workflows(actor: Actor = Depends(require("view.automation")), db: Session = Depends(get_db)):
    return [to_dict(w) for w in db.scalars(select(m.Workflow).order_by(m.Workflow.id.desc()))]


@router.post("/workflows/compile")
def compile_wf(body: CompileIn, actor: Actor = Depends(require("ai.assist")), db: Session = Depends(get_db)):
    if get_setting(db, "autonomy_mode")["mode"] == "manual":
        raise HTTPException(409, "Autonomy mode is 'manual': AI drafting is disabled")
    res = ai.compile_workflow(body.text)
    res["label"] = "AI-generated draft — review before saving"
    return res


class WfSave(BaseModel):
    description: str
    definition: dict
    source: str = "compiler"


@router.post("/workflows", status_code=201)
def save_wf(body: WfSave, actor: Actor = Depends(require("workflow.write")), db: Session = Depends(get_db)):
    try:
        d = ai.WorkflowDef.model_validate(body.definition).model_dump()
    except Exception as exc:
        raise HTTPException(422, f"Invalid workflow definition: {exc}")
    d = ai._enforce_gates(d)
    w = m.Workflow(name=d["name"], description=body.description, definition=d, status="draft", source=body.source)
    db.add(w)
    db.flush()
    audit(db, actor.label, "workflow.saved", "workflow", w.id, {"name": w.name})
    db.commit()
    return to_dict(w)


@router.post("/workflows/{wid}/test")
def test_wf(wid: int, actor: Actor = Depends(require("workflow.write")), db: Session = Depends(get_db)):
    w = get_or_404(db, m.Workflow, wid)
    w.last_test = ai.test_workflow(w.definition)
    if w.status == "draft":
        w.status = "tested"
    audit(db, actor.label, "workflow.tested", "workflow", w.id, {"gates": w.last_test["approval_gates"]})
    db.commit()
    return w.last_test


@router.post("/workflows/{wid}/request-activation", status_code=201)
def activate_wf(wid: int, actor: Actor = Depends(require("workflow.write")), db: Session = Depends(get_db)):
    w = get_or_404(db, m.Workflow, wid)
    if w.status != "tested":
        raise HTTPException(409, "Workflow must be previewed/tested before activation")
    ap = request_approval(db, "workflow_activation", f"Activate workflow: {w.name}", w.description[:300], {"workflow_id": w.id},
                          {"trigger": f"{actor.name} requested activation", "rule": "Workflows must be tested and approved before running",
                           "last_test": w.last_test}, "workflow", w.id, actor.label)
    db.commit()
    return to_dict(ap)


# ------------------------------------------------------------------ approvals / audit
@router.get("/approvals")
def approvals(status: Optional[str] = None, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    stmt = select(m.Approval).order_by(m.Approval.id.desc())
    if status:
        stmt = stmt.where(m.Approval.status == status)
    mine = [k for k, r in APPROVAL_ROLES.items() if actor.role in r]
    out = []
    for a in db.scalars(stmt):
        out.append(to_dict(a, {"can_decide": a.kind in mine and a.status == "pending"}))
    return out


class DecideIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=300)


@router.post("/approvals/{aid}/decide")
def decide(aid: int, body: DecideIn, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    ap = decide_approval(db, aid, body.approve, body.note, actor)
    db.commit()
    return to_dict(ap)


@router.get("/audit")
def audit_log(limit: int = 100, entity: Optional[str] = None, actor: Actor = Depends(require("view.admin")), db: Session = Depends(get_db)):
    stmt = select(m.AuditEvent).order_by(m.AuditEvent.id.desc()).limit(min(limit, 500))
    if entity:
        stmt = stmt.where(m.AuditEvent.entity == entity)
    return [to_dict(a) for a in db.scalars(stmt)]


@router.get("/audit/verify")
def audit_verify(actor: Actor = Depends(require("view.admin")), db: Session = Depends(get_db)):
    return verify_audit_chain(db)


@router.post("/admin/export")
def export_audit(actor: Actor = Depends(require("view.admin", signed_in=True)), db: Session = Depends(get_db)):
    """Write the full hash-chained audit trail to Amazon S3 (encrypted) and return a 15-minute download link."""
    bucket = os.environ.get("AURELIS_EXPORT_BUCKET")
    if not bucket or not aws_enabled():
        raise HTTPException(409, "S3 export is not connected on this deployment")
    import json as _json
    from . import aws
    events = [to_dict(a) for a in db.scalars(select(m.AuditEvent).order_by(m.AuditEvent.id))]
    body = _json.dumps({"exported_at": datetime.utcnow().isoformat() + "Z", "exported_by": actor.label,
                        "chain": verify_audit_chain(db), "events": events}, default=str, indent=1).encode()
    key = f"audit/aurelis-audit-{datetime.utcnow():%Y%m%dT%H%M%SZ}.json"
    try:
        s3 = aws.client("s3")
        s3.put_object(Bucket=bucket, Key=key, Body=body, ContentType="application/json", ServerSideEncryption="AES256")
        url = s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=900)
    except Exception:
        raise HTTPException(502, "Could not write the export to S3")
    audit(db, actor.label, "audit.exported", "audit", None, {"bucket": bucket, "key": key, "events": len(events)})
    db.commit()
    return {"bucket": bucket, "key": key, "events": len(events), "bytes": len(body), "url": url, "expires_in_s": 900}


@router.get("/events")
def bus_events(actor: Actor = Depends(require("view.admin")), db: Session = Depends(get_db)):
    return [to_dict(e) for e in db.scalars(select(m.BusEvent).order_by(m.BusEvent.id.desc()).limit(30))]


# ------------------------------------------------------------------ simulator
class SimIn(BaseModel):
    scenario: str = Field(pattern="^(lose_customer|gpu_price|api_usage|delay_project|employee_unavailable)$")
    params: dict = {}


@router.post("/simulate")
def simulate(body: SimIn, actor: Actor = Depends(require("simulate")), db: Session = Depends(get_db)):
    try:
        res = simulator.simulate(db, body.scenario, body.params)
    except (KeyError, ValueError) as exc:
        raise HTTPException(422, f"Invalid scenario parameters: {exc}")
    db.rollback()  # belt and braces: a simulation can never persist anything
    return res


# ------------------------------------------------------------------ AI command bar / search
@router.get("/search")
def search(q: str, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    like, out = f"%{q}%", []
    if has_perm(actor.role, "view.projects"):
        out += [{"type": "project", "id": p.id, "label": p.name, "route": "projects"} for p in db.scalars(select(m.Project).where(m.Project.name.ilike(like)).limit(5))]
    if has_perm(actor.role, "view.workforce"):
        out += [{"type": "person", "id": e.id, "label": f"{e.name} — {e.title}", "route": "workforce"} for e in db.scalars(select(m.Employee).where(m.Employee.name.ilike(like)).limit(5))]
    if has_perm(actor.role, "view.crm"):
        out += [{"type": "customer", "id": c.id, "label": c.name, "route": "crm"} for c in db.scalars(select(m.Customer).where(m.Customer.name.ilike(like)).limit(5))]
    if has_perm(actor.role, "view.ai"):
        out += [{"type": "model", "id": x.id, "label": x.name, "route": "ai"} for x in db.scalars(select(m.ModelRecord).where(m.ModelRecord.name.ilike(like)).limit(5))]
    return out


class CommandIn(BaseModel):
    text: str = Field(min_length=3, max_length=500)


@router.post("/ai/command")
def ai_command(body: CommandIn, actor: Actor = Depends(require("ai.assist")), db: Session = Depends(get_db)):
    if get_setting(db, "autonomy_mode")["mode"] == "manual":
        raise HTTPException(409, "Autonomy mode is 'manual': AI assistance is disabled")
    low = body.text.lower()
    if re.search(r"workflow|automate|whenever|when a|every (day|week|month)", low):
        r = ai.compile_workflow(body.text)
        return {"intent": "workflow_draft", "label": "AI-generated draft — nothing was saved", **r}
    if re.search(r"health|runway|status|how are we|kpi|summary", low):
        d = build_dashboard(db)
        rr, hi = d["run_rate"], d["health_index"]
        runway = f"{rr['runway_months']} months" if rr["runway_months"] else "not burning cash"
        txt = (f"Startup Health Index {hi['score']}/100. Monthly revenue ${rr['monthly_revenue_usd']:,.0f}, costs ${rr['monthly_costs_usd']:,.0f}, "
               f"runway: {runway}. {len(d['risks'])} open risk(s); {d['kpis']['pending_approvals']['value']} approval(s) pending.")
        return {"intent": "status", "label": "Summary generated from stored records", "text": txt, "source": "dashboard metrics"}
    mt = re.search(r"(accept|commit|take|deliver).*?(opportunit|project|deal|contract)", low)
    if mt:
        opps = [o for o in db.scalars(select(m.Opportunity).where(m.Opportunity.stage.in_(["lead", "qualified", "review"])))]
        return {"intent": "commitment", "label": "Open opportunities you can check",
                "options": [{"id": o.id, "title": o.title, "customer": o.customer.name} for o in opps]}
    return {"intent": "unknown", "text": "I can draft workflows, summarise company health, or find opportunities to check. Try: 'when a customer deployment goes degraded, create a support task, then notify the owner'."}


# ------------------------------------------------------------------ admin
@router.get("/admin/permissions")
def admin_permissions(actor: Actor = Depends(require("view.admin")), db: Session = Depends(get_db)):
    return {"roles": {r: sorted(p) for r, p in ROLE_PERMS.items()}, "approvals": {k: sorted(v) for k, v in APPROVAL_ROLES.items()},
            "users": [to_dict(u) for u in db.scalars(select(m.User))],
            "settings": {k: get_setting(db, k) for k in ("autonomy_mode", "cash_balance_usd", "utilization_target", "min_margin_pct", "pkr_per_usd")}}


class SettingIn(BaseModel):
    autonomy_mode: Optional[str] = Field(default=None, pattern="^(manual|assisted|supervised|bounded)$")
    cash_balance_usd: Optional[float] = Field(default=None, ge=0)
    utilization_target: Optional[float] = Field(default=None, gt=0.3, le=1)
    min_margin_pct: Optional[float] = Field(default=None, ge=0, le=90)
    pkr_per_usd: Optional[float] = Field(default=None, gt=1, le=10_000)


@router.post("/admin/settings")
def admin_settings(body: SettingIn, actor: Actor = Depends(require("view.admin", signed_in=True)), db: Session = Depends(get_db)):
    if actor.role != "founder":
        raise HTTPException(403, "Only the founder can change policy settings")
    d = body.model_dump(exclude_none=True)
    for k, v in d.items():
        set_setting(db, k, {"mode": v} if k == "autonomy_mode" else {"value": v})
    audit(db, actor.label, "settings.changed", "settings", None, d)
    db.commit()
    return d


@router.post("/admin/reset")
def admin_reset(actor: Actor = Depends(require("view.admin", signed_in=True)), db: Session = Depends(get_db)):
    if actor.role != "founder":
        raise HTTPException(403, "Only the founder can reset the demo")
    from .seed import seed_database
    db.close()
    seed_database(reset=True)
    return {"reset": True}


@router.post("/internal/events/{eid}/process")
def internal_process(eid: int, x_aurelis_secret: Optional[str] = Header(default=None), db: Session = Depends(get_db)):
    """Callback used by the AWS Lambda behind the EventBridge rule (shared-secret protected)."""
    secret = os.environ.get("AURELIS_INTERNAL_SECRET")
    if not secret and os.environ.get("AURELIS_INTERNAL_SECRET_ARN"):
        from .aws import secret as aws_secret
        try:
            secret = aws_secret(os.environ["AURELIS_INTERNAL_SECRET_ARN"])
        except Exception:
            secret = None
    if not secret or not x_aurelis_secret or not hmac.compare_digest(x_aurelis_secret, secret):
        raise HTTPException(403, "Forbidden")
    ev = get_or_404(db, m.BusEvent, eid, lock=True)  # a Lambda retry waits here and then sees handled=True
    did = process_event(db, ev)
    audit(db, "lambda", "event.processed", "event", ev.id, {"type": ev.type, "ran": did})
    db.commit()
    return {"processed": did}


# ------------------------------------------------------------------ digital twin (Business Execution Graph)
from .services import twin as twin_svc  # noqa: E402


@router.get("/twin")
def twin(actor: Actor = Depends(require("view.twin")), db: Session = Depends(get_db)):
    return twin_svc.build(db)


@router.get("/twin/impact")
def twin_impact(node: str, actor: Actor = Depends(require("view.twin")), db: Session = Depends(get_db)):
    try:
        return twin_svc.impact(db, node)
    except KeyError:
        raise HTTPException(404, f"Node {node} not found in the twin")


# ------------------------------------------------------------------ sticky-note planning board
class NoteIn(BaseModel):
    board: str = Field(default="ideas", pattern="^(ideas|risks|retro)$")
    text: str = Field(min_length=1, max_length=300)
    color: str = Field(default="yellow", pattern="^(yellow|blue|green|pink)$")
    x: float = Field(default=20, ge=0, le=3000)
    y: float = Field(default=20, ge=0, le=3000)


class NoteMove(BaseModel):
    x: Optional[float] = Field(default=None, ge=0, le=3000)
    y: Optional[float] = Field(default=None, ge=0, le=3000)
    text: Optional[str] = Field(default=None, min_length=1, max_length=300)
    board: Optional[str] = Field(default=None, pattern="^(ideas|risks|retro)$")


@router.get("/notes")
def notes(board: Optional[str] = None, actor: Actor = Depends(current_actor), db: Session = Depends(get_db)):
    stmt = select(m.StickyNote).order_by(m.StickyNote.id)
    if board:
        stmt = stmt.where(m.StickyNote.board == board)
    return [to_dict(n) for n in db.scalars(stmt)]


@router.post("/notes", status_code=201)
def add_note(body: NoteIn, actor: Actor = Depends(require("notes.write")), db: Session = Depends(get_db)):
    n = m.StickyNote(**body.model_dump(), author=actor.name)
    db.add(n)
    db.flush()
    audit(db, actor.label, "note.added", "note", n.id, {"board": n.board})
    db.commit()
    return to_dict(n)


@router.patch("/notes/{nid}")
def move_note(nid: int, body: NoteMove, actor: Actor = Depends(require("notes.write")), db: Session = Depends(get_db)):
    n = get_or_404(db, m.StickyNote, nid)
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(n, k, v)
    db.commit()
    return to_dict(n)


@router.delete("/notes/{nid}")
def delete_note(nid: int, actor: Actor = Depends(require("notes.write")), db: Session = Depends(get_db)):
    n = get_or_404(db, m.StickyNote, nid)
    if n.author != actor.name and actor.role != "founder":
        raise HTTPException(403, "Only the author or the founder can remove a note")
    audit(db, actor.label, "note.removed", "note", n.id, {"text": n.text[:80]})
    db.delete(n)
    db.commit()
    return {"deleted": nid}


# ------------------------------------------------------------------ investor readiness center
@router.get("/investor")
def investor(actor: Actor = Depends(require("view.finance")), db: Session = Depends(get_db)):
    """Only verified internal records; missing or estimated values are flagged, never invented."""
    rr = fin.run_rate(db)
    series = fin.monthly_revenue_series(db)
    paid = [s["paid"] for s in series][:-1]  # complete months only (current month is partial)
    growth = None
    if len(paid) >= 4 and paid[-4] > 0 and paid[-1] > 0:
        growth = round((paid[-1] / paid[-4]) ** (1 / 3) * 100 - 100, 1)
    active = db.scalars(select(m.Customer).where(m.Customer.status == "active")).all()
    mrr = sum(c.mrr_usd for c in active)
    depts: dict[str, int] = {}
    for e in db.scalars(select(m.Employee).where(m.Employee.status == "active")):
        depts[e.department.name] = depts.get(e.department.name, 0) + 1
    prod_models = db.scalars(select(m.ModelRecord).where(m.ModelRecord.status == "production")).all()
    conc = fin.customer_concentration(db)

    def item(section, label, value, status, source):
        return {"section": section, "label": label, "value": value, "status": status, "source": source}
    items = [
        item("Traction", "Active business customers", len(active), "verified", "customers.status = active"),
        item("Traction", "Subscription MRR", round(mrr, 2), "verified", "customers.mrr_usd"),
        item("Traction", "Monthly revenue run-rate", rr["monthly_revenue_usd"], "estimated", rr["basis"]),
        item("Traction", "Paid revenue growth (3-mo CMGR, complete months)", growth, "verified" if growth is not None else "missing", "paid invoices by month"),
        item("Traction", "Top customer share", conc.get("top_share_pct"), "estimated", "share of monthly revenue run-rate"),
        item("Financials", "Cash balance", rr["cash_usd"], "verified", "finance setting (entered by finance)"),
        item("Financials", "Monthly net burn", rr["monthly_net_usd"], "estimated", "run-rate revenue minus payroll, compute and expenses"),
        item("Financials", "Runway (months)", rr["runway_months"], "estimated", rr["runway_note"]),
        item("Financials", "Audited accounts", None, "missing", "not held in AURELIS"),
        item("Team", "Headcount", sum(depts.values()), "verified", "employees"),
        item("Team", "Departments", depts, "verified", "employees.department"),
        item("Product", "Models in production", [x.name for x in prod_models], "verified", "models.status = production"),
        item("Product", "Live customer deployments", db.query(m.Deployment).filter(m.Deployment.status.in_(["live", "degraded"])).count(), "verified", "deployments"),
        item("Product", "Net revenue retention", None, "missing", "requires 12 months of cohort data"),
    ]
    total = len(items)
    return {"items": items, "completeness_pct": round(sum(1 for i in items if i["status"] != "missing") / total * 100),
            "verified": sum(1 for i in items if i["status"] == "verified"), "estimated": sum(1 for i in items if i["status"] == "estimated"),
            "missing": sum(1 for i in items if i["status"] == "missing"),
            "note": "Snapshot built only from internal records. Estimated and missing values are labelled; nothing is fabricated."}


# ------------------------------------------------------------------ AI incidents & prompt registry
@router.get("/ai/reliability")
def ai_reliability(actor: Actor = Depends(require("view.ai")), db: Session = Depends(get_db)):
    emp = {e.id: e.name for e in db.scalars(select(m.Employee))}
    return {"incidents": [to_dict(i, {"owner": emp.get(i.owner_id)}) for i in db.scalars(select(m.Incident).order_by(m.Incident.started.desc()))],
            "prompts": [to_dict(p, {"owner": emp.get(p.owner_id)}) for p in db.scalars(select(m.PromptVersion).order_by(m.PromptVersion.name, m.PromptVersion.id))]}


class IncidentNote(BaseModel):
    note: str = Field(min_length=2, max_length=300)
    status: Optional[str] = Field(default=None, pattern="^(open|mitigated|resolved)$")


@router.post("/ai/incidents/{iid}/update")
def update_incident(iid: int, body: IncidentNote, actor: Actor = Depends(require("ai.write")), db: Session = Depends(get_db)):
    i = get_or_404(db, m.Incident, iid)
    i.timeline = [*i.timeline, {"ts": datetime.utcnow().isoformat(timespec="minutes"), "note": body.note, "by": actor.name}]
    if body.status:
        i.status = body.status
    audit(db, actor.label, "incident.updated", "incident", i.id, body.model_dump())
    db.commit()
    return to_dict(i)


@router.post("/ai/prompts/{pid}/promote", status_code=201)
def promote_prompt(pid: int, actor: Actor = Depends(require("ai.write")), db: Session = Depends(get_db)):
    p = get_or_404(db, m.PromptVersion, pid)
    if p.pass_rate is None or p.test_cases < 10:
        raise HTTPException(409, "Prompt needs an evaluation (>= 10 test cases) before promotion")
    if p.pass_rate < 0.9:
        raise HTTPException(409, f"Pass rate {p.pass_rate:.0%} is below the 90% release bar")
    p.status = "released"
    for other in db.scalars(select(m.PromptVersion).where(m.PromptVersion.name == p.name, m.PromptVersion.id != p.id, m.PromptVersion.status == "released")):
        other.status = "retired"
    audit(db, actor.label, "prompt.promoted", "prompt", p.id, {"name": p.name, "version": p.version, "pass_rate": p.pass_rate})
    db.commit()
    return to_dict(p)


# ------------------------------------------------------------------ timesheets
class TimeIn(BaseModel):
    employee_id: int
    project_id: int
    day: date
    hours: float = Field(gt=0, le=12)


@router.get("/timesheets")
def timesheets(week_start: Optional[date] = None, actor: Actor = Depends(require("view.workforce")), db: Session = Depends(get_db)):
    ws = week_start or (today() - timedelta(days=today().weekday()))
    we = ws + timedelta(days=6)
    emp = {e.id: e.name for e in db.scalars(select(m.Employee))}
    prj = {x.id: x.name for x in db.scalars(select(m.Project))}
    rows: dict = {}
    for te in db.scalars(select(m.TimeEntry).where(m.TimeEntry.day >= ws, m.TimeEntry.day <= we)):
        r = rows.setdefault((te.employee_id, te.project_id), {"employee": emp.get(te.employee_id), "project": prj.get(te.project_id),
                                                             "days": [0.0] * 7, "total": 0.0})
        r["days"][(te.day - ws).days] += te.hours
        r["total"] += te.hours
    out = sorted(rows.values(), key=lambda r: (r["employee"] or "", r["project"] or ""))
    for r in out:
        r["days"] = [round(d, 2) for d in r["days"]]
        r["total"] = round(r["total"], 2)
    return {"week_start": ws.isoformat(), "week_end": we.isoformat(), "rows": out,
            "total_hours": round(sum(r["total"] for r in out), 2), "source": "time_entries"}


@router.post("/time-entries", status_code=201)
def log_time(body: TimeIn, actor: Actor = Depends(require("task.write")), db: Session = Depends(get_db)):
    get_or_404(db, m.Employee, body.employee_id, lock=True)  # serialises the daily-limit check per person
    get_or_404(db, m.Project, body.project_id)
    if body.day > today():
        raise HTTPException(422, "Time cannot be logged for a future day")
    logged = db.scalar(select(func.coalesce(func.sum(m.TimeEntry.hours), 0)).where(
        m.TimeEntry.employee_id == body.employee_id, m.TimeEntry.day == body.day)) or 0
    if logged + body.hours > 16:
        raise HTTPException(422, f"Daily limit exceeded: {logged:g}h already logged on {body.day}")
    te = m.TimeEntry(**body.model_dump())
    db.add(te)
    db.flush()
    audit(db, actor.label, "time.logged", "time_entry", te.id, body.model_dump())
    db.commit()
    return to_dict(te)


# ------------------------------------------------------------------ measured impact (blueprint §14)
@router.get("/impact")
def impact(actor: Actor = Depends(require("view.overview")), db: Session = Depends(get_db)):
    import time
    approvals = list(db.scalars(select(m.Approval)))
    tasks = list(db.scalars(select(m.Task).join(m.Project).where(m.Project.status == "active")))
    complete = [t for t in tasks if t.assignee_id and (t.due or t.milestone_id)]
    with_dep = [t for t in tasks if t.depends_on]
    opp = db.scalars(select(m.Opportunity).where(m.Opportunity.stage.in_(["lead", "qualified", "review"])).order_by(m.Opportunity.id.desc())).first()
    timing = None
    if opp:
        t0 = time.perf_counter()
        res = commit_svc.evaluate(db, opp)
        timing = {"opportunity": opp.title, "elapsed_ms": round((time.perf_counter() - t0) * 1000, 1),
                  "checks": len(res.get("checks", [])), "recommendation": res["recommendation"]}
        db.rollback()
    modules = ["crm", "capacity", "projects", "compute", "finance", "approvals", "audit"]
    return {
        "commitment_check": timing,
        "approvals": {"total": len(approvals), "held_for_human": sum(1 for a in approvals if a.status == "pending"),
                      "approved": sum(1 for a in approvals if a.status in ("approved", "executed")),
                      "rejected": sum(1 for a in approvals if a.status == "rejected")},
        "tasks": {"total": len(tasks), "owner_and_date_pct": round(len(complete) / len(tasks) * 100, 1) if tasks else None,
                  "with_dependencies": len(with_dep)},
        "connected_modules_in_core_flow": len(modules),
        "audit_events": db.scalar(select(func.count()).select_from(m.AuditEvent)),
        "note": "Measured live from stored records; commitment timing is one fresh evaluation on this server.",
    }
