// The licence step and the generating state (docs/generator.md 9.2 to 9.4): words, the panel's one action, the one
// yellow button on Settings, the sheet tile, and the versions column's "said by" fix.
import { describe, expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import type { LicenceText, ModelView } from "../api/contract";
import { SAMPLE_AGENT_VERSION, SAMPLE_MODELS, SAMPLE_MODELS_DIR, SAMPLE_PICTURE_NEEDS, SAMPLE_VERSIONS, sampleSheet } from "../api/samples";
import { DecisionBar } from "./decision-bar/DecisionBar";
import { LicencePanel } from "./licence-panel/LicencePanel";
import { ModelList } from "./model-list/ModelList";
import { applyModelEvent, bytes, firstSelected, foundOnMac, isReady, licenceLead, panelAction, percent, progressBytes, stateText, stillWaiting } from "./models/models";
import { SheetTile } from "./sheet-tile/SheetTile";
import { TopBar } from "./top-bar/TopBar";
import { TwinView } from "./twin-view/TwinView";
import { VersionsColumn } from "./versions-column/VersionsColumn";
import { dropKind, flawWords, noteLine, sheetLines, whyText } from "./words";

const noop = () => undefined;
const byId = (id: string) => SAMPLE_MODELS.find((m) => m.id === id)!;
const DIR = SAMPLE_MODELS_DIR;

describe("sizes", () => {
  test("decimal units, as Finder counts", () => {
    expect(bytes(606_773_440)).toBe("607 MB");
    expect(bytes(2_586_488_480)).toBe("2.6 GB");
    expect(bytes(1_200_000_000)).toBe("1.2 GB");
    expect(bytes(675)).toBe("1 KB");
    expect(bytes(0)).toBe("0 MB");
    expect(progressBytes(1_200_000_000, 2_586_488_480)).toBe("1.2 GB of 2.6 GB");
    expect(percent(41, 100)).toBe(41);
    expect(percent(5, 0)).toBeNull();
  });
});

describe("model states in words", () => {
  test("each state reads as design says", () => {
    expect(stateText(byId("dinov3"), DIR)).toBe("Needs your OK");
    expect(stateText(byId("trellis2"), DIR)).toBe("Downloading 5.2 GB of 15.0 GB");
    expect(stateText({ ...byId("birefnet"), state: "checking", done_bytes: 362_000_000 }, DIR)).toBe("Checking 41%");
    expect(stateText(byId("qwen-image-edit-2511"), DIR)).toBe("Ready · found on this Mac");
    expect(stateText({ ...byId("qwen-image-edit-2511"), found_at: `${DIR}/qwen-image-edit-2511` }, DIR)).toBe("Ready");
    expect(stateText(byId("qwen-image-2512"), DIR)).toBe("Failed: Qwen-Image-2512: the downloaded file did not match (sha256); try again");
    expect(stateText(byId("marigold-iid"), DIR)).toBe("Needs your OK again");
  });
  test("found on this Mac: outside the models folder", () => {
    expect(foundOnMac(byId("birefnet"), DIR)).toBe(true);
    expect(foundOnMac({ ...byId("birefnet"), found_at: `${DIR}/trellis-gguf` }, DIR)).toBe(false);
    expect(foundOnMac({ ...byId("birefnet"), found_at: null }, DIR)).toBe(false);
    // models_dir empty: the default download root is <settings folder>/models/<folder>
    expect(foundOnMac({ ...byId("birefnet"), found_at: "/cfg/dev.pipeline.app/models/trellis-gguf" }, null)).toBe(false);
    expect(foundOnMac({ ...byId("birefnet"), found_at: "/x/trellis-cpp/models" }, null)).toBe(true);
    expect(foundOnMac({ ...byId("birefnet"), found_at: "/h/hub/models--Qwen--Qwen-Image-2512/snapshots/25468b9" }, null)).toBe(true);
  });
  test("ready means accepted for this text and installed", () => {
    expect(isReady(byId("qwen-image-edit-2511"))).toBe(true);
    expect(isReady(byId("marigold-iid"))).toBe(false);
    expect(isReady(byId("trellis2"))).toBe(false);
  });
  test("DINOv3 has its one plain line; MIT has none", () => {
    expect(licenceLead(byId("dinov3"))).toContain("forbids military, weapons, nuclear and espionage uses");
    expect(licenceLead(byId("birefnet"))).toBeNull();
  });
});

describe("the panel's one action", () => {
  test("never the word Accept alone", () => {
    for (const m of SAMPLE_MODELS) expect(panelAction(m).label).not.toMatch(/^Accept\b/);
  });
  test("agree, check, download, resume, retry, ready", () => {
    expect(panelAction(byId("dinov3"))).toEqual({ kind: "agree", label: "Agree and download (607 MB)" });
    expect(panelAction(byId("birefnet"))).toEqual({ kind: "agree", label: "Agree and check the files on this Mac" });
    // what the core sends before the accept when the Hugging Face cache holds every file: never a download offer
    const qwen = { ...byId("qwen-image-edit-2511"), accepted: null, accept_valid: false, state: "missing" as const, size_bytes: 58_600_000_000 };
    expect(panelAction({ ...qwen, found_at: "/h/hub/models--Qwen--Qwen-Image-Edit-2511/snapshots/6f3ccc0" }).label).toBe("Agree and check the files on this Mac");
    expect(panelAction({ ...qwen, found_at: `${DIR}/qwen-image-edit-2511` }).label).toBe("Agree and check the files on this Mac");
    expect(panelAction({ ...qwen, found_at: null }).label).toBe("Agree and download (58.6 GB)");
    expect(panelAction(byId("trellis2")).kind).toBe("busy");
    expect(panelAction({ ...byId("trellis2"), state: "cancelled" }).label).toBe("Resume (9.8 GB left)");
    expect(panelAction({ ...byId("trellis2"), state: "missing", done_bytes: 0 }).label).toBe("Download (15.0 GB)");
    expect(panelAction(byId("qwen-image-2512")).kind).toBe("retry");
    expect(panelAction(byId("marigold-iid"))).toEqual({ kind: "agree", label: "Agree to the new text" });
    expect(panelAction(byId("qwen-image-edit-2511")).kind).toBe("none");
  });
});

describe("what a refused make still waits on", () => {
  test("only the needed models not ready, in the order needed", () => {
    expect(stillWaiting(SAMPLE_MODELS, SAMPLE_PICTURE_NEEDS).map((m) => m.id)).toEqual(["trellis2", "dinov3", "birefnet"]);
    expect(stillWaiting(SAMPLE_MODELS, ["qwen-image-edit-2511"])).toEqual([]);
    expect(firstSelected(SAMPLE_MODELS, SAMPLE_PICTURE_NEEDS)).toBe("trellis2");
    expect(firstSelected(SAMPLE_MODELS, [])).toBe("dinov3");
  });
  test("a model-event moves the bytes and the state", () => {
    const m = applyModelEvent(SAMPLE_MODELS, { model: "dinov3", state: "downloading", done_bytes: 100, total_bytes: 606_773_440, message: null });
    expect(m.find((x) => x.id === "dinov3")!.state).toBe("downloading");
    expect(m.find((x) => x.id === "dinov3")!.done_bytes).toBe(100);
    expect(m.find((x) => x.id === "birefnet")).toEqual(byId("birefnet"));
  });
});

const licence = (m: ModelView): LicenceText => ({ id: m.id, name: m.licence.name, url: m.licence.url, text: "SAMPLE", sha256: m.licence.sha256 });
const primaries = (h: string) => h.match(/<button[^>]*data-variant="primary"[^>]*>[^<]*/g) ?? [];

describe("Settings: one yellow button", () => {
  test("the list and an unaccepted panel show exactly one, Agree and download", () => {
    const m = byId("dinov3");
    const h = renderToStaticMarkup(
      <div>
        <TopBar setName="farm" assetName={null} onMakeWords={noop} onMakeFile={noop} needs={[{ id: "licences", text: "Model licences to review · 3 waiting" }]} onNeed={noop} onSettings={noop} settingsOpen />
        <ModelList models={SAMPLE_MODELS} selected="dinov3" onSelect={noop} need={SAMPLE_PICTURE_NEEDS} modelsDir={DIR} />
        <LicencePanel model={m} licence={licence(m)} onAgree={noop} onInstall={noop} onCancel={noop} />
      </div>,
    );
    const p = primaries(h);
    expect(p.length).toBe(1);
    expect(p[0]).toContain("Agree and download (607 MB)");
    expect(h).toContain("Meta&#x27;s licence. It allows commercial use.");
    expect(h).toContain('aria-label="Models"');
  });
  test("no Agree can be pressed before the text is shown", () => {
    const m = byId("dinov3");
    const h = renderToStaticMarkup(<LicencePanel model={m} licence={null} onAgree={noop} onInstall={noop} onCancel={noop} />);
    expect(h).toMatch(/<button[^>]*data-variant="primary"[^>]*disabled/);
    expect(h).toContain("Reading the licence text");
  });
  test("downloading: a bar, the bytes and a plain Cancel, no yellow button", () => {
    const m = byId("trellis2");
    const h = renderToStaticMarkup(<LicencePanel model={m} licence={licence(m)} onAgree={noop} onInstall={noop} onCancel={noop} />);
    expect(primaries(h).length).toBe(0);
    expect(h).toContain("5.2 GB of 15.0 GB");
    expect(h).toContain('role="progressbar"');
    expect(h).toContain(">Cancel<");
  });
  test("failed: the message and a plain Try again", () => {
    const m = byId("qwen-image-2512");
    const h = renderToStaticMarkup(<LicencePanel model={m} licence={licence(m)} onAgree={noop} onInstall={noop} onCancel={noop} />);
    expect(primaries(h).length).toBe(0);
    expect(h).toContain("did not match (sha256)");
    expect(h).toContain(">Try again<");
  });
});

describe("generating state", () => {
  test("the sheet shows with the loader under it and Redraw beside it; the tile is no longer an image", () => {
    const h = renderToStaticMarkup(
      <TwinView
        before={{ role: "before", label: "Version 1", glb: null }}
        now={{ role: "now", label: "Version 2", glb: null, content: <SheetTile value={64} doing="Drawing four views" sheet={sampleSheet(64)} onRedraw={noop} noteReady /> }}
        light={72}
        turn={0}
        shade={{ look: "colour", wire: false, normals: false }}
      />,
    );
    expect(h).toContain("The drawn four-view sheet");
    expect(h).toContain("Drawing four views");
    expect(h).toContain("Redraw with this note");
    expect(h).toContain('aria-valuenow="64"');
    expect(h.match(/role="img"/g)?.length).toBe(1);
  });
  test("Redraw waits for a note", () => {
    const h = renderToStaticMarkup(<SheetTile value={12} doing="Building the source mesh" onRedraw={noop} />);
    expect(h).toMatch(/<button[^>]*disabled[^>]*>Redraw with this note/);
    expect(h).toContain("Type what to change in the note below");
  });
  test("no yellow button in the tile: Accept stays the only one", () => {
    const h = renderToStaticMarkup(
      <div>
        <SheetTile value={64} doing="Drawing four views" sheet={sampleSheet(64)} onRedraw={noop} noteReady />
        <DecisionBar now={2} nowState="running" nowAccepted={false} next={3} note="beak too long" onNoteChange={noop} pins={[]} onPinsChange={noop} pinNow={() => ({ light_deg: 0, turn_deg: 0, label: "" })} onMake={noop} onAccept={noop} makeRunning engineFilesAt={null} />
      </div>,
    );
    expect(primaries(h).length).toBe(1);
  });
});

describe("who said it (why.by)", () => {
  test("an agent's note says the agent's name, Stephen's says You", () => {
    expect(noteLine(SAMPLE_AGENT_VERSION)).toBe("Pipeline Lead said: Turn metal off, it reads as chrome");
    expect(whyText(SAMPLE_AGENT_VERSION)).toBe("Settings: metallic source to 0, the generator paints metal everywhere");
    expect(whyText({ ...SAMPLE_AGENT_VERSION, settings_change: [] })).toBe("Pipeline Lead said: Turn metal off, it reads as chrome");
    // a change with no note names its agent in the row, and a seed is an identifier, not an amount
    const seed = { ...SAMPLE_AGENT_VERSION, note: null, settings_change: [{ path: "seed", from: 661518944, to: 4242, reason: "another draw" }] };
    expect(whyText(seed)).toBe("Settings, by Pipeline Lead: seed 661518944 to 4242, another draw");
    expect(whyText({ ...seed, why: { ...seed.why, by: "you" } })).toBe("Settings: seed 661518944 to 4242, another draw");
    expect(whyText({ ...seed, settings_change: [{ path: "gen_faces", from: 190000, to: 150000, reason: "lighter" }] })).toContain("gen_faces 190,000 to 150,000");
    expect(noteLine(SAMPLE_VERSIONS[1]!)).toBe("You said: tail tip missing");
    const h = renderToStaticMarkup(<VersionsColumn versions={[...SAMPLE_VERSIONS, SAMPLE_AGENT_VERSION]} before={5} now={6} onBeforeChange={noop} checks={null} />);
    expect(h).toContain("Pipeline Lead said: Turn metal off");
    expect(h).not.toContain("You said: Turn metal off");
  });
});

describe("Make field and sheets", () => {
  test("pictures the generator reads start a make; others are refused in words", () => {
    expect(dropKind("hen.PNG")).toBe("picture");
    expect(dropKind("hen.webp")).toBe("picture");
    expect(dropKind("hen.heic")).toBe("other-picture");
    expect(dropKind("hen.gif")).toBe("other-picture");
  });
  test("a sheet's checks in words", () => {
    expect(flawWords("small:right")).toBe("right view is too small in its panel");
    expect(flawWords("side")).toBe("the left and right views do not match");
    expect(sheetLines({ flaws: [], left_out: [], not_checked: ["facing", "likeness"], consistent: true })).toEqual(["four views agree", "not checked: facing, likeness"]);
    // the shape stages/concept/run.py writes: a left-out view keeps its record and its own list of flaws
    const back = { id: "back", file: "views/back.png", azimuth: 180, cell: [0, 574, 522, 1152], bbox: [0, 0, 0, 0], fill: 0, area: 0, flaws: ["empty:back"] };
    expect(sheetLines({ views: [{ id: "front" }], flaws: ["empty:back", "colour"], left_out: [back], mirrored: null, notes: [], consistent: false })).toEqual([
      "left out back: back view is empty",
      "the views' colours disagree",
    ]);
    // the proof's first hen: both side views drawn facing one way
    expect(
      sheetLines({ views: [{ id: "front" }, { id: "right" }, { id: "back" }, { id: "left", mirrored_from: "right" }], left_out: [], mirrored: "left", flaws: ["side"], notes: ["shadow"], not_checked: ["facing", "likeness"], consistent: false }),
    ).toEqual(["the left and right views do not match", "left view is the right one mirrored", "note: a shadow under the subject", "not checked: facing, likeness"]);
    expect(sheetLines(null)).toEqual([]);
  });
});
