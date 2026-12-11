"""Load and consistency bots. Run against a live server:  python tests/qa/bots.py http://127.0.0.1:8801 [users] [seconds]

Several simulated people (one per role) work in parallel. After the load the script checks that nothing was
lost, duplicated or corrupted: counts add up, a decision executes once, other users see each write, the
hash-chained audit trail still verifies, and the server answered without a 5xx.
"""
import asyncio
import random
import statistics
import sys
import time
from collections import Counter

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8801"
USERS = int(sys.argv[2]) if len(sys.argv) > 2 else 40
SECONDS = int(sys.argv[3]) if len(sys.argv) > 3 else 20
ROLES = {"founder": 1, "ops": 2, "ai_lead": 3, "researcher": 4, "hr": 5, "finance": 6, "growth": 7, "cs": 8}
lat: list[float] = []
codes: Counter = Counter()
fails: list[str] = []


def h(role):
    return {"X-Persona": str(ROLES[role])}


async def call(c, role, method, url, **kw):
    t = time.perf_counter()
    try:
        r = await c.request(method, BASE + url, headers=h(role), timeout=60, **kw)
    except Exception as e:  # connection reset / timeout counts as a failure
        codes["conn-error"] += 1
        fails.append(f"{method} {url}: {type(e).__name__}")
        return None
    lat.append(time.perf_counter() - t)
    codes[r.status_code] += 1
    if r.status_code >= 500:
        fails.append(f"{method} {url} -> {r.status_code}")
    return r


READS = {"founder": ["/api/dashboard", "/api/twin", "/api/audit?limit=20", "/api/events", "/api/teams", "/api/integrations", "/api/bi"],
         "ops": ["/api/projects", "/api/employees", "/api/capacity?weeks=8", "/api/teams", "/api/ops"],
         "ai_lead": ["/api/projects", "/api/ai/overview", "/api/employees"],
         "researcher": ["/api/projects", "/api/knowledge"],
         "hr": ["/api/employees", "/api/leaves", "/api/timesheets"],
         "finance": ["/api/dashboard", "/api/bi", "/api/projects"],
         "growth": ["/api/customers", "/api/opportunities", "/api/bi"],
         "cs": ["/api/customers", "/api/opportunities"]}


async def bot(i, c, stop):
    role = list(ROLES)[i % len(ROLES)]
    rnd = random.Random(i)
    while time.time() < stop:
        r = rnd.random()
        if r < 0.65:
            await call(c, role, "GET", rnd.choice(READS[role]))
        elif r < 0.8:
            await call(c, role, "POST", "/api/notes", json={"board": "ideas", "text": f"bot {i} {rnd.random():.4f}"})
        elif r < 0.9 and role in ("ops", "ai_lead", "researcher", "founder"):
            await call(c, role, "POST", "/api/projects/1/tasks", json={"title": f"bot task {i}-{rnd.randint(0, 9999)}", "est_hours": 4})
        elif r < 0.95 and role in ("hr", "founder", "ops"):
            await call(c, role, "POST", "/api/time-entries", json={"employee_id": 1 + i % 20, "project_id": 1, "day": "2026-12-10", "hours": 1})
        else:
            await call(c, role, "POST", "/api/simulate", json={"kind": "customer_lost", "customer_id": 1}) if role in ("founder", "ops", "finance") else await call(c, role, "GET", "/api/meta")
        await asyncio.sleep(rnd.uniform(0, 0.05))


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    return ok


async def main():
    results = []
    lim = httpx.Limits(max_connections=400, max_keepalive_connections=200)
    async with httpx.AsyncClient(limits=lim) as c:
        # ---- 0. sweep: every GET page for every role, no 5xx
        sweep = Counter()
        for role, urls in READS.items():
            for u in urls:
                r = await call(c, role, "GET", u)
                sweep[r.status_code if r else 0] += 1
        results.append(check("read sweep without 5xx", all(k < 500 and k for k in sweep), dict(sweep)))

        base_notes = len((await call(c, "founder", "GET", "/api/notes")).json())
        base_tasks = len((await call(c, "ops", "GET", "/api/projects/1")).json()["tasks"])

        # ---- 1. mixed-load
        t0 = time.time()
        await asyncio.gather(*[bot(i, c, t0 + SECONDS) for i in range(USERS)])
        el = time.time() - t0
        n = len(lat)
        qs = statistics.quantiles(lat, n=100)
        print(f"\nLOAD: {USERS} simultaneous users, {el:.0f}s, {n} requests, {n/el:.0f} req/s")
        print(f"      latency p50 {qs[49]*1000:.0f} ms  p95 {qs[94]*1000:.0f} ms  p99 {qs[98]*1000:.0f} ms  max {max(lat)*1000:.0f} ms")
        print(f"      status codes {dict(codes)}")
        five = sum(v for k, v in codes.items() if k == "conn-error" or (isinstance(k, int) and k >= 500))
        results.append(check("no 5xx or dropped connections under load", five == 0, "; ".join(fails[:3])))

        # ---- 2. exact counts: 60 simultaneous writes, none lost or doubled
        before = len((await call(c, "founder", "GET", "/api/notes")).json())
        rs = await asyncio.gather(*[call(c, list(ROLES)[i % 8], "POST", "/api/notes", json={"board": "retro", "text": f"race {i}"}) for i in range(60)])
        ok = [r for r in rs if r and r.status_code == 201]
        after = (await call(c, "founder", "GET", "/api/notes")).json()
        ids = [x["id"] for x in after]
        results.append(check("60 simultaneous notes: all saved once", len(ok) == 60 and len(after) - before == 60 and len(ids) == len(set(ids)), f"created {len(ok)}, stored +{len(after) - before}"))
        before_t = len((await call(c, "ops", "GET", "/api/projects/1")).json()["tasks"])
        rs = await asyncio.gather(*[call(c, "ops", "POST", "/api/projects/1/tasks", json={"title": f"race task {i}", "est_hours": 2}) for i in range(40)])
        after_t = len((await call(c, "founder", "GET", "/api/projects/1")).json()["tasks"])
        results.append(check("40 simultaneous tasks: all saved once", after_t - before_t == 40, f"+{after_t - before_t}"))

        # ---- 3. one approval, ten simultaneous deciders: exactly one wins, executes once
        opp = (await call(c, "growth", "POST", "/api/opportunities", json={"customer_id": 1, "title": "Race test deal", "value_usd": 50000, "target_date": "2027-06-30", "effort": {"ml": 40}})).json()
        await call(c, "growth", "POST", f"/api/opportunities/{opp['id']}/commitment-check", json={"persist": True})
        ap = await call(c, "growth", "POST", f"/api/opportunities/{opp['id']}/request-decision", json={"decision": "accept"})
        if ap is None or ap.status_code != 201:
            results.append(check("approval race setup", False, f"{ap.status_code if ap else None} {ap.text[:150] if ap else ''}"))
        else:
            aid = ap.json()["id"]
            pj_before = len((await call(c, "founder", "GET", "/api/projects")).json())
            rs = await asyncio.gather(*[call(c, "founder", "POST", f"/api/approvals/{aid}/decide", json={"approve": True}) for _ in range(10)])
            wins = [r.status_code for r in rs if r]
            results.append(check("approval decided exactly once", wins.count(200) == 1 and all(x in (200, 409) for x in wins), str(Counter(wins))))
            evs = [a for a in (await call(c, "founder", "GET", f"/api/audit?limit=500&entity=approval")).json() if a["entity_id"] == aid and a["action"] == "approval.executed"]
            results.append(check("approval executed exactly once", len(evs) == 1, f"{len(evs)} executions"))
            _ = pj_before

        # ---- 4. concurrent edits of one task by different people: result is one of the written values, visible to all
        tid = (await call(c, "ops", "GET", "/api/projects/1")).json()["tasks"][0]["id"]
        vals = ["todo", "in_progress", "review", "done"]
        await asyncio.gather(*[call(c, ["ops", "ai_lead", "founder", "researcher"][i % 4], "PATCH", f"/api/tasks/{tid}", json={"status": vals[i % 4]}) for i in range(24)])
        seen = set()
        for role in ROLES:
            r = await call(c, role, "GET", "/api/projects/1") if role in ("ops", "ai_lead", "founder", "researcher", "hr", "finance", "growth", "cs") else None
            if r and r.status_code == 200:
                seen.add(next(t["status"] for t in r.json()["tasks"] if t["id"] == tid))
        results.append(check("every user sees the same task state after a 24-way edit race", len(seen) == 1 and seen <= set(vals), str(seen)))

        # ---- 5. the audit trail stayed a valid chain, and every event got handled
        v = (await call(c, "founder", "GET", "/api/audit/verify")).json()
        results.append(check("hash-chained audit trail intact after load", v["valid"], f"{v}"))
        evs = (await call(c, "founder", "GET", "/api/events")).json()
        results.append(check("event bus: nothing stuck unhandled", all(e["handled"] for e in evs), f"{sum(1 for e in evs if not e['handled'])} unhandled of {len(evs)}"))
        # ---- 6. server still alive and fast afterwards
        t = time.perf_counter()
        r = await call(c, "founder", "GET", "/api/meta")
        results.append(check("server healthy after the storm", r is not None and r.status_code == 200 and time.perf_counter() - t < 1.5))
    print(f"\n{sum(results)}/{len(results)} checks passed")
    sys.exit(0 if all(results) else 1)


asyncio.run(main())
