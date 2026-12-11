"""Multi-team workspaces and inbound integration connectors.

Teams scope people and projects. Integrations accept webhooks authenticated by a token from accounting, HRIS, Git and
ticketing tools and turn them into business events on the same bus (EventBridge in AWS mode). Same rules as the
rest of the API: backend permission check -> validation -> audit.
"""
import hashlib
import secrets
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from . import models as m
from .core import Actor, require, audit, emit, today
from .db import get_db
from .services import capacity as cap

router = APIRouter(prefix="/api")
KINDS = {
    "accounting": {"label": "Accounting", "events": ["invoice.paid", "invoice.created"], "note": "invoice.paid marks a matching invoice as paid"},
    "hris": {"label": "HRIS", "events": ["employee.joined", "employee.left", "leave.requested"], "note": "recorded on the event bus"},
    "git": {"label": "Git", "events": ["push", "pull_request", "release"], "note": "recorded on the event bus"},
    "ticketing": {"label": "Ticketing", "events": ["ticket.opened", "ticket.closed"], "note": "recorded on the event bus"},
}
MAX_BODY = 64 * 1024


def _d(o, **extra):
    from .api import to_dict
    return to_dict(o, extra or None)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ teams
class TeamIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    kind: str = Field(default="business_unit", pattern="^(business_unit|client_team)$")
    description: str = Field(default="", max_length=200)


class AssignIn(BaseModel):
    team_id: Optional[int] = None


@router.get("/teams")
def teams(actor: Actor = Depends(require("view.workforce")), db: Session = Depends(get_db)):
    t = today()
    from datetime import timedelta
    util = {e["employee_id"]: e["utilization"] for e in cap.utilization(db, t, t + timedelta(weeks=4))["employees"]}
    out = []
    for tm in db.scalars(select(m.Team).order_by(m.Team.id)):
        people = list(db.scalars(select(m.Employee).where(m.Employee.team_id == tm.id)))
        projs = list(db.scalars(select(m.Project).where(m.Project.team_id == tm.id)))
        us = [util[e.id] for e in people if e.id in util]
        out.append(_d(tm, people=len(people), projects=len(projs), active_projects=sum(1 for p in projs if p.status == "active"),
                      contract_value_usd=round(sum(p.contract_value_usd for p in projs)),
                      utilization_4w=round(sum(us) / len(us), 3) if us else None))
    return out


@router.get("/teams/{tid}")
def team_detail(tid: int, actor: Actor = Depends(require("view.workforce")), db: Session = Depends(get_db)):
    tm = db.get(m.Team, tid)
    if not tm:
        raise HTTPException(404, "Team not found")
    return {**_d(tm),
            "people": [{"id": e.id, "name": e.name, "title": e.title} for e in db.scalars(select(m.Employee).where(m.Employee.team_id == tid).order_by(m.Employee.id))],
            "projects": [{"id": p.id, "name": p.name, "status": p.status} for p in db.scalars(select(m.Project).where(m.Project.team_id == tid).order_by(m.Project.id))]}


@router.post("/teams", status_code=201)
def create_team(body: TeamIn, actor: Actor = Depends(require("team.write")), db: Session = Depends(get_db)):
    name = body.name.strip()
    if db.scalar(select(m.Team).where(func.lower(m.Team.name) == name.lower())):
        raise HTTPException(409, "A team with this name already exists")
    tm = m.Team(name=name, kind=body.kind, description=body.description.strip())
    db.add(tm)
    db.flush()
    audit(db, actor.label, "team.create", "team", tm.id, {"name": tm.name, "kind": tm.kind})
    db.commit()
    return _d(tm)


def _assign(db, actor, model, oid, team_id, label):
    o = db.get(model, oid)
    if not o:
        raise HTTPException(404, f"{label} not found")
    if team_id is not None and not db.get(m.Team, team_id):
        raise HTTPException(404, "Team not found")
    before = o.team_id
    o.team_id = team_id
    audit(db, actor.label, f"team.assign_{label}", label, oid, {"from": before, "to": team_id})
    db.commit()
    return {"id": oid, "team_id": team_id}


@router.put("/employees/{eid}/team")
def assign_employee(eid: int, body: AssignIn, actor: Actor = Depends(require("team.write")), db: Session = Depends(get_db)):
    return _assign(db, actor, m.Employee, eid, body.team_id, "employee")


@router.put("/projects/{pid}/team")
def assign_project(pid: int, body: AssignIn, actor: Actor = Depends(require("team.write")), db: Session = Depends(get_db)):
    return _assign(db, actor, m.Project, pid, body.team_id, "project")


# ------------------------------------------------------------------ integrations
class IntegrationIn(BaseModel):
    kind: str = Field(pattern="^(accounting|hris|git|ticketing)$")
    name: str = Field(min_length=2, max_length=80)


class StatusIn(BaseModel):
    status: str = Field(pattern="^(active|paused)$")


def _public(i: m.Integration) -> dict:
    return {"id": i.id, "kind": i.kind, "name": i.name, "status": i.status, "created": i.created.isoformat(),
            "last_event_at": i.last_event_at.isoformat() if i.last_event_at else None, "event_count": i.event_count,
            "webhook_path": f"/api/integrations/{i.id}/webhook", "events": KINDS[i.kind]["events"]}


@router.get("/integrations")
def integrations(actor: Actor = Depends(require("view.admin")), db: Session = Depends(get_db)):
    return {"kinds": KINDS, "items": [_public(i) for i in db.scalars(select(m.Integration).order_by(m.Integration.id))]}


@router.post("/integrations", status_code=201)
def create_integration(body: IntegrationIn, actor: Actor = Depends(require("integration.write", signed_in=True)), db: Session = Depends(get_db)):
    token = "aur_" + secrets.token_urlsafe(32)
    i = m.Integration(kind=body.kind, name=body.name.strip(), token_hash=_hash(token))
    db.add(i)
    db.flush()
    audit(db, actor.label, "integration.create", "integration", i.id, {"kind": i.kind, "name": i.name})
    db.commit()
    return {**_public(i), "token": token}  # shown once


@router.post("/integrations/{iid}/rotate")
def rotate_integration(iid: int, actor: Actor = Depends(require("integration.write", signed_in=True)), db: Session = Depends(get_db)):
    i = db.get(m.Integration, iid)
    if not i:
        raise HTTPException(404, "Integration not found")
    token = "aur_" + secrets.token_urlsafe(32)
    i.token_hash = _hash(token)
    audit(db, actor.label, "integration.rotate", "integration", i.id, {"name": i.name})
    db.commit()
    return {**_public(i), "token": token}


@router.patch("/integrations/{iid}")
def set_integration_status(iid: int, body: StatusIn, actor: Actor = Depends(require("integration.write", signed_in=True)), db: Session = Depends(get_db)):
    i = db.get(m.Integration, iid)
    if not i:
        raise HTTPException(404, "Integration not found")
    i.status = body.status
    audit(db, actor.label, "integration.status", "integration", i.id, {"status": body.status})
    db.commit()
    return _public(i)


def _ingest(db: Session, i: m.Integration, payload: dict, who: str) -> dict:
    """Validate the event name for this connector, apply the one allowed side effect, publish to the bus."""
    ev = str(payload.get("event", ""))
    if ev not in KINDS[i.kind]["events"]:
        raise HTTPException(422, f"Unknown event '{ev}' for a {i.kind} connector. Expected one of: {', '.join(KINDS[i.kind]['events'])}")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    applied = None
    if i.kind == "accounting" and ev == "invoice.paid":
        inv = db.get(m.Invoice, int(data["invoice_id"])) if str(data.get("invoice_id", "")).isdigit() else None
        if inv and inv.status != "paid":
            inv.status, inv.paid_date = "paid", today()
            applied = f"invoice {inv.id} marked paid"
    summary = {k: (v if isinstance(v, (int, float, bool)) else str(v)[:120]) for k, v in list(data.items())[:12]}
    i.event_count += 1
    i.last_event_at = datetime.utcnow()
    bus = emit(db, f"integration.{i.kind}.{ev}", {"integration": i.name, "integration_id": i.id, "data": summary, "applied": applied}, who)
    db.commit()
    return {"accepted": True, "event_id": bus.id, "applied": applied}


@router.post("/integrations/{iid}/webhook", status_code=202)
async def webhook(iid: int, request: Request, x_integration_token: Optional[str] = Header(default=None), db: Session = Depends(get_db)):
    i = db.get(m.Integration, iid)
    ok = bool(i and x_integration_token and secrets.compare_digest(i.token_hash, _hash(x_integration_token)))
    if not ok:
        raise HTTPException(401, "Invalid integration token")
    if i.status != "active":
        raise HTTPException(409, "This integration is paused")
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, "Payload too large")
    try:
        import json
        payload = json.loads(raw or b"{}")
    except ValueError:
        raise HTTPException(400, "Body must be JSON")
    if not isinstance(payload, dict):
        raise HTTPException(400, "Body must be a JSON object")
    return _ingest(db, i, payload, f"integration:{i.name}")


@router.post("/integrations/{iid}/test")
def test_integration(iid: int, actor: Actor = Depends(require("integration.write", signed_in=True)), db: Session = Depends(get_db)):
    """Sends a sample event through the same path a webhook takes (no invoice is changed)."""
    i = db.get(m.Integration, iid)
    if not i:
        raise HTTPException(404, "Integration not found")
    sample = {"event": KINDS[i.kind]["events"][-1] if i.kind == "accounting" else KINDS[i.kind]["events"][0], "data": {"source": "test", "sent_by": actor.name}}
    return _ingest(db, i, sample, actor.label)
