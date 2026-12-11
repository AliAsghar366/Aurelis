# AURELIS architecture

```
Browser SPA (frontend/, vanilla JS, role switcher)
   │  X-Persona header (DEMO only; production = Cognito JWT)
FastAPI (backend/app/api.py) ── RBAC on every route (core.py)
   ├─ services/  capacity · commitment · compute · finance · simulator · twin (digital twin graph + impact)  (deterministic, tested)
   ├─ services/ai.py  template provider | Amazon Bedrock → pydantic validation → policy overlay
   ├─ core.py   audit (SHA-256 hash chain) · approval gates · event bus (outbox)
   └─ actions.py  approval executors + event handlers (only place consequential actions happen)
SQLite (dev) / PostgreSQL-RDS (AURELIS_DB_URL)
Event bus: local in-process  OR  Amazon EventBridge → Lambda → POST /api/internal/events/{id}/process
```

Key rules: AI drafts/explains, code decides numbers; spending, customer messages, commitments, model releases and workflow
activation always create an `Approval`; executors run only after a permitted human approves; every step is audited.

## Schema (tables)
departments, employees, users, leaves · customers, opportunities, messages · projects, milestones, tasks, assignments, time_entries ·
compute_rates, compute_usage, invoices, expenses · datasets, models, model_versions, eval_runs, deployments, support_cases ·
experiments, vendors, campaigns, knowledge, workflows, sticky_notes, incidents, prompt_versions · approvals, audit_events, bus_events, settings. See `backend/app/models.py`.
