"""Business Execution Graph: a live digital twin of the company built from stored records.

Nodes: customers, opportunities, projects, people, skills, models, deployments.
Edges: pipeline, contract, assignment, skill, deployment, model-in-use.
Impact analysis walks typed relationships (deterministic), so 'what breaks if X changes'
is traceable to records, never guessed."""
from collections import defaultdict
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from ..core import today
from . import finance as fin, capacity as cap, compute as compute_svc

OPEN_STAGES = ("lead", "qualified", "review", "committed")


def _util_map(db: Session) -> dict:
    t = today()
    return {e["employee_id"]: e["utilization"] for e in cap.utilization(db, t, t + timedelta(weeks=4))["employees"]}


def build(db: Session) -> dict:
    nodes, edges = {}, []
    t = today()
    util = _util_map(db)

    def node(nid, typ, label, status="ok", **metrics):
        nodes[nid] = {"id": nid, "type": typ, "label": label, "status": status, "metrics": metrics}

    projects = list(db.scalars(select(m.Project).where(m.Project.status == "active")))
    proj_ids = {p.id for p in projects}
    assignments = [a for a in db.scalars(select(m.Assignment).where(m.Assignment.status == "confirmed"))
                   if a.project_id in proj_ids and a.end >= t]
    deployments = list(db.scalars(select(m.Deployment).where(m.Deployment.status != "retired")))
    opps = list(db.scalars(select(m.Opportunity).where(m.Opportunity.stage.in_(OPEN_STAGES))))
    open_cases = defaultdict(list)
    for c in db.scalars(select(m.SupportCase).where(m.SupportCase.status != "closed")):
        open_cases[c.customer_id].append(c)

    # customers that are connected to anything
    cust_ids = {p.customer_id for p in projects} | {d.customer_id for d in deployments} | {o.customer_id for o in opps}
    for c in db.scalars(select(m.Customer).where(m.Customer.id.in_(cust_ids))):
        breach = any(d.customer_id == c.id and d.uptime_30d is not None and d.uptime_30d < d.sla_uptime_target for d in deployments)
        sev = any(x.severity in ("high", "critical") for x in open_cases[c.id])
        node(f"customer:{c.id}", "customer", c.name, "bad" if breach or sev else ("warn" if open_cases[c.id] else "ok"),
             monthly_revenue_usd=fin.customer_monthly_revenue(db, c), open_cases=len(open_cases[c.id]), status_text=c.status)

    for o in opps:
        node(f"opportunity:{o.id}", "opportunity", o.title, "ok", value_usd=o.value_usd, stage=o.stage,
             recommendation=(o.assessment or {}).get("recommendation"))
        edges.append({"source": f"customer:{o.customer_id}", "target": f"opportunity:{o.id}", "kind": "pipeline", "label": o.stage})

    for p in projects:
        h = fin.project_health(db, p)
        cb = compute_svc.project_compute(db, p)
        node(f"project:{p.id}", "project", p.name, {"green": "ok", "amber": "warn", "red": "bad"}[h["level"]],
             contract_usd=p.contract_value_usd, progress_pct=h["progress_pct"], end=p.end.isoformat(),
             compute_pct=cb["pct_of_budget"], reasons=h["reasons"])
        edges.append({"source": f"customer:{p.customer_id}", "target": f"project:{p.id}", "kind": "contract", "label": "contract"})

    emp_ids = {a.employee_id for a in assignments}
    emps = {e.id: e for e in db.scalars(select(m.Employee))}
    for eid in emp_ids:
        e = emps[eid]
        u = util.get(eid)
        node(f"employee:{eid}", "employee", e.name, "bad" if u and u > 1.0 else ("warn" if u and u > .9 else "ok"),
             title=e.title, utilization_4w=u, skills=e.skills)
    hours = defaultdict(float)
    for a in assignments:
        hours[(a.project_id, a.employee_id)] += a.hours_per_week
    for (pid, eid), h in hours.items():
        edges.append({"source": f"project:{pid}", "target": f"employee:{eid}", "kind": "assignment", "label": f"{h:g}h/wk", "weight": h})

    # skills = the scarce resource the company actually sells
    holders = defaultdict(list)
    for e in emps.values():
        for s, lvl in (e.skills or {}).items():
            if lvl >= cap.MIN_SKILL_LEVEL:
                holders[s].append(e.id)
    for s, ids in holders.items():
        loads = [util.get(i) or 0 for i in ids]
        busy = sum(1 for x in loads if x > .9) / len(ids)
        node(f"skill:{s}", "skill", s, "bad" if busy >= .6 else ("warn" if busy >= .35 else "ok"),
             holders=len(ids), avg_utilization=round(sum(loads) / len(ids), 3), busy_share=round(busy, 2))
        for i in ids:
            if i in emp_ids:
                edges.append({"source": f"employee:{i}", "target": f"skill:{s}", "kind": "skill", "label": f"level {emps[i].skills[s]}"})

    mv = {v.id: v for v in db.scalars(select(m.ModelVersion))}
    used_models = set()
    for d in deployments:
        breach = d.uptime_30d is not None and d.uptime_30d < d.sla_uptime_target
        v = mv.get(d.model_version_id)
        cname = nodes.get(f"customer:{d.customer_id}", {}).get("label", "")
        node(f"deployment:{d.id}", "deployment", f"{cname} · {d.environment}",
             "bad" if d.status == "degraded" or breach else ("warn" if d.status == "planned" else "ok"),
             status_text=d.status, uptime_30d=d.uptime_30d, sla=d.sla_uptime_target,
             model=f"{v.model.name} {v.version}" if v else None)
        edges.append({"source": f"customer:{d.customer_id}", "target": f"deployment:{d.id}", "kind": "deployment", "label": d.status})
        if d.project_id in proj_ids:
            edges.append({"source": f"project:{d.project_id}", "target": f"deployment:{d.id}", "kind": "delivers", "label": "delivers"})
        if v:
            used_models.add(v.model_id)
            edges.append({"source": f"deployment:{d.id}", "target": f"model:{v.model_id}", "kind": "model", "label": v.version})
    for mod in db.scalars(select(m.ModelRecord).where(m.ModelRecord.id.in_(used_models))):
        node(f"model:{mod.id}", "model", mod.name, "ok" if mod.status == "production" else "warn", status_text=mod.status)

    counts = defaultdict(int)
    for n in nodes.values():
        counts[n["type"]] += 1
    status = defaultdict(int)
    for n in nodes.values():
        status[n["status"]] += 1
    return {"nodes": list(nodes.values()), "edges": edges, "counts": dict(counts), "status": dict(status),
            "as_of": t.isoformat(),
            "source": "projects, confirmed assignments, employee skills, deployments, model versions, opportunities, support cases"}


def _adj(edges):
    adj = defaultdict(list)
    for e in edges:
        adj[e["source"]].append((e["target"], e))
        adj[e["target"]].append((e["source"], e))
    return adj


def impact(db: Session, node_id: str) -> dict:
    """What depends on this node? Deterministic propagation along typed edges."""
    g = build(db)
    nodes = {n["id"]: n for n in g["nodes"]}
    if node_id not in nodes:
        raise KeyError(node_id)
    adj = _adj(g["edges"])
    n = nodes[node_id]
    typ = n["type"]
    affected, seen = [], {node_id}

    def add(nid, reason, depth):
        if nid in seen or nid not in nodes:
            return False
        seen.add(nid)
        affected.append({**{k: nodes[nid][k] for k in ("id", "type", "label", "status")}, "reason": reason, "depth": depth})
        return True

    # propagation rules: which neighbour types are "downstream" of each type
    DOWN = {"employee": ["project", "skill"], "skill": ["employee"], "project": ["customer", "employee", "deployment"],
            "customer": ["project", "deployment", "opportunity"], "deployment": ["customer", "model"],
            "model": ["deployment"], "opportunity": ["customer"]}
    SECOND = {"employee": {"project": ["customer", "deployment"]}, "skill": {"employee": ["project"]},
              "model": {"deployment": ["customer"]}, "customer": {"project": ["employee"]}}
    for nb, e in adj[node_id]:
        if nb in nodes and nodes[nb]["type"] in DOWN.get(typ, []):
            if add(nb, f"{e['kind']} ({e['label']})", 1):
                for nb2, e2 in adj[nb]:
                    if nb2 in nodes and nodes[nb2]["type"] in SECOND.get(typ, {}).get(nodes[nb]["type"], []):
                        add(nb2, f"via {nodes[nb]['label']}: {e2['kind']}", 2)

    metrics, notes, simulate = {}, [], None
    proj_ids = [int(a["id"].split(":")[1]) for a in affected if a["type"] == "project"]
    rev = 0.0
    for pid in proj_ids:
        p = db.get(m.Project, pid)
        rev += p.contract_value_usd / max((p.end - p.start).days / 30.4, 1)
    if typ == "employee":
        eid = int(node_id.split(":")[1])
        hrs = sum(e["weight"] for _, e in adj[node_id] if e["kind"] == "assignment")
        metrics = {"hours_per_week_committed": hrs, "projects": len(proj_ids), "monthly_revenue_exposed_usd": round(rev, 2)}
        e = db.get(m.Employee, eid)
        util = _util_map(db)
        for s, lvl in (e.skills or {}).items():
            subs = sorted([x for x in db.scalars(select(m.Employee).where(m.Employee.id != eid, m.Employee.status == "active"))
                           if (x.skills or {}).get(s, 0) >= cap.MIN_SKILL_LEVEL], key=lambda x: util.get(x.id) or 0)
            notes.append(f"'{s}' cover: " + (", ".join(f"{x.name} ({round((util.get(x.id) or 0) * 100)}% busy)" for x in subs[:3]) or "none in-house — contractor needed"))
        simulate = {"scenario": "employee_unavailable", "params": {"employee_id": eid, "weeks": 4}}
    elif typ == "customer":
        cid = int(node_id.split(":")[1])
        c = db.get(m.Customer, cid)
        mr = fin.customer_monthly_revenue(db, c)
        conc = fin.customer_concentration(db)
        share = next((s["share_pct"] for s in conc.get("shares", []) if s["customer"] == c.name), None)
        metrics = {"monthly_revenue_usd": mr, "revenue_share_pct": share, "projects": len(proj_ids),
                   "deployments": sum(1 for a in affected if a["type"] == "deployment")}
        simulate = {"scenario": "lose_customer", "params": {"customer_id": cid}}
    elif typ == "project":
        pid = int(node_id.split(":")[1])
        p = db.get(m.Project, pid)
        remaining = sum(i.amount_usd for i in db.scalars(select(m.Invoice).where(m.Invoice.project_id == pid, m.Invoice.status != "paid")))
        metrics = {"people": sum(1 for a in affected if a["type"] == "employee"), "unbilled_or_unpaid_usd": round(remaining, 2),
                   "monthly_revenue_usd": round(p.contract_value_usd / max((p.end - p.start).days / 30.4, 1), 2)}
        notes += nodes[node_id]["metrics"].get("reasons") or []
        simulate = {"scenario": "delay_project", "params": {"project_id": pid, "weeks": 4}}
    elif typ == "skill":
        metrics = {**n["metrics"], "projects_relying": len(proj_ids), "monthly_revenue_exposed_usd": round(rev, 2)}
        if n["status"] != "ok":
            notes.append(f"'{n['label']}' is a bottleneck: {round(n['metrics']['busy_share'] * 100)}% of holders are >90% utilised.")
    elif typ in ("model", "deployment"):
        custs = [a for a in affected if a["type"] == "customer"]
        metrics = {"customers": len(custs), "deployments": sum(1 for a in affected if a["type"] == "deployment") + (1 if typ == "deployment" else 0)}
        if typ == "deployment" and n["status"] == "bad":
            notes.append(f"SLA at risk: uptime {n['metrics']['uptime_30d']}% vs target {n['metrics']['sla']}%.")
    elif typ == "opportunity":
        metrics = {"value_usd": n["metrics"]["value_usd"], "stage": n["metrics"]["stage"],
                   "recommendation": n["metrics"]["recommendation"] or "not yet checked"}
        notes.append("Run the Commitment check to see which people, skills and projects this deal would load.")

    worst = sum(1 for a in affected if a["status"] == "bad")
    summary = (f"{n['label']} connects to {len(affected)} record(s) "
               f"({', '.join(f'{v} {k}' for k, v in _count(affected).items())}); {worst} already in a critical state.")
    return {"node": n, "affected": affected, "metrics": metrics, "notes": notes, "summary": summary,
            "simulate": simulate, "read_only": True,
            "method": "Deterministic traversal of the Business Execution Graph (typed edges, up to 2 hops)."}


def _count(items):
    c = defaultdict(int)
    for a in items:
        c[a["type"]] += 1
    return dict(c)
