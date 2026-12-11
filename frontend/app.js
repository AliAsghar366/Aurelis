/* AURELIS front end — vanilla JS, no build step. All numbers come from the API (stored records). */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const usd = v => v == null ? "n/a" : (v < 0 ? "−$" : "$") + Math.abs(Math.round(v)).toLocaleString();
const pct = v => v == null ? "n/a" : (v * 100).toFixed(0) + "%";
const num = (v, d = 1) => v == null ? "n/a" : Number(v).toLocaleString(undefined, { maximumFractionDigits: d });
const state = { persona: localStorage.getItem("persona") || "1", me: null, meta: null, route: "overview", params: {}, personas: [] };

async function api(method, url, body) {
  const res = await fetch("/api" + url, { method, headers: { "Content-Type": "application/json", "X-Persona": state.persona }, body: body ? JSON.stringify(body) : undefined });
  let data = null; try { data = await res.json(); } catch (e) { /* empty */ }
  if (!res.ok) { const d = data && data.detail; const msg = Array.isArray(d) ? d.map(x => (x.loc || []).slice(-1) + ": " + x.msg).join("; ") : (d || res.statusText); const err = new Error(msg); err.status = res.status; throw err; }
  return data;
}
const get = u => api("GET", u), post = (u, b) => api("POST", u, b || {}), patch = (u, b) => api("PATCH", u, b);
function toast(msg, kind = "") { const t = document.createElement("div"); t.className = "toast " + kind; t.textContent = msg; $("#toasts").append(t); setTimeout(() => t.remove(), 5200); }
async function act(fn, ok) { try { const r = await fn(); if (ok) toast(ok, "ok"); await refreshBadge(); return r; } catch (e) { toast(e.message, "err"); return null; } }
const loading = () => `<div class="empty"><span class="spin"></span>Loading…</div>`;
const err = e => `<div class="empty">${e.status === 403 ? "🔒 Your role doesn't have access to this area." : "Couldn't load: " + esc(e.message)}</div>`;
const emptyState = (msg, img = "no-data") => `<div class="empty"><img src="/static/assets/illustrations/${img}.svg" alt="" loading="lazy">${msg}</div>`;

/* ---------- charts (inline SVG, rendered from API data) ---------- */
function barChart(rows, keys, colors, opts = {}) {
  const W = 560, H = 190, pad = 28, max = Math.max(1, ...rows.map(r => keys.reduce((a, k) => a + (r[k] || 0), 0)));
  const bw = (W - pad * 2) / Math.max(rows.length, 1);
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(opts.label || "chart")}">`;
  [0, .5, 1].forEach(f => { const y = H - pad - (H - pad * 2) * f; s += `<line x1="${pad}" x2="${W - 6}" y1="${y}" y2="${y}" stroke="rgba(255,255,255,.22)"/><text x="2" y="${y + 3}">${usd(max * f)}</text>`; });
  rows.forEach((r, i) => { let y = H - pad; keys.forEach((k, j) => { const h = (r[k] || 0) / max * (H - pad * 2); y -= h; s += `<rect x="${pad + i * bw + bw * .18}" y="${y}" width="${bw * .64}" height="${Math.max(h, 0)}" rx="3" fill="${colors[j]}"><title>${esc(r.label)} ${k}: ${usd(r[k])}</title></rect>`; }); s += `<text x="${pad + i * bw + bw * .2}" y="${H - 10}">${esc(r.label)}</text>`; });
  s += "</svg>"; if (keys.length > 1) s += `<div class="row small mute">${keys.map((k, j) => `<span><i class="dot" style="background:${colors[j]}"></i>${k}</span>`).join("")}</div>`; return s;
}
function hbars(rows, opts = {}) { // [{label,value,max,text,cls}]
  return rows.map(r => `<div style="margin:7px 0"><div class="row spread small"><span>${esc(r.label)}</span><span class="mute">${esc(r.text ?? "")}</span></div><div class="bar ${r.cls || ""}"><i style="width:${Math.min(100, Math.max(0, (r.value / (r.max || 1)) * 100))}%"></i></div></div>`).join("");
}
function lineChart(points, key, label, opts = {}) {
  if (!points.length) return emptyState("No data");
  const isPct = opts.pct, W = 560, H = 190, L = 44, R = 22, T = 12, B = 30;
  const raw = Math.max(...points.map(p => p[key] || 0)), max = isPct ? Math.max(1, Math.ceil(raw * 4) / 4) : Math.max(1, raw);
  const fmt = v => isPct ? Math.round(v * 100) + "%" : num(v);
  const yOf = v => T + (H - T - B) * (1 - v / max);
  const xy = (p, i) => [L + i * (W - L - R) / Math.max(points.length - 1, 1), yOf(p[key] || 0)];
  const d = points.map((p, i) => xy(p, i).join(",")).join(" ");
  let s = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(label)}">`;
  if (opts.band) s += `<rect x="${L}" width="${W - L - R}" y="${yOf(opts.band[1])}" height="${yOf(opts.band[0]) - yOf(opts.band[1])}" fill="rgba(94,234,212,.14)"><title>healthy band</title></rect>`;
  [0, .25, .5, .75, 1].forEach(f => { const y = yOf(max * f); s += `<line x1="${L}" x2="${W - R}" y1="${y}" y2="${y}" stroke="rgba(255,255,255,.18)"/><text x="${L - 6}" y="${y + 3}" text-anchor="end" style="fill:#e6edff;font-weight:600">${fmt(max * f)}</text>`; });
  s += `<polygon points="${L},${H - B} ${d} ${xy(points[points.length - 1], points.length - 1)[0]},${H - B}" fill="rgba(255,255,255,.10)"/><polyline points="${d}" fill="none" stroke="#ffffff" stroke-width="2.5"/>`;
  const step = Math.ceil(points.length / 6);
  points.forEach((p, i) => { const [x, y] = xy(p, i); s += `<circle cx="${x}" cy="${y}" r="4" fill="#FF9900" stroke="#fff" stroke-width="1.5"><title>${esc(p.week_start || p.month)}: ${fmt(p[key] || 0)}</title></circle>`; if (i % step === 0 || i === points.length - 1) s += `<text x="${x}" y="${H - 10}" text-anchor="middle" style="fill:#e6edff;font-weight:600">${esc(String(p.week_start || p.month).slice(5))}</text>`; });
  return s + "</svg>";
}
const healthDot = h => `<span class="dot ${h}"></span>${h}`;

/* ---------- navigation ---------- */
const NAV = [
  ["§Command"], ["overview", "Founder Command Center", "layout-dashboard", "view.overview"], ["twin", "Digital Twin", "network", "view.twin"], ["approvals", "Approval Centre", "badge-check", null],
  ["bi", "Business Intelligence", "chart-column", "view.bi"], ["§Delivery"], ["projects", "Projects & Tasks", "kanban", "view.projects"],
  ["workforce", "Workforce", "users", "view.workforce"], ["ops", "Operations & Vendors", "truck", "view.ops"], ["§AI"], ["ai", "AI Engineering", "cpu", "view.ai"], ["research", "Research Lab", "flask-conical", "view.research"],
  ["§Business"], ["crm", "Customers & CRM", "handshake", "view.crm"], ["finance", "Finance", "wallet", "view.finance"],
  ["growth", "Growth & Marketing", "trending-up", "view.growth"], ["§Intelligence & governance"], ["automation", "Automation Studio", "workflow", "view.automation"],
  ["strategy", "Knowledge & Strategy", "lightbulb", "view.knowledge"], ["admin", "Administration & Governance", "shield-check", "view.admin"],
  ["§Platform"], ["features", "Features & AWS Architecture", "layers", null]];
/* per-page hero: [illustration, eyebrow] — illustrations from unDraw (open licence), recoloured AWS orange */
const HERO = { overview: ["dashboard", "Command"], twin: ["connected-world", "Digital twin"], approvals: ["approve", "Governance"], bi: ["data-trends", "Intelligence"],
  projects: ["completed-tasks", "Delivery"], projectDetail: ["process", "Delivery"], workforce: ["engineering-team", "People"], ops: ["deliveries", "Operations"], ai: ["artificial-intelligence", "AI engineering"],
  research: ["ai-research-assistant", "Research"], crm: ["business-deal", "Customers"], finance: ["financial-data", "Finance"], growth: ["growth-analytics", "Growth"],
  automation: ["process", "Automation"], strategy: ["forming-ideas", "Strategy"], admin: ["security-on", "Governance"], features: ["launching", "Platform"] };
const can = p => !p || state.me.permissions.includes("*") || state.me.permissions.includes(p);

function renderNav() {
  const vis = NAV.filter(n => n[0].startsWith("§") || can(n[3]));
  const items = vis.filter((n, i) => !n[0].startsWith("§") || (vis[i + 1] && !vis[i + 1][0].startsWith("§")));
  $("#nav").innerHTML = items.map(n => n[0].startsWith("§") ? `<div class="sect">${esc(n[0].slice(1))}</div>` : `<a role="link" tabindex="0" data-route="${n[0]}" class="${state.route === n[0] ? "active" : ""}">${icon(n[2], 17)}${esc(n[1])}${n[0] === "approvals" && state.me.pending_approvals ? `<span class="pill badge">${state.me.pending_approvals}</span>` : ""}</a>`).join("");
}
async function refreshBadge() { try { state.me = await get("/me"); $("#approvals-count").textContent = state.me.pending_approvals; renderNav(); } catch (e) { /* ignore */ } }
function go(route, params = {}) { clearInterval(state.timer); state.route = route; state.params = params; location.hash = route; renderNav(); $("#sidebar").classList.remove("open"); render(); window.scrollTo(0, 0); }
async function render() {
  const main = $("#main"); main.innerHTML = loading();
  const page = PAGES[state.route] || PAGES.overview;
  try { main.innerHTML = await page(); const after = page.after; if (after) after(); bind(); } catch (e) { main.innerHTML = err(e); }
}
function bind() { $$("[data-go]").forEach(el => el.onclick = () => go(el.dataset.go, el.dataset.id ? { id: +el.dataset.id } : {})); }
const header = (t, s, actions = "") => { const [img, eyebrow] = HERO[state.route] || ["dashboard", "AURELIS"]; const nav = NAV.find(n => n[0] === state.route);
  return `<section class="hero"><div><div class="eyebrow">${icon(nav ? nav[2] : "sparkles", 14)}${esc(eyebrow)}</div><h1>${esc(t)}</h1><p class="sub">${s || ""}</p>${actions ? `<div class="row actions">${actions}</div>` : ""}</div><img src="/static/assets/illustrations/${img}.svg" alt="" loading="lazy"></section>`; };
const tabsHtml = (tabs, cur) => `<div class="tabs" role="tablist">${tabs.map(([k, l]) => `<button role="tab" data-tab="${k}" class="${cur === k ? "active" : ""}">${esc(l)}</button>`).join("")}</div>`;
function wireTabs(key) { $$("[data-tab]").forEach(b => b.onclick = () => { state.params[key] = b.dataset.tab; render(); }); }

const PAGES = {};
/* ---------- Overview ---------- */
PAGES.overview = async () => {
  const d = await get("/dashboard"); const k = d.kpis, rr = d.run_rate, hi = d.health_index;
  const kpi = (l, v, src, note) => `<div class="card kpi" title="Source: ${esc(src)}"><div class="l">${l}</div><div class="v">${v}</div><div class="n">${esc(note || src)}</div></div>`;
  const runway = k.runway_months.value ? num(k.runway_months.value) + " mo" : "Not burning";
  return header("Founder Command Center", `One connected picture of NUVIO AI — every figure is computed from stored records; hover a card for its source.`, (can("view.twin") ? `<button class="btn" data-go="twin">${icon("network", 16)} Open the digital twin</button>` : "") + `<button class="btn ghost" data-go="approvals">${icon("badge-check", 16)} Review approvals</button><button class="btn ghost" data-go="features">${icon("layers", 16)} Feature tour</button>`) + `
  <div class="grid g4">
    ${kpi("Open pipeline", usd(k.pipeline_open_usd.value), k.pipeline_open_usd.source, "Weighted: " + usd(k.pipeline_weighted_usd.value))}
    ${kpi("Active projects", k.active_projects.value, k.active_projects.source, d.projects.filter(p => p.health !== "green").length + " need attention")}
    ${kpi("Utilisation (4 wks)", pct(k.utilization_4w.value), k.utilization_4w.source)}
    ${kpi("Pending approvals", k.pending_approvals.value, k.pending_approvals.source, "Humans decide")}
    ${kpi("Monthly revenue", usd(k.monthly_revenue_usd.value), k.monthly_revenue_usd.source, "run-rate estimate")}
    ${kpi("Compute spend (30d)", usd(k.compute_spend_30d_usd.value), k.compute_spend_30d_usd.source)}
    ${kpi("Runway", runway, k.runway_months.source, k.runway_months.note)}
    ${kpi("Forecast accuracy", "n/a", "needs history", k.forecast_accuracy.note)}
  </div>
  <div class="grid g32 mt"><div class="card"><div class="row spread"><h2>Startup Health Index</h2><span class="pill">${hi.score ?? "n/a"} / 100</span></div>
    ${hbars(hi.components.map(c => ({ label: `${c.name} (weight ${c.weight})`, value: c.score ?? 0, max: 100, text: (c.score ?? "n/a") + " — " + c.basis, cls: c.score >= 70 ? "ok" : c.score >= 45 ? "warn" : "bad" })))}
    <p class="small mute">${esc(hi.note)}</p></div>
  <div class="card"><h2>Risks &amp; alerts</h2>${d.risks.length ? d.risks.map(r => `<div class="small" style="margin:6px 0"><span class="pill ${r.severity === "high" ? "bad" : r.severity === "medium" ? "warn" : ""}">${r.severity}</span> ${esc(r.text)}</div>`).join("") : emptyState("No open risks")}</div></div>
  <div class="grid g2 mt"><div class="card"><h2>Project health</h2><div class="tbl-wrap"><table><tr><th>Project</th><th>Customer</th><th>Health</th><th>Progress</th><th>Ends</th></tr>
    ${d.projects.map(p => `<tr class="click" data-go="projects" data-id="${p.id}" title="${esc(p.reasons.join("; "))}"><td>${esc(p.name)}</td><td>${esc(p.customer)}</td><td class="${p.health}">${healthDot(p.health)}</td><td style="min-width:90px"><div class="bar"><i style="width:${p.progress_pct}%"></i></div></td><td>${p.end}</td></tr>`).join("")}</table></div></div>
  <div class="grid"><div class="card"><h2>Run-rate (per month)</h2>${hbars([{ label: "Revenue", value: rr.monthly_revenue_usd, max: Math.max(rr.monthly_revenue_usd, rr.monthly_costs_usd), text: usd(rr.monthly_revenue_usd), cls: "ok" }, { label: "Payroll", value: rr.monthly_labor_usd, max: Math.max(rr.monthly_revenue_usd, rr.monthly_costs_usd), text: usd(rr.monthly_labor_usd) }, { label: "Compute", value: rr.monthly_compute_usd, max: Math.max(rr.monthly_revenue_usd, rr.monthly_costs_usd), text: usd(rr.monthly_compute_usd) }, { label: "Other", value: rr.monthly_other_usd, max: Math.max(rr.monthly_revenue_usd, rr.monthly_costs_usd), text: usd(rr.monthly_other_usd) }])}
    <p class="small mute">Net ${usd(rr.monthly_net_usd)}/mo · cash ${usd(rr.cash_usd)} · <i>${esc(rr.basis)}</i></p></div>
  <div class="card"><h2>Activity feed</h2><ul class="feed">${d.recent_activity.map(a => `<li><b>${esc(a.action)}</b> <span class="mute">${esc(a.actor)} · ${a.ts.replace("T", " ")}</span></li>`).join("")}</ul></div></div></div>`;
};

/* ---------- Approval centre ---------- */
PAGES.approvals = async () => {
  const f = state.params.filter || "pending"; const list = await get("/approvals" + (f === "all" ? "" : "?status=" + f));
  PAGES.approvals.after = () => { wireTabs("filter"); $$("[data-decide]").forEach(b => b.onclick = async () => { const note = $("#note-" + b.dataset.id).value; const ok = b.dataset.decide === "1"; const r = await act(() => post(`/approvals/${b.dataset.id}/decide`, { approve: ok, note }), ok ? "Approved and executed — see audit trail" : "Rejected and recorded"); if (r) render(); }); };
  return header("Approval Centre", "High-impact actions pause here. Each card carries its trigger, inputs, rationale and rule (proof-carrying automation).") + tabsHtml([["pending", "Pending"], ["executed", "Executed"], ["rejected", "Rejected"], ["all", "All"]], f) +
    (list.length ? list.map(a => `<div class="card mb"><div class="row spread"><div><span class="pill">${esc(a.kind)}</span> <b>${esc(a.title)}</b></div><span class="pill ${a.status === "pending" ? "warn" : a.status === "executed" ? "ok" : a.status === "rejected" ? "bad" : ""}">${a.status}</span></div>
      <p class="small">${esc(a.summary)}</p><details><summary class="small mute">Evidence &amp; proof (trigger · inputs · rationale · rule)</summary><div class="proof">${esc(JSON.stringify(a.evidence, null, 2))}</div></details>
      <p class="small mute">Requested by ${esc(a.requested_by)} · needs role: ${esc(a.required_role)}${a.decided_by ? ` · decided by ${esc(a.decided_by)} — “${esc(a.decision_note)}”` : ""}</p>
      ${a.result ? `<div class="proof">${esc(JSON.stringify(a.result))}</div>` : ""}
      ${a.can_decide ? `<div class="row mt"><input id="note-${a.id}" placeholder="Decision note (optional)" style="flex:1"><button class="btn ok small" data-decide="1" data-id="${a.id}">Approve</button><button class="btn danger small" data-decide="0" data-id="${a.id}">Reject</button></div>` : (a.status === "pending" ? `<p class="small mute">Your role (${esc(state.me.role)}) can't decide this approval — switch persona to ${esc(a.required_role)}.</p>` : "")}</div>`).join("") : emptyState("Nothing here. High-impact actions will appear when requested.", "approve"));
};

/* ---------- BI ---------- */
PAGES.bi = async () => {
  const d = await get("/bi");
  return header("Business Intelligence", esc(d.source)) + `<div class="grid g2"><div class="card"><h2>Revenue (invoiced vs paid)</h2>${barChart(d.revenue_series.map(r => ({ label: r.month.slice(5), invoiced: r.invoiced, paid: r.paid })), ["invoiced", "paid"], ["#ffffff", "#7ef0bf"], { label: "revenue" })}</div>
  <div class="card"><h2>Compute spend (GPU vs API)</h2>${barChart(d.compute_series.map(r => ({ label: r.month.slice(5), gpu: r.gpu, api: r.api })), ["gpu", "api"], ["#ffffff", "#ffd66b"], { label: "compute" })}</div>
  <div class="card"><h2>Pipeline by stage</h2>${hbars(d.pipeline.map(p => ({ label: p.stage + " (" + p.count + ")", value: p.value_usd, max: Math.max(...d.pipeline.map(x => x.value_usd)), text: usd(p.value_usd) })))}</div>
  <div class="card"><h2>Customer concentration</h2>${hbars((d.concentration.shares || []).map(s => ({ label: s.customer, value: s.share_pct, max: 100, text: s.share_pct + "%", cls: s.share_pct > 30 ? "warn" : "" })))}</div>
  <div class="card"><h2>Team utilisation (next 4 weeks)</h2>${hbars(d.utilization.filter(u => u.utilization != null).sort((a, b) => b.utilization - a.utilization).slice(0, 12).map(u => ({ label: u.name, value: u.utilization, max: 1.3, text: pct(u.utilization), cls: u.utilization > 1 ? "bad" : u.utilization > .9 ? "warn" : "ok" })))}</div>
  <div class="card"><h2>Projected project margin</h2><div class="tbl-wrap"><table><tr><th>Project</th><th>Contract</th><th>Proj. cost</th><th>Margin</th></tr>${d.project_margins.map(p => `<tr><td>${esc(p.name)}</td><td>${usd(p.contract_usd)}</td><td>${usd(p.cost_usd)}</td><td class="${p.margin_pct < 12 ? "red" : p.margin_pct < 25 ? "amber" : "green"}">${p.margin_pct ?? "n/a"}%</td></tr>`).join("")}</table></div></div></div>`;
};

/* ---------- Projects & tasks ---------- */
PAGES.projects = async () => {
  if (state.params.id) return projectDetail(state.params.id);
  const ps = await get("/projects");
  return header("Projects & Tasks", `${ps.length} projects`) + `<div class="card"><div class="tbl-wrap"><table><tr><th>Project</th><th>Customer</th><th>Status</th><th>Health</th><th>Progress</th><th>Window</th><th>Contract</th></tr>
  ${ps.map(p => `<tr class="click" data-go="projects" data-id="${p.id}"><td><b>${esc(p.name)}</b></td><td>${esc(p.customer)}</td><td>${p.status}</td><td class="${p.health}">${healthDot(p.health)}</td><td style="min-width:90px"><div class="bar"><i style="width:${p.progress_pct}%"></i></div></td><td>${p.start} → ${p.end}</td><td>${usd(p.contract_value_usd)}</td></tr>`).join("")}</table></div></div>`;
};
async function projectDetail(id) {
  const p = await get("/projects/" + id); const cols = [["todo", "To do"], ["in_progress", "In progress"], ["review", "Review"], ["done", "Done"]];
  const canTask = can("task.write"), canAlloc = can("allocation.confirm");
  const t0 = new Date(p.start), t1 = new Date(p.end), span = t1 - t0, today = new Date(state.meta.today), pos = d => Math.min(100, Math.max(0, (new Date(d) - t0) / span * 100));
  PAGES.projects.after = () => {
    $("#back").onclick = () => go("projects");
    $$(".task").forEach(t => t.ondragstart = e => e.dataTransfer.setData("text/plain", t.dataset.id));
    $$(".col").forEach(c => { c.ondragover = e => { e.preventDefault(); c.classList.add("over"); }; c.ondragleave = () => c.classList.remove("over"); c.ondrop = async e => { e.preventDefault(); c.classList.remove("over"); const tid = e.dataTransfer.getData("text/plain"); if (!canTask) return toast("Your role can't move tasks", "err"); const r = await act(() => patch("/tasks/" + tid, { status: c.dataset.status })); if (r) render(); }; });
    $$("[data-assign]").forEach(s => s.onchange = async () => { const r = await act(() => patch("/tasks/" + s.dataset.assign, { assignee_id: s.value ? +s.value : null }), "Assigned"); if (r) render(); });
    const af = $("#addtask"); if (af) af.onsubmit = async e => { e.preventDefault(); const r = await act(() => post(`/projects/${id}/tasks`, { title: $("#nt-title").value, est_hours: +$("#nt-h").value || 8, skill: $("#nt-skill").value }), "Task added"); if (r) render(); };
    const pa = $("#propose"), ca = $("#confirm");
    if (pa) pa.onclick = async () => { const r = await act(() => post(`/projects/${id}/propose-allocation`), "Allocation proposed — review, then confirm"); if (r) { $("#alloc-out").innerHTML = `<div class="proof">${esc(r.assignments.map(a => `${a.employee}: ${a.skill} ${a.hours_per_week}h/wk`).join("\n"))}\nCoverage: ${esc(JSON.stringify(Object.fromEntries(Object.entries(r.coverage).map(([k, v]) => [k, v.ratio]))))}</div>`; } };
    if (ca) ca.onclick = async () => { const r = await act(() => post(`/projects/${id}/confirm-allocation`), "Allocation confirmed"); if (r) render(); };
  };
  const emps = canTask ? await get("/employees").catch(() => []) : [];
  const f = p.financials, c = p.compute;
  return `<div class="row"><button class="btn ghost small" id="back">← Projects</button></div>` + header(p.name, `${esc(p.customer)} · ${p.start} → ${p.end} · health ${healthDot(p.health.level)} ${p.health.reasons.length ? "— " + esc(p.health.reasons.join("; ")) : ""}`) + `
  <div class="grid g4 mb">
   <div class="card kpi"><div class="l">Contract</div><div class="v">${usd(p.contract_value_usd)}</div></div>
   <div class="card kpi" title="${esc(f?.source || "")}"><div class="l">Projected margin</div><div class="v">${f ? (f.projected_margin_pct ?? "n/a") + "%" : "restricted"}</div><div class="n">${f ? "cost to date " + usd(f.cost_to_date_usd) + " · projected " + usd(f.projected_cost_usd) : ""}</div></div>
   <div class="card kpi"><div class="l">Compute spend</div><div class="v">${c ? usd(c.spent_usd) : "restricted"}</div><div class="n">${c ? "budget " + usd(c.budget_usd) + " · " + (c.pct_of_budget ?? "n/a") + "% · " + c.status : ""}</div></div>
   <div class="card kpi"><div class="l">Progress</div><div class="v">${p.health.progress_pct}%</div><div class="n">${p.health.tasks_done}/${p.health.tasks_total} tasks · ${p.health.overdue} overdue</div></div></div>
  <div class="card mb"><h2>Roadmap / Gantt</h2><div class="gantt">
    ${p.milestones.map(m => `<div class="g-row"><div class="g-label">${m.done ? "✔ " : ""}${esc(m.name)}</div><div class="g-track"><div class="g-bar ${m.done ? "done" : ""}" style="left:0;width:${pos(m.due)}%" title="due ${m.due}"></div><div class="g-today" style="left:${pos(today)}%" title="today"></div></div><small class="mute" style="width:78px">${m.due}</small></div>`).join("")}</div></div>
  ${canAlloc ? `<div class="card mb"><div class="row spread"><h2>People allocation</h2><div class="row"><button class="btn ghost small" id="propose">Propose allocation</button><button class="btn small" id="confirm">Confirm allocation</button></div></div>
    <div id="alloc-out" class="small mute">${p.assignments.length ? esc(p.assignments.map(a => `${a.employee}: ${a.skill} ${a.hours_per_week}h/wk [${a.status}]`).join(" · ")) : "No assignments yet."}</div></div>` : ""}
  <div class="card mb"><h2>Sprint plan <span class="small mute">— 2-week sprints across the project window</span></h2><div class="tbl-wrap"><table><tr><th>Sprint</th><th>Window</th><th>Tasks done</th><th>Hours</th><th>Progress</th><th>Status</th></tr>${(p.sprints || []).map(sp => `<tr><td><b>Sprint ${sp.n}</b></td><td>${sp.start} → ${sp.end}</td><td>${sp.done}/${sp.tasks}</td><td>${num(sp.hours)}h</td><td style="min-width:120px"><div class="bar ${sp.status === "done" ? "ok" : sp.status === "current" ? "warn" : ""}"><i style="width:${sp.tasks ? sp.done / sp.tasks * 100 : 0}%"></i></div></td><td><span class="pill ${sp.status === "done" ? "ok" : sp.status === "current" ? "warn" : "plain"}">${sp.status}</span></td></tr>`).join("")}</table></div></div>
  <div class="card"><div class="row spread"><h2>Kanban ${canTask ? '<span class="small mute">— drag cards between columns</span>' : ""}</h2></div>
   <div class="kanban">${cols.map(([k, l]) => `<div class="col" data-status="${k}"><h4>${l} (${p.tasks.filter(t => t.status === k).length})</h4>${p.tasks.filter(t => t.status === k).map(t => `<div class="task p-${t.priority}" draggable="${canTask}" data-id="${t.id}"><div class="t">${esc(t.title)}</div><div class="meta"><span>${t.skill || "—"}</span><span>${t.est_hours}h</span>${t.due ? `<span>${t.due}</span>` : ""}${t.depends_on ? "<span>⛓ dep</span>" : ""}</div>
      <div style="margin-top:6px">${canTask ? `<select data-assign="${t.id}" aria-label="Assignee" style="width:100%;font-size:12px"><option value="">Unassigned</option>${emps.map(e => `<option value="${e.id}" ${e.id === t.assignee_id ? "selected" : ""}>${esc(e.name)}</option>`).join("")}</select>` : `<span class="small mute">${esc(t.assignee || "Unassigned")}</span>`}</div></div>`).join("")}</div>`).join("")}</div>
   ${canTask ? `<form id="addtask" class="row mt"><input id="nt-title" required minlength="2" placeholder="New task title" style="flex:1"><input id="nt-skill" placeholder="skill" style="width:90px"><input id="nt-h" type="number" min="1" placeholder="hours" style="width:80px"><button class="btn small">Add task</button></form>` : ""}</div>`;
}

/* ---------- Workforce ---------- */
PAGES.workforce = async () => {
  const wk = state.params.week || null;
  const [emps, cap, leaves, ts, projs] = await Promise.all([get("/employees"), get("/capacity?weeks=10"), get("/leaves"), get("/timesheets" + (wk ? "?week_start=" + wk : "")), can("task.write") ? get("/projects") : Promise.resolve([])]);
  const canP = can("people.write");
  PAGES.workforce.after = () => {
    $$("[data-leave]").forEach(b => b.onclick = async () => { const ok = b.dataset.ok === "1"; const r = await act(() => post(`/leaves/${b.dataset.leave}/decide`, { approve: ok }), ok ? "Leave approved — absence event emitted; capacity review created for operations" : "Leave rejected"); if (r) render(); });
    $$("[data-week]").forEach(b => b.onclick = () => { const d = new Date(ts.week_start + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + (+b.dataset.week) * 7); state.params.week = d.toISOString().slice(0, 10); render(); });
    const tf = $("#time-form"); if (tf) tf.onsubmit = async e => { e.preventDefault(); const r = await act(() => post("/time-entries", { employee_id: +$("#tm-emp").value, project_id: +$("#tm-prj").value, day: $("#tm-day").value, hours: +$("#tm-h").value }), "Time logged"); if (r) render(); };
    const f = $("#leave-form"); if (f) f.onsubmit = async e => { e.preventDefault(); const r = await act(() => post("/leaves", { employee_id: +$("#lv-emp").value, start: $("#lv-s").value, end: $("#lv-e").value, reason: $("#lv-r").value }), "Leave request recorded"); if (r) render(); };
  };
  return header("Workforce", `Capacity is calculated from hours, approved leave and confirmed assignments`) + `<div class="grid g2 mb"><div class="card"><h2>Team utilisation by week</h2>${lineChart(cap.series, "utilization", "utilisation", { pct: true, band: [.6, .9] })}<p class="small">Shaded band = healthy utilisation (60–90%).</p><p class="small mute">${esc(cap.source)}</p></div>
  <div class="card"><h2>Leave &amp; absences</h2>${leaves.slice(0, 8).map(l => `<div class="row spread small" style="margin:6px 0"><span><b>${esc(l.employee)}</b> ${l.start} → ${l.end} · <span class="pill ${l.status === "approved" ? "ok" : l.status === "pending" ? "warn" : "bad"}">${l.status}</span></span>${canP && l.status === "pending" ? `<span><button class="btn ok small" data-leave="${l.id}" data-ok="1">Approve</button> <button class="btn danger small" data-leave="${l.id}" data-ok="0">Reject</button></span>` : ""}</div>`).join("")}
  ${canP ? `<form id="leave-form" class="row mt"><select id="lv-emp">${emps.map(e => `<option value="${e.id}">${esc(e.name)}</option>`).join("")}</select><input id="lv-s" type="date" required><input id="lv-e" type="date" required><input id="lv-r" placeholder="Reason"><button class="btn small">Request</button></form>` : ""}</div></div>
  <div class="card mb"><div class="row spread"><h2>Timesheets <span class="small mute">— week of ${ts.week_start}</span></h2><div class="row"><button class="btn ghost small" data-week="-1">← Prev</button><button class="btn ghost small" data-week="1">Next →</button><span class="pill plain">${num(ts.total_hours)}h logged</span></div></div>
    ${ts.rows.length ? `<div class="tbl-wrap"><table><tr><th>Person</th><th>Project</th>${["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map(d => `<th>${d}</th>`).join("")}<th>Total</th></tr>${ts.rows.slice(0, 40).map(r => `<tr><td><b>${esc(r.employee)}</b></td><td>${esc(r.project)}</td>${r.days.map(h => `<td>${h ? num(h) : "·"}</td>`).join("")}<td><b>${num(r.total)}</b></td></tr>`).join("")}</table></div>${ts.rows.length > 40 ? `<p class="small">Showing 40 of ${ts.rows.length} rows.</p>` : ""}` : emptyState("No time logged this week", "completed-tasks")}
    ${can("task.write") ? `<form id="time-form" class="row mt"><select id="tm-emp" aria-label="Person">${emps.map(e => `<option value="${e.id}">${esc(e.name)}</option>`).join("")}</select><select id="tm-prj" aria-label="Project">${projs.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("")}</select><input id="tm-day" type="date" required max="${state.meta.today}" value="${state.meta.today}" aria-label="Day"><input id="tm-h" type="number" min="0.25" max="12" step="0.25" value="8" required style="width:80px" aria-label="Hours"><button class="btn small">Log time</button></form>` : ""}</div>
  <div class="card"><h2>People directory</h2><div class="tbl-wrap"><table><tr><th>Name</th><th>Role</th><th>Department</th><th>Skills</th><th>Util. 4w</th></tr>${emps.map(e => `<tr><td><b>${esc(e.name)}</b></td><td>${esc(e.title)}</td><td>${esc(e.department)}</td><td>${Object.entries(e.skills || {}).map(([k, v]) => `<span class="pill">${k} ${v}</span>`).join(" ")}</td><td class="${e.utilization_4w > 1 ? "red" : e.utilization_4w > .9 ? "amber" : "green"}">${pct(e.utilization_4w)}</td></tr>`).join("")}</table></div></div>`;
};

/* ---------- AI engineering ---------- */
PAGES.ai = async () => {
  const tab = state.params.tab || "models";
  const [o, c] = await Promise.all([get("/ai/overview"), get("/compute").catch(() => null)]);
  PAGES.ai.after = () => { wireTabs("tab");
    $$("[data-release]").forEach(b => b.onclick = async () => { const r = await act(() => post(`/ai/model-versions/${b.dataset.release}/request-release`), "Release request sent for approval"); if (r) render(); });
    const pf = $("#buy-form"); if (pf) pf.onsubmit = async e => { e.preventDefault(); const r = await act(() => post("/compute/purchase-request", { resource: $("#by-res").value, quantity: +$("#by-q").value, project_id: +$("#by-p").value || null, note: $("#by-n").value }), "Purchase request created — awaiting approval"); if (r) render(); };
    const uf = $("#use-form"); if (uf) uf.onsubmit = async e => { e.preventDefault(); const r = await act(() => post("/compute/usage", { resource: $("#us-res").value, quantity: +$("#us-q").value, project_id: +$("#us-p").value || null }), "Usage recorded"); if (r) { if (r.alert) toast(r.alert, "err"); render(); } };
  };
  let body = "";
  if (tab === "rel") body = await reliabilityHtml();
  if (tab === "models") body = o.models.map(m => `<div class="card mb"><div class="row spread"><h2>${esc(m.name)} <span class="pill">${m.status}</span></h2></div><p class="small mute">${esc(m.intended_use)}</p><div class="tbl-wrap"><table><tr><th>Version</th><th>Status</th><th>Dataset</th><th>Evaluation (quality · latency · $/1k)</th><th></th></tr>${m.versions.map(v => `<tr><td>${v.version}</td><td>${v.status}</td><td>${esc(v.dataset || "—")} ${v.dataset_approved === false ? '<span class="pill bad">unapproved</span>' : ""}</td><td>${v.evals.map(e => `${esc(e.benchmark)}: ${e.quality} · ${e.latency_ms}ms · $${e.cost_per_1k_usd}`).join("<br>") || "<i>no runs</i>"}</td><td>${can("ai.write") && v.status !== "released" ? `<button class="btn ghost small" data-release="${v.id}">Request release</button>` : ""}</td></tr>`).join("")}</table></div></div>`).join("") + `<p class="small mute">${esc(o.note)}</p>`;
  if (tab === "deploy") body = `<div class="grid g2"><div class="card"><h2>Customer deployments</h2><table><tr><th>Customer</th><th>Env</th><th>Status</th><th>Uptime 30d / SLA</th></tr>${o.deployments.map(d => `<tr><td>${esc(d.customer)}</td><td>${d.environment}</td><td>${d.status}</td><td class="${d.uptime_30d != null && d.uptime_30d < d.sla_uptime_target ? "red" : ""}">${d.uptime_30d ?? "n/a"}% / ${d.sla_uptime_target}%</td></tr>`).join("")}</table></div>
    <div class="card"><h2>Support cases</h2><table><tr><th>Customer</th><th>Case</th><th>Sev</th><th>Status</th></tr>${o.cases.map(x => `<tr><td>${esc(x.customer)}</td><td>${esc(x.title)}</td><td>${x.severity}</td><td>${x.status}</td></tr>`).join("")}</table></div></div>`;
  if (tab === "datasets") body = `<div class="card"><h2>Dataset lineage</h2><table><tr><th>Dataset</th><th>Version</th><th>Source</th><th>Lineage</th><th>Approved</th></tr>${o.datasets.map(d => `<tr><td>${esc(d.name)}</td><td>${d.version}</td><td>${esc(d.source)}</td><td>${esc(d.lineage)}</td><td>${d.approved ? "✔" : '<span class="pill bad">no</span>'}</td></tr>`).join("")}</table></div>`;
  if (tab === "compute") body = !c ? `<div class="empty">No access</div>` : `<div class="grid g2"><div class="card"><h2>Compute Budget Guard</h2>${hbars(c.projects.map(p => ({ label: p.project, value: p.pct_of_budget || 0, max: 120, text: `${usd(p.spent_usd)} / ${usd(p.budget_usd)} (${p.pct_of_budget ?? "n/a"}%)`, cls: p.status === "over_budget" ? "bad" : p.status === "warning" ? "warn" : "ok" })))}<p class="small mute">Alerts only — AURELIS never spends automatically. ${esc(c.source)}</p></div>
    <div class="card"><h2>Monthly compute cost</h2>${barChart(c.series.map(r => ({ label: r.month.slice(5), gpu: r.gpu, api: r.api })), ["gpu", "api"], ["#ffffff", "#ffd66b"])}
    <h3 class="mt">Compute cost per customer (last 30 days)</h3><table><tr><th>Customer</th><th>Compute</th><th>% of monthly revenue</th></tr>${(c.customers || []).slice(0, 8).map(x => `<tr><td>${esc(x.customer)}</td><td>${usd(x.compute_usd)}</td><td class="${x.compute_pct_of_revenue > 15 ? "red" : x.compute_pct_of_revenue > 8 ? "amber" : "green"}">${x.compute_pct_of_revenue ?? "n/a"}%</td></tr>`).join("")}</table>
    <h3 class="mt">Rates (configured)</h3><div class="small">${c.rates.map(r => `${esc(r.resource)}: $${r.rate_usd}/${esc(r.unit)}`).join(" · ")}</div>
    ${can("compute.write") ? `<form id="buy-form" class="row mt"><select id="by-res">${c.rates.map(r => `<option>${r.resource}</option>`).join("")}</select><input id="by-q" type="number" min="1" placeholder="qty" required style="width:80px"><input id="by-p" type="number" placeholder="project id" style="width:100px"><input id="by-n" placeholder="note"><button class="btn small">Request purchase</button></form>
    <form id="use-form" class="row mt"><select id="us-res">${c.rates.map(r => `<option>${r.resource}</option>`).join("")}</select><input id="us-q" type="number" min="0.1" step="0.1" required placeholder="qty" style="width:80px"><input id="us-p" type="number" placeholder="project id" style="width:100px"><button class="btn ghost small">Record usage</button></form>` : ""}</div></div>`;
  return header("AI Engineering", `Model portfolio, evaluation, deployments and compute economics`) + tabsHtml([["models", "Models & evals"], ["deploy", "Deployments & SLA"], ["datasets", "Datasets"], ["compute", "Compute economics"], ["rel", "Incidents & prompts"]], tab) + body;
};

/* ---------- Research ---------- */
PAGES.research = async () => {
  const r = await get("/research");
  PAGES.research.after = () => $$("[data-adv]").forEach(b => b.onclick = async () => { const x = await act(() => post(`/research/${b.dataset.adv}/advance`), "Advanced"); if (x) render(); });
  return header("Research Lab", `Research-to-product pipeline — reproducibility evidence is required before review/handoff`) + `<div class="grid" style="grid-template-columns:repeat(6,minmax(150px,1fr));overflow:auto">${r.stages.map(s => `<div class="col"><h4>${s}</h4>${r.experiments.filter(e => e.stage === s).map(e => `<div class="task"><div class="t">${esc(e.title)}</div><div class="small mute">${esc(e.hypothesis)}</div><div class="meta"><span>${e.reproducible ? "✔ reproducible" : "⚠ not reproducible"}</span></div>${can("research.write") && s !== "handoff" ? `<button class="btn ghost small mt" data-adv="${e.id}">Advance →</button>` : ""}</div>`).join("")}</div>`).join("")}</div>`;
};

/* ---------- Ops & vendors ---------- */
PAGES.ops = async () => {
  const o = await get("/ops");
  return header("Operations & Vendors", `Vendor contracts and operational checklist`) + `<div class="grid g32"><div class="card"><h2>Vendors</h2><table><tr><th>Vendor</th><th>Category</th><th>Monthly</th><th>Rating</th><th>Contract ends</th></tr>${o.vendors.map(v => `<tr><td>${esc(v.name)}</td><td>${esc(v.category)}</td><td>${usd(v.monthly_cost_usd)}</td><td>${v.rating}</td><td>${v.contract_end} ${v.flag ? `<span class="pill warn">${v.flag.replace("_", " ")}</span>` : ""} <span class="mute small">(${v.days_to_renewal}d)</span></td></tr>`).join("")}</table></div>
  <div class="card"><h2>Operational checklist</h2>${o.checklist.map(c => `<div style="margin:8px 0">${c.done ? "☑" : "☐"} ${esc(c.item)}</div>`).join("")}</div></div>`;
};

/* ---------- Customers & CRM + Commitment Intelligence ---------- */
PAGES.crm = async () => {
  const [custs, opps] = await Promise.all([get("/customers"), get("/opportunities")]);
  const stages = ["lead", "qualified", "review", "committed", "won", "declined"];
  PAGES.crm.after = () => {
    $$("[data-check]").forEach(b => b.onclick = () => commitmentModal(+b.dataset.check));
    $$("[data-mkproj]").forEach(b => b.onclick = async () => { const r = await act(() => post(`/opportunities/${b.dataset.mkproj}/create-project`), "Project created with milestones, tasks and invoice schedule"); if (r) go("projects", { id: r.id }); });
    $$("[data-quote]").forEach(b => b.onclick = async () => { const m = await act(() => post(`/opportunities/${b.dataset.quote}/draft-quote`), "Quote drafted (not sent)"); if (m) { await act(() => post(`/messages/${m.id}/submit`), "Sent to Approval Centre — nothing leaves until approved"); render(); } });
    $$("[data-cust]").forEach(r => r.onclick = () => customerModal(+r.dataset.cust));
    const f = $("#opp-form"); if (f) f.onsubmit = async e => { e.preventDefault(); const effort = {}; $("#op-eff").value.split(",").map(s => s.trim()).filter(Boolean).forEach(p => { const [k, v] = p.split(":"); effort[k.trim()] = +v; });
      const r = await act(() => post("/opportunities", { customer_id: +$("#op-c").value, title: $("#op-t").value, value_usd: +$("#op-v").value, target_date: $("#op-d").value, effort, est_gpu_hours: +$("#op-g").value || 0, est_api_mtokens: +$("#op-a").value || 0, requirements: $("#op-r").value }), "Opportunity created"); if (r) render(); };
  };
  const form = can("crm.write") ? `<div class="card mb"><h2>New opportunity</h2><form id="opp-form" class="grid g3"><select id="op-c">${custs.map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select><input id="op-t" required minlength="3" placeholder="Title"><input id="op-v" type="number" min="1" required placeholder="Expected value (USD)">
    <input id="op-d" type="date" required><input id="op-eff" placeholder="Effort hours e.g. nlp:150, ml:60, backend:90"><input id="op-g" type="number" placeholder="Est. GPU hours"><input id="op-a" type="number" placeholder="Est. API Mtokens"><input id="op-r" placeholder="Requirements"><button class="btn">Create lead</button></form></div>` : "";
  return header("Customers & CRM", `Pipeline, commitments and customers`) + form + `<div class="card mb"><h2>Opportunities</h2><div class="tbl-wrap"><table><tr><th>Opportunity</th><th>Customer</th><th>Stage</th><th>Value</th><th>Target</th><th>Actions</th></tr>
  ${opps.filter(o => stages.includes(o.stage)).map(o => `<tr><td><b>${esc(o.title)}</b></td><td>${esc(o.customer)}</td><td><span class="pill ${o.stage === "committed" ? "ok" : o.stage === "declined" ? "bad" : o.stage === "review" ? "warn" : ""}">${o.stage}</span></td><td>${usd(o.value_usd)}</td><td>${o.target_date}</td>
   <td class="row">${can("commitment.read") && ["lead", "qualified", "review"].includes(o.stage) ? `<button class="btn small" data-check="${o.id}">Commitment check</button>` : ""}${o.stage === "committed" && can("project.write") ? `<button class="btn ok small" data-mkproj="${o.id}">Create project</button>` : ""}${can("message.draft") && ["committed", "qualified", "review", "lead"].includes(o.stage) ? `<button class="btn ghost small" data-quote="${o.id}">Draft quote</button>` : ""}</td></tr>`).join("")}</table></div></div>
  <div class="card"><h2>Customers</h2><div class="tbl-wrap"><table><tr><th>Customer</th><th>Industry</th><th>Tier</th><th>Monthly revenue</th><th>Deployments</th><th>Open cases</th></tr>${custs.map(c => `<tr class="click" data-cust="${c.id}"><td><b>${esc(c.name)}</b> ${c.status === "lead" ? '<span class="pill">lead</span>' : ""}</td><td>${esc(c.industry)}</td><td>${c.tier}</td><td>${usd(c.monthly_revenue_usd)}</td><td>${c.deployments}</td><td>${c.open_cases}</td></tr>`).join("")}</table></div></div>`;
};
function modal(html) { const r = $("#modal-root"); r.innerHTML = `<div class="modal-bg" role="dialog" aria-modal="true"><div class="modal"><div class="row spread mb"><span></span><button class="icon-btn" id="m-close" aria-label="Close">✕</button></div>${html}</div></div>`; $("#m-close").onclick = closeModal; $(".modal-bg").onclick = e => { if (e.target.classList.contains("modal-bg")) closeModal(); }; }
const closeModal = () => { $("#modal-root").innerHTML = ""; };
async function customerModal(id) {
  const c = await get("/customers/" + id);
  modal(`<h1>${esc(c.name)}</h1><p class="sub">${esc(c.industry)} · ${c.tier} · monthly revenue ${usd(c.monthly_revenue_usd)}</p><div class="grid g2"><div class="card"><h3>Projects</h3>${c.projects.map(p => `<div class="small">${esc(p.name)} (${p.status})</div>`).join("") || "<i class='mute'>None</i>"}<h3 class="mt">Deployments &amp; SLA</h3>${c.deployments.map(d => `<div class="small">${d.environment} · ${d.status} · uptime ${d.uptime_30d ?? "n/a"}% (SLA ${d.sla_uptime_target}%)</div>`).join("") || "<i class='mute'>None</i>"}</div>
  <div class="card"><h3>Support cases</h3>${c.cases.map(x => `<div class="small">${esc(x.title)} — ${x.severity}/${x.status}</div>`).join("") || "<i class='mute'>None</i>"}<h3 class="mt">Messages</h3>${c.messages.map(x => `<div class="small">${esc(x.subject)} — <span class="pill">${x.status}</span></div>`).join("") || "<i class='mute'>None</i>"}</div></div>`);
}
async function commitmentModal(oid, assumptions = null, persist = true) {
  modal(loading());
  let a; try { a = await post(`/opportunities/${oid}/commitment-check`, { ...(assumptions || {}), persist }); } catch (e) { modal(`<div class="empty">${esc(e.message)}</div>`); return; }
  const opp = (await get("/opportunities")).find(o => o.id === oid); const as = a.assumptions, f = a.financials;
  const decisions = ["accept", "accept_with_conditions", "reschedule", "decline"];
  modal(`<h1>Commitment Intelligence</h1><p class="sub">${esc(opp.title)} — ${esc(opp.customer)} · ${usd(opp.value_usd)} · target ${as.target_date}</p>
  <div class="rec ${a.recommendation}">Recommendation: ${a.recommendation.replace(/_/g, " ").toUpperCase()}${a.suggested_date ? ` — deliver by ${a.suggested_date}` : ""}</div>
  <p>${esc(a.explanation)}</p><p class="small mute"><span class="ai-label">${esc(a.explanation_source)}</span> Numbers are computed by deterministic rules; a person makes the final decision.</p>
  <div class="grid g2"><div><h3>Checks</h3><div class="checks">${a.checks.map(c => `<div class="c ${c.status}"><b style="min-width:120px">${esc(c.name)}</b><span class="small">${esc(c.detail)}</span></div>`).join("")}</div>
    ${a.conditions.length ? `<h3 class="mt">Conditions</h3>${a.conditions.map(c => `<div class="step gate small">${esc(c)}</div>`).join("")}` : ""}
    <h3 class="mt">Skill coverage</h3>${hbars(Object.entries(a.coverage).map(([k, v]) => ({ label: k, value: v.ratio, max: 1, text: `${v.available}h / ${v.needed}h (${pct(v.ratio)})`, cls: v.ratio >= 1 ? "ok" : v.ratio >= .9 ? "warn" : "bad" })))}</div>
   <div><h3>Economics</h3>${f ? `<table class="small"><tr><td>Contract value</td><td>${usd(f.contract_value_usd)}</td></tr><tr><td>Labor</td><td>${usd(f.labor_usd)}</td></tr><tr><td>Compute (GPU ${usd(f.compute_breakdown.gpu_usd)} + API ${usd(f.compute_breakdown.api_usd)})</td><td>${usd(f.compute_usd)}</td></tr><tr><td>Overhead (${as.overhead_pct_of_value}%)</td><td>${usd(f.overhead_usd)}</td></tr><tr><td><b>Projected margin</b></td><td><b>${usd(f.margin_usd)} (${f.margin_pct}%)</b></td></tr></table>` : "<i>n/a</i>"}
    <h3 class="mt">What-if assumptions</h3><form id="whatif" class="grid g2 small"><label>Effort ×<input id="wi-e" type="number" step="0.1" min="0.1" value="${as.effort_multiplier}" style="width:100%"></label><label>Target date<input id="wi-d" type="date" value="${as.target_date}" style="width:100%"></label><label>GPU rate ×<input id="wi-g" type="number" step="0.1" min="0.1" value="${as.gpu_rate_multiplier}" style="width:100%"></label><label>API rate ×<input id="wi-a" type="number" step="0.1" min="0.1" value="${as.api_rate_multiplier}" style="width:100%"></label><button class="btn ghost small">Recalculate (no changes saved)</button></form>
    <details class="mt"><summary class="small mute">Assumptions, rules &amp; data sources</summary><div class="proof">${esc(JSON.stringify({ rules: a.rule_text, assumptions: as, source: a.source }, null, 2))}</div></details></div></div>
  ${can("commitment.request") && ["lead", "qualified", "review"].includes(opp.stage) ? `<div class="row mt"><label>Request founder decision: <select id="dec">${decisions.map(d => `<option ${d === a.recommendation ? "selected" : ""} value="${d}">${d.replace(/_/g, " ")}</option>`).join("")}</select></label><button class="btn" id="req">Send to Approval Centre</button></div>` : `<p class="small mute mt">${opp.stage === "review" ? "A decision is pending in the Approval Centre." : ""}</p>`}`);
  $("#whatif").onsubmit = e => { e.preventDefault(); commitmentModal(oid, { effort_multiplier: +$("#wi-e").value, target_date: $("#wi-d").value, gpu_rate_multiplier: +$("#wi-g").value, api_rate_multiplier: +$("#wi-a").value }, false); };
  const req = $("#req"); if (req) req.onclick = async () => {
    const cur = { effort_multiplier: +$("#wi-e").value, target_date: $("#wi-d").value, gpu_rate_multiplier: +$("#wi-g").value, api_rate_multiplier: +$("#wi-a").value };
    const r = await act(async () => { await post(`/opportunities/${oid}/commitment-check`, { ...cur, persist: true }); return post(`/opportunities/${oid}/request-decision`, { decision: $("#dec").value }); }, "Decision requested — the founder must approve");
    if (r) { closeModal(); render(); } };
}

/* ---------- Finance ---------- */
PAGES.finance = async () => {
  const ftab = state.params.tab || "overview";
  if (ftab === "investor") { PAGES.finance.after = () => wireTabs("tab"); return header("Finance", "Investor Readiness Center — a structured snapshot built only from internal records") + tabsHtml([["overview", "Overview"], ["investor", "Investor readiness"]], ftab) + await investorHtml(); }
  const f = await get("/finance"), rr = f.run_rate;
  PAGES.finance.after = () => { wireTabs("tab"); const x = $("#exp-form"); if (x) x.onsubmit = async e => { e.preventDefault(); const r = await act(() => post("/finance/expenses", { category: $("#ex-c").value, amount_usd: +$("#ex-a").value, description: $("#ex-d").value, project_id: +$("#ex-p").value || null }), "Expense recorded"); if (r) render(); }; };
  return header("Finance", `Budgets, invoices, project economics and runway`) + tabsHtml([["overview", "Overview"], ["investor", "Investor readiness"]], ftab) + `<div class="grid g4 mb"><div class="card kpi"><div class="l">Monthly revenue</div><div class="v">${usd(rr.monthly_revenue_usd)}</div></div><div class="card kpi"><div class="l">Monthly costs</div><div class="v">${usd(rr.monthly_costs_usd)}</div></div><div class="card kpi"><div class="l">Net / month</div><div class="v ${rr.monthly_net_usd < 0 ? "red" : "green"}">${usd(rr.monthly_net_usd)}</div></div><div class="card kpi"><div class="l">Runway</div><div class="v">${rr.runway_months ? num(rr.runway_months) + " mo" : "Not burning"}</div><div class="n">cash ${usd(rr.cash_usd)}</div></div></div>
  <div class="grid g2 mb"><div class="card"><h2>Revenue</h2>${barChart(f.revenue_series.map(r => ({ label: r.month.slice(5), invoiced: r.invoiced, paid: r.paid })), ["invoiced", "paid"], ["#ffffff", "#7ef0bf"])}</div>
  <div class="card"><h2>Project economics</h2><div class="tbl-wrap"><table><tr><th>Project</th><th>Cost to date</th><th>Projected</th><th>Margin</th><th>Invoiced</th></tr>${f.projects.map(p => `<tr><td>${esc(p.project)}</td><td>${usd(p.cost_to_date_usd)}</td><td class="${p.over_budget ? "red" : ""}">${usd(p.projected_cost_usd)}</td><td>${p.projected_margin_pct ?? "n/a"}%</td><td>${usd(p.invoiced_usd)}</td></tr>`).join("")}</table></div></div></div>
  <div class="grid g2"><div class="card"><h2>Invoices</h2><div class="tbl-wrap" style="max-height:340px"><table><tr><th>Customer</th><th>Amount</th><th>Status</th><th>Issued</th></tr>${f.invoices.slice(0, 40).map(i => `<tr><td>${esc(i.customer)}</td><td>${usd(i.amount_usd)}</td><td><span class="pill ${i.status === "paid" ? "ok" : i.status === "overdue" ? "bad" : ""}">${i.status}</span></td><td>${i.issue_date}</td></tr>`).join("")}</table></div></div>
  <div class="card"><h2>Expenses</h2>${can("finance.write") ? `<form id="exp-form" class="row mb"><input id="ex-c" required placeholder="Category" style="width:130px"><input id="ex-a" type="number" min="1" required placeholder="USD" style="width:90px"><input id="ex-p" type="number" placeholder="project id" style="width:90px"><input id="ex-d" placeholder="Description"><button class="btn small">Record</button></form>` : ""}<div class="tbl-wrap" style="max-height:300px"><table><tr><th>Date</th><th>Category</th><th>Amount</th></tr>${f.expenses.map(e => `<tr><td>${e.day}</td><td>${esc(e.category)}</td><td>${usd(e.amount_usd)}</td></tr>`).join("")}</table></div><p class="small mute">${esc(f.currency)}</p></div></div>`;
};

/* ---------- Growth ---------- */
PAGES.growth = async () => {
  const g = await get("/growth");
  return header("Growth & Marketing", `Pipeline, campaigns and revenue concentration`) + `<div class="grid g3"><div class="card"><h2>Sales funnel</h2>${hbars(g.funnel.map(f => ({ label: `${f.stage} (${f.count})`, value: f.value_usd, max: Math.max(...g.funnel.map(x => x.value_usd)), text: usd(f.value_usd) })))}</div>
  <div class="card"><h2>Campaigns</h2><table><tr><th>Campaign</th><th>Channel</th><th>Budget</th><th>Leads</th><th>$/lead</th></tr>${g.campaigns.map(c => `<tr><td>${esc(c.name)}</td><td>${c.channel}</td><td>${usd(c.budget_usd)}</td><td>${c.leads}</td><td>${c.leads ? usd(c.budget_usd / c.leads) : "n/a"}</td></tr>`).join("")}</table></div>
  <div class="card"><h2>Revenue concentration</h2>${hbars((g.concentration.shares || []).map(s => ({ label: s.customer, value: s.share_pct, max: 100, text: s.share_pct + "%", cls: s.share_pct > 30 ? "warn" : "" })))}<p class="small mute">Monthly revenue ${usd(g.run_rate.monthly_revenue_usd)} (estimate).</p></div></div>`;
};

/* ---------- Automation Studio ---------- */
const WF_TYPES = ["task", "notify", "approval", "action"];
PAGES.automation = async () => {
  const wfs = await get("/workflows"); const draft = state.params.draft;
  PAGES.automation.after = () => {
    const c = $("#compile"); if (c) c.onclick = async () => { c.disabled = true; const r = await act(() => post("/workflows/compile", { text: $("#wf-text").value })); c.disabled = false; if (r) { state.params.draft = { ...r, text: $("#wf-text").value }; render(); } };
    const readSteps = () => $$("#wf-edit [data-step]").map(el => { const o = { ...draft.definition.steps[+el.dataset.step] }; $$("[data-f]", el).forEach(f => { o[f.dataset.f] = f.type === "checkbox" ? f.checked : f.value; }); return o; });
    const ed = $("#wf-edit"); if (ed) { $$("[data-rm]").forEach(b => b.onclick = () => { draft.definition.steps = readSteps().filter((_, i) => i !== +b.dataset.rm); render(); }); $("#add-step").onclick = () => { draft.definition.steps = [...readSteps(), { type: "task", label: "New step", owner_role: "ops", requires_approval: false }]; render(); }; }
    const s = $("#save-wf"); if (s) s.onclick = async () => { if (ed) draft.definition.steps = readSteps(); const r = await act(() => post("/workflows", { description: draft.text, definition: draft.definition }), "Workflow saved as draft"); if (r) { delete state.params.draft; render(); } };
    $$("[data-wtest]").forEach(b => b.onclick = async () => { const r = await act(() => post(`/workflows/${b.dataset.wtest}/test`), "Dry-run complete"); if (r) alert("Dry run (nothing executed):\n\n" + r.steps.map(x => `${x.step}. [${x.type}] ${x.label} → ${x.outcome}`).join("\n")); render(); });
    $$("[data-wact]").forEach(b => b.onclick = async () => { const r = await act(() => post(`/workflows/${b.dataset.wact}/request-activation`), "Activation sent to Approval Centre"); if (r) render(); });
  };
  const stepHtml = (s, i) => `<div class="step ${s.requires_approval || s.type === "approval" ? "gate" : ""}"><b>${i + 1}</b><div><span class="pill">${s.type}</span> ${esc(s.label)} <span class="mute small">· owner ${esc(s.owner_role || "—")}</span> ${s.requires_approval || s.type === "approval" ? '<span class="pill warn">human approval</span>' : ""}</div></div>`;
  return header("Automation Studio", "Describe a process in plain language — AURELIS compiles an inspectable workflow. Drafts must be reviewed, tested and approved before they run.") + `
  <div class="card mb"><h2>Business Process Compiler</h2><textarea id="wf-text" aria-label="Process description" placeholder="e.g. When a customer deployment becomes degraded, create a support task for customer success, then notify the customer with an update, then ask the founder to approve any service credit over $500.">${esc(draft?.text || "")}</textarea><div class="row mt"><button class="btn" id="compile" ${can("ai.assist") ? "" : "disabled"}>Compile workflow</button><span class="small mute">Provider: ${esc(state.meta.ai_provider)}</span></div></div>
  ${draft ? `<div class="card mb"><div class="row spread"><h2>${esc(draft.definition.name)}</h2><span class="ai-label">${esc(draft.label)} · ${esc(draft.source)}</span></div>${draft.warnings.map(w => `<div class="pill warn">${esc(w)}</div>`).join("")}
    <p class="small"><b>Trigger:</b> ${esc(draft.definition.trigger)} · <b>Inputs:</b> ${esc(draft.definition.inputs.join(", "))}${draft.definition.conditions.length ? ` · <b>Conditions:</b> ${esc(draft.definition.conditions.join("; "))}` : ""}</p><div id="wf-edit">${draft.definition.steps.map((st, i) => `<div class="step ${st.requires_approval || st.type === "approval" ? "gate" : ""}" data-step="${i}"><b>${i + 1}</b><div class="row" style="flex:1"><select data-f="type" aria-label="Step type">${WF_TYPES.map(t => `<option ${t === st.type ? "selected" : ""}>${t}</option>`).join("")}</select><input data-f="label" value="${esc(st.label)}" style="flex:1;min-width:200px" aria-label="Step label"><select data-f="owner_role" aria-label="Owner">${["founder", "ops", "ai_lead", "researcher", "hr", "finance", "growth", "cs"].map(r => `<option ${r === st.owner_role ? "selected" : ""}>${r}</option>`).join("")}</select><label class="small"><input type="checkbox" data-f="requires_approval" ${st.requires_approval ? "checked" : ""}> approval</label><button class="btn ghost small" data-rm="${i}" aria-label="Remove step">✕</button></div></div>`).join("")}</div>
    <div class="row mt"><button class="btn ghost small" id="add-step">+ Add step</button><span class="small">Edit freely — customer-facing and spending steps are re-gated by policy when saved.</span></div>
    <p class="small mute"><b>Exceptions:</b> ${esc(draft.definition.exceptions.join("; "))} · <b>Audit:</b> ${esc(draft.definition.audit.join("; "))}</p>${can("workflow.write") ? '<button class="btn ok" id="save-wf">Save as draft</button>' : ""}</div>` : ""}
  <div class="card"><h2>Workflows</h2>${wfs.map(w => `<div class="card mb"><div class="row spread"><b>${esc(w.name)}</b><span class="pill ${w.status === "active" ? "ok" : w.status === "tested" ? "warn" : ""}">${w.status}</span></div><div class="small mute">${esc(w.description)}</div>${w.definition.steps.map(stepHtml).join("")}${can("workflow.write") && w.status !== "active" ? `<div class="row mt"><button class="btn ghost small" data-wtest="${w.id}">Preview / test (dry run)</button>${w.status === "tested" ? `<button class="btn small" data-wact="${w.id}">Request activation</button>` : ""}</div>` : ""}</div>`).join("") || emptyState("No workflows yet", "process")}</div>`;
};

/* ---------- Knowledge & Strategy ---------- */
PAGES.strategy = async () => {
  const tab = state.params.tab || "sim"; let body = "";
  if (tab === "board") body = await boardHtml();
  else if (tab === "kb") {
    const q = state.params.q || ""; const items = await get("/knowledge?q=" + encodeURIComponent(q));
    PAGES.strategy.after = () => { wireTabs("tab"); $("#kb-q").onchange = e => { state.params.q = e.target.value; render(); }; const f = $("#kb-form"); if (f) f.onsubmit = async e => { e.preventDefault(); const r = await act(() => post("/knowledge", { kind: $("#kb-k").value, title: $("#kb-t").value, body: $("#kb-b").value, tags: $("#kb-g").value }), "Saved to organisational memory"); if (r) render(); }; };
    body = `<div class="card mb"><div class="row"><input id="kb-q" type="search" value="${esc(q)}" placeholder="Search SOPs, decisions, lessons…" style="flex:1"></div></div>${can("knowledge.write") ? `<form id="kb-form" class="card mb row"><select id="kb-k"><option>sop</option><option>decision</option><option>lesson</option><option>customer_pref</option></select><input id="kb-t" required placeholder="Title" minlength="3"><input id="kb-b" required placeholder="Body" style="flex:1"><input id="kb-g" placeholder="tags"><button class="btn small">Add</button></form>` : ""}
    ${items.length ? items.map(k => `<div class="card mb"><span class="pill">${k.kind}</span> <b>${esc(k.title)}</b><p class="small">${esc(k.body)}</p><span class="small mute">${esc(k.tags)}</span></div>`).join("") : emptyState("No matching knowledge items", "knowledge")}`;
  } else {
    const [emps, custs, projs] = await Promise.all([get("/employees").catch(() => []), get("/customers").catch(() => []), get("/projects").catch(() => [])]);
    PAGES.strategy.after = () => { wireTabs("tab"); const sc = $("#sc"); const sync = () => { $$(".sc-p").forEach(e => e.style.display = e.dataset.s === sc.value ? "" : "none"); }; sc.onchange = sync; sync();
      $("#sim-form").onsubmit = async e => { e.preventDefault(); const s = sc.value; const params = { lose_customer: { customer_id: +$("#p-c").value }, gpu_price: { pct: +$("#p-g").value }, api_usage: { multiplier: +$("#p-a").value }, delay_project: { project_id: +$("#p-p").value, weeks: +$("#p-w").value }, employee_unavailable: { employee_id: +$("#p-e").value, weeks: +$("#p-ew").value } }[s];
        const r = await act(() => post("/simulate", { scenario: s, params })); if (r) { $("#sim-out").innerHTML = simResult(r); } }; };
    body = `<div class="card mb"><h2>Business Resilience &amp; Survival Simulator</h2><p class="small mute">What-if analysis from stored records. Read-only: it never changes live data.</p><form id="sim-form" class="row"><select id="sc" aria-label="Scenario"><option value="employee_unavailable">Key engineer unavailable</option><option value="gpu_price">GPU prices rise</option><option value="api_usage">API usage multiplies</option><option value="lose_customer">Lose a customer</option><option value="delay_project">Project delayed</option></select>
      <span class="sc-p" data-s="employee_unavailable"><select id="p-e">${emps.map(e => `<option value="${e.id}">${esc(e.name)}</option>`).join("")}</select> <input id="p-ew" type="number" value="4" min="1" style="width:70px"> weeks</span>
      <span class="sc-p" data-s="gpu_price">+<input id="p-g" type="number" value="40" min="1" style="width:70px">%</span><span class="sc-p" data-s="api_usage">×<input id="p-a" type="number" value="2" min="1" step="0.5" style="width:70px"></span>
      <span class="sc-p" data-s="lose_customer"><select id="p-c">${custs.filter(c => c.status === "active").map(c => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select></span>
      <span class="sc-p" data-s="delay_project"><select id="p-p">${projs.map(p => `<option value="${p.id}">${esc(p.name)}</option>`).join("")}</select> <input id="p-w" type="number" value="6" min="1" style="width:70px"> weeks</span><button class="btn">Run simulation</button></form></div><div id="sim-out"></div>`;
  }
  return header("Knowledge & Strategy", `Organisational memory and scenario planning`) + tabsHtml([["sim", "Resilience simulator"], ["board", "Planning board"], ["kb", "Organisational memory"]], tab) + body;
};
function simResult(r) {
  const row = (l, k, f = usd) => `<tr><td>${l}</td><td>${f(r.before[k])}</td><td>${f(r.after[k])}</td><td class="${(r.delta[k] ?? 0) < 0 ? "red" : (r.delta[k] ?? 0) > 0 ? "green" : ""}">${r.delta[k] == null ? "—" : (r.delta[k] > 0 ? "+" : "") + (f === usd ? usd(r.delta[k]) : num(r.delta[k]))}</td></tr>`;
  return `<div class="grid g2"><div class="card"><h2>Impact</h2><table><tr><th></th><th>Before</th><th>After</th><th>Δ</th></tr>${row("Monthly revenue", "monthly_revenue_usd")}${row("Monthly costs", "monthly_costs_usd")}${row("Monthly net", "monthly_net_usd")}${row("Cash", "cash_usd")}${row("Runway (months)", "runway_months", v => v == null ? "not burning" : num(v))}</table>
  <p class="small mt">Capacity in window: utilisation ${pct(r.capacity_before.utilization)} → <b>${pct(r.capacity_after.utilization)}</b></p>
  ${r.delivery_risk ? `<h3 class="mt">Delivery risk</h3><table class="small"><tr><td>Committed hours lost</td><td><b>${num(r.delivery_risk.hours_lost)}h</b></td></tr><tr><td>Coverable in-house</td><td><b>${num(r.delivery_risk.hours_coverable_in_house)}h</b></td></tr><tr><td>Uncovered</td><td class="${r.delivery_risk.uncovered_hours > 0 ? "red" : "green"}"><b>${num(r.delivery_risk.uncovered_hours)}h</b></td></tr><tr><td>Billing at risk (if uncovered work slips)</td><td><b>${usd(r.delivery_risk.revenue_at_risk_usd)}</b></td></tr></table><p class="small mute">${esc(r.delivery_risk.basis)}</p>` : ""}</div>
  <div class="card"><h2>Assumptions</h2>${r.assumptions.map(a => `<div class="small">• ${esc(a)}</div>`).join("")}<h3 class="mt">Affected</h3>${r.affected.map(a => `<div class="small">${esc(a.type)}: ${esc(a.name || a.project + " (" + a.skill + ", " + a.hours_per_week + "h/wk)")}</div>`).join("") || '<span class="small mute">None directly</span>'}<h3 class="mt">Alternatives</h3>${r.alternatives.map(a => `<div class="small">→ ${esc(a)}</div>`).join("")}<p class="small mute mt">${esc(r.note)}</p></div></div>`;
}

/* ---------- Admin & governance ---------- */
PAGES.admin = async () => {
  const tab = state.params.tab || "audit"; let body = "";
  if (tab === "audit") { const [a, v] = await Promise.all([get("/audit?limit=150"), get("/audit/verify")]);
    PAGES.admin.after = () => wireTabs("tab");
    body = `<div class="card"><div class="row spread"><h2>Audit trail (append-only, hash-chained)</h2><span class="pill ${v.valid ? "ok" : "bad"}">${v.valid ? `chain verified · ${v.checked} events` : "CHAIN BROKEN at #" + v.broken_at}</span></div><div class="tbl-wrap" style="max-height:560px"><table><tr><th>#</th><th>Time (UTC)</th><th>Actor</th><th>Action</th><th>Entity</th><th>Detail</th></tr>${a.map(e => `<tr><td>${e.id}</td><td>${e.ts.replace("T", " ")}</td><td>${esc(e.actor)}</td><td><b>${esc(e.action)}</b></td><td>${esc(e.entity)} ${e.entity_id ?? ""}</td><td class="small mute">${esc(JSON.stringify(e.detail)).slice(0, 160)}</td></tr>`).join("")}</table></div></div>`; }
  if (tab === "perm") { const p = await get("/admin/permissions"); PAGES.admin.after = () => wireTabs("tab");
    body = `<div class="grid g2"><div class="card"><h2>Roles &amp; permissions</h2><p class="small mute">Enforced by the API on every request — the UI only hides what the backend would refuse.</p>${Object.entries(p.roles).map(([r, ps]) => `<div style="margin:8px 0"><b>${r}</b><div class="small mute">${ps.join(" · ")}</div></div>`).join("")}</div>
    <div class="card"><h2>Approval gates (who can decide)</h2>${Object.entries(p.approvals).map(([k, rs]) => `<div class="small" style="margin:6px 0"><span class="pill">${k}</span> ${rs.join(", ")}</div>`).join("")}<h2 class="mt">Team roles</h2>${p.users.map(u => `<div class="small">${esc(u.name)} — ${u.role}</div>`).join("")}</div></div>`; }
  if (tab === "set") { const p = await get("/admin/permissions"); const s = p.settings;
    PAGES.admin.after = () => { wireTabs("tab"); const f = $("#set-form"); if (f) f.onsubmit = async e => { e.preventDefault(); const r = await act(() => post("/admin/settings", { autonomy_mode: $("#s-mode").value, cash_balance_usd: +$("#s-cash").value, utilization_target: +$("#s-util").value, min_margin_pct: +$("#s-margin").value }), "Settings saved (audited)"); if (r) { state.meta = await get("/meta"); render(); } };
      const rb = $("#reset"); if (rb) rb.onclick = async () => { if (!confirm("Reset the workspace to its original seeded state?")) return; const r = await act(() => post("/admin/reset"), "Workspace reset"); if (r) { await boot(); } }; };
    body = `<div class="card"><h2>Policy settings</h2><form id="set-form" class="grid g2"><label>Autonomy mode<select id="s-mode" style="width:100%">${["manual", "assisted", "supervised", "bounded"].map(m => `<option ${m === s.autonomy_mode.mode ? "selected" : ""}>${m}</option>`).join("")}</select></label><label>Cash balance (USD)<input id="s-cash" type="number" value="${s.cash_balance_usd.value}" style="width:100%"></label><label>Utilisation target<input id="s-util" type="number" step="0.01" min="0.4" max="1" value="${s.utilization_target.value}" style="width:100%"></label><label>Minimum margin %<input id="s-margin" type="number" value="${s.min_margin_pct.value}" style="width:100%"></label><button class="btn">Save</button></form>
    <p class="small mute mt">Manual: AI drafting disabled · Assisted: AI drafts for review · Supervised / Bounded: approved low-risk workflows only (all consequential actions still need approval in this MVP).</p>${state.me.role === "founder" ? '<button class="btn danger mt" id="reset">Reset workspace</button>' : ""}</div>`; }
  if (tab === "events") { const e = await get("/events"); PAGES.admin.after = () => wireTabs("tab");
    body = `<div class="card"><h2>Business event bus</h2><p class="small mute">Events publish to Amazon EventBridge when AWS mode is enabled (${state.meta.aws_enabled ? "ENABLED" : "local mode — handled in-process"}).</p><table><tr><th>#</th><th>Type</th><th>Delivery</th><th>Handled</th><th>Detail</th></tr>${e.map(x => `<tr><td>${x.id}</td><td>${esc(x.type)}</td><td>${x.delivery}</td><td>${x.handled ? "✔" : "…"}</td><td class="small mute">${esc(JSON.stringify(x.detail))}</td></tr>`).join("")}</table></div>`; }
  return header("Administration & Governance", "Access control, audit, policies and the event bus") + tabsHtml([["audit", "Audit trail"], ["perm", "Roles & gates"], ["set", "Policies"], ["events", "Event bus"]], tab) + body;
};

/* ---------- Digital Twin: Business Execution Graph ---------- */
const TWIN_COLS = [["skill", "Skills"], ["employee", "People"], ["project", "Projects"], ["customer", "Customers"], ["opportunity", "Pipeline"], ["deployment", "Deployments"], ["model", "Models"]];
const TWIN_COLOR = { ok: "#2f6bff", warn: "#e7a21b", bad: "#e2475e" };
PAGES.twin = async () => {
  const g = await get("/twin"); state.twin = g; const sel = state.params.node || null;
  const hidden = new Set(state.params.hide || []); const critical = !!state.params.critical;
  // layout: layered columns, ordered by barycentre of neighbours to reduce crossings
  const byType = {}; g.nodes.forEach(n => (byType[n.type] = byType[n.type] || []).push(n));
  const adj = {}; g.edges.forEach(e => { (adj[e.source] = adj[e.source] || []).push(e.target); (adj[e.target] = adj[e.target] || []).push(e.source); });
  const rank = {}; const order = t => { const L = byType[t] || []; L.forEach(n => { const r = (adj[n.id] || []).filter(x => rank[x] != null).map(x => rank[x]); n._b = r.length ? r.reduce((a, b) => a + b, 0) / r.length : 1e9; }); L.sort((a, b) => a._b - b._b || a.label.localeCompare(b.label)); L.forEach((n, i) => rank[n.id] = i); };
  const sev = { bad: 0, warn: 1, ok: 2 }; (byType.project || []).sort((a, b) => sev[a.status] - sev[b.status] || a.label.localeCompare(b.label)).forEach((n, i) => rank[n.id] = i);
  ["customer", "employee", "skill", "opportunity", "deployment", "model"].forEach(order);
  // pipeline and deployments share a column
  const cols = [["skill"], ["employee"], ["project"], ["customer"], ["opportunity", "deployment"], ["model"]];
  const colTitle = ["Skills", "People", "Projects", "Customers", "Pipeline · Deployments", "Models"];
  const NW = 160, NH = 24, GAP = 32, CW = 186, TOP = 44;
  const pos = {}; let H = 0;
  cols.forEach((types, ci) => { let y = TOP; types.forEach((t, ti) => { if (ti) y += 18; (byType[t] || []).forEach(n => { pos[n.id] = { x: 16 + ci * CW, y }; y += GAP; }); }); H = Math.max(H, y); });
  const W = 16 + cols.length * CW;
  const visible = n => !hidden.has(n.type) && (!critical || n.status !== "ok" || n.id === sel);
  let edges = "", nodes = "";
  g.edges.forEach(e => { const a = pos[e.source], b = pos[e.target]; if (!a || !b) return; const na = g.nodes.find(n => n.id === e.source), nb = g.nodes.find(n => n.id === e.target); if (!visible(na) || !visible(nb)) return;
    const [l, r] = a.x <= b.x ? [a, b] : [b, a]; const x1 = l.x + NW, y1 = l.y + NH / 2, x2 = r.x, y2 = r.y + NH / 2, mx = (x1 + x2) / 2;
    const w = e.kind === "assignment" ? Math.min(1 + (e.weight || 0) / 8, 5) : 1.2; const col = e.kind === "assignment" ? "#9db6f2" : e.kind === "skill" ? "#c6d3f0" : "#b5c6ea";
    edges += `<path class="te" data-a="${e.source}" data-b="${e.target}" d="M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}" fill="none" stroke="${col}" stroke-width="${w}" stroke-opacity=".85"><title>${esc(e.kind)}: ${esc(e.label)}</title></path>`; });
  g.nodes.forEach(n => { const p = pos[n.id]; if (!p || !visible(n)) return; const m = n.metrics;
    const tip = `${n.label} (${n.type}) — ${n.status}\n` + Object.entries(m).filter(([k, v]) => v != null && typeof v !== "object").map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join("\n");
    const lbl = n.label.length > 23 ? n.label.slice(0, 22) + "…" : n.label;
    nodes += `<g class="tn" data-id="${n.id}" tabindex="0" role="button" aria-label="${esc(n.label)}"><title>${esc(tip)}</title><rect class="body" x="${p.x}" y="${p.y}" width="${NW}" height="${NH}" rx="7" fill="${TWIN_COLOR[n.status]}" stroke="${n.id === sel ? "#0f1d3d" : "none"}" stroke-width="2.5"/><text x="${p.x + 9}" y="${p.y + 16}" style="fill:#fff;font-weight:600">${esc(lbl)}</text></g>`; });
  const heads = colTitle.map((t, i) => `<text class="colhead" x="${16 + i * CW}" y="24">${t}</text>`).join("");
  const svg = `<svg viewBox="0 0 ${W} ${H + 10}" width="${W}" height="${H + 10}" role="img" aria-label="Business execution graph">${heads}<g>${edges}</g><g>${nodes}</g></svg>`;
  const typeCount = t => g.counts[t] || 0;
  PAGES.twin.after = () => {
    $$(".tn").forEach(el => { el.onclick = () => selectTwinNode(el.dataset.id); el.onkeydown = e => { if (e.key === "Enter") selectTwinNode(el.dataset.id); }; });
    $$("[data-hide]").forEach(b => b.onclick = () => { const h = new Set(state.params.hide || []); h.has(b.dataset.hide) ? h.delete(b.dataset.hide) : h.add(b.dataset.hide); state.params.hide = [...h]; render(); });
    $("#tw-crit").onclick = () => { state.params.critical = !state.params.critical; render(); };
    $("#tw-refresh").onclick = () => render(); $("#tw-clear").onclick = () => { state.params.node = null; render(); };
    $("#tw-find").oninput = e => { const q = e.target.value.toLowerCase(); $$(".tn").forEach(n => n.classList.toggle("dim", q.length > 1 && !n.getAttribute("aria-label").toLowerCase().includes(q))); };
    clearInterval(state.timer); state.timer = setInterval(() => { if (state.route === "twin" && !document.hidden && !$("#modal-root").innerHTML) refreshTwinStatus(); }, 30000);
    if (sel) selectTwinNode(sel, true);
  };
  return header("Digital Twin", `A live model of NUVIO AI — every customer, project, person, skill, deployment and model, connected exactly as the records say. Click any node to see what depends on it, then run a what-if without touching live data.`) + `
  <div class="stat-strip">${TWIN_COLS.map(([t, l]) => `<div class="card"><div class="l">${l}</div><div class="v">${typeCount(t)}</div></div>`).join("")}</div>
  <div class="row mb"><input id="tw-find" type="search" placeholder="Find in twin…" style="width:220px">${TWIN_COLS.map(([t, l]) => `<button class="btn small chip-toggle ${hidden.has(t) ? "off" : ""}" data-hide="${t}" aria-pressed="${!hidden.has(t)}">${l}</button>`).join("")}
    <button class="btn small ${critical ? "" : "ghost"}" id="tw-crit">${critical ? "Showing at-risk only" : "Show at-risk only"}</button><button class="btn ghost small" id="tw-clear">Clear selection</button><button class="btn ghost small" id="tw-refresh">↻ Refresh</button></div>
  <div class="legend"><span><i style="background:${TWIN_COLOR.ok}"></i>healthy</span><span><i style="background:${TWIN_COLOR.warn}"></i>watch</span><span><i style="background:${TWIN_COLOR.bad}"></i>critical</span><span>edge thickness = committed hours/week</span><span id="tw-asof">as of ${g.as_of} · ${g.nodes.length} nodes · ${g.edges.length} links · auto-refresh 30s</span></div>
  <div class="twin-wrap"><div class="twin-canvas">${svg}</div>
  <aside id="tw-panel" class="card twin-drawer" hidden aria-live="polite"></aside></div>
  <p class="small mute mt">Twin health: ${g.status.ok || 0} healthy · ${g.status.warn || 0} watch · ${g.status.bad || 0} critical. Click a node to open the impact explorer. Source: ${esc(g.source)}</p><div id="tw-sim" class="mt"></div>`;
};
async function refreshTwinStatus() { try { const g = await get("/twin"); g.nodes.forEach(n => { const r = $(`.tn[data-id="${n.id}"] rect`); if (r) r.setAttribute("fill", TWIN_COLOR[n.status]); }); $("#tw-asof").textContent = `as of ${g.as_of} · refreshed ${new Date().toLocaleTimeString()} · ${g.nodes.length} nodes`; } catch (e) { /* keep last view */ } }
async function selectTwinNode(id, quiet) {
  state.params.node = id; const panel = $("#tw-panel"); panel.hidden = false; panel.innerHTML = loading();
  let r; try { r = await get("/twin/impact?node=" + encodeURIComponent(id)); } catch (e) { panel.innerHTML = err(e); return; }
  const keep = new Set([id, ...r.affected.map(a => a.id)]);
  $$(".tn").forEach(n => { n.classList.toggle("dim", !keep.has(n.dataset.id)); const rc = $("rect", n); rc.setAttribute("stroke", n.dataset.id === id ? "#0f1d3d" : "none"); });
  $$(".te").forEach(e => e.classList.toggle("dim", !(keep.has(e.dataset.a) && keep.has(e.dataset.b))));
  const groups = {}; r.affected.forEach(a => (groups[a.type] = groups[a.type] || []).push(a));
  const fmt = (k, v) => /usd/.test(k) ? usd(v) : /utilization|share$/.test(k) && v <= 1.5 ? pct(v) : typeof v === "object" ? esc(JSON.stringify(v)) : esc(v);
  panel.innerHTML = `<div class="row spread"><span class="small mute" style="text-transform:uppercase;letter-spacing:.07em">Impact explorer</span><button class="btn ghost small" id="tw-x" aria-label="Close impact explorer">✕</button></div><div class="row spread mt"><h2 style="margin:0">${esc(r.node.label)}</h2><span class="pill ${r.node.status === "ok" ? "ok" : r.node.status}">${esc(r.node.type)}</span></div>
   <p class="small">${esc(r.summary)}</p>
   <table class="small">${Object.entries(r.metrics).map(([k, v]) => `<tr><td class="mute">${esc(k.replace(/_/g, " "))}</td><td><b>${v == null ? "n/a" : fmt(k, v)}</b></td></tr>`).join("")}</table>
   ${r.notes.length ? `<h3 class="mt">Signals</h3>${r.notes.map(n => `<div class="small">• ${esc(n)}</div>`).join("")}` : ""}
   <h3 class="mt">Depends on this (${r.affected.length})</h3><div style="max-height:260px;overflow:auto">${Object.entries(groups).map(([t, L]) => `<div class="small mute" style="margin-top:6px;text-transform:uppercase;letter-spacing:.06em">${esc(t)}</div>${L.map(a => `<div class="small row" style="gap:6px;cursor:pointer" data-jump="${a.id}"><span class="dot ${a.status === "ok" ? "green" : a.status === "warn" ? "amber" : "red"}"></span><b>${esc(a.label)}</b> <span class="mute">${esc(a.reason)}</span></div>`).join("")}`).join("") || '<span class="small mute">Nothing downstream.</span>'}</div>
   ${r.simulate && can("simulate") ? `<button class="btn mt" id="tw-whatif">Run what-if in the twin</button>` : ""}
   <p class="small mute mt">${esc(r.method)} Read-only.</p>`;
  $("#tw-x").onclick = () => { state.params.node = null; panel.hidden = true; $$(".tn,.te").forEach(x => x.classList.remove("dim")); $$(".tn rect").forEach(x => x.setAttribute("stroke", "none")); };
  $$("[data-jump]", panel).forEach(el => el.onclick = () => selectTwinNode(el.dataset.jump));
  const wi = $("#tw-whatif"); if (wi) wi.onclick = async () => { wi.disabled = true; const s = await act(() => post("/simulate", r.simulate)); wi.disabled = false; if (s) { $("#tw-sim").innerHTML = `<h2 style="color:var(--ink)">What-if: ${esc(r.simulate.scenario.replace(/_/g, " "))} — ${esc(r.node.label)}</h2>` + simResult(s); $("#tw-sim").scrollIntoView({ behavior: "smooth" }); } };
}

/* ---------- Sticky-note planning board ---------- */
async function boardHtml() {
  const b = state.params.board || "ideas"; const notes = await get("/notes?board=" + b);
  PAGES.strategy.after = () => {
    wireTabs("tab"); $$("[data-board]").forEach(x => x.onclick = () => { state.params.board = x.dataset.board; render(); });
    const f = $("#note-form"); if (f) f.onsubmit = async e => { e.preventDefault(); const r = await act(() => post("/notes", { board: b, text: $("#nt-text").value, color: $("#nt-color").value, x: 20 + Math.random() * 300, y: 20 + Math.random() * 200 })); if (r) render(); };
    $$(".note").forEach(n => {
      n.onpointerdown = e => { if (e.target.tagName === "BUTTON") return; const area = $(".board").getBoundingClientRect(); const ox = e.clientX - n.offsetLeft, oy = e.clientY - n.offsetTop; n.setPointerCapture(e.pointerId);
        n.onpointermove = ev => { n.style.left = Math.max(0, Math.min(area.width - 190, ev.clientX - ox)) + "px"; n.style.top = Math.max(0, Math.min(area.height - 90, ev.clientY - oy)) + "px"; };
        n.onpointerup = async () => { n.onpointermove = null; if (can("notes.write")) await act(() => patch("/notes/" + n.dataset.id, { x: n.offsetLeft, y: n.offsetTop })); }; };
      const del = $("button", n); if (del) del.onclick = async () => { const r = await act(() => api("DELETE", "/notes/" + n.dataset.id), "Note removed"); if (r) render(); }; });
  };
  return `<div class="card"><div class="row spread mb"><div class="row">${[["ideas", "Ideas"], ["risks", "Risks"], ["retro", "Sprint retro"]].map(([k, l]) => `<button class="btn small ${b === k ? "" : "ghost"}" data-board="${k}">${l}</button>`).join("")}</div>
    ${can("notes.write") ? `<form id="note-form" class="row"><input id="nt-text" required maxlength="300" placeholder="Add a sticky note…" style="width:260px"><select id="nt-color"><option>yellow</option><option>blue</option><option>green</option><option>pink</option></select><button class="btn small">Add</button></form>` : ""}</div>
    <div class="board">${notes.map(n => `<div class="note ${n.color}" data-id="${n.id}" style="left:${n.x}px;top:${n.y}px">${esc(n.text)}<small>${esc(n.author)}</small>${n.author === state.me.name || state.me.role === "founder" ? '<button aria-label="Remove note">✕</button>' : ""}</div>`).join("") || '<div class="empty" style="margin:40px">Empty board — add the first note.</div>'}</div><p class="small mute">Drag notes to arrange them; positions are saved for everyone.</p></div>`;
}

/* ---------- Investor readiness ---------- */
async function investorHtml() {
  const r = await get("/investor"); const sections = [...new Set(r.items.map(i => i.section))];
  const fmtV = (i) => i.value == null ? "not available" : Array.isArray(i.value) ? i.value.join(", ") || "none" : typeof i.value === "object" ? Object.entries(i.value).map(([k, v]) => `${k}: ${v}`).join(" · ") : /%|share|growth|CMGR/i.test(i.label) ? i.value + "%" : /revenue|MRR|Cash|burn/i.test(i.label) ? usd(i.value) : num(i.value);
  return `<div class="grid g4 mb"><div class="card kpi"><div class="l">Data completeness</div><div class="v">${r.completeness_pct}%</div></div><div class="card kpi"><div class="l">Verified</div><div class="v">${r.verified}</div></div><div class="card kpi"><div class="l">Estimated</div><div class="v">${r.estimated}</div></div><div class="card kpi"><div class="l">Missing</div><div class="v">${r.missing}</div></div></div>
  <div class="grid g2">${sections.map(s => `<div class="card"><h2>${esc(s)}</h2><table>${r.items.filter(i => i.section === s).map(i => `<tr><td>${esc(i.label)}<div class="small mute">${esc(i.source)}</div></td><td><b>${esc(fmtV(i))}</b></td><td><span class="pill ${i.status === "verified" ? "ok" : i.status === "estimated" ? "warn" : "bad"}">${i.status}</span></td></tr>`).join("")}</table></div>`).join("")}</div><p class="small mute mt">${esc(r.note)}</p>`;
}

/* ---------- AI reliability & prompt registry ---------- */
async function reliabilityHtml() {
  const r = await get("/ai/reliability");
  setTimeout(() => {
    $$("[data-inc]").forEach(f => f.onsubmit = async e => { e.preventDefault(); const x = await act(() => post(`/ai/incidents/${f.dataset.inc}/update`, { note: $("input", f).value, status: $("select", f).value || null }), "Incident timeline updated"); if (x) render(); });
    $$("[data-promote]").forEach(b => b.onclick = async () => { const x = await act(() => post(`/ai/prompts/${b.dataset.promote}/promote`), "Prompt promoted; previous release retired"); if (x) render(); });
  });
  return `<div class="grid g2"><div class="card"><h2>AI Incident &amp; Reliability Center</h2>${r.incidents.map(i => `<div class="mb" style="border-bottom:1px solid var(--line);padding-bottom:12px"><div class="row spread"><b>${esc(i.title)}</b><span><span class="pill bad">${i.severity}</span> <span class="pill ${i.status === "resolved" ? "ok" : i.status === "mitigated" ? "warn" : "bad"}">${i.status}</span></span></div>
    <div class="small mute">Owner ${esc(i.owner || "—")} · impact: ${esc(i.customer_impact)}</div>${i.timeline.map(t => `<div class="small">• <span class="mute">${esc(t.ts.replace("T", " "))}</span> ${esc(t.note)} <span class="mute">— ${esc(t.by)}</span></div>`).join("")}
    ${i.post_actions.length ? `<div class="small mt"><b>Post-incident actions:</b> ${esc(i.post_actions.join("; "))}</div>` : ""}
    ${can("ai.write") && i.status !== "resolved" ? `<form class="row mt" data-inc="${i.id}"><input required minlength="2" placeholder="Timeline update" style="flex:1"><select><option value="">keep status</option><option>mitigated</option><option>resolved</option></select><button class="btn small">Add</button></form>` : ""}</div>`).join("") || emptyState("No incidents — all deployments healthy", "secure-server")}</div>
  <div class="card"><h2>Prompt Registry</h2><table><tr><th>Prompt</th><th>Ver.</th><th>Owner</th><th>Tests</th><th>Pass</th><th>Status</th><th></th></tr>${r.prompts.map(p => `<tr><td>${esc(p.name)}<div class="small mute">${esc(p.change_note)}</div></td><td>${p.version}</td><td>${esc(p.owner || "—")}</td><td>${p.test_cases}</td><td class="${p.pass_rate == null ? "" : p.pass_rate >= .9 ? "green" : "red"}">${p.pass_rate == null ? "n/a" : pct(p.pass_rate)}</td><td><span class="pill ${p.status === "released" ? "ok" : p.status === "retired" ? "" : "warn"}">${p.status}</span></td><td>${can("ai.write") && ["draft", "evaluated"].includes(p.status) ? `<button class="btn small" data-promote="${p.id}">Promote</button>` : ""}</td></tr>`).join("")}</table><p class="small mute">Release bar: ≥10 test cases and ≥90% pass rate. Promotion retires the previous release.</p></div></div>`;
}

/* ---------- Features & AWS architecture ---------- */
const STATUS_PILL = { live: ["ok", "Live"], "aws-ready": ["warn", "AWS-ready"], roadmap: ["plain", "Roadmap"] };
PAGES.features = async () => {
  const [f, im] = await Promise.all([get("/features"), get("/impact").catch(() => null)]); const ftab = state.params.ftab || "features";
  const pill = st => `<span class="pill ${STATUS_PILL[st][0]}">${STATUS_PILL[st][1]}</span>`;
  const awsImg = k => `/static/assets/aws/${k}.svg`; const byKey = Object.fromEntries(f.aws.map(a => [a.key, a]));
  const feats = `<div class="grid g3">${f.features.map(x => `<div class="card feat"><div class="row spread"><span class="fi">${icon(x.icon, 20)}</span>${pill(x.status)}</div><h3>${esc(x.name)}</h3><ul>${x.points.map(p => `<li>${esc(p)}</li>`).join("")}</ul>${x.route && can(x.perm) ? `<div class="mt"><button class="btn ghost small" data-go="${x.route}">Open ${icon("arrow-right", 14)}</button></div>` : ""}</div>`).join("")}</div>`;
  const arch = `<div class="flow">${f.flow.map((k, i) => `<span class="stp"><img src="${awsImg(k)}" alt="">${esc(byKey[k].name)}</span>${i < f.flow.length - 1 ? `<span class="arr">${icon("arrow-right", 18)}</span>` : ""}`).join("")}</div>
    <p class="small mute">AWS mode is currently <b>${f.aws_enabled ? "on" : "off"}</b>. ${f.aws_enabled ? "Events publish to EventBridge and AI calls go to Bedrock." : "Everything runs in-process with the same code paths; set AURELIS_AWS_ENABLED=1 to route events and AI through AWS."}</p>
    <div class="arch mt">${f.aws.map(a => `<div class="svc"><img src="${awsImg(a.key)}" alt=""><div><b>${esc(a.name)}</b><small>${esc(a.role)}</small><div style="margin-top:6px">${pill(a.status)}</div></div></div>`).join("")}</div>
    <p class="small mute mt">AWS architecture icons © Amazon Web Services, used per the AWS icon guidelines.</p>`;
  return header("Features & AWS Architecture", `${f.features.length} capabilities · ${f.counts.live} live today — every one wired to the same data, permissions and audit trail.`, `<span class="pill ok">${f.counts.live} live</span><span class="pill warn">${f.aws.filter(a => a.status === "aws-ready").length} AWS-ready services</span><span class="pill plain">${f.counts.roadmap + f.aws.filter(a => a.status === "roadmap").length} on roadmap</span>`)
    + (im ? `<div class="grid g4 mb">${[
      ["zap", "Commitment check", im.commitment_check ? im.commitment_check.elapsed_ms + " ms" : "n/a", im.commitment_check ? `${im.commitment_check.checks} rule checks · measured live` : "no open opportunity"],
      ["badge-check", "Actions held for a human", im.approvals.total, `${im.approvals.approved} approved · ${im.approvals.rejected} rejected · ${im.approvals.held_for_human} pending`],
      ["target", "Tasks with owner + date", (im.tasks.owner_and_date_pct ?? "n/a") + "%", `${im.tasks.total} active tasks · ${im.tasks.with_dependencies} with dependencies`],
      ["layers", "Modules in one flow", im.connected_modules_in_core_flow, `no hand-offs · ${im.audit_events} audit events recorded`]
    ].map(([ic, l, v, n]) => `<div class="card kpi"><div class="l">${icon(ic, 14)}${l}</div><div class="v">${v}</div><div class="n">${n}</div></div>`).join("")}</div>` : "")
    + tabsHtml([["features", "All features"], ["aws", "AWS architecture"]], ftab) + (ftab === "aws" ? arch : feats);
};
PAGES.features.after = () => wireTabs("ftab");

/* ---------- command palette, AI command bar, boot ---------- */
const ACTIONS = () => NAV.filter(n => !n[0].startsWith("§") && can(n[3])).map(n => ({ label: "Go to " + n[1], run: () => go(n[0]) }));
function openPalette() {
  const root = $("#palette-root"); root.innerHTML = `<div class="modal-bg" id="pal-bg"><div class="palette" role="dialog" aria-label="Command palette"><input id="pal-in" placeholder="Search projects, people, customers, models, or jump to a page…" autocomplete="off"><ul id="pal-list"></ul></div></div>`;
  const inp = $("#pal-in"), list = $("#pal-list"); let items = [], sel = 0;
  const draw = () => { list.innerHTML = items.map((it, i) => `<li class="${i === sel ? "sel" : ""}" data-i="${i}">${esc(it.label)}</li>`).join("") || '<li class="mute">No results</li>'; $$("li[data-i]", list).forEach(li => li.onclick = () => choose(+li.dataset.i)); };
  const choose = i => { const it = items[i]; if (it) { root.innerHTML = ""; it.run(); } };
  const refresh = async () => { const q = inp.value.trim(); let found = []; if (q.length > 1) { try { found = (await get("/search?q=" + encodeURIComponent(q))).map(r => ({ label: `${r.type}: ${r.label}`, run: () => go(r.route, r.type === "project" ? { id: r.id } : {}) })); } catch (e) { /* ignore */ } }
    items = [...found, ...ACTIONS().filter(a => a.label.toLowerCase().includes(q.toLowerCase()))].slice(0, 12); sel = 0; draw(); };
  inp.oninput = refresh; inp.onkeydown = e => { if (e.key === "ArrowDown") { sel = Math.min(sel + 1, items.length - 1); draw(); e.preventDefault(); } else if (e.key === "ArrowUp") { sel = Math.max(sel - 1, 0); draw(); e.preventDefault(); } else if (e.key === "Enter") choose(sel); else if (e.key === "Escape") root.innerHTML = ""; };
  $("#pal-bg").onclick = e => { if (e.target.id === "pal-bg") root.innerHTML = ""; }; inp.focus(); refresh();
}
async function aiCommand(text) {
  modal(loading()); try { const r = await post("/ai/command", { text });
    if (r.intent === "workflow_draft") { state.params = { draft: { ...r, text } }; closeModal(); return go("automation", { draft: { ...r, text } }); }
    modal(`<h2><span class="ai-label">${esc(r.label || "AURELIS")}</span></h2><p>${esc(r.text || "")}</p>${(r.options || []).map(o => `<div class="card mb row spread"><span>${esc(o.title)} — ${esc(o.customer)}</span><button class="btn small" data-chk="${o.id}">Commitment check</button></div>`).join("")}`);
    $$("[data-chk]").forEach(b => b.onclick = () => commitmentModal(+b.dataset.chk)); } catch (e) { modal(`<div class="empty">${esc(e.message)}</div>`); }
}
async function boot() {
  state.personas = await get("/personas").catch(() => []); state.meta = await get("/meta");
  if (!state.personas.find(p => String(p.id) === state.persona)) state.persona = String(state.personas[0]?.id || 1);
  $("#persona-select").innerHTML = state.personas.map(p => `<option value="${p.id}" ${String(p.id) === state.persona ? "selected" : ""}>${esc(p.name)} — ${esc(p.title)}</option>`).join("");
  state.me = await get("/me"); $("#approvals-count").textContent = state.me.pending_approvals; $("#cmd-ico").innerHTML = icon("sparkles", 18);
  $("#meta-foot").innerHTML = `AI: ${esc(state.meta.ai_provider)} · AWS: ${state.meta.aws_enabled ? "live" : "local mode"}<br>Autonomy: ${esc(state.meta.autonomy_mode)} · ${state.meta.today}`;
  const hash = location.hash.replace("#", ""); if (PAGES[hash] && can((NAV.find(n => n[0] === hash) || [])[3])) state.route = hash; else if (!can((NAV.find(n => n[0] === state.route) || [])[3])) state.route = "overview";
  renderNav(); render();
}
document.addEventListener("click", e => { const a = e.target.closest("nav a[data-route]"); if (a) go(a.dataset.route); });
document.addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); } if (e.key === "Escape") closeModal(); if (e.key === "Enter" && e.target.matches("nav a")) go(e.target.dataset.route); });
$("#persona-select").onchange = async e => { state.persona = e.target.value; localStorage.setItem("persona", state.persona); state.params = {}; await boot(); toast("Switched persona — permissions are enforced by the API", "ok"); };
$("#palette-btn").onclick = openPalette; $("#approvals-btn").onclick = () => go("approvals"); $("#menu-btn").onclick = () => $("#sidebar").classList.toggle("open");
$("#cmdbar").onsubmit = e => { e.preventDefault(); const t = $("#cmd-input").value.trim(); if (t.length >= 3) aiCommand(t); };
boot().catch(e => { $("#main").innerHTML = err(e); });
