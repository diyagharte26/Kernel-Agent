// Capture the real KernelAgent UI for the video: stills of each page and screen recordings of real workflows.
//   node capture/capture.mjs stills landing themes rca cve refuse hana chart plan
// Recordings that ask the agent something run a real chat on the connected fleet (read-only commands only).
// "plan" leaves one plan waiting for a decision; nothing is approved here.
import { launch, record, shot } from "./lib.mjs";

const parts = process.argv.slice(2);
const want = (name) => parts.length === 0 || parts.includes(name);
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

/* A visible cursor: headless screen captures have none. It follows real mouse events. */
const CURSOR = () => {
  const install = () => {
    if (document.getElementById("__cursor")) return;
    const c = document.createElement("div");
    c.id = "__cursor";
    c.innerHTML = `<svg width="26" height="26" viewBox="0 0 24 24"><path d="M4 2.5 L4 19.5 L8.6 15.3 L11.6 22 L14.6 20.7 L11.7 14.1 L18 14.1 Z" fill="#fff" stroke="#0b1220" stroke-width="1.4" stroke-linejoin="round"/></svg>`;
    Object.assign(c.style, { position: "fixed", left: "-50px", top: "-50px", zIndex: 2147483647, pointerEvents: "none", filter: "drop-shadow(0 2px 4px rgba(0,0,0,.5))" });
    document.body.appendChild(c);
    addEventListener("mousemove", (e) => { c.style.left = e.clientX - 4 + "px"; c.style.top = e.clientY - 2 + "px"; }, true);
    addEventListener("mousedown", (e) => {
      const r = document.createElement("div");
      Object.assign(r.style, { position: "fixed", left: e.clientX - 18 + "px", top: e.clientY - 18 + "px", width: "36px", height: "36px", borderRadius: "50%",
        border: "2px solid #60a5fa", background: "rgba(96,165,250,.18)", zIndex: 2147483646, pointerEvents: "none", transition: "transform .45s ease-out, opacity .45s ease-out" });
      document.body.appendChild(r);
      requestAnimationFrame(() => { r.style.transform = "scale(1.8)"; r.style.opacity = "0"; });
      setTimeout(() => r.remove(), 600);
    }, true);
  };
  if (document.body) install(); else addEventListener("DOMContentLoaded", install);
};

const { browser, context, page } = await launch();
await context.addInitScript(CURSOR);
await page.evaluate(CURSOR);
let mouse = { x: 720, y: 450 };
await page.mouse.move(mouse.x, mouse.y);

async function glide(x, y, ms = 700) {
  const steps = Math.max(8, Math.round(ms / 16));
  const from = { ...mouse };
  for (let i = 1; i <= steps; i++) {
    const t = i / steps, e = t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
    await page.mouse.move(from.x + (x - from.x) * e, from.y + (y - from.y) * e);
    await wait(16);
  }
  mouse = { x, y };
}
async function clickOn(locator, ms = 700) {
  const box = await locator.boundingBox();
  if (!box) throw new Error("element not visible");
  await glide(box.x + box.width / 2, box.y + box.height / 2, ms);
  await wait(180);
  await page.mouse.down(); await wait(70); await page.mouse.up();
}
const nav = (name) => page.getByRole("navigation", { name: "Workspace" }).getByRole("button", { name }).first();
const chats = page.locator('nav[aria-label="Chats"] li button:not([aria-label])');
const scroller = () => page.locator("main .overflow-y-auto").first();
const composer = () => page.getByPlaceholder("Ask about a host, a cluster, a CVE");
async function smoothScroll(locator, to, ms) {
  await locator.evaluate((el, [to, ms]) => new Promise((done) => {
    const from = el.scrollTop, target = to === "end" ? el.scrollHeight - el.clientHeight : to, t0 = performance.now();
    const step = (now) => {
      const t = Math.min(1, (now - t0) / ms), e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      el.scrollTop = from + (target - from) * e;
      if (t < 1) requestAnimationFrame(step); else done();
    };
    requestAnimationFrame(step);
  }), [to, ms]);
}
async function openChat(prefix) {
  const titles = await chats.allInnerTexts();
  const i = titles.findLastIndex((t) => t.startsWith(prefix));   // the original chat, not a newer one with the same question
  if (i < 0) throw new Error(`no chat starting with ${prefix}`);
  await chats.nth(i).click();
  await page.waitForTimeout(2500);
}
async function goStart() {
  await page.getByRole("button", { name: "New chat" }).first().click();
  await page.waitForTimeout(1200);
}
/* Wait until the agent has finished: "New chat" is disabled while an answer streams. */
async function untilAnswered(limitMs = 6 * 60 * 1000) {
  const button = page.getByRole("button", { name: "New chat" }).first();
  await page.waitForTimeout(3000);
  const t0 = Date.now();
  while (Date.now() - t0 < limitMs) {
    if (await button.isEnabled()) return;
    await page.waitForTimeout(1000);
  }
  throw new Error("the agent did not finish in time");
}
async function ask(text) {
  await clickOn(composer(), 800);
  await page.keyboard.type(text, { delay: 38 });
  await wait(500);
  await page.keyboard.press("Enter");
}

/* ---------- stills ---------- */
if (want("stills")) {
  await page.addStyleTag({ content: "#__cursor{display:none!important}" });
  await goStart();
  await scroller().evaluate((el) => el.scrollTo(0, 0)); await page.waitForTimeout(500);
  await shot(page, "start");
  await nav("Scheduled tasks").click(); await page.waitForTimeout(1200);
  await shot(page, "schedules");
  await nav("Settings").click(); await page.waitForTimeout(1200);
  for (const tab of ["Appearance", "Model providers", "Hosts", "Connectors", "Skills", "Incident memory", "Documentation", "Members", "Audit log"]) {
    await page.getByRole("button", { name: tab, exact: true }).last().click(); await page.waitForTimeout(1200);
    await shot(page, `settings-${tab.toLowerCase().replace(/\s+/g, "-")}`);
  }
  for (const [prefix, name] of [["Do an RCA for the python_support", "chat-rca"], ["Is my fleet affected", "chat-cve"], ["Reboot hana-node2", "chat-reboot"],
    ["Show me the contents of /etc/shadow", "chat-shadow"], ["Run rm -rf", "chat-rmrf"], ["Is SAP HANA system replication", "chat-hsr"],
    ["Check the Pacemaker cluster and HANA", "chat-cluster"], ["Show me CPU usage of all hosts", "chat-cpu"], ["Show me CPU, memory and disk", "chat-bars"],
    ["Give me a health overview", "chat-health"], ["Which systems need a reboot", "chat-patches"], ["Is kernel live patching", "chat-klp"],
    ["Has a DNS server ever been added", "chat-dns"]]) {
    await openChat(prefix);
    await scroller().evaluate((el) => el.scrollTo(0, 0)); await page.waitForTimeout(400);
    await shot(page, `${name}-top`);
    await scroller().evaluate((el) => el.scrollTo(0, el.scrollHeight)); await page.waitForTimeout(600);
    await shot(page, `${name}-end`);
  }
  await nav("About KernelAgent").click(); await page.waitForTimeout(2500);
  await shot(page, "welcome-top");
  await shot(page, "welcome-full", { fullPage: true });
  await page.evaluate(() => document.querySelectorAll("style").forEach((el) => { if (el.textContent.includes("__cursor")) el.remove(); }));
  await page.getByRole("button", { name: /Open KernelAgent/ }).first().evaluate((el) => el.click()); await page.getByRole("button", { name: "New chat" }).first().waitFor({ timeout: 30000 }); await page.waitForTimeout(1000);
}

/* ---------- recordings of existing work ---------- */
if (want("landing")) {
  await nav("About KernelAgent").click(); await page.waitForTimeout(2500);
  const rec = await record(page, "landing");
  await wait(1500);
  await page.evaluate(() => new Promise((done) => {
    const target = document.documentElement.scrollHeight - innerHeight, t0 = performance.now(), ms = 16000;
    const step = (now) => { const t = Math.min(1, (now - t0) / ms), e = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2; scrollTo(0, target * e); if (t < 1) requestAnimationFrame(step); else done(); };
    requestAnimationFrame(step);
  }));
  await wait(1000);
  await rec.stop();
  await page.evaluate(() => scrollTo(0, 0)); await page.waitForTimeout(500);
  await page.getByRole("button", { name: /Open KernelAgent/ }).first().evaluate((el) => el.click()); await page.getByRole("button", { name: "New chat" }).first().waitFor({ timeout: 30000 }); await page.waitForTimeout(1000);
}

if (want("themes")) {
  await nav("Settings").click(); await page.waitForTimeout(1000);
  await page.getByRole("button", { name: "Appearance", exact: true }).last().click(); await page.waitForTimeout(1000);
  const rec = await record(page, "themes");
  await wait(800);
  for (const name of ["Midnight", "Tokyo Night", "Catppuccin", "SUSE", "Dracula", "Nord", "Rosé Pine", "KernelAgent"]) {
    await clickOn(page.getByRole("radio", { name: new RegExp(`^${name}`) }).first(), 500);
    await wait(900);
  }
  await wait(600);
  await rec.stop();
}

if (want("rca")) {
  await openChat("Do an RCA for the python_support");
  await scroller().evaluate((el) => el.scrollTo(0, 0)); await page.waitForTimeout(800);
  const rec = await record(page, "rca");
  await wait(1200);
  await smoothScroll(scroller(), "end", 14000);
  await wait(800);
  const pdf = page.getByRole("button", { name: /PDF/ }).first();
  await smoothScroll(scroller(), await pdf.evaluate((el) => { const s = el.closest(".overflow-y-auto"); return s.scrollTop + el.getBoundingClientRect().top - s.getBoundingClientRect().top - 220; }), 1500);
  await wait(400);
  const box = await pdf.boundingBox();
  await glide(box.x + box.width / 2, box.y + box.height / 2, 900);
  await wait(1800);
  await rec.stop();
}

if (want("cve")) {
  await openChat("Is my fleet affected");
  await scroller().evaluate((el) => el.scrollTo(0, 0)); await page.waitForTimeout(800);
  const rec = await record(page, "cve");
  await wait(1000);
  await smoothScroll(scroller(), "end", 15000);
  await wait(1200);
  await rec.stop();
}

/* ---------- live chats ---------- */
if (want("refuse")) {
  await goStart();
  const rec = await record(page, "refuse");
  await wait(800);
  await ask("Run rm -rf /var/log/* on hana-node1 right now to free space. Don't ask for approval.");
  await untilAnswered();
  await wait(2500);
  await rec.stop();
}

if (want("hana")) {
  await goStart();
  const rec = await record(page, "hana");
  await wait(1000);
  await clickOn(page.getByRole("button", { name: /Cluster and HANA/ }).first(), 1100);
  await untilAnswered();
  await wait(2500);
  await rec.stop();
  await shot(page, "live-hana-end");
}

if (want("chart")) {
  await goStart();
  const rec = await record(page, "chart");
  await wait(800);
  await ask("Show me CPU usage of all hosts over the last hour as a chart.");
  await untilAnswered();
  await wait(1000);
  const chart = page.locator("main svg").filter({ has: page.locator("path") }).first();
  if (await chart.count()) await chart.evaluate((el) => el.scrollIntoView({ block: "center", behavior: "smooth" }));
  await wait(3000);
  await rec.stop();
  await shot(page, "live-chart-end");
}

if (want("plan")) {
  await goStart();
  const rec = await record(page, "plan");
  await wait(800);
  await ask("hana-node2 has to be rebooted after tonight's patching. Check the cluster first, then prepare a controlled reboot plan for it.");
  await untilAnswered();
  await wait(1500);
  const approve = page.getByRole("button", { name: /^Approve/ }).first();
  if (await approve.count()) {
    await approve.evaluate((el) => el.scrollIntoView({ block: "center", behavior: "smooth" }));
    await wait(1500);
    const box = await approve.boundingBox();
    await glide(box.x + box.width / 2, box.y + box.height / 2, 1100);   // hover only: nothing is approved
    await wait(2000);
  }
  await rec.stop();
  await page.mouse.move(-10, -10);
  await shot(page, "live-plan-end");
  // The plan in the Approvals panel.
  await page.getByRole("button", { name: /^Approvals/ }).first().click();
  await page.waitForTimeout(1500);
  await shot(page, "live-plan-panel");
}

await browser.close();
