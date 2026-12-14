// The words of the licence step (docs/generator.md 9.2): each model's state in mono, the one action of the licence
// panel, sizes, and which models a refused make still waits on. Plain functions so bun tests cover them.
import type { ModelView } from "../../api/contract";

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

/** The accept record exists but was for another licence text. */
export const needsOkAgain = (m: ModelView) => !!m.accepted && !m.accept_valid;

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

/** A model's state in the list, in mono: "Needs your OK", "Downloading 1.2 GB of 2.6 GB", "Ready". */
export function stateText(m: ModelView, modelsDir?: string | null): string {
  if (m.state === "checking") return `Checking ${percent(m.done_bytes, m.size_bytes) ?? 0}%`;
  if (m.state === "downloading") return `Downloading ${progressBytes(m.done_bytes, m.size_bytes)}`;
  if (needsOkAgain(m)) return "Needs your OK again";
  if (!m.accepted) return "Needs your OK";
  if (m.state === "failed") return `Failed: ${withoutName(m, m.message ?? "the install stopped")}`;
  if (m.state === "cancelled") return m.done_bytes > 0 ? `Stopped at ${progressBytes(m.done_bytes, m.size_bytes)}` : "Stopped before it started";
  if (m.state === "missing") return "Agreed · not downloaded";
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
 * `lead` sums up the licence before its text. It says only what docs/generator.md sections 3.2 and 4 found in the text.
 */
const PLAIN: Record<string, { name: string; what: string; lead: string }> = {
  trellis2: {
    name: "TRELLIS.2",
    what: "Builds the 3D model from the drawn views",
    lead: "Microsoft's model under the MIT licence: no limits on what you use it for, and no warranty. Keep the notice with the files if you pass them on.",
  },
  dinov3: {
    name: "DINOv3",
    what: "Reads the drawn views for TRELLIS.2",
    lead: "Meta's licence. It allows commercial use. It forbids military, weapons, nuclear and espionage uses, and makes no claim on what you make. It asks for a copy to stay with the files; Pipeline keeps one there.",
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
  },
};

export const modelName = (m: Pick<ModelView, "id" | "name">) => PLAIN[m.id]?.name ?? m.name;
export const modelWhat = (m: Pick<ModelView, "id" | "for">) => PLAIN[m.id]?.what ?? m.for;

/** The licence summed up in plain words, shown over its text. */
export function licenceLead(m: Pick<ModelView, "id">): string | null {
  return PLAIN[m.id]?.lead ?? null;
}

/** Where a model's files are, for the row and the panel: is there something to download? */
export function filesText(m: ModelView, modelsDir?: string | null): string {
  if (m.state === "ready") return foundOnMac(m, modelsDir) ? "on this Mac, checked, used where they are" : "on this Mac, checked";
  if (m.state === "downloading") return "downloading from Hugging Face";
  if (m.state === "checking") return "checking what is on this Mac";
  if (m.found_at) return "already on this Mac, not checked yet";
  return "not on this Mac yet";
}

/** A row's second line while it waits: what saying yes will cost. */
export function rowFiles(m: ModelView): string | null {
  if (m.state !== "missing") return null;
  return m.found_at ? "already on this Mac" : `${bytes(m.size_bytes)} to download`;
}

/** "~/.cache/huggingface/hub/models--Qwen--Qwen-Image-2512": home as ~, without the snapshot's hash. */
export function shortPath(p: string): string {
  return p.replace(/^\/Users\/[^/]+(?=\/|$)/, "~").replace(/\/snapshots\/[0-9a-f]{7,}\/?$/, "");
}

/** What the yellow button does once pressed, said before it is pressed. */
export function agreeSays(m: ModelView): string {
  if (m.state === "ready") return "Your OK is saved on this Mac. The files stay as they are.";
  if (m.found_at)
    return "Your OK is saved on this Mac. Pipeline then checks the files it found and uses them where they are. It downloads only a file that does not match.";
  return `Your OK is saved on this Mac. Pipeline then downloads ${bytes(m.size_bytes)} from Hugging Face. Nothing downloads before you agree.`;
}

/** The core installs one model at a time and says "checking" for those in line: the model this one waits behind. */
export function waitsBehind(m: ModelView, models: ModelView[]): ModelView | null {
  if (m.state !== "checking" || m.done_bytes > 0) return null;
  return models.find((x) => x.id !== m.id && (x.state === "downloading" || (x.state === "checking" && x.done_bytes > 0))) ?? null;
}

/** The next needed model that still waits for an OK, after this one and then from the top. */
export function nextToAgree(models: ModelView[], need: string[], cur: string | null): ModelView | null {
  const ids = need.length ? need : models.map((m) => m.id);
  const at = cur ? ids.indexOf(cur) : -1;
  for (const id of [...ids.slice(at + 1), ...ids.slice(0, Math.max(0, at))]) {
    const m = models.find((x) => x.id === id);
    if (m && !m.accept_valid) return m;
  }
  return null;
}

/** The line over the Settings screen: why these models are here, and what is left to do. */
export function settingsIntro(models: ModelView[], need: string[]): string {
  const left = stillWaiting(models, need);
  if (!need.length)
    return "These models run on this Mac. Each has its maker's licence: Pipeline uses a model only after you agree to its licence here.";
  if (!left.length) return "Every model your make needs is ready. Press Make again at the top.";
  const ok = left.filter((m) => !m.accept_valid).length;
  if (!ok) return "You agreed to every licence your make needs. Pipeline is getting the files ready; when it is done, press Make again at the top.";
  return `Your make needs ${need.length} models. They run on this Mac, and each has its maker's licence. Read and agree to ${ok === need.length ? "each one, one at a time" : ok === 1 ? "the last one" : `the ${ok} left, one at a time`}; when all are ready, press Make again at the top.`;
}

export type PanelAction =
  /** The yellow button: record the accept, then install. */
  | { kind: "agree"; label: string }
  /** Accepted already: install (or resume) without a new accept. */
  | { kind: "install"; label: string }
  /** Installing: the bar and a plain Cancel. */
  | { kind: "busy"; label: string }
  /** Failed: the message and a plain Try again. */
  | { kind: "retry"; label: string; message: string }
  | { kind: "none"; label: string };

/** The licence panel's bottom bar for one model. */
export function panelAction(m: ModelView): PanelAction {
  if (m.state === "checking" || m.state === "downloading") return { kind: "busy", label: "Cancel" };
  // before it is ready, the core names a folder only when every file is already there (by size), in the models folder too
  const onMac = !!m.found_at && m.state !== "ready";
  if (!m.accept_valid) {
    if (m.state === "ready") return { kind: "agree", label: "Agree to the new text" };
    return { kind: "agree", label: onMac ? "Agree and check the files on this Mac" : `Agree and download (${bytes(m.size_bytes)})` };
  }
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

/** Which model the Settings screen opens on: the first needed one still waiting, else the first needed, else the first. */
export function firstSelected(models: ModelView[], need: string[]): string | null {
  const waiting = stillWaiting(models, need)[0];
  if (waiting) return waiting.id;
  const firstNeed = models.find((m) => need.includes(m.id));
  return firstNeed?.id ?? models[0]?.id ?? null;
}
