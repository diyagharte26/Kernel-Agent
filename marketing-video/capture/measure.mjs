// Where things are on each captured page, in UI pixels: text and box of every button, heading, code line and
// tool-call row, so callouts in the video sit exactly on the real elements.
import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";
import { ROOT, launch } from "./lib.mjs";

const dir = path.join(ROOT, "capture", "layout");
mkdirSync(dir, { recursive: true });
const { browser, page } = await launch();

async function dump(name) {
  const items = await page.evaluate(() => {
    const out = [];
    const seen = new Set();
    for (const el of document.querySelectorAll("button, h1, h2, h3, pre, code, li, a, svg.recharts-surface, main svg, [role=radio], table, section, article, details, summary")) {
      const r = el.getBoundingClientRect();
      if (r.width < 8 || r.height < 8 || r.bottom < 0 || r.top > innerHeight || r.right < 0 || r.left > innerWidth) continue;
      const text = (el.innerText || el.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim().slice(0, 70);
      const key = `${Math.round(r.x)},${Math.round(r.y)},${Math.round(r.width)},${Math.round(r.height)}`;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ tag: el.tagName.toLowerCase(), x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), text });
    }
    return out;
  });
  writeFileSync(path.join(dir, `${name}.json`), JSON.stringify(items, null, 1));
  console.log(name, items.length);
}
const nav = (name) => page.getByRole("navigation", { name: "Workspace" }).getByRole("button", { name }).first();
const chats = page.locator('nav[aria-label="Chats"] li button:not([aria-label])');
async function openChat(prefix) {
  const titles = await chats.allInnerTexts();
  const i = titles.findLastIndex((t) => t.startsWith(prefix));   // the original chat, not a newer one with the same question
  await chats.nth(i).click();
  await page.waitForTimeout(2500);
}

await page.getByRole("button", { name: "New chat" }).first().click(); await page.waitForTimeout(1200);
await page.locator("main .overflow-y-auto").first().evaluate((el) => el.scrollTo(0, 0)); await page.waitForTimeout(500);
await dump("start");
await nav("Scheduled tasks").click(); await page.waitForTimeout(1200);
await dump("schedules");
await nav("Settings").click(); await page.waitForTimeout(1200);
for (const tab of ["Model providers", "Hosts", "Connectors", "Skills", "Incident memory", "Documentation", "Members", "Audit log"]) {
  await page.getByRole("button", { name: tab, exact: true }).last().click(); await page.waitForTimeout(1200);
  await dump(`settings-${tab.toLowerCase().replace(/\s+/g, "-")}`);
}
for (const [prefix, name] of [["Do an RCA for the python_support", "chat-rca"], ["Is my fleet affected", "chat-cve"], ["Reboot hana-node2", "chat-reboot"],
  ["Show me the contents of /etc/shadow", "chat-shadow"], ["Run rm -rf", "chat-rmrf"], ["Check the Pacemaker cluster and HANA", "chat-cluster"],
  ["Show me CPU usage of all hosts", "chat-cpu"], ["Give me a health overview", "chat-health"]]) {
  await openChat(prefix);
  const scroller = page.locator("main .overflow-y-auto").first();
  await scroller.evaluate((el) => el.scrollTo(0, 0)); await page.waitForTimeout(400);
  await dump(`${name}-top`);
  await scroller.evaluate((el) => el.scrollTo(0, el.scrollHeight)); await page.waitForTimeout(600);
  await dump(`${name}-end`);
}
await browser.close();
