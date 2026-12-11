"""Compute Economics Engine: recorded usage x configured rate (never LLM-invented)."""
from collections import defaultdict
from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import models as m


def rates(db: Session) -> dict[str, m.ComputeRate]:
    return {r.resource: r for r in db.scalars(select(m.ComputeRate))}


def usage_cost(db: Session, project_id: int | None = None, since: date | None = None, kind: str | None = None) -> float:
    rt = rates(db)
    total = 0.0
    q = select(m.ComputeUsage)
    if project_id is not None:
        q = q.where(m.ComputeUsage.project_id == project_id)
    if since:
        q = q.where(m.ComputeUsage.day >= since)
    for u in db.scalars(q):
        r = rt.get(u.resource)
        if r and (kind is None or r.kind == kind):
            total += u.quantity * r.rate_usd
    return round(total, 2)


def project_compute(db: Session, project: m.Project) -> dict:
    rt = rates(db)
    by_resource: dict[str, dict] = defaultdict(lambda: {"quantity": 0.0, "cost_usd": 0.0})
    for u in db.scalars(select(m.ComputeUsage).where(m.ComputeUsage.project_id == project.id)):
        r = rt[u.resource]
        by_resource[u.resource]["quantity"] += u.quantity
        by_resource[u.resource]["cost_usd"] += u.quantity * r.rate_usd
        by_resource[u.resource]["unit"] = r.unit
        by_resource[u.resource]["rate_usd"] = r.rate_usd
    spent = round(sum(v["cost_usd"] for v in by_resource.values()), 2)
    budget = project.compute_budget_usd
    pct = round(spent / budget * 100, 1) if budget else None
    return {"project_id": project.id, "spent_usd": spent, "budget_usd": budget, "pct_of_budget": pct,
            "status": ("over_budget" if pct is not None and pct > 100 else
                       "warning" if pct is not None and pct >= 80 else "ok"),
            "by_resource": {k: {**v, "cost_usd": round(v["cost_usd"], 2)} for k, v in by_resource.items()}}


def estimate_cost(db: Session, gpu_hours: float, api_mtokens: float) -> dict:
    rt = rates(db)
    gpu = rt.get("gpu_a100_hour")
    api = rt.get("api_mtokens")
    g = gpu_hours * (gpu.rate_usd if gpu else 0)
    a = api_mtokens * (api.rate_usd if api else 0)
    return {"gpu_usd": round(g, 2), "api_usd": round(a, 2), "total_usd": round(g + a, 2),
            "basis": {"gpu_hours": gpu_hours, "gpu_rate_usd": gpu.rate_usd if gpu else None,
                      "api_mtokens": api_mtokens, "api_rate_usd": api.rate_usd if api else None}}


def monthly_series(db: Session, months: int = 6) -> list[dict]:
    rt = rates(db)
    today = date.today()
    out = []
    from ..core import today as _today
    t = _today()
    for i in range(months - 1, -1, -1):
        y, mo = t.year, t.month - i
        while mo <= 0:
            mo += 12
            y -= 1
        out.append({"month": f"{y}-{mo:02d}", "gpu": 0.0, "api": 0.0})
    idx = {o["month"]: o for o in out}
    for u in db.scalars(select(m.ComputeUsage)):
        key = f"{u.day.year}-{u.day.month:02d}"
        if key in idx:
            r = rt.get(u.resource)
            if r:
                idx[key][r.kind if r.kind in ("gpu", "api") else "gpu"] += u.quantity * r.rate_usd
    for o in out:
        o["gpu"], o["api"] = round(o["gpu"], 2), round(o["api"], 2)
        o["total"] = round(o["gpu"] + o["api"], 2)
    return out


def customer_compute(db: Session, since: date | None = None) -> list[dict]:
    """Compute cost per customer (usage -> project -> customer) and its share of that customer's monthly revenue."""
    from .finance import customer_monthly_revenue
    rt = rates(db)
    projects = {p.id: p for p in db.scalars(select(m.Project))}
    by_cust: dict[int, float] = defaultdict(float)
    q = select(m.ComputeUsage).where(m.ComputeUsage.project_id.is_not(None))
    if since:
        q = q.where(m.ComputeUsage.day >= since)
    for u in db.scalars(q):
        r = rt.get(u.resource)
        p = projects.get(u.project_id)
        if r and p:
            by_cust[p.customer_id] += u.quantity * r.rate_usd
    out = []
    for cid, cost in by_cust.items():
        c = db.get(m.Customer, cid)
        rev = customer_monthly_revenue(db, c)
        out.append({"customer": c.name, "compute_usd": round(cost, 2), "monthly_revenue_usd": rev,
                    "compute_pct_of_revenue": round(cost / rev * 100, 1) if rev else None})
    return sorted(out, key=lambda x: -x["compute_usd"])
