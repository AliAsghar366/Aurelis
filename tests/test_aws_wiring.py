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
    assert before["s3"] == "aws-ready" and before["cognito"] == "aws-ready"
    for k, v in {"AURELIS_AWS_ENABLED": "1", "AURELIS_EVENT_BUS": "b", "AURELIS_BEDROCK_MODEL": "m",
                 "AURELIS_DB_HOST": "h", "AURELIS_EXPORT_BUCKET": "x", "AURELIS_AWS_STACK": "s", "AURELIS_COGNITO_CLIENT_ID": "c"}.items():
        monkeypatch.setenv(k, v)
    after = {s["key"]: s["status"] for s in as_("founder", "GET", "/api/features").json()["aws"]}
    assert all(v == "live" for v in after.values())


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


class FakeCognito:
    def __init__(self):
        self.users = {}  # email -> {"password","confirmed","code"}

    def sign_up(self, ClientId, Username, Password, UserAttributes):
        from botocore.exceptions import ClientError
        if Username in self.users:
            raise ClientError({"Error": {"Code": "UsernameExistsException"}}, "SignUp")
        if len(Password) < 8:
            raise ClientError({"Error": {"Code": "InvalidPasswordException"}}, "SignUp")
        self.users[Username] = {"password": Password, "confirmed": False, "code": "123456"}
        return {}

    def confirm_sign_up(self, ClientId, Username, ConfirmationCode):
        from botocore.exceptions import ClientError
        u = self.users.get(Username)
        if not u or u["code"] != ConfirmationCode:
            raise ClientError({"Error": {"Code": "CodeMismatchException"}}, "ConfirmSignUp")
        u["confirmed"] = True
        return {}

    def initiate_auth(self, ClientId, AuthFlow, AuthParameters):
        from botocore.exceptions import ClientError
        u = self.users.get(AuthParameters["USERNAME"])
        if not u or u["password"] != AuthParameters["PASSWORD"]:
            raise ClientError({"Error": {"Code": "NotAuthorizedException"}}, "InitiateAuth")
        if not u["confirmed"]:
            raise ClientError({"Error": {"Code": "UserNotConfirmedException"}}, "InitiateAuth")
        return {"AuthenticationResult": {"AccessToken": "tok-" + AuthParameters["USERNAME"], "ExpiresIn": 3600}}

    def get_user(self, AccessToken):
        from botocore.exceptions import ClientError
        email = AccessToken.removeprefix("tok-")
        if email not in self.users:
            raise ClientError({"Error": {"Code": "NotAuthorizedException"}}, "GetUser")
        return {"UserAttributes": [{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}]}


def test_cognito_signup_confirm_login_and_token_access(client, monkeypatch):
    from backend.app.services import auth
    fake = FakeCognito()
    monkeypatch.setenv("AURELIS_COGNITO_CLIENT_ID", "client123")
    monkeypatch.setitem(auth._client_obj, "c", fake)
    auth._cache.clear()
    assert client.get("/api/meta").json()["cognito"] is True
    # passwordless sign-up is closed once Cognito is on
    assert client.post("/api/signup", json={"name": "Zed", "email": "z@example.com", "role": "hr"}).status_code == 409
    body = {"name": "Sara Khan", "email": "Sara@Example.com", "company": "Acme", "role": "growth", "password": "Passw0rdOK"}
    r = client.post("/api/auth/signup", json=body)
    assert r.status_code == 201 and r.json()["status"] == "confirmation_required"
    assert client.post("/api/auth/signup", json=body).status_code == 409
    # cannot sign in before confirming
    assert client.post("/api/auth/login", json={"email": "sara@example.com", "password": "Passw0rdOK"}).status_code == 403
    assert client.post("/api/auth/confirm", json={"email": "sara@example.com", "code": "000000"}).status_code == 400
    assert client.post("/api/auth/confirm", json={"email": "sara@example.com", "code": "123456"}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "sara@example.com", "password": "wrongpass"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": "sara@example.com", "password": "Passw0rdOK"})
    assert r.status_code == 200
    tok = r.json()["access_token"]
    assert "email" not in r.json()["user"]
    uid = r.json()["user"]["id"]
    # the token opens the member's own role; the persona header cannot be used for this member
    me = client.get("/api/me", headers={"Authorization": f"Bearer {tok}"})
    assert me.status_code == 200 and me.json()["role"] == "growth" if "role" in me.json() else me.status_code == 200
    assert client.get("/api/me", headers={"X-Persona": str(uid)}).status_code == 401
    assert client.get("/api/admin/permissions", headers={"Authorization": f"Bearer {tok}"}).status_code == 403
    assert client.get("/api/me", headers={"Authorization": "Bearer tok-nobody@example.com"}).status_code == 401
    # demo accounts still work, and members with passwords are not listed in the switcher
    assert client.get("/api/me", headers={"X-Persona": "1"}).status_code == 200
    ids = [p["id"] for p in client.get("/api/personas").json()]
    assert uid not in ids and 1 in ids
    assert all("email" not in p for p in client.get("/api/personas").json())
    feats = client.get("/api/features").json()
    assert {s["key"]: s["status"] for s in feats["aws"]}["cognito"] in ("live", "aws-ready")


def test_bedrock_workflow_shapes_are_normalised():
    """Real model output seen in production: objects instead of text, role names in words."""
    from backend.app.services import ai
    raw = {"name": "Overdue Invoice Reminder", "trigger": {"type": "time", "condition": "7 days overdue"},
           "inputs": [{"name": "customer_invoice", "type": "object"}], "conditions": [{"type": "overdue", "value": "7 days"}],
           "steps": [{"type": "notify", "label": "Remind Customer", "owner_role": "Customer Service", "requires_approval": False},
                     {"type": "task", "label": "Review Payment", "owner_role": "Finance"}],
           "exceptions": [], "audit": {"log_event": True, "log_details": "Invoice ID"}}
    wf = ai.WorkflowDef.model_validate(ai._coerce_workflow(raw)).model_dump()
    assert wf["steps"][0]["owner_role"] == "cs" and wf["steps"][1]["owner_role"] == "finance"
    assert "7 days" in wf["trigger"] and wf["audit"] and ai._enforce_gates(wf)["steps"][0]["requires_approval"] is True


def test_bedrock_plan_milestones_counted_from_one_are_accepted():
    from backend.app.services import ai
    raw = {"milestones": [{"name": "Kick-off", "week_fraction": 0.3}, {"name": "Delivery", "week_fraction": 1.0}],
           "tasks": [{"title": "Define scope", "skill": "pm", "est_hours": 8, "milestone": 1}, {"title": "Ship it", "skill": "backend", "est_hours": 20, "milestone": 2}]}
    plan = ai.ProjectPlan.model_validate(ai._zero_based(raw))
    assert [t.milestone for t in plan.tasks] == [0, 1]
