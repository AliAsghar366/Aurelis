"""Business Resilience & Startup Survival Simulator. READ-ONLY: never writes to live data."""
from datetime import timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import models as m
from ..core import today
from . import finance as fin, compute as compute_svc, capacity as cap


def _metrics(rr: dict, extra_cash: float = 0.0) -> dict:
    net = rr["monthly_net_usd"]
    cash = rr["cash_usd"] + extra_cash
    return {"monthly_revenue_usd": round(rr["monthly_revenue_usd"], 2), "monthly_costs_usd": round(rr["monthly_costs_usd"], 2),
            "monthly_net_usd": round(net, 2), "cash_usd": round(cash, 2),
            "margin_pct": round(net / rr["monthly_revenue_usd"] * 100, 1) if rr["monthly_revenue_usd"] else None,
            "runway_months": round(cash / -net, 1) if net < 0 and cash > 0 else (0 if net < 0 else None)}


def simulate(db: Session, scenario: str, params: dict) -> dict:
    rr = fin.run_rate(db)
    before = _metrics(rr)
    after_rr = dict(rr)
    assumptions, affected, alternatives = [], [], []
    extra_cash = 0.0
    delivery_risk = None
    start, horizon = today(), today() + timedelta(weeks=8)
    util_before = cap.utilization(db, start, horizon)
    util_after = util_before

    if scenario == "lose_customer":
        c = db.get(m.Customer, int(params["customer_id"]))
        if not c:
            raise ValueError("customer not found")
        lost = fin.customer_monthly_revenue(db, c)
        after_rr["monthly_revenue_usd"] -= lost
        assumptions += [f"{c.name}'s MRR and active project billing (${lost:,.0f}/month) stop immediately.",
                        "Costs (payroll, compute) are unchanged in the short term."]
        affected = [{"type": "project", "id": p.id, "name": p.name} for p in db.scalars(select(m.Project).where(
            m.Project.customer_id == c.id, m.Project.status == "active"))]
        alternatives = ["Redeploy freed engineers to pipeline opportunities.", "Pause non-critical hiring and vendor renewals."]
    elif scenario == "gpu_price":
        pct = float(params.get("pct", 30)) / 100
        gpu = compute_svc.usage_cost(db, since=today() - timedelta(days=90), kind="gpu") / 3
        after_rr["monthly_compute_usd"] += gpu * pct
        after_rr["monthly_costs_usd"] += gpu * pct
        assumptions += [f"GPU rates +{pct * 100:.0f}%; usage volume unchanged (trailing 90-day average ${gpu:,.0f}/month GPU)."]
        alternatives = ["Shift batch jobs to reserved/spot capacity.", "Renegotiate fixed-price contracts with compute pass-through."]
    elif scenario == "api_usage":
        mult = float(params.get("multiplier", 2))
        api = compute_svc.usage_cost(db, since=today() - timedelta(days=90), kind="api") / 3
        after_rr["monthly_compute_usd"] += api * (mult - 1)
        after_rr["monthly_costs_usd"] += api * (mult - 1)
        assumptions += [f"API/token usage x{mult}; rates unchanged (trailing 90-day average ${api:,.0f}/month API)."]
        alternatives = ["Add caching and prompt compression.", "Route low-risk requests to a smaller model."]
    elif scenario == "delay_project":
        p = db.get(m.Project, int(params["project_id"]))
        if not p:
            raise ValueError("project not found")
        weeks = float(params.get("weeks", 4))
        months = max((p.end - p.start).days / 30.4, 1)
        monthly = p.contract_value_usd / months
        extra_cash = -monthly * weeks / 4.33
        assumptions += [f"{p.name} slips {weeks:.0f} weeks; billing of ${monthly:,.0f}/month is deferred by the same period.",
                        "Payroll continues during the delay."]
        affected = [{"type": "project", "id": p.id, "name": p.name},
                    {"type": "customer", "id": p.customer_id, "name": p.customer.name}]
        alternatives = ["Negotiate milestone-based partial billing.", "Add temporary capacity to recover the schedule."]
    elif scenario == "employee_unavailable":
        e = db.get(m.Employee, int(params["employee_id"]))
        if not e:
            raise ValueError("employee not found")
        weeks = float(params.get("weeks", 4))
        end = start + timedelta(weeks=weeks)
        util_before = cap.utilization(db, start, end)
        util_after = cap.utilization(db, start, end, extra_leave=[(e.id, start, end)])
        assumptions += [f"{e.name} is unavailable for {weeks:.0f} weeks from today; payroll continues; no replacement hired."]
        lost_by_skill, rev_exposed = {}, 0.0
        for a in db.scalars(select(m.Assignment).where(m.Assignment.employee_id == e.id, m.Assignment.status == "confirmed")):
            if a.end >= start and a.start <= end:
                p = db.get(m.Project, a.project_id)
                affected.append({"type": "assignment", "project": p.name, "skill": a.skill, "hours_per_week": a.hours_per_week})
                lost_by_skill[a.skill] = lost_by_skill.get(a.skill, 0) + a.hours_per_week * weeks
                rev_exposed += p.contract_value_usd / max((p.end - p.start).days / 30.4, 1) * weeks / 4.33
        cover, _ = cap.skill_supply(db, lost_by_skill, start, end, exclude_emp={e.id}) if lost_by_skill else ({}, [])
        lost = sum(lost_by_skill.values())
        coverable = sum(c["available"] for c in cover.values())
        uncovered = max(lost - coverable, 0)
        delivery_risk = {"hours_lost": round(lost, 1), "hours_coverable_in_house": round(coverable, 1), "uncovered_hours": round(uncovered, 1),
                         "revenue_at_risk_usd": round(rev_exposed * (uncovered / lost) if lost else 0, 2),
                         "basis": "lost = assignment h/wk x weeks; cover = colleagues' free hours with the same skill (utilisation target applied)"}
        for skill, lvl in (e.skills or {}).items():
            if lvl >= 3:
                subs = [x for x in db.scalars(select(m.Employee).where(m.Employee.status == "active", m.Employee.id != e.id))
                        if (x.skills or {}).get(skill, 0) >= cap.MIN_SKILL_LEVEL]
                if subs:
                    alternatives.append(f"'{skill}' cover: " + ", ".join(sorted(s.name for s in subs)[:3]))
                else:
                    alternatives.append(f"No internal cover for '{skill}': consider a contractor.")
    else:
        raise ValueError("unknown scenario")

    after_rr["monthly_net_usd"] = after_rr["monthly_revenue_usd"] - after_rr["monthly_costs_usd"]
    after = _metrics(after_rr, extra_cash)
    return {"scenario": scenario, "params": params, "assumptions": assumptions,
            "before": before, "after": after,
            "delta": {k: (round(after[k] - before[k], 2) if isinstance(after[k], (int, float)) and isinstance(before[k], (int, float)) else None)
                      for k in ("monthly_revenue_usd", "monthly_costs_usd", "monthly_net_usd", "cash_usd", "runway_months")},
            "capacity_before": {k: util_before[k] for k in ("capacity_h", "committed_h", "utilization")},
            "capacity_after": {k: util_after[k] for k in ("capacity_h", "committed_h", "utilization")},
            "affected": affected, "alternatives": alternatives, "delivery_risk": delivery_risk,
            "read_only": True, "note": "Simulation only. No live data was changed."}
