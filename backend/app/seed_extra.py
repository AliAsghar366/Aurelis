"""Seed data for HR, procurement, compliance, contracts and objectives (fictional NUVIO AI workspace)."""
from datetime import timedelta
from sqlalchemy import select
from . import models as m

CANDIDATES = [  # name, role, dept index, skills, stage, score, hourly
    ("Danish Iqbal", "NLP Engineer", 0, {"nlp": 4, "ml": 3}, "offer", 8.4, 24),
    ("Mahnoor Aslam", "ML Engineer", 0, {"ml": 4, "data": 3}, "interview", 7.6, 23),
    ("Hamid Raza", "MLOps Engineer", 2, {"mlops": 4, "backend": 3}, "screen", None, 22),
    ("Sana Javed", "Data Engineer", 0, {"data": 4, "backend": 2}, "applied", None, 20),
    ("Ahmed Nawaz", "Frontend Engineer", 2, {"frontend": 4}, "interview", 6.9, 19),
    ("Komal Shah", "Customer Success Associate", 3, {"pm": 2}, "applied", None, 14),
    ("Faraz Ali", "Research Engineer", 1, {"ml": 3, "nlp": 3}, "screen", None, 21),
]
INVENTORY = [  # name, category, qty, reorder, unit cost
    ("Developer laptop (32 GB)", "Hardware", 3, 4, 1650), ("GPU workstation (RTX 6000)", "Hardware", 1, 1, 7800),
    ("27-inch monitor", "Hardware", 9, 4, 280), ("IDE licence seat", "Software", 6, 5, 240),
    ("Annotation tool seat", "Software", 12, 6, 45), ("Security keys (FIDO2)", "Security", 5, 8, 55),
]
RISKS = [
    ("NLP capacity is the delivery bottleneck through Q1", "delivery", 4, 4, "ops", "Stagger NLP-heavy milestones; hire one NLP engineer", "mitigating"),
    ("Top customer concentration above 20% of revenue", "financial", 3, 4, "finance", "Expand mid-tier accounts; renewals review", "open"),
    ("GPU price increase on burst provider", "vendor", 3, 3, "ai_lead", "Reserve baseline capacity; budget guard alerts", "open"),
    ("Customer data handled outside approved storage", "security", 2, 5, "founder", "", "open"),
    ("Model regression reaches production without eval gate", "delivery", 2, 4, "ai_lead", "Release gate requires eval + approval", "mitigating"),
    ("Key-person dependency on MLOps lead", "people", 3, 3, "hr", "Cross-train two engineers; runbooks in knowledge base", "open"),
    ("Data-processing agreements missing for 2 customers", "compliance", 3, 4, "finance", "", "open"),
    ("Office lease renewal terms unfavourable", "vendor", 2, 2, "ops", "Negotiate 12-month extension", "closed"),
]
COMPLIANCE = [  # title, framework, owner, days from today, status, evidence
    ("Quarterly access review for all roles", "Security", "founder", 10, "open", ""),
    ("Sign data-processing agreements with new customers", "Privacy", "finance", -5, "open", ""),
    ("Annual security awareness training", "Security", "hr", 25, "open", ""),
    ("Backup restore test", "Operations", "ops", -30, "done", "Restore of production DB verified in staging"),
    ("Model card published for Invoice Extractor", "AI governance", "ai_lead", 18, "open", ""),
    ("Vendor security questionnaire — GPU provider", "Vendor", "ops", 40, "open", ""),
]
POLICIES = [("Acceptable Use Policy", "v2.1", "Company systems and data are used for business purposes; personal data stays in approved stores."),
            ("Information Security Policy", "v1.4", "Least-privilege access, MFA everywhere, secrets never in source control, incidents reported within 24 hours."),
            ("Responsible AI Policy", "v1.0", "AI outputs are drafts until validated; consequential actions require human approval; models ship only through eval gates.")]


def seed_extras(db, T, rnd):
    emps = {e.name: e for e in db.scalars(select(m.Employee))}
    users = list(db.scalars(select(m.User)))
    depts = list(db.scalars(select(m.Department).order_by(m.Department.id)))
    vendors = list(db.scalars(select(m.Vendor).order_by(m.Vendor.id)))
    customers = list(db.scalars(select(m.Customer).where(m.Customer.status == "active").order_by(m.Customer.id)))

    # attendance: last 21 days, weekdays; a few absences / remote days; support shift for CS team
    leave_people = {l.employee_id for l in db.scalars(select(m.Leave).where(m.Leave.status == "approved", m.Leave.start <= T, m.Leave.end >= T - timedelta(days=21)))}
    for e in emps.values():
        support = "Customer Success" in e.title or "Support" in e.title
        for i in range(21):
            d = T - timedelta(days=i)
            if d.weekday() >= 5:
                continue
            r = rnd.random()
            status = "leave" if e.id in leave_people and rnd.random() < .3 else "absent" if r < .03 else "remote" if r < .28 else "present"
            shift = "support" if support else ("evening" if rnd.random() < .08 else "day")
            db.add(m.Attendance(employee_id=e.id, day=d, status=status, shift=shift, hours=0 if status in ("absent", "leave") else 8))

    # onboarding for the two most recent joiners (bottom of the roster)
    for name, started in (("Talha Mehmood", 9), ("Hina Ashraf", 24)):
        e = emps.get(name)
        if not e:
            continue
        for j, (title, role, off) in enumerate([("Laptop, accounts and access provisioned", "ops", 0), ("Sign contract and policy acknowledgements", "hr", 1),
                                                ("Security & data-handling training", "hr", 3), ("Meet the team and assigned buddy", "ops", 3),
                                                ("First project allocation reviewed", "ops", 7), ("30-day check-in", "hr", 30)]):
            due = T - timedelta(days=started) + timedelta(days=off)
            db.add(m.OnboardingItem(employee_id=e.id, title=title, owner_role=role, due=due, done=due < T - timedelta(days=2) and j != 4))

    # training
    for name, course, skill, status, due_off in [
            ("Iqra Javed", "Applied NLP: retrieval & evaluation", "nlp", "in_progress", 12), ("Omar Farooq", "Applied NLP: retrieval & evaluation", "nlp", "assigned", 20),
            ("Shahid Rauf", "Kubernetes for ML serving", "mlops", "completed", -10), ("Areeba Nasir", "Data pipelines with Spark", "data", "in_progress", 6),
            ("Saad Hameed", "Solution architecture on AWS", "backend", "assigned", -3), ("Maryam Noor", "Security awareness 2027", "", "completed", -20),
            ("Talha Mehmood", "Security awareness 2027", "", "assigned", 5), ("Hina Ashraf", "Security awareness 2027", "", "in_progress", 2)]:
        e = emps.get(name)
        if e:
            db.add(m.Training(employee_id=e.id, course=course, skill=skill, status=status, due=T + timedelta(days=due_off),
                              completed=(T + timedelta(days=due_off - 2)) if status == "completed" else None))

    for name, role, di, skills, stage, score, hourly in CANDIDATES:
        db.add(m.Candidate(name=name, role=role, department_id=depts[min(di, len(depts) - 1)].id, skills=skills, stage=stage,
                           score=score, expected_hourly_usd=hourly))

    items = []
    for name, cat, q, ro, cost in INVENTORY:
        it = m.InventoryItem(name=name, category=cat, quantity=q, reorder_level=ro, unit_cost_usd=cost)
        db.add(it)
        items.append(it)
    db.flush()
    if vendors:
        db.add(m.PurchaseOrder(vendor_id=vendors[0].id, item_id=items[2].id, quantity=4, unit_cost_usd=280, total_usd=1120,
                               status="received", requested_by="Sara Ahmed (ops)", created=T - timedelta(days=30), note="New joiners"))
        db.add(m.PurchaseOrder(vendor_id=vendors[min(3, len(vendors) - 1)].id, item_id=items[3].id, quantity=3, unit_cost_usd=240, total_usd=720,
                               status="approved", requested_by="Sara Ahmed (ops)", created=T - timedelta(days=4), note="Q1 hires"))

    for t, cat, l, i, owner, mit, st in RISKS:
        db.add(m.Risk(title=t, category=cat, likelihood=l, impact=i, owner_role=owner, mitigation=mit, status=st))
    for t, fw, owner, off, st, ev in COMPLIANCE:
        db.add(m.ComplianceTask(title=t, framework=fw, owner_role=owner, due=T + timedelta(days=off), status=st, evidence=ev))
    pols = []
    for n, v, s in POLICIES:
        p = m.Policy(name=n, version=v, summary=s)
        db.add(p)
        pols.append(p)
    db.flush()
    for p in pols:
        for u in users:
            if rnd.random() < (.75 if p.version != "v1.0" else .4):
                db.add(m.PolicyAck(policy_id=p.id, user_id=u.id, day=T - timedelta(days=rnd.randint(3, 80))))
    for u in users[:5]:
        db.add(m.AccessReview(user_id=u.id, reviewer="Ali Asghar (founder)", day=T - timedelta(days=rnd.choice([30, 60, 120])), outcome="confirmed"))

    # contracts: one per active customer with a project, plus key vendors
    projs = {p.customer_id: p for p in db.scalars(select(m.Project).where(m.Project.status == "active"))}
    for c in customers[:8]:
        p = projs.get(c.id)
        start = p.start if p else T - timedelta(days=200)
        end = p.end if p else T + timedelta(days=rnd.randint(20, 300))
        db.add(m.Contract(title=f"Master services agreement — {c.name}", party=c.name, kind="customer", start=start, end=end,
                          value_usd=(p.contract_value_usd if p else c.mrr_usd * 12),
                          obligations=[{"text": "Monthly SLA report", "due": (T + timedelta(days=7)).isoformat(), "done": False},
                                       {"text": "Data-processing agreement signed", "due": start.isoformat(), "done": rnd.random() < .7},
                                       {"text": "Quarterly business review", "due": (T + timedelta(days=rnd.randint(5, 60))).isoformat(), "done": False}]))
    for v in vendors[:4]:
        db.add(m.Contract(title=f"Supply agreement — {v.name}", party=v.name, kind="vendor", start=v.contract_end - timedelta(days=365),
                          end=v.contract_end, value_usd=v.monthly_cost_usd * 12,
                          obligations=[{"text": "Security questionnaire on file", "due": (v.contract_end - timedelta(days=30)).isoformat(), "done": rnd.random() < .5}]))

    q = f"Q{(T.month - 1) // 3 + 1}-{T.year}"
    db.add(m.Objective(title="Extend runway while growing", quarter=q, owner_role="founder", key_results=[
        {"name": "Runway (months)", "metric": "live:runway_months", "baseline": 12, "target": 24, "unit": "mo"},
        {"name": "Monthly revenue", "metric": "live:monthly_revenue_usd", "baseline": 120000, "target": 180000, "unit": "usd"}]))
    db.add(m.Objective(title="Build a predictable delivery engine", quarter=q, owner_role="ops", key_results=[
        {"name": "Projects on green health", "metric": "manual", "baseline": 0, "target": 12, "current": 11, "unit": ""},
        {"name": "Commitment checks run before every contract", "metric": "manual", "baseline": 0, "target": 100, "current": 85, "unit": "%"}]))
    db.add(m.Objective(title="Grow a diversified customer base", quarter=q, owner_role="growth", key_results=[
        {"name": "Active customers", "metric": "live:active_customers", "baseline": 10, "target": 22, "unit": ""},
        {"name": "Open pipeline", "metric": "live:open_pipeline_usd", "baseline": 50000, "target": 250000, "unit": "usd"}]))


def seed_teams(db):
    """Three workspaces. People follow their department; projects are spread over the delivery teams."""
    teams = [m.Team(name="Applied AI", kind="business_unit", description="Model delivery for customer projects"),
             m.Team(name="Platform & MLOps", kind="business_unit", description="Infrastructure, deployment and reliability"),
             m.Team(name="Customer Delivery", kind="client_team", description="Customer-facing delivery, growth and operations")]
    db.add_all(teams)
    db.flush()
    by_dept = {"AI Engineering": 0, "Research": 0, "Platform & MLOps": 1, "Growth & Customer Success": 2, "Operations": 2, "Finance & People": 2}
    for e in db.scalars(select(m.Employee)):
        e.team_id = teams[by_dept.get(e.department.name, 2)].id
    for i, p in enumerate(db.scalars(select(m.Project).order_by(m.Project.id))):
        p.team_id = teams[i % 3].id
    db.flush()
