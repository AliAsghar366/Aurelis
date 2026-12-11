# AURELIS — the intelligent operating system for AI companies

**Solution by Logan's Legion**

| Role | Name |
|---|---|
| Tech Lead | Ali Asghar |
| Non-Tech Lead | Hammad Ahmed |

Hackathon MVP built from the *AURELIS Project Blueprint* (founder: Ali Asghar). Demo company: **NUVIO AI** (fictional).
The seeded workspace (people, customers, projects, finances) is fictional sample data created for the hackathon; the UI shows it without
"demo" labels for a clean presentation, and this note is the disclosure. "AURELIS" is a working name; trademark/domain not verified.

![Command Center](docs/screenshot-overview.png)

Full feature catalogue: **[docs/FEATURES.md](docs/FEATURES.md)** (also in-app under *Platform → Features & AWS Architecture*).

![Digital Twin](docs/screenshot-digital-twin.png)

## What works (real, connected flows)
**Digital Twin** — the Business Execution Graph (blueprint §4.1) rendered live from stored records: skills → people → projects →
customers → pipeline/deployments → models, coloured by health, edge thickness = committed hours. Click any node for a deterministic
impact trace (who and what depends on it, revenue exposed, in-house cover) and run a read-only what-if (§4.5) straight from the node.
Founder dashboard · CRM opportunities · **Commitment Intelligence** (deterministic accept / conditions / reschedule / decline with
evidence) · approval centre · project creation from an approved opportunity (milestones, tasks, invoice schedule) · skills-based
allocation · Kanban (drag & drop, dependencies) + Gantt · workforce capacity & leave → **absence event → workload review** ·
compute economics (usage × rate) with budget guard · finance/runway · model/eval/deployment views · research pipeline ·
automation studio (natural language → reviewable workflow, dry-run, activation approval) · resilience simulator (read-only) ·
hash-chained audit trail · Ctrl+K palette · AI command bar · sticky-note planning board (ideas / risks / retro) ·
Investor Readiness Center (verified / estimated / missing flags) · AI Incident & Reliability Center · Prompt Registry with a release gate ·
**People & HR** (attendance & shifts, onboarding, training → skill levels, hiring with founder approval) · **procurement & inventory**
(POs approved by Finance, receiving updates stock + expenses) · **Risk & Compliance** (risk heat map, evidence-backed tasks, contracts &
obligations, access reviews, retention dry run) · strategic objectives with live key results · policy acknowledgements ·
invoice inbox (extraction → reviewed draft) · PKR/USD display toggle.
UI: **AWS glass theme** — white canvas with soft orange/blue light, frosted-glass sidebar, tabs and status markers, blue glass cards, squid-ink (#232F3E) top bar with an orange smile accent, Manrope typeface, Lucide icons, unDraw illustrations on every page and official AWS architecture icons (credits in `frontend/assets/CREDITS.md`).
Multi-team workspaces and inbound integration connectors (accounting, HRIS, Git, ticketing) are built. Urdu/voice input is out of scope.

### Approvals, delivery and AI
![Approval Centre](docs/screenshot-approvals.png)
![Commitment check](docs/screenshot-commitment.png)
![Project board](docs/screenshot-project.png)
![AI Engineering](docs/screenshot-ai.png)

### People, risk, teams and integrations
![Hiring pipeline](docs/screenshot-hiring.png)
![Risk & Compliance](docs/screenshot-compliance.png)
![Teams](docs/screenshot-teams.png)
![Integrations](docs/screenshot-integrations.png)

Guided video for every module: **[docs/videos](docs/videos/README.md)**.

## Run
```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
uvicorn backend.app.main:app --port 8000      # auto-seeds data/aurelis.db on first start
open http://localhost:8000
pytest -q                                     # 63 tests: commitment logic, permissions, approval gates, audit, simulator, twin, sprints, timesheets, HR, procurement, compliance, invoices, features
scripts/e2e.sh [shots/]                       # browser smoke: 8 roles × every page & tab in Chromium, fails on any console/HTTP error
```
Reset the workspace: Administration → Policies → *Reset workspace* (founder) or `python -m backend.app.seed`.

## Demo script (blueprint §8, ~3 min)
1. Persona **Usman Tariq (Growth)** → Customers & CRM → the Meridian Logistics lead → **Commitment check** → *accept with conditions*; tweak assumptions; **Send to Approval Centre**.
2. Persona **Ali Asghar (Founder)** → Approval Centre → read evidence → **Approve**.
3. Persona **Sara Ahmed (Ops)** → CRM → **Create project** → Propose/Confirm allocation → Kanban.
4. Persona **Hira (Finance)** / **Hamza (AI lead)** → project economics, compute, model evals; AI Engineering → Compute purchase → needs approval.
5. Persona **Zain Abbas (HR)** → Workforce → approve Bilal Raza's pending leave → persona **Sara** → Approval Centre shows the capacity review (tasks reassigned on approve). Re-run the Meridian check: recommendation becomes *reschedule*.
6. Founder → **Digital Twin** → click Bilal Raza → see the two projects and customers that depend on him, in-house cover, and run the what-if (uncovered hours, billing at risk).
7. Founder → Overview; Administration → Audit trail (chain verified).

![Features & AWS architecture](docs/screenshot-aws-architecture.png)

## Configuration
| Variable | Purpose |
|---|---|
| `AURELIS_DB_URL` | SQLAlchemy URL (default SQLite; use PostgreSQL/RDS in production) |
| `AURELIS_TODAY` | fixed clock (tests/demo) |
| `AURELIS_AWS_ENABLED=1` | use AWS: EventBridge publish + Bedrock |
| `AURELIS_BEDROCK_MODEL` | Bedrock model id for plan/workflow drafting (output is schema-validated; falls back to templates) |
| `AURELIS_EVENT_BUS`, `AWS_REGION` | EventBridge bus / region |
| `AURELIS_INTERNAL_SECRET` | shared secret for the Lambda callback |
No secrets are in source control.

## AWS services (honest status)
Designed: **EventBridge** (absence event) → **Lambda** (`infra/`) → API callback; **Bedrock** for drafting; RDS/S3/Cognito/CloudWatch for production.
Implemented in code: EventBridge publish with inline fallback, Bedrock converse with validation + fallback, Lambda handler and SAM template.
**Not verified here** (no AWS credentials in the build sandbox): deploy `infra/template.yaml`, set the env vars above and confirm account access, region and pricing before the demo. Without AWS the app runs in local mode and says so in the UI.

## Known limitations
The role switcher is not authentication (replace with Cognito). SQLite single-node. Template AI provider is rule-based. Currency is USD only.
Estimates (effort, GPU/API usage) are user inputs; recommendations are decision support, not guarantees. Reused code: none; built with FastAPI, SQLAlchemy, Pydantic and vanilla JS.
See `docs/architecture.md` and the diagram below. Demo video script: `docs/DEMO_VIDEO_SCRIPT.md`.

![Architecture](docs/architecture.svg)
