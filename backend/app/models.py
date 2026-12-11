"""Business Execution Graph: core entities from blueprint section 10."""
from datetime import date, datetime
from typing import Optional
from sqlalchemy import String, Integer, Float, Date, DateTime, Boolean, ForeignKey, JSON, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base


def _now():
    return datetime.utcnow()


class Team(Base):
    """Workspace scope: a business unit or client team that owns people and projects."""
    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="business_unit")  # business_unit / client_team
    description: Mapped[str] = mapped_column(String(200), default="")


class Integration(Base):
    """Inbound connector. The token is shown once; only its SHA-256 is stored."""
    __tablename__ = "integrations"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # accounting / hris / git / ticketing
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(20), default="active")  # active / paused
    created: Mapped[datetime] = mapped_column(DateTime, default=_now)
    last_event_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    event_count: Mapped[int] = mapped_column(Integer, default=0)


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)


class Employee(Base):
    __tablename__ = "employees"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    title: Mapped[str] = mapped_column(String(80))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    skills: Mapped[dict] = mapped_column(JSON, default=dict)  # {"nlp": 4, ...} level 1-5
    weekly_hours: Mapped[float] = mapped_column(Float, default=40)
    hourly_cost_usd: Mapped[float] = mapped_column(Float, default=25)
    status: Mapped[str] = mapped_column(String(20), default="active")
    team_id: Mapped[Optional[int]] = mapped_column(ForeignKey("teams.id"), nullable=True)
    department: Mapped[Department] = relationship()


class User(Base):
    """Demo persona (synthetic). Maps to a role with backend-enforced permissions."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(80))
    employee_id: Mapped[Optional[int]] = mapped_column(ForeignKey("employees.id"), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(120), nullable=True, unique=True, index=True)  # set for self-signed-up members


class Leave(Base):
    __tablename__ = "leaves"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    reason: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending/approved/rejected
    employee: Mapped[Employee] = relationship()


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    industry: Mapped[str] = mapped_column(String(60))
    tier: Mapped[str] = mapped_column(String(20), default="standard")
    mrr_usd: Mapped[float] = mapped_column(Float, default=0)  # SaaS subscription revenue
    status: Mapped[str] = mapped_column(String(20), default="active")  # lead/active/churned
    contact: Mapped[str] = mapped_column(String(120), default="")


class Opportunity(Base):
    __tablename__ = "opportunities"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    title: Mapped[str] = mapped_column(String(160))
    requirements: Mapped[str] = mapped_column(Text, default="")
    value_usd: Mapped[float] = mapped_column(Float)
    target_date: Mapped[date] = mapped_column(Date)
    # lead -> qualified -> review -> committed -> won(project created) | declined | lost
    stage: Mapped[str] = mapped_column(String(20), default="lead")
    effort: Mapped[dict] = mapped_column(JSON, default=dict)  # {"nlp": 180, ...} hours
    est_gpu_hours: Mapped[float] = mapped_column(Float, default=0)
    est_api_mtokens: Mapped[float] = mapped_column(Float, default=0)
    owner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    assessment: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    plan_draft: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created: Mapped[datetime] = mapped_column(DateTime, default=_now)
    customer: Mapped[Customer] = relationship()


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    opportunity_id: Mapped[Optional[int]] = mapped_column(ForeignKey("opportunities.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="active")
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    contract_value_usd: Mapped[float] = mapped_column(Float, default=0)
    compute_budget_usd: Mapped[float] = mapped_column(Float, default=0)
    budget_usd: Mapped[float] = mapped_column(Float, default=0)  # total cost budget
    description: Mapped[str] = mapped_column(Text, default="")
    team_id: Mapped[Optional[int]] = mapped_column(ForeignKey("teams.id"), nullable=True)
    customer: Mapped[Customer] = relationship()


class Milestone(Base):
    __tablename__ = "milestones"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    name: Mapped[str] = mapped_column(String(160))
    due: Mapped[date] = mapped_column(Date)
    done: Mapped[bool] = mapped_column(Boolean, default=False)


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    milestone_id: Mapped[Optional[int]] = mapped_column(ForeignKey("milestones.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="todo")  # todo/in_progress/review/done
    priority: Mapped[str] = mapped_column(String(10), default="medium")
    assignee_id: Mapped[Optional[int]] = mapped_column(ForeignKey("employees.id"), nullable=True)
    skill: Mapped[str] = mapped_column(String(40), default="")
    est_hours: Mapped[float] = mapped_column(Float, default=8)
    due: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    depends_on: Mapped[Optional[int]] = mapped_column(ForeignKey("tasks.id"), nullable=True)


class Assignment(Base):
    __tablename__ = "assignments"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    skill: Mapped[str] = mapped_column(String(40), default="")
    hours_per_week: Mapped[float] = mapped_column(Float)
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="proposed")  # proposed/confirmed/cancelled


class TimeEntry(Base):
    __tablename__ = "time_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    day: Mapped[date] = mapped_column(Date)
    hours: Mapped[float] = mapped_column(Float)


class ComputeRate(Base):
    __tablename__ = "compute_rates"
    id: Mapped[int] = mapped_column(primary_key=True)
    resource: Mapped[str] = mapped_column(String(40), unique=True)  # gpu_a100_hour, api_mtokens, ...
    unit: Mapped[str] = mapped_column(String(40))
    rate_usd: Mapped[float] = mapped_column(Float)
    kind: Mapped[str] = mapped_column(String(10), default="gpu")  # gpu / api / storage


class ComputeUsage(Base):
    __tablename__ = "compute_usage"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[Optional[int]] = mapped_column(ForeignKey("projects.id"), nullable=True)
    resource: Mapped[str] = mapped_column(String(40), ForeignKey("compute_rates.resource"))
    quantity: Mapped[float] = mapped_column(Float)
    day: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(200), default="")


class Invoice(Base):
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    project_id: Mapped[Optional[int]] = mapped_column(ForeignKey("projects.id"), nullable=True)
    amount_usd: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), default="issued")  # scheduled/issued/paid/overdue
    issue_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    paid_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


class Expense(Base):
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[Optional[int]] = mapped_column(ForeignKey("projects.id"), nullable=True)
    category: Mapped[str] = mapped_column(String(40))
    amount_usd: Mapped[float] = mapped_column(Float)
    day: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(200), default="")


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    version: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(200))
    lineage: Mapped[str] = mapped_column(String(300), default="")
    approved: Mapped[bool] = mapped_column(Boolean, default=False)


class ModelRecord(Base):
    __tablename__ = "models"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    owner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    intended_use: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20), default="development")  # development/staging/production/retired


class ModelVersion(Base):
    __tablename__ = "model_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    model_id: Mapped[int] = mapped_column(ForeignKey("models.id"))
    version: Mapped[str] = mapped_column(String(20))
    dataset_id: Mapped[Optional[int]] = mapped_column(ForeignKey("datasets.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="candidate")  # candidate/ready/released
    created: Mapped[date] = mapped_column(Date)
    model: Mapped[ModelRecord] = relationship()


class EvalRun(Base):
    __tablename__ = "eval_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id"))
    benchmark: Mapped[str] = mapped_column(String(80))
    quality: Mapped[float] = mapped_column(Float)  # 0..1 (e.g. F1)
    latency_ms: Mapped[float] = mapped_column(Float)
    cost_per_1k_usd: Mapped[float] = mapped_column(Float)
    day: Mapped[date] = mapped_column(Date)
    context: Mapped[str] = mapped_column(String(200), default="")


class Deployment(Base):
    __tablename__ = "deployments"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    project_id: Mapped[Optional[int]] = mapped_column(ForeignKey("projects.id"), nullable=True)
    model_version_id: Mapped[Optional[int]] = mapped_column(ForeignKey("model_versions.id"), nullable=True)
    environment: Mapped[str] = mapped_column(String(30), default="staging")
    status: Mapped[str] = mapped_column(String(20), default="planned")  # planned/live/degraded/retired
    sla_uptime_target: Mapped[float] = mapped_column(Float, default=99.5)
    uptime_30d: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class SupportCase(Base):
    __tablename__ = "support_cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    deployment_id: Mapped[Optional[int]] = mapped_column(ForeignKey("deployments.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(10), default="medium")
    status: Mapped[str] = mapped_column(String(20), default="open")
    opened: Mapped[date] = mapped_column(Date)


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    hypothesis: Mapped[str] = mapped_column(String(300))
    owner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"), nullable=True)
    stage: Mapped[str] = mapped_column(String(20), default="hypothesis")  # hypothesis/experiment/finding/prototype/review/handoff
    finding: Mapped[str] = mapped_column(String(300), default="")
    reproducible: Mapped[bool] = mapped_column(Boolean, default=False)


class Vendor(Base):
    __tablename__ = "vendors"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(60))
    contract_end: Mapped[date] = mapped_column(Date)
    monthly_cost_usd: Mapped[float] = mapped_column(Float, default=0)
    rating: Mapped[float] = mapped_column(Float, default=4.0)


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    channel: Mapped[str] = mapped_column(String(40))
    budget_usd: Mapped[float] = mapped_column(Float)
    leads: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="active")


class KnowledgeItem(Base):
    __tablename__ = "knowledge"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # sop / decision / lesson / customer_pref
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text)
    tags: Mapped[str] = mapped_column(String(160), default="")


class Message(Base):
    """Customer-facing message / quotation: only 'sent' after human approval."""
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft/pending_approval/sent/rejected
    ai_drafted: Mapped[bool] = mapped_column(Boolean, default=False)


class Workflow(Base):
    __tablename__ = "workflows"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text)
    definition: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft/tested/active
    source: Mapped[str] = mapped_column(String(40), default="manual")
    last_test: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)


class Approval(Base):
    __tablename__ = "approvals"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)  # proof-carrying: trigger/input/rationale/rule
    entity: Mapped[str] = mapped_column(String(30), default="")
    entity_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    required_role: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending/approved/rejected/executed/failed
    requested_by: Mapped[str] = mapped_column(String(80), default="system")
    decided_by: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    decision_note: Mapped[str] = mapped_column(String(300), default="")
    result: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created: Mapped[datetime] = mapped_column(DateTime, default=_now)
    decided: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class AuditEvent(Base):
    """Append-only, hash-chained audit trail."""
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=_now)
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[str] = mapped_column(String(30), default="")
    entity_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64), default="")
    hash: Mapped[str] = mapped_column(String(64), default="")


class BusEvent(Base):
    """Outbox for business events (published to Amazon EventBridge when enabled)."""
    __tablename__ = "bus_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=_now)
    type: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    delivery: Mapped[str] = mapped_column(String(30), default="local")  # local / eventbridge / eventbridge_failed
    handled: Mapped[bool] = mapped_column(Boolean, default=False)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class StickyNote(Base):
    """Collaborative planning board (ideas, risks, retrospectives)."""
    __tablename__ = "sticky_notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    board: Mapped[str] = mapped_column(String(20), default="ideas")  # ideas / risks / retro
    text: Mapped[str] = mapped_column(String(300))
    color: Mapped[str] = mapped_column(String(10), default="yellow")
    x: Mapped[float] = mapped_column(Float, default=20)
    y: Mapped[float] = mapped_column(Float, default=20)
    author: Mapped[str] = mapped_column(String(80), default="")


class Incident(Base):
    """AI Incident & Reliability Center."""
    __tablename__ = "incidents"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    severity: Mapped[str] = mapped_column(String(10), default="sev3")  # sev1..sev4
    status: Mapped[str] = mapped_column(String(20), default="open")  # open/mitigated/resolved
    deployment_id: Mapped[Optional[int]] = mapped_column(ForeignKey("deployments.id"), nullable=True)
    owner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("employees.id"), nullable=True)
    started: Mapped[datetime] = mapped_column(DateTime)
    timeline: Mapped[list] = mapped_column(JSON, default=list)  # [{ts, note}]
    customer_impact: Mapped[str] = mapped_column(String(300), default="")
    post_actions: Mapped[list] = mapped_column(JSON, default=list)


class PromptVersion(Base):
    """Prompt Registry: versions, owners, test cases, release status."""
    __tablename__ = "prompt_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    version: Mapped[str] = mapped_column(String(20))
    owner_id: Mapped[Optional[int]] = mapped_column(ForeignKey("employees.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft/evaluated/released/retired
    test_cases: Mapped[int] = mapped_column(Integer, default=0)
    pass_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    change_note: Mapped[str] = mapped_column(String(300), default="")


# ------------------------------------------------------------------ People & HR (blueprint domain 4)
class Attendance(Base):
    __tablename__ = "attendance"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    day: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12))  # present / remote / absent / leave
    shift: Mapped[str] = mapped_column(String(12), default="day")  # day / evening / support
    hours: Mapped[float] = mapped_column(Float, default=8)


class OnboardingItem(Base):
    __tablename__ = "onboarding_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    title: Mapped[str] = mapped_column(String(160))
    owner_role: Mapped[str] = mapped_column(String(20))
    due: Mapped[date] = mapped_column(Date)
    done: Mapped[bool] = mapped_column(Boolean, default=False)


class Training(Base):
    __tablename__ = "trainings"
    id: Mapped[int] = mapped_column(primary_key=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"))
    course: Mapped[str] = mapped_column(String(160))
    skill: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(12), default="assigned")  # assigned / in_progress / completed
    due: Mapped[date] = mapped_column(Date)
    completed: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


class Candidate(Base):
    __tablename__ = "candidates"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(80))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    skills: Mapped[dict] = mapped_column(JSON, default=dict)
    stage: Mapped[str] = mapped_column(String(12), default="applied")  # applied/screen/interview/offer/hired/rejected
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    expected_hourly_usd: Mapped[float] = mapped_column(Float, default=20)
    notes: Mapped[str] = mapped_column(Text, default="")


# ------------------------------------------------------------------ Procurement (blueprint domain 1)
class InventoryItem(Base):
    __tablename__ = "inventory_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(40))
    quantity: Mapped[float] = mapped_column(Float, default=0)
    reorder_level: Mapped[float] = mapped_column(Float, default=0)
    unit_cost_usd: Mapped[float] = mapped_column(Float, default=0)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    vendor_id: Mapped[int] = mapped_column(ForeignKey("vendors.id"))
    item_id: Mapped[int] = mapped_column(ForeignKey("inventory_items.id"))
    quantity: Mapped[float] = mapped_column(Float)
    unit_cost_usd: Mapped[float] = mapped_column(Float)
    total_usd: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(12), default="pending")  # pending/approved/received/rejected
    project_id: Mapped[Optional[int]] = mapped_column(ForeignKey("projects.id"), nullable=True)
    requested_by: Mapped[str] = mapped_column(String(80))
    created: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = mapped_column(String(200), default="")


# ------------------------------------------------------------------ Risk, compliance & legal (cross-cutting)
class Risk(Base):
    __tablename__ = "risks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(30))  # delivery / financial / security / compliance / people / vendor
    likelihood: Mapped[int] = mapped_column(Integer)  # 1-5
    impact: Mapped[int] = mapped_column(Integer)  # 1-5
    owner_role: Mapped[str] = mapped_column(String(20))
    mitigation: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="open")  # open / mitigating / closed


class ComplianceTask(Base):
    __tablename__ = "compliance_tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    framework: Mapped[str] = mapped_column(String(40))
    owner_role: Mapped[str] = mapped_column(String(20))
    due: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="open")  # open / done
    evidence: Mapped[str] = mapped_column(String(200), default="")


class Policy(Base):
    __tablename__ = "policies"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    version: Mapped[str] = mapped_column(String(12))
    summary: Mapped[str] = mapped_column(Text, default="")


class PolicyAck(Base):
    __tablename__ = "policy_acks"
    id: Mapped[int] = mapped_column(primary_key=True)
    policy_id: Mapped[int] = mapped_column(ForeignKey("policies.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    day: Mapped[date] = mapped_column(Date)


class Contract(Base):
    __tablename__ = "contracts"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    party: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(12))  # customer / vendor
    start: Mapped[date] = mapped_column(Date)
    end: Mapped[date] = mapped_column(Date)
    value_usd: Mapped[float] = mapped_column(Float, default=0)
    obligations: Mapped[list] = mapped_column(JSON, default=list)  # [{"text", "due", "done"}]


class AccessReview(Base):
    __tablename__ = "access_reviews"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    reviewer: Mapped[str] = mapped_column(String(80))
    day: Mapped[date] = mapped_column(Date)
    outcome: Mapped[str] = mapped_column(String(20))  # confirmed / flagged


# ------------------------------------------------------------------ Strategy (blueprint domain 10)
class Objective(Base):
    __tablename__ = "objectives"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    quarter: Mapped[str] = mapped_column(String(10))
    owner_role: Mapped[str] = mapped_column(String(20))
    key_results: Mapped[list] = mapped_column(JSON, default=list)  # [{"name","metric","target","current","unit"}]
