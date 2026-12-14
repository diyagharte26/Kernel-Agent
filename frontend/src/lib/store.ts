import { create } from "zustand";
import { ApiError, api, auth, endSession, hold, release, renew, streamChat, type Approval, type ChatEvent, type Me, type Session, type SessionDetail, type SignedIn, type Status, type User } from "./api";
import { setTheme, themeOf } from "./theme";
import { eventTone, isActive, itemsFrom, resolveTool, turnStats, workingLabel, type Item } from "./format";

const local = {
  get: (key: string) => { try { return localStorage.getItem(key) || ""; } catch { return ""; } },
  set: (key: string, value: string) => { try { localStorage.setItem(key, value); } catch { /* private mode */ } },
};

/* What stays for the tab only: the engine token. It is the key to the whole engine, so it is never written where it
   outlives the tab. An account leaves nothing here at all: its refresh token is in a cookie scripts cannot read. */
const tab = {
  get: (key: string) => { try { return sessionStorage.getItem(key) || ""; } catch { return ""; } },
  set: (key: string, value: string) => { try { if (value) sessionStorage.setItem(key, value); else sessionStorage.removeItem(key); } catch { /* private mode */ } },
};

export type Screen = "loading" | "welcome" | "signin" | "setup" | "app";
export type SettingsTab = "appearance" | "security" | "model" | "hosts" | "mcp" | "channels" | "skills" | "incidents" | "notes" | "kb"
  | "members" | "organisation" | "audit" | "installation";
export type Page = { name: "chat" } | { name: "schedules" } | { name: "settings"; tab: SettingsTab };
/* A link the engine mailed (or an administrator passed on). Its secret is in the fragment, which is never sent to a server. */
export interface MailLink { kind: "register" | "verify" | "email" | "reset" | "invite"; secret: string }
export interface Toast { id: number; text: string; bad?: boolean }
export interface Ask {
  title: string; body?: string; confirm: string; danger?: boolean;
  input?: { label: string; placeholder?: string };
  resolve: (value: string | null) => void;
}

interface State {
  signedIn: boolean;
  operator: string;          // the name recorded with decisions made with the engine token
  user: User | null;         // the account that is signed in; null with the engine token
  permissions: string[];     // what to offer. The engine decides on every request, whatever is shown here
  platformAdmin: boolean;
  organisation: string;
  link: MailLink | null;
  proof: string;             // the engine token from a sign-in link: lets this visitor create an account without typing it
  screen: Screen;
  status: Status | null;
  page: Page;
  sessions: Session[];
  current: string | null;
  title: string;
  items: Item[];
  rendered: number;          // how many stored messages the transcript already shows
  streaming: boolean;
  working: string;
  suggestions: string[];     // follow-up questions for the last answer in the open chat
  approvals: Approval[];
  approvalTab: "pending" | "all";
  focus: string | null;
  panelOpen: boolean;        // the approvals drawer: every plan, across chats
  navOpen: boolean;          // sidebar on narrow screens
  sideCollapsed: boolean;    // sidebar on wide screens: a rail of icons instead of the chat list
  toasts: Toast[];
  ask: Ask | null;

  boot: () => Promise<void>;
  followHash: () => boolean;
  arrive: () => Promise<void>;
  connect: (token: string, operator: string) => Promise<void>;
  signIn: (result: SignedIn) => Promise<void>;
  loadUser: () => Promise<void>;
  setUser: (user: User) => void;
  enter: () => void;
  dropProof: () => void;
  forget: () => void;
  setOperator: (name: string) => void;
  go: (screen: Screen) => void;
  finishIntro: () => void;
  open: (page: Page) => void;
  loadStatus: () => Promise<Status>;
  loadSessions: () => Promise<void>;
  openSession: (id: string) => Promise<void>;
  newChat: () => void;
  deleteSession: (id: string) => Promise<void>;
  renameSession: (id: string, title: string) => Promise<void>;
  send: (text: string, replaceFrom?: number) => Promise<void>;
  retryLast: () => Promise<void>;
  stop: () => void;
  syncSession: () => Promise<void>;
  loadSuggestions: (id: string) => Promise<void>;
  pollApprovals: () => Promise<void>;
  decide: (approval: Approval, action: "approve" | "reject" | "rollback", body?: object) => Promise<void>;
  focusApproval: (id: string) => void;
  set: (patch: Partial<State>) => void;
  toggleSide: () => void;
  toast: (text: string, bad?: boolean) => void;
  confirm: (ask: Omit<Ask, "resolve">) => Promise<string | null>;
}

const LINKS = ["register", "verify", "email", "reset", "invite"] as const;
let target: { chat?: string; plan?: string } | null = null;      // what a notification pointed at, opened after signing in
let abort: AbortController | null = null;
let pollTimer: ReturnType<typeof setTimeout> | undefined;
let syncTimers: ReturnType<typeof setTimeout>[] = [];
let live = 0;
let turns = 0;
let toastId = 0;

export const useStore = create<State>((set, get) => {
  /* The background review writes into the chat a little after a turn or a plan ends: look again a few times. */
  const watch = () => {
    syncTimers.forEach(clearTimeout);
    syncTimers = [6, 15, 35, 70].map((s) => setTimeout(() => void get().syncSession(), s * 1000));
  };

  /* An answer arrives in many small pieces. They are collected and put on screen once per frame, so a fast
     model does not make the page lay the growing text out hundreds of times a second. */
  let pending = "", frame = 0;
  const flush = () => {
    cancelAnimationFrame(frame);
    frame = 0;
    if (!pending) return;
    const more = pending;
    pending = "";
    set((s) => {
      const last = s.items[s.items.length - 1];
      if (last?.kind === "assistant" && last.live) return { items: [...s.items.slice(0, -1), { ...last, text: last.text + more }], working: "Writing" };
      return { items: [...s.items, { key: `live${++live}`, kind: "assistant", text: more, live: true, fresh: true }], working: "Writing" };
    });
  };
  /* The reply is complete (`text` is all of it), or the turn ended: what was being written becomes a plain row. */
  const settle = (text?: string) => {
    flush();
    set((s) => {
      const at = s.items.findIndex((item) => item.kind === "assistant" && item.live);
      if (at < 0) return text?.trim() ? { items: [...s.items, { key: `live${++live}`, kind: "assistant", text, fresh: true }] } : {};
      const item = s.items[at] as Extract<Item, { kind: "assistant" }>;
      const final = text ?? item.text;
      const items = s.items.slice();
      if (final.trim()) items[at] = { ...item, text: final, live: false };
      else items.splice(at, 1);
      return { items };
    });
  };

  const onEvent = (event: ChatEvent) => {
    if (event.type === "delta") {
      pending += event.text;
      if (!frame) frame = requestAnimationFrame(flush);
      return;
    }
    if (event.type === "text") return settle(event.text);
    settle();
    const key = `live${++live}`;
    const add = (item: Item, working = "Thinking") => set((s) => ({ items: [...s.items, item], working }));
    if (event.type === "event") add({ key, kind: "event", tone: eventTone(event.kind), text: event.text, fresh: true });
    else if (event.type === "tool_call") {
      add({ key, kind: "tool", id: event.id, name: event.name, args: event.arguments, state: "running", label: "running", output: "", fresh: true },
        workingLabel(event.name, event.arguments));
    } else if (event.type === "tool_result") {
      set((s) => ({ items: resolveTool(s.items, event.id, event.output, event.meta, event.name, key, true), working: "Reading the results" }));
      if (event.meta?.approval_id) void get().pollApprovals();
    } else if (event.type === "error") add({ key, kind: "error", text: event.message, fresh: true });
    else if (event.type === "done" && event.stats?.tool_calls) add({ key, kind: "stats", text: turnStats(event.stats), fresh: true });
  };

  return {
    signedIn: false,
    operator: local.get("syspilot.operator"),
    user: null,
    permissions: [],
    platformAdmin: false,
    organisation: "",
    link: null,
    proof: "",
    screen: "loading",
    status: null,
    page: { name: "chat" },
    sessions: [],
    current: null,
    title: "New chat",
    items: [],
    rendered: 0,
    streaming: false,
    working: "",
    suggestions: [],
    approvals: [],
    approvalTab: "pending",
    focus: null,
    panelOpen: false,
    navOpen: false,
    sideCollapsed: local.get("syspilot.side") === "collapsed",
    toasts: [],
    ask: null,

    set: (patch) => set(patch),
    toggleSide: () => set((s) => {
      local.set("syspilot.side", s.sideCollapsed ? "open" : "collapsed");
      return { sideCollapsed: !s.sideCollapsed };
    }),

    /* What came with the address: the engine token of a sign-in link, the secret of a mailed link, or the chat or plan
       a notification is about. It is taken out of the address bar at once. */
    followHash: () => {
      const hash = new URLSearchParams(location.hash.slice(1));
      const kind = LINKS.find((name) => hash.get(name));
      const token = hash.get("token"), chat = hash.get("chat"), plan = hash.get("plan");
      if (!kind && !token && !chat && !plan) return false;
      history.replaceState(null, "", location.pathname + location.search);
      if (kind) set({ link: { kind, secret: hash.get(kind)! }, screen: "signin" });
      if (token) { tab.set("syspilot.proof", token); set({ proof: token }); }
      if (chat || plan) target = { chat: chat || undefined, plan: plan || undefined };
      return true;
    },

    /* Decide where a visitor starts: the introduction, the sign-in page, setup, or the app. A session is continued
       through its cookie, or with the engine token this tab was signed in with. */
    boot: async () => {
      local.set("syspilot.token", "");          // earlier versions kept the token here
      get().followHash();
      set({ proof: tab.get("syspilot.proof") });
      auth.operator = get().operator;
      auth.onRenewed = ({ user }) => get().setUser(user);
      auth.onUnauthorized = () => {
        release();
        tab.set("syspilot.engine", "");
        clearTimeout(pollTimer);
        if (get().signedIn) get().toast("Your session has ended. Sign in again");
        set({ signedIn: false, user: null, permissions: [], platformAdmin: false, screen: "signin" });
      };
      if (get().link) return;
      const engineToken = tab.get("syspilot.engine");
      try {
        if (engineToken) auth.token = engineToken;
        else if (!await renew()) return set({ screen: local.get("syspilot.intro") || get().proof ? "signin" : "welcome" });
        await get().arrive();
        get().enter();
      } catch (err) {
        if ((err as ApiError).status !== 401) get().toast((err as Error).message, true);
        set({ screen: "signin" });
      }
    },

    /* Signed in: load what the app shows first. */
    arrive: async () => {
      const [status] = await Promise.all([api<Status>("/api/status"), get().loadUser()]);
      set({ status, signedIn: true });
      void get().loadSessions().catch(() => {});
      void get().pollApprovals();
    },

    /* After signing in: the guided setup while nothing is connected and this person may connect it, the app otherwise. */
    enter: () => {
      const { status, permissions } = get();
      const ready = (status?.llm && status.hosts > 0) || local.get("syspilot.setup") || !permissions.includes("connections");
      local.set("syspilot.intro", "1");
      set({ screen: ready ? "app" : "setup" });
      const to = target;
      target = null;
      if (to?.chat) { set({ screen: "app" }); void get().openSession(to.chat).catch(() => get().toast("That chat no longer exists, or it is not shared with you", true)); }
      if (to?.plan) { set({ screen: "app" }); void get().pollApprovals().then(() => get().focusApproval(to.plan!)); }
    },

    dropProof: () => {
      tab.set("syspilot.proof", "");
      set({ proof: "" });
    },

    /* An account signed in: its session takes the place of the engine token in this browser. */
    signIn: async (session) => {
      tab.set("syspilot.engine", "");
      hold(session);
      get().setUser(session.user);
      get().dropProof();
      await get().arrive();
    },

    /* The theme goes with the account, so it is the same in every browser of this person. */
    setUser: (user) => {
      const changed = user.preferences.theme !== get().user?.preferences.theme || user.preferences.mode !== get().user?.preferences.mode;
      set({ user, permissions: user.permissions, platformAdmin: user.platform_admin });
      if (changed && (user.preferences.theme || user.preferences.mode)) setTheme(themeOf(user.preferences));
    },

    loadUser: async () => {
      const me = await api<Me>("/api/auth/me");
      if (me.user) get().setUser(me.user);
      else set({ user: null, permissions: me.permissions ?? [], platformAdmin: !!me.platform_admin });
      set({ organisation: me.organisation ?? "" });
    },

    connect: async (token, operator) => {
      release();
      auth.token = token.trim();
      auth.operator = operator.trim();
      const signedIn = get().signedIn;
      try {
        set({ signedIn: false });            // a token that is refused is a wrong entry, not a session that ended
        await get().arrive();
      } catch (err) {
        set({ signedIn });
        throw err;
      }
      tab.set("syspilot.engine", auth.token);
      local.set("syspilot.operator", auth.operator);
      get().dropProof();
      set({ operator: auth.operator });
    },

    forget: () => {
      if (auth.account) void endSession();
      release();
      tab.set("syspilot.engine", "");
      clearTimeout(pollTimer);
      syncTimers.forEach(clearTimeout);
      abort?.abort();
      set({ signedIn: false, user: null, permissions: [], platformAdmin: false, organisation: "", screen: "signin", page: { name: "chat" }, status: null,
        sessions: [], approvals: [], items: [], suggestions: [], current: null, title: "New chat", rendered: 0, panelOpen: false, navOpen: false });
    },

    setOperator: (name) => {
      auth.operator = name.trim();
      local.set("syspilot.operator", auth.operator);
      set({ operator: auth.operator });
    },

    go: (screen) => {
      if (screen === "app") local.set("syspilot.setup", "1");
      set({ screen });
    },

    finishIntro: () => {
      local.set("syspilot.intro", "1");
      if (get().signedIn) get().enter();
      else set({ screen: "signin" });
    },

    open: (page) => set({ page, navOpen: false }),

    loadStatus: async () => {
      const status = await api<Status>("/api/status");
      set({ status });
      return status;
    },

    loadSessions: async () => {
      const sessions = await api<Session[]>("/api/sessions");
      const current = sessions.find((s) => s.id === get().current);
      set({ sessions, ...(current ? { title: current.title } : {}) });
    },

    openSession: async (id) => {
      if (get().streaming) return;
      const data = await api<SessionDetail>(`/api/sessions/${id}`);
      syncTimers.forEach(clearTimeout);
      set({ current: id, title: data.title, items: itemsFrom(data.messages), rendered: data.messages.length,
        suggestions: data.suggestions || [], page: { name: "chat" }, navOpen: false });
      if (!get().sessions.some((s) => s.id === id)) void get().loadSessions().catch(() => {});     // a scheduled run made it
      if (data.busy) watch();      // a turn is running elsewhere (another tab, the CLI): pick up what it writes
    },

    newChat: () => {
      if (get().streaming) return;
      syncTimers.forEach(clearTimeout);
      set({ current: null, title: "New chat", items: [], rendered: 0, suggestions: [], page: { name: "chat" }, navOpen: false });
    },

    deleteSession: async (id) => {
      await api(`/api/sessions/${id}`, { method: "DELETE" });
      if (get().current === id) get().newChat();
      await get().loadSessions();
    },

    renameSession: async (id, title) => {
      const saved = await api<Session>(`/api/sessions/${id}`, { method: "PATCH", body: { title } });
      set((s) => ({ sessions: s.sessions.map((chat) => (chat.id === id ? { ...chat, title: saved.title } : chat)),
        ...(s.current === id ? { title: saved.title } : {}) }));
    },

    /* Send a message. With `replaceFrom` (the id of an earlier message of the operator) the chat is cut back to
       that message first, here and in the engine: an edited message, or the same one sent again for a new answer. */
    send: async (text, replaceFrom) => {
      if (get().streaming) return;
      let id = get().current;
      try {
        if (!id) {
          id = (await api<Session>("/api/sessions", { method: "POST" })).id;
          set({ current: id, items: [], rendered: 0 });
        }
      } catch (err) {
        return get().toast((err as Error).message, true);
      }
      turns++;
      syncTimers.forEach(clearTimeout);
      const before = get().items, mine = `live${++live}`;
      const cut = replaceFrom == null ? -1 : before.findIndex((item) => item.kind === "user" && item.mid === replaceFrom);
      set({ items: [...(cut >= 0 ? before.slice(0, cut) : before), { key: mine, kind: "user", text, fresh: true }],
        streaming: true, working: "Thinking", suggestions: [] });
      abort = new AbortController();
      let answered = false, started = false;
      try {
        await streamChat(id, text, abort.signal, (event) => {
          if (event.type === "start") {
            started = true;
            return set((s) => ({ items: s.items.map((item) => (item.key === mine && item.kind === "user" ? { ...item, mid: event.message_id } : item)) }));
          }
          if (event.type === "done") answered = true;
          onEvent(event);
        }, replaceFrom);
      } catch (err) {
        settle();          // what was written so far stays, above the note about why it ended
        const stopped = (err as Error).name === "AbortError";
        const note: Item = stopped
          ? { key: `live${++live}`, kind: "event", tone: "engine", text: "Stopped. Calls that had not finished were cancelled.", fresh: true }
          : { key: `live${++live}`, kind: "error", text: (err as Error).message, fresh: true };
        // Refused before the engine touched the chat: what was cut here is still there, so show it again.
        set((s) => ({ items: [...(!started && !stopped && cut >= 0 ? before : s.items), note] }));
      } finally {
        abort = null;
        settle();          // a turn that was stopped or failed keeps what was written so far
        // Running rows that never got a result (the turn was stopped) must not keep spinning.
        set((s) => ({ streaming: false, working: "", items: s.items.map((item) =>
          item.kind === "tool" && item.state === "running" ? { ...item, state: "failed", label: "stopped" } : item) }));
        try {
          const data = await api<SessionDetail>(`/api/sessions/${id}`);
          if (get().current === id) set({ rendered: data.messages.length, title: data.title });
        } catch { /* the next sync catches up */ }
        if (answered) void get().loadSuggestions(id);
        void get().loadSessions();
        void get().pollApprovals();
        void get().loadStatus().catch(() => {});
        watch();
      }
    },

    stop: () => abort?.abort(),

    /* After a failed turn: send the last message again, in place of the attempt that failed. */
    retryLast: async () => {
      const { items, streaming } = get();
      if (streaming) return;
      let at = -1;
      for (let i = items.length - 1; i >= 0 && at < 0; i--) if (items[i].kind === "user") at = i;
      const last = items[at];
      if (!last || last.kind !== "user") return;
      if (last.mid == null) set({ items: items.slice(0, at) });     // it never reached the engine: nothing to replace there
      await get().send(last.text, last.mid);
    },

    /* Append what the engine wrote into the open chat since we last looked (plan outcomes, "learned" notes). */
    syncSession: async () => {
      const { current, streaming, rendered } = get();
      if (!current || streaming) return;
      try {
        const data = await api<SessionDetail>(`/api/sessions/${current}`);
        if (get().current !== current || get().streaming || data.messages.length <= rendered) return;
        set((s) => ({ items: itemsFrom(data.messages.slice(rendered), rendered, s.items, true), rendered: data.messages.length }));
        void get().loadStatus().catch(() => {});
      } catch { /* try again on the next tick */ }
    },

    /* Ask the engine what the operator might want next. It is a convenience: any failure means none are shown,
       and an answer that arrives after the chat moved on is dropped. */
    loadSuggestions: async (id) => {
      const turn = turns;
      try {
        const { suggestions } = await api<{ suggestions: string[] }>(`/api/sessions/${id}/suggestions`, { method: "POST" });
        if (get().current === id && !get().streaming && turns === turn) set({ suggestions });
      } catch { /* none */ }
    },

    pollApprovals: async () => {
      clearTimeout(pollTimer);
      if (!auth.token) return;
      let delay = 4000;
      try {
        const before = new Map(get().approvals.map((a) => [a.id, a.status]));
        const approvals = await api<Approval[]>("/api/approvals");
        set({ approvals });
        if (approvals.some(isActive)) delay = 1200;
        const finished = approvals.some((a) => a.session_id === get().current && before.has(a.id)
          && before.get(a.id) !== a.status && !isActive(a) && a.status !== "pending");
        if (finished) {
          await get().syncSession();
          watch();
        }
      } catch {
        delay = 8000;
      }
      if (auth.token) pollTimer = setTimeout(() => void get().pollApprovals(), delay);
    },

    decide: async (approval, action, body = {}) => {
      try {
        await api(`/api/approvals/${approval.id}/${action}`, { method: "POST", body });
        await get().pollApprovals();
      } catch (err) {
        get().toast((err as Error).message, true);
      }
    },

    focusApproval: (id) => {
      const approval = get().approvals.find((a) => a.id === id);
      const waiting = approval && (approval.status === "pending" || isActive(approval));
      set({ focus: id, approvalTab: waiting ? "pending" : "all", panelOpen: true });
    },

    toast: (text, bad) => {
      const id = ++toastId;
      set((s) => ({ toasts: [...s.toasts, { id, text, bad }] }));
      setTimeout(() => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })), 6000);
    },

    confirm: (ask) => new Promise((resolve) => set({
      ask: { ...ask, resolve: (value) => { set({ ask: null }); resolve(value); } },
    })),
  };
});

/* Whether to offer something that needs this permission. Hiding it is a courtesy: the engine refuses it anyway. */
export const useCan = (permission: string) => useStore((s) => s.permissions.includes(permission));
