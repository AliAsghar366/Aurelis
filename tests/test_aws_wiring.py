"""AWS wiring: tested with stubbed AWS clients (no network, no credentials)."""
from backend.app import aws
from backend.app.services import ai


class FakeS3:
    def __init__(self):
        self.put = []

    def put_object(self, **kw):
        self.put.append(kw)

    def generate_presigned_url(self, op, Params, ExpiresIn):
        return f"https://example.invalid/{Params['Key']}?exp={ExpiresIn}"


def test_export_refused_when_not_connected(as_):
    assert as_("founder", "POST", "/api/admin/export").status_code == 409
    assert as_("founder", "GET", "/api/meta").json()["s3_export"] is False


def test_export_writes_encrypted_audit_to_s3(as_, monkeypatch):
    fake = FakeS3()
    monkeypatch.setenv("AURELIS_AWS_ENABLED", "1")
    monkeypatch.setenv("AURELIS_EXPORT_BUCKET", "aurelis-exports-test")
    monkeypatch.setattr(aws, "client", lambda name, slow=False: fake)
    assert as_("cs", "POST", "/api/admin/export").status_code == 403  # admin permission required
    r = as_("founder", "POST", "/api/admin/export")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["events"] > 0 and out["key"].startswith("audit/") and "exp=900" in out["url"]
    assert fake.put[0]["ServerSideEncryption"] == "AES256" and fake.put[0]["Bucket"] == "aurelis-exports-test"
    log = as_("founder", "GET", "/api/audit?limit=5").json()
    assert log[0]["action"] == "audit.exported"
    assert as_("founder", "GET", "/api/audit/verify").json()["valid"]


def test_bedrock_narration_keeps_numbers(monkeypatch):
    a = {"recommendation": "accept_with_conditions", "reasons": ["Team load reaches 92% in week 3."],
         "financials": {"margin_pct": 31.5, "contract_value_usd": 48000, "total_cost_usd": 32880, "compute_usd": 4200},
         "conditions": ["Move start by 1 week"], "suggested_date": "2027-03-01", "rule_ids": ["R1", "R4"]}
    monkeypatch.setenv("AURELIS_AWS_ENABLED", "1")
    monkeypatch.setenv("AURELIS_BEDROCK_MODEL", "test-model")
    monkeypatch.setattr(ai, "_bedrock_text", lambda *a_, **k: "Accept with conditions: margin is 31.5% on $48,000.")
    text, src = ai.narrate_assessment_ai(a, "OCR pilot")
    assert text.startswith("Accept") and src.startswith("bedrock:test-model")
    # an invented figure is rejected and the deterministic summary is used instead
    monkeypatch.setattr(ai, "_bedrock_text", lambda *a_, **k: "Margin is 45% on $48,000.")
    text, src = ai.narrate_assessment_ai(a, "OCR pilot")
    assert src.startswith("template") and "31.5%" in text
    # Bedrock unavailable -> template
    def boom(*a_, **k):
        raise RuntimeError("no access")
    monkeypatch.setattr(ai, "_bedrock_text", boom)
    assert ai.narrate_assessment_ai(a, "OCR pilot")[1].startswith("template")


def test_services_show_live_when_connected(as_, monkeypatch):
    before = {s["key"]: s["status"] for s in as_("founder", "GET", "/api/features").json()["aws"]}
    assert before["s3"] == "aws-ready" and before["cognito"] == "roadmap"
    for k, v in {"AURELIS_AWS_ENABLED": "1", "AURELIS_EVENT_BUS": "b", "AURELIS_BEDROCK_MODEL": "m",
                 "AURELIS_DB_HOST": "h", "AURELIS_EXPORT_BUCKET": "x", "AURELIS_AWS_STACK": "s"}.items():
        monkeypatch.setenv(k, v)
    after = {s["key"]: s["status"] for s in as_("founder", "GET", "/api/features").json()["aws"]}
    assert all(v == "live" for k, v in after.items() if k != "cognito") and after["cognito"] == "roadmap"


def test_internal_callback_uses_constant_time_secret(client, monkeypatch):
    monkeypatch.setenv("AURELIS_INTERNAL_SECRET", "s3cr3t-value")
    assert client.post("/api/internal/events/1/process").status_code == 403
    assert client.post("/api/internal/events/1/process", headers={"X-Aurelis-Secret": "wrong"}).status_code == 403


def test_vercel_token_is_exchanged_for_role(monkeypatch):
    calls = {}

    class FakeSTS:
        def assume_role_with_web_identity(self, **kw):
            calls.update(kw)
            import datetime as dt
            return {"Credentials": {"AccessKeyId": "AKIATEST", "SecretAccessKey": "x", "SessionToken": "t",
                                    "Expiration": dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)}}
    monkeypatch.setenv("AURELIS_AWS_ROLE_ARN", "arn:aws:iam::123456789012:role/aurelis-vercel")
    monkeypatch.setattr(aws.boto3, "client", lambda *a, **k: FakeSTS())
    monkeypatch.setitem(aws._session, "s", None)
    aws.set_request_token("header.payload.sig")
    s = aws.session()
    assert calls["WebIdentityToken"] == "header.payload.sig" and calls["RoleArn"].endswith("role/aurelis-vercel")
    assert s.get_credentials().access_key == "AKIATEST"
    assert aws.session() is s  # cached until near expiry
    monkeypatch.setitem(aws._session, "s", None)


def test_signup_creates_limited_member(client, as_):
    r = client.post("/api/signup", json={"name": "  Sara   Khan ", "email": "Sara@Example.com", "company": "Acme", "role": "growth"})
    assert r.status_code == 201, r.text
    u = r.json()
    assert u["name"] == "Sara Khan" and u["role"] == "growth" and u["id"] > 8
    me = client.get("/api/me", headers={"X-Persona": str(u["id"])})
    assert me.status_code == 200
    assert client.get("/api/admin/permissions", headers={"X-Persona": str(u["id"])}).status_code == 403  # role limits hold
    log = as_("founder", "GET", "/api/audit?limit=3").json()
    assert log[0]["action"] == "account.signed_up" and log[0]["detail"]["email"] == "sara@example.com"
    assert as_("founder", "GET", "/api/audit/verify").json()["valid"]


def test_signup_rejects_founder_and_bad_input(client):
    base = {"name": "Eve", "email": "eve@example.com", "company": ""}
    assert client.post("/api/signup", json={**base, "role": "founder"}).status_code == 422
    assert client.post("/api/signup", json={**base, "role": "nope"}).status_code == 422
    assert client.post("/api/signup", json={**base, "email": "not-an-email", "role": "hr"}).status_code == 422
    assert client.post("/api/signup", json={**base, "name": "E", "role": "hr"}).status_code == 422
    assert len(client.get("/api/signup/roles").json()) == 7


def test_bedrock_only_mode_keeps_events_in_process(as_, monkeypatch):
    from backend.app import core
    monkeypatch.setenv("AURELIS_AWS_ENABLED", "1")
    monkeypatch.setenv("AURELIS_BEDROCK_MODEL", "apac.amazon.nova-lite-v1:0")
    monkeypatch.delenv("AURELIS_EVENT_BUS", raising=False)
    monkeypatch.setattr(core, "_publish_eventbridge", lambda ev: (_ for _ in ()).throw(AssertionError("EventBridge must not be called")))
    meta = as_("founder", "GET", "/api/meta").json()
    assert meta["ai_provider"].startswith("bedrock:apac.amazon.nova-lite")
    status = {s["key"]: s["status"] for s in as_("founder", "GET", "/api/features").json()["aws"]}
    assert status["machine-learning"] == "live" and status["eventbridge"] != "live" and status["s3"] != "live"
    r = as_("ops", "POST", "/api/ai/command", json={"text": "How are we doing?"})
    assert r.status_code == 200
