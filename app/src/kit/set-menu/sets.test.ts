import { expect, test } from "bun:test";
import { labelSlot } from "../lineup/layout";
import { setChoices } from "./sets";

test("the set menu lists the open set too, and tells two of one name apart by their folders", () => {
  const open = { name: "farm", path: "/a/farm" };
  expect(setChoices(open, [])).toEqual([{ ...open, where: null }]);
  const l = setChoices(open, [{ name: "My set", path: "/h/My set" }, open, { name: "farm", path: "/a/farm-gen" }]);
  expect(l.map((s) => s.where)).toEqual([null, "a/farm", "a/farm-gen"]);
});

test("the room for a name under a piece is the narrowest gap on the floor", () => {
  expect(labelSlot([10, 110, 190])).toBe(80);
  expect(labelSlot([10])).toBe(Number.POSITIVE_INFINITY);
});
