# AURELIS — feature catalogue

Status: **Live** = implemented and covered by tests in this repo · **AWS-ready** = code path exists, switches on with
`AURELIS_AWS_ENABLED=1`, not exercised in CI · **Roadmap** = designed, not built.
The same catalogue is served by `GET /api/features` (`backend/app/features.py`) and rendered in-app on *Features & AWS Architecture*.

| # | Feature | Status | What it does | Where |
|---|---------|--------|--------------|-------|
| 1 | Founder Command Center | Live | Startup Health Index (fixed, visible weights), revenue, burn, runway, utilisation, pipeline, risk feed; every KPI shows its source on hover | Command → Founder Command Center |
| 2 | Digital Twin | Live | Business Execution Graph of skills → people → projects → customers → pipeline/deployments → models, coloured by health; click a node for a 2-hop impact trace and a one-click read-only what-if | Command → Digital Twin |
| 3 | Commitment Intelligence | Live | Rules R1–R5 (skill capacity, margin, compute, dates, concentration) → accept / accept with conditions / reschedule / decline, with evidence and editable assumptions | Customers & CRM → Commitment check |
| 4 | Approval Centre | Live | Role-gated decisions (commitment, capacity review, spend, customer message, model release, workflow activation); executors run only after approval | Command → Approval Centre |
| 5 | Business Intelligence | Live | Revenue by month, customer and project economics | Command → Business Intelligence |
| 6 | Projects & Tasks | Live | Project creation from an approved opportunity, Gantt with today marker, 2-week sprint plan, drag-and-drop Kanban with dependencies, skill-aware allocation with confirm step | Delivery → Projects & Tasks |
| 7 | Workforce & Capacity | Live | Weekly utilisation from hours, approved leave and confirmed assignments; leave approval emits an absence event → automatic capacity review; weekly timesheets with validated logging (≤12 h/entry, ≤16 h/day, no future days) | Delivery → Workforce |
| 8 | Operations & Vendors | Live | Vendor contracts with renewal flags, operational checklist; inventory with reorder levels; purchase orders approved by Finance — receiving updates stock and books the expense | Delivery → Operations & Vendors |
| 9 | AI Engineering | Live | Model registry, versions, eval gates, deployments & SLA, datasets with lineage, Compute Budget Guard (alerts only), compute cost per customer vs. revenue | AI → AI Engineering |
| 10 | Incidents & Prompt Registry | Live | Incident timelines with status updates; prompt versions promoted only with ≥10 test cases and ≥90 % pass rate | AI → AI Engineering → Incidents & prompts |
| 11 | Research Lab | Live | Hypothesis → experiment → finding → prototype → review → handoff, reproducibility required before review | AI → Research Lab |
| 12 | Customers & CRM | Live | Pipeline, AI-drafted plans and quotes (labelled as AI drafts, never auto-sent), Customer 360 | Business → Customers & CRM |
| 13 | Finance & Investor Readiness | Live | Run-rate, runway, project economics, expenses; investor snapshot marking every figure verified / estimated / missing; growth from complete months only; invoice inbox (rule-based extraction → reviewed draft → expense; nothing saved without a person); PKR/USD display toggle with an admin-set rate | Business → Finance |
| 14 | Growth & Marketing | Live | Funnel by stage and value, campaign ROI, revenue concentration | Business → Growth & Marketing |
| 15 | Automation Studio | Live | Plain English → reviewable, editable workflow, dry-run preview, activation via approval; customer-facing and spend steps always gated | Intelligence → Automation Studio |
| 16 | Knowledge & Strategy | Live | Strategic objectives with key results (live KRs computed from records), policy library with acknowledgements, resilience simulator (read-only, rolled back), shared sticky-note planning board, organisational memory search | Intelligence → Knowledge & Strategy |
| 17a | People & HR | Live | Attendance and shift coverage, onboarding checklists, training plans that raise recorded skill levels, hiring pipeline — hire/reject always needs founder approval | Delivery → People & HR |
| 17b | Risk & Compliance | Live | Risk register with heat map, evidence-backed compliance tasks, contracts and obligations with renewal alerts, access reviews, data-retention dry run | Intelligence → Risk & Compliance |
| 17 | Administration & Governance | Live | Backend RBAC for 8 roles, SHA-256 hash-chained audit with verification, autonomy modes, policy settings, event-bus inspector | Intelligence → Administration |
| 18 | AURELIS Assistant | Live | Command bar (questions, workflow drafts), Ctrl+K palette across all records; template provider locally, Amazon Bedrock in AWS mode | Top bar |
| 19 | Single sign-on | Roadmap | Amazon Cognito replacing the role switcher | — |
| 20 | Multi-team workspaces | Live | Business units and client teams own people and projects; workspace filter on Projects and Workforce | Teams page |
| 21 | External integrations | Live | Token-authenticated webhook connectors (accounting, HRIS, Git, ticketing) feeding the event bus and audit trail | Integrations page |

## AWS architecture

| Service | Role in AURELIS | Status |
|---------|-----------------|--------|
| Amazon EventBridge | Business event bus (outbox → bus) | AWS-ready |
| AWS Lambda | Re-evaluates capacity/commitments on events, calls back `/api/internal/events/{id}/process` | AWS-ready (`infra/`) |
| Amazon Bedrock | Drafting, summaries, workflow compilation (validated output, approval gates enforced) | AWS-ready |
| Amazon RDS (PostgreSQL) | System of record via `AURELIS_DB_URL` | AWS-ready |
| Amazon S3 | Datasets, model artefacts, exports | Roadmap |
| Amazon Cognito | Identity & SSO | Roadmap |
| Amazon CloudWatch | Logs, SLA metrics, alarms | Roadmap |
| Amazon SQS | Dead-letter queue for failed events | Roadmap |
| Amazon DynamoDB | Idempotency keys for event handlers | Roadmap |

Nothing in this repository has been deployed to an AWS account; see README → *AWS services (honest status)*.

## Measured impact
The Features page shows live measurements from `GET /api/impact`: time of a fresh commitment check, actions held for human approval, % of active tasks with an owner and date, and audit events recorded.

## Quality gates
* `pytest -q` — 49 API/engine tests (commitment rules, RBAC, approvals, audit chain, simulator, twin, feature catalogue, asset integrity, clean output).
* `scripts/e2e.sh` — real Chromium walks every page and tab for all 8 roles and fails on any console error, HTTP error, missing hero or demo label.
