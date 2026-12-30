// The app screens' rules (docs/design-ui.md, "Screens"), kept free of React so bun tests cover them: the routes, the
// step line's words, which two versions are shown, the "Needs you" menu and the check lines of a run log.
import type { Making, PendingShow, Presentation, RunDetail, SetPiece, Version, VersionEntry, Waiting } from "../api/contract";
import type { CheckItem } from "../kit/checks/Checks";
import { assetWords, READING, stepWord } from "../kit/words";

// ---- routes: #/asset?asset=<folder>&before=N&now=M and #/set?set=<folder> ----

export type Route =
  | { kind: "asset"; asset: string; before: number | null; now: number | null }
  | { kind: "set"; set: string }
  | { kind: "settings"; need: string[]; model: string | null }
  | { kind: "present"; id: string }
  | { kind: "presentations" }
  | { kind: "home" };

const num = (v: string | null) => (v != null && /^\d+$/.test(v) ? Number(v) : null);

/** The app's own routes; anything else (`#/twin-view`, ...) is the kit lab. */
export function parseRoute(hash: string): Route | null {
  const h = hash.replace(/^#\/?/, "");
  if (h === "") return { kind: "home" };
  const [path, query = ""] = h.split("?", 2) as [string, string?];
  const q = new URLSearchParams(query);
  if (path === "asset" && q.get("asset")) return { kind: "asset", asset: q.get("asset")!, before: num(q.get("before")), now: num(q.get("now")) };
  if (path === "set" && q.get("set")) return { kind: "set", set: q.get("set")! };
  if (path === "present" && q.get("id")) return { kind: "present", id: q.get("id")! };
  if (path === "presentations") return { kind: "presentations" };
  if (path === "settings") return { kind: "settings", need: (q.get("need") ?? "").split(",").filter(Boolean), model: q.get("model") || null };
  if (path === "asset" || path === "set" || path === "present") return { kind: "home" };
  return null;
}

export function assetHash(asset: string, before?: number | null, now?: number | null): string {
  const q = new URLSearchParams({ asset });
  if (before != null) q.set("before", String(before));
  if (now != null) q.set("now", String(now));
  return `#/asset?${q}`;
}

/** The Settings screen, Models section: `need` lists what a refused make waits on; `model` the one shown. */
export function settingsHash(need: string[] = [], model: string | null = null): string {
  const q = new URLSearchParams();
  if (need.length) q.set("need", need.join(","));
  if (model) q.set("model", model);
  const t = q.toString().replace(/%2C/g, ",");
  return t ? `#/settings?${t}` : "#/settings";
}

export function setHash(set: string): string {
  return `#/set?${new URLSearchParams({ set })}`;
}

/** What an agent presents (D58). */
export const presentHash = (id: string): string => `#/present?${new URLSearchParams({ id })}`;
/** Those still kept (D79). */
export const PRESENTATIONS = "#/presentations";

/**
 * Where the person was before Settings, a presentation or their list, nearest last. Settings is one step, however often it is opened, and so is the list;
 * each presentation is its own, so one that comes forward over another leaves the first a step back.
 */
export type Trail = { kind: Route["kind"]; hash: string }[];

/** The trail once `kind` is open at `hash`: a place starts it again, Settings and a presentation go on it. */
export function onTrail(trail: Trail, kind: Route["kind"], hash: string): Trail {
  const at = { kind, hash: hash || "#/" };
  if (kind !== "settings" && kind !== "present" && kind !== "presentations") return [at];
  const i = trail.findIndex((t) => t.kind === kind && (kind !== "present" || t.hash === at.hash));
  return [...(i < 0 ? trail : trail.slice(0, i)), at];
}

/** The trail without a presentation that another took the place of: nothing leads to it now. */
export const offTrail = (trail: Trail, replaced: string | null): Trail => (replaced ? trail.filter((t) => t.hash !== presentHash(replaced)) : trail);

/** The presentation to open at once: the newest that is not held (D58). Those before it wait in Needs you. */
export const toOpen = (l: Presentation[]): Presentation | undefined => l.filter((p) => !p.held).at(-1);

/** Where Back leads from the place at the trail's end. */
export const backHash = (trail: Trail): string => trail[trail.length - 2]?.hash ?? "#/";

/** "Back to Hen": the words on that way back. */
export function backWords(trail: Trail): string {
  const r = parseRoute(backHash(trail));
  if (r?.kind === "asset") return `Back to ${assetWords(baseName(r.asset))}`;
  if (r?.kind === "set") return `Back to ${baseName(r.set)}`;
  if (r?.kind === "present") return "Back to the last presentation";
  if (r?.kind === "presentations") return "Back to Presentations";
  return r?.kind === "settings" ? "Back to Settings" : "Back";
}

/** The folder a path sits in (an asset's set). */
export function parentDir(p: string): string {
  const t = p.replace(/\/+$/, "");
  const i = t.lastIndexOf("/");
  return i > 0 ? t.slice(0, i) : "/";
}

export function baseName(p: string): string {
  const t = p.replace(/\/+$/, "");
  return t.slice(t.lastIndexOf("/") + 1);
}

/** Two spellings of one folder (a trailing slash) are the same asset. */
export function samePath(a: string | null | undefined, b: string | null | undefined): boolean {
  return !!a && !!b && a.replace(/\/+$/, "") === b.replace(/\/+$/, "");
}

// ---- which two versions are shown ----

/** The now is the newest unless the route picks one; the before is the route's, else the one before the now. */
export function pickPair(vs: { n: number }[], before: number | null, now: number | null): { before: number | null; now: number | null } {
  const ns = vs.map((v) => v.n).sort((a, b) => a - b);
  if (!ns.length) return { before: null, now: null };
  const n = now != null && ns.includes(now) ? now : ns[ns.length - 1]!;
  const b = before != null && ns.includes(before) && before !== n ? before : ([...ns].reverse().find((x) => x < n) ?? null);
  return { before: b, now: n };
}

/**
 * The pair after version `n` is put on one side (the Before / Now switch, D30): any version can go on either side. The
 * version already on the other side changes places with it.
 */
export function putOn(side: "before" | "now", n: number, pair: { before: number | null; now: number | null }): { before: number | null; now: number | null } {
  if (side === "before") return { before: n, now: n === pair.now ? pair.before : pair.now };
  return { before: n === pair.before ? pair.now : pair.before, now: n };
}

/** What stands on the left once version `n` is tried again: a finished one to judge the new one by, not the error text. */
export function besideRetry(vs: Pick<Version, "n" | "state">[], before: number | null, n: number): number {
  const done = vs.filter((v) => v.state === "done" && v.n !== n).map((v) => v.n);
  if (before != null && done.includes(before)) return before;
  return done.length ? Math.max(...done) : n;
}

/** "Go back to Version N" on the left tile: for a finished version that is not the one on the right. */
export function goBackTo(before: Pick<Version, "n" | "state"> | undefined, now: Pick<Version, "n"> | undefined): number | null {
  return before && now && before.state === "done" && before.n !== now.n ? before.n : null;
}

// ---- the step line ----

/** The step line for a make: only the steps that really run, in words, neighbours with the same words merged. */
export function stepLine(steps: string[], withAgent: boolean): { labels: string[]; groupOf: Map<string, number> } {
  const labels: string[] = withAgent ? [READING] : [];
  const groupOf = new Map<string, number>();
  for (const s of steps) {
    const w = stepWord(s);
    if (labels[labels.length - 1] !== w) labels.push(w);
    groupOf.set(s, labels.length - 1);
  }
  return { labels, groupOf };
}

/** How many of the step line's labels are finished while `making` runs `step`. */
export function stepsDone(groupOf: Map<string, number>, making: Pick<Making, "phase" | "step"> | null): number {
  if (!making || making.phase === "agent") return 0;
  if (!making.step) return groupOf.size ? Math.min(...groupOf.values()) : 0;
  return groupOf.get(making.step) ?? 0;
}

/** The top bar's status line: "hen · Version 2 · painting · 2:14". */
export function makingStep(m: Pick<Making, "phase" | "step">): string | null {
  if (m.phase === "agent") return READING;
  return m.step ? stepWord(m.step) : null;
}

/** What the tile of a version with no model yet says is happening. */
const DOING: Record<string, string> = {
  Drawing: "Drawing four views",
  "Building in 3D": "Building it in 3D",
  Tidying: "Tidying the 3D shape",
  Simplifying: "Simplifying it to few triangles",
};

export function doingWords(m: Pick<Making, "phase" | "step">): string {
  if (m.phase === "agent") return READING;
  return m.step ? (DOING[stepWord(m.step)] ?? stepWord(m.step)) : "Starting";
}

/** What a step said last, with a new word from it. A line that only moves the bar leaves the words as they are. */
export function heard(was: RunDetail | null, ev: RunDetail): RunDetail {
  return ev.what == null && was?.what != null && was.n === ev.n && was.step === ev.step ? { ...was, done: ev.done, overall: ev.overall } : ev;
}

/** What the making tile says: the running step's own words when it has said any, else the step's fixed ones. */
export type Saying = { doing: string; started: number | null; usual: [number, number] | null; why: string | null };

export function saying(m: Pick<Making, "phase" | "step" | "n">, d: RunDetail | null): Saying {
  // words of another version, or of the step before, are not true any more
  if (m.phase === "agent" || !d?.what || d.n !== m.n || d.step !== m.step) return { doing: doingWords(m), started: null, usual: null, why: null };
  return { doing: d.what, started: d.started ?? null, usual: d.usual ?? null, why: d.note ?? null };
}

/** While it draws or builds, the drawing is the newest thing: that is when Redraw makes sense. */
export const canRedraw = (step: string | null): boolean => step === "concept" || step === "generate";

/** The shown model is the bare cut, with no paint on it yet. */
export const unpainted = (model: { rel: string } | null | undefined): boolean => !!model && /(^|\/)cut\.glb$/.test(model.rel);

/** After the version's name in its tile's heading. */
export function tileState(v: Pick<VersionEntry, "state" | "model" | "trouble">): { state: string | null; bad: boolean } {
  if (v.state === "failed") return { state: "failed", bad: true };
  if (v.state === "stopped") return { state: "stopped", bad: false };
  if (v.state === "waiting_for_agent" && v.trouble) return { state: "not started", bad: false };
  if (v.state === "waiting_for_pick") return { state: "pick a drawing", bad: false };
  return { state: unpainted(v.model) ? "not painted yet" : null, bad: false };
}

export function secondsSince(iso: string, now = Date.now()): number {
  const t = Date.parse(iso);
  return Number.isFinite(t) ? Math.max(0, (now - t) / 1000) : 0;
}

// ---- Needs you ----

export type NeedItem = { id: string; text: string; sub?: string; asset: string; before: number | null; now: number | null };

/**
 * The refusal line of a make that waits on models, kept true as files arrive: the core's words first (they name each
 * model), then how many are left. On the Settings screen it has no "Open Settings": that is where it leads.
 */
export function modelsRefusal(text: string, waiting: number, needed: number): string {
  return waiting >= needed ? text : `${waiting} of ${needed} models still to get ready`;
}

/** The core's refusal of a new version for want of downloads (gate.rs `refusal`): it names the models, Settings gets them. */
export const leadsToSettings = (text: string) => text.startsWith("Download the models in Settings first");

/** The entry that opens the line of waiting makes. */
export const LINE_NEED = "line";

/**
 * What waits on Stephen: makes held in the line; then in the open set agents' shows, finished versions to judge, notes
 * nobody could read, drawings to pick from, and the newest version of an asset when it failed.
 */
export function needsList(pieces: SetPiece[], shows: PendingShow[], line: Waiting[] = [], presents: Presentation[] = []): NeedItem[] {
  const out: NeedItem[] = [];
  const held = line.filter((w) => w.held).length;
  if (held) out.push({ id: LINE_NEED, text: held === 1 ? "A make waits for you to start it" : `${held} makes wait for you to start them`, sub: "in line", asset: "", before: null, now: null });
  for (const s of shows)
    out.push({ id: `show:${s.id}`, text: `${s.by} wants to show you ${assetWords(s.name)}`, sub: s.before != null ? `Version ${s.before} against ${s.now}` : `Version ${s.now}`, asset: s.asset, before: s.before, now: s.now });
  for (const p of presents) out.push({ id: `present:${p.id}`, text: `${p.by} wants to show you “${p.title}”`, sub: p.items.length === 1 ? "1 model" : `${p.items.length} models`, asset: "", before: null, now: null });
  // Every version that waits, not only each piece's newest: an older version left waiting for an agent, or a
  // finished Version 3 under a newer failed one, still waits on Stephen. The version being made is not listed.
  for (const p of pieces) {
    const busy = p.making ? p.latest : null;
    if (p.to_judge != null && p.to_judge !== busy)
      out.push({ id: `judge:${p.asset}:${p.to_judge}`, text: `${assetWords(p.name)} Version ${p.to_judge} is finished`, sub: "ready to judge", asset: p.asset, before: p.accepted, now: p.to_judge });
    if (p.to_pick && !p.making && !line.some((w) => samePath(w.asset, p.asset) && w.again === p.to_pick!.n)) {
      const { n, drawings: d } = p.to_pick;
      out.push({ id: `pick:${p.asset}:${n}`, text: `${assetWords(p.name)} has ${d} ${d === 1 ? "drawing" : "drawings"} to pick from`, sub: "one of them gets built", asset: p.asset, before: null, now: n });
    }
    for (const n of p.waiting ?? [])
      if (n !== busy && !line.some((w) => samePath(w.asset, p.asset) && w.again === n))
        out.push({ id: `agent:${p.asset}:${n}`, text: `${assetWords(p.name)} Version ${n} has not started`, sub: "nobody read your note", asset: p.asset, before: null, now: n });
    // a failure counts until something newer is made of it, or waits in line to be
    if (p.failed && !p.making && !line.some((w) => samePath(w.asset, p.asset)))
      out.push({ id: `failed:${p.asset}:${p.failed.n}`, text: `${assetWords(p.name)} Version ${p.failed.n} ${p.failed.closed ? "was cut off" : "failed"}`, sub: p.failed.say, asset: p.asset, before: null, now: p.failed.n });
  }
  return out;
}

// ---- checks ----

/** The warn and FAIL lines of a run log (make-asset's checkers start each check with ok, warn or FAIL). */
export function checkItems(log: string): CheckItem[] {
  const out: CheckItem[] = [];
  for (const raw of log.split("\n")) {
    const line = raw.trim();
    const w = line.split(/\s+/, 1)[0];
    if (w === "warn") out.push({ level: "warn", text: line.slice(4).trim() });
    else if (w === "FAIL") out.push({ level: "fail", text: line.slice(4).trim() });
  }
  return out;
}

// ---- the decision bar ----

/** The number the next make gets, after this asset's makes that wait in line (`waiting`). */
export function nextNumber(vs: Version[], waiting = 0): number {
  return vs.reduce((m, v) => Math.max(m, v.n), 0) + 1 + waiting;
}

/** What is said when the s&box files are opened: a rigged model's were never opened in s&box (D67). */
export function sboxNote(manifest: { tried_in_sbox?: boolean } | null): string | undefined {
  return manifest?.tried_in_sbox === false ? "Its bones and clips have not been tried in s&box yet." : undefined;
}

/**
 * Should the screen ask for a version's game files once? When it has none (an edit saved before they were written by
 * themselves, D52), or has some and lacks those the core's note names (a rigged one from before D67). A failure is said and
 * not tried again by itself.
 */
export function asksForFiles(files: { state: string; note: string | null } | null | undefined, hasSome: boolean): boolean {
  if (files?.note) return files.state !== "failed" && files.state !== "writing";
  return files == null && !hasSome;
}

/** What to do by hand after a Roblox import, from its manifest: the resample mode is not in the files. */
export function robloxNote(manifest: { settings?: { resample_mode?: string } } | null): string | undefined {
  const m = manifest?.settings?.resample_mode;
  return m ? `After import, set ResampleMode to ${m}.` : undefined;
}

/** One press that asks the core for something: the last press's message goes away first, so an old refusal never
 *  stays beside work that went through, and a refusal of this press is said in the top bar. */
export async function attempt(say: (m: { kind: "refused"; text: string } | null) => void, work: () => Promise<void>): Promise<void> {
  say(null);
  try {
    await work();
  } catch (e) {
    say({ kind: "refused", text: String((e as Error)?.message ?? e) });
  }
}

/** Calls to the answer start `read`; calls while it runs start it once more after it. */
export function oneAtATime(read: () => Promise<unknown>): () => void {
  let [busy, again] = [false, false];
  const go = () => {
    if (busy) return void (again = true);
    [busy, again] = [true, false];
    void read()
      .catch(() => undefined)
      .then(() => {
        busy = false;
        if (again) go();
      });
  };
  return go;
}
