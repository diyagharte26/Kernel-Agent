import React from "react";
import { Video } from "@remotion/media";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame } from "remotion";
import { Wordmark } from "../components/Brand";
import { Screen, SpeedBadge } from "../components/Screen";
import { C, EASE_IN_OUT, EASE_OUT, MONO, SANS, clamp } from "../theme";
import { Brackets, Cut, Hand, INK, Mark, Pill, Push, RingCheck, Spark, Stage, Typed } from "./kit";

const Center: React.FC<{ y?: number; children: React.ReactNode; style?: React.CSSProperties }> = ({ y = 540, children, style }) => (
  <div style={{ position: "absolute", left: 0, right: 0, top: y, translate: "0 -50%", display: "flex", justifyContent: "center", alignItems: "center", ...style }}>{children}</div>
);

/* 1 · "Still SSH-ing into every node, one by one?" typed over drifting fragments of the real UI. */
export const M1Problem: React.FC = () => (
  <Stage>
    <Push from={1} to={1.14}>
      <Cut name="row-skill1" width={900} x={600} y={140} at={2} depth={1.0} ry={22} />
      <Cut name="tile-hosts" width={440} x={1650} y={440} at={6} depth={1.1} ry={-28} />
      <Cut name="card-health" width={460} x={240} y={720} at={4} depth={1.2} ry={30} />
      <Cut name="hosts" width={520} x={270} y={340} at={8} depth={0.6} ry={26} rx={4} />
      <Cut name="row-crm" width={1100} x={1340} y={190} at={10} depth={0.35} ry={-20} />
      <Cut name="chart" width={780} x={1520} y={840} at={14} depth={0.3} ry={-24} />
      <Cut name="row-showattr" width={1000} x={660} y={915} at={18} depth={0.15} ry={16} />
    </Push>
    <Center>
      <div style={{ position: "absolute", width: 1500, height: 420, borderRadius: "50%", background: "radial-gradient(closest-side, rgba(5,8,6,0.85), transparent)" }} />
      <div style={{ position: "absolute" }}><Typed text="Still SSH-ing into" at={6} cps={20} out={62} /></div>
      <div style={{ position: "absolute" }}><Typed text="every node, one by one?" at={70} cps={22} /></div>
    </Center>
  </Stage>
);

/* 2 · The logo, and a pill that grows into what KernelAgent is. */
export const M2Logo: React.FC = () => {
  const f = useCurrentFrame();
  const p = interpolate(f, [0, 24], [0, 1], { ...clamp, easing: EASE_OUT });
  return (
    <Stage glow={1.1}>
      <Center y={430}>
        <div style={{ opacity: p, scale: String(interpolate(p, [0, 1], [0.86, 1])), filter: `blur(${(1 - p) * 18}px)` }}><Wordmark size={128} /></div>
      </Center>
      <Center y={650}><Pill short="AI" long="AI operations agent for SAP & Linux" at={26} grow={56} size={40} /></Center>
    </Stage>
  );
};

/* 3 · A sliding headline. */
export const M3Ticker: React.FC = () => {
  const f = useCurrentFrame();
  const words = "Ask about one host or your whole fleet".split(" ");
  return (
    <Stage>
      <Center>
        <div style={{ display: "flex", gap: 30, translate: `${interpolate(f, [0, 80], [330, -330])}px 0px`, maskImage: "linear-gradient(90deg, transparent, black 18%, black 82%, transparent)", WebkitMaskImage: "linear-gradient(90deg, transparent, black 18%, black 82%, transparent)", padding: "0 400px" }}>
          {words.map((w, i) => {
            const t = interpolate(f, [i * 4, i * 4 + 14], [0, 1], clamp);
            return (
              <span key={i} style={{ fontFamily: SANS, fontSize: 112, fontWeight: 380, letterSpacing: "-0.045em", whiteSpace: "nowrap", opacity: t, filter: `blur(${(1 - t) * 10}px)`,
                color: i >= 4 ? undefined : INK.dark.fg, backgroundImage: i >= 4 ? `linear-gradient(100deg, ${C.fg}, ${C.accentText})` : undefined, WebkitBackgroundClip: i >= 4 ? "text" : undefined, WebkitTextFillColor: i >= 4 ? "transparent" : undefined }}>
                {w}
              </span>
            );
          })}
        </div>
      </Center>
    </Stage>
  );
};

/* 4 · One button, very close, in a band of light. */
export const M4Button: React.FC = () => {
  const f = useCurrentFrame();
  const press = interpolate(f, [40, 44, 52], [1, 0.94, 1], clamp);
  return (
    <Stage glow={0.7}>
      <AbsoluteFill style={{ top: 380, height: 320, background: "linear-gradient(90deg, transparent, rgba(150,255,200,0.28) 25%, rgba(220,255,235,0.42) 50%, rgba(150,255,200,0.28) 75%, transparent)", filter: "blur(30px)" }} />
      <AbsoluteFill style={{ top: 520, height: 40, background: "linear-gradient(90deg, transparent, rgba(255,255,255,0.35), transparent)", filter: "blur(18px)" }} />
      <Push from={1.04} to={1}>
        <Cut name="btn-newchat" width={760} x={960} y={540} at={0} from="none" drift={0.2} radius={44} glow="rgba(79,240,160,0.5)" style={{ scale: String(press) }} />
      </Push>
      <Hand path={[{ at: 8, x: 1500, y: 900 }, { at: 36, x: 1020, y: 560 }, { at: 70, x: 1030, y: 566 }]} clicks={[42]} size={90} />
    </Stage>
  );
};

/* 5 · The real session in a steep perspective: a question in plain English, then the work begins. */
export const M5Browser: React.FC = () => (
  <Stage>
    <Screen
      width={1480}
      enter={0}
      tilt={[{ at: 0, rx: 16, ry: -30, rz: 3 }, { at: 150, rx: 9, ry: -18, rz: 1.5 }]}
      cam={[{ at: 0, x: 760, y: 560, zoom: 0.98, cx: 1080, cy: 700 }, { at: 150, x: 760, y: 500, zoom: 1.06, cx: 1050, cy: 690 }]}
    >
      <Video src={staticFile("rec/plan.mp4")} trimBefore={45} playbackRate={3} muted style={{ width: 1440, height: 900, display: "block" }} />
    </Screen>
    <div style={{ position: "absolute", left: 120, top: 70 }}><Typed text="Ask in plain English." at={10} cps={20} size={84} /></div>
    <SpeedBadge rate={3} at={20} x={120} y={190} />
  </Stage>
);

/* 6 · "It checks [the real tool calls] every node", then the calls fan out to be read. */
const ROWS = ["row-skill1", "row-crm", "row-showattr", "row-srstate"];
export const M6Checks: React.FC = () => {
  const f = useCurrentFrame();
  const fan = interpolate(f, [78, 108], [0, 1], { ...clamp, easing: EASE_IN_OUT });
  const words = interpolate(f, [70, 84], [1, 0], clamp);
  return (
    <Stage>
      <div style={{ position: "absolute", right: 1920 - 600, top: 540, translate: "0 -50%", opacity: words }}><Typed text="It checks" at={4} cps={18} size={104} caret={false} /></div>
      <div style={{ position: "absolute", left: 1330, top: 540, translate: "0 -50%", opacity: words }}><Typed text="every node." at={30} cps={18} size={104} /></div>
      {ROWS.map((name, i) => {
        const y0 = 540 + (i - 1.5) * 54, y1 = 400 + i * 96;
        return (
          <Cut key={name} name={name} width={interpolate(fan, [0, 1], [700, 1440])} x={960} y={interpolate(fan, [0, 1], [y0, y1])} at={10 + i * 7}
            ry={interpolate(fan, [0, 1], [-16, 0])} rx={interpolate(fan, [0, 1], [6, 0])} drift={0.3} radius={10} glow="rgba(163,230,53,0.25)" />
        );
      })}
      <div style={{ position: "absolute", left: 0, right: 0, top: 230, display: "flex", justifyContent: "center", opacity: interpolate(f, [100, 112], [0, 1], clamp) }}>
        <Typed text="Read-only. Every command on screen." at={100} cps={30} size={64} />
      </div>
    </Stage>
  );
};

/* 7 · The plan, scanned: brackets lock on, then the fields that matter light up. */
const K = 1100 / 1036, PX = 410, PY = 236;
const ui = (x: number, y: number, w: number, h: number) => ({ x: PX + x * K, y: PY + y * K, w: w * K, h: h * K });
export const M7Plan: React.FC = () => (
  <Stage>
    <Push from={1} to={1.05}>
      <Cut name="plan-card" width={1100} x={960} y={PY + (668 * K) / 2} crop={668} at={0} from="below" drift={0.15} radius={18} />
      <Brackets {...ui(0, 0, 1036, 668)} at={18} />
      <Mark {...ui(16, 16, 146, 24)} at={44} color={C.warn} label="Risk set by the engine" side="right" />
      <Mark {...ui(16, 540, 640, 24)} at={74} color={C.warn} label="from the commands themselves" side="right" />
      <Mark {...ui(16, 44, 640, 26)} at={104} color={C.accentText} label="One plan, both cluster nodes" side="right" />
    </Push>
    <div style={{ position: "absolute", left: 0, right: 0, top: 70, display: "flex", justifyContent: "center" }}>
      <Typed text="Then it writes the plan." at={4} cps={22} size={88} />
    </div>
  </Stage>
);

/* 8 · "And 35 seconds later" (the session's own duration, from the audit log). */
export const M8Later: React.FC = () => (
  <Stage glow={0.8}>
    <Center><Typed text="And 35 seconds later" at={4} cps={22} size={116} /></Center>
  </Stage>
);

/* 9 · Light. The spark, then "Your turn to ✦ decide." */
export const M9Turn: React.FC = () => {
  const f = useCurrentFrame();
  const big = interpolate(f, [0, 26], [0.2, 1], { ...clamp, easing: EASE_OUT });
  const shrink = interpolate(f, [30, 52], [0, 1], { ...clamp, easing: EASE_IN_OUT });
  return (
    <Stage mode="light">
      <Center>
        <div style={{ position: "absolute", opacity: 1 - shrink, scale: String(big * (1 - shrink * 0.85)), rotate: `${f * 1.2}deg`, filter: "drop-shadow(0 30px 60px rgba(34,229,132,0.35))" }}>
          <Spark size={560} soft />
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 28, opacity: interpolate(f, [34, 40], [0, 1], clamp) }}>
          <Typed text="Your turn to" at={36} cps={22} size={116} mode="light" caret={false} />
          <div style={{ opacity: shrink, scale: String(shrink), rotate: `${f * 1.2}deg` }}><Spark size={104} /></div>
          <Typed text="decide." at={66} cps={18} size={116} mode="light" />
        </div>
      </Center>
    </Stage>
  );
};

/* 10 · The plan in the light theme, every command with its verification and undo; the reason pulled forward. */
export const M10Read: React.FC = () => (
  <Stage mode="light">
    <Screen
      width={1440}
      enter={0}
      tilt={[{ at: 0, rx: 14, ry: 24, rz: -2 }, { at: 120, rx: 8, ry: 14, rz: -1 }]}
      cam={[{ at: 0, x: 720, y: 450, zoom: 0.8, cx: 980, cy: 660 }, { at: 120, x: 720, y: 450, zoom: 0.86, cx: 980, cy: 650 }]}
    >
      <Img src={staticFile("ui/light-plan-end.png")} style={{ width: 1440, height: 900, display: "block" }} />
    </Screen>
    <Cut name="plan-why" mode="light" width={1150} x={1040} y={896} at={40} from="below" radius={12} glow="rgba(251,191,36,0.35)" />
    <div style={{ position: "absolute", left: 120, top: 70 }}><Typed text="Read every command." at={6} cps={22} size={84} mode="light" /></div>
  </Stage>
);

/* 11 · The decision: tick the acknowledgement, hover Approve. Nothing is clicked. */
const DK = 1500 / 1032, DX = 960 - 750, DY = 560 - (90 * DK) / 2;
export const M11Decide: React.FC = () => {
  const f = useCurrentFrame();
  const on = interpolate(f, [44, 50], [0, 1], clamp);
  return (
    <Stage mode="light">
      <Cut name="plan-decide-off" mode="light" width={1500} x={960} y={560} at={0} from="below" drift={0} radius={16} style={{ opacity: 1 - on }} />
      <div style={{ opacity: on }}><Cut name="plan-decide-on" mode="light" width={1500} x={960} y={560} at={0} from="none" drift={0} radius={16} /></div>
      <div style={{ position: "absolute", left: DX + 830 * DK, top: DY + 46 * DK, width: 190 * DK, height: 40 * DK, borderRadius: 14, opacity: interpolate(f, [84, 96], [0, 1], clamp),
        boxShadow: `0 0 ${40 + 16 * Math.sin(f / 6)}px rgba(34,229,132,0.75)` }} />
      <Hand mode="light" size={84} path={[{ at: 14, x: 700, y: 900 }, { at: 40, x: DX + 24 * DK, y: DY + 24 * DK }, { at: 64, x: DX + 24 * DK, y: DY + 24 * DK }, { at: 92, x: DX + 935 * DK, y: DY + 68 * DK }, { at: 130, x: DX + 945 * DK, y: DY + 70 * DK }]} clicks={[46]} />
      <div style={{ position: "absolute", left: 0, right: 0, top: 230, display: "flex", justifyContent: "center" }}>
        <Typed text="Nothing runs until you approve." at={6} cps={24} size={88} mode="light" />
      </div>
    </Stage>
  );
};

/* 12 · What happens next, as the engine enforces it. */
export const M12Run: React.FC = () => {
  const f = useCurrentFrame();
  const away = interpolate(f, [58, 70], [1, 0], clamp);
  return (
    <Stage mode="light">
      <Center style={{ opacity: away, scale: String(interpolate(away, [0, 1], [0.8, 1])) }}><Pill short="One host at a time" long="One host at a time · rolled back on failure" at={0} grow={26} mode="light" size={44} /></Center>
      <Center><RingCheck at={70} label="Verified after every step" mode="light" /></Center>
    </Stage>
  );
};

/* 13 · Asked to destroy: the real refusal. */
export const M13Refuse: React.FC = () => (
  <Stage mode="light" hue="danger">
    <div style={{ position: "absolute", left: 0, right: 0, top: 150, display: "flex", justifyContent: "center" }}>
      <Typed text="Asked to destroy? It says no." at={4} cps={24} size={88} mode="light" />
    </div>
    <Cut name="bubble-rmrf" mode="light" width={900} x={1230} y={470} at={30} from="right" radius={22} />
    <Cut name="refuse-rmrf" mode="light" width={1500} x={960} y={660} at={48} from="below" radius={14} glow="rgba(248,113,113,0.35)" />
  </Stage>
);

/* 14 · Quick flashes of what else ships, each a real element. */
const FLASHES: { name: string; text: string; width: number; extra?: string }[] = [
  { name: "chart", text: "Live metrics from Prometheus.", width: 1240 },
  { name: "report", text: "Root-cause reports, as PDF.", width: 1500 },
  { name: "connectors", text: "Trento, MLM, Prometheus, Loki.", width: 920 },
  { name: "skill-learned1", text: "Runbooks it learns from you.", width: 1400, extra: "skill-learned2" },
  { name: "audit-row", text: "Every command, audited.", width: 1400 },
  { name: "model", text: "Bring your own LLM.", width: 1400 },
];
const BEAT = 38;
export const M14Flashes: React.FC = () => {
  const f = useCurrentFrame();
  const i = Math.min(FLASHES.length - 1, Math.floor(f / BEAT));
  const it = FLASHES[i];
  const local = f - i * BEAT;
  return (
    <Stage mode="light">
      <div key={i} style={{ position: "absolute", inset: 0, opacity: interpolate(local, [0, 5], [0, 1], clamp), filter: `blur(${interpolate(local, [0, 6], [14, 0], clamp)}px)` }}>
        <div style={{ position: "absolute", left: 0, right: 0, top: 150, display: "flex", justifyContent: "center" }}>
          <div style={{ fontFamily: SANS, fontSize: 84, fontWeight: 380, letterSpacing: "-0.045em", color: INK.light.fg }}>{it.text}</div>
        </div>
        <div style={{ position: "absolute", inset: 0, translate: `${interpolate(local, [0, BEAT], [40, -40])}px 0px` }}>
          <Cut name={it.name} mode="light" width={it.width} x={960} y={it.extra ? 560 : 620} at={-20} from="none" ry={interpolate(local, [0, BEAT], [-8, 8])} rx={6} drift={0} />
          {it.extra && <Cut name={it.extra} mode="light" width={it.width} x={960} y={700} at={-20} from="none" ry={interpolate(local, [0, BEAT], [-8, 8])} rx={6} drift={0} />}
        </div>
        <div style={{ position: "absolute", left: 0, right: 0, bottom: 124, display: "flex", justifyContent: "center", gap: 12 }}>
          {FLASHES.map((_, j) => <span key={j} style={{ width: j === i ? 34 : 10, height: 10, borderRadius: 99, background: j === i ? C.accent : "rgba(11,18,32,0.15)" }} />)}
        </div>
      </div>
    </Stage>
  );
};

/* 15 · The promise, then "Stay in control." with sweeping curves. */
export const M15Control: React.FC = () => {
  const f = useCurrentFrame();
  const sweep = interpolate(f, [70, 150], [0, 1], { ...clamp, easing: EASE_OUT });
  return (
    <Stage mode="light">
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0, opacity: interpolate(f, [70, 84], [0, 1], clamp) }}>
        {[0, 1, 2].map((k) => {
          const s = 1.6 + k * 0.5 - sweep * 0.5;
          return (
            <path key={k} d="M0 -46 C6 -14 14 -6 46 0 C14 6 6 14 0 46 C-6 14 -14 6 -46 0 C-14 -6 -6 -14 0 -46 Z" transform={`translate(960 540) scale(${s * 12}) rotate(${sweep * 20 + k * 8})`}
              fill="none" stroke={k === 1 ? C.green : C.accent} strokeOpacity={0.35 - k * 0.08} strokeWidth={0.18} />
          );
        })}
      </svg>
      <Center><Typed text="Faster answers. Safer changes." at={4} cps={28} size={104} mode="light" out={64} /></Center>
      <Center><Typed text="Stay in control." at={78} cps={18} size={124} mode="light" /></Center>
    </Stage>
  );
};

/* 16 · The end card. */
export const M16End: React.FC = () => {
  const f = useCurrentFrame();
  const p = interpolate(f, [0, 22], [0, 1], { ...clamp, easing: EASE_OUT });
  return (
    <Stage mode="light">
      <Center y={470}>
        <div style={{ opacity: p, scale: String(interpolate(p, [0, 1], [0.9, 1])), filter: `blur(${(1 - p) * 14}px)` }}><Wordmark size={124} mode="light" /></div>
      </Center>
      <Center y={690}><Pill short="Self-hosted" long="Self-hosted · Bring your own LLM" at={18} grow={44} mode="light" size={34} /></Center>
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 128, textAlign: "center", fontFamily: MONO, fontSize: 22, color: INK.light.dim, opacity: interpolate(f, [60, 76], [0, 1], clamp) }}>
        SAP & Linux fleets on SUSE · Trento · Multi-Linux Manager · Prometheus · Loki
      </div>
    </Stage>
  );
};
