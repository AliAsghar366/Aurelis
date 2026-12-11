"""Single source of truth for the AURELIS feature catalogue and AWS architecture map.

Served at /api/features and rendered by the Features page. Status values:
  live      - implemented and covered by tests in this repository
  aws-ready - code path exists and switches on with AURELIS_AWS_ENABLED=1 (not exercised in CI)
  roadmap   - designed, not implemented
"""
import os

from .core import aws_enabled

STATUSES = ("live", "aws-ready", "roadmap")

FEATURES = [
    {"key": "command", "name": "Founder Command Center", "icon": "layout-dashboard", "route": "overview", "perm": "view.overview", "status": "live",
     "points": ["Startup Health Index with fixed, published weights", "Revenue, burn, runway and utilisation from stored records", "Risk & alert feed with source on hover"]},
    {"key": "twin", "name": "Digital Twin", "icon": "network", "route": "twin", "perm": "view.twin", "status": "live",
     "points": ["Business Execution Graph: customers → opportunities → projects → people → skills → deployments → models", "Two-hop typed impact traversal from any node", "One-click what-if (person away, customer lost, project slips) on a rolled-back copy"]},
    {"key": "commitment", "name": "Commitment Intelligence", "icon": "target", "route": "crm", "perm": "view.crm", "status": "live",
     "points": ["Rules R1–R5: skills capacity, margin, compute, dates, concentration", "Accept · accept with conditions · reschedule · decline", "Re-evaluates automatically when leave is approved"]},
    {"key": "approvals", "name": "Approval Centre", "icon": "badge-check", "route": "approvals", "perm": None, "status": "live",
     "points": ["Role-gated decisions for commitments, spend, customer messages, releases, workflows", "Executors run only after approval", "Every decision lands in the hash-chained audit trail"]},
    {"key": "projects", "name": "Projects & Tasks", "icon": "kanban", "route": "projects", "perm": "view.projects", "status": "live",
     "points": ["Gantt timeline with today marker", "2-week sprint plan with progress", "Drag-and-drop Kanban", "Skill-aware allocation proposals with confirm step"]},
    {"key": "workforce", "name": "Workforce & Capacity", "icon": "users", "route": "workforce", "perm": "view.workforce", "status": "live",
     "points": ["Weekly utilisation from hours, leave and assignments", "Leave requests with automatic capacity review", "Weekly timesheets with validated time logging", "Skill supply vs demand by week"]},
    {"key": "ai", "name": "AI Engineering", "icon": "cpu", "route": "ai", "perm": "view.ai", "status": "live",
     "points": ["Model registry, versions and eval gates", "Deployments with SLA tracking", "Compute Budget Guard (alerts only, never spends)", "Compute cost per customer vs. revenue", "Incidents and prompt versioning with promotion rules"]},
    {"key": "research", "name": "Research Lab", "icon": "flask-conical", "route": "research", "perm": "view.research", "status": "live",
     "points": ["Hypothesis → handoff pipeline", "Reproducibility evidence required before review"]},
    {"key": "crm", "name": "Customers & CRM", "icon": "handshake", "route": "crm", "perm": "view.crm", "status": "live",
     "points": ["Pipeline with stage probabilities", "AI-drafted plans and quotes (labelled, never auto-sent)", "Customer 360 with projects, deployments and SLA"]},
    {"key": "finance", "name": "Finance & Investor Readiness", "icon": "wallet", "route": "finance", "perm": "view.finance", "status": "live",
     "points": ["Run-rate, runway and project economics", "Investor snapshot marking every figure verified / estimated / missing", "Growth from complete months only", "Invoice inbox: rule-based extraction to a reviewed draft — nothing saved until a person confirms", "Display any amount in PKR or USD with an admin-set rate"]},
    {"key": "growth", "name": "Growth & Marketing", "icon": "trending-up", "route": "growth", "perm": "view.growth", "status": "live",
     "points": ["Funnel by stage and value", "Campaign ROI", "Revenue concentration risk"]},
    {"key": "ops", "name": "Operations & Vendors", "icon": "truck", "route": "ops", "perm": "view.ops", "status": "live",
     "points": ["Vendor contracts with renewal flags", "Operational checklist", "Inventory with reorder levels and low-stock flags", "Purchase orders gated by Finance approval; receiving updates stock and books the expense"]},
    {"key": "automation", "name": "Automation Studio", "icon": "workflow", "route": "automation", "perm": "view.automation", "status": "live",
     "points": ["Plain-English → workflow compiler", "Edit steps before saving (policy re-gates on save)", "Dry-run preview before activation", "Customer-facing and spend steps always gated"]},
    {"key": "strategy", "name": "Knowledge & Strategy", "icon": "lightbulb", "route": "strategy", "perm": "view.knowledge", "status": "live",
     "points": ["Strategic objectives with key results — live ones computed from stored records", "Policy library with per-person acknowledgements", "Resilience simulator (read-only)", "Shared planning board with sticky notes", "Organisational memory search"]},
    {"key": "hr", "name": "People & HR", "icon": "user-plus", "route": "hr", "perm": "view.hr", "status": "live",
     "points": ["Attendance and shift coverage with gaps flagged", "Onboarding checklists with owners and due dates", "Training plans that raise recorded skill levels on completion", "Hiring pipeline — hire and reject decisions always need founder approval"]},
    {"key": "compliance", "name": "Risk & Compliance", "icon": "shield-alert", "route": "compliance", "perm": "view.compliance", "status": "live",
     "points": ["Risk register with likelihood × impact heat map", "Compliance tasks completed only with evidence", "Contracts with obligations and renewal alerts", "Quarterly access reviews", "Data-retention dry run (no automatic deletion)"]},
    {"key": "governance", "name": "Administration & Governance", "icon": "shield-check", "route": "admin", "perm": "view.admin", "status": "live",
     "points": ["Backend-enforced RBAC for 8 roles", "SHA-256 hash-chained audit with one-click verification", "Autonomy modes and policy settings", "Event bus inspector"]},
    {"key": "assistant", "name": "AURELIS Assistant", "icon": "sparkles", "route": "overview", "perm": None, "status": "live",
     "points": ["Command bar for questions and workflow drafts", "Ctrl+K palette searching every record", "Provider-agnostic: template engine locally, Amazon Bedrock in AWS mode"]},
    {"key": "sso", "name": "Sign-in & accounts", "icon": "lock", "route": None, "perm": None, "status": "roadmap",
     "points": ["Email and password accounts in Amazon Cognito with verification codes", "Demo accounts stay available from the home page"]},
    {"key": "workspaces", "name": "Multi-team workspaces", "icon": "network", "route": "teams", "perm": "view.workforce", "status": "live",
     "points": ["Business units and client teams that own people and projects", "Workspace filter on Projects and Workforce", "Per-team headcount, utilisation and contract value", "Assignments by Founder and Operations only, audited"]},
    {"key": "integrations", "name": "External integrations", "icon": "workflow", "route": "integrations", "perm": "view.admin", "status": "live",
     "points": ["Accounting, HRIS, Git and ticketing webhook connectors", "Per-connector token shown once, stored as a hash, rotatable and pausable", "Every event lands on the event bus and in the audit trail", "A paid-invoice event from accounting marks the matching invoice paid"]},
]

AWS_SERVICES = [
    {"key": "eventbridge", "name": "Amazon EventBridge", "role": "Business event bus (outbox → bus)", "status": "aws-ready"},
    {"key": "lambda", "name": "AWS Lambda", "role": "Capacity & commitment re-evaluation on events", "status": "aws-ready"},
    {"key": "machine-learning", "name": "Amazon Bedrock", "role": "Plans, workflow compilation, assessment narration", "status": "aws-ready"},
    {"key": "rds", "name": "Amazon RDS (PostgreSQL)", "role": "System of record (password in Secrets Manager)", "status": "aws-ready"},
    {"key": "s3", "name": "Amazon S3", "role": "Signed audit-trail exports", "status": "aws-ready"},
    {"key": "cognito", "name": "Amazon Cognito", "role": "Email sign-in with verification codes", "status": "aws-ready"},
    {"key": "cloudwatch", "name": "Amazon CloudWatch", "role": "Event dashboard, logs, failed-event alarm", "status": "aws-ready"},
    {"key": "sqs", "name": "Amazon SQS", "role": "Dead-letter queue for failed events", "status": "aws-ready"},
    {"key": "dynamodb", "name": "Amazon DynamoDB", "role": "Idempotency keys for event handlers", "status": "aws-ready"},
]

# A service shows as live when the setting that connects it is present (set by the AWS stack outputs).
_LIVE_WHEN = {
    "eventbridge": ("AURELIS_EVENT_BUS",), "lambda": ("AURELIS_EVENT_BUS",), "machine-learning": ("AURELIS_BEDROCK_MODEL",),
    "rds": ("AURELIS_DB_HOST",), "s3": ("AURELIS_EXPORT_BUCKET",), "cloudwatch": ("AURELIS_AWS_STACK",), "cognito": ("AURELIS_COGNITO_CLIENT_ID",),
    "sqs": ("AURELIS_AWS_STACK",), "dynamodb": ("AURELIS_AWS_STACK",),
}


def _aws_services() -> list:
    on = aws_enabled()
    out = []
    for svc in AWS_SERVICES:
        need = _LIVE_WHEN.get(svc["key"])
        live = on and need and all(os.environ.get(v) for v in need)
        out.append({**svc, "status": "live" if live else svc["status"]})
    return out


EVENT_FLOW = ["eventbridge", "lambda", "machine-learning", "rds"]


def catalogue() -> dict:
    live_aws = aws_enabled()
    feats = [{**f, "status": "live"} if f["key"] == "sso" and os.environ.get("AURELIS_COGNITO_CLIENT_ID") else f for f in FEATURES]
    return {"features": feats, "aws": _aws_services(), "flow": EVENT_FLOW, "aws_enabled": live_aws,
            "counts": {s: sum(1 for f in feats if f["status"] == s) for s in STATUSES}}
