// End-to-end smoke test: walks every page as every role in a real Chromium and fails on any
// console error, page error, failed request (4xx/5xx other than expected 403s) or missing hero.
// Usage: BASE=http://127.0.0.1:8000 node tests/e2e/smoke.cjs [shotsDir]   (or scripts/e2e.sh)
const { chromium } = require("playwright");
const BASE = process.env.BASE || "http://127.0.0.1:8000";
const SHOTS = process.argv[2] || "";
const ROUTES = ["overview", "twin", "approvals", "bi", "projects", "workforce", "hr", "ops", "ai", "research", "crm", "finance", "growth", "automation", "strategy", "compliance", "admin", "features"];
const PERSONAS = { 1: "founder", 2: "ops", 3: "ai_lead", 4: "researcher", 5: "hr", 6: "finance", 7: "growth", 8: "cs" };

(async () => {
  const browser = await chromium.launch();
  const problems = []; let visits = 0;
  for (const [pid, role] of Object.entries(PERSONAS)) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    await ctx.addInitScript(p => { localStorage.setItem("persona", p); localStorage.setItem("session", "1"); }, pid);
    const page = await ctx.newPage();
    page.on("console", m => { if (m.type() === "error" && !/403/.test(m.text())) problems.push(`[${role}] console: ${m.text()}`); });
    page.on("pageerror", e => problems.push(`[${role}] pageerror: ${e.message}`));
    page.on("response", r => { if (r.status() >= 400 && r.status() !== 403) problems.push(`[${role}] HTTP ${r.status()} ${r.url()}`); });
    await page.goto(BASE + "/", { waitUntil: "networkidle" });
    const allowed = await page.$$eval("nav a[data-route]", as => as.map(a => a.dataset.route));
    if (!allowed.length) problems.push(`[${role}] empty navigation`);
    for (const route of ROUTES.filter(r => allowed.includes(r))) {
      await page.click(`nav a[data-route="${route}"]`);
      await page.waitForFunction(() => !document.querySelector("#main .spin"), null, { timeout: 15000 }).catch(() => problems.push(`[${role}] ${route}: still loading`));
      await page.waitForLoadState("networkidle");
      if (!(await page.$("#main .hero h1"))) problems.push(`[${role}] ${route}: no hero header`);
      const text = await page.textContent("#main");
      if (/Couldn't load|undefined|NaN|\[object Object\]/.test(text)) problems.push(`[${role}] ${route}: bad text in page`);
      if (/synthetic|demo data/i.test(text)) problems.push(`[${role}] ${route}: demo label visible`);
      const tabs = await page.$$eval("#main [data-tab]", bs => bs.map(b => b.dataset.tab));
      for (const t of tabs) {
        await page.locator(`#main [data-tab="${t}"]`).first().click();
        await page.waitForFunction(() => !document.querySelector("#main .spin"), null, { timeout: 15000 }).catch(() => problems.push(`[${role}] ${route}/${t}: still loading`));
        await page.waitForLoadState("networkidle");
        if (/Couldn't load|undefined|NaN|\[object Object\]/.test(await page.textContent("#main"))) problems.push(`[${role}] ${route}/${t}: bad text in page`);
        if (SHOTS && role === "founder") await page.screenshot({ path: `${SHOTS}/${route}-${t}.png` });
      }
      if (SHOTS && role === "founder") await page.screenshot({ path: `${SHOTS}/${route}.png` });
      visits++;
    }
    if (role === "founder") {
      await page.click('nav a[data-route="twin"]');
      const node = page.locator(".tn").first(); if (await node.waitFor({ timeout: 10000 }).then(() => true, () => false)) { await node.click(); await page.waitForTimeout(400); } else problems.push("twin: no nodes");
      await page.keyboard.press("Control+k"); await page.fill("#pal-in", "Meridian"); await page.waitForTimeout(600);
      if (!(await page.$$("#pal-list li[data-i]")).length) problems.push("palette: no results");
      await page.keyboard.press("Escape");
      await page.click('nav a[data-route="crm"]');
      const chk = page.locator("[data-check]").first();
      if (await chk.waitFor({ timeout: 10000 }).then(() => true, () => false)) { await chk.click(); await page.waitForSelector(".modal .rec", { timeout: 10000 }).catch(() => problems.push("commitment modal: no recommendation")); }
      else problems.push("crm: no commitment-check button");
    }
    await ctx.close();
  }
  await browser.close();
  console.log(`visited ${visits} page/role combinations`);
  if (problems.length) { console.log("PROBLEMS:\n" + [...new Set(problems)].join("\n")); process.exit(1); }
  console.log("E2E OK");
})().catch(e => { console.error(e); process.exit(1); });
