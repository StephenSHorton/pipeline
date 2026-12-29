// The agreements screen (decisions.md D29), Settings, Models and the generating state (docs/generator.md 9.2 to 9.4):
// words, the panel's one action, the one
// yellow button on Settings, the sheet tile, and the versions column's "said by" fix.
import { describe, expect, test } from "bun:test";
import { renderToStaticMarkup } from "react-dom/server";
import type { HardwareReport, LicenceText, ModelView } from "../api/contract";
import { SAMPLE_DUE, SAMPLE_HARDWARE, SAMPLE_MODELS, SAMPLE_MODELS_DIR, SAMPLE_PICTURE_NEEDS, sampleSheet } from "../api/samples";
import { Agreements, AgreementsProblem } from "./agreements/Agreements";
import { DecisionBar } from "./decision-bar/DecisionBar";
import { isWrapped, LicenceBody, licenceLines } from "./licence-panel/LicenceBody";
import { LicencePanel } from "./licence-panel/LicencePanel";
import { ModelList } from "./model-list/ModelList";
import { acceptRefusal, agreementRows, applyModelEvent, bytes, dueSays, filesText, firstSelected, foundOnMac, isReady, licenceLead, limitsLine, modelName, modelWhat, panelAction, percent, progressBytes, rowFiles, settingsIntro, shortPath, stateText, stillWaiting, waitsBehind } from "./models/models";
import { MakingTile } from "./sheet-tile/SheetTile";
import { agreementsLine } from "./this-mac/mac";
import { TopBar } from "./top-bar/TopBar";
import { TwinView } from "./twin-view/TwinView";
import { dropKind, flawWords, sheetLines } from "./words";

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
    expect(stateText(byId("dinov3"), DIR)).toBe("Not downloaded");
    expect(stateText(byId("birefnet"), DIR)).toBe("Not checked yet");
    expect(stateText({ ...byId("dinov3"), accept_valid: false }, DIR)).toBe("Licence not accepted");
    expect(stateText(byId("trellis2"), DIR)).toBe("Downloading 5.2 GB of 15.0 GB");
    expect(stateText({ ...byId("birefnet"), state: "checking", done_bytes: 362_000_000 }, DIR)).toBe("Checking 41%");
    expect(stateText(byId("qwen-image-edit-2511"), DIR)).toBe("Ready · found on this Mac");
    expect(stateText({ ...byId("qwen-image-edit-2511"), found_at: `${DIR}/qwen-image-edit-2511` }, DIR)).toBe("Ready");
    expect(stateText(byId("qwen-image-2512"), DIR)).toBe("Failed: the downloaded file did not match (sha256); try again");
    expect(stateText(byId("marigold-iid"), DIR)).toBe("Stopped at 1.1 GB of 3.5 GB");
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
    expect(isReady({ ...byId("qwen-image-edit-2511"), accept_valid: false })).toBe(false);
    expect(isReady(byId("trellis2"))).toBe(false);
  });
  test("every licence is summed up in plain words; DINOv3's and Marigold's say what they forbid", () => {
    for (const m of SAMPLE_MODELS) expect(licenceLead(m)!.length).toBeGreaterThan(40);
    expect(licenceLead(byId("dinov3"))).toContain("forbids military, weapons, nuclear and espionage uses");
    expect(licenceLead(byId("marigold-iid"))).toContain("no medical advice");
    expect(licenceLead({ id: "not-in-the-list" })).toBeNull();
  });
  test("no builder's words: every model of the registry has a plain name and purpose", async () => {
    const reg = (await Bun.file(new URL("../../../stages/models.json", import.meta.url)).json()) as { models: { id: string; name: string; for: string }[] };
    for (const m of reg.models) {
      expect(licenceLead(m)).not.toBeNull();
      expect(`${modelName(m)} ${modelWhat(m)}`).not.toMatch(/Generate|Concept|Delight|D\d\d|flows|LoRA|encoder/);
    }
  });
  test("what is on this Mac and what would download", () => {
    expect(rowFiles(byId("dinov3"))).toBe("607 MB to download");
    expect(rowFiles(byId("birefnet"))).toBe("already on this Mac");
    expect(rowFiles(byId("trellis2"))).toBeNull();
    expect(filesText(byId("dinov3"), DIR)).toBe("not on this Mac yet");
    expect(filesText(byId("birefnet"), DIR)).toBe("already on this Mac, not checked yet");
    const home = ["", "Users", "x"].join("/");
    expect(shortPath(`${home}/.cache/huggingface/hub/models--Qwen--Qwen-Image-2512/snapshots/25468b98e3276ca6700de15c6628e51b7de54a26`)).toBe("~/.cache/huggingface/hub/models--Qwen--Qwen-Image-2512");
    expect(shortPath("/sample/marigold")).toBe("/sample/marigold");
  });
  test("what comes next: the line, and the words over the screen", () => {
    const need = SAMPLE_PICTURE_NEEDS;
    const queued = { ...byId("birefnet"), state: "checking" as const, done_bytes: 0 };
    expect(waitsBehind(queued, SAMPLE_MODELS)?.id).toBe("trellis2");
    expect(waitsBehind({ ...queued, done_bytes: 5 }, SAMPLE_MODELS)).toBeNull();
    expect(waitsBehind(queued, [queued])).toBeNull();
    expect(settingsIntro(SAMPLE_MODELS, [])).toContain("under the licences you accepted");
    expect(settingsIntro(SAMPLE_MODELS, need)).toContain("Your make needs 4 models on this Mac, and 3 are not ready");
    expect(settingsIntro(SAMPLE_MODELS, ["dinov3"])).toContain("Your make needs a model on this Mac, and 1 is not ready");
    expect(settingsIntro(SAMPLE_MODELS, ["trellis2"])).toContain("getting the files ready");
    expect(settingsIntro(SAMPLE_MODELS, ["qwen-image-edit-2511"])).toContain("is ready");
  });
  test("the licence text is laid out, never changed", async () => {
    const dir = new URL("../../../licences/", import.meta.url);
    for (const f of ["dinov3.txt", "mit-trellis2.txt", "mit-birefnet.txt", "apache-2.0.txt", "openrail-plus-plus-m.txt"]) {
      const text = await Bun.file(new URL(f, dir)).text();
      const shown = licenceLines(text).map((l) => l.runs.map((r) => r.text).join("")).join("\n");
      expect(isWrapped(text)).toBe(/^(mit|apache)/.test(f));
      // only the Markdown marks themselves are gone, and only DINOv3's text has any
      if (f === "dinov3.txt") expect(shown.replaceAll("#", "").replaceAll("*", "").replaceAll(" ", "")).toBe(text.replace(/<\/?ins>/g, "").replaceAll("#", "").replaceAll("*", "").replaceAll(" ", ""));
      else expect(shown).toBe(text);
    }
    const h = renderToStaticMarkup(<LicenceBody text={`# Title\n\n**“Agreement”** means ${"the terms ".repeat(20)}\n\na. <ins>Grant of Rights</ins>.`} />);
    expect(h).toContain("a. <u>Grant of Rights</u>.");
    expect(h).toContain("<strong>“Agreement”</strong> means");
    expect(h).not.toContain("**");
  });
});

describe("the panel's one action", () => {
  test("check, download, resume, retry, ready; accepting is never here", () => {
    expect(panelAction(byId("dinov3"))).toEqual({ kind: "install", label: "Download (607 MB)" });
    expect(panelAction(byId("birefnet"))).toEqual({ kind: "install", label: "Check the files on this Mac" });
    expect(panelAction({ ...byId("dinov3"), accept_valid: false })).toEqual({ kind: "none", label: "Licence not accepted" });
    // what the core sends when the Hugging Face cache holds every file: never a download offer
    const qwen = { ...byId("qwen-image-edit-2511"), state: "missing" as const, size_bytes: 58_600_000_000 };
    expect(panelAction({ ...qwen, found_at: "/h/hub/models--Qwen--Qwen-Image-Edit-2511/snapshots/6f3ccc0" }).label).toBe("Check the files on this Mac");
    expect(panelAction({ ...qwen, found_at: null }).label).toBe("Download (58.6 GB)");
    expect(panelAction(byId("trellis2")).kind).toBe("busy");
    expect(panelAction({ ...byId("trellis2"), state: "cancelled" }).label).toBe("Resume (9.8 GB left)");
    expect(panelAction({ ...byId("trellis2"), state: "missing", done_bytes: 0 }).label).toBe("Download (15.0 GB)");
    expect(panelAction(byId("qwen-image-2512")).kind).toBe("retry");
    expect(panelAction(byId("marigold-iid")).label).toBe("Resume (2.4 GB left)");
    expect(panelAction(byId("qwen-image-edit-2511")).kind).toBe("none");
  });
});

describe("what a refused make still waits on", () => {
  test("only the needed models not ready, in the order needed", () => {
    expect(stillWaiting(SAMPLE_MODELS, SAMPLE_PICTURE_NEEDS).map((m) => m.id)).toEqual(["trellis2", "dinov3", "birefnet"]);
    expect(stillWaiting(SAMPLE_MODELS, ["qwen-image-edit-2511"])).toEqual([]);
    expect(firstSelected(SAMPLE_MODELS, SAMPLE_PICTURE_NEEDS)).toBe("trellis2");
    expect(firstSelected(SAMPLE_MODELS, [])).toBe("dinov3");
    expect(firstSelected([byId("qwen-image-edit-2511"), byId("birefnet")], [])).toBe("birefnet");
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
  test("the list and a panel not downloaded yet show exactly one, Download", () => {
    const m = byId("dinov3");
    const h = renderToStaticMarkup(
      <div>
        <TopBar make={{ words: "", onWordsChange: noop, file: null, onRemoveFile: noop, onPick: noop, size: 512, onSizeChange: noop, four: false, onFourChange: noop, onMake: noop }} set={{ name: "farm", path: "/sets/app/farm", sets: [], onGo: noop, onNew: noop, onFolder: noop }} assetName={null} needs={[]} onNeed={noop} onSettings={noop} settingsOpen />
        <ModelList models={SAMPLE_MODELS} selected="dinov3" onSelect={noop} need={SAMPLE_PICTURE_NEEDS} modelsDir={DIR} />
        <LicencePanel model={m} licence={licence(m)} onInstall={noop} onCancel={noop} />
      </div>,
    );
    const p = primaries(h);
    expect(p.length).toBe(1);
    expect(p[0]).toContain("Download (607 MB)");
    expect(h).toContain("Meta&#x27;s licence. It allows commercial use.");
    expect(h).toContain('aria-label="Models"');
  });
  test("downloading: a bar, the bytes and a plain Cancel, no yellow button", () => {
    const m = byId("trellis2");
    const h = renderToStaticMarkup(<LicencePanel model={m} licence={licence(m)} onInstall={noop} onCancel={noop} />);
    expect(primaries(h).length).toBe(0);
    expect(h).toContain("5.2 GB of 15.0 GB");
    expect(h).toContain('role="progressbar"');
    expect(h).toContain(">Cancel<");
  });
  test("failed: the message and a plain Try again", () => {
    const m = byId("qwen-image-2512");
    const h = renderToStaticMarkup(<LicencePanel model={m} licence={licence(m)} onInstall={noop} onCancel={noop} />);
    expect(primaries(h).length).toBe(0);
    expect(h).toContain("did not match (sha256)");
    expect(h).toContain(">Try again<");
  });
});

describe("the agreements screen (D29)", () => {
  const read = () => new Promise<LicenceText>(noop);
  const show = (due = SAMPLE_DUE) => renderToStaticMarkup(<Agreements due={due} readLicence={read} onAccept={async () => null} />);
  test("one yellow Accept all, a link per licence text, no checkbox", () => {
    const h = show();
    expect(primaries(h)).toHaveLength(1);
    expect(primaries(h)[0]).toEndWith(">Accept all");
    // six models, five texts: the two Qwen drawers share one
    expect(h.match(/<li>/g)).toHaveLength(5);
    expect(h.match(/agr-link/g)).toHaveLength(5);
    for (const m of SAMPLE_DUE.models) expect(h).toContain(modelName(m));
    expect(h).not.toContain('type="checkbox"');
    expect(h).not.toContain("SAMPLE PARAGRAPH");
  });
  test("models under one text share a row, in the registry's order", async () => {
    const reg = (await Bun.file(new URL("../../../stages/models.json", import.meta.url)).json()) as { models: typeof SAMPLE_DUE.models };
    expect(agreementRows(reg.models).map((r) => r.map((m) => m.id))).toEqual([["trellis2"], ["dinov3"], ["birefnet"], ["qwen-image-2512", "qwen-image-edit-2511"], ["marigold-iid"]]);
    expect(limitsLine(reg.models)).toBe("The DINOv3 and Marigold licences limit what the models may be used for.");
  });
  test("the line on limits names who limits, or is not there", () => {
    expect(limitsLine([byId("dinov3")])).toBe("The DINOv3 licence limits what the model may be used for.");
    expect(limitsLine([byId("birefnet")])).toBeNull();
    expect(limitsLine([{ id: "brand-new", name: "Brand New" }])).toContain("Brand New");
  });
  test("later, only what is new is listed, and it says so", () => {
    const h = show({ models: SAMPLE_DUE.models.filter((m) => m.id === "dinov3"), again: true });
    expect(h.match(/<li>/g)).toHaveLength(1);
    expect(h).toContain(dueSays(true));
    expect(dueSays(true)).not.toBe(dueSays(false));
  });
  test("an accept that did not go through: plain words first, and what to press", () => {
    const one = { models: SAMPLE_DUE.models.slice(1, 2), again: true };
    const tool = "licences-accepted.json: Permission denied (os error 13)";
    const save = acceptRefusal(one, { ...one }, tool);
    expect(save.text).toMatch(/could not save.*nothing was accepted\. Press Accept all to try again\.$/);
    expect(save.text).not.toContain("os error");
    expect(save.detail).toBe(tool);
    // another list came back: say so, and to press again; a changed text counts, with the same models
    const m = one.models[0]!;
    const changed = { again: true, models: [{ ...m, licence: { ...m.licence, sha256: "1".repeat(64) } }] };
    for (const now of [SAMPLE_DUE, changed]) expect(acceptRefusal(one, now, tool)).toEqual({ text: expect.stringMatching(/new list: press Accept all again\.$/), detail: null });
    const h = renderToStaticMarkup(<Agreements due={one} readLicence={read} onAccept={async () => null} error={save} />);
    expect(h.indexOf(save.text)).toBeLessThan(h.indexOf("Details"));
  });
  describe("this Mac, one line over Accept all (D32)", () => {
    const H = SAMPLE_HARDWARE as Record<keyof typeof SAMPLE_HARDWARE, HardwareReport>;
    const on = (r: HardwareReport | null) => renderToStaticMarkup(<Agreements due={SAMPLE_DUE} readLicence={read} onAccept={async () => null} mac={agreementsLine(r)} />);
    const accept = (h: string) => {
      // warns only: still the one yellow Accept all, and it can be pressed
      expect(primaries(h)).toHaveLength(1);
      expect(primaries(h)[0]).toEndWith(">Accept all");
      expect(primaries(h)[0]).not.toContain("disabled");
    };
    const lines = (h: string) => [...h.matchAll(/<p class="mfit-say"( data-fails="true")?>.*?<\/span>(.*?)<\/p>/g)].map((m) => ({ fails: !!m[1], say: m[2] }));
    test("16 GB: the banner's first warning word for word, the warn colour, before Accept all", () => {
      const h = on(H.M1_16);
      expect(lines(h)).toEqual([{ fails: false, say: H.M1_16.warnings[0]!.say }]);
      expect(h.indexOf("mfit-say")).toBeLessThan(h.indexOf("Accept all"));
      accept(h);
    });
    test("Intel: red, it will not work at all", () => {
      const h = on(H.INTEL);
      expect(lines(h)).toEqual([{ fails: true, say: H.INTEL.warnings[0]!.say }]);
      accept(h);
    });
    test("only the first of several, as the banner", () => {
      expect(H.MANY.warnings.length).toBeGreaterThan(1);
      expect(lines(on(H.MANY))).toEqual([{ fails: H.MANY.warnings[0]!.fails, say: H.MANY.warnings[0]!.say }]);
    });
    test("nothing to warn about, or this Mac not read: no line", () => {
      for (const r of [H.MAC_64, H.MAC_128, null]) {
        const h = on(r);
        expect(h).not.toContain("mfit");
        accept(h);
      }
    });
    test("a banner closed in the app does not hide it here", () => {
      expect(agreementsLine({ ...H.M1_16, dismissed: true })).toEqual({ say: H.M1_16.warnings[0]!.say, fails: false });
    });
  });
  test("a registry that cannot be read: the reason and Try again", () => {
    const h = renderToStaticMarkup(<AgreementsProblem why="stages/models.json: broken" onRetry={noop} />);
    expect(h).toContain("stages/models.json: broken");
    expect(h).toContain(">Try again<");
    expect(primaries(h)).toHaveLength(0);
  });
});

describe("generating state", () => {
  test("the sheet shows with what is happening under it and Redraw beside it; the tile is no longer an image", () => {
    const h = renderToStaticMarkup(
      <TwinView
        before={{ role: "before", label: "Version 1", glb: null }}
        now={{ role: "now", label: "Version 2", glb: null, content: <MakingTile doing="Drawing four views" sheet={sampleSheet(64)} redraw={{ onRedraw: noop, ready: true }} /> }}
        light={72}
        turn={0}
        shade={{ look: "colour", wire: false, normals: false }}
      />,
    );
    expect(h).toContain("The drawing: front, right, back and left views");
    expect(h).toContain("Drawing four views");
    expect(h).toContain("Redraw with this note");
    // how far the make is, is the step line's one bar
    expect(h).not.toContain("aria-valuenow");
    expect(h.match(/role="img"/g)?.length).toBe(1);
  });
  test("Redraw waits for a note", () => {
    const h = renderToStaticMarkup(<MakingTile doing="Building it in 3D" redraw={{ onRedraw: noop, ready: false }} />);
    expect(h).toMatch(/<button[^>]*aria-disabled[^>]*>Redraw with this note/);
    expect(h).toContain("Type what to change in the note below");
  });
  test("no yellow button in the tile: Accept stays the only one", () => {
    const h = renderToStaticMarkup(
      <div>
        <MakingTile doing="Drawing four views" sheet={sampleSheet(64)} redraw={{ onRedraw: noop, ready: true }} />
        <DecisionBar size={512} picked={null} onPick={noop} now={2} nowState="running" nowAccepted={false} next={3} note="beak too long" onNoteChange={noop} pins={[]} onPinsChange={noop} pinNow={() => ({ light_deg: 0, turn_deg: 0, label: "" })} onMake={noop} onAccept={noop} onUndoAccept={noop} running="Hen" files={null} />
      </div>,
    );
    expect(primaries(h).length).toBe(1);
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
    // a subject over its panel's edge (D71)
    expect(sheetLines({ flaws: ["cut:right", "touch:left"], notes: ["crossed"], consistent: false })).toEqual([
      "right view is cut off at the edge of its picture",
      "left view runs into the view beside it",
      "note: a view reached over the line to the next one: each was cut out whole",
    ]);
    expect(sheetLines({ flaws: [], left_out: [], not_checked: ["facing", "likeness"], consistent: true })).toEqual(["four views agree", "not checked: which way it faces, likeness to the picture"]);
    // a creature's sides may be three-quarter views: "agree" only when their angles were measured (D63)
    expect(sheetLines({ kind: "quadruped", angles: { right: 3, left: -5 }, flaws: [], consistent: true })).toEqual(["four views agree"]);
    expect(sheetLines({ kind: "quadruped", flaws: [], not_checked: ["facing"], consistent: true })).toEqual(["four views match each other", "not checked: which way it faces, whether the sides are seen straight on"]);
    expect(sheetLines({ kind: "figure", angles: { right: 0, left: 2 }, flaws: [], not_checked: ["opposite"], consistent: true })).toEqual(["the four drawings look like one subject", "not checked: whether the two sides face opposite ways"]);
    expect(sheetLines({ kind: "figure", angles: { right: 0, left: 2 }, flaws: [], not_checked: ["placed"], consistent: true })).toEqual(["four views match each other", "not checked: whether each side faces its own way"]);
    expect(sheetLines({ kind: "figure", angles: { right: 0, left: 2 }, flaws: ["swapped"], consistent: false })).toEqual(["the left and right views were drawn in each other's place, and are swapped back"]);
    expect(sheetLines({ kind: "quadruped", angles: { right: 45, left: 3 }, flaws: ["angle:right"], consistent: false })).toEqual(["right view is drawn at an angle, not straight from the side"]);
    // the shape stages/concept/run.py writes: a left-out view keeps its record and its own list of flaws
    const back = { id: "back", file: "views/back.png", azimuth: 180, cell: [0, 574, 522, 1152], bbox: [0, 0, 0, 0], fill: 0, area: 0, flaws: ["empty:back"] };
    expect(sheetLines({ views: [{ id: "front" }], flaws: ["empty:back", "colour"], left_out: [back], mirrored: null, notes: [], consistent: false })).toEqual([
      "left out back: back view is empty",
      "the views' colours disagree",
    ]);
    // the proof's first hen: both side views drawn facing one way
    expect(
      sheetLines({ views: [{ id: "front" }, { id: "right" }, { id: "back" }, { id: "left", mirrored_from: "right" }], left_out: [], mirrored: "left", flaws: ["side"], notes: ["shadow"], not_checked: ["facing", "likeness"], consistent: false }),
    ).toEqual(["the left and right views do not match", "left view is the right one mirrored", "note: a shadow under the subject", "not checked: which way it faces, likeness to the picture"]);
    // both faced left: the left one fits the front and back views and is kept
    expect(sheetLines({ left_out: [], mirrored: "right", sides_face: "left", flaws: ["side"], consistent: false })).toEqual(["the left and right views do not match", "right view is the left one mirrored"]);
    expect(sheetLines({ left_out: [], mirrored: "left", sides_face: null, flaws: ["side"], consistent: false })[1]).toBe("left view is the right one mirrored, a guess: look which way the sides face");
    expect(sheetLines({ left_out: [], mirrored: "right", turned: "right", sides_face: null, flaws: ["side"], consistent: false })[1]).toBe("right view was drawn facing the wrong way: used as the left view, and mirrored");
    expect(sheetLines({ left_out: [{ id: "right", flaws: ["repeat:right"] }], flaws: ["repeat:right"], consistent: false })).toEqual(["left out right: right view shows the back or front again, not the side"]);
    expect(sheetLines(null)).toEqual([]);
  });
});
