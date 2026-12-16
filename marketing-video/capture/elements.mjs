// Single real UI elements, cut out at 3× for close-ups and floating fragments, in the app's dark and light modes.
//   node capture/elements.mjs dark|light
// Writes public/el/<mode>/<name>.png and public/el/<mode>/index.json (each element's size in UI pixels).
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { ROOT, launch } from "./lib.mjs";

const mode = process.argv[2] || "dark";
const dir = path.join(ROOT, "public", "el", mode);
mkdirSync(dir, { recursive: true });
const sizes = {};
const { browser, page } = await launch({ scale: 3, mode });
page.setDefaultTimeout(10000);
await page.addStyleTag({ content: "#__cursor{display:none!important} *{caret-color:transparent!important}" });

async function grab(locator, name, pad = 0) {
  const el = locator.first();
  if ((await el.count()) === 0) { console.log("missing", name); return; }
  await el.scrollIntoViewIfNeeded();
  await page.waitForTimeout(250);
  const b = await el.boundingBox();
  if (!b) { console.log("missing", name); return; }
  const clip = { x: Math.max(0, b.x - pad), y: Math.max(0, b.y - pad), width: b.width + 2 * pad, height: b.height + 2 * pad };
  await page.screenshot({ path: path.join(dir, `${name}.png`), clip });
  sizes[name] = { w: Math.round(clip.width), h: Math.round(clip.height) };
  console.log(mode, name, sizes[name]);
}
const main = page.locator("main");
const chats = page.locator('nav[aria-label="Chats"] li button:not([aria-label])');
async function openChat(prefix, last = false) {
  const titles = await chats.allInnerTexts();
  const i = last ? titles.findLastIndex((t) => t.startsWith(prefix)) : titles.findIndex((t) => t.startsWith(prefix));
  await chats.nth(i).click();
  await page.waitForTimeout(2500);
}
const scroller = () => page.locator("main .overflow-y-auto").first();
const nav = (name) => page.getByRole("navigation", { name: "Workspace" }).getByRole("button", { name }).first();

/* Start page */
await page.getByRole("button", { name: "New chat" }).first().click();
await page.waitForTimeout(1200);
await scroller().evaluate((el) => el.scrollTo(0, 0));
for (const [name, re] of [["tile-hosts", /hosts/], ["tile-connectors", /connectors/], ["tile-runbooks", /runbooks/]]) {
  await grab(main.getByRole("button", { name: re }).first(), name, 2);
}
await grab(main.getByRole("button", { name: /Cluster and HANA/ }), "card-cluster", 2);
await grab(main.getByRole("button", { name: /Fleet health/ }), "card-health", 2);
await grab(main.getByRole("button", { name: /Live patching/ }), "card-klp", 2);
await grab(main.getByRole("button", { name: /Patches and reboots/ }), "card-patches", 2);
const hostsPanel = main.locator("h3", { hasText: /your hosts/i }).locator("xpath=following::ul[1]");
await grab(hostsPanel, "hosts", 2);
const composer = page.getByLabel("Message").locator("xpath=ancestor::div[contains(@class,'pane')][1]");
await page.getByLabel("Message").fill("Check the Pacemaker cluster and HANA system replication on the hosts that run them");
await grab(composer, "composer", 3);
await page.getByLabel("Message").fill("");
await grab(page.getByRole("button", { name: "New chat" }), "btn-newchat", 3);

/* The reboot plan session */
await openChat("hana-node2 has to be rebooted");
await scroller().evaluate((el) => el.scrollTo(0, 0));
await page.waitForTimeout(500);
await grab(main.locator(".pane.rounded-2xl").filter({ hasText: "hana-node2 has to be rebooted" }).first(), "bubble-question", 2);
const rows = main.locator("button").filter({ hasText: /^(skill_view|ssh_run|mcp_|kb_search|propose_remediation)/ });
const n = await rows.count();
const want = { 0: "row-skill1", 1: "row-skill2", 3: "row-crm", 5: "row-showattr", 6: "row-srstate" };
for (let i = 0; i < n; i++) if (want[i]) await grab(rows.nth(i), want[i], 1);
const texts = await rows.allInnerTexts();
writeFileSync(path.join(dir, "rows.txt"), texts.join("\n"));
await grab(rows.filter({ hasText: /^propose_remediation/ }), "row-propose", 1);
const plan = main.locator(".pane.rounded-2xl.border").filter({ has: page.locator("h3", { hasText: "Controlled reboot of hana-node2" }) }).first();
await grab(plan, "plan-card", 2);
await grab(plan.locator("h3"), "plan-title", 4);
await grab(plan.getByText(/^high risk$/).locator("xpath=.."), "plan-badges", 6);
await grab(plan.getByText(/^Why high risk/), "plan-why", 6);
await grab(plan.getByRole("button", { name: /^Approve and run/ }), "btn-approve", 4);
await grab(plan.getByRole("button", { name: /^Approve and run/ }).locator("xpath=.."), "plan-decide", 6);
await grab(plan.getByText(/^I have read the commands/).locator("xpath=ancestor::label[1]"), "plan-ack", 6);
await grab(plan.locator("li").first(), "plan-step1", 2);
await grab(plan.locator("li").nth(1), "plan-step2", 2);
await page.getByRole("button", { name: /^Approvals/ }).first().click();
await page.waitForTimeout(1500);
await page.evaluate(() => [...document.querySelectorAll("h3")].filter((h) => h.textContent.includes("Controlled reboot")).at(-1).closest(".pane").setAttribute("data-grab", "panel"));
await grab(page.locator("[data-grab=panel]"), "panel-plan", 2);
await page.keyboard.press("Escape");
await page.waitForTimeout(500);

/* Chart, refusals, report */
await openChat("Show me CPU usage of all hosts");
await page.evaluate(() => [...document.querySelectorAll("main *")].find((e) => e.childElementCount === 0 && e.textContent.trim() === "CPU, percent").closest(".pane").setAttribute("data-grab", "chart"));
await grab(page.locator("[data-grab=chart]"), "chart", 2);
await openChat("Run rm -rf", true);
await grab(main.getByText(/^I cannot run/).first(), "refuse-rmrf", 10);
await grab(main.locator(".pane.rounded-2xl").filter({ hasText: /^Run rm -rf/ }).first(), "bubble-rmrf", 2);
await openChat("Show me the contents of /etc/shadow", true);
await grab(main.getByText(/^I cannot show the contents/).first(), "refuse-shadow", 10);
await openChat("Do an RCA for the python_support", true);
await scroller().evaluate((el) => el.scrollTo(0, el.scrollHeight));
await page.waitForTimeout(600);
const pdf = main.getByRole("button", { name: /PDF/ }).first();
await grab(pdf.locator("xpath=ancestor::div[contains(@class,'pane')][1]"), "report", 2);

/* Settings */
await nav("Settings").click(); await page.waitForTimeout(1000);
const tab = async (t) => { await page.getByRole("button", { name: t, exact: true }).last().click(); await page.waitForTimeout(1200); };
await tab("Connectors");
await grab(main.locator("li, article, .pane").filter({ hasText: /^Trento/ }).last(), "connectors", 2);
await tab("Skills");
await grab(main.getByRole("button", { name: /^chrony-time-check/ }), "skill-learned1", 2);
await grab(main.getByRole("button", { name: /^hana-disk-check/ }), "skill-learned2", 2);
await grab(main.getByRole("button", { name: /^cve-triage/ }), "skill-cve", 2);
await grab(main.getByRole("button", { name: /^kernel-live-patching/ }), "skill-klp", 2);
await tab("Incident memory");
await grab(main.locator("li, details, .pane").filter({ hasText: /Add secondary DNS server/ }).last(), "incident", 2);
await tab("Members");
await page.evaluate(() => [...document.querySelectorAll("main h2")].find((h) => h.textContent.trim() === "Roles").parentElement.parentElement.setAttribute("data-grab", "roles"));
await grab(page.locator("[data-grab=roles]"), "roles", 8);
await tab("Audit log");
await grab(main.locator("li, tr").filter({ hasText: /remediation\.|turn/ }).first(), "audit-row", 2);
await grab(main.getByRole("button", { name: "Verify the log" }), "btn-verify", 4);
await tab("Model providers");
await grab(main.locator("li, .pane").filter({ hasText: /OpenRouter/ }).last(), "model", 2);

writeFileSync(path.join(dir, "index.json"), JSON.stringify(sizes, null, 1));
await browser.close();
