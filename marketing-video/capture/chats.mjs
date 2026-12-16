// Look inside the chats that already exist: one screenshot at the top and one at the end of each.
import { launch, shot } from "./lib.mjs";

const { browser, page } = await launch();
const list = page.locator('nav[aria-label="Chats"] li button:not([aria-label])');
const titles = await list.allInnerTexts();
console.log(titles.map((t, i) => `${i}: ${t}`).join("\n"));
const only = process.argv.slice(2).map(Number);
if (process.argv[2] === "list") { await browser.close(); process.exit(0); }
for (let i = 0; i < titles.length; i++) {
  if (only.length && !only.includes(i)) continue;
  await list.nth(i).click();
  await page.waitForTimeout(2500);
  const scroller = page.locator("main .overflow-y-auto").first();
  await scroller.evaluate((el) => el.scrollTo(0, 0));
  await page.waitForTimeout(400);
  await shot(page, `survey/chat-${i}-top`);
  await scroller.evaluate((el) => el.scrollTo(0, el.scrollHeight));
  await page.waitForTimeout(600);
  await shot(page, `survey/chat-${i}-end`);
}
await browser.close();
