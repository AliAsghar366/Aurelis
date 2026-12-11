// Records a ~2-minute on-screen tutorial per module: intro card with the daily tasks, then numbered, captioned steps
// that perform them for real. Usage: BASE=http://127.0.0.1:8766 node tests/e2e/record_tutorials.cjs outDir [route ...]
const { chromium } = require("playwright");
const fs = require("fs");
const BASE = process.env.BASE || "http://127.0.0.1:8766";
const OUT = process.argv[2] || "tutorials";
const ONLY = process.argv.slice(3);
const TARGET = +(process.env.TARGET_SECONDS || 120);
const wait = ms => new Promise(r => setTimeout(r, ms));
const DAY = "2027-01-04";

// helpers return async functions taking page
const nav = r => async p => { await p.click(`nav a[data-route="${r}"]`); await settle(p); };
const tab = t => async p => { await p.locator(`#main [data-tab="${t}"]`).first().click(); await settle(p); };
const scroll = (n, dir = 1) => async p => { for (let i = 0; i < n; i++) { await p.mouse.wheel(0, dir * 55); await wait(60); } };
const top = async p => { await p.evaluate(() => window.scrollTo({ top: 0, behavior: "smooth" })); };
const click = (sel, i = 0) => async p => { await hl(p, sel, i); await p.locator(sel).nth(i).click(); await settle(p); };
const type = (sel, text) => async p => { await hl(p, sel); const l = p.locator(sel).first(); await l.click(); await l.fill(""); await l.pressSequentially(text, { delay: text.length > 60 ? 28 : 70, timeout: 20000 }); };
const fill = (sel, v) => async p => { await hl(p, sel); await p.locator(sel).first().fill(v); };
const pick = (sel, v) => async p => { await hl(p, sel); await p.locator(sel).first().selectOption(v); };
const look = (sel, i = 0) => async p => { await hl(p, sel, i); await p.locator(sel).nth(i).scrollIntoViewIfNeeded().catch(() => {}); };
const seq = (...fs) => async p => { for (const f of fs) await f(p); };
async function settle(p) { await p.waitForFunction(() => !document.querySelector("#main .spin"), null, { timeout: 15000 }).catch(() => {}); await p.waitForLoadState("networkidle").catch(() => {}); await wait(500); }
async function hl(p, sel, i = 0) {
  await p.evaluate(([s, i]) => { document.querySelectorAll(".demo-hl").forEach(e => { e.classList.remove("demo-hl"); e.style.outline = ""; e.style.outlineOffset = ""; });
    const e = document.querySelectorAll(s)[i]; if (e) { e.scrollIntoView({ block: "center", behavior: "smooth" }); e.classList.add("demo-hl"); e.style.outline = "3px solid #ff9900"; e.style.outlineOffset = "4px"; e.style.borderRadius = "8px"; } }, [sel, i]).catch(() => {});
  await wait(700);
}
async function intro(p, m) {
  await p.evaluate(m => { const d = document.createElement("div"); d.id = "demo-intro";
    d.style.cssText = "position:fixed;inset:0;z-index:100000;background:linear-gradient(135deg,#0b2a6f,#1a56db);color:#fff;display:flex;flex-direction:column;justify-content:center;padding:0 12vw;font-family:system-ui,sans-serif";
    d.innerHTML = `<div style="letter-spacing:.2em;font-size:15px;opacity:.8">AURELIS · USER GUIDE · MODULE ${m.n} OF ${m.total}</div><h1 style="font-size:54px;margin:10px 0 6px">${m.title}</h1><div style="font-size:21px;opacity:.9;margin-bottom:26px">${m.what}</div><div style="font-size:16px;opacity:.8;margin-bottom:8px">Who uses it: ${m.who}</div><div style="font-size:22px;font-weight:700;margin-bottom:8px">Your daily tasks</div>${m.daily.map((x, i) => `<div style="font-size:20px;margin:4px 0">${i + 1}. ${x}</div>`).join("")}`;
    document.body.appendChild(d); }, m);
  await wait(9000);
  await p.evaluate(() => document.getElementById("demo-intro").remove());
}
async function say(p, i, n, text) {
  await p.evaluate(([i, n, t]) => { let d = document.getElementById("demo-cap");
    if (!d) { d = document.createElement("div"); d.id = "demo-cap"; d.style.cssText = "position:fixed;left:50%;bottom:20px;transform:translateX(-50%);z-index:99999;background:rgba(15,23,42,.94);color:#fff;padding:13px 24px;border-radius:12px;font:500 18px system-ui,sans-serif;max-width:80vw;text-align:left;box-shadow:0 8px 28px rgba(0,0,0,.4)"; document.body.appendChild(d); }
    d.innerHTML = `<span style="background:#ff9900;color:#111;font-weight:800;border-radius:6px;padding:2px 9px;margin-right:10px">Step ${i} of ${n}</span>${t}`; }, [i, n, text]);
}
const T = DAY;
const M = [
 { r: "overview", title: "Founder Command Center", who: "Founder", what: "Your morning dashboard: money, delivery, people and risk on one screen.",
   daily: ["Check runway, revenue and compute spend", "Read the health index and what drags it down", "Work through the risks and alerts list", "Open the Approval Centre if anything is waiting"],
   steps: [["Every figure here is computed from stored records. Hover a card to see how it is calculated", look(".card", 0), 8],
     ["Monthly revenue, compute spend and runway tell you in seconds whether the month is healthy", look(".card", 1), 8],
     ["Pipeline and active projects show how much work is coming and how much needs attention", look(".card", 2), 8],
     ["Scroll down to the Startup Health Index: five weighted parts, each with its own score", seq(scroll(14)), 9],
     ["The coloured bars show which part is pulling the score down, so you know where to look first", look(".card", 5), 8],
     ["Risks and alerts list the most urgent items, highest severity first", seq(scroll(10)), 9],
     ["Each alert names the person, project or vendor involved, so you can act without searching", look(".card", 6), 8],
     ["Use the top bar for Ctrl+K search or the Ask box to question the data in plain English", seq(top, type("#ask-q, .topbar input, header input", "who is over-allocated next month")), 9],
     ["Check the Approvals counter in the top bar. Anything waiting for your decision shows here", look("#approvals-count, .badge", 0), 8],
     ["Open Review approvals to decide what is waiting", seq(top, click('#main button:has-text("Review approvals")')), 9],
     ["Come back to the Command Center any time with the first item in the sidebar", nav("overview"), 8]] },
 { r: "twin", title: "Digital Twin", who: "Founder, Ops", what: "A live map of how skills, people, projects, customers and deployments depend on each other.",
   daily: ["Search for a person, customer or project", "Click a node to see what it connects to", "Show only the at-risk items", "Refresh to see the latest state"],
   steps: [["The twin draws the company as connected nodes. Columns group skills, people, projects and customers", look("#main svg"), 9],
     ["Type in the search box to dim everything that does not match", type("#tw-find", "Fatima"), 9],
     ["Clear the search by deleting the text", fill("#tw-find", ""), 6],
     ["Click any node to select it and light up everything it is connected to", click(".tn", 8), 10],
     ["The detail panel lists the facts behind the node: status, owner and links", seq(scroll(6)), 9],
     ["Press Show at-risk only to hide everything that is healthy", seq(top, click("#tw-crit")), 10],
     ["Only red and amber nodes remain, which is your worry list", look("#main svg"), 9],
     ["Press Clear selection to go back to the full map", click("#tw-clear"), 7],
     ["Use the column buttons to hide a whole group, for example Models, to reduce clutter", click('#main button:has-text("Models")'), 8],
     ["Press Refresh to reload live data after something changes", click("#tw-refresh"), 8],
     ["Use the twin before a planning meeting to see what each decision touches", look("#main svg"), 8]] },
 { r: "approvals", title: "Approval Centre", who: "Founder (and approvers by role)", what: "Every sensitive action waits here for a human decision, and is written to the audit trail.",
   daily: ["Open the pending list first thing", "Read the request and who asked", "Approve or reject", "Check the executed and rejected history"],
   steps: [["First we create something that needs approval. Open AI Engineering", nav("ai"), 6],
     ["Models is the first tab. Each version that passed its checks has a Request release button", look("#main .card", 0), 6],
     ["Press Request release. This does not release anything yet, it sends the request for approval", click('#main button:has-text("Request release")'), 9],
     ["Now open the Approval Centre. The counter in the sidebar shows what is waiting", nav("approvals"), 9],
     ["Pending is the default tab. Each card says what will happen if you approve", look("#main .card", 0), 9],
     ["Read the details and the person who asked before deciding", seq(scroll(6)), 9],
     ["Approve to run the action, or Reject to stop it. Both are recorded with your name and time", look('#main button:has-text("Approve")'), 9],
     ["We approve this request", click('#main button:has-text("Approve")'), 10],
     ["Open the Executed tab to see what has run", tab("executed"), 9],
     ["The Rejected tab keeps every declined request", tab("rejected"), 8],
     ["All shows the full history in one list", tab("all"), 9]] },
 { r: "bi", title: "Business Intelligence", who: "Founder, Finance, Growth", what: "Revenue, delivery and compute-cost analytics computed from stored invoices, usage and assignments.",
   daily: ["Compare invoiced and paid revenue", "Watch compute spend, GPU against API", "Check the pipeline by stage", "Check customer concentration"],
   steps: [["Business Intelligence turns stored records into charts. Nothing is typed in by hand", look("#main .hero"), 8],
     ["Revenue chart: invoiced against paid, by month. A growing gap means customers are paying late", look("#main svg, #main canvas", 0), 10],
     ["Compute spend splits GPU and API cost, the biggest variable cost for an AI company", look("#main svg, #main canvas", 1), 10],
     ["Scroll down for the pipeline by stage", seq(scroll(14)), 9],
     ["Pipeline value by stage shows how much is realistic and how much is early", look("#main .card", 3), 9],
     ["Customer concentration shows how much revenue depends on one customer", look("#main .card", 4), 10],
     ["A single customer above about 25 percent is a risk worth a note in Risk and Compliance", seq(scroll(8)), 9],
     ["Hover on bars and points for exact figures", look("#main svg", 0), 8],
     ["Use it weekly, before the investor and finance reviews", seq(top), 8],
     ["Figures here match Finance and the Command Center because they share one data source", nav("finance"), 8],
     ["Return to Business Intelligence any time from the sidebar", nav("bi"), 8]] },
 { r: "projects", title: "Projects & Tasks", who: "Ops, AI Lead, Founder", what: "Delivery boards with owners, estimates, priorities and progress.",
   daily: ["Scan the project list for status and health", "Open a project and review its board", "Move tasks and add notes", "Filter by team workspace"],
   steps: [["Projects lists every engagement with status, owner and progress", look("#main .hero"), 8],
     ["Scroll to see all projects", seq(scroll(12)), 9],
     ["Filter by team using the Workspace selector", seq(top, look("#team-filter")), 8],
     ["Pick a team to see only its projects", pick("#team-filter", { index: 1 }), 9],
     ["Return to all teams", pick("#team-filter", { index: 0 }), 7],
     ["Open a project by clicking its card", click("[data-go='projects'][data-id]", 0), 10],
     ["The board has columns for each task stage: to do, in progress, review and done", seq(scroll(6)), 9],
     ["Each task shows priority, owner and hours estimated", look("#main .task", 0), 9],
     ["Move work forward by using the task controls", seq(scroll(6)), 9],
     ["Scroll to see activity and notes for the project", seq(scroll(12)), 9],
     ["Go back to the project list", nav("projects"), 8]] },
 { r: "workforce", title: "Workforce", who: "HR, Ops, Founder", what: "People, skills, capacity, leave requests and time logs in one directory.",
   daily: ["Check who is over-allocated", "Review and decide leave requests", "Request leave for someone", "Log time against a project"],
   steps: [["Workforce shows each person with their skills and how much of their capacity is used", look("#main .hero"), 8],
     ["Scroll to the capacity table. Red means over-allocated", seq(scroll(12)), 9],
     ["Filter by team workspace to review one team at a time", seq(top, look("#team-filter")), 8],
     ["Scroll to the Leave section", seq(scroll(16)), 8],
     ["Pending leave requests show Approve and Reject buttons for the right role", look("#leave-form"), 9],
     ["To request leave: choose the person", pick("#lv-emp", { index: 2 }), 7],
     ["Enter the first day away", fill("#lv-s", "2027-02-01"), 7],
     ["Enter the last day away", fill("#lv-e", "2027-02-02"), 7],
     ["Add a short reason", type("#lv-r", "Family event"), 8],
     ["Press Request. A manager now sees it as pending", click('#leave-form button'), 9],
     ["Now log time. Choose the person, the project, the day and the hours", look("#time-form"), 9],
     ["Enter the hours worked", fill("#tm-h", "6"), 7],
     ["Press Log time. Hours feed utilisation and cost reports", click('#time-form button'), 9]] },
 { r: "teams", title: "Teams", who: "Ops, Founder", what: "Workspaces that group people and projects for each team or client.",
   daily: ["See each team with its people and projects", "Create a new team", "Move a person to a team", "Assign a project to a team"],
   steps: [["Teams are workspaces. Each card lists the people and projects inside it", look("#main .card", 0), 9],
     ["Scroll through the teams", seq(scroll(10)), 8],
     ["Each card lists its people and its projects, so you can see who works on what", look("#main .card", 1), 8],
     ["To add a team, go to the form below the cards", look("#team-form"), 8],
     ["Type the team name", type("#tm-n", "Data Science"), 9],
     ["Choose what kind of team it is", pick("#tm-k", "client_team"), 8],
     ["Add a short description", type("#tm-d", "Client analytics squad"), 9],
     ["Press Add team", click("#team-form button"), 9],
     ["The new team appears in the list and in every Workspace filter in the app", seq(scroll(8)), 9],
     ["Use the selectors on each person and project to move them between teams", look("#main select", 4), 9],
     ["Then open Projects or Workforce and filter by the team", nav("projects"), 8]] },
 { r: "hr", title: "People & HR", who: "HR", what: "Attendance, onboarding, training and the hiring pipeline.",
   daily: ["Record today's attendance", "Check onboarding checklists", "Track training completion", "Move candidates through hiring"],
   steps: [["The Attendance tab is where daily presence is recorded", look("#att-form"), 8],
     ["Choose the person", pick("#at-emp", { index: 3 }), 6],
     ["The day defaults to today", look("#at-day"), 6],
     ["Choose a status: present, remote, absent or leave", pick("#at-st", "remote"), 7],
     ["Choose the shift", pick("#at-sh", "day"), 6],
     ["Press Record", click("#att-form button"), 9],
     ["The Onboarding tab shows each new joiner's checklist", tab("onboarding"), 10],
     ["The Training tab shows assigned courses and who has completed them", tab("training"), 10],
     ["The Hiring tab is the candidate pipeline, one column per stage", tab("hiring"), 10],
     ["Press Advance to move a candidate to the next stage", seq(look("[data-adv]", 0)), 8],
     ["Final decisions on a candidate are approved by the right role, and kept in the audit trail", seq(scroll(8)), 9]] },
 { r: "ops", title: "Operations & Vendors", who: "Ops", what: "Vendors, contracts, purchase orders and receiving goods.",
   daily: ["Review vendor status and contract dates", "Check open purchase orders", "Receive delivered goods", "Escalate late deliveries"],
   steps: [["The Vendors tab lists every supplier with its status and contract end date", look("#main table", 0), 10],
     ["Scroll to review vendors in full", seq(scroll(10)), 9],
     ["Vendor risk and SLA problems also appear on the Command Center", look("#main .card", 0), 8],
     ["Open the Procurement tab for purchase orders", tab("procurement"), 10],
     ["Each order shows vendor, value and status", look("#main table", 0), 9],
     ["Scroll to see all orders", seq(scroll(10)), 9],
     ["When goods arrive, use the receive control on the order. Stock and cost update together", seq(scroll(4)), 9],
     ["Receiving is locked by the database, so two people cannot receive the same order twice", look("#main .card", 1), 9],
     ["Late deliveries are flagged so you can chase the vendor", seq(scroll(6, -1)), 8],
     ["Go back to Vendors", tab("vendors"), 8]] },
 { r: "ai", title: "AI Engineering", who: "AI Lead", what: "Models, evaluations, deployments, datasets, compute budget and release gates.",
   daily: ["Review model versions and their evaluation scores", "Check deployments and SLAs", "Watch the compute budget", "Request a release"],
   steps: [["The Models tab lists each model with its versions and evaluation results", look("#main .card", 0), 10],
     ["Quality, latency and cost per 1,000 requests are measured for every version", seq(scroll(8)), 9],
     ["Open Deployments to see where each model is running", tab("deploy"), 10],
     ["Each deployment shows its status and whether the SLA is being met", look("#main table", 0), 9],
     ["Datasets lists the training and evaluation data with their licences", tab("datasets"), 10],
     ["Compute shows GPU and API spend against the budget guard", tab("compute"), 10],
     ["If spend goes over the guard, further runs need approval", seq(scroll(8)), 9],
     ["The Release tab is the gate between a trained model and production", tab("rel"), 10],
     ["A version can only be released after evaluation passes", look("#main .card", 0), 9],
     ["Back on Models, press Request release. The request goes to the Approval Centre", seq(tab("models"), click('#main button:has-text("Request release")', 1)), 10],
     ["The approver decides, and the decision is recorded in the audit trail", nav("approvals"), 9]] },
 { r: "research", title: "Research Lab", who: "Researcher", what: "Experiments move from hypothesis to handoff, with reproducibility evidence required.",
   daily: ["Review experiments by stage", "Check the reproducibility mark", "Advance an experiment", "Hand off finished work"],
   steps: [["The board has six stages, from hypothesis on the left to handoff on the right", look("#main .grid"), 10],
     ["Each card has a title, the hypothesis and a reproducibility mark", look(".task", 0), 9],
     ["A tick means the result has been reproduced. A warning means it has not", look(".task", 1), 9],
     ["Scroll across to see the later stages", seq(scroll(6)), 8],
     ["Experiments cannot reach review or handoff without reproducibility evidence", look(".task", 2), 10],
     ["Press Advance to move an experiment to the next stage", look("[data-adv]", 0), 8],
     ["We advance the first experiment", click("[data-adv]", 0), 10],
     ["The card moves one column to the right", look("#main .grid"), 9],
     ["Advance another experiment", click("[data-adv]", 1), 10],
     ["Anything in handoff is ready for the product team", look("#main .col", 5), 9],
     ["Check this board at the end of each day", seq(top), 8]] },
 { r: "crm", title: "Customers & CRM", who: "Growth, Customer Success, Founder", what: "Pipeline, AI-drafted plans and quotes, Customer 360.",
   daily: ["Create a new lead", "Run a commitment check", "Draft a quote for approval", "Review customer health"],
   steps: [["The pipeline lists every opportunity with its stage and value", look("#main table", 0), 9],
     ["To add a lead, use the New opportunity form", look("#opp-form"), 8],
     ["Choose the customer", pick("#op-c", { index: 1 }), 7],
     ["Type a title for the opportunity", type("#op-t", "Document intelligence pilot"), 9],
     ["Enter the expected value in US dollars", type("#op-v", "42000"), 8],
     ["Press Create lead", click('#opp-form button'), 9],
     ["The new lead appears in the pipeline", look("#main table", 0), 8],
     ["Commitment check tests whether we can really deliver: people, compute and dates", click('#main button:has-text("Commitment check")', 0), 11],
     ["Read the result, then close it", seq(wait.bind(null, 1)), 8],
     ["Draft quote writes a quote and sends it to the Approval Centre. Nothing is sent to a customer until approved", look('#main button:has-text("Draft quote")', 0), 9],
     ["Scroll down for customer health and Customer 360", seq(scroll(14)), 9]] },
 { r: "finance", title: "Finance", who: "Finance, Founder", what: "Runway, expenses, invoices and verified-figure snapshots.",
   daily: ["Check runway and burn", "Record an expense", "Chase unpaid invoices", "Prepare the investor snapshot"],
   steps: [["The Overview tab shows cash, monthly burn and runway", look("#main .card", 0), 9],
     ["Scroll to the Expenses list", seq(scroll(10)), 8],
     ["To record an expense, enter the category", type("#ex-c", "software"), 8],
     ["Enter the amount in US dollars", type("#ex-a", "120"), 7],
     ["Add a short description", type("#ex-d", "Team licences"), 8],
     ["Press Record", click("#exp-form button"), 9],
     ["The expense appears at the top of the list and in runway", look("#main table", 0), 8],
     ["The Investor tab holds a snapshot where every figure is verified against records", tab("investor"), 10],
     ["Figures that cannot be verified show as not available instead of a guess", seq(scroll(8)), 9],
     ["The Invoices tab lists what is owed and what has been paid", tab("invoices"), 10],
     ["Overdue invoices are flagged. Accounting webhooks can mark them paid automatically", seq(scroll(8)), 9]] },
 { r: "growth", title: "Growth & Marketing", who: "Growth", what: "Funnel, campaign return on investment and concentration risk.",
   daily: ["Read the funnel top to bottom", "Compare campaign return", "Spot customer concentration", "Pick the next channel to invest in"],
   steps: [["The funnel shows how many leads become customers at each stage", look("#main .card", 0), 10],
     ["Drop-off between stages shows where to focus", seq(scroll(8)), 9],
     ["Campaign ROI compares spend with revenue won", look("#main .card", 1), 10],
     ["Campaigns with a low return are candidates to stop", look("#main table", 0), 9],
     ["Scroll to concentration risk", seq(scroll(10)), 9],
     ["The share of revenue from the largest customers is shown here", look("#main .card", 2), 9],
     ["Compare this with the Business Intelligence page", nav("bi"), 8],
     ["Then return to Growth", nav("growth"), 8],
     ["Review this page on Monday to plan the week", seq(top), 8],
     ["Every figure comes from stored records, not estimates", seq(scroll(6)), 8]] },
 { r: "automation", title: "Automation Studio", who: "Ops, AI Lead, Founder", what: "Describe a process in plain English and get an editable workflow with human approval gates.",
   daily: ["Describe a repeatable process", "Compile it into steps", "Check the owner of each step", "Keep approval gates on risky steps"],
   steps: [["Write the process in plain English, the way you would explain it to a colleague", look("#wf-text"), 9],
     ["Type the process description", type("#wf-text", "When a customer deployment becomes degraded, create a support task for customer success, then ask finance to approve any service credit over $500."), 14],
     ["Press Compile workflow. AI reads the text and drafts the steps", click("#compile"), 16],
     ["The result lists each step in order", seq(scroll(8)), 9],
     ["Each step has an owner role, such as customer success or finance", look("#main .card", 1), 9],
     ["Steps that spend money or contact customers include an approval gate", seq(scroll(6)), 9],
     ["The provider used, and any warnings, are shown at the top", seq(top), 8],
     ["Edit a step if the draft is not what you want", seq(scroll(8)), 9],
     ["Save the workflow. It runs only when its trigger event happens", seq(scroll(6)), 9],
     ["Past workflows stay listed so you can reuse them", seq(scroll(10)), 8]] },
 { r: "strategy", title: "Knowledge & Strategy", who: "Founder, all staff", what: "Objectives and key results, a scenario simulator, planning board, knowledge base and policies.",
   daily: ["Update key result progress", "Test a what-if scenario", "Look up company knowledge", "Acknowledge new policies"],
   steps: [["The OKR tab lists objectives with measurable key results", look("#main .card", 0), 9],
     ["Update a key result's value and press Update to record progress", look("#main button:has-text('Update')", 0), 9],
     ["Open the Simulator tab to test a what-if", tab("sim"), 10],
     ["Choose a scenario and see the effect on runway and capacity", seq(scroll(8)), 10],
     ["Open the Board tab, the planning board for initiatives", tab("board"), 10],
     ["Open the Knowledge tab, the shared company handbook", tab("kb"), 10],
     ["Search or add an article for the team", look("#kb-q, #kb-form", 0), 9],
     ["Open the Policies tab", tab("pol"), 10],
     ["Each policy needs to be acknowledged by staff, and the acknowledgement is recorded", seq(scroll(6)), 9],
     ["Return to OKR at the end of the week to update progress", tab("okr"), 8]] },
 { r: "compliance", title: "Risk & Compliance", who: "Founder, Ops", what: "Risk heat map, tasks, contracts, access reviews and data retention.",
   daily: ["Review the risk heat map", "Add a new risk with an owner", "Track compliance tasks", "Review contracts and access"],
   steps: [["The Risks tab shows a heat map: likelihood against impact", look("#main .card", 0), 10],
     ["To log a risk, type what could go wrong", type("#rk-t", "Key vendor contract expires next month"), 10],
     ["Choose a category", pick("#rk-c", "vendor"), 7],
     ["Set likelihood and impact from 1 to 5", pick("#rk-l", "4"), 7],
     ["Choose an owner who is responsible", pick("#rk-o", "ops"), 7],
     ["Press Add risk. It appears in the heat map and the Command Center alerts", click("#risk-form button"), 10],
     ["The Tasks tab tracks compliance actions with due dates", tab("tasks"), 10],
     ["The Contracts tab shows contract dates and renewal warnings", tab("contracts"), 10],
     ["The Access tab is the periodic review of who can do what", tab("access"), 10],
     ["The Retention tab sets how long each kind of data is kept", tab("retention"), 10],
     ["Review this page monthly with the founder", tab("risks"), 8]] },
 { r: "admin", title: "Administration & Governance", who: "Founder, Admin", what: "Roles and permissions, settings, the hash-chained audit trail and the event log.",
   daily: ["Check the audit trail", "Review who has which permission", "Check settings", "Watch events from AWS"],
   steps: [["The Audit tab is a tamper-evident log: each entry is chained to the one before it", look("#main table", 0), 10],
     ["Scroll through recent actions with who did what and when", seq(scroll(10)), 9],
     ["The chain status at the top says whether the log is intact", seq(top), 8],
     ["Open Permissions to see the eight roles and what each can do", tab("perm"), 11],
     ["Least privilege: staff only see the modules their role needs", seq(scroll(8)), 9],
     ["Open Settings for the company-wide options", tab("set"), 10],
     ["Exports and resets are limited to signed-in accounts", seq(scroll(6)), 9],
     ["Open Events to see business events flowing through the system", tab("events"), 10],
     ["Events travel through the AWS event bus and are checked by a rule function", seq(scroll(8)), 9],
     ["Go back to Audit", tab("audit"), 8]] },
 { r: "integrations", title: "Integrations", who: "Ops, Admin", what: "Webhook connectors for accounting, HR, Git and ticketing, authenticated by a token.",
   daily: ["Create a connector", "Copy its token once", "Test the connection", "Rotate or pause a connector"],
   steps: [["Connectors let other tools send events into AURELIS", look("#main .hero"), 8],
     ["Choose the type of system to connect", pick("#in-k", { index: 1 }), 8],
     ["Name the connector", type("#in-n", "Xero production"), 9],
     ["Press Create connector", click("#int-form button"), 11],
     ["The secret token is shown once. Copy it into the other system. It is stored only as a hash", seq(scroll(4)), 11],
     ["The webhook address and the token header are shown on the card", look("#main .card", 0), 9],
     ["Press Test to check the connection", click('#main button:has-text("Test")', 0), 10],
     ["Rotate issues a new token and kills the old one immediately", look('#main button:has-text("Rotate")', 0), 9],
     ["Pause stops a connector without deleting it", look('#main button:has-text("Pause"), #main button:has-text("Disable")', 0), 9],
     ["Every incoming event is written to the audit trail", nav("admin"), 9]] },
 { r: "features", title: "Features & AWS Architecture", who: "Everyone", what: "A map of what is live and how it runs on AWS in Sydney.",
   daily: ["See which features are live", "Open a feature directly", "Read the AWS architecture", "Check which services are verified"],
   steps: [["The Features tab lists every capability and whether it is live", look("#main .card", 0), 10],
     ["Scroll to see all features grouped by area", seq(scroll(14)), 9],
     ["Press Open next to a feature to go straight to its page", look('#main button:has-text("Open")', 0), 9],
     ["Open the AWS tab for the architecture", seq(top, tab("aws")), 11],
     ["Browser, Vercel functions, RDS database, Bedrock and the event chain are drawn here", look("#main svg, #main .card", 0), 10],
     ["Each AWS service says what it does for AURELIS", seq(scroll(10)), 10],
     ["Everything runs in a single region, Sydney", seq(scroll(8)), 9],
     ["Use this page when someone asks how AURELIS is built", seq(top), 8],
     ["Go back to Features", tab("features"), 8]] },
];

(async () => {
  fs.mkdirSync(OUT, { recursive: true });
  const browser = await chromium.launch();
  const list = M.filter(m => !ONLY.length || ONLY.includes(m.r));
  for (const m of list) {
    const n = M.indexOf(m) + 1;
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 }, recordVideo: { dir: OUT + "/raw-" + m.r, size: { width: 1280, height: 720 } } });
    await ctx.addInitScript(() => { localStorage.setItem("persona", "1"); localStorage.setItem("session", "1"); });
    const p = await ctx.newPage(); p.setDefaultTimeout(5000);
    const t0 = Date.now();
    await p.goto(BASE + "/", { waitUntil: "networkidle" });
    if (m.r !== "overview") await p.click(`nav a[data-route="${m.r}"]`);
    await settle(p);
    await intro(p, { n, total: M.length, title: m.title, what: m.what, who: m.who, daily: m.daily });
    const N = m.steps.length + 1;
    let i = 0;
    for (const [text, act, dwell] of m.steps) {
      i++; await say(p, i, N, text);
      const s = Date.now();
      try { await act(p); } catch (e) { console.log("  step skipped:", m.r, i, e.message.split("\n")[0]); }
      const left = dwell * 1000 - (Date.now() - s); if (left > 0) await wait(left);
    }
    // recap, then pad to the target length with a slow scroll so the clip is a full lesson
    await say(p, N, N, `Recap: ${m.daily.join("; ")}.`);
    await top(p);
    while ((Date.now() - t0) / 1000 < TARGET) { await scroll(5)(p); await wait(1500); }
    await wait(1500);
    const v = p.video(); await ctx.close(); const path = await v.path();
    fs.renameSync(path, `${OUT}/${String(n).padStart(2, "0")}-${m.r}.webm`); fs.rmSync(OUT + "/raw-" + m.r, { recursive: true, force: true });
    console.log("recorded", m.r, Math.round((Date.now() - t0) / 1000) + "s");
  }
  await browser.close();
})();
