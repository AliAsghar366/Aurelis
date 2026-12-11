"""Commitment Intelligence Engine: deterministic, evidence-backed accept/condition/reschedule/decline."""
from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import models as m
from ..core import get_setting, today
from . import capacity as cap, compute as compute_svc

START_LEAD_DAYS = 7          # assumed mobilisation time
OVERHEAD_PCT = 5.0           # other delivery costs as % of contract value
RULES = {
    "R1": "Decline if skill coverage < 60% of required hours.",
    "R2": "Reschedule if coverage is 60-89% and a later date (<=12 weeks) reaches full coverage.",
    "R3": "Decline if projected margin is below the configured floor.",
    "R4": "Accept with conditions if coverage is 90-99%, margin < 25%, compute > 30% of value, or >=2 active projects end within 14 days of the target.",
    "R5": "Accept if none of the above apply.",
}


def _coverage(db, effort, start, end, extra_leave=()):
    coverage, alloc = cap.skill_supply(db, effort, start, end, extra_leave)
    ratios = [c["ratio"] for c in coverage.values()] or [1.0]
    return coverage, alloc, min(ratios)


def evaluate(db: Session, opp: m.Opportunity, assumptions: dict | None = None, extra_leave=()) -> dict:
    a = {"effort_multiplier": 1.0, "target_date": opp.target_date, "gpu_rate_multiplier": 1.0,
         "api_rate_multiplier": 1.0, "start_lead_days": START_LEAD_DAYS}
    if assumptions:
        a.update({k: v for k, v in assumptions.items() if v is not None})
    target = a["target_date"] if isinstance(a["target_date"], date) else date.fromisoformat(str(a["target_date"]))
    start = today() + timedelta(days=int(a["start_lead_days"]))
    effort = {s: h * float(a["effort_multiplier"]) for s, h in (opp.effort or {}).items()}
    util = get_setting(db, "utilization_target")["value"]
    floor = get_setting(db, "min_margin_pct")["value"]
    checks, reasons, conditions, rule_ids = [], [], [], []

    if target <= start:
        return {"recommendation": "decline", "rule_ids": ["R1"], "reasons": ["Target date is before work could start."],
                "conditions": [], "checks": [], "assumptions": _assump(a, util, floor, target, start),
                "financials": None, "coverage": {}, "allocation": [], "opportunity_id": opp.id}

    coverage, alloc, min_ratio = _coverage(db, effort, start, target, extra_leave)
    weeks = round((target - start).days / 7, 1)
    needed = round(sum(effort.values()), 1)
    got = round(sum(c["available"] for c in coverage.values()), 1)
    checks.append({"name": "Skill coverage", "status": "pass" if min_ratio >= 1 else ("warn" if min_ratio >= .9 else "fail"),
                   "detail": f"{got}h of {needed}h required hours available over {weeks} weeks; tightest skill at {round(min_ratio * 100)}%"})

    # financials -------------------------------------------------------------
    labor = round(sum(x["hours"] * x["hourly_cost_usd"] for x in alloc) + sum(
        max(effort[s] - coverage[s]["available"], 0) * _avg_cost(db) for s in effort), 2)
    gpu_h, api_m = opp.est_gpu_hours, opp.est_api_mtokens
    comp = compute_svc.estimate_cost(db, gpu_h, api_m)
    comp_total = round(comp["gpu_usd"] * float(a["gpu_rate_multiplier"]) + comp["api_usd"] * float(a["api_rate_multiplier"]), 2)
    overhead = round(opp.value_usd * OVERHEAD_PCT / 100, 2)
    cost = round(labor + comp_total + overhead, 2)
    margin_usd = round(opp.value_usd - cost, 2)
    margin_pct = round(margin_usd / opp.value_usd * 100, 1) if opp.value_usd else None
    comp_pct = round(comp_total / opp.value_usd * 100, 1) if opp.value_usd else 0
    checks.append({"name": "Gross margin", "status": "fail" if margin_pct < floor else ("warn" if margin_pct < 25 else "pass"),
                   "detail": f"projected margin {margin_pct}% (floor {floor}%) = value ${opp.value_usd:,.0f} - labor ${labor:,.0f} - compute ${comp_total:,.0f} - overhead ${overhead:,.0f}"})
    checks.append({"name": "Compute intensity", "status": "warn" if comp_pct > 30 else "pass",
                   "detail": f"estimated compute ${comp_total:,.0f} = {comp_pct}% of contract value"})

    # deadline pressure -----------------------------------------------------
    near = [p for p in db.scalars(select(m.Project).where(m.Project.status == "active"))
            if abs((p.end - target).days) <= 14]
    checks.append({"name": "Deadline pressure", "status": "warn" if len(near) >= 2 else "pass",
                   "detail": f"{len(near)} active project(s) end within 14 days of {target}: " + (", ".join(p.name for p in near) or "none")})

    # decision rules --------------------------------------------------------
    rec = "accept"
    suggested_date = None
    if min_ratio < 0.6:
        rec, rule_ids = "decline", ["R1"]
        reasons.append(f"Only {round(min_ratio * 100)}% of required hours for the scarcest skill are available.")
    elif margin_pct < floor:
        rec, rule_ids = "decline", ["R3"]
        reasons.append(f"Projected margin {margin_pct}% is below the {floor}% floor.")
    elif min_ratio < 0.9:
        suggested_date = _earliest_feasible(db, effort, start, target, extra_leave)
        if suggested_date:
            rec, rule_ids = "reschedule", ["R2"]
            reasons.append(f"Coverage {round(min_ratio * 100)}% by {target}; full coverage reached by {suggested_date}.")
        else:
            rec, rule_ids = "decline", ["R1"]
            reasons.append("Coverage is insufficient even with a 12-week extension.")
    elif min_ratio < 1 or margin_pct < 25 or comp_pct > 30 or len(near) >= 2:
        rec, rule_ids = "accept_with_conditions", ["R4"]
        if min_ratio < 1:
            tight = min(coverage, key=lambda s: coverage[s]["ratio"])
            conditions.append(f"Reserve '{tight}' capacity now ({coverage[tight]['available']}h of {coverage[tight]['needed']}h available); no further '{tight}' commitments until delivery.")
        if margin_pct < 25:
            conditions.append(f"Margin is {margin_pct}%: add a change-request clause and cap scope at the stated requirements.")
        if comp_pct > 30:
            conditions.append("Set a compute budget guard at 80% and require approval for spend above the estimate.")
        if len(near) >= 2:
            conditions.append("Stagger milestones or add a contractor: several projects end near this deadline.")
        reasons.append("Feasible, but with tight margins/capacity; conditions recommended.")
    else:
        rec, rule_ids = "accept", ["R5"]
        reasons.append("Capacity, margin and deadline checks all pass with headroom.")

    return {"opportunity_id": opp.id, "recommendation": rec, "rule_ids": rule_ids,
            "rule_text": {r: RULES[r] for r in rule_ids}, "reasons": reasons, "conditions": conditions,
            "suggested_date": suggested_date.isoformat() if suggested_date else None,
            "checks": checks, "coverage": coverage, "allocation": alloc,
            "financials": {"contract_value_usd": opp.value_usd, "labor_usd": labor, "compute_usd": comp_total,
                           "compute_breakdown": comp, "overhead_usd": overhead, "total_cost_usd": cost,
                           "margin_usd": margin_usd, "margin_pct": margin_pct},
            "assumptions": _assump(a, util, floor, target, start),
            "evaluated_on": today().isoformat(),
            "source": "employees (skills, hours, cost), approved leave, confirmed assignments, compute rates, project end dates"}


def _avg_cost(db):
    es = list(db.scalars(select(m.Employee)))
    return sum(e.hourly_cost_usd for e in es) / max(len(es), 1)


def _earliest_feasible(db, effort, start, target, extra_leave):
    for extra in range(1, 13):
        t2 = target + timedelta(weeks=extra)
        _, _, ratio = _coverage(db, effort, start, t2, extra_leave)
        if ratio >= 1.0:
            return t2
    return None


def _assump(a, util, floor, target, start):
    return {"assumed_start": start.isoformat(), "target_date": target.isoformat(),
            "utilization_target": util, "min_margin_pct": floor,
            "effort_multiplier": a["effort_multiplier"], "gpu_rate_multiplier": a["gpu_rate_multiplier"],
            "api_rate_multiplier": a["api_rate_multiplier"], "overhead_pct_of_value": OVERHEAD_PCT,
            "min_skill_level": cap.MIN_SKILL_LEVEL,
            "note": "Estimates, not guarantees. Effort hours and GPU/API usage are the sales team's estimates."}
