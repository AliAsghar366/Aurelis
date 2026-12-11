# AURELIS — the intelligent operating system for AI companies

Hackathon MVP built from the *AURELIS Project Blueprint* (founder: Ali Asghar). Demo company: **NUVIO AI** (fictional).
**All data is synthetic** and labelled "DEMO — SYNTHETIC DATA". "AURELIS" is a working name; trademark/domain not verified.

## What works (real, connected flows)
Founder dashboard · CRM opportunities · **Commitment Intelligence** (deterministic accept / conditions / reschedule / decline with
evidence) · approval centre · project creation from an approved opportunity (milestones, tasks, invoice schedule) · skills-based
allocation · Kanban (drag & drop, dependencies) + Gantt · workforce capacity & leave → **absence event → workload review** ·
compute economics (usage × rate) with budget guard · finance/runway · model/eval/deployment views · research pipeline ·
automation studio (natural language → reviewable workflow, dry-run, activation approval) · resilience simulator (read-only) ·
hash-chained audit trail · Ctrl+K palette · AI command bar.
Planned/roadmap only: remaining domains (see blueprint §5, §15), Urdu/voice input, document extraction, prompt registry, PKR display.

## Run
```bash
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
uvicorn backend.app.main:app --port 8000      # auto-seeds data/aurelis.db on first start
open http://localhost:8000
pytest -q                                     # 29 tests: commitment logic, permissions, approval gates, audit, simulator
```
Reset the demo: Administration → Policies → *Reset demo data* (founder) or `python -m backend.app.seed`.

## Demo script (blueprint §8, ~3 min)
1. Persona **Usman Tariq (Growth)** → Customers & CRM → the Meridian Logistics lead → **Commitment check** → *accept with conditions*; tweak assumptions; **Send to Approval Centre**.
2. Persona **Ali Asghar (Founder)** → Approval Centre → read evidence → **Approve**.
3. Persona **Sara Ahmed (Ops)** → CRM → **Create project** → Propose/Confirm allocation → Kanban.
4. Persona **Hira (Finance)** / **Hamza (AI lead)** → project economics, compute, model evals; AI Engineering → Compute purchase → needs approval.
5. Persona **Zain Abbas (HR)** → Workforce → approve Bilal Raza's pending leave → persona **Sara** → Approval Centre shows the capacity review (tasks reassigned on approve). Re-run the Meridian check: recommendation becomes *reschedule*.
6. Founder → Overview and Knowledge & Strategy → run a simulation; Administration → Audit trail (chain verified).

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
Demo role switcher is not authentication (replace with Cognito). SQLite single-node. Template AI provider is rule-based. Currency is USD only.
Estimates (effort, GPU/API usage) are user inputs; recommendations are decision support, not guarantees. Reused code: none; built with FastAPI, SQLAlchemy, Pydantic and vanilla JS.
See `docs/architecture.md`.
