"""AWS Lambda behind the EventBridge rule (source=aurelis.app). Calls back the AURELIS API to run the
idempotent capacity analysis for an approved-absence event. NOT exercised in the hackathon sandbox."""
import json, os, urllib.request


def lambda_handler(event, _ctx):
    detail = event.get("detail", {})
    req = urllib.request.Request(f"{os.environ['AURELIS_API_URL']}/api/internal/events/{detail['event_id']}/process",
                                 method="POST", headers={"X-Aurelis-Secret": os.environ["AURELIS_INTERNAL_SECRET"]})
    with urllib.request.urlopen(req, timeout=10) as r:  # retries by EventBridge are safe: handler is idempotent
        return json.loads(r.read())
