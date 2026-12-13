// The versions commands over both transports: Tauri `invoke` in the window, the dev bridge (POST /api/<command>)
// in a browser. Argument names are single words, so they are the same on both sides.
import type { MakeFromFile, PendingShow, Pin, SetInfo, SetLineup, VersionEntry, VersionsApi, VersionView } from "./contract";

type Call = <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;

const inTauri = () => typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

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

export function versionsApi(call: Call = inTauri() ? tauriCall : bridgeCall()): VersionsApi {
  return {
    list_versions: (asset) => call<VersionEntry[]>("list_versions", { asset }),
    read_version: (asset, n) => call<VersionView>("read_version", { asset, n }),
    make_version: (asset, note, pins: Pin[], from) => call<number>("make_version", { asset, note, pins, from: from ?? null }),
    making: () => call<unknown | null>("making"),
    stop_make: () => call<void>("stop_make"),
    accept_version: (asset, n) => call<void>("accept_version", { asset, n }),
    set_brief: (set, text) => call<SetInfo>("set_brief", { set, text }),
    list_set: (set) => call<SetLineup>("list_set", { set }),
    pending_show: () => call<PendingShow[]>("pending_show"),
    dismiss_show: (id) => call<void>("dismiss_show", { id }),
    start_make_from_file: (path, set) => call<MakeFromFile>("start_make_from_file", { path, set: set ?? null }),
    set_typing: (typing) => call<void>("set_typing", { typing }),
  };
}
