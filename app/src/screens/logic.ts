// The app screens' rules (docs/design-ui.md, "Screens"), kept free of React so bun tests cover them: the routes, the
// step line's words, which two versions are shown, the "Needs you" menu and the check lines of a run log.
import type { Making, PendingShow, SetPiece, Version } from "../api/contract";
import type { CheckItem } from "../kit/checks/Checks";
import { assetWords } from "../kit/words";

// ---- routes: #/asset?asset=<folder>&before=N&now=M and #/set?set=<folder> ----

export type Route =
  | { kind: "asset"; asset: string; before: number | null; now: number | null }
  | { kind: "set"; set: string }
  | { kind: "settings"; need: string[]; model: string | null }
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
  if (path === "settings") return { kind: "settings", need: (q.get("need") ?? "").split(",").filter(Boolean), model: q.get("model") || null };
  if (path === "asset" || path === "set") return { kind: "home" };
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

/** "Go back to Version N" on the left tile: for a finished version that is not the one on the right. */
export function goBackTo(before: Pick<Version, "n" | "state"> | undefined, now: Pick<Version, "n"> | undefined): number | null {
  return before && now && before.state === "done" && before.n !== now.n ? before.n : null;
}

// ---- the step line ----

/**
 * The step line groups make-asset's sixteen steps the way design-ui.md writes it ("Draw views · Build source · Check
 * source · Clean source · Cut to budget · Bake maps · Write engine files"); a group shows only if one of its steps
 * runs. Sixteen labels do not fit one line.
 */
const STEP_GROUP: Record<string, string> = {
  concept: "Draw views",
  generate: "Build source",
  source: "Check source",
  unspill: "Clean source",
  delight: "Clean source",
  match: "Clean source",
  parts: "Clean source",
  reduce: "Cut to budget",
  unwrap: "Cut to budget",
  bake: "Bake maps",
  inspect: "Bake maps",
  master: "Write engine files",
  sbox: "Write engine files",
  unreal: "Write engine files",
  roblox: "Write engine files",
  verify: "Write engine files",
};

/** The top bar's status line names the exact step. */
const STEP_DETAIL: Record<string, string> = {
  concept: "Draw four views",
  generate: "Build the source mesh",
  source: "Check the source",
  unspill: "Clean the key colour",
  delight: "Take painted light out",
  match: "Match the drawing's colours",
  parts: "Roughness by part",
  reduce: "Cut to budget",
  unwrap: "Unwrap",
  bake: "Bake maps",
  inspect: "Check the models",
  master: "Write the master",
  sbox: "Write s&box files",
  unreal: "Write Unreal files",
  roblox: "Write Roblox files",
  verify: "Verify",
};

export const AGENT_STEP = "Agent reads the note";

export function stepWord(step: string): string {
  return STEP_GROUP[step] ?? step;
}

/** The step line for a make: only the steps that really run, in words, neighbours with the same words merged. */
export function stepLine(steps: string[], withAgent: boolean): { labels: string[]; groupOf: Map<string, number> } {
  const labels: string[] = withAgent ? [AGENT_STEP] : [];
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

/** The top bar's status line: "hen · Version 2 · bake maps · 2:14". */
export function makingStep(m: Making): string | null {
  if (m.phase === "agent") return AGENT_STEP;
  return m.step ? (STEP_DETAIL[m.step] ?? m.step) : null;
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

/**
 * What waits on Stephen in the open set: agents' shows, finished versions to judge, notes waiting for an agent.
 */
export function needsList(pieces: SetPiece[], shows: PendingShow[]): NeedItem[] {
  const out: NeedItem[] = [];
  for (const s of shows)
    out.push({ id: `show:${s.id}`, text: `${s.by} wants to show you ${assetWords(s.name)}`, sub: s.before != null ? `Version ${s.before} against ${s.now}` : `Version ${s.now}`, asset: s.asset, before: s.before, now: s.now });
  // Every version that waits, not only each piece's newest: an older version left waiting for an agent, or a
  // finished Version 3 under a newer failed one, still waits on Stephen. The version being made is not listed.
  for (const p of pieces) {
    const busy = p.making ? p.latest : null;
    if (p.to_judge != null && p.to_judge !== busy)
      out.push({ id: `judge:${p.asset}:${p.to_judge}`, text: `${assetWords(p.name)} Version ${p.to_judge} is finished`, sub: "judge it", asset: p.asset, before: p.accepted, now: p.to_judge });
    for (const n of p.waiting ?? [])
      if (n !== busy)
        out.push({ id: `agent:${p.asset}:${n}`, text: `${assetWords(p.name)} Version ${n} waits for an agent`, sub: "no agent read the note", asset: p.asset, before: null, now: n });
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

export function nextNumber(vs: Version[]): number {
  return vs.reduce((m, v) => Math.max(m, v.n), 0) + 1;
}

/** Engine notes from the Roblox manifest: its resample mode has to be set by hand after import. */
export function engineNotes(robloxManifest: { settings?: { resample_mode?: string } } | null): string[] {
  const m = robloxManifest?.settings?.resample_mode;
  return m ? [`Roblox: set ResampleMode to ${m} after import`] : [];
}

// ---- the generating state (docs/generator.md 9.3) ----

/** Steps that draw or build the source: the now tile shows the loader. Later steps show the sheet while it exists. */
export function drawingStep(step: string, haveSheet: boolean): boolean {
  if (step === "concept" || step === "generate") return true;
  // after Generate, until the cut exists, the drawn sheet still says what is being made
  return haveSheet && (step === "source" || step === "unspill" || step === "delight" || step === "match" || step === "parts" || step === "reduce");
}

/** The loader's words and percentage: the step's own progress line when it matches, else the step's plain name. */
export function generatingWords(step: string, d: { step: string; done: number | null; what: string | null } | null): { doing: string; value: number | null } {
  const plain: Record<string, string> = { concept: "Drawing four views", generate: "Building the source mesh" };
  const mine = d && d.step === step ? d : null;
  const value = mine?.done != null && Number.isFinite(mine.done) ? Math.max(0, Math.min(100, Math.round(mine.done * 100))) : null;
  return { doing: mine?.what?.trim() || plain[step] || (STEP_DETAIL[step] ?? step), value };
}

/** Poll `making` until no make runs (after Stop), up to `ms`; refuses in words if it is still running. */
export async function waitUntilIdle(making: () => Promise<unknown>, ms = 60_000, every = 400): Promise<void> {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if ((await making().catch(() => null)) == null) return;
    await new Promise((r) => setTimeout(r, every));
  }
  throw new Error("The make is still stopping: press Redraw again in a moment");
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
