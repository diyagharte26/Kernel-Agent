// Sizes in UI pixels of the cut-out elements in public/el/<mode>/ (captured at 3×), read from the images themselves.
export const SIZES: Record<"dark" | "light", Record<string, { w: number; h: number }>> = {
 "dark": {
  "audit-row": {
   "w": 886,
   "h": 88
  },
  "btn-approve-on": {
   "w": 220,
   "h": 44
  },
  "btn-approve": {
   "w": 220,
   "h": 44
  },
  "btn-newchat": {
   "w": 241,
   "h": 42
  },
  "btn-verify": {
   "w": 126,
   "h": 44
  },
  "bubble-question": {
   "w": 879,
   "h": 48
  },
  "bubble-rmrf": {
   "w": 610,
   "h": 48
  },
  "card-cluster": {
   "w": 335,
   "h": 150
  },
  "card-health": {
   "w": 335,
   "h": 150
  },
  "card-klp": {
   "w": 335,
   "h": 150
  },
  "card-patches": {
   "w": 335,
   "h": 150
  },
  "chart": {
   "w": 1036,
   "h": 376
  },
  "composer": {
   "w": 1138,
   "h": 58
  },
  "connectors": {
   "w": 888,
   "h": 521
  },
  "hosts": {
   "w": 440,
   "h": 359
  },
  "incident": {
   "w": 888,
   "h": 78
  },
  "model": {
   "w": 888,
   "h": 78
  },
  "panel-plan": {
   "w": 292,
   "h": 800
  },
  "plan-ack-on": {
   "w": 1010,
   "h": 32
  },
  "plan-ack": {
   "w": 1010,
   "h": 32
  },
  "plan-badges": {
   "w": 1010,
   "h": 34
  },
  "plan-card": {
   "w": 1036,
   "h": 846
  },
  "plan-decide-off": {
   "w": 1032,
   "h": 90
  },
  "plan-decide-on": {
   "w": 1032,
   "h": 90
  },
  "plan-decide": {
   "w": 1010,
   "h": 48
  },
  "plan-step1": {
   "w": 982,
   "h": 44
  },
  "plan-step2": {
   "w": 982,
   "h": 24
  },
  "plan-title": {
   "w": 1006,
   "h": 30
  },
  "plan-why": {
   "w": 633,
   "h": 32
  },
  "refuse-rmrf": {
   "w": 1052,
   "h": 69
  },
  "refuse-shadow": {
   "w": 1052,
   "h": 68
  },
  "report": {
   "w": 1036,
   "h": 64
  },
  "roles": {
   "w": 900,
   "h": 154
  },
  "row-crm": {
   "w": 1032,
   "h": 38
  },
  "row-propose": {
   "w": 1032,
   "h": 38
  },
  "row-showattr": {
   "w": 1032,
   "h": 38
  },
  "row-skill1": {
   "w": 1032,
   "h": 38
  },
  "row-skill2": {
   "w": 1032,
   "h": 38
  },
  "row-srstate": {
   "w": 1032,
   "h": 38
  },
  "skill-cve": {
   "w": 886,
   "h": 73
  },
  "skill-klp": {
   "w": 886,
   "h": 73
  },
  "skill-learned1": {
   "w": 886,
   "h": 72
  },
  "skill-learned2": {
   "w": 886,
   "h": 73
  },
  "tile-connectors": {
   "w": 278,
   "h": 74
  },
  "tile-hosts": {
   "w": 278,
   "h": 74
  },
  "tile-runbooks": {
   "w": 278,
   "h": 74
  }
 },
 "light": {
  "audit-row": {
   "w": 886,
   "h": 88
  },
  "btn-approve-on": {
   "w": 220,
   "h": 44
  },
  "btn-approve": {
   "w": 220,
   "h": 44
  },
  "btn-newchat": {
   "w": 241,
   "h": 42
  },
  "btn-verify": {
   "w": 126,
   "h": 44
  },
  "bubble-question": {
   "w": 879,
   "h": 48
  },
  "bubble-rmrf": {
   "w": 610,
   "h": 48
  },
  "card-cluster": {
   "w": 335,
   "h": 150
  },
  "card-health": {
   "w": 335,
   "h": 150
  },
  "card-klp": {
   "w": 335,
   "h": 150
  },
  "card-patches": {
   "w": 335,
   "h": 150
  },
  "chart": {
   "w": 1036,
   "h": 376
  },
  "composer": {
   "w": 1138,
   "h": 58
  },
  "connectors": {
   "w": 888,
   "h": 521
  },
  "hosts": {
   "w": 440,
   "h": 359
  },
  "incident": {
   "w": 888,
   "h": 78
  },
  "model": {
   "w": 888,
   "h": 78
  },
  "panel-plan": {
   "w": 292,
   "h": 800
  },
  "plan-ack-on": {
   "w": 1010,
   "h": 32
  },
  "plan-ack": {
   "w": 1010,
   "h": 32
  },
  "plan-badges": {
   "w": 1010,
   "h": 34
  },
  "plan-card": {
   "w": 1036,
   "h": 846
  },
  "plan-decide-off": {
   "w": 1032,
   "h": 90
  },
  "plan-decide-on": {
   "w": 1032,
   "h": 90
  },
  "plan-decide": {
   "w": 1010,
   "h": 48
  },
  "plan-step1": {
   "w": 982,
   "h": 44
  },
  "plan-step2": {
   "w": 982,
   "h": 24
  },
  "plan-title": {
   "w": 1006,
   "h": 30
  },
  "plan-why": {
   "w": 633,
   "h": 32
  },
  "refuse-rmrf": {
   "w": 1052,
   "h": 69
  },
  "refuse-shadow": {
   "w": 1052,
   "h": 68
  },
  "report": {
   "w": 1036,
   "h": 64
  },
  "roles": {
   "w": 900,
   "h": 154
  },
  "row-crm": {
   "w": 1032,
   "h": 38
  },
  "row-propose": {
   "w": 1032,
   "h": 38
  },
  "row-showattr": {
   "w": 1032,
   "h": 38
  },
  "row-skill1": {
   "w": 1032,
   "h": 38
  },
  "row-skill2": {
   "w": 1032,
   "h": 38
  },
  "row-srstate": {
   "w": 1032,
   "h": 38
  },
  "skill-cve": {
   "w": 886,
   "h": 73
  },
  "skill-klp": {
   "w": 886,
   "h": 73
  },
  "skill-learned1": {
   "w": 886,
   "h": 72
  },
  "skill-learned2": {
   "w": 886,
   "h": 73
  },
  "tile-connectors": {
   "w": 278,
   "h": 74
  },
  "tile-hosts": {
   "w": 278,
   "h": 74
  },
  "tile-runbooks": {
   "w": 278,
   "h": 74
  }
 }
};
