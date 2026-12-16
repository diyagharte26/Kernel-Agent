// The plan's decision row with the acknowledgement ticked, so the Approve button shows enabled. The tick is local
// state in this browser tab; nothing is approved, and the box is unticked again before closing.
import path from "node:path";
import { ROOT, launch } from "./lib.mjs";

for (const mode of ["dark", "light"]) {
  const { browser, page } = await launch({ scale: 3, mode });
  await page.addStyleTag({ content: "#__cursor{display:none!important}" });
  const chats = page.locator('nav[aria-label="Chats"] li button:not([aria-label])');
  const titles = await chats.allInnerTexts();
  await chats.nth(titles.findIndex((t) => t.startsWith("hana-node2 has to be rebooted"))).click();
  await page.waitForTimeout(2500);
  const plan = page.locator("main .pane.rounded-2xl.border").filter({ has: page.locator("h3", { hasText: "Controlled reboot of hana-node2" }) }).first();
  const ack = plan.getByText(/^I have read the commands/);
  await ack.scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  {
    // The same strip before the tick.
    const a = await ack.locator("xpath=ancestor::label[1]").boundingBox(), d = await plan.getByRole("button", { name: /^Approve and run/ }).boundingBox(), p = await plan.boundingBox();
    await page.screenshot({ path: path.join(ROOT, "public", "el", mode, "plan-decide-off.png"), clip: { x: p.x, y: a.y - 10, width: p.width, height: d.y + d.height - a.y + 22 } });
  }
  await ack.click();
  await page.waitForTimeout(400);
  const shot = async (loc, name, pad) => { const b = await loc.boundingBox(); await page.screenshot({ path: path.join(ROOT, "public", "el", mode, `${name}.png`), clip: { x: b.x - pad, y: b.y - pad, width: b.width + 2 * pad, height: b.height + 2 * pad } }); console.log(mode, name, Math.round(b.width + 2 * pad), Math.round(b.height + 2 * pad)); };
  const approve = plan.getByRole("button", { name: /^Approve and run/ });
  console.log(mode, "approve enabled:", await approve.isEnabled());
  await shot(approve, "btn-approve-on", 4);
  await shot(ack.locator("xpath=ancestor::label[1]"), "plan-ack-on", 6);
  // From the acknowledgement down to the buttons, as one strip.
  const a = await ack.locator("xpath=ancestor::label[1]").boundingBox(), d = await approve.boundingBox(), p = await plan.boundingBox();
  await page.screenshot({ path: path.join(ROOT, "public", "el", mode, "plan-decide-on.png"), clip: { x: p.x, y: a.y - 10, width: p.width, height: d.y + d.height - a.y + 22 } });
  console.log(mode, "plan-decide-on", Math.round(p.width), Math.round(d.y + d.height - a.y + 22));
  await ack.click();
  console.log(mode, "approve enabled after untick:", await approve.isEnabled());
  await browser.close();
}
