// A fake core for the lab's Settings page: list_models, read_licence, accept_licence, install_models and
// cancel_install over SAMPLE data, with a download that ticks on a timer and sends model-event. Nothing here
// reaches the core, writes a file or records an accept anywhere: it lives in the page's memory only.
import type { AcceptRecord, AppEvent, LicenceText, ModelView, VersionsApi } from "../api/contract";
import { SAMPLE_LICENCE_TEXT, SAMPLE_MODELS, SAMPLE_MODELS_DIR, SAMPLE_SHORT_LICENCE_TEXT } from "../api/samples";

const SHA = "0000000000000000000000000000000000000000000000000000000000000000";

export function fakeModelsApi(opts: { tick?: number; fail?: string[] } = {}): { api: VersionsApi; listen: (cb: (e: AppEvent) => void) => () => void } {
  let models: ModelView[] = SAMPLE_MODELS.map((m) => ({ ...m, licence: { ...m.licence, sha256: SHA } }));
  const subs = new Set<(e: AppEvent) => void>();
  const timers = new Map<string, ReturnType<typeof setInterval>>();
  const send = (m: ModelView) => {
    for (const s of subs) s({ channel: "model-event", event: { model: m.id, state: m.state, file: null, done_bytes: m.done_bytes, total_bytes: m.size_bytes, message: m.message } });
  };
  const put = (id: string, f: (m: ModelView) => ModelView) => {
    models = models.map((m) => (m.id === id ? f(m) : m));
    const m = models.find((x) => x.id === id)!;
    send(m);
    return m;
  };
  const run = (id: string) => {
    if (timers.has(id)) return;
    const m0 = models.find((m) => m.id === id)!;
    const checking = !!m0.found_at;
    put(id, (m) => ({ ...m, state: checking ? "checking" : "downloading", done_bytes: m.state === "cancelled" ? m.done_bytes : 0, message: null }));
    const t = setInterval(() => {
      const m = models.find((x) => x.id === id)!;
      const next = Math.min(m.size_bytes, m.done_bytes + m.size_bytes / 12);
      if (next >= m.size_bytes) {
        clearInterval(t);
        timers.delete(id);
        if (opts.fail?.includes(id)) put(id, (x) => ({ ...x, state: "failed", done_bytes: 0, message: `${x.name}: the downloaded file did not match (sha256); try again` }));
        else put(id, (x) => ({ ...x, state: "ready", done_bytes: x.size_bytes, found_at: x.found_at ?? `${SAMPLE_MODELS_DIR}/trellis-gguf` }));
      } else put(id, (x) => ({ ...x, done_bytes: next }));
    }, opts.tick ?? 400);
    timers.set(id, t);
  };
  const no = () => Promise.reject(new Error("not in the lab"));
  const api = {
    list_models: async () => models.map((m) => ({ ...m })),
    read_licence: async (id: string): Promise<LicenceText> => {
      const m = models.find((x) => x.id === id);
      if (!m) throw new Error(`No model ${id}`);
      return { id, name: m.licence.name, url: m.licence.url, text: id === "dinov3" || id === "marigold-iid" ? SAMPLE_LICENCE_TEXT : SAMPLE_SHORT_LICENCE_TEXT, sha256: SHA };
    },
    accept_licence: async (id: string, sha256: string): Promise<AcceptRecord> => {
      if (sha256 !== SHA) throw new Error("That is not the licence text Pipeline has: read it again");
      const rec = { model: id, licence_sha256: sha256, accepted_at: new Date().toISOString() };
      put(id, (m) => ({ ...m, accepted: rec, accept_valid: true }));
      return rec;
    },
    install_models: async (ids: string[]) => {
      for (const id of ids) {
        const m = models.find((x) => x.id === id);
        if (!m?.accept_valid) throw new Error(`Agree to the ${m?.name ?? id} licence first`);
        if (m.state !== "ready") run(id);
      }
    },
    cancel_install: async (id: string) => {
      const t = timers.get(id);
      if (t) clearInterval(t);
      timers.delete(id);
      put(id, (m) => ({ ...m, state: "cancelled" }));
    },
    get_settings: async () => ({ models_dir: SAMPLE_MODELS_DIR }),
    listen: (cb: (e: AppEvent) => void) => {
      subs.add(cb);
      return () => subs.delete(cb);
    },
  } as Partial<VersionsApi>;
  // everything else the screen never calls refuses plainly
  const full = new Proxy(api, { get: (o, k: string) => (k in o ? o[k as keyof VersionsApi] : no) }) as VersionsApi;
  return { api: full, listen: full.listen };
}
