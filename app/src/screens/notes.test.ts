import { describe, expect, test } from "bun:test";
import { makePin } from "../kit/words";
import { Notes } from "./notes";

describe("an unsent note", () => {
  test("is kept per asset until it is sent", () => {
    const n = new Notes();
    n.set("/farm/hen", { note: "comb too flat" });
    n.set("/farm/hen/", { pins: [makePin(72, 105)] });
    n.set("/farm/cart", { note: "wheel" });
    expect(n.get("/farm/hen")).toEqual({ note: "comb too flat", pins: [makePin(72, 105)] });
    const was = n.get("/farm/hen");
    n.sent("/farm/hen", was);
    expect(n.get("/farm/hen")).toEqual({ note: "", pins: [] });
    expect(n.get("/farm/cart").note).toBe("wheel");
  });
  test("words typed while the last note was being sent stay", () => {
    const n = new Notes();
    n.set("/a", { note: "one" });
    const was = n.get("/a");
    n.set("/a", { note: "one and two" });
    n.sent("/a", was);
    expect(n.get("/a").note).toBe("one and two");
  });
  test("the same draft is the same object, so a screen does not redraw for another asset's words", () => {
    const n = new Notes();
    const a = n.get("/a");
    n.set("/b", { note: "x" });
    expect(n.get("/a")).toBe(a);
  });
});
