// The walk's promises (pipeline#2): a planted foot never moves, the bones keep their lengths, the lap loops.
import { describe, expect, it } from "vitest";
import { createWalker, lapPoint, place, pose, solveTwoBone, step, type V3 } from "./rig";

const dist = (a: V3, b: V3) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

// The walker asset's rig (out/walker/stack/character.json, 192 cells tall): long thighs, a long stride.
const WALKER = {
  thigh: 29, shin: 29, ankle: 12, hipHalf: 13.5, hipFwd: -2, kneeHint: 1, standHip: 67.68, stride: 91, duty: 0.6,
  lift: 9.86, bob: 1.75, twist: 0.14, spine: 75, neck: 82, arms: true, shoulderHalf: 29, shoulderFwd: -2,
  upperArm: 38, foreArm: 38, armSwing: 0.45,
};

function walkLap(strides = 10, lapFrames = 540, cfg = {}, principles = true) {
  const w = createWalker(cfg, { principles });
  const start = lapPoint(0, w.c, strides, lapFrames);
  place(w, start.x, start.y, start.h, true);
  const frames = [];
  for (let f = 1; f <= lapFrames * 2; f++) {
    const p = lapPoint(f, w.c, strides, lapFrames);
    step(w, p.x, p.y, p.h);
    frames.push(pose(w));
  }
  return { w, frames };
}

describe("two-bone IK", () => {
  it("keeps both bone lengths and reaches the target when it can", () => {
    const root: V3 = [0, 0, 10];
    const target: V3 = [3, 1, 0];
    const knee = solveTwoBone(root, target, 7, 7, [1, 0, 0]);
    expect(dist(root, knee)).toBeCloseTo(7, 6);
    expect(dist(knee, target)).toBeCloseTo(7, 6);
    expect(knee[0]).toBeGreaterThan(1.5); // bends towards the hint
  });
});

describe.each([
  ["the kit's numbers, with the principles", {}, true],
  ["the kit's numbers, plain", {}, false],
  ["the walker asset, with the principles", WALKER, true],
  ["the walker asset, plain", WALKER, false],
])("the walk with %s", (_name, cfg, principles) => {
  it("never slides a planted foot", () => {
    const { frames } = walkLap(10, 540, cfg, principles);
    let checked = 0;
    for (let i = 1; i < frames.length; i++) {
      for (let s = 0; s < 2; s++) {
        const a = frames[i - 1].legs[s];
        const b = frames[i].legs[s];
        if (a.planted && b.planted) {
          expect(Math.hypot(a.sole[0] - b.sole[0], a.sole[1] - b.sole[1])).toBe(0);
          expect(b.sole[2]).toBe(0);
          checked++;
        }
      }
    }
    expect(checked).toBeGreaterThan(500);
  });

  it("keeps every leg and arm bone at its length every frame (a part stack cannot stretch)", () => {
    const { w, frames } = walkLap(10, 540, cfg, principles);
    for (const P of frames) {
      for (const L of P.legs) {
        expect(dist(L.hip, L.knee)).toBeCloseTo(w.c.thigh, 4);
        expect(dist(L.knee, L.ankle)).toBeCloseTo(w.c.shin, 4);
      }
      for (const A of P.arms) {
        expect(dist(A.shoulder, A.elbow)).toBeCloseTo(w.c.upperArm, 4);
        expect(dist(A.elbow, A.hand)).toBeCloseTo(w.c.foreArm, 4);
      }
    }
  });

  it("takes two steps a stride and loops: one lap later the pose is the same", () => {
    const strides = 10;
    const lapFrames = 540;
    const { w, frames } = walkLap(strides, lapFrames, cfg, principles);
    expect(w.steps).toBeGreaterThanOrEqual(4 * strides - 1);
    const a = frames[lapFrames - 1 + lapFrames];
    const b = frames[lapFrames - 1];
    for (let s = 0; s < 2; s++) expect(dist(a.legs[s].sole, b.legs[s].sole)).toBeLessThan(1e-6 + 0.05);
  });
});

describe("the animation principles in the rig's walk (hearth#847)", () => {
  // one steady lap of each, frame by frame on the same lap
  const plain = walkLap(10, 540, WALKER, false).frames.slice(540);
  const withP = walkLap(10, 540, WALKER, true).frames.slice(540);
  const range = (xs: number[]) => Math.max(...xs) - Math.min(...xs);
  /** Where in a step the bob is lowest, as a part of the loop past the touchdown (0 or 0.5): the pelvis against the
   * hip height the walk keeps for reach (walked on a straight line, where that height does not change). */
  const lowAfterLanding = (principles: boolean) => {
    const w = createWalker(WALKER, { principles });
    place(w, 0, 0, 0, true);
    let best = { bob: Infinity, phase: 0 };
    for (let f = 1; f <= 1200; f++) {
      step(w, f * 0.5, 0, 0);
      if (f < 600) continue;
      const P = pose(w);
      if (P.pelvis[2] - w.hipZ < best.bob) best = { bob: P.pelvis[2] - w.hipZ, phase: P.phase };
    }
    return best.phase % 0.5;
  };

  it("puts the feet down on the same squares at the same moments", () => {
    for (let i = 0; i < plain.length; i++)
      for (let s = 0; s < 2; s++) {
        expect(withP[i].legs[s].planted).toBe(plain[i].legs[s].planted);
        if (plain[i].legs[s].planted) expect(dist(withP[i].legs[s].sole, plain[i].legs[s].sole)).toBeLessThan(1e-9);
      }
  });

  it("pushes the bob, twist and arm swing about 25% further (exaggeration)", () => {
    const bob = range(withP.map((P) => P.pelvis[2])) / range(plain.map((P) => P.pelvis[2]));
    expect(bob).toBeGreaterThan(1.15);
    expect(bob).toBeLessThan(1.35);
    const twist = range(withP.map((P) => P.hipsAngle - P.heading)) / range(plain.map((P) => P.hipsAngle - P.heading));
    expect(twist).toBeCloseTo(1.25, 2);
    const reach = (fr: typeof plain) => range(fr.map((P) => (P.arms[0].hand[0] - P.arms[0].shoulder[0]) * Math.cos(P.heading) + (P.arms[0].hand[1] - P.arms[0].shoulder[1]) * Math.sin(P.heading)));
    expect(reach(withP)).toBeGreaterThan(reach(plain) * 1.1);
  });

  it("drops into the down pose just after a foot lands, not on it (follow-through)", () => {
    const on = lowAfterLanding(false);
    expect(Math.min(on, 0.5 - on)).toBeLessThan(0.01);
    const after = lowAfterLanding(true);
    expect(after).toBeGreaterThan(0.04);
    expect(after).toBeLessThan(0.1);
  });

  it("swings the forearm behind the upper arm, and the head nods and turns on its own (overlap)", () => {
    // the arm's peak forward swing: the elbow's comes before the hand's
    const fwdOf = (P: (typeof plain)[number], v: V3) => (v[0] - P.arms[1].shoulder[0]) * Math.cos(P.heading) + (v[1] - P.arms[1].shoulder[1]) * Math.sin(P.heading);
    const peak = (pick: (P: (typeof plain)[number]) => number) => withP.reduce((a, b) => (pick(b) > pick(a) ? b : a)).phase;
    const elbowPeak = peak((P) => fwdOf(P, P.arms[1].elbow));
    const handPeak = peak((P) => fwdOf(P, P.arms[1].hand));
    expect((handPeak - elbowPeak + 1) % 1).toBeGreaterThan(0.01);
    expect((handPeak - elbowPeak + 1) % 1).toBeLessThan(0.2);
    for (const P of withP) {
      expect(P.headAngle).toBeDefined();
      // the head turns less than the shoulders: it keeps looking ahead
      expect(Math.abs(P.headAngle! - P.heading)).toBeLessThanOrEqual(Math.abs(P.shouldersAngle - P.heading) + 1e-9);
    }
    expect(range(withP.map((P) => P.headLean!))).toBeGreaterThan(0.05);
    expect(plain.every((P) => P.headAngle === undefined && P.lean === undefined)).toBe(true);
  });
});
