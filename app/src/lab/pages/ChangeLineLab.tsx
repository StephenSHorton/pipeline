import type { Version } from "../../api/contract";
import { SAMPLE_CHECK_ITEMS, SAMPLE_VERSIONS, SAMPLE_WENT_BACK } from "../../api/samples";
import { ChangeLine } from "../../kit/change-line/ChangeLine";
import { changeBetween } from "../../kit/change-line/change";
import { Checks } from "../../kit/checks/Checks";
import { Page, State } from "../State";

const [V1, V2, V3] = SAMPLE_VERSIONS as [Version, Version, Version];
const noted: Version = { ...V2, from: 1 };
const again: Version = { ...V3, state: "done", from: 2, why: { kind: "redo", text: "Made again with the same settings", by: "you" } };
const agent: Version = {
  ...again,
  n: 4,
  from: 3,
  why: { kind: "note", text: "The spokes come out uneven at 1,107 triangles, so this one is cut at 2,000; the texture is larger, so the seams between the planks bake as straight lines; and the drawing is a new one, because the first had a cow standing in the cart", by: "Claude" },
  settings_change: [
    { path: "faces", from: 1107, to: 2000, reason: "The spokes come out uneven at 1,107" },
    { path: "size", from: 256, to: 512, reason: "The seams between the planks bake as straight lines" },
    { path: "seed", from: null, to: 4242, reason: "Another drawing" },
  ],
};

export function ChangeLineLab() {
  return (
    <Page title="What changed, and the checks" intro="The one line under the two pictures says what version.json records about them, and the checks stand under the right one. Versions, notes and reasons here are samples.">
      <State name="A person's note" wide>
        <ChangeLine change={changeBetween(V1, noted)} />
      </State>
      <State name="Made again" note="It never says the two look alike." wide>
        <ChangeLine change={changeBetween(noted, again)} />
      </State>
      <State name="An agent's reason, too long for two lines" note="Whole in the list." wide>
        <ChangeLine change={changeBetween(again, agent)} />
      </State>
      <State name="The left one is not what it was made from" wide>
        <ChangeLine change={changeBetween(V1, again)} />
      </State>
      <State name="Gone back, and the first version alone" wide>
        <ChangeLine change={changeBetween(V3, SAMPLE_WENT_BACK)} />
        <ChangeLine change={changeBetween(undefined, V1)} />
      </State>
      <State name="Settings open" wide>
        <div className="lab-pop-room">
          <ChangeLine change={changeBetween(again, agent)} open />
        </div>
      </State>
      <State name="Checks: passed, with a warning to read" note="Quiet; the list still has the warning.">
        <div className="lab-foot">
          <Checks checks={{ ok: 45, warn: 1, fail: 0 }} state="done" items={[SAMPLE_CHECK_ITEMS[1]!]} />
        </div>
      </State>
      <State name="Checks: one failed, open">
        <div className="lab-pop-room lab-foot">
          <Checks checks={{ ok: 44, warn: 1, fail: 1 }} state="failed" items={SAMPLE_CHECK_ITEMS} open />
        </div>
      </State>
    </Page>
  );
}
