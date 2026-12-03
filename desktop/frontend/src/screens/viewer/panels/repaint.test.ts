import { describe, expect, it } from "vitest";
import type { FlowState } from "@/lib/flow";
import { FACTORY_BUSY, NOTHING_TO_PAINT, WAIT_FOR_JOB, parseQuads, repaintBlock, repaintSpec, repaintTitle, repaintUses } from "./repaint";

const flow = (uses: FlowState["uses"]): FlowState => ({ stem: "robot", stages: [], uses }) as unknown as FlowState;
const idle = { jobOnAsset: false, factoryBusy: false };

describe("parseQuads", () => {
  it("is off when empty", () => expect(parseQuads("  ")).toEqual({ quads: null, error: "" }));
  it("takes a count, with separators", () => {
    expect(parseQuads("4000").quads).toBe(4000);
    expect(parseQuads("12,000").quads).toBe(12000);
  });
  it("refuses words and out of bounds", () => {
    expect(parseQuads("lots").error).toMatch(/whole number/);
    expect(parseQuads("50").error).toMatch(/100 to 200000/);
    expect(parseQuads("300000").error).toMatch(/100 to 200000/);
    expect(parseQuads("1.5").error).toMatch(/whole number/);
  });
});

describe("repaintBlock", () => {
  const build = flow({ source: "build", paint: "forma/model.glb", build: "t1", painted: false, why: "" });
  it("runs on a Build or the AI shape", () => {
    expect(repaintBlock(build, "", idle)).toBe("");
    expect(repaintBlock(flow({ source: "mesh", paint: "mesh.glb", build: null, painted: false, why: "" }), "", idle)).toBe("");
    expect(repaintBlock(null, "", idle)).toBe(""); // an older factory: the server says why
  });
  it("waits for a model and the job slot", () => {
    expect(repaintBlock(flow({ source: "none", paint: "", build: null, painted: false, why: "" }), "", idle)).toBe(NOTHING_TO_PAINT);
    expect(repaintBlock(build, "", { jobOnAsset: true, factoryBusy: true })).toBe(WAIT_FOR_JOB);
    expect(repaintBlock(build, "", { jobOnAsset: false, factoryBusy: true })).toBe(FACTORY_BUSY);
  });
  it("refuses a bad quad count", () => expect(repaintBlock(build, "9", idle)).toMatch(/quad count/));
});

describe("repaintSpec", () => {
  it("posts repaint, and remesh only with a count", () => {
    expect(repaintSpec("robot", null)).toEqual({ stem: "robot", repaint: true });
    expect(repaintSpec("robot", 4000)).toEqual({ stem: "robot", repaint: true, remesh: 4000 });
  });
  it("titles the job", () => {
    expect(repaintTitle("toy-robot", null)).toBe("Painting toy robot again");
    expect(repaintTitle("toy-robot", 4000)).toBe("Remeshing and painting toy robot");
  });
});

describe("repaintUses", () => {
  it("says the Build is painted with its parts", () =>
    expect(repaintUses(flow({ source: "build", paint: "forma/model.glb", build: "t1", painted: false, why: "" }))).toMatch(/crafted parts included/));
});
