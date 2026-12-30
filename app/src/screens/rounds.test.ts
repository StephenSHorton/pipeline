import { describe, expect, test } from "bun:test";
import type { Mark, Presentation } from "../api/contract";
import { SAMPLE_EXPLAINED } from "../api/samples";
import { talkOf } from "./rounds";

const [mine, theirs] = SAMPLE_EXPLAINED.marks as [Mark, Mark];
const pony = SAMPLE_EXPLAINED.items[0]!;
const first: Presentation = { ...SAMPLE_EXPLAINED, id: "p-1", round: 1, replaced_by: "p-2", ask: { text: "Keep this walk?", options: ["Yes", "No"], answer: null } };
/** The next round: the person's mark goes on with another number, the agent's 2 is about something else. */
const next: Presentation = {
  ...first, id: "p-2", round: 2, replaced_by: null,
  items: [{ ...pony, name: "Calf" }, { ...pony, ask: { text: "Which is better?", options: ["Before", "Now"], answer: null } }],
  marks: [{ ...mine, n: 7 }, { ...theirs, id: "m-new", n: 2, text: "Another thing" }],
  ask: { text: "One more round?", options: ["Yes", "No"], answer: null },
};

/** A core that refuses a round with a next one, as explain.rs does. */
function core(...rounds: Presentation[]) {
  const said: unknown[][] = [];
  const all = new Map(rounds.map((p) => [p.id, p]));
  const one = (name: string) => async (id: string, ...args: unknown[]) => {
    if (all.get(id)!.replaced_by) throw new Error(`the presentation "${id}" has a next round`);
    said.push([name, id, ...args]);
    return undefined as never;
  };
  let read = 0;
  const talk = talkOf({ read_presentation: async (id) => all.get(id)!, person_mark: one("mark"), person_say: one("say"), person_change: one("change"), person_answer: one("answer") }, rounds[0]!.id, async () => void read++);
  return { said, talk, all, read: () => read };
}

describe("words begun before the next round came go to it", () => {
  test("with no next round everything goes where it is", async () => {
    const { said, talk, read } = core({ ...first, replaced_by: null });
    await talk.say("yes", 2);
    await talk.say("so", null);
    await talk.change(1, { done: true });
    await talk.answer(1, { pick: "Now", text: null });
    expect(said).toEqual([["say", "p-1", "yes", 2], ["say", "p-1", "so", null], ["change", "p-1", 1, { done: true }], ["answer", "p-1", 1, { pick: "Now", text: null }]]);
    expect(read()).toBe(4);
  });
  test("a reply goes under the same mark, else in the talk with the mark's number and words", async () => {
    const { said, talk } = core(first, next);
    await talk.say("still there", 1);
    await talk.say("it is not", 2);
    await talk.say("so", null);
    expect(said).toEqual([["say", "p-2", "still there", 7], ["say", "p-2", 'On mark 2, "The back sank here with every step.": it is not', null], ["say", "p-2", "so", null]]);
    await talk.say("x".repeat(2000), 2);
    expect(said.slice(3).map((s) => (s[2] as string).length <= 2000)).toEqual([true, true]);
  });
  test("a change goes to the same mark; new words for one that is gone are said", async () => {
    const { said, talk } = core(first, next);
    await talk.change(1, { text: "Here" });
    await talk.change(3, { text: "There" });
    expect(said).toEqual([["change", "p-2", 7, { text: "Here" }], ["say", "p-2", "On mark 3: There", null]]);
    expect(talk.change(3, { done: true })).rejects.toThrow("This mark is not in the next round");
  });
  test("an answer goes to the same question of the same model, else it is said with the question", async () => {
    const { said, talk } = core(first, next);
    await talk.answer(1, { pick: "Now", text: "by far" });
    await talk.answer(null, { pick: "No", text: "the tail" });
    await talk.answer(3, { pick: "Before", text: null });
    expect(said).toEqual([
      ["answer", "p-2", 2, { pick: "Now", text: "by far" }],
      ["say", "p-2", 'On "Keep this walk?": No. the tail', null],
      ["say", "p-2", 'On "Street lamp: Which is better?": Before', null],
    ]);
    // the question is there, the answer picked is not
    next.items[1]!.ask!.options = ["A", "B"];
    await talk.answer(1, { pick: "Now", text: null });
    expect(said.at(-1)).toEqual(["say", "p-2", 'On "Pony: Which is better?": Now', null]);
    next.items[1]!.ask!.options = ["Before", "Now"];
  });
  test("paint goes on the model of the same name", async () => {
    const { said, talk } = core(first, next);
    const m = { item: 1, side: "now" as const, spots: mine.spots, clip: "Walk", at: 0.5, view: null, heat: null, text: "" };
    await talk.mark(m);
    expect(said).toEqual([["mark", "p-2", { ...m, item: 2 }]]);
    expect(talk.mark({ ...m, item: 3 })).rejects.toThrow("not in the next round");
  });
  test("a round that comes in the middle of it gets the words too, and no refusal names a presentation", async () => {
    const { said, talk, all } = core({ ...first, replaced_by: null }, next);
    const before = all.get("p-1")!;
    let reads = 0;
    all.get = ((id: string) => (id === "p-1" ? (++reads > 2 ? first : before) : id === "p-2" ? next : undefined)) as typeof all.get;
    await talk.say("still there", 1);
    expect(said).toEqual([["say", "p-2", "still there", 7]]);
  });
});
