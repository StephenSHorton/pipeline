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

/** A model's state in the list, in mono: "Needs your OK", "Downloading 1.2 GB of 2.6 GB", "Ready". */
export function stateText(m: ModelView, modelsDir?: string | null): string {
  if (m.state === "checking") return `Checking ${percent(m.done_bytes, m.size_bytes) ?? 0}%`;
  if (m.state === "downloading") return `Downloading ${progressBytes(m.done_bytes, m.size_bytes)}`;
  if (needsOkAgain(m)) return "Needs your OK again";
  if (!m.accepted) return "Needs your OK";
  if (m.state === "failed") return `Failed: ${m.message ?? "the install stopped"}`;
  if (m.state === "cancelled") return `Stopped at ${progressBytes(m.done_bytes, m.size_bytes)}`;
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

/** One plain line over a licence's text, when the licence has a catch worth saying before the text. */
export function licenceLead(m: Pick<ModelView, "id">): string | null {
  if (m.id === "dinov3")
    return "Meta's licence. It allows commercial use. It forbids military, weapons, nuclear and espionage uses and needs a copy kept with the weights. Read it below.";
  return null;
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
  if (m.state === "cancelled") return { kind: "install", label: `Resume (${bytes(Math.max(0, m.size_bytes - m.done_bytes))} left)` };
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
