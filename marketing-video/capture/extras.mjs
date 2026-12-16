// Stills of the plan the "plan" recording produced: its card from the top, and the Approvals panel. Nothing is decided.
import { writeFileSync } from "node:fs";
import path from "node:path";
import { ROOT, launch, shot } from "./lib.mjs";

const { browser, page } = await launch();
async function dump(name) {
  const items = await page.evaluate(() => [...document.querySelectorAll("button, h1, h2, h3, pre, code, li, p, span, label, main svg")].map((el) => {
    const r = el.getBoundingClientRect();
    return { tag: el.tagName.toLowerCase(), x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height), text: (el.innerText || el.getAttribute("aria-label") || "").replace(/\s+/g, " ").trim().slice(0, 70) };
  }).filter((e) => e.w > 8 && e.h > 8 && e.y < innerHeight && e.y + e.h > 0 && e.text));
  writeFileSync(path.join(ROOT, "capture", "layout", `${name}.json`), JSON.stringify(items, null, 1));
}
const chats = page.locator('nav[aria-label="Chats"] li button:not([aria-label])');
const titles = await chats.allInnerTexts();
await chats.nth(titles.findIndex((t) => t.startsWith("hana-node2 has to be rebooted"))).click();
await page.waitForTimeout(2500);
const title = page.locator("main").getByText(/^Controlled reboot of hana-node2/).first();
await title.evaluate((el) => { const s = el.closest(".overflow-y-auto"); s.scrollTop += el.getBoundingClientRect().top - s.getBoundingClientRect().top - 90; });
await page.waitForTimeout(800);
await shot(page, "live-plan-card"); await dump("live-plan-card");
await page.getByRole("button", { name: /^Approvals/ }).first().click();
await page.waitForTimeout(1500);
await shot(page, "live-plan-panel2"); await dump("live-plan-panel2");
// The chart the "chart" recording drew.
const titles2 = await chats.allInnerTexts();
await page.keyboard.press("Escape");
await chats.nth(titles2.findIndex((t) => t.startsWith("Show me CPU usage of all hosts"))).click();
await page.waitForTimeout(2500);
await page.locator("main .overflow-y-auto").first().evaluate((el) => el.scrollTo(0, 0)); await page.waitForTimeout(500);
await shot(page, "live-chart"); await dump("live-chart");
await browser.close();
