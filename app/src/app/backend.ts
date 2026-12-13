// One way for the front end to reach the app's commands, two transports:
// - in the Tauri window: `invoke` and the `run-event` event (app/src-tauri/src/lib.rs);
// - in a browser during development: the dev bridge over HTTP (app/core/src/bin/bridge.rs), reached through the
//   Vite proxy at /api.
// Both serve the same Rust code (app/core/src/service.rs), so a browser shot shows what the window would.
import type { AssetState, Entry, RunEvent, RunRequest, RunStarted, Settings } from "./types";

export interface Backend {
  readonly kind: "tauri" | "bridge";
  getSettings(): Promise<Settings>;
  saveSettings(s: Settings): Promise<Settings>;
  openAsset(path: string): Promise<AssetState>;
  assetState(): Promise<AssetState>;
  listFiles(sub?: string): Promise<Entry[]>;
  readFile(rel: string): Promise<ArrayBuffer>;
  planRun(request: RunRequest): Promise<string[]>;
  run(request: RunRequest): Promise<RunStarted>;
  cancelRun(run: number): Promise<void>;
  running(): Promise<number | null>;
  /** Run events as they happen. Returns a function that stops listening. */
  onRunEvent(cb: (e: RunEvent) => void): () => void;
  /** Ask for an asset folder. The bridge has no picker: null. */
  pickFolder(): Promise<string | null>;
}

const inTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

class TauriBackend implements Backend {
  readonly kind = "tauri" as const;
  private async call<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
    const { invoke } = await import("@tauri-apps/api/core");
    return invoke<T>(cmd, args);
  }
  getSettings = () => this.call<Settings>("get_settings");
  saveSettings = (settings: Settings) => this.call<Settings>("save_settings", { settings });
  openAsset = (path: string) => this.call<AssetState>("open_asset", { path });
  assetState = () => this.call<AssetState>("asset_state");
  listFiles = (sub?: string) => this.call<Entry[]>("list_files", { sub: sub ?? null });
  readFile = (rel: string) => this.call<ArrayBuffer>("read_file", { rel });
  planRun = (request: RunRequest) => this.call<string[]>("plan_run", { request });
  // a run waits for the event listener, so none of its events go out before anyone hears them
  private listening: Promise<unknown> = Promise.resolve();
  run = async (request: RunRequest) => {
    await this.listening.catch(() => undefined);
    return this.call<RunStarted>("run", { request });
  };
  cancelRun = (run: number) => this.call<void>("cancel_run", { run });
  running = () => this.call<number | null>("running");
  onRunEvent(cb: (e: RunEvent) => void) {
    let stop: (() => void) | null = null;
    let gone = false;
    this.listening = import("@tauri-apps/api/event").then(({ listen }) =>
      listen<RunEvent>("run-event", (e) => cb(e.payload)).then((un) => {
        if (gone) un();
        else stop = un;
      }),
    );
    return () => {
      gone = true;
      stop?.();
    };
  }
  async pickFolder() {
    const { open } = await import("@tauri-apps/plugin-dialog");
    const p = await open({ directory: true, multiple: false, title: "Open an asset folder" });
    return typeof p === "string" ? p : null;
  }
}

export class BridgeBackend implements Backend {
  readonly kind = "bridge" as const;
  constructor(private base = "/api") {}
  private async call<T>(cmd: string, args: Record<string, unknown> = {}): Promise<T> {
    const r = await fetch(`${this.base}/${cmd}`, { method: "POST", body: JSON.stringify(args) });
    const v = await r.json();
    if (!r.ok) throw new Error(v?.error ?? `${cmd}: ${r.status}`);
    return v as T;
  }
  getSettings = () => this.call<Settings>("get_settings");
  saveSettings = (settings: Settings) => this.call<Settings>("save_settings", { settings });
  openAsset = (path: string) => this.call<AssetState>("open_asset", { path });
  assetState = () => this.call<AssetState>("asset_state");
  listFiles = (sub?: string) => this.call<Entry[]>("list_files", { sub: sub ?? "" });
  async readFile(rel: string) {
    const r = await fetch(`${this.base}/file?rel=${encodeURIComponent(rel)}`);
    if (!r.ok) throw new Error((await r.json().catch(() => null))?.error ?? `${rel}: ${r.status}`);
    return r.arrayBuffer();
  }
  planRun = (request: RunRequest) => this.call<string[]>("plan_run", { request });
  // A run waits until the event listener knows where the queue stands, so the run's first events are never
  // taken for old ones and dropped.
  private listening: Promise<void> = Promise.resolve();
  run = async (request: RunRequest) => {
    await this.listening;
    return this.call<RunStarted>("run", { request });
  };
  cancelRun = (run: number) => this.call<void>("cancel_run", { run });
  running = () => this.call<number | null>("running");
  onRunEvent(cb: (e: RunEvent) => void) {
    let gone = false;
    let after = -1;
    let ready!: () => void;
    this.listening = new Promise((res) => (ready = res));
    const loop = async () => {
      while (!gone) {
        try {
          // the first poll answers at once and only learns where the queue is, so old runs are not replayed
          const first = after < 0;
          const r = await fetch(`${this.base}/events?after=${Math.max(0, after)}${first ? "&wait=0" : ""}`);
          const v = (await r.json()) as { events: { seq: number; event: RunEvent }[]; next: number };
          if (!first) for (const e of v.events) if (!gone) cb(e.event);
          after = v.next;
          if (first) ready();
        } catch {
          await new Promise((res) => setTimeout(res, 1000));
        }
      }
    };
    void loop();
    return () => {
      gone = true;
    };
  }
  pickFolder = async () => null;
}

let chosen: Backend | null = null;
export function backend(): Backend {
  chosen ??= inTauri() ? new TauriBackend() : new BridgeBackend();
  return chosen;
}
