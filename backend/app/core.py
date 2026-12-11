"""Cross-cutting concerns: clock, RBAC, audit trail, event bus, approval gates."""
import hashlib
import json
import os
from datetime import date, datetime
from typing import Callable, Optional

from fastapi import Depends, Header, HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .db import get_db
from . import models as m


# ---------------------------------------------------------------- clock
def today() -> date:
    """Deterministic clock override for tests/demo (AURELIS_TODAY=YYYY-MM-DD)."""
    v = os.environ.get("AURELIS_TODAY")
    return date.fromisoformat(v) if v else date.today()


# ---------------------------------------------------------------- RBAC
VIEWS = ["overview", "twin", "bi", "projects", "workforce", "ai", "research", "ops", "crm",
         "finance", "growth", "automation", "knowledge", "admin", "hr", "compliance"]

ROLE_PERMS: dict[str, set[str]] = {
    "founder": {"*"},
    "ops": {"notes.write", "view.twin", "view.overview", "view.bi", "view.projects", "view.workforce", "view.ops", "view.crm",
            "view.automation", "view.knowledge", "view.ai",
            "project.write", "task.write", "allocation.confirm", "ops.write", "workflow.write",
            "simulate", "ai.assist", "commitment.read", "knowledge.write",
            "view.hr", "view.compliance", "compliance.write", "strategy.write", "team.write"},
    "ai_lead": {"notes.write", "view.twin", "view.overview", "view.projects", "view.ai", "view.research", "view.knowledge",
                "view.workforce", "view.crm",
                "task.write", "ai.write", "compute.write", "ai.assist", "knowledge.write", "commitment.read"},
    "researcher": {"notes.write", "view.overview", "view.research", "view.ai", "view.projects", "view.knowledge",
                   "research.write", "task.write", "knowledge.write"},
    "hr": {"notes.write", "view.overview", "view.workforce", "view.knowledge", "view.projects",
           "people.write", "knowledge.write", "view.hr", "view.compliance"},
    "finance": {"notes.write", "view.twin", "view.overview", "view.bi", "view.finance", "view.projects", "view.crm", "view.knowledge",
                "finance.write", "simulate", "commitment.read", "compute.write", "view.compliance", "compliance.write", "view.ops"},
    "growth": {"notes.write", "view.twin", "view.overview", "view.bi", "view.crm", "view.growth", "view.knowledge", "view.projects",
               "crm.write", "commitment.request", "commitment.read", "message.draft", "growth.write",
               "ai.assist", "knowledge.write"},
    "cs": {"notes.write", "view.overview", "view.crm", "view.ai", "view.knowledge", "view.projects",
           "cs.write", "message.draft", "ai.assist", "knowledge.write"},
}

# who may decide each approval kind (mandatory gates, blueprint section 11)
APPROVAL_ROLES: dict[str, set[str]] = {
    "commitment": {"founder"},
    "capacity_review": {"ops", "founder"},
    "spend": {"finance", "founder"},
    "customer_message": {"founder"},
    "model_release": {"ai_lead", "founder"},
    "workflow_activation": {"ops", "founder"},
    "hr_action": {"founder"},            # rejecting applicants, hiring / employment-status changes
    "purchase_order": {"finance", "founder"},
}


def has_perm(role: str, perm: str) -> bool:
    p = ROLE_PERMS.get(role, set())
    return "*" in p or perm in p


class Actor:
    def __init__(self, user: m.User, demo: bool = False):
        self.demo = demo  # True when chosen through the public role switcher rather than a signed-in session
        self.user = user
        self.id = user.id
        self.name = user.name
        self.role = user.role

    @property
    def label(self) -> str:
        return f"{self.user.name} ({self.user.role})"


def current_actor(x_persona: Optional[str] = Header(default=None), authorization: Optional[str] = Header(default=None),
                  db: Session = Depends(get_db)) -> Actor:
    """A Cognito access token (Authorization: Bearer) identifies a signed-in member by verified email.
    Otherwise the demo role switcher applies: the persona id is sent in X-Persona. Permissions are enforced
    on the backend for every request either way. Members who signed up with a password cannot be selected
    through the switcher once Cognito is connected."""
    from .services import auth
    if authorization and authorization.lower().startswith("bearer "):
        email = auth.email_for_token(authorization[7:].strip())
        user = db.scalar(select(m.User).where(m.User.email == email))
        if not user:
            raise HTTPException(401, "No workspace member for this account.")
        return Actor(user)
    if not x_persona or not x_persona.isdigit():
        raise HTTPException(401, "Sign in, or select a demo persona (X-Persona header).")
    user = db.get(m.User, int(x_persona))
    if not user:
        raise HTTPException(401, "Unknown persona.")
    if user.email and auth.enabled():
        raise HTTPException(401, "This account signs in with its password.")
    return Actor(user, demo=True)


def require(perm: str, signed_in: bool = False) -> Callable:
    """signed_in=True marks operations the public demo accounts may not perform once real sign-in is connected:
    anyone can pick a demo role, so they must never reset data, change policy, export, or mint integration tokens."""
    def dep(actor: Actor = Depends(current_actor)) -> Actor:
        if not has_perm(actor.role, perm):
            raise HTTPException(403, f"Role '{actor.role}' lacks permission '{perm}'.")
        if signed_in and actor.demo:
            from .services import auth
            if auth.enabled():
                raise HTTPException(403, "Demo accounts cannot do this. Sign in with your own account.")
        return actor
    return dep


# ---------------------------------------------------------------- audit
def _hash(prev: str, payload: dict) -> str:
    return hashlib.sha256((prev + json.dumps(payload, sort_keys=True, default=str)).encode()).hexdigest()


def audit(db: Session, actor: str, action: str, entity: str = "", entity_id: Optional[int] = None,
          detail: Optional[dict] = None) -> m.AuditEvent:
    if db.get_bind().dialect.name == "postgresql":
        # one writer at a time extends the hash chain; released when this transaction ends
        db.execute(text("SELECT pg_advisory_xact_lock(424243)"))
    last = db.scalars(select(m.AuditEvent).order_by(m.AuditEvent.id.desc()).limit(1)).first()
    prev = last.hash if last else "GENESIS"
    ts = datetime.utcnow().replace(microsecond=0)
    detail = json.loads(json.dumps(detail or {}, default=str))
    ev = m.AuditEvent(ts=ts, actor=actor, action=action, entity=entity, entity_id=entity_id,
                      detail=detail, prev_hash=prev)
    ev.hash = _hash(prev, {"ts": ts.isoformat(), "actor": actor, "action": action, "entity": entity,
                           "entity_id": entity_id, "detail": detail})
    db.add(ev)
    db.flush()
    return ev


def verify_audit_chain(db: Session) -> dict:
    prev = "GENESIS"
    n = 0
    for ev in db.scalars(select(m.AuditEvent).order_by(m.AuditEvent.id)):
        expect = _hash(prev, {"ts": ev.ts.isoformat(), "actor": ev.actor, "action": ev.action,
                              "entity": ev.entity, "entity_id": ev.entity_id, "detail": ev.detail})
        if ev.prev_hash != prev or ev.hash != expect:
            return {"valid": False, "broken_at": ev.id, "checked": n}
        prev = ev.hash
        n += 1
    return {"valid": True, "checked": n}


# ---------------------------------------------------------------- settings
DEFAULT_SETTINGS = {
    "autonomy_mode": {"mode": "assisted"},  # manual / assisted / supervised / bounded
    "cash_balance_usd": {"value": 180000},
    "utilization_target": {"value": 0.85},
    "min_margin_pct": {"value": 12},
    "spend_approval_threshold_usd": {"value": 0},  # any purchase needs approval (0 = always)
    "pkr_per_usd": {"value": 280},  # display rate for PKR views (configurable; not a live FX feed)
}


def get_setting(db: Session, key: str):
    s = db.get(m.Setting, key)
    return (s.value if s else DEFAULT_SETTINGS[key])


def set_setting(db: Session, key: str, value: dict):
    s = db.get(m.Setting, key)
    if s:
        s.value = value
    else:
        db.add(m.Setting(key=key, value=value))


# ---------------------------------------------------------------- event bus
EVENT_HANDLERS: dict[str, list[Callable]] = {}


def on_event(event_type: str):
    def deco(fn):
        EVENT_HANDLERS.setdefault(event_type, []).append(fn)
        return fn
    return deco


def aws_enabled() -> bool:
    return os.environ.get("AURELIS_AWS_ENABLED") == "1"


def eventbridge_enabled() -> bool:
    """Events are published to Amazon EventBridge only when a bus is configured (other AWS services can be on without it)."""
    return aws_enabled() and bool(os.environ.get("AURELIS_EVENT_BUS"))


def _publish_eventbridge(ev: m.BusEvent) -> bool:
    try:
        from . import aws
        client = aws.client("events")
        resp = client.put_events(Entries=[{
            "Source": "aurelis.app", "DetailType": ev.type,
            "Detail": json.dumps({"event_id": ev.id, **ev.detail}, default=str),
            "EventBusName": os.environ.get("AURELIS_EVENT_BUS", "default"),
        }])
        return resp.get("FailedEntryCount", 1) == 0
    except Exception:
        return False


def process_event(db: Session, ev: m.BusEvent) -> bool:
    """Idempotent: running twice (e.g. Lambda retry) does nothing the second time."""
    if ev.handled:
        return False
    for fn in EVENT_HANDLERS.get(ev.type, []):
        fn(db, ev)
    ev.handled = True
    return True


def emit(db: Session, event_type: str, detail: dict, actor: str = "system") -> m.BusEvent:
    ev = m.BusEvent(type=event_type, detail=json.loads(json.dumps(detail, default=str)))
    db.add(ev)
    db.flush()
    audit(db, actor, f"event.{event_type}", "event", ev.id, ev.detail)
    if eventbridge_enabled():
        if _publish_eventbridge(ev):
            ev.delivery = "eventbridge"  # Lambda will call back /api/internal/events/{id}/process
            return ev
        ev.delivery = "eventbridge_failed"  # fall back to inline so business logic never stalls
    process_event(db, ev)
    return ev


# ---------------------------------------------------------------- approvals
EXECUTORS: dict[str, Callable] = {}
REJECTORS: dict[str, Callable] = {}


def executor(kind: str):
    def deco(fn):
        EXECUTORS[kind] = fn
        return fn
    return deco


def rejector(kind: str):
    def deco(fn):
        REJECTORS[kind] = fn
        return fn
    return deco


def request_approval(db: Session, kind: str, title: str, summary: str, payload: dict, evidence: dict,
                     entity: str, entity_id: Optional[int], requested_by: str) -> m.Approval:
    mode = get_setting(db, "autonomy_mode")["mode"]
    ap = m.Approval(kind=kind, title=title, summary=summary, payload=payload, evidence=evidence,
                    entity=entity, entity_id=entity_id, required_role="/".join(sorted(APPROVAL_ROLES[kind])),
                    requested_by=requested_by)
    ap.evidence = {**evidence, "autonomy_mode": mode, "requested_at": datetime.utcnow().isoformat(timespec="seconds")}
    db.add(ap)
    db.flush()
    audit(db, requested_by, "approval.requested", "approval", ap.id,
          {"kind": kind, "title": title, "entity": entity, "entity_id": entity_id})
    return ap


def decide_approval(db: Session, approval_id: int, approve: bool, note: str, actor: Actor) -> m.Approval:
    ap = db.get(m.Approval, approval_id, with_for_update=True)  # row lock: concurrent deciders queue up and see the result
    if not ap:
        raise HTTPException(404, "Approval not found")
    if ap.status != "pending":
        raise HTTPException(409, f"Approval already {ap.status}")
    if actor.role not in APPROVAL_ROLES.get(ap.kind, set()):
        raise HTTPException(403, f"Role '{actor.role}' cannot decide '{ap.kind}' approvals "
                                 f"(requires {ap.required_role}).")
    ap.decided_by = actor.label
    ap.decided = datetime.utcnow()
    ap.decision_note = note or ""
    if approve:
        ap.status = "approved"
        audit(db, actor.label, "approval.approved", "approval", ap.id, {"kind": ap.kind, "note": note})
        try:
            ap.result = EXECUTORS[ap.kind](db, ap, actor) or {}
            ap.status = "executed"
            audit(db, actor.label, "approval.executed", "approval", ap.id, {"kind": ap.kind, "result": ap.result})
        except HTTPException:
            raise
        except Exception as exc:  # recorded, not swallowed silently
            ap.status = "failed"
            ap.result = {"error": str(exc)}
            audit(db, actor.label, "approval.failed", "approval", ap.id, {"error": str(exc)})
    else:
        ap.status = "rejected"
        audit(db, actor.label, "approval.rejected", "approval", ap.id, {"kind": ap.kind, "note": note})
        if ap.kind in REJECTORS:
            REJECTORS[ap.kind](db, ap, actor)
    return ap
