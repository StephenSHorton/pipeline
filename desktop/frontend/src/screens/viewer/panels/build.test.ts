// The Build panel (the 3D stage's Build step): where it sits among the 3D steps, its versions ("Version N", never
// take), the stale note when the 3D version it was made from moves, and the revise box's script going to the factory.
import { afterEach, describe, expect, it, vi } from "vitest";
import type { FlowEntry, FlowState } from "@/lib/flow";
import {
  BUILD_GLB,
  BUILD_STEP,
  BUILD_STEPS,
  buildBlock,
  buildEntry,
  buildStale,
  builtToast,
  buildVersions,
  changedToast,
  NO_FORMA,
  NO_REVISER,
  reviseBlock,
  usesLine,
  versionWords,
  WAIT_FOR_JOB,
} from "./build";
import { postBuild, postRevise, readBuild } from "./buildApi";
import { PANEL_TITLES, panelsFor } from "./panels";

const entry = (over: Partial<FlowEntry> = {}): FlowEntry => ({
  stage: "build",
  pick: "t2",
  takes: [
    { id: "t1", made: 0, note: "Built", from: { mesh: "t1" }, files: ["forma/model.forma", "forma/model.glb"] },
    { id: "t2", made: 0, note: "Built", from: { mesh: "t1" }, files: ["forma/model.forma", "forma/model.glb"] },
  ],
  live: true,
  files: ["forma/model.forma", "forma/model.glb"],
  unsaved: false,
  stale: [],
  upstream: ["mesh"],
  ...over,
});

afterEach(() => vi.unstubAllGlobals());

describe("the Build step in the 3D stage", () => {
  it("sits between shape and remesh, before paint, rig and stack", () => {
    expect(BUILD_STEPS).toEqual(["Shape", "Build", "Remesh", "Paint", "Rig", "Stack"]);
    const at = (s: string) => BUILD_STEPS.indexOf(s as (typeof BUILD_STEPS)[number]);
    expect(at("Shape")).toBeLessThan(at(BUILD_STEP));
    expect(at(BUILD_STEP)).toBeLessThan(at("Remesh"));
    expect(at(BUILD_STEP)).toBeLessThan(at("Rig"));
  });

  it("is a panel on the 3D stage, first in the rail, and not on Rig", () => {
    expect(PANEL_TITLES.build).toBe("Build");
    expect(panelsFor("mesh", "left")[0]).toBe("build");
    expect(panelsFor("rig", "left")).not.toContain("build");
  });

  it("finds the build stage in the flow", () => {
    const flow: FlowState = { ok: true, stem: "radio", stages: [entry()] };
    expect(buildEntry(flow)?.pick).toBe("t2");
    expect(buildEntry(null)).toBeNull();
  });
});

describe("versions", () => {
  it("are Version N, the picked one pressed, each saying which 3D version it loaded", () => {
    const v = buildVersions(entry());
    expect(v.map((x) => x.label)).toEqual(["Version 1", "Version 2"]);
    expect(v.map((x) => x.pressed)).toEqual([false, true]);
    expect(v[0].title).toMatch(/^Version 1 · Built · from 3D version 1/);
    expect(v.some((x) => /take/i.test(x.label + x.title))).toBe(false);
  });

  it("show the words that made each one beside it, and none for a version built by hand", () => {
    const e = entry();
    e.takes[1] = { ...e.takes[1], note: "taller antenna, two knobs on the front" };
    const v = buildVersions(e);
    expect(v.map((x) => x.words)).toEqual(["", "taller antenna, two knobs on the front"]);
    expect(versionWords(undefined)).toBe("");
    expect(versionWords(" Built ")).toBe("");
  });

  it("press none while the files on disk are not a version yet", () => {
    expect(buildVersions(entry({ unsaved: true })).every((x) => !x.pressed)).toBe(true);
  });

  it("read stale when the 3D version moved", () => {
    expect(buildStale(entry())).toBe("");
    expect(buildStale(entry({ stale: ["mesh"] }))).toBe("Made from an older 3D mesh. Build again to use the picked one.");
  });
});

describe("Build", () => {
  it("says why it cannot run", () => {
    const ok = { forma: true, jobOnAsset: false, busy: false };
    expect(buildBlock("body = load(\"../mesh.glb\")", ok)).toBe("");
    expect(buildBlock("x", { ...ok, forma: false })).toBe(NO_FORMA);
    expect(buildBlock("x", { ...ok, jobOnAsset: true })).toBe(WAIT_FOR_JOB);
    expect(buildBlock("  \n", ok)).toMatch(/script/);
  });

  it("toasts a new version, or none when the script did not change", () => {
    expect(builtToast(true, 3)).toBe("Built: Version 3");
    expect(builtToast(false, 3)).toMatch(/Nothing changed/);
  });

  it("sends the revise box's script to POST /forma/<stem>, and reads it back from GET", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      const body = init?.method === "POST" ? { ok: true, stem: "radio", stages: [entry()], take: { id: "t2" }, created: true } : { ok: true, script: "s", saved: true, glb: BUILD_GLB, forma: true };
      return new Response(JSON.stringify(body), { status: 200 });
    });
    const script = 'body = load("../mesh.glb")\nknob = sphere(0.1)\n';
    const answer = await postBuild("my radio", script);
    expect(calls[0].url).toBe("/forma/my%20radio");
    expect(calls[0].init?.method).toBe("POST");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ script });
    expect(answer.created).toBe(true);
    const got = await readBuild("my radio");
    expect(calls[1].url).toBe("/forma/my%20radio");
    expect(got.glb).toBe("forma/model.glb");
  });

  it("sends the words and the box's script to POST /forma/<stem>/revise", async () => {
    const calls: { url: string; init?: RequestInit }[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      return new Response(JSON.stringify({ ok: true, stem: "radio", stages: [entry()], take: { id: "t3" }, created: true, words: "two knobs", script: "k\n" }), { status: 200 });
    });
    const answer = await postRevise("my radio", "two knobs", "s\n");
    expect(calls[0].url).toBe("/forma/my%20radio/revise");
    expect(calls[0].init?.method).toBe("POST");
    expect(JSON.parse(String(calls[0].init?.body))).toEqual({ words: "two knobs", script: "s\n" });
    expect(answer.script).toBe("k\n");
  });

  it("says why a change by words cannot run, and throws why one failed", async () => {
    const ok = { forma: true, reviser: true, jobOnAsset: false, busy: false };
    expect(reviseBlock("two knobs", ok)).toBe("");
    expect(reviseBlock("two knobs", { ...ok, reviser: false })).toBe(NO_REVISER);
    expect(reviseBlock("two knobs", { ...ok, forma: false })).toBe(NO_FORMA);
    expect(reviseBlock("  ", ok)).toMatch(/what to change/);
    expect(reviseBlock("x".repeat(201), ok)).toMatch(/200/);
    expect(changedToast(true, 3)).toBe("Changed: Version 3");
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ ok: false, error: "The edit did not build, so nothing changed. Forma said:\nunknown function 'nope'" }), { status: 422 }));
    await expect(postRevise("radio", "two knobs", "s")).rejects.toThrow("nothing changed");
  });

  it("throws forma's own words when the script fails", async () => {
    vi.stubGlobal("fetch", async () => new Response(JSON.stringify({ ok: false, error: "line 2: nope(): unknown function 'nope'" }), { status: 422 }));
    await expect(postBuild("radio", "bad = nope(1)")).rejects.toThrow("unknown function 'nope'");
  });
});

describe("which model paint and rig will use (flow uses)", () => {
  const flow = (uses: FlowState["uses"]): FlowState => ({ ok: true, stem: "radio", stages: [entry()], uses });
  const u = (over: Partial<NonNullable<FlowState["uses"]>>) =>
    flow({ source: "build", paint: "forma/model.glb", build: "t2", painted: false, why: "", ...over });

  it("names the picked Build version, and whether the rig has its parts yet", () => {
    expect(usesLine(u({ painted: true }))).toBe("Build Version 2, crafted parts included. It is painted, so the rig has its parts too.");
    expect(usesLine(u({ rig: "build" }))).toBe(
      "Build Version 2, crafted parts included. Not painted yet: the rig takes it as built, unpainted, each crafted part in its own colour.",
    );
  });

  it("says the AI shape when there is no Build, or the Build is out of date", () => {
    expect(usesLine(u({ source: "mesh", paint: "mesh.glb", build: null, painted: true }))).toBe("the AI shape (no Build yet).");
    expect(usesLine(u({ source: "mesh", paint: "mesh.glb", build: "t1", why: "stale" }))).toBe(
      "the AI shape. Build Version 1 was made from another 3D version: build again to use its parts.",
    );
    expect(usesLine(u({ source: "none", paint: "", build: null }))).toBe("nothing yet: make the 3D model first.");
  });

  it("says nothing to an older factory", () => {
    expect(usesLine(flow(undefined))).toBe("");
  });
});
