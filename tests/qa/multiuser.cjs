// Two people in two real browsers on the same server: what one does, the other sees; a decision made by one is closed for the other.
const { chromium } = require("playwright");
const BASE = process.env.BASE || "http://127.0.0.1:8801";
(async () => {
  const b = await chromium.launch(); let bad = 0; const ok = (n, c) => { console.log((c ? "PASS " : "FAIL ") + n); if (!c) bad++; };
  const mk = async persona => { const ctx = await b.newContext(); const p = await ctx.newPage(); p.errs = [];
    p.on("pageerror", e => p.errs.push(e.message)); p.on("console", m => m.type() === "error" && !/40[39]|409/.test(m.text()) && p.errs.push(m.text()));
    await p.addInitScript(id => { localStorage.setItem("session", "1"); localStorage.setItem("persona", id); }, String(persona)); await p.goto(BASE + "/#strategy"); return p; };
  const board = async p => { await p.waitForSelector('[data-tab="board"]'); await p.click('[data-tab="board"]'); await p.waitForSelector("#nt-text"); };
  const ops = await mk(2), lead = await mk(3), founder = await mk(1);
  const text = "QA note " + Date.now();
  await board(lead);
  await board(ops); await ops.fill("#nt-text", text); await ops.click("#note-form button");
  await ops.waitForSelector(`text=${text}`);
  await lead.reload(); await board(lead);
  ok("AI lead sees the note Operations just added", await lead.locator(`text=${text}`).count() > 0);
  // notes raced from both browsers
  await Promise.all([ops, lead].map(async (p, i) => { await p.fill("#nt-text", `concurrent ${i} ${text}`); await p.click("#note-form button"); }));
  await ops.waitForTimeout(800); await ops.reload(); await board(ops);
  ok("both simultaneous notes are present for everyone", await ops.locator(`text=concurrent 0 ${text}`).count() > 0 && await ops.locator(`text=concurrent 1 ${text}`).count() > 0);
  // approval decided by the founder in two tabs at once
  const api = (p, m, u, body) => p.evaluate(async ([m, u, body, id]) => { const r = await fetch("/api" + u, { method: m, headers: { "Content-Type": "application/json", "X-Persona": id }, body: body ? JSON.stringify(body) : undefined }); return { s: r.status, j: await r.json().catch(() => null) }; }, [m, u, body, ""]);
  const asp = (p, id, m, u, body) => p.evaluate(async ([m, u, body, id]) => { const r = await fetch("/api" + u, { method: m, headers: { "Content-Type": "application/json", "X-Persona": id }, body: body ? JSON.stringify(body) : undefined }); return { s: r.status, j: await r.json().catch(() => null) }; }, [m, u, body, String(id)]);
  const opp = (await asp(ops, 7, "POST", "/opportunities", { customer_id: 1, title: "Browser race deal", value_usd: 40000, target_date: "2027-07-30", effort: { ml: 30 } })).j;
  await asp(ops, 7, "POST", `/opportunities/${opp.id}/commitment-check`, { persist: true });
  const ap = (await asp(ops, 7, "POST", `/opportunities/${opp.id}/request-decision`, { decision: "accept" })).j;
  await founder.goto(BASE + "/#approvals"); await founder.reload(); await founder.waitForSelector(`[data-decide="1"][data-id="${ap.id}"]`);
  const [r1, r2] = await Promise.all([asp(founder, 1, "POST", `/approvals/${ap.id}/decide`, { approve: true }), asp(lead, 1, "POST", `/approvals/${ap.id}/decide`, { approve: true })]);
  ok("a decision made twice at once is accepted once", [r1.s, r2.s].sort().join() === "200,409", `${r1.s},${r2.s}`);
  const ex = (await asp(founder, 1, "GET", "/audit?limit=500&entity=approval")).j.filter(x => x.entity_id === ap.id && x.action === "approval.executed");
  const o2 = (await asp(ops, 2, "GET", "/opportunities")).j.find(x => x.id === opp.id);
  ok("and runs exactly once, leaving the deal committed", ex.length === 1 && o2.stage === "committed", `${ex.length} executions, stage ${o2.stage}`);
  await ops.goto(BASE + "/#approvals"); await ops.reload();
  ok("no browser errors for anyone", [ops, lead, founder].every(p => p.errs.length === 0), JSON.stringify([ops, lead, founder].map(p => p.errs)));
  await b.close(); process.exit(bad ? 1 : 0);
})();
