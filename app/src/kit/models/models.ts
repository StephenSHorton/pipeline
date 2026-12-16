// The words of the agreements screen (docs/decisions.md D29) and of Settings, Models (docs/generator.md 9.2): each
// model's state in mono, the one action of the panel, sizes, and which models a refused make still waits on. Plain functions so bun tests cover them.
import type { DueLicence, LicencesDue, ModelView } from "../../api/contract";

/**
 * Sizes in decimal units, the way Finder counts them: 606,773,440 bytes is "607 MB", 2,586,488,480 is "2.6 GB".
 * (docs/generator.md writes "579 MB" for DINOv3, a binary MiB count; Finder would say 607 MB.)
 */
export function bytes(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return "0 MB";
  if (n < 1e6) return `${Math.max(1, Math.round(n / 1e3))} KB`;
  if (n < 1e9) return `${Math.round(n / 1e6)} MB`;
  return `${(n / 1e9).toFixed(1)} GB`;
}

/** "1.2 GB of 2.6 GB". */
export function progressBytes(done: number, total: number): string {
  return `${bytes(done)} of ${bytes(total)}`;
}

/** 0..100, or null when there is nothing to count against. */
export function percent(done: number, total: number): number | null {
  if (!total || total <= 0) return null;
  return Math.max(0, Math.min(100, Math.floor((done / total) * 100)));
}

/** Accepted (for the current text) and its files are ready: a make may use it. */
export const isReady = (m: ModelView) => m.accept_valid && m.state === "ready";

/**
 * Files were found on this Mac rather than downloaded: `found_at` lies outside the models folder. With the setting
 * empty the core downloads to `<settings folder>/models/<folder>`, which the UI cannot see, so a root shaped
 * `.../models/<folder>` counts as downloaded. (ModelView has no "adopted" flag; this is the UI's best reading.)
 */
export function foundOnMac(m: ModelView, modelsDir?: string | null): boolean {
  if (!m.found_at) return false;
  if (!modelsDir) return !/\/models\/[^/]+\/?$/.test(m.found_at);
  const dir = modelsDir.replace(/\/+$/, "");
  return !(m.found_at === dir || m.found_at.startsWith(`${dir}/`));
}

/** The core starts a failure with the model's name ("BiRefNet: the downloaded file ..."); under that name it is said once. */
function withoutName(m: ModelView, text: string): string {
  const at = text.indexOf(": ");
  const name = text.slice(0, at);
  return at > 0 && (name === modelName(m) || m.name.startsWith(name)) ? text.slice(at + 2) : text;
}

/** A model's state in the list, in mono: "Not downloaded", "Downloading 1.2 GB of 2.6 GB", "Ready". */
export function stateText(m: ModelView, modelsDir?: string | null): string {
  if (m.state === "checking") return `Checking ${percent(m.done_bytes, m.size_bytes) ?? 0}%`;
  if (m.state === "downloading") return `Downloading ${progressBytes(m.done_bytes, m.size_bytes)}`;
  if (!m.accept_valid) return "Licence not accepted";
  if (m.state === "failed") return `Failed: ${withoutName(m, m.message ?? "the install stopped")}`;
  if (m.state === "cancelled") return m.done_bytes > 0 ? `Stopped at ${progressBytes(m.done_bytes, m.size_bytes)}` : "Stopped before it started";
  if (m.state === "missing") return m.found_at ? "Not checked yet" : "Not downloaded";
  return foundOnMac(m, modelsDir) ? "Ready · found on this Mac" : "Ready";
}

/** How the row's state reads: waiting on the user, working, done, or failed (for colour only; the words carry it). */
export function stateTone(m: ModelView): "wait" | "busy" | "ready" | "bad" {
  if (m.state === "checking" || m.state === "downloading") return "busy";
  if (!m.accept_valid) return "wait";
  if (m.state === "failed") return "bad";
  if (m.state === "ready") return "ready";
  return "wait";
}

/**
 * Each registry model in words for someone who has never heard of it. The registry's own "name" and "for" lines are
 * written for builders ("flows and decoders", "Delight ... D21"); an id not listed here falls back to them.
 * `lead` sums up the licence before its text; `limits` marks one that limits what the model may be used for. It says only what docs/generator.md sections 3.2 and 4 found in the text.
 */
const PLAIN: Record<string, { name: string; what: string; lead: string; limits?: boolean }> = {
  trellis2: {
    name: "TRELLIS.2",
    what: "Builds the 3D model from the drawn views",
    lead: "Microsoft's model under the MIT licence: no limits on what you use it for, and no warranty. Keep the notice with the files if you pass them on.",
  },
  dinov3: {
    name: "DINOv3",
    what: "Reads the drawn views for TRELLIS.2",
    lead: "Meta's licence. It allows commercial use. It forbids military, weapons, nuclear and espionage uses, and makes no claim on what you make. It asks for a copy to stay with the files; Pipeline keeps one there.",
    limits: true,
  },
  birefnet: {
    name: "BiRefNet",
    what: "Cuts each drawn view off its background",
    lead: "The MIT licence: no limits on what you use it for, and no warranty. Keep the notice with the files if you pass them on.",
  },
  "qwen-image-2512": {
    name: "Qwen-Image-2512",
    what: "Draws the four views from your words",
    lead: "The Apache 2.0 licence: no limits on what you use it for, and no warranty. Keep the licence with the files if you pass them on. It also covers the add-on by lightx2v that comes with it and makes it draw in 8 steps.",
  },
  "qwen-image-edit-2511": {
    name: "Qwen-Image-Edit-2511",
    what: "Draws the four views from your picture",
    lead: "The Apache 2.0 licence: no limits on what you use it for, and no warranty. Keep the licence with the files if you pass them on. It also covers the add-on by lightx2v that comes with it and makes it draw in 8 steps.",
  },
  "marigold-iid": {
    name: "Marigold",
    what: "Optional: takes painted-in light out of the colours",
    lead: "An open licence with limits on use, listed in its Attachment A. Among them: nothing unlawful, no harm to minors, no harmful false information, no harassment or discrimination, no medical advice, no use in justice, policing or immigration decisions.",
    limits: true,
  },
};

export const modelName = (m: Pick<ModelView, "id" | "name">) => PLAIN[m.id]?.name ?? m.name;
export const modelWhat = (m: Pick<ModelView, "id" | "for">) => PLAIN[m.id]?.what ?? m.for;

/** The licence summed up in plain words, shown over its text. */
export function licenceLead(m: Pick<ModelView, "id">): string | null {
  return PLAIN[m.id]?.lead ?? null;
}

// ---- the agreements screen (D29) ----

/** Models whose licence is the same text share a row, with one link. */
export function agreementRows(models: DueLicence[]): DueLicence[][] {
  const rows = new Map<string, DueLicence[]>();
  for (const m of models) rows.set(m.licence.sha256, [...(rows.get(m.licence.sha256) ?? []), m]);
  return [...rows.values()];
}

/** Why the screen is there. `again`: something was accepted before, so these are the ones left. */
export function dueSays(again: boolean): string {
  return again ? "You have not accepted these yet, or their text has changed since." : "Pipeline makes your assets with these AI models, and each has its maker's licence.";
}

/** Which of the listed licences limit use, by name; a model this file does not know counts as one that may. */
export function limitsLine(models: Pick<ModelView, "id" | "name">[]): string | null {
  const names = models.filter((m) => PLAIN[m.id]?.limits ?? !PLAIN[m.id]).map(modelName);
  if (!names.length) return null;
  if (names.length === 1) return `The ${names[0]} licence limits what the model may be used for.`;
  return `The ${names.slice(0, -1).join(", ")} and ${names.at(-1)} licences limit what the models may be used for.`;
}

/** Where a model's files are, for the row and the panel: is there something to download? */
export function filesText(m: ModelView, modelsDir?: string | null): string {
  if (m.state === "ready") return foundOnMac(m, modelsDir) ? "on this Mac, checked, used where they are" : "on this Mac, checked";
  if (m.state === "downloading") return "downloading from Hugging Face";
  if (m.state === "checking") return "checking what is on this Mac";
  if (m.found_at) return "already on this Mac, not checked yet";
  return "not on this Mac yet";
}

/** A row's second line while it waits: what it will cost. */
export function rowFiles(m: ModelView): string | null {
  if (m.state !== "missing") return null;
  return m.found_at ? "already on this Mac" : `${bytes(m.size_bytes)} to download`;
}

/** "~/.cache/huggingface/hub/models--Qwen--Qwen-Image-2512": home as ~, without the snapshot's hash. */
export function shortPath(p: string): string {
  return p.replace(/^\/Users\/[^/]+(?=\/|$)/, "~").replace(/\/snapshots\/[0-9a-f]{7,}\/?$/, "");
}

/** The core installs one model at a time and says "checking" for those in line: the model this one waits behind. */
export function waitsBehind(m: ModelView, models: ModelView[]): ModelView | null {
  if (m.state !== "checking" || m.done_bytes > 0) return null;
  return models.find((x) => x.id !== m.id && (x.state === "downloading" || (x.state === "checking" && x.done_bytes > 0))) ?? null;
}

/** The line over the Settings screen: why these models are here, and what is left to do. */
export function settingsIntro(models: ModelView[], need: string[]): string {
  const left = stillWaiting(models, need);
  if (!need.length) return "These models run on this Mac, under the licences you accepted. A make can start once the models it needs are ready.";
  if (!left.length) return "Every model your make needs is ready. Press Make new again at the top.";
  if (left.every((m) => m.state === "checking" || m.state === "downloading")) return "Pipeline is getting the files ready. When it is done, press Make new again at the top.";
  return `Your make needs ${need.length === 1 ? "a model" : `${need.length} models`} on this Mac, and ${left.length} ${left.length === 1 ? "is" : "are"} not ready. Download what is missing here, then press Make new again at the top.`;
}

export type PanelAction =
  /** The yellow button: install (or resume). */
  | { kind: "install"; label: string }
  /** Installing: the bar and a plain Cancel. */
  | { kind: "busy"; label: string }
  /** Failed: the message and a plain Try again. */
  | { kind: "retry"; label: string; message: string }
  | { kind: "none"; label: string };

/** The panel's bottom bar for one model. */
export function panelAction(m: ModelView): PanelAction {
  if (m.state === "checking" || m.state === "downloading") return { kind: "busy", label: "Cancel" };
  // only for a moment: a licence that is not accepted brings the agreements screen back (D29)
  if (!m.accept_valid) return { kind: "none", label: "Licence not accepted" };
  // before it is ready, the core names a folder only when every file is already there (by size), in the models folder too
  const onMac = !!m.found_at && m.state !== "ready";
  if (m.state === "failed") return { kind: "retry", label: "Try again", message: m.message ?? "The install stopped" };
  // a stopped check and a stopped download look the same here: say neither
  if (m.state === "cancelled")
    return { kind: "install", label: m.done_bytes > 0 ? `Resume (${bytes(Math.max(0, m.size_bytes - m.done_bytes))} left)` : onMac ? "Check the files on this Mac" : `Download (${bytes(m.size_bytes)})` };
  if (m.state === "missing") return { kind: "install", label: onMac ? "Check the files on this Mac" : `Download (${bytes(m.size_bytes)})` };
  return { kind: "none", label: "Ready" };
}

/** Of the models a refused make needed, the ones still not accepted and ready. */
export function stillWaiting(models: ModelView[], needed: string[]): ModelView[] {
  const by = new Map(models.map((m) => [m.id, m]));
  return needed.map((id) => by.get(id)).filter((m): m is ModelView => !!m && !isReady(m));
}

/** Apply a model-event to the list. */
export function applyModelEvent(
  models: ModelView[],
  e: { model: string; state: ModelView["state"]; done_bytes: number; total_bytes: number; message: string | null },
): ModelView[] {
  return models.map((m) =>
    m.id === e.model
      ? { ...m, state: e.state, done_bytes: e.done_bytes, message: e.message, size_bytes: e.total_bytes > 0 && m.size_bytes <= 0 ? e.total_bytes : m.size_bytes }
      : m,
  );
}

/** Which model the Settings screen opens on: the first needed one still waiting, else the first needed; with
 *  nothing needed, the first that is not ready, else the first. */
export function firstSelected(models: ModelView[], need: string[]): string | null {
  const waiting = stillWaiting(models, need)[0];
  if (waiting) return waiting.id;
  if (!need.length) return (models.find((m) => !isReady(m)) ?? models[0])?.id ?? null;
  const firstNeed = models.find((m) => need.includes(m.id));
  return firstNeed?.id ?? models[0]?.id ?? null;
}

/** Why Accept all did not go through: plain words, and the tool's own for Details when they add anything. */
export type AcceptRefusal = { text: string; detail: string | null };

/** The list shown, the list read again after the refusal, and what the core said. Nothing was accepted either way. */
export function acceptRefusal(shown: LicencesDue, now: LicencesDue, said: string): AcceptRefusal {
  const key = (d: LicencesDue) => d.models.map((m) => `${m.id} ${m.licence.sha256}`).join();
  if (key(shown) !== key(now)) return { text: "The licences changed just now, so nothing was accepted. This is the new list: press Accept all again.", detail: null };
  return { text: "Pipeline could not save your answer, so nothing was accepted. Press Accept all to try again.", detail: said };
}
