// The versions commands over both transports: Tauri `invoke` in the window, the dev bridge (POST /api/<command>)
// in a browser. Argument names are single words, so they are the same on both sides.
import type {
  AcceptRecord,
  AppEvent,
  Ask,
  EditSession,
  Asked,
  FilesSize,
  HardwareReport,
  Height,
  KeptPresentation,
  KnownSet,
  LastPlace,
  LicencesDue,
  LicenceText,
  MakeOptions,
  ModelView,
  MakeFromFile,
  Making,
  Mark,
  Measured,
  OpenedFiles,
  OpenedSet,
  PendingShow,
  Pin,
  Presentation,
  Said,
  SetInfo,
  SetPiece,
  SetView,
  VersionEntry,
  VersionsApi,
  VersionView,
  Waiting,
} from "./contract";

export type Call = <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;

export const inTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

const tauriCall: Call = async (cmd, args) => {
  const { invoke } = await import("@tauri-apps/api/core");
  return invoke(cmd, args);
};

const bridgeCall =
  (base = "/api"): Call =>
  async <T,>(cmd: string, args: Record<string, unknown> = {}) => {
    const r = await fetch(`${base}/${cmd}`, { method: "POST", body: JSON.stringify(args) });
    const v = await r.json().catch(() => null);
    if (!r.ok) throw new Error(v?.error ?? `${cmd}: ${r.status}`);
    return v as T;
  };

const CHANNELS = ["run-event", "version-event", "show", "present", "presentation-event", "model-event", "line-event", "height-event", "edit-event"] as const;

/** Tauri: one `listen` per event name. */
function tauriListen(cb: (e: AppEvent) => void): () => void {
  let gone = false;
  const stops: (() => void)[] = [];
  void import("@tauri-apps/api/event").then(({ listen }) => {
    for (const c of CHANNELS)
      void listen(c, (e) => cb({ channel: c, event: e.payload } as AppEvent)).then((un) => (gone ? un() : stops.push(un)));
  });
  return () => {
    gone = true;
    for (const s of stops) s();
  };
}

/**
 * The dev bridge: long-poll /api/events with every channel. The first poll only learns where the queue stands, so
 * old events are not replayed; callers read the current state (list_versions, making, pending_show) on mount.
 */
function bridgeListen(base = "/api") {
  return (cb: (e: AppEvent) => void): (() => void) => {
    let gone = false;
    let after = -1;
    const loop = async () => {
      while (!gone) {
        try {
          const first = after < 0;
          const r = await fetch(`${base}/events?after=${Math.max(0, after)}&channels=all${first ? "&wait=0" : ""}`);
          const v = (await r.json()) as { events: { seq: number; channel: AppEvent["channel"]; event: never }[]; next: number };
          if (!first) for (const e of v.events) if (!gone) cb({ channel: e.channel, event: e.event } as AppEvent);
          after = v.next;
        } catch {
          await new Promise((res) => setTimeout(res, 1000));
        }
      }
    };
    void loop();
    return () => {
      gone = true;
    };
  };
}

async function bridgeFile(rel: string, from: { asset?: string | null; presentation?: string } = {}, base = "/api"): Promise<ArrayBuffer> {
  const q = new URLSearchParams({ rel });
  for (const [k, v] of Object.entries(from)) if (v) q.set(k, v);
  const r = await fetch(`${base}/file?${q}`);
  if (!r.ok) throw new Error((await r.json().catch(() => null))?.error ?? `${rel}: ${r.status}`);
  return r.arrayBuffer();
}

export function versionsApi(call: Call = inTauri() ? tauriCall : bridgeCall()): VersionsApi {
  const tauri = inTauri() && call === tauriCall;
  return {
    list_versions: (asset) => call<VersionEntry[]>("list_versions", { asset }),
    read_version: (asset, n) => call<VersionView>("read_version", { asset, n }),
    make_version: (asset, note, pins: Pin[], opts) => {
      const o: MakeOptions = typeof opts === "number" || opts == null ? { from: opts ?? null } : opts;
      const args: Record<string, unknown> = { asset, note, pins, from: o.from ?? null };
      if (o.by) args.by = o.by;
      if (o.changes) args.changes = o.changes;
      if (o.size != null) args.size = o.size;
      if (o.instead) args.instead = true;
      return call<Asked>("make_version", args);
    },
    try_again: (asset, n) => call<Asked>("try_again", { asset, n }),
    waiting_makes: () => call<Waiting[]>("waiting_makes"),
    remove_waiting: (id) => call<void>("remove_waiting", { id }),
    start_waiting: (id) => call<void>("start_waiting", { id: id ?? null }),
    making: () => call<Making | null>("making"),
    stop_make: () => call<void>("stop_make"),
    accept_version: (asset, n) => call<VersionEntry>("accept_version", { asset, n }),
    unaccept_version: (asset, n) => call<VersionEntry>("unaccept_version", { asset, n }),
    go_back_to_version: (asset, n) => call<VersionEntry>("go_back_to_version", { asset, n }),
    set_brief: (set, text) => call<SetInfo>("set_brief", { set, text }),
    read_set: (set) => call<SetView>("read_set", { set }),
    list_set: (set) => call<SetPiece[]>("list_set", { set }),
    read_height: (asset) => call<Height>("read_height", { asset }),
    set_height: (asset, metres) => call<Height>("set_height", { asset, metres }),
    write_files: (asset, n) => call<FilesSize>("write_files", { asset, n }),
    create_set: (name) => call<SetView>("create_set", { name: name ?? null }),
    list_sets: () => call<KnownSet[]>("list_sets"),
    open_set: (path) => call<OpenedSet>("open_set", { path }),
    last_place: () => call<LastPlace>("last_place"),
    pending_show: () => call<PendingShow[]>("pending_show"),
    dismiss_show: (id) => call<void>("dismiss_show", { id }),
    pending_presentations: () => call<Presentation[]>("pending_presentations"),
    read_presentation: (id) => call<Presentation>("read_presentation", { id }),
    dismiss_presentation: (id) => call<void>("dismiss_presentation", { id }),
    list_presentations: () => call<KeptPresentation[]>("list_presentations"),
    read_measured: (id) => call<Measured[]>("read_measured", { id }),
    person_mark: (id, mark) => call<Mark>("person_mark", { id, ...mark }),
    person_say: (id, text, mark) => call<Said>("person_say", { id, text, mark: mark ?? null }),
    person_change: (id, mark, change) => call<Mark | null>("person_change", { id, mark, ...change }),
    person_answer: (id, item, answer) => call<Ask>("person_answer", { id, item, ...answer }),
    read_presented: (id, file) => (tauri ? call<ArrayBuffer>("read_file", { rel: file, presentation: id }) : bridgeFile(file, { presentation: id })),
    // an older core answers without `needs`
    start_make_from_file: (path, set, size, pick) => call<MakeFromFile>("start_make_from_file", { path, set: set ?? null, size: size ?? null, ...(pick && { pick }) }).then((r) => ({ ...r, needs: r.needs ?? [] })),
    pick_drawing: (asset, n, k) => call<Asked>("pick_drawing", { asset, n, k }),
    draw_more: (asset, n) => call<Asked>("draw_more", { asset, n }),
    stop_picking: (asset, n) => call<void>("stop_picking", { asset, n }),
    set_typing: (typing) => call<void>("set_typing", { typing }),
    read_file: (rel, asset) => (tauri ? call<ArrayBuffer>("read_file", { rel, asset: asset ?? null }) : bridgeFile(rel, { asset })),
    get_settings: () => call<{ last_asset?: string | null }>("get_settings"),
    list_models: () => call<ModelView[]>("list_models"),
    read_licence: (id) => call<LicenceText>("read_licence", { id }),
    licences_due: () => call<LicencesDue>("licences_due"),
    read_hardware: () => call<HardwareReport>("read_hardware"),
    dismiss_hardware: (key) => call<HardwareReport>("dismiss_hardware", { key }),
    accept_licences: (licences) => call<AcceptRecord[]>("accept_licences", { licences }),
    open_licence_page: tauri ? (id) => call<void>("open_licence_page", { id }) : null,
    open_claude_page: tauri ? () => call<void>("open_claude_page") : null,
    install_models: (ids) => call<void>("install_models", { ids }),
    cancel_install: (id) => call<void>("cancel_install", { id }),
    open_files: (asset, n, engine) => call<OpenedFiles>("open_files", { asset, n, engine: engine ?? null }),
    edit_list: () => call<EditSession[]>("edit_list"),
    edit_close: (session) => call<void>("edit_close", { session }),
    listen: tauri ? tauriListen : bridgeListen(),
  };
}

let shared: VersionsApi | null = null;
/** The one client the app screens share. */
export function api(): VersionsApi {
  shared ??= versionsApi();
  return shared;
}
