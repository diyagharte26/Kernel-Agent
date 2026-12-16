// Render chosen frames of chosen scenes to PNG, bundling once:  node scripts/stills.mjs OUTDIR Scene:frame ...
import { bundle } from "@remotion/bundler";
import { renderStill, selectComposition } from "@remotion/renderer";
import path from "node:path";

const [out, ...specs] = process.argv.slice(2);
const serveUrl = await bundle({ entryPoint: path.resolve("src/index.ts") });
for (const spec of specs) {
  const [id, frame] = spec.split(":");
  const composition = await selectComposition({ serveUrl, id });
  await renderStill({ serveUrl, composition, frame: Number(frame), output: path.join(out, `${id}-${frame}.png`), browserExecutable: "/usr/bin/google-chrome" });
  console.log("rendered", spec);
}
