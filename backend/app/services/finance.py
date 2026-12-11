"""Project economics, company run-rate, runway and the transparent Startup Health Index."""
from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import models as m
from ..core import get_setting, today
from . import compute as compute_svc


def labor_cost(db: Session, project_id: int) -> float:
    emp = {e.id: e for e in db.scalars(select(m.Employee))}
    return round(sum(t.hours * emp[t.employee_id].hourly_cost_usd
                     for t in db.scalars(select(m.TimeEntry).where(m.TimeEntry.project_id == project_id))), 2)


def remaining_labor(db: Session, project_id: int) -> float:
    emp = {e.id: e for e in db.scalars(select(m.Employee))}
    avg = sum(e.hourly_cost_usd for e in emp.values()) / max(len(emp), 1)
    total = 0.0
    for t in db.scalars(select(m.Task).where(m.Task.project_id == project_id, m.Task.status != "done")):
        rate = emp[t.assignee_id].hourly_cost_usd if t.assignee_id in emp else avg
        total += t.est_hours * rate
    return round(total, 2)


def project_financials(db: Session, p: m.Project) -> dict:
    labor = labor_cost(db, p.id)
    comp = compute_svc.usage_cost(db, p.id)
    exp = round(sum(e.amount_usd for e in db.scalars(select(m.Expense).where(m.Expense.project_id == p.id))), 2)
    cost_to_date = round(labor + comp + exp, 2)
    inv = list(db.scalars(select(m.Invoice).where(m.Invoice.project_id == p.id)))
    invoiced = round(sum(i.amount_usd for i in inv if i.status != "scheduled"), 2)
    paid = round(sum(i.amount_usd for i in inv if i.status == "paid"), 2)
    rem = remaining_labor(db, p.id)
    projected_cost = round(cost_to_date + rem, 2)
    margin = round((p.contract_value_usd - projected_cost) / p.contract_value_usd * 100, 1) if p.contract_value_usd else None
    return {"project_id": p.id, "contract_value_usd": p.contract_value_usd, "labor_usd": labor, "compute_usd": comp,
            "expenses_usd": exp, "cost_to_date_usd": cost_to_date, "remaining_labor_usd": rem,
            "projected_cost_usd": projected_cost, "projected_margin_pct": margin,
            "invoiced_usd": invoiced, "paid_usd": paid,
            "over_budget": bool(p.budget_usd and projected_cost > p.budget_usd),
            "source": "time_entries x hourly cost + compute_usage x rates + expenses + open tasks est_hours"}


def project_health(db: Session, p: m.Project) -> dict:
    t = today()
    tasks = list(db.scalars(select(m.Task).where(m.Task.project_id == p.id)))
    overdue = [x for x in tasks if x.status != "done" and x.due and x.due < t]
    unassigned = [x for x in tasks if x.status != "done" and not x.assignee_id]
    fin = project_financials(db, p)
    reasons = []
    if overdue:
        reasons.append(f"{len(overdue)} overdue task(s)")
    if unassigned:
        reasons.append(f"{len(unassigned)} unassigned task(s)")
    if fin["over_budget"]:
        reasons.append("projected cost exceeds budget")
    cb = compute_svc.project_compute(db, p)
    if cb["status"] == "over_budget":
        reasons.append("compute budget exceeded")
    elif cb["status"] == "warning":
        reasons.append("compute budget >80% used")
    if fin["projected_margin_pct"] is not None and fin["projected_margin_pct"] < get_setting(db, "min_margin_pct")["value"]:
        reasons.append(f"projected margin {fin['projected_margin_pct']}% below floor")
    level = "red" if (len(overdue) >= 2 or fin["over_budget"] or cb["status"] == "over_budget") else ("amber" if reasons else "green")
    done = sum(1 for x in tasks if x.status == "done")
    return {"level": level, "reasons": reasons, "tasks_total": len(tasks), "tasks_done": done,
            "progress_pct": round(done / len(tasks) * 100) if tasks else 0, "overdue": len(overdue)}


def customer_monthly_revenue(db: Session, c: m.Customer) -> float:
    rev = c.mrr_usd or 0.0
    for p in db.scalars(select(m.Project).where(m.Project.customer_id == c.id, m.Project.status == "active")):
        months = max((p.end - p.start).days / 30.4, 1)
        rev += p.contract_value_usd / months
    return round(rev, 2)


def run_rate(db: Session) -> dict:
    """Monthly revenue / cost run-rate and runway from stored records."""
    customers = list(db.scalars(select(m.Customer).where(m.Customer.status == "active")))
    revenue = sum(customer_monthly_revenue(db, c) for c in customers)
    labor = sum(e.hourly_cost_usd * e.weekly_hours * 52 / 12 for e in db.scalars(select(m.Employee).where(m.Employee.status == "active")))
    since = today() - timedelta(days=90)
    comp = compute_svc.usage_cost(db, since=since) / 3
    other = sum(e.amount_usd for e in db.scalars(select(m.Expense).where(m.Expense.day >= since))) / 3
    vendors = sum(v.monthly_cost_usd for v in db.scalars(select(m.Vendor)))
    costs = labor + comp + other + vendors
    net = revenue - costs
    cash = get_setting(db, "cash_balance_usd")["value"]
    return {"monthly_revenue_usd": round(revenue, 2), "monthly_labor_usd": round(labor, 2),
            "monthly_compute_usd": round(comp, 2), "monthly_other_usd": round(other + vendors, 2),
            "monthly_costs_usd": round(costs, 2), "monthly_net_usd": round(net, 2),
            "cash_usd": cash, "runway_months": round(cash / -net, 1) if net < 0 else None,
            "runway_note": "cash-flow positive: no runway limit" if net >= 0 else "cash / monthly net burn",
            "basis": "active customers (MRR + project contract / duration); payroll from employee records; "
                     "compute & expenses = trailing-90-day monthly average"}


def customer_concentration(db: Session) -> dict:
    custs = list(db.scalars(select(m.Customer).where(m.Customer.status == "active")))
    rev = {c.name: customer_monthly_revenue(db, c) for c in custs}
    total = sum(rev.values())
    if not total:
        return {"top_customer": None, "top_share_pct": None}
    top = max(rev, key=rev.get)
    return {"top_customer": top, "top_share_pct": round(rev[top] / total * 100, 1),
            "shares": sorted([{"customer": k, "monthly_revenue_usd": round(v, 2), "share_pct": round(v / total * 100, 1)}
                              for k, v in rev.items()], key=lambda x: -x["share_pct"])[:8]}


def monthly_revenue_series(db: Session, months: int = 6) -> list[dict]:
    t = today()
    out = []
    for i in range(months - 1, -1, -1):
        y, mo = t.year, t.month - i
        while mo <= 0:
            mo += 12
            y -= 1
        out.append({"month": f"{y}-{mo:02d}", "invoiced": 0.0, "paid": 0.0})
    idx = {o["month"]: o for o in out}
    for inv in db.scalars(select(m.Invoice)):
        k = f"{inv.issue_date.year}-{inv.issue_date.month:02d}"
        if k in idx and inv.status != "scheduled":
            idx[k]["invoiced"] += inv.amount_usd
        if inv.paid_date:
            k2 = f"{inv.paid_date.year}-{inv.paid_date.month:02d}"
            if k2 in idx:
                idx[k2]["paid"] += inv.amount_usd
    return out


def health_index(db: Session, dash: dict) -> dict:
    """Transparent weighted index. Component scores 0-100 with visible inputs (not an opaque AI score)."""
    comps = []

    def add(name, weight, score, basis):
        comps.append({"name": name, "weight": weight, "score": None if score is None else round(score),
                      "basis": basis})

    projects = dash["projects"]
    green = sum(1 for p in projects if p["health"] == "green")
    amber = sum(1 for p in projects if p["health"] == "amber")
    add("Delivery", 30, (green + 0.5 * amber) / len(projects) * 100 if projects else None,
        f"{green} green / {amber} amber / {len(projects) - green - amber} red of {len(projects)} active projects")
    rr = dash["run_rate"]
    margin = (rr["monthly_net_usd"] / rr["monthly_revenue_usd"] * 100) if rr["monthly_revenue_usd"] else None
    fin = None if margin is None else max(0, min(100, 50 + margin * 2.5))
    add("Financial", 25, fin, f"net margin {round(margin, 1)}% of monthly revenue" if margin is not None else "n/a")
    sla = dash["customer_risk"]
    cust = max(0, 100 - 25 * sla["sla_breaches"] - 10 * sla["critical_cases"])
    add("Customer", 20, cust, f"{sla['sla_breaches']} SLA breach(es), {sla['critical_cases']} critical open case(s)")
    u = dash["capacity"]["utilization"]
    wf = None if u is None else max(0, 100 - abs(u - 0.75) * 250)
    add("Workforce", 15, wf, f"utilisation {round(u * 100)}% (healthy band 60-90%)" if u is not None else "n/a")
    tech = dash["technical"]
    add("Technical", 10, max(0, 100 - 30 * tech["degraded_deployments"]), f"{tech['degraded_deployments']} degraded deployment(s)")
    scored = [c for c in comps if c["score"] is not None]
    w = sum(c["weight"] for c in scored)
    total = round(sum(c["score"] * c["weight"] for c in scored) / w) if w else None
    return {"score": total, "components": comps, "note": "Weighted average of the listed components; weights are fixed and visible."}
