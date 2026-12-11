"""Deterministic workforce capacity maths (no LLM)."""
from collections import defaultdict
from datetime import date, timedelta
from sqlalchemy import select
from sqlalchemy.orm import Session
from .. import models as m
from ..core import get_setting

MIN_SKILL_LEVEL = 2


def workdays(start: date, end: date) -> int:
    n, d = 0, start
    while d <= end:
        if d.weekday() < 5:
            n += 1
        d += timedelta(days=1)
    return n


def _overlap(a1: date, a2: date, b1: date, b2: date) -> tuple[date, date] | None:
    s, e = max(a1, b1), min(a2, b2)
    return (s, e) if s <= e else None


def leave_days(db: Session, emp_id: int, start: date, end: date, extra_leave=()) -> int:
    n = 0
    rows = list(db.scalars(select(m.Leave).where(m.Leave.employee_id == emp_id, m.Leave.status == "approved")))
    ranges = [(l.start, l.end) for l in rows] + [(s, e) for (eid, s, e) in extra_leave if eid == emp_id]
    for s, e in ranges:
        o = _overlap(start, end, s, e)
        if o:
            n += workdays(*o)
    return n


def committed_hours(db: Session, emp_id: int, start: date, end: date, exclude_project: int | None = None) -> float:
    """Confirmed assignment hours (hours/week * overlapping workdays/5)."""
    total = 0.0
    for a in db.scalars(select(m.Assignment).where(m.Assignment.employee_id == emp_id,
                                                   m.Assignment.status == "confirmed")):
        if exclude_project and a.project_id == exclude_project:
            continue
        o = _overlap(start, end, a.start, a.end)
        if o:
            total += a.hours_per_week * workdays(*o) / 5
    return total


def available_hours(db: Session, emp: m.Employee, start: date, end: date, extra_leave=(),
                    exclude_project: int | None = None) -> float:
    """Raw capacity (net of leave, at the utilisation target) minus confirmed commitments."""
    util = get_setting(db, "utilization_target")["value"]
    wd = workdays(start, end)
    ld = leave_days(db, emp.id, start, end, extra_leave)
    capacity = emp.weekly_hours / 5 * max(wd - ld, 0) * util
    return max(capacity - committed_hours(db, emp.id, start, end, exclude_project), 0.0)


def skill_supply(db: Session, needs: dict, start: date, end: date, extra_leave=(), exclude_emp: set | None = None,
                 exclude_project: int | None = None):
    """Greedy allocation of scarce skills first. Returns (coverage per skill, allocation list)."""
    emps = [e for e in db.scalars(select(m.Employee).where(m.Employee.status == "active"))
            if not exclude_emp or e.id not in exclude_emp]
    pool = {e.id: available_hours(db, e, start, end, extra_leave, exclude_project) for e in emps}
    supply_total = {s: sum(pool[e.id] for e in emps if (e.skills or {}).get(s, 0) >= MIN_SKILL_LEVEL) for s in needs}
    order = sorted(needs, key=lambda s: supply_total[s] / max(needs[s], 1))  # scarcest first
    coverage, alloc = {}, []
    for skill in order:
        need = needs[skill]
        got = 0.0
        cands = sorted([e for e in emps if (e.skills or {}).get(skill, 0) >= MIN_SKILL_LEVEL],
                       key=lambda e: (-(e.skills or {}).get(skill, 0), e.hourly_cost_usd))
        for e in cands:
            if got >= need:
                break
            take = min(pool[e.id], need - got)
            if take > 0:
                pool[e.id] -= take
                got += take
                alloc.append({"employee_id": e.id, "employee": e.name, "skill": skill,
                              "hours": round(take, 1), "hourly_cost_usd": e.hourly_cost_usd})
        coverage[skill] = {"needed": round(need, 1), "available": round(got, 1),
                           "ratio": round(got / need, 3) if need else 1.0,
                           "pool_hours": round(supply_total[skill], 1)}
    return coverage, alloc


def utilization(db: Session, start: date, end: date, extra_leave=(), exclude_emp: set | None = None) -> dict:
    """Committed / raw capacity across the team for a window."""
    cap = com = 0.0
    per = []
    for e in db.scalars(select(m.Employee).where(m.Employee.status == "active")):
        if exclude_emp and e.id in exclude_emp:
            continue
        wd = workdays(start, end)
        ld = leave_days(db, e.id, start, end, extra_leave)
        raw = e.weekly_hours / 5 * max(wd - ld, 0)
        c = committed_hours(db, e.id, start, end)
        cap += raw
        com += c
        per.append({"employee_id": e.id, "name": e.name, "capacity_h": round(raw, 1),
                    "committed_h": round(c, 1), "utilization": round(c / raw, 3) if raw else None})
    return {"capacity_h": round(cap, 1), "committed_h": round(com, 1),
            "utilization": round(com / cap, 3) if cap else None, "employees": per}
