import { describe, expect, test } from "bun:test";
import { type DropHandlers, onDrag, PICK, type PickedFile, type WindowDrag } from "./files";

describe("files dropped on the app window", () => {
  const run = (...es: WindowDrag[]) => {
    const said: (boolean | PickedFile[])[] = [];
    const h: DropHandlers = { over: (on) => said.push(on), drop: (f) => said.push(f), failed: () => undefined };
    for (const e of es) onDrag(e, h);
    return said;
  };
  test("the paths Tauri gives reach the field, wherever the file lands", () => {
    expect(run({ type: "enter", paths: ["/p/my hen.png"] }, { type: "over" }, { type: "drop", paths: ["/p/my hen.png", "/p/b.glb"] })).toEqual([
      true,
      false,
      [
        { name: "my hen.png", path: "/p/my hen.png" },
        { name: "b.glb", path: "/p/b.glb" },
      ],
    ]);
    expect(run({ type: "enter", paths: ["/a.png"] }, { type: "leave" })).toEqual([true, false]);
  });
  test("dragged text or a link is not a file", () => {
    expect(run({ type: "enter", paths: [] }, { type: "drop", paths: [] })).toEqual([false, false]);
  });
  test("the window lets Tauri take drops (the only way to a path) and the picker is allowed", async () => {
    const conf = await Bun.file(new URL("../../src-tauri/tauri.conf.json", import.meta.url)).json();
    expect(conf.app.windows[0].dragDropEnabled ?? true).toBe(true);
    const cap = await Bun.file(new URL("../../src-tauri/capabilities/default.json", import.meta.url)).json();
    expect(cap.permissions).toContain("dialog:allow-open");
    // what can be picked is what the core makes from
    const make = await Bun.file(new URL("../../core/src/make.rs", import.meta.url)).text();
    for (const e of PICK) expect(make).toContain(`"${e}"`);
  });
});
