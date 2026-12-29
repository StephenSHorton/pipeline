import { describe, expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import { TopBar } from "../top-bar/TopBar";
import { canStart, type MakeField } from "./field";
import { StartMake } from "./StartMake";

const noop = () => undefined;
const field: MakeField = { words: "", onWordsChange: noop, file: null, onRemoveFile: noop, onPick: noop, size: 512, onSizeChange: noop, four: false, onFourChange: noop, onMake: noop };
const start = (f: Partial<MakeField>, message?: Parameters<typeof StartMake>[0]["message"]) =>
  renderToStaticMarkup(<StartMake field={{ ...field, ...f }} message={message} onOpenSet={noop} />);

describe("the start screen (D30)", () => {
  test("Make is the one yellow button, off until there is something to make", () => {
    const h = start({});
    expect(h.match(/data-variant="primary"/g)).toHaveLength(1);
    expect(h).toContain("Choose a picture or model");
    expect(h).toContain("Open a set you already have");
    expect(canStart(field)).toBe(false);
    expect(canStart({ ...field, words: "  " })).toBe(false);
    expect(canStart({ ...field, words: "a cart" })).toBe(true);
    expect(canStart({ ...field, file: { name: "x.png" } })).toBe(true);
  });
  test("a file stands in the place of the words: it is what Make sends", () => {
    const h = start({ words: "a cart", file: { name: "hen.png" } });
    expect(h).toContain("hen.png");
    expect(h).not.toContain("stm-words");
  });
  test("a refusal takes the hint's place, with its action", () => {
    const h = start({ words: "a cart" }, { kind: "refused", text: "4 models to download first", action: { label: "Open Settings", onClick: noop } });
    expect(h).toContain("Open Settings");
    expect(h).not.toContain("Or drop");
    expect(h).toContain(">a cart</textarea>");
  });
  test("the top bar has no second Make field then", () => {
    const bar = (make: MakeField | null) => renderToStaticMarkup(<TopBar make={make} set={null} assetName={null} needs={[]} onNeed={noop} onSettings={noop} />);
    expect(bar(null)).not.toContain("tpb-words");
    expect(bar(field)).toContain("tpb-words");
  });
});
