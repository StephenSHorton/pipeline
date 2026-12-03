import { describe, expect, it } from "vitest";
import { buildBlock, builtToast, drawBlock, drawBody, NO_FORMA, NOT_3D, startWords, viewName, WAIT_FOR_JOB, type BlockoutRead } from "./blockout";

const read = (over: Partial<BlockoutRead> = {}): BlockoutRead => ({
  ok: true,
  stem: "pig",
  script: "body = sphere(0.5)\n",
  saved: true,
  render: "blockout/render.png",
  guide: "blockout/guide.png",
  dressed: "",
  views: [],
  prompt: "",
  report: null,
  forma: true,
  intent: { output: "model", poly: "medium", subject: "animal" },
  ...over,
});

describe("Blockout panel", () => {
  it("builds only with forma, no job on the asset and a script", () => {
    const ok = { forma: true, jobOnAsset: false, busy: false };
    expect(buildBlock("body = sphere(1)", ok)).toBe("");
    expect(buildBlock("body = sphere(1)", { ...ok, forma: false })).toBe(NO_FORMA);
    expect(buildBlock("body = sphere(1)", { ...ok, jobOnAsset: true })).toBe(WAIT_FOR_JOB);
    expect(buildBlock("  \n", ok)).toMatch(/script/);
  });

  it("draws only from a built blockout with no unbuilt edits, words and a free factory", () => {
    const ok = { dirty: false, anyJob: false, building: false };
    expect(drawBlock(read(), "a farm pig", ok)).toBe("");
    expect(drawBlock(null, "a farm pig", ok)).toMatch(/Build the blockout/);
    expect(drawBlock(read({ guide: "" }), "a farm pig", ok)).toMatch(/Build the blockout/);
    expect(drawBlock(read(), "a farm pig", { ...ok, dirty: true })).toMatch(/Build your edits/);
    expect(drawBlock(read(), "a farm pig", { ...ok, anyJob: true })).toMatch(/busy/);
    expect(drawBlock(read(), "  ", ok)).toMatch(/subject/);
    expect(drawBlock(read({ intent: null }), "a farm pig", ok)).toBe(NOT_3D);
    expect(drawBlock(read({ intent: { output: "sprite" } }), "a farm pig", ok)).toBe(NOT_3D);
  });

  it("asks POST /2d/draw for a concept redraw guided by the blockout, with the asset's intent in the flat form", () => {
    const base = { kind: "flat2d", stem: "pig", prompt: "a farm pig", revise: true, guide: "blockout" };
    expect(drawBody("pig", "  a farm pig ", null)).toEqual(base);
    expect(drawBody("pig", "a farm pig", { output: "ps1", psx: { facing: "right", height: 34 }, subject: "animal" })).toEqual({
      ...base,
      intent: { output: "ps1", facing: "right", height: 34, subject: "animal" },
    });
  });

  it("starts the words from the views drawn from this blockout, else the revise field", () => {
    expect(startWords(read({ prompt: "a farm pig" }), "typed")).toBe("a farm pig");
    expect(startWords(read(), "typed")).toBe("typed");
    expect(startWords(null, "typed")).toBe("typed");
    expect(startWords(read({ words: "a pig" }), "")).toBe("a pig");
  });

  it("says whether a build made a new Concept version", () => {
    expect(builtToast(true)).toMatch(/new Concept version/);
    expect(builtToast(false)).toMatch(/Nothing changed/);
  });

  it("names a view by its file", () => {
    expect(viewName("flat/views/side.png")).toBe("side");
  });
});
