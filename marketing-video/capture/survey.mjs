// First pass: one screenshot of every main page, to choose what the video shows.
import { launch, shot } from "./lib.mjs";

const { browser, page } = await launch();
const nav = (name) => page.getByRole("navigation", { name: "Workspace" }).getByRole("button", { name, exact: false }).first();

await shot(page, "survey/start");

await nav("Scheduled tasks").click(); await page.waitForTimeout(1200);
await shot(page, "survey/schedules");

const tabs = ["Appearance", "Model providers", "Hosts", "Connectors", "Notifications", "Skills", "Incident memory", "Notes", "Documentation", "Members", "Organisation", "Audit log"];
await nav("Settings").click(); await page.waitForTimeout(1200);
for (const tab of tabs) {
  const button = page.getByRole("button", { name: tab, exact: true }).last();
  if (!(await button.count())) { console.log("no tab", tab); continue; }
  await button.click(); await page.waitForTimeout(1200);
  await shot(page, `survey/settings-${tab.toLowerCase().replace(/\s+/g, "-")}`);
}

await nav("About KernelAgent").click(); await page.waitForTimeout(2000);
await shot(page, "survey/welcome-top");
await shot(page, "survey/welcome-full", { fullPage: true });

await browser.close();
