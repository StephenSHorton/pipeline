import { expect, test } from "bun:test";
import { SAMPLE_FILES, SAMPLE_HEIGHTS } from "../../api/samples";
import { labelPlaces, notSized, pieceHeight } from "../lineup/layout";
import { layRow, ROOM, turnedOutline } from "../twin-view/row";
import { filesSay, heightWords, readHeight } from "./height";

const m = (t: string, shown: number | null = null) => {
  const r = readHeight(t, shown);
  return "metres" in r ? r.metres : r.problem;
};
const asks = (t: string, shown: number | null = null) => "ask" in readHeight(t, shown);
const SAY = "Type a height like 190 cm, 1.9 m or 6 ft 2";
const RANGE = "A height can be from 1 cm to 1,000 m";

test("heights in words: centimetres under a metre", () => {
  expect([0.01, 0.055, 0.45, 0.9, 0.994, 0.996, 1, 1.25, 1.8796, 12, 1000].map(heightWords)).toEqual(["1 cm", "5.5 cm", "45 cm", "90 cm", "99 cm", "1 m", "1 m", "1.25 m", "1.88 m", "12 m", "1,000 m"]);
});

test("what people type", () => {
  for (const t of ["190 cm", "190cm", "1.9 m", "1,9 m", "1.9m", "1900 mm", "1,900 mm", "About 1.9 m tall", "1 m 90", "1m90", "1 m 90 cm", "1.9 metres", "1.90 METERS."]) expect([t, m(t)]).toEqual([t, 1.9]);
  for (const t of ["6 ft 2", "6ft2", "6' 2\"", "6'2", "6’2”", "6 feet 2 inches", "6 foot and 2 in", "74 in", '74"']) expect([t, m(t)]).toEqual([t, 1.8796]);
  expect([m("6 ft"), m(".5 m"), m("5.5 ft")]).toEqual([1.8288, 0.5, 1.6764]);
  // every height as it is shown can be read back
  for (const h of [0.01, 0.055, 0.45, 0.9, 1.25, 12, 999]) expect(m(heightWords(h))).toBe(h);
});

test("a number alone is taken only when it can mean one thing", () => {
  expect([m("1.9"), m("2", 1.9), m("9.5", 1.9)]).toEqual([1.9, 2, 9.5]);
  expect(m("50", 0.45)).toBe(0.5);
  expect([m("190"), m("190", 1.9), m("1.9", 0.45)]).toEqual(["190 cm or 190 m? Add the unit", "190 cm or 190 m? Add the unit", "1.9 cm or 1.9 m? Add the unit"]);
  // asked while it is typed; what is only half typed, or no height, is not
  expect(["170", "17", "170 c", "two", "170 cm", "1.7", "2000 m"].map((t) => asks(t, 2.1))).toEqual([true, true, false, false, false, false, false]);
});

test("what is no height is refused in words", () => {
  for (const t of ["", "tall", "-2 m", "1.2.3 m", "1,250 m", "6 ft 14", "1 m 9", "2 km", "3 m 4 ft", "NaN m"]) expect([t, m(t)]).toEqual([t, SAY]);
  for (const t of ["0 m", "0.5 cm", "1001 m", "5 mm"]) expect([t, m(t)]).toEqual([t, RANGE]);
});

test("the game files as they are, not as they should be", () => {
  const say = (...a: Parameters<typeof filesSay>) => filesSay(...a)?.text ?? null;
  expect(say(4, SAMPLE_FILES.right, 0.9, false)).toBe("Version 4's game files are this tall");
  expect(say(4, SAMPLE_FILES.old, 0.9, false)).toBe("Version 4's game files are still 1 m tall until you open them");
  expect(say(4, { ...SAMPLE_FILES.old, height: null }, 0.9, false)).toBe("Version 4's game files are still another size until you open them");
  expect(say(4, SAMPLE_FILES.writing, 0.9, false)).toBe("Writing Version 4's game files at 90 cm");
  expect(filesSay(4, SAMPLE_FILES.failed, 0.9, false)).toEqual({ text: SAMPLE_FILES.failed.problem, bad: true });
  // a rigged version from before D67 has Unreal and Roblox files; the core's note about s&box comes after, never as a failure
  expect(filesSay(4, SAMPLE_FILES.rigged, 0.733, false)).toEqual({ text: `Version 4's game files are this tall. ${SAMPLE_FILES.rigged.note}` });
  expect(say(4, SAMPLE_FILES.rigged, null, false)).toBe(`Version 4's game files are 73 cm tall, the size it was made at. ${SAMPLE_FILES.rigged.note}`);
  // written for the first time (an AI's edit): none yet, so not "again"
  expect(say(4, { ...SAMPLE_FILES.writing, height: null }, null, false)).toBe("Writing Version 4's game files");
  expect(say(4, SAMPLE_FILES.writing, null, false)).toBe("Writing Version 4's game files again");
  expect(say(4, { ...SAMPLE_FILES.right, height: 1.003 }, null, false)).toBe("Version 4's game files are 1 m tall, the size it was made at");
  expect([say(5, null, 0.9, true), say(5, null, null, true), say(5, null, 0.9, false)]).toEqual(["Version 5's game files get this height when it is finished", null, null]);
});

test("the lineup says whose height is a guess, and what has none", () => {
  expect(Object.values(SAMPLE_HEIGHTS).map(pieceHeight)).toEqual(["About 90 cm", "1.1 m", "Guessing", "No height yet"]);
  const p = (name: string, height = SAMPLE_HEIGHTS.unknown as (typeof SAMPLE_HEIGHTS)[keyof typeof SAMPLE_HEIGHTS]) => ({ name, height });
  expect(notSized([p("Hen", SAMPLE_HEIGHTS.guessed)])).toBeNull();
  expect(notSized([p("Hen"), p("Pig", SAMPLE_HEIGHTS.yours)])).toBe("Hen has no height yet, so it stands at the size it was made, not the real one. Open it to say how tall it is.");
  expect(notSized([p("Hen"), p("Pig")])).toBe("Hen and Pig have no height yet, so they stand at the size they were made, not the real one. Open one to say how tall it is.");
  expect(notSized([p("Hen", SAMPLE_HEIGHTS.asking)])).toBe("The app is guessing how tall Hen is. Until then it stands at the size it was made, not the real one.");
});

const MIN = 96;
const apart = (xs: number[], width: number) => {
  const l = labelPlaces(xs, width, MIN)!;
  const on = l.filter((p) => p != null).sort((a, b) => a.at - b.at);
  on.forEach((p, i) => {
    expect(p.room).toBeGreaterThanOrEqual(MIN);
    expect(p.at - p.room / 2).toBeGreaterThanOrEqual(0);
    expect(p.at + p.room / 2).toBeLessThanOrEqual(width);
    if (i) expect(p.at - p.room / 2).toBeGreaterThan(on[i - 1]!.at + on[i - 1]!.room / 2);
  });
  return l;
};

test("two names never touch, and none leaves the view", () => {
  expect(apart([60, 300, 420, 1000], 1060)).toEqual([{ at: 60, room: 120 }, { at: 300, room: 112 }, { at: 420, room: 112 }, { at: 1000, room: 120 }]);
  expect(apart([700], 1400)).toEqual([{ at: 700, room: 1400 }]);
  // any zoom and any middle of the farm's row
  for (let k = 0.5; k < 12; k *= 1.07) for (let by = -600; by <= 600; by += 37) {
    const xs = [150, 400, 720, 1050, 1300].map((x) => (x - 720) * k + 720 + by);
    if (labelPlaces(xs, 1440, MIN)) apart(xs, 1440);
  }
});

test("a piece at or past the edge loses its own name at most", () => {
  // one notch in: the first is past the edge, the last close to it
  const l = apart([-30, 280, 720, 1060, 1410], 1440);
  expect(l.map((p) => !!p)).toEqual([false, true, true, true, true]);
  expect(l[4]!.at).toBe(1440 - MIN / 2);
  // moved in, it would touch the next one's
  expect(apart([5, 110, 400], 1440)[0]).toBeNull();
  // too close together is something else, wherever the view's edge is
  expect(labelPlaces([300, 380, 700], 1440, MIN)).toBeNull();
  expect(labelPlaces([700, 620, 300], 1440, MIN)).toBeNull();
});

// the farm, roughly: hen, gate, cart, horse, pig
const FARM = [
  { width: 0.45, up: 0.45, down: 0.04 },
  { width: 1.2, up: 1.25, down: 0.1 },
  { width: 1.5, up: 1.2, down: 0.1 },
  { width: 1.6, up: 1.9, down: 0.1 },
  { width: 1.2, up: 0.9, down: 0.1 },
];

test("the row: one scale, all in sight, in order, and room for a small piece's name", () => {
  for (const [w, h] of [[1420, 600], [1180, 440], [500, 900]] as const)
    for (const n of [1, 2, 5]) {
      const l = FARM.slice(0, n);
      const { perMetre: k, xs } = layRow(l, w, h);
      expect((Math.max(...l.map((p) => p.up)) + 0.04) * k).toBeLessThanOrEqual(h);
      l.forEach((p, i) => {
        expect(Math.abs(xs[i]! * k) + (p.width * k) / 2).toBeLessThanOrEqual(w / 2);
        if (i) expect(xs[i]! - p.width / 2).toBeGreaterThan(xs[i - 1]! + l[i - 1]!.width / 2);
      });
      if (n > 1 && w > 1000) expect((xs[1]! - xs[0]!) * k).toBeGreaterThanOrEqual(ROOM);
    }
});

test("thirty pieces, and one very tall, still fit", () => {
  const many = Array.from({ length: 30 }, () => FARM[0]!);
  const a = layRow(many, 1420, 600);
  expect((a.xs[29]! - a.xs[0]! + 0.45) * a.perMetre).toBeLessThanOrEqual(1420);
  const b = layRow([FARM[0]!, { width: 10, up: 100, down: 1 }], 1420, 600);
  expect(101 * b.perMetre).toBeLessThanOrEqual(600);
});

test("a piece's outline from a little above: what stands nearer is lower", () => {
  const o = turnedOutline([[1, 0, 1], [2, 1, 0], [1.5, 0, -1]], 30);
  expect([o.left, o.right]).toEqual([1, 2]);
  expect(o.down).toBeCloseTo(0.5);
  expect(o.up).toBeCloseTo(Math.cos(Math.PI / 6));
});
