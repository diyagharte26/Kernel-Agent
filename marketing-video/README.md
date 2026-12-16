# KernelAgent product film

A 2½-minute product film for KernelAgent, built with [Remotion](https://www.remotion.dev). Every UI shot is the real
application: screenshots and screen recordings captured from a running KernelAgent connected to a lab fleet (two SAP
HANA cluster nodes, a live-patching server, Multi-Linux Manager and Trento). Nothing in the product is mocked up.

Output: `out/kernelagent-film.mp4`, and the 64-second cut used in the project README, `out/kernelagent-motion.mp4`
(both 1920×1080, 30 fps, H.264).

## Storyboard

| # | Scene | What the viewer sees | Footage |
|---|---|---|---|
| 1 | Hook | "Your SAP landscape runs on Linux. When it breaks, the answers are everywhere." | Motion graphics |
| 2 | Scatter | The real tools and commands an engineer juggles, pulled into one point | Motion graphics |
| 3 | Reveal | Logo, "Talk to your fleet in plain English." | Brand |
| 4 | Mission control | Start screen; camera visits hosts, connectors, runbooks, the HANA check | `ui/start.png` |
| 5 | Ask, investigate | A real session: question typed, runbooks loaded, read-only checks on both cluster nodes (3×) | `rec/plan.mp4` |
| 6 | Architecture | Bring your own LLM ↔ KernelAgent ↔ Trento, MLM, Prometheus, Loki, SSH; docs, runbooks, memory | Motion graphics |
| 7 | Live metrics | A Prometheus range query drawn as a chart in the chat | `ui/live-chart.png` |
| 8 | Guardrails | Read / Change / Never; a refused `rm -rf` (2×) and a refused `/etc/shadow` | `rec/refuse.mp4`, `ui/chat-shadow-end.png` |
| 9 | Plan and approve | The high-risk reboot plan: engine-set risk, command/verify/undo per step, acknowledgement, Approvals panel | `ui/live-plan-*.png` |
| 10 | Root cause analysis | A real RCA chat scrolled to its Markdown and PDF report (1.6×) | `rec/rca.mp4` |
| 11 | Learning | Skills, incident memory and the documentation index, as a carousel | `ui/settings-*.png` |
| 12 | Governance | The audit log, plus role profiles, encryption, scheduling, platforms, interfaces | `ui/settings-audit-log.png` |
| 13 | For the business | Faster answers, safer changes, knowledge that stays, with figures from the sessions shown | Motion graphics |
| 14 | End card | Wordmark, tagline, call to action | Brand |

Recordings played faster than real time carry a "3× · real session" badge.

## Edit and render

```bash
npm i
npx remotion studio                                    # preview and edit; each scene is also its own composition
npx remotion render KernelAgentFilm out/kernelagent-film.mp4 --crf=16
npx remotion render KernelAgentMotion out/kernelagent-motion.mp4
node scripts/stills.mjs /tmp/frames Approve:300 Rca:310  # check single frames
```

- Scene order and lengths: `src/Film.tsx`. Scenes: `src/scenes/`. Brand colours and fonts: `src/theme.ts`.
- Camera moves and callouts use UI pixels of the 1440×900 captures. `capture/layout/*.json` lists the position of
  every button, heading and code line on each captured page.
- **Music**: the compositions use the tracks in `public/audio/` (not committed). To use another, put it in `public/`
  and render with `--props='{"music":"music.mp3"}'`; it fades in and out on its own.
- **Call to action**: the end card says "See it on your own fleet"; change `cta` in `src/scenes/Closing.tsx`.

## Recapture the UI

The scripts in `capture/` drive the real web UI with headless Chrome. They open it with the link from
`./kernelagent open --no-browser` (never written to disk).

```bash
node capture/capture.mjs stills          # screenshots of every page and of selected chats
node capture/capture.mjs rca cve themes  # recordings of existing chats
node capture/capture.mjs refuse chart plan  # live chats: these ask the agent and run read-only commands on the fleet
node capture/extras.mjs                  # the plan card, Approvals panel and chart from those live chats
node capture/measure.mjs                 # element positions for callouts
```

`plan` leaves one plan waiting in Approvals; nothing is approved by these scripts. Reject it in the UI afterwards.
