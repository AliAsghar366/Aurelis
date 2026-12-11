"""Synthetic dataset for the fictional company NUVIO AI. ALL RECORDS ARE FICTIONAL / SYNTHETIC."""
import random
from datetime import timedelta

from .db import Base, engine, SessionLocal
from . import models as m
from .core import today, audit, request_approval, set_setting, DEFAULT_SETTINGS
from .services import ai

DEPARTMENTS = ["AI Engineering", "Research", "Platform & MLOps", "Growth & Customer Success", "Operations", "Finance & People"]

# name, title, dept, skills, hourly cost USD
EMPLOYEES = [
    ("Hamza Khan", "AI Engineering Lead", 0, {"nlp": 5, "ml": 5, "mlops": 3}, 38),
    ("Bilal Raza", "Senior ML Engineer", 0, {"nlp": 4, "ml": 4}, 30),
    ("Fatima Zahra", "ML Engineer", 0, {"ml": 5, "data": 3}, 28),
    ("Omar Farooq", "ML Engineer", 0, {"nlp": 3, "backend": 3}, 24),
    ("Sana Iqbal", "Data Scientist", 0, {"ml": 4, "data": 4}, 26),
    ("Daniyal Aslam", "Backend Engineer", 0, {"backend": 4, "ml": 3}, 26),
    ("Noor Fatima", "NLP Engineer", 0, {"nlp": 4, "data": 3}, 27),
    ("Hassan Mirza", "ML Engineer", 0, {"ml": 3, "backend": 3}, 22),
    ("Iqra Javed", "Data Engineer", 0, {"nlp": 2, "data": 4}, 22),
    ("Taimur Ali", "ML Engineer", 0, {"ml": 3, "mlops": 3}, 23),
    ("Ayesha Malik", "Research Scientist", 1, {"nlp": 4, "ml": 5}, 36),
    ("Kamran Yousuf", "Research Scientist", 1, {"ml": 5}, 34),
    ("Rabia Saleem", "Research Scientist", 1, {"nlp": 5}, 34),
    ("Faizan Butt", "Research Engineer", 1, {"ml": 4, "data": 3}, 27),
    ("Adeel Anwar", "MLOps Lead", 2, {"mlops": 5, "backend": 4}, 34),
    ("Mehwish Tariq", "Backend Engineer", 2, {"backend": 5}, 28),
    ("Shahid Rauf", "MLOps Engineer", 2, {"mlops": 4, "backend": 3}, 26),
    ("Zoya Khalid", "Full-stack Engineer", 2, {"frontend": 5, "backend": 3}, 27),
    ("Rehan Siddiqui", "Frontend Engineer", 2, {"frontend": 4}, 22),
    ("Areeba Nasir", "Backend Engineer", 2, {"backend": 4, "data": 3}, 24),
    ("Usman Tariq", "Growth Manager", 3, {"pm": 3}, 26),
    ("Maryam Noor", "Customer Success Lead", 3, {"pm": 3}, 24),
    ("Saad Hameed", "Solutions Engineer", 3, {"pm": 3, "backend": 2}, 24),
    ("Hina Ashraf", "Marketing Specialist", 3, {}, 18),
    ("Talha Mehmood", "Support Engineer", 3, {"backend": 2}, 18),
    ("Sara Ahmed", "Operations Manager", 4, {"pm": 5}, 30),
    ("Junaid Qureshi", "Project Manager", 4, {"pm": 4}, 24),
    ("Laiba Shah", "Operations Analyst", 4, {"pm": 2}, 17),
    ("Waqar Ahmed", "Procurement Officer", 4, {}, 16),
    ("Hira Sheikh", "Finance Manager", 5, {}, 28),
    ("Zain Abbas", "HR Manager", 5, {}, 26),
    ("Ali Asghar", "Founder & CEO", 5, {"pm": 3}, 45),
]

PERSONAS = [("Ali Asghar", "founder", "Founder / Super Admin"), ("Sara Ahmed", "ops", "Operations Manager"),
            ("Hamza Khan", "ai_lead", "AI Engineering Lead"), ("Ayesha Malik", "researcher", "Research Scientist"),
            ("Zain Abbas", "hr", "HR Manager"), ("Hira Sheikh", "finance", "Finance Manager"),
            ("Usman Tariq", "growth", "Growth Manager"), ("Maryam Noor", "cs", "Customer Success")]

# 18 business customers (fictional): name, industry, mrr, status
CUSTOMERS = [
    ("Meridian Logistics", "Logistics", 0, "lead"), ("Karakoram Retail Group", "Retail", 4200, "active"),
    ("Indus Health Systems", "Healthcare", 3500, "active"), ("Lahore Legal Partners", "Legal", 0, "active"),
    ("Margalla Fintech", "Fintech", 5800, "active"), ("Sapphire Telecom", "Telecom", 0, "active"),
    ("Orion Insurance", "Insurance", 2600, "active"), ("Hunza Agritech", "Agriculture", 0, "active"),
    ("Pearl Education", "Education", 1800, "active"), ("Crescent Banking Corp", "Banking", 0, "active"),
    ("Silk Route Exports", "Trade", 0, "active"), ("Savanna Media", "Media", 2200, "active"),
    ("Delta Energy Co", "Energy", 0, "active"), ("Horizon Real Estate", "Real Estate", 0, "active"),
    ("Falcon Airlines Services", "Aviation", 0, "active"), ("Tulip Pharma", "Pharma", 0, "active"),
    ("Cedar Supply Chain", "Logistics", 0, "active"), ("Nimbus Insurtech", "Insurance", 0, "lead"),
]

# name, customer idx, start offset days, end offset days, value, effort, progress, team[(emp, skill, h/wk)]
PROJECTS = [
    ("Retail Demand Forecasting Engine", 1, -95, 35, 42000, {"ml": 220, "data": 120, "backend": 160, "pm": 60}, .55,
     [("Fatima Zahra", "ml", 14), ("Sana Iqbal", "data", 10), ("Daniyal Aslam", "backend", 14), ("Junaid Qureshi", "pm", 8)]),
    ("Clinical Notes Summariser", 2, -80, 95, 38000, {"nlp": 200, "ml": 80, "backend": 120, "mlops": 50}, .45,
     [("Bilal Raza", "nlp", 16), ("Noor Fatima", "nlp", 8), ("Ayesha Malik", "nlp", 3), ("Shahid Rauf", "mlops", 6), ("Mehwish Tariq", "backend", 12)]),
    ("Contract Clause Extraction", 3, -70, 80, 30000, {"nlp": 180, "backend": 80, "frontend": 60, "pm": 30}, .70,
     [("Rabia Saleem", "nlp", 10), ("Omar Farooq", "nlp", 8), ("Iqra Javed", "nlp", 4), ("Zoya Khalid", "frontend", 10), ("Sara Ahmed", "pm", 4)]),
    ("Fraud Signal Scoring API", 4, -110, 15, 52000, {"ml": 260, "backend": 180, "mlops": 90, "pm": 50}, .80,
     [("Kamran Yousuf", "ml", 10), ("Hassan Mirza", "ml", 16), ("Adeel Anwar", "mlops", 12), ("Areeba Nasir", "backend", 14)]),
    ("Call-centre Speech Analytics", 5, -60, 70, 46000, {"nlp": 220, "ml": 150, "backend": 120, "mlops": 60}, .30,
     [("Hamza Khan", "nlp", 10), ("Iqra Javed", "nlp", 8), ("Taimur Ali", "ml", 16), ("Shahid Rauf", "mlops", 8)]),
    ("Claims Triage Assistant", 6, -50, 85, 36000, {"nlp": 140, "ml": 100, "backend": 90, "frontend": 50}, .35,
     [("Ayesha Malik", "nlp", 8), ("Sana Iqbal", "ml", 10), ("Rehan Siddiqui", "frontend", 12), ("Daniyal Aslam", "backend", 8)]),
    ("Crop Disease Vision Model", 7, -85, 30, 28000, {"ml": 200, "data": 100, "mlops": 40}, .60,
     [("Faizan Butt", "ml", 14), ("Fatima Zahra", "ml", 8), ("Iqra Javed", "data", 6)]),
    ("Adaptive Tutor Prototype", 8, -40, 90, 24000, {"nlp": 100, "backend": 110, "frontend": 90, "pm": 20}, .20,
     [("Omar Farooq", "backend", 6), ("Zoya Khalid", "frontend", 12), ("Noor Fatima", "nlp", 2)]),
    ("KYC Document Verification", 9, -120, 10, 60000, {"ml": 240, "nlp": 120, "backend": 160, "mlops": 70, "pm": 40}, .85,
     [("Bilal Raza", "nlp", 10), ("Hassan Mirza", "ml", 8), ("Mehwish Tariq", "backend", 16), ("Adeel Anwar", "mlops", 12), ("Junaid Qureshi", "pm", 8)]),
    ("Trade Document Classifier", 10, -30, 100, 26000, {"nlp": 130, "backend": 80, "data": 60}, .15,
     [("Rabia Saleem", "nlp", 4), ("Areeba Nasir", "data", 10), ("Mehwish Tariq", "backend", 6)]),
    ("Content Moderation Pipeline", 11, -75, 78, 32000, {"ml": 150, "nlp": 100, "backend": 100, "mlops": 50}, .65,
     [("Kamran Yousuf", "ml", 12), ("Noor Fatima", "nlp", 6), ("Ayesha Malik", "nlp", 3), ("Taimur Ali", "mlops", 8), ("Daniyal Aslam", "backend", 8)]),
    ("Predictive Maintenance Suite", 12, -100, 45, 48000, {"ml": 230, "data": 140, "backend": 120, "mlops": 60}, .40,   # behind schedule
     [("Fatima Zahra", "ml", 10), ("Sana Iqbal", "data", 12), ("Hassan Mirza", "backend", 10)]),
    ("Listing Description Generator", 13, -20, 80, 22000, {"nlp": 90, "frontend": 60, "backend": 70}, .10,
     [("Hamza Khan", "nlp", 6), ("Rehan Siddiqui", "frontend", 10), ("Omar Farooq", "backend", 4)]),
    ("Crew Scheduling Optimiser", 14, -55, 55, 40000, {"ml": 170, "backend": 140, "pm": 40}, .50,
     [("Kamran Yousuf", "ml", 8), ("Ayesha Malik", "ml", 6), ("Mehwish Tariq", "backend", 10), ("Junaid Qureshi", "pm", 8)]),
]

SKILL_SCALE = {"nlp": 2.0, "ml": 1.3}
LOAD_SCALE = 1.5           # tunes confirmed workload so the team is realistically busy
LAGGING = {"Predictive Maintenance Suite"}   # deliberately behind schedule (demo risk signal)
VALUE_SCALE = 1.08

RATES = [("gpu_a100_hour", "GPU-hour (A100)", 3.2, "gpu"), ("gpu_t4_hour", "GPU-hour (T4)", 0.6, "gpu"),
         ("api_mtokens", "million tokens", 9.0, "api")]


def seed_database(reset: bool = True):
    if reset:
        Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    rnd = random.Random(42)
    T = today()
    db = SessionLocal()
    try:
        for k, v in {**DEFAULT_SETTINGS, "cash_balance_usd": {"value": 420000}}.items():
            set_setting(db, k, v)
        db.flush()
        depts = [m.Department(name=n) for n in DEPARTMENTS]
        db.add_all(depts)
        db.flush()
        emps = {}
        for name, title, d, skills, cost in EMPLOYEES:
            e = m.Employee(name=name, title=title, department_id=depts[d].id, skills=skills, hourly_cost_usd=cost)
            db.add(e)
            emps[name] = e
        db.flush()
        users = {}
        for name, role, title in PERSONAS:
            u = m.User(name=name, role=role, title=title, employee_id=emps[name].id)
            db.add(u)
            users[role] = u
        for r, unit, rate, kind in RATES:
            db.add(m.ComputeRate(resource=r, unit=unit, rate_usd=rate, kind=kind))
        custs = []
        for name, ind, mrr, status in CUSTOMERS:
            c = m.Customer(name=name, industry=ind, mrr_usd=mrr, status=status, contact="demo.contact@example.invalid",
                           tier="enterprise" if mrr > 3000 else "standard")
            db.add(c)
            custs.append(c)
        db.flush()

        # ---------------- projects
        projs = []
        for name, ci, so, eo, value, effort, prog, team in PROJECTS:
            value = round(value * VALUE_SCALE, -2)
            start, end = T + timedelta(days=so), T + timedelta(days=eo)
            gpu_h = effort.get("ml", 0) * 1.2 + effort.get("nlp", 0) * 0.8
            api_m = effort.get("nlp", 0) * 0.25
            comp_budget = round(gpu_h * 3.2 + api_m * 9, 2) * 1.15
            p = m.Project(name=name, customer_id=custs[ci].id, status="active", start=start, end=end, contract_value_usd=value,
                          compute_budget_usd=round(comp_budget, 2), budget_usd=round(value * 0.78, 2), description=f"{name} — end-to-end AI delivery engagement")
            db.add(p)
            db.flush()
            projs.append((p, effort, prog, team, gpu_h, api_m))
            plan = ai._template_plan(type("O", (), {"effort": effort})())
            span = (end - start).days
            mids = []
            for ms in plan["milestones"]:
                mm = m.Milestone(project_id=p.id, name=ms["name"], due=start + timedelta(days=int(span * ms["week_fraction"])))
                mm.done = (mm.due < T) and name not in LAGGING
                db.add(mm)
                mids.append(mm)
            db.flush()
            team_by_skill = {}
            for en, sk, hpw in team:
                team_by_skill.setdefault(sk, []).append(emps[en])
                db.add(m.Assignment(project_id=p.id, employee_id=emps[en].id, skill=sk, hours_per_week=min(round(hpw * SKILL_SCALE.get(sk, LOAD_SCALE)), 30),
                                    start=start, end=end, status="confirmed"))
            last = {}
            for t in sorted(plan["tasks"], key=lambda x: x["milestone"]):
                phase = t["milestone"]
                done_phases = sum(1 for x in mids if x.due < T)          # work follows the calendar...
                if name in LAGGING:
                    done_phases = max(done_phases - 2, 0)               # ...except deliberately late projects
                status = "done" if phase < done_phases else ("in_progress" if phase == done_phases else "todo")
                if status == "in_progress" and rnd.random() < .3:
                    status = "review"
                pool = team_by_skill.get(t["skill"]) or []
                pool = pool or [emps[x[0]] for x in team]
                assignee = pool[phase % len(pool)]
                tk = m.Task(project_id=p.id, milestone_id=mids[phase].id, title=t["title"], skill=t["skill"], est_hours=t["est_hours"], status=status,
                            assignee_id=assignee.id if assignee else None, due=mids[phase].due,
                            priority=rnd.choice(["low", "medium", "medium", "high"]), depends_on=last[t["skill"]].id if t["skill"] in last else None)
                db.add(tk)
                db.flush()
                last[t["skill"]] = tk
                if status in ("done", "in_progress", "review") and assignee:
                    frac = 1 if status == "done" else .5
                    hrs = t["est_hours"] * frac * rnd.uniform(.95, 1.25)
                    # spread logged hours in weekly chunks
                    n = max(int(hrs // 16), 1)
                    for i in range(n):
                        day = min(mids[phase].due - timedelta(days=rnd.randint(0, 25)), T - timedelta(days=1))
                        db.add(m.TimeEntry(employee_id=assignee.id, project_id=p.id, day=max(day, start), hours=round(hrs / n, 1)))
            # invoices
            span_mid = start + timedelta(days=span // 2)
            for label, pct, when in [("Kick-off", .3, start), ("Midpoint", .4, span_mid), ("Delivery", .3, end)]:
                if when <= T - timedelta(days=30):
                    st, paid = "paid", when + timedelta(days=rnd.randint(18, 34))
                    paid = min(paid, T - timedelta(days=1))
                elif when <= T:
                    st, paid = ("overdue" if rnd.random() < .15 else "issued"), None
                else:
                    st, paid = "scheduled", None
                db.add(m.Invoice(customer_id=custs[ci].id, project_id=p.id, amount_usd=round(value * pct, 2), status=st,
                                 issue_date=when, due_date=when + timedelta(days=30), paid_date=paid))
            # compute usage: weekly records over elapsed time
            weeks = max(int((T - start).days / 7), 1)
            for w in range(weeks):
                day = start + timedelta(weeks=w, days=2)
                if day > T:
                    break
                scale = rnd.uniform(.7, 1.3) * (1.35 if name == "Call-centre Speech Analytics" else 1.0)  # one project runs hot
                total_weeks = max((end - start).days / 7, 1)
                db.add(m.ComputeUsage(project_id=p.id, resource="gpu_a100_hour", quantity=round(gpu_h / total_weeks * scale * 1.05, 1), day=day, note="training/inference"))
                if api_m:
                    db.add(m.ComputeUsage(project_id=p.id, resource="api_mtokens", quantity=round(api_m / total_weeks * scale * 1.0, 2), day=day, note="LLM API"))
        # SaaS platform compute
        for w in range(13):
            db.add(m.ComputeUsage(project_id=None, resource="gpu_a100_hour", quantity=round(rnd.uniform(60, 90), 1), day=T - timedelta(weeks=w, days=1), note="NUVIO platform inference"))
            db.add(m.ComputeUsage(project_id=None, resource="api_mtokens", quantity=round(rnd.uniform(18, 28), 1), day=T - timedelta(weeks=w, days=3), note="NUVIO platform API"))
        # SaaS MRR invoices
        for c in custs:
            if c.mrr_usd:
                for mo in range(1, 6):
                    d = T - timedelta(days=30 * mo)
                    db.add(m.Invoice(customer_id=c.id, amount_usd=c.mrr_usd, status="paid", issue_date=d, due_date=d + timedelta(days=15), paid_date=d + timedelta(days=12)))
        # expenses
        for mo in range(0, 5):
            d = T - timedelta(days=30 * mo + 3)
            for cat, amt in [("Cloud infrastructure", 4200), ("Software licences", 1500), ("Office & admin", 1800), ("Marketing", 1700)]:
                db.add(m.Expense(category=cat, amount_usd=round(amt * rnd.uniform(.9, 1.1), 2), day=d, description=f"{cat} — monthly"))

        # ---------------- leave
        db.add(m.Leave(employee_id=emps["Kamran Yousuf"].id, start=T - timedelta(days=40), end=T - timedelta(days=33), reason="Annual leave", status="approved"))
        db.add(m.Leave(employee_id=emps["Bilal Raza"].id, start=T + timedelta(days=14), end=T + timedelta(days=35), reason="Family travel", status="pending"))

        # ---------------- opportunities
        meridian = m.Opportunity(customer_id=custs[0].id, title="Document-processing solution for Meridian Logistics",
                                 requirements="Extract fields from bills of lading, invoices and customs forms; route exceptions to a review UI; deploy with 99.5% uptime SLA.",
                                 value_usd=25000, target_date=T + timedelta(weeks=10), stage="lead",
                                 effort={"nlp": 215, "ml": 60, "backend": 90, "mlops": 30, "pm": 25}, est_gpu_hours=420, est_api_mtokens=60, owner_id=users["growth"].id)
        db.add(meridian)
        for ci, title, val, weeks, stage, effort in [
            (17, "Policy QA assistant for Nimbus Insurtech", 18000, 8, "qualified", {"nlp": 90, "backend": 60, "pm": 15}),
            (1, "Store-level replenishment add-on", 14000, 6, "qualified", {"ml": 70, "backend": 50, "pm": 10}),
            (9, "AML transaction narrative generator", 34000, 12, "review", {"nlp": 150, "ml": 80, "backend": 80, "pm": 25}),
            (4, "Dispute resolution copilot", 21000, 9, "lead", {"nlp": 110, "backend": 70, "pm": 15}),
            (6, "Underwriting document intake", 29000, 11, "lead", {"nlp": 140, "ml": 70, "backend": 80, "pm": 20}),
        ]:
            db.add(m.Opportunity(customer_id=custs[ci].id, title=title, value_usd=val, target_date=T + timedelta(weeks=weeks), stage=stage, effort=effort,
                                 est_gpu_hours=effort.get("ml", 0) * 1.5 + effort.get("nlp", 0) * 1.5, est_api_mtokens=effort.get("nlp", 0) * .3,
                                 requirements="Requirements captured in discovery workshop; see attached scope notes.", owner_id=users["growth"].id))

        # ---------------- AI engineering
        ds = [m.Dataset(name="Invoices-Gold", version="v3", source="Licensed partner corpus", lineage="faker -> augment -> label", approved=True),
              m.Dataset(name="Clauses-Gold", version="v2", source="Licensed partner corpus", lineage="templated clauses -> annotate", approved=True),
              m.Dataset(name="Logistics-Forms-Gold", version="v1", source="Licensed partner corpus", lineage="templated forms -> noise", approved=False),
              m.Dataset(name="Support-Tickets-Gold", version="v4", source="Licensed partner corpus", lineage="LLM-generated -> reviewed", approved=True)]
        db.add_all(ds)
        db.flush()
        mods = []
        for nm, use, st in [("Invoice Extractor", "Extract header and line items from invoices", "production"),
                            ("Clause Classifier", "Classify contract clauses by risk", "staging"),
                            ("Support Triage Router", "Route tickets by urgency and topic", "production"),
                            ("Logistics Doc Parser", "Parse bills of lading / customs forms", "development")]:
            mo = m.ModelRecord(name=nm, owner_id=users["ai_lead"].id, intended_use=use, status=st)
            db.add(mo)
            mods.append(mo)
        db.flush()
        vers = {}
        for mi, ver, di, st, dd in [(0, "1.1", 0, "released", 70), (0, "1.2", 0, "released", 20), (1, "0.9", 1, "ready", 15), (2, "2.0", 3, "released", 40),
                                    (3, "0.1", 2, "candidate", 8), (3, "0.2", 0, "candidate", 3)]:
            v = m.ModelVersion(model_id=mods[mi].id, version=ver, dataset_id=ds[di].id, status=st, created=T - timedelta(days=dd))
            db.add(v)
            vers[(mi, ver)] = v
        db.flush()
        for (mi, ver), q, lat, cost in [((0, "1.1"), .91, 410, .42), ((0, "1.2"), .94, 380, .39), ((1, "0.9"), .88, 220, .21), ((2, "2.0"), .90, 150, .12),
                                         ((3, "0.2"), .86, 520, .55)]:
            v = vers[(mi, ver)]
            for bi, bench in enumerate(["Holdout-Bench-A", "Holdout-Bench-B"]):
                db.add(m.EvalRun(model_version_id=v.id, benchmark=bench, quality=round(q - bi * .02, 3), latency_ms=lat + bi * 30, cost_per_1k_usd=cost,
                                 day=v.created + timedelta(days=2), context="held-out benchmark, n=2000"))
        # deployments & support
        for ci, vi, env, st, up in [(1, (0, "1.2"), "production", "live", 99.9), (2, (2, "2.0"), "production", "live", 99.8), (4, (0, "1.2"), "production", "live", 99.7),
                                    (9, (0, "1.1"), "production", "live", 99.2), (6, (2, "2.0"), "production", "live", 99.95), (11, (1, "0.9"), "staging", "planned", None),
                                    (3, (1, "0.9"), "production", "degraded", 99.3), (5, (2, "2.0"), "production", "live", 99.9)]:
            db.add(m.Deployment(customer_id=custs[ci].id, model_version_id=vers[vi].id, environment=env, status=st, sla_uptime_target=99.5, uptime_30d=up))
        db.flush()
        d_deg = db.query(m.Deployment).filter(m.Deployment.status == "degraded").first()
        for ci, title, sev, st, off in [(3, "Latency spikes on clause extraction", "high", "open", 4), (1, "Request for custom export format", "low", "open", 9),
                                        (9, "Intermittent timeouts on batch KYC", "medium", "open", 6), (2, "Dashboard login issue", "low", "closed", 20)]:
            db.add(m.SupportCase(customer_id=custs[ci].id, title=title, severity=sev, status=st, opened=T - timedelta(days=off),
                                 deployment_id=d_deg.id if ci == 3 else None))

        # ---------------- research, ops, growth, knowledge
        for t_, h, st, r in [("Long-context retrieval for contracts", "Chunk-aware retrieval beats naive RAG on clause recall", "experiment", True),
                             ("Distilled invoice extractor", "A 3B distilled model matches 70B at 1/10th cost", "finding", True),
                             ("Active-learning labelling loop", "Uncertainty sampling cuts labelling effort by a third", "hypothesis", False),
                             ("Speech-to-intent for Urdu/English code-switching", "Joint model handles Roman Urdu transcripts", "prototype", True),
                             ("Training-data quality gate", "Automatic filters reduce hallucinated fields", "experiment", False),
                             ("Evaluation harness v2", "Unified harness cuts eval time by half", "review", True)]:
            db.add(m.Experiment(title=t_, hypothesis=h, stage=st, owner_id=users["researcher"].id, reproducible=r,
                                finding="Measurable lift over baseline on the held-out set; details in experiment log." if st in ("finding", "prototype", "review") else ""))
        for nm, cat, off, cost, rt in [("CloudCore Hosting", "Cloud", 40, 3200, 4.5), ("GPU Burst Provider", "GPU capacity", 25, 2400, 3.8),
                                       ("LabelWorks", "Data labelling", 120, 900, 3.2), ("SecureMail", "Software", 200, 300, 4.6),
                                       ("Office Lease", "Facilities", 300, 1600, 4.0), ("LegalEase Advisors", "Legal", 90, 500, 4.4)]:
            db.add(m.Vendor(name=nm, category=cat, contract_end=T + timedelta(days=off), monthly_cost_usd=cost, rating=rt))
        for nm, ch, b, leads in [("Urdu NLP Webinar", "Webinar", 1500, 34), ("Fintech Roundtable", "Event", 3000, 12), ("LinkedIn Case Studies", "Social", 900, 21), ("Partner Referral Programme", "Referral", 600, 9)]:
            db.add(m.Campaign(name=nm, channel=ch, budget_usd=b, leads=leads))
        for kind, title, body, tags in [
            ("sop", "Accepting a custom AI project", "1) Run Commitment check. 2) Founder approves. 3) Create project from plan. 4) Ops confirms allocation. 5) Finance schedules invoices.", "sales,delivery"),
            ("sop", "Model release checklist", "Approved dataset, two benchmark runs, rollback plan, owner sign-off, customer comms drafted.", "ai,release"),
            ("decision", "Utilisation target set to 85%", "Decided to leave 15% buffer for support and context switching after Q3 slippage.", "capacity"),
            ("lesson", "Predictive Maintenance slipped due to data access delay", "Request customer data access in week 0 and track as a milestone dependency.", "delivery,lessons"),
            ("customer_pref", "Crescent Banking prefers weekly written status", "No ad-hoc calls; formal reports every Friday.", "customers"),
            ("lesson", "GPU costs on speech projects ran 30% above estimate", "Add 30% contingency to speech/audio GPU estimates.", "compute,estimation"),
            ("sop", "Handling an engineer absence", "Approve leave -> review capacity recommendation -> reassign tasks with substitute of equal skill.", "people"),
            ("decision", "Provider-agnostic AI layer", "All LLM calls go through the AI service so models can be swapped.", "architecture")]:
            db.add(m.KnowledgeItem(kind=kind, title=title, body=body, tags=tags))
        db.add(m.Workflow(name="Compute budget alert", description="When a project's compute spend passes 80% of budget, notify the AI lead and require approval for further purchases.",
                          definition={"name": "Compute budget alert", "trigger": "Project compute spend passes 80% of budget", "inputs": ["project", "spend"], "conditions": ["spend >= 80% of budget"],
                                      "steps": [{"type": "notify", "label": "Notify AI lead", "owner_role": "ai_lead", "requires_approval": False},
                                                {"type": "approval", "label": "Founder approves any further purchase", "owner_role": "founder", "requires_approval": True}],
                                      "exceptions": ["If notification fails, retry then alert ops"], "audit": ["Record spend, threshold, approver"]},
                          status="active", source="seed"))
        db.flush()

        # ---------------- incidents, prompts, planning board
        from datetime import datetime as _dt
        now = _dt.combine(T, _dt.min.time()).replace(hour=10)
        db.add(m.Incident(title="Latency spikes on clause extraction (Lahore Legal Partners)", severity="sev2", status="mitigated",
                          deployment_id=d_deg.id, owner_id=emps["Adeel Anwar"].id, started=now - timedelta(days=4),
                          customer_impact="p95 latency 4.1s (target 1.5s) for ~6 hours; 2 SLA minutes breached",
                          timeline=[{"ts": (now - timedelta(days=4)).isoformat(timespec="minutes"), "note": "Alert: p95 latency above threshold", "by": "monitoring"},
                                    {"ts": (now - timedelta(days=4, hours=-2)).isoformat(timespec="minutes"), "note": "Rolled back autoscaling change", "by": "Adeel Anwar"},
                                    {"ts": (now - timedelta(days=3)).isoformat(timespec="minutes"), "note": "Mitigated; root cause analysis pending", "by": "Adeel Anwar"}],
                          post_actions=["Add load test to release checklist", "Set autoscaling floor to 3 replicas"]))
        db.add(m.Incident(title="Batch KYC timeouts (Crescent Banking Corp)", severity="sev3", status="open", owner_id=emps["Shahid Rauf"].id,
                          started=now - timedelta(days=6), customer_impact="~3% of nightly batch retried",
                          timeline=[{"ts": (now - timedelta(days=6)).isoformat(timespec="minutes"), "note": "Customer reported intermittent timeouts", "by": "Maryam Noor"}], post_actions=[]))
        for nm, ver, st, cases, pr, owner, note in [
            ("invoice-extraction-system", "v3", "retired", 120, .91, "Hamza Khan", "baseline"),
            ("invoice-extraction-system", "v4", "released", 140, .95, "Hamza Khan", "stricter JSON schema"),
            ("invoice-extraction-system", "v5", "evaluated", 140, .96, "Noor Fatima", "few-shot with customs forms"),
            ("support-triage-router", "v2", "released", 80, .93, "Bilal Raza", "added urgency rubric"),
            ("support-triage-router", "v3", "evaluated", 80, .86, "Bilal Raza", "Roman Urdu examples (regressed on English)"),
            ("contract-clause-summary", "v1", "draft", 0, None, "Rabia Saleem", "first draft")]:
            db.add(m.PromptVersion(name=nm, version=ver, status=st, test_cases=cases, pass_rate=pr, owner_id=emps[owner].id, change_note=note))
        for board, text, color, x, y, who in [
            ("ideas", "Package the Commitment check as a sales add-on", "yellow", 30, 30, "Usman Tariq"),
            ("ideas", "Roman Urdu support triage for telecom", "blue", 260, 50, "Maryam Noor"),
            ("ideas", "Reserved GPU contract for Q2", "green", 120, 200, "Hamza Khan"),
            ("risks", "NLP team is the bottleneck through February", "pink", 40, 40, "Sara Ahmed"),
            ("risks", "Two vendor contracts renew in January", "yellow", 280, 70, "Hira Sheikh"),
            ("retro", "Went well: KYC delivery on schedule", "green", 30, 40, "Sara Ahmed"),
            ("retro", "Improve: request customer data in week 0", "pink", 250, 120, "Junaid Qureshi")]:
            db.add(m.StickyNote(board=board, text=text, color=color, x=x, y=y, author=who))

        db.flush()
        from .seed_extra import seed_extras
        seed_extras(db, T, rnd)
        from .seed_extra import seed_teams
        seed_teams(db)
        audit(db, "system", "seed.loaded", "system", None, {"company": "NUVIO AI", "dataset": "initial", "employees": len(EMPLOYEES), "projects": len(PROJECTS)})
        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    seed_database(reset=True)
    print("Seeded NUVIO AI workspace.")
