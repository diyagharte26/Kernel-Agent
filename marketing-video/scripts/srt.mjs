// Writes the motion film's subtitle track as an .srt file next to the video.
// Usage: node scripts/srt.mjs [out/syspilot-motion.srt]
import { build } from "esbuild";
import { serializeSrt } from "@remotion/captions";
import fs from "node:fs";
import path from "node:path";

const out = path.resolve(process.argv[2] ?? "out/syspilot-motion.srt");
const { outputFiles } = await build({ entryPoints: ["src/motion/captions.ts"], bundle: true, format: "esm", platform: "node", write: false });
const mod = await import(`data:text/javascript;base64,${Buffer.from(outputFiles[0].contents).toString("base64")}`);
fs.mkdirSync(path.dirname(out), { recursive: true });
fs.writeFileSync(out, serializeSrt({ lines: mod.MOTION_CAPTIONS.map((c) => [c]) }) + "\n");
console.log(`${mod.MOTION_CAPTIONS.length} subtitle lines -> ${out}`);
