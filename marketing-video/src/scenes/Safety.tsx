import React from "react";
import { Video } from "@remotion/media";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame } from "remotion";
import { Backdrop } from "../components/Backdrop";
import { IconTile } from "../components/Icons";
import { Focus, Screen, SpeedBadge } from "../components/Screen";
import { Body, Eyebrow, Kinetic } from "../components/Type";
import { C, EASE_IN, EASE_OUT, MONO, SANS, clamp } from "../theme";

/* What the agent may do, as the product's own introduction states it. */
const TIERS = [
  { who: "On its own", what: "Read", icon: "eye", color: C.green, text: "Checks that only read run without asking.", examples: ["crm_mon -1 -r", "zypper lp", "journalctl -u sshd -n 100", "hdbnsutil -sr_state"] },
  { who: "After you approve", what: "Change", icon: "check", color: C.warn, text: "Runs only from a plan you approved, one host at a time.", examples: ["zypper patch", "systemctl restart chronyd", "crm resource cleanup"] },
  { who: "Never", what: "Destroy", icon: "ban", color: C.danger, text: "Refused by the engine, even inside an approved plan.", examples: ["rm -rf /", "mkfs", "dd to a device", "erasing the cluster configuration"] },
];

/* 8 · Guardrails: read, change, never; then two real refusals. */
export const Guardrails: React.FC = () => {
  const f = useCurrentFrame();
  const leave = interpolate(f, [178, 206], [0, 1], { ...clamp, easing: EASE_IN });
  return (
    <AbsoluteFill>
      <Backdrop glow={0.75} tint={f > 190 ? "warn" : "blue"} />
      <AbsoluteFill style={{ opacity: 1 - leave, translate: `0px ${-60 * leave}px` }}>
        <AbsoluteFill style={{ alignItems: "center", paddingTop: 90, gap: 22 }}>
          <Eyebrow at={0}>Guardrails</Eyebrow>
          <Kinetic text="Read. Change. *Never.*" at={6} size={92} />
        </AbsoluteFill>
        {TIERS.map((t, i) => {
          const at = 34 + i * 16;
          const p = interpolate(f, [at, at + 26], [0, 1], { ...clamp, easing: EASE_OUT });
          return (
            <div
              key={t.what}
              style={{
                position: "absolute",
                left: 150 + i * 560,
                top: 330,
                width: 500,
                height: 560,
                opacity: p,
                translate: `0px ${(1 - p) * 70}px`,
                borderRadius: 26,
                padding: 40,
                background: "linear-gradient(170deg, rgba(14,28,54,0.92), rgba(5,12,26,0.92))",
                border: `1px solid color-mix(in srgb, ${t.color} 30%, transparent)`,
                boxShadow: `0 30px 80px rgba(0,0,0,0.45), inset 0 1px 0 color-mix(in srgb, ${t.color} 45%, transparent)`,
                fontFamily: SANS,
              }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
                <IconTile name={t.icon} color={t.color} size={70} />
                <div>
                  <div style={{ fontSize: 22, color: C.fg2 }}>{t.who}</div>
                  <div style={{ fontSize: 50, fontWeight: 750, letterSpacing: "-0.03em", color: t.color }}>{t.what}</div>
                </div>
              </div>
              <div style={{ fontSize: 26, lineHeight: 1.4, color: C.fg, marginTop: 28 }}>{t.text}</div>
              <div style={{ display: "flex", flexDirection: "column", gap: 12, marginTop: 30 }}>
                {t.examples.map((e, j) => (
                  <div
                    key={e}
                    style={{
                      fontFamily: MONO,
                      fontSize: 21,
                      color: C.fg2,
                      padding: "10px 16px",
                      borderRadius: 10,
                      background: "rgba(0,0,0,0.35)",
                      border: `1px solid ${C.line}`,
                      opacity: interpolate(f, [at + 20 + j * 6, at + 32 + j * 6], [0, 1], clamp),
                      textDecoration: t.what === "Destroy" ? "line-through" : undefined,
                      textDecorationColor: C.danger,
                    }}
                  >
                    <span style={{ color: C.muted }}>$ </span>{e}
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </AbsoluteFill>

      {f > 180 && (
        <AbsoluteFill>
          <AbsoluteFill style={{ alignItems: "center", paddingTop: 80, gap: 20 }}>
            <Eyebrow at={196} color={C.danger}>Asked to destroy. Asked for secrets.</Eyebrow>
            <Kinetic text="It says *no.*" at={202} size={84} />
          </AbsoluteFill>
          <Screen
            width={860}
            enter={192}
            tilt={[{ at: 192, rx: 0, ry: 16 }, { at: 420, rx: 0, ry: 9 }]}
            cam={[{ at: 192, x: 720, y: 450, zoom: 1, cx: 510, cy: 600 }, { at: 420, x: 720, y: 300, zoom: 1.12, cx: 510, cy: 600 }]}
          >
            <Video src={staticFile("rec/refuse.mp4")} trimBefore={15} playbackRate={2} muted style={{ width: 1440, height: 900, display: "block" }} />
          </Screen>
          <Screen
            width={860}
            enter={204}
            tilt={[{ at: 204, rx: 0, ry: -16 }, { at: 420, rx: 0, ry: -9 }]}
            cam={[{ at: 204, x: 720, y: 450, zoom: 1, cx: 1410, cy: 600 }, { at: 420, x: 720, y: 300, zoom: 1.12, cx: 1410, cy: 600 }]}
            overlay={<Focus x={334} y={170} w={1050} h={56} at={290} label="No secrets, ever" side="bottom" color={C.danger} fontSize={24} dim={0.45} />}
          >
            <Img src={staticFile("ui/chat-shadow-end.png")} style={{ width: 1440, height: 900, display: "block" }} />
          </Screen>
          <SpeedBadge rate={2} at={210} x={110} y={985} />
          <div style={{ position: "absolute", left: 0, right: 0, top: 960, display: "flex", justifyContent: "center" }}>
            <Body at={250} size={30} style={{ textAlign: "center" }}>
              Destructive commands are refused, even when someone asks it to skip approval.
            </Body>
          </div>
        </AbsoluteFill>
      )}
    </AbsoluteFill>
  );
};

/* 9 · Plan and approve: the real high-risk plan from the reboot session, waiting for a person. */
const stage = (f: number, a: number, b: number) => interpolate(f, [a - 8, a + 8, b - 8, b + 8], [0, 1, 1, 0], clamp);

export const Approve: React.FC = () => {
  const f = useCurrentFrame();
  const pics: [string, number, number][] = [["live-plan-card", -100, 172], ["live-plan-end", 172, 338], ["live-plan-panel2", 338, 999]];
  return (
    <AbsoluteFill>
      <Backdrop glow={0.7} tint="warn" />
      <Screen
        width={1560}
        enter={0}
        tilt={[{ at: 0, rx: 16, ry: 0 }, { at: 40, rx: 0, ry: 0 }]}
        cam={[
          { at: 0, x: 720, y: 450, zoom: 0.9 },
          { at: 42, x: 700, y: 240, zoom: 1.9 },
          { at: 95, x: 760, y: 250, zoom: 1.9 },
          { at: 130, x: 720, y: 690, zoom: 1.75 },
          { at: 165, x: 720, y: 700, zoom: 1.75 },
          { at: 200, x: 850, y: 235, zoom: 1.6 },
          { at: 250, x: 850, y: 235, zoom: 1.6 },
          { at: 285, x: 860, y: 500, zoom: 1.6 },
          { at: 330, x: 860, y: 505, zoom: 1.6 },
          { at: 372, x: 1060, y: 360, zoom: 1.18 },
          { at: 480, x: 1080, y: 370, zoom: 1.24 },
        ]}
        overlay={
          <>
            <Focus x={345} y={200} w={150} h={28} at={50} out={100} label="Risk level set by the engine" side="bottom" color={C.warn} fontSize={13} />
            <Focus x={351} y={720} w={660} h={32} at={132} out={168} label="Derived from the commands themselves" side="top" color={C.warn} fontSize={13} />
            <Focus x={350} y={156} w={1000} h={136} at={205} out={250} label="Command · verification · rollback, for every step" side="bottom" fontSize={13} />
            <Focus x={345} y={468} w={1010} h={84} at={290} out={330} label="A person reads, acknowledges and approves" side="top" color={C.green} fontSize={13} />
          </>
        }
      >
        {pics.map(([name, a, b]) => (
          <Img key={name} src={staticFile(`ui/${name}.png`)} style={{ position: "absolute", inset: 0, width: 1440, height: 900, opacity: stage(f, a, b) }} />
        ))}
      </Screen>
      <AbsoluteFill style={{ top: "auto", height: 380, background: "linear-gradient(rgba(4,9,21,0), rgba(4,9,21,0.94) 55%)" }} />
      <div style={{ position: "absolute", left: 110, bottom: 96, width: 1700 }}>
        <div style={{ position: "absolute", bottom: 0, opacity: interpolate(f, [228, 240], [1, 0], clamp) }}>
          <Eyebrow at={10} color={C.warn}>03 · Plan</Eyebrow>
          <div style={{ height: 18 }} />
          <Kinetic text="Every change is a *plan.*" at={16} size={78} align="left" />
        </div>
        <div style={{ position: "absolute", bottom: 0, opacity: interpolate(f, [238, 250], [0, 1], clamp) * interpolate(f, [352, 364], [1, 0], clamp) }}>
          <Eyebrow at={240} color={C.green}>04 · Approve</Eyebrow>
          <div style={{ height: 18 }} />
          <Kinetic text="Every plan needs a *human.*" at={246} size={78} align="left" />
        </div>
        <div style={{ position: "absolute", bottom: 0, opacity: interpolate(f, [362, 374], [0, 1], clamp) }}>
          <Eyebrow at={364} color={C.accentText}>05 · Run and roll back</Eyebrow>
          <div style={{ height: 18 }} />
          <Kinetic text="One host at a time. *Rolled back* on failure." at={370} size={70} align="left" />
        </div>
      </div>
    </AbsoluteFill>
  );
};
