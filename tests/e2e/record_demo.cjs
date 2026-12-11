// Records one narrated-by-caption demo video per module. Usage: BASE=http://127.0.0.1:8766 node tests/e2e/record_demo.cjs outDir
const { chromium } = require("playwright");
const fs = require("fs");
const BASE = process.env.BASE || "http://127.0.0.1:8766";
const OUT = process.argv[2] || "demo_videos";
const MODS = [
  ["overview", "Founder Command Center", "One screen for cash, delivery, people, risk and what needs a decision today"],
  ["twin", "Digital Twin", "A live model of the company: how teams, projects, money and risk connect"],
  ["approvals", "Approval Centre", "Every sensitive action waits here for a human decision, and is audited"],
  ["bi", "Business Intelligence", "Revenue, delivery and cost analytics, with figures traced to their source"],
  ["projects", "Projects & Tasks", "Delivery boards with owners, estimates, priorities and progress"],
  ["workforce", "Workforce", "People, skills, capacity and leave in one directory"],
  ["teams", "Teams", "Workspaces that scope projects and people for each team"],
  ["hr", "People & HR", "Hiring pipeline, onboarding and training"],
  ["ops", "Operations & Vendors", "Purchase orders, vendors and receiving"],
  ["ai", "AI Engineering", "Models, evals, deployments, SLAs and the compute budget guard"],
  ["research", "Research Lab", "From hypothesis to handoff, with reproducible experiments"],
  ["crm", "Customers & CRM", "Pipeline, AI-drafted plans and quotes, Customer 360"],
  ["finance", "Finance", "Runway, invoices and verified-figure snapshots"],
  ["growth", "Growth & Marketing", "Funnel, campaign ROI and concentration risk"],
  ["automation", "Automation Studio", "Describe a process in plain English and get an editable, gated workflow"],
  ["strategy", "Knowledge & Strategy", "Objectives, simulator, planning board and policies"],
  ["compliance", "Risk & Compliance", "Risk heat map, contracts, access reviews and retention"],
  ["admin", "Administration & Governance", "Roles, sign-in and the hash-chained audit trail"],
  ["integrations", "Integrations", "Webhook connectors for accounting, HR, Git and ticketing, authenticated by a token"],
  ["features", "Features & AWS Architecture", "What runs on AWS in Sydney, and how the parts connect"],
];
const wait = ms => new Promise(r => setTimeout(r, ms));
async function caption(page, title, sub) {
  await page.evaluate(([t, s]) => {
    let d = document.getElementById("demo-cap");
    if (!d) { d = document.createElement("div"); d.id = "demo-cap";
      d.style.cssText = "position:fixed;left:50%;bottom:22px;transform:translateX(-50%);z-index:99999;background:rgba(15,23,42,.92);color:#fff;padding:12px 22px;border-radius:12px;font:500 17px system-ui,sans-serif;max-width:78vw;text-align:center;box-shadow:0 8px 28px rgba(0,0,0,.35)";
      document.body.appendChild(d); }
    d.innerHTML = `<div style="font-weight:700;font-size:19px">${t}</div><div style="opacity:.85;font-size:15px;margin-top:2px">${s}</div>`;
  }, [title, sub]);
}
async function settle(page) {
  await page.waitForFunction(() => !document.querySelector("#main .spin"), null, { timeout: 15000 }).catch(() => {});
  await page.waitForLoadState("networkidle").catch(() => {});
}
async function scroll(page, dir, steps = 14) { for (let i = 0; i < steps; i++) { await page.mouse.wheel(0, dir * 60); await wait(70); } }
(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  for (const [route, title, sub] of MODS) {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, recordVideo: { dir: OUT + "/raw", size: { width: 1280, height: 720 } } });
    await ctx.addInitScript(() => { localStorage.setItem("persona", "1"); localStorage.setItem("session", "1"); });
    const page = await ctx.newPage();
    await page.goto(BASE + "/", { waitUntil: "networkidle" });
    await caption(page, title, sub); await wait(1500);
    if (route !== "overview") { await page.click(`nav a[data-route="${route}"]`); await settle(page); await caption(page, title, sub); }
    await wait(2000); await scroll(page, 1, 16); await wait(800);
    const tabs = await page.$$eval("#main [data-tab]", bs => bs.map(b => b.dataset.tab));
    for (const t of tabs.slice(0, 4)) {
      await page.evaluate(() => window.scrollTo(0, 0));
      await page.locator(`#main [data-tab="${t}"]`).first().click().catch(() => {}); await settle(page); await caption(page, title, sub);
      await wait(1800); await scroll(page, 1, 8); await wait(600);
    }
    await page.evaluate(() => window.scrollTo(0, 0)); await wait(1200);
    const v = page.video(); await ctx.close(); const p = await v.path();
    fs.renameSync(p, `${OUT}/${String(MODS.findIndex(m => m[0] === route) + 1).padStart(2, "0")}-${route}.webm`);
    console.log("recorded", route);
  }
  await browser.close();
})();
