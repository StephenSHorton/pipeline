// A file the person picks or drops, always with its path on this Mac: the core reads the file itself.
// - In the app window: the Mac's own picker (the dialog plugin) and Tauri's drag-and-drop event, which give paths. The
//   window takes every file drop before the page does (tauri.conf.json leaves `dragDropEnabled` on), so the page's own
//   drop events never fire there, wherever the file lands.
// - In a browser in development: the browser's picker and drop, whose File has no path. Its bytes go to the dev bridge
//   (POST /api/upload), which writes them beside its scratch settings and answers the path.
import { inTauri } from "./client";

export type PickedFile = { name: string; path: string };

const nameOf = (path: string) => path.slice(path.lastIndexOf("/") + 1);
const picked = (path: string): PickedFile => ({ name: nameOf(path), path });

/** What the core makes from (app/core/src/make.rs `route`). */
export const PICK = ["png", "jpg", "jpeg", "webp", "glb"];

async function upload(f: File, base = "/api"): Promise<PickedFile> {
  const r = await fetch(`${base}/upload?name=${encodeURIComponent(f.name)}`, { method: "POST", body: f });
  const v = await r.json().catch(() => null);
  if (!r.ok) throw new Error(v?.error ?? `${f.name}: ${r.status}`);
  return { name: f.name, path: v.path };
}

/** Ask for a picture or a model; null when the person cancels. */
export async function pickFile(): Promise<PickedFile | null> {
  if (inTauri()) {
    const { open } = await import("@tauri-apps/plugin-dialog");
    const p = await open({ multiple: false, title: "Choose a picture or model", filters: [{ name: "Picture or model", extensions: PICK }] });
    return typeof p === "string" ? picked(p) : null;
  }
  const f = await new Promise<File | null>((res) => {
    const i = document.createElement("input");
    i.type = "file";
    i.accept = PICK.map((e) => `.${e}`).join(",");
    i.addEventListener("change", () => res(i.files?.[0] ?? null));
    i.addEventListener("cancel", () => res(null));
    i.click();
  });
  return f && upload(f);
}

/** Ask for a set's folder; null when the person cancels. A browser has no folder paths: there it is typed. */
export async function pickFolder(title: string): Promise<string | null> {
  if (!inTauri()) return window.prompt(`${title} (development only: type its path)`)?.trim() || null;
  const { open } = await import("@tauri-apps/plugin-dialog");
  const p = await open({ directory: true, multiple: false, title });
  return typeof p === "string" ? p : null;
}

export type DropHandlers = {
  /** Files are being dragged over the window, or no longer are. */
  over: (on: boolean) => void;
  drop: (files: PickedFile[]) => void;
  failed: (why: string) => void;
};

/** One of Tauri's drag-and-drop events (@tauri-apps/api/webview `DragDropEvent`). */
export type WindowDrag = { type: "enter" | "drop"; paths: string[] } | { type: "over" | "leave" };

/** What a window drag event means for the Make field. A drag that carries no files is nobody's business. */
export function onDrag(e: WindowDrag, h: DropHandlers): void {
  if (e.type === "enter") h.over(e.paths.length > 0);
  else if (e.type === "leave") h.over(false);
  else if (e.type === "drop") {
    h.over(false);
    if (e.paths.length) h.drop(e.paths.map(picked));
  }
}

/** Files dropped anywhere on the window. Returns a function that stops listening. */
export function listenForDrops(h: DropHandlers): () => void {
  if (inTauri()) {
    let gone = false;
    let stop: (() => void) | null = null;
    void import("@tauri-apps/api/webview")
      .then(({ getCurrentWebview }) => getCurrentWebview().onDragDropEvent((e) => onDrag(e.payload, h)))
      .then((un) => {
        if (gone) un();
        else stop = un;
      });
    return () => {
      gone = true;
      stop?.();
    };
  }
  const files = (e: DragEvent) => !!e.dataTransfer?.types.includes("Files");
  const over = (e: DragEvent) => {
    if (!files(e)) return;
    e.preventDefault(); // else the browser opens the file
    h.over(true);
  };
  // relatedTarget is null when the pointer leaves the window, not when it goes from one element to the next
  const leave = (e: DragEvent) => e.relatedTarget == null && h.over(false);
  const drop = (e: DragEvent) => {
    if (!files(e)) return;
    e.preventDefault();
    h.over(false);
    Promise.all([...e.dataTransfer!.files].map((f) => upload(f))).then(h.drop, (err) => h.failed(String(err?.message ?? err)));
  };
  window.addEventListener("dragover", over);
  window.addEventListener("dragleave", leave);
  window.addEventListener("drop", drop);
  return () => {
    window.removeEventListener("dragover", over);
    window.removeEventListener("dragleave", leave);
    window.removeEventListener("drop", drop);
  };
}
