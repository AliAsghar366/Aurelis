/* Home page: sign-up, demo accounts and motion (Motion — motion.dev). All content comes from the API. */
(() => {
  const { animate, inView, stagger, scroll } = window.Motion || {};
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const BLURB = {
    founder: "Sees everything and makes the final call on customer commitments, hires and messages.",
    ops: "Plans projects and capacity, confirms allocations and activates workflows.",
    ai_lead: "Owns models, evaluations and compute, and approves model releases.",
    researcher: "Runs experiments and keeps research notes linked to projects.",
    hr: "Handles attendance, onboarding, training and the hiring pipeline.",
    finance: "Tracks cash, spend and margin, and approves purchases.",
    growth: "Manages leads and campaigns, and requests commitment checks.",
    cs: "Looks after customers, deployments and support follow-ups."
  };
  const FEATURES = [
    ["dashboard", "Founder command centre", "Cash, delivery risk and approvals on one screen, always from live records."],
    ["connected-world", "Business digital twin", "Customers, projects, people and compute as one graph. Click anything to see what depends on it."],
    ["approve", "Approval centre", "High-impact actions wait for the right person, then run and are logged."],
    ["data-trends", "Commitment intelligence", "Margin, capacity and risk checked before you say yes to a deal."],
    ["secure-server", "Tamper-evident audit", "Every action is hash-chained, and one click verifies the whole trail."],
    ["artificial-intelligence", "AI that explains, rules that decide", "Models draft and narrate. Deterministic rules and humans make the decisions."]
  ];
  const AWS = [["eventbridge", "EventBridge", "Business events"], ["lambda", "Lambda", "Re-checks capacity"], ["machine-learning", "Bedrock", "Drafts & explains"], ["rds", "RDS PostgreSQL", "System of record"],
    ["s3", "S3", "Audit exports"], ["cloudwatch", "CloudWatch", "Dashboards & alarms"]];

  function renderStatic() {
    $$("#stage .ci").forEach(el => { const n = el.textContent.replace("ICON:", ""); el.innerHTML = typeof icon === "function" ? icon(n, 16) : ""; });
    $("#l-feature-grid").innerHTML = FEATURES.map(([img, t, d]) => `<article class="l-card reveal" data-r><img src="/static/assets/illustrations/${img}.svg" alt="" loading="lazy"><h3>${esc(t)}</h3><p>${esc(d)}</p></article>`).join("");
    $("#l-flow").innerHTML = AWS.map(([k, n, d], i) => `<div class="l-step reveal" data-r><img src="/static/assets/aws/${k}.svg" alt=""><b>${esc(n)}</b><small>${esc(d)}</small></div>${i < AWS.length - 1 ? '<span class="l-arrow reveal" data-r aria-hidden="true">→</span>' : ""}`).join("");
  }

  async function loadData() {
    const [features, personas, roles] = await Promise.all([
      fetch("/api/features").then(r => r.json()).catch(() => null),
      fetch("/api/personas").then(r => r.json()).catch(() => []),
      fetch("/api/signup/roles").then(r => r.json()).catch(() => [])]);
    const demos = personas.slice(0, 8);
    $("#l-demos-grid").innerHTML = demos.map(p => `<article class="l-demo reveal" data-r><div class="l-avatar" aria-hidden="true">${esc(p.name.split(" ").map(w => w[0]).slice(0, 2).join(""))}</div>
      <div><b>${esc(p.name)}</b><div class="role">${esc(p.title)}</div></div><span class="pill plain">${esc(p.role.replace("_", " "))}</span><p>${esc(BLURB[p.role] || "")}</p>
      <button class="btn small" data-enter="${p.id}">Enter as ${esc(p.name.split(" ")[0])}</button></article>`).join("") || '<div class="small mute">Demo accounts are loading — refresh in a moment.</div>';
    $("#su-role").innerHTML = '<option value="" disabled selected>Choose your role…</option>' + roles.map(r => `<option value="${esc(r.role)}">${esc(r.title)}</option>`).join("");
    const live = features ? features.counts.live : 0, svc = features ? features.aws.length : 9;
    const stats = [[live, "live modules"], [personas.length || 8, "team members"], [svc, "AWS services in the design"], [100, "% of actions audited"]];
    $("#l-stats").innerHTML = stats.map(([n, l]) => `<div class="l-stat reveal" data-r><b data-count="${n}">${n}</b><span>${esc(l)}</span></div>`).join("");
    $$("[data-enter]").forEach(b => b.onclick = () => enter(b.dataset.enter));
    motionInit();
  }

  /* pointer tilt: the stage rotates a few degrees toward the cursor; billboard cards keep facing the viewer */
  function tilt() {
    const art = $("#l-art"), st = $("#stage"); if (!art || !st) return;
    const base = { rx: 56, rz: -36 }, cur = { ...base }, tgt = { ...base }; let raf = 0, idle = 0;
    art.addEventListener("pointermove", e => { const r = art.getBoundingClientRect(); const px = (e.clientX - r.left) / r.width - .5, py = (e.clientY - r.top) / r.height - .5;
      tgt.rx = base.rx - py * 14; tgt.rz = base.rz + px * 22; kick(); });
    art.addEventListener("pointerleave", () => { tgt.rx = base.rx; tgt.rz = base.rz; kick(); });
    function kick() { if (!raf) raf = requestAnimationFrame(step); }
    function step(t) {
      idle += .004; const drift = Math.sin(idle) * 2.5;   // slow ambient sway
      cur.rx += (tgt.rx - cur.rx) * .08; cur.rz += (tgt.rz + drift - cur.rz) * .06;
      st.style.setProperty("--rx", cur.rx.toFixed(2) + "deg"); st.style.setProperty("--rz", cur.rz.toFixed(2) + "deg");
      raf = document.body.classList.contains("landing-on") ? requestAnimationFrame(step) : 0;
    }
    window.addEventListener("landing-shown", kick); kick();
  }

  function enter(id) { document.body.style.pointerEvents = "none"; window.enterApp(id).finally(() => { document.body.style.pointerEvents = ""; }); }

  $("#signup-form").onsubmit = async e => {
    e.preventDefault(); const f = e.target, msg = $("#su-msg"), btn = $("#su-btn"); msg.className = "msg"; msg.textContent = "";
    const body = { name: f.name.value.trim(), email: f.email.value.trim(), company: f.company.value.trim(), role: f.role.value };
    if (body.name.length < 2) { msg.className = "msg err"; msg.textContent = "Enter your full name."; return f.name.focus(); }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(body.email)) { msg.className = "msg err"; msg.textContent = "Enter a valid work email."; return f.email.focus(); }
    if (!body.role) { msg.className = "msg err"; msg.textContent = "Choose your role."; return f.role.focus(); }
    btn.disabled = true; btn.textContent = "Creating your account…";
    try {
      const res = await fetch("/api/signup", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(Array.isArray(data.detail) ? data.detail.map(x => x.msg).join("; ") : (data.detail || "Could not create the account"));
      msg.textContent = `Welcome, ${data.name.split(" ")[0]}! Opening your workspace…`;
      if (animate && !reduce) animate("#signup-form", { scale: [1, 1.02, 1] }, { duration: .5 });
      setTimeout(() => enter(data.id), 600);
    } catch (err) { msg.className = "msg err"; msg.textContent = err.message; btn.disabled = false; btn.textContent = "Sign up and open my workspace"; }
  };

  let started = false;
  function motionInit() {
    if (!animate || reduce) { $$(".reveal,[data-r]").forEach(el => el.style.opacity = 1); return; }
    $$("[data-r]").forEach(el => { if (!el.dataset.mo) { el.dataset.mo = 1; el.style.opacity = 0; } });
    $$("[data-r]").filter(el => el.closest(".l-hero")).forEach((el, i) => animate(el, { opacity: [0, 1], transform: ["translateY(24px)", "translateY(0)"] }, { duration: .7, delay: .08 * i, ease: [.22, 1, .36, 1] }));
    if (!started) { started = true;
      animate(".scene", { opacity: [0, 1] }, { duration: .8 });
      animate(".plate", { opacity: [0, 1], scale: [.6, 1] }, { duration: 1, ease: [.22, 1, .36, 1] });
      animate(".core .bob", { opacity: [0, 1] }, { duration: .6, delay: .35 });
      animate("#stage .cf", { opacity: [0, 1], y: [30, 0], scale: [.8, 1] }, { delay: stagger(.12, { startDelay: .55 }), type: "spring", stiffness: 260, damping: 18 });
      tilt();
      $$("[data-chip]").forEach((c, i) => animate(c, { opacity: [0, 1], transform: ["translateY(14px) scale(.9)", "translateY(0) scale(1)"] }, { duration: .6, delay: .9 + i * .2 }).then?.(() =>
        animate(c, { transform: ["translateY(0px)", `translateY(${i % 2 ? 8 : -8}px)`, "translateY(0px)"] }, { duration: 4 + i, repeat: Infinity, ease: "easeInOut" })));
      scroll && scroll(animate("#l-progress", { transform: ["scaleX(0)", "scaleX(1)"] }, { ease: "linear" }));
    }
    $$("[data-r]").filter(el => !el.closest(".l-hero")).forEach(el => inView(el, () => {
      animate(el, { opacity: [0, 1], transform: ["translateY(28px)", "translateY(0)"] }, { duration: .6, delay: stagger ? 0 : 0, ease: [.22, 1, .36, 1] }); }, { margin: "0px 0px -8% 0px" }));
    $$("[data-count]").forEach(el => { const to = +el.dataset.count; inView(el, () => animate(0, to, { duration: 1.4, ease: "easeOut", onUpdate: v => { el.textContent = Math.round(v); } })); });
    $$(".l-card,.l-demo,.l-step,.l-stat").forEach(c => { c.addEventListener("pointerenter", () => animate(c, { y: -6 }, { type: "spring", stiffness: 300, damping: 18 })); c.addEventListener("pointerleave", () => animate(c, { y: 0 }, { type: "spring", stiffness: 300, damping: 18 })); });
  }

  /* anchors scroll smoothly inside the landing page */
  $("#landing").addEventListener("click", e => { const a = e.target.closest('a[href^="#l-"]'); if (!a) return; e.preventDefault(); const t = $(a.getAttribute("href")); if (t) t.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" }); });

  let loaded = false;
  const start = () => { if (loaded) return; loaded = true; renderStatic(); loadData(); };
  window.addEventListener("landing-shown", start);
  if (document.body.classList.contains("landing-on")) start();
})();
