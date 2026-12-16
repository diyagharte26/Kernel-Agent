// Shared helpers for capturing the real KernelAgent UI with headless Chrome.
// The link comes from `./kernelagent open --no-browser` through KERNELAGENT_LINK; it is never written to disk.
import { chromium } from "playwright-core";
import { mkdirSync, writeFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import path from "node:path";

export const ROOT = path.resolve(import.meta.dirname, "..");
export const OUT = path.join(ROOT, "public", "ui");
mkdirSync(OUT, { recursive: true });

export const VIEW = { width: 1440, height: 900 };
export const SCALE = 2;

export function signInLink() {
  if (process.env.KERNELAGENT_LINK) return process.env.KERNELAGENT_LINK;
  const repo = path.resolve(ROOT, "..");
  const out = execFileSync(path.join(repo, "kernelagent"), ["open", "--no-browser"], { cwd: repo, encoding: "utf8" });
  const link = out.split(/\s+/).find((w) => w.startsWith("http"));
  if (!link) throw new Error("no link from ./kernelagent open");
  return link;
}

export async function launch({ scale = SCALE, mode = "dark" } = {}) {
  const browser = await chromium.launch({ executablePath: "/usr/bin/google-chrome", headless: true, args: ["--hide-scrollbars", "--force-color-profile=srgb"] });
  const context = await browser.newContext({ viewport: VIEW, deviceScaleFactor: scale, colorScheme: mode, reducedMotion: "no-preference" });
  // The app reads its theme from this browser's storage: the product's own light and dark modes, KernelAgent palette.
  await context.addInitScript((m) => { localStorage.setItem("kernelagent.palette", "kernelagent"); localStorage.setItem("kernelagent.mode", m); }, mode);
  const page = await context.newPage();
  await page.goto(signInLink());
  // The link fills in the engine token; the form still asks which name to record decisions under.
  await page.getByText("Use the engine token").click();
  await page.getByLabel("Your name").fill(process.env.KERNELAGENT_OPERATOR || "Platform Ops");
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await page.getByRole("button", { name: "New chat" }).first().waitFor({ timeout: 30000 });
  await page.waitForTimeout(1500);
  return { browser, context, page };
}

export async function shot(page, name, opts = {}) {
  const file = path.join(OUT, `${name}.png`);
  await page.screenshot({ path: file, ...opts });
  console.log("saved", path.relative(ROOT, file));
  return file;
}

/* Record a stretch of the page as JPEG frames through the Chrome DevTools screencast, then encode a
   constant-frame-rate MP4 with each frame held for its real duration. Returns { stop }. */
export async function record(page, name, { fps = 30, quality = 92 } = {}) {
  const dir = path.join(ROOT, "capture", "frames", name);
  mkdirSync(dir, { recursive: true });
  const cdp = await page.context().newCDPSession(page);
  const frames = [];
  cdp.on("Page.screencastFrame", async ({ data, metadata, sessionId }) => {
    const file = path.join(dir, `f${String(frames.length).padStart(5, "0")}.jpg`);
    writeFileSync(file, Buffer.from(data, "base64"));
    frames.push({ file, t: metadata.timestamp });
    await cdp.send("Page.screencastFrameAck", { sessionId }).catch(() => {});
  });
  await cdp.send("Page.startScreencast", { format: "jpeg", quality, maxWidth: VIEW.width * SCALE, maxHeight: VIEW.height * SCALE, everyNthFrame: 1 });
  const started = Date.now() / 1000;
  return {
    async stop() {
      const ended = Date.now() / 1000;
      await cdp.send("Page.stopScreencast").catch(() => {});
      await new Promise((r) => setTimeout(r, 300));
      if (!frames.length) throw new Error(`no frames recorded for ${name}`);
      const lines = [];
      for (let i = 0; i < frames.length; i++) {
        const next = i + 1 < frames.length ? frames[i + 1].t : ended;
        lines.push(`file '${frames[i].file}'`, `duration ${Math.max(next - frames[i].t, 1 / fps).toFixed(4)}`);
      }
      lines.push(`file '${frames.at(-1).file}'`);
      const list = path.join(dir, "list.txt");
      writeFileSync(list, lines.join("\n"));
      const mp4 = path.join(ROOT, "public", "rec", `${name}.mp4`);
      mkdirSync(path.dirname(mp4), { recursive: true });
      execFileSync("ffmpeg", ["-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", list,
        "-vf", `fps=${fps},scale=${VIEW.width * SCALE}:${VIEW.height * SCALE}:flags=lanczos,format=yuv420p`,
        "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-movflags", "+faststart", mp4]);
      console.log("recorded", path.relative(ROOT, mp4), `${frames.length} frames, ${(ended - started).toFixed(1)} s`);
      return { mp4, seconds: ended - started };
    },
  };
}
