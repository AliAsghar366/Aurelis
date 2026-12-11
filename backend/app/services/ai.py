"""Provider-agnostic AI layer. AI drafts and explains; deterministic code decides numbers.

Providers: Amazon Bedrock (when AURELIS_AWS_ENABLED=1 and AURELIS_BEDROCK_MODEL is set) or a
deterministic template provider. All model output is untrusted: parsed and validated against schemas
(pydantic) and clamped before use. Failures fall back to the template provider and are labelled."""
import json
import os
import re
from datetime import timedelta
from typing import Optional
from pydantic import BaseModel, Field, ValidationError, field_validator

from ..core import today


# ------------------------------------------------------------------ schemas
class PlanTask(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    skill: str = Field(min_length=2, max_length=40)
    est_hours: float = Field(gt=0, le=2000)
    milestone: int = Field(ge=0, le=20)


class PlanMilestone(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    week_fraction: float = Field(gt=0, le=1)  # position within the project (1 = delivery)


class ProjectPlan(BaseModel):
    milestones: list[PlanMilestone] = Field(min_length=1, max_length=12)
    tasks: list[PlanTask] = Field(min_length=1, max_length=60)

    @field_validator("tasks")
    @classmethod
    def idx_ok(cls, v, info):
        ms = info.data.get("milestones") or []
        for t in v:
            if t.milestone >= len(ms):
                raise ValueError("task references unknown milestone")
        return v


class WfStep(BaseModel):
    type: str = Field(pattern="^(task|approval|action|notify)$")
    label: str = Field(min_length=2, max_length=200)
    owner_role: Optional[str] = None
    requires_approval: bool = False


class WorkflowDef(BaseModel):
    name: str = Field(min_length=3, max_length=160)
    trigger: str = Field(min_length=3, max_length=200)
    inputs: list[str] = []
    conditions: list[str] = []
    steps: list[WfStep] = Field(min_length=1, max_length=20)
    exceptions: list[str] = []
    audit: list[str] = []


# ------------------------------------------------------------------ providers
def provider_name() -> str:
    if os.environ.get("AURELIS_AWS_ENABLED") == "1" and os.environ.get("AURELIS_BEDROCK_MODEL"):
        return "bedrock:" + os.environ["AURELIS_BEDROCK_MODEL"]
    return "template"


def _bedrock_text(system: str, prompt: str, max_tokens: int) -> str:
    from .. import aws
    resp = aws.client("bedrock-runtime", slow=True).converse(
        modelId=os.environ["AURELIS_BEDROCK_MODEL"], system=[{"text": system}],
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"maxTokens": max_tokens, "temperature": 0.2})
    return resp["output"]["message"]["content"][0]["text"]


def _bedrock_json(system: str, prompt: str) -> dict:
    text = _bedrock_text(system, prompt, 2000)
    match = re.search(r"\{.*\}", text, re.S)
    if not match:
        raise ValueError("model returned no JSON object")
    return json.loads(match.group(0))


# ------------------------------------------------------------------ project plan
PHASES = [("Discovery & data audit", 0.2, 0.15), ("Build & integrate", 0.55, 0.55),
          ("Evaluation & hardening", 0.8, 0.15), ("Deployment & handover", 1.0, 0.15)]
TASK_TEXT = {
    "nlp": ["Review document corpus and define extraction schema", "Build and fine-tune extraction pipeline",
            "Run evaluation suite and error analysis", "Package model and write runbook"],
    "ml": ["Profile data and baseline models", "Train and tune models", "Validate against holdout and drift checks",
           "Register model version and hand over"],
    "backend": ["Define API contract and data flow", "Implement services and integrations", "Load-test and fix defects",
                "Deploy service and configure monitoring"],
    "frontend": ["Wireframe review workflow with customer", "Build review UI", "Usability fixes", "Release UI"],
    "mlops": ["Design deployment architecture", "Build CI/CD and model registry hooks", "Set up monitoring and alerts",
              "Production rollout and SLA setup"],
    "data": ["Inventory and clean source data", "Build ETL and labelling pipeline", "Quality checks", "Document lineage"],
    "pm": ["Kick-off and plan", "Weekly delivery management", "Customer review", "Handover and close-out"],
}


def _template_plan(opp) -> dict:
    ms = [{"name": f"{n}", "week_fraction": f} for n, f, _ in PHASES]
    tasks = []
    for skill, hours in (opp.effort or {}).items():
        used = 0.0
        for i, (_, _, share) in enumerate(PHASES):
            h = round(hours * share, 1) if i < len(PHASES) - 1 else round(hours - used, 1)
            used += h
            text = TASK_TEXT.get(skill, [f"{skill}: phase {j + 1}" for j in range(4)])[i]
            tasks.append({"title": text, "skill": skill, "est_hours": max(h, 0.5), "milestone": i})
    return {"milestones": ms, "tasks": tasks}


def _zero_based(raw: dict) -> dict:
    """Models often number milestones from 1. If the highest index equals the milestone count and none is 0, shift down."""
    ms, ts = raw.get("milestones") or [], raw.get("tasks") or []
    idx = [t.get("milestone") for t in ts if isinstance(t, dict) and isinstance(t.get("milestone"), int)]
    if idx and ms and min(idx) >= 1 and max(idx) == len(ms):
        raw = {**raw, "tasks": [{**t, "milestone": t["milestone"] - 1} if isinstance(t.get("milestone"), int) else t for t in ts]}
    return raw


def draft_plan(opp) -> dict:
    """Returns {'plan': ProjectPlan-dict, 'source': ..., 'warnings': [...]}. Always validated."""
    warnings = []
    prov = provider_name()
    if prov.startswith("bedrock"):
        try:
            raw = _bedrock_json(
                "You are a delivery planner for an AI services company. Reply with ONE JSON object only.",
                "Create a project plan as JSON {milestones:[{name,week_fraction}],tasks:[{title,skill,est_hours,milestone}]}; milestone is the zero-based index into milestones. "
                f"Opportunity: {opp.title}. Requirements: {opp.requirements}. Effort hours by skill (must be respected): {json.dumps(opp.effort)}.")
            plan = ProjectPlan.model_validate(_zero_based(raw)).model_dump()
            # clamp: scale each skill's hours to the budgeted effort (AI is not the source of truth for effort)
            for skill, hours in (opp.effort or {}).items():
                ts = [t for t in plan["tasks"] if t["skill"] == skill]
                tot = sum(t["est_hours"] for t in ts)
                if ts and tot:
                    for t in ts:
                        t["est_hours"] = round(t["est_hours"] * hours / tot, 1)
            return {"plan": plan, "source": prov, "ai_generated": True, "warnings": warnings}
        except (ValidationError, ValueError, Exception) as exc:  # noqa: BLE001 - AI output untrusted
            warnings.append(f"Bedrock output rejected ({type(exc).__name__}); used template plan.")
    plan = ProjectPlan.model_validate(_template_plan(opp)).model_dump()
    return {"plan": plan, "source": "template (no LLM configured)" if not warnings else "template (fallback)",
            "ai_generated": False, "warnings": warnings}


# ------------------------------------------------------------------ workflow compiler
def _template_workflow(text: str) -> dict:
    t = " ".join(text.strip().split())
    sentences = [s.strip() for s in re.split(r"(?<=[.;])\s+|\bthen\b", t, flags=re.I) if s.strip()]
    trigger = "Manual start"
    m = re.search(r"\b(when|whenever|after|once|every)\b(.{3,90}?)(?:,|\bthen\b|\.|$)", t, re.I)
    if m:
        trigger = (m.group(1).capitalize() + m.group(2)).strip()
    conditions = [c.strip(" ,.") for c in re.findall(r"\bif\b([^,.;]+)", t, re.I)]
    conditions += [f"Amount over ${a}" for a in re.findall(r"over \$?([\d,]+)", t, re.I)]
    steps = []
    for s in sentences:
        low = s.lower()
        if re.search(r"approv|sign.?off|authori[sz]e", low):
            role = next((r for r, k in [("founder", "founder|ceo"), ("finance", "financ|budget"), ("ops", "operation|manager"),
                                         ("hr", r"\bhr\b|people")] if re.search(k, low)), "founder")
            steps.append({"type": "approval", "label": s.rstrip("."), "owner_role": role, "requires_approval": True})
        elif re.search(r"notify|email|message|inform|slack|send", low):
            ext = bool(re.search(r"customer|client|quote|quotation", low))
            steps.append({"type": "notify", "label": s.rstrip("."), "owner_role": "ops",
                          "requires_approval": ext})  # customer-facing messages always need approval
        elif re.search(r"creat|assign|schedule|update|review|check|prepare|draft|log|record", low):
            steps.append({"type": "task", "label": s.rstrip("."), "owner_role": "ops", "requires_approval": False})
    if not steps:
        steps = [{"type": "task", "label": t[:180], "owner_role": "ops", "requires_approval": False}]
    if any(re.search(r"pay|spend|purchase|buy|refund|reject|hire", s["label"].lower()) for s in steps):
        for s in steps:
            if re.search(r"pay|spend|purchase|buy|refund|reject|hire", s["label"].lower()):
                s["requires_approval"] = True
    return {"name": (t[:60].rstrip(" ,.") or "Untitled workflow"), "trigger": trigger, "inputs": ["triggering record"],
            "conditions": conditions, "steps": steps,
            "exceptions": ["If any step fails, stop, record the error and notify the owner role."],
            "audit": ["Record trigger, inputs, each step result and approver."]}


ROLE_WORDS = {"founder": "founder", "ceo": "founder", "ops": "ops", "operations": "ops", "operation": "ops", "ai_lead": "ai_lead", "ai lead": "ai_lead",
              "engineering": "ai_lead", "researcher": "researcher", "research": "researcher", "hr": "hr", "people": "hr", "finance": "finance",
              "accounting": "finance", "growth": "growth", "sales": "growth", "marketing": "growth", "cs": "cs", "customer": "cs", "support": "cs"}


def _as_text(v) -> str:
    if isinstance(v, dict):
        return "; ".join(f"{k}: {_as_text(x)}" for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return ", ".join(_as_text(x) for x in v)
    return str(v)


def _as_list(v) -> list:
    if v is None or v == "":
        return []
    if isinstance(v, dict):
        return [f"{k}: {_as_text(x)}" for k, x in v.items()]
    if not isinstance(v, list):
        v = [v]
    out = []
    for x in v:
        if isinstance(x, dict):  # prefer a name/description over a dump of every field
            out.append(_as_text(x.get("name") or x.get("description") or x))
        else:
            out.append(str(x))
    return out[:20]


def _role(v) -> Optional[str]:
    t = str(v or "").strip().lower().replace("-", " ")
    for word, role in ROLE_WORDS.items():
        if t == word or word in t.split() or (len(word) > 3 and word in t):
            return role
    return None


def _coerce_workflow(raw: dict) -> dict:
    """Language models vary in shape (objects where text is expected, free-form role names). Normalise, then validate strictly."""
    steps = []
    for st in raw.get("steps") or []:
        if not isinstance(st, dict):
            continue
        kind = str(st.get("type", "task")).lower()
        steps.append({"type": kind if kind in ("task", "approval", "action", "notify") else "task",
                      "label": _as_text(st.get("label") or st.get("name") or st.get("description") or "Step")[:200],
                      "owner_role": _role(st.get("owner_role") or st.get("owner")), "requires_approval": bool(st.get("requires_approval", False))})
    return {"name": _as_text(raw.get("name", ""))[:160], "trigger": _as_text(raw.get("trigger", ""))[:200], "inputs": _as_list(raw.get("inputs")),
            "conditions": _as_list(raw.get("conditions")), "steps": steps, "exceptions": _as_list(raw.get("exceptions")), "audit": _as_list(raw.get("audit"))}


def compile_workflow(text: str) -> dict:
    warnings = []
    prov = provider_name()
    if prov.startswith("bedrock"):
        try:
            raw = _bedrock_json("Convert business process descriptions into workflow JSON. Reply with ONE JSON object only, no commentary.",
                                "Use exactly this shape: {\"name\": text, \"trigger\": text, \"inputs\": [text], \"conditions\": [text], "
                                "\"steps\": [{\"type\": \"task\"|\"approval\"|\"action\"|\"notify\", \"label\": text, "
                                "\"owner_role\": \"founder\"|\"ops\"|\"ai_lead\"|\"researcher\"|\"hr\"|\"finance\"|\"growth\"|\"cs\", \"requires_approval\": true|false}], "
                                f"\"exceptions\": [text], \"audit\": [text]}}. Every value is plain text, never an object. Process: {text}")
            wf = WorkflowDef.model_validate(_coerce_workflow(raw)).model_dump()
            return {"definition": _enforce_gates(wf), "source": prov, "ai_generated": True, "warnings": warnings}
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"Bedrock output rejected ({type(exc).__name__}); used template compiler.")
    wf = WorkflowDef.model_validate(_template_workflow(text)).model_dump()
    return {"definition": _enforce_gates(wf), "source": "template (no LLM configured)" if not warnings else "template (fallback)",
            "ai_generated": False, "warnings": warnings}


def _enforce_gates(wf: dict) -> dict:
    """Policy overlay: external/customer-facing or spending steps can never be marked approval-free."""
    for s in wf["steps"]:
        if s["type"] == "notify" and re.search(r"customer|client|quote|quotation", s["label"], re.I):
            s["requires_approval"] = True
        if s["type"] == "action" and re.search(r"pay|spend|purchase|buy|refund|deploy|publish|reject", s["label"], re.I):
            s["requires_approval"] = True
    return wf


def test_workflow(defn: dict) -> dict:
    """Dry-run: walks the steps with a sample record; nothing executes. Gate check is deterministic."""
    results, blocked = [], 0
    for i, s in enumerate(defn["steps"], 1):
        gated = s.get("requires_approval") or s["type"] == "approval"
        blocked += 1 if gated else 0
        results.append({"step": i, "type": s["type"], "label": s["label"],
                        "outcome": "would pause for human approval" if gated else "would run automatically (low risk)"})
    return {"dry_run": True, "steps": results, "approval_gates": blocked,
            "passed": all(r["label"] for r in results), "note": "Dry run only; no records were changed."}


# ------------------------------------------------------------------ narration
def narrate_assessment(a: dict, opp_title: str) -> str:
    """Readable summary built from the deterministic result (template; Bedrock may rephrase but numbers stay)."""
    f = a.get("financials") or {}
    rec = a["recommendation"].replace("_", " ")
    lines = [f"Recommendation for '{opp_title}': {rec.upper()}."]
    lines += a["reasons"]
    if f:
        lines.append(f"Projected margin {f['margin_pct']}% on ${f['contract_value_usd']:,.0f} (cost ${f['total_cost_usd']:,.0f}, of which compute ${f['compute_usd']:,.0f}).")
    for c in a.get("conditions", []):
        lines.append("Condition: " + c)
    if a.get("suggested_date"):
        lines.append(f"Suggested delivery date: {a['suggested_date']}.")
    lines.append("Rules applied: " + ", ".join(a.get("rule_ids", [])) + ". Estimates are based on stored records; a person makes the final decision.")
    return " ".join(lines)


_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> set:
    return {n.replace(",", "").rstrip(".") for n in _NUM.findall(text)}


def narrate_assessment_ai(a: dict, opp_title: str) -> tuple[str, str]:
    """Bedrock rewrites the template summary in plain business language. Guard: every number in the AI text
    must already appear in the deterministic summary, otherwise the template is used."""
    base = narrate_assessment(a, opp_title)
    if provider_name() == "template":
        return base, "template summary of deterministic result"
    try:
        text = _bedrock_text(
            "You rewrite delivery-risk assessments for a founder. Keep every figure exactly as given, add no new "
            "numbers, dates or facts, keep the recommendation unchanged. 3-5 short sentences, no markdown.",
            base, 400).strip()
        if text and _numbers(text) <= _numbers(base):
            return text, provider_name() + " (numbers checked against deterministic result)"
    except Exception:
        pass
    return base, "template summary of deterministic result"


def draft_quote(customer_name: str, opp, assessment: Optional[dict]) -> dict:
    cond = ""
    if assessment and assessment.get("conditions"):
        cond = "\n\nAssumptions and conditions:\n- " + "\n- ".join(assessment["conditions"])
    date_ = (assessment or {}).get("suggested_date") or opp.target_date
    return {"subject": f"Proposal: {opp.title}",
            "body": (f"Dear {customer_name} team,\n\nThank you for the opportunity. We propose to deliver '{opp.title}' "
                     f"for ${opp.value_usd:,.0f} with target completion {date_}.{cond}\n\n"
                     "This is a draft prepared by AURELIS and has not been sent.\n\nRegards,\nNUVIO AI")}
