// Full screens in the app's light mode, for the second half of the film.
import { launch, shot } from "./lib.mjs";

const { browser, page } = await launch({ mode: "light" });
await page.addStyleTag({ content: "#__cursor{display:none!important}" });
const scroller = () => page.locator("main .overflow-y-auto").first();
const chats = page.locator('nav[aria-label="Chats"] li button:not([aria-label])');
const open = async (p, last = false) => { const t = await chats.allInnerTexts(); await chats.nth(last ? t.findLastIndex((x) => x.startsWith(p)) : t.findIndex((x) => x.startsWith(p))).click(); await page.waitForTimeout(2500); };

await page.getByRole("button", { name: "New chat" }).first().click(); await page.waitForTimeout(1200);
await scroller().evaluate((el) => el.scrollTo(0, 0)); await page.waitForTimeout(400);
await shot(page, "light-start");
await open("hana-node2 has to be rebooted");
const title = page.locator("main").getByText(/^Controlled reboot of hana-node2/).first();
await title.evaluate((el) => { const s = el.closest(".overflow-y-auto"); s.scrollTop += el.getBoundingClientRect().top - s.getBoundingClientRect().top - 90; });
await page.waitForTimeout(600);
await shot(page, "light-plan-card");
await scroller().evaluate((el) => el.scrollTo(0, el.scrollHeight)); await page.waitForTimeout(600);
await shot(page, "light-plan-end");
await page.getByRole("button", { name: /^Approvals/ }).first().click(); await page.waitForTimeout(1500);
await shot(page, "light-plan-panel");
await page.keyboard.press("Escape");
await open("Show me CPU usage of all hosts");
await shot(page, "light-chart");
await open("Do an RCA for the python_support", true);
await scroller().evaluate((el) => el.scrollTo(0, el.scrollHeight)); await page.waitForTimeout(600);
await shot(page, "light-rca-end");
await browser.close();
