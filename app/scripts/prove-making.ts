// Proves what happens while something is made (docs/decisions.md D30, changes 4, 5 and 8) end to end in headless Chrome
// against the dev bridge, on new SCRATCH settings: the long first make with its drawing and its one bar, a flat shape and
// Try again, a note while nobody can read it and then one being read, the line of makes, Stop, Redraw, and the app killed
// and opened again.
//
//   bun scripts/prove-making.ts BRIDGE VERSION_DIR SCRATCH_DIR OUT_DIR PORT [--window 1440x900]
//
// VERSION_DIR: a finished version of a generated asset (takes/<n>/). Its drawing, cut and model are copied into the scratch
// folder and stand in for what a make gives: no model runs here, nothing is downloaded, and VERSION_DIR is only read.
// SCRATCH_DIR must not exist yet. It starts its own bridge (PORT), Vite (PORT + 1) and download server (PORT + 2).
import { createHash } from "node:crypto";
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { basename, dirname, join, resolve } from "node:path";
import puppeteer from "puppeteer-core";

const [bridgeBin, versionArg, scratchArg, out, portArg] = process.argv.slice(2);
const at = process.argv.indexOf("--window");
const [width, height] = (at >= 0 ? process.argv[at + 1]! : "1440x900").split("x").map(Number) as [number, number];
if (!bridgeBin || !versionArg || !scratchArg || !out || !portArg || existsSync(scratchArg)) {
  console.error("usage: bun scripts/prove-making.ts BRIDGE VERSION_DIR NEW_SCRATCH_DIR OUT_DIR PORT [--window WxH]");
  process.exit(2);
}
const version = resolve(versionArg);
const scratch = resolve(scratchArg);
const port = Number(portArg);
let code = 0;
const must = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) code = 1;
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

// ---- a scratch checkout, as in prove-start.ts, and a make-asset that plays a make back, step by step ----
const repo = resolve(import.meta.dir, "../..");
const checkout = join(scratch, "checkout");
const cfg = join(scratch, "cfg");
const ctl = join(scratch, "ctl");
const gives = join(scratch, "gives");
const home = join(scratch, "home");
for (const d of [join(checkout, "bin"), cfg, ctl, gives, home, out]) mkdirSync(d, { recursive: true });
for (const d of ["stages/flow.json", "stages/models.json", "licences"]) cpSync(join(repo, d), join(checkout, d), { recursive: true });
const stem = basename(dirname(dirname(version)));
cpSync(join(version, "concept/sheet.png"), join(gives, "sheet.png"));
cpSync(join(version, "cut.glb"), join(gives, "cut.glb"));
cpSync(join(version, `${stem}.glb`), join(gives, "model.glb"));
const regFile = join(checkout, "stages/models.json");
const reg = JSON.parse(readFileSync(regFile, "utf8")) as { models: { files: { path: string; size: number; sha256: string }[] }[] };
const sha = (s: string) => createHash("sha256").update(s).digest("hex");
for (const m of reg.models) m.files = m.files.slice(0, 1).map((f) => ({ ...f, size: f.path.length, sha256: sha(f.path) }));
writeFileSync(regFile, JSON.stringify(reg, null, 2));
// `ctl/hold` names the step to stay in; `ctl/flat` makes the shape come out flat. "start" and "end" lines in ctl/log show
// that no two ran at once.
writeFileSync(
  join(checkout, "bin/make-asset"),
  `#!/bin/sh
asset=$1; while [ $# -gt 0 ]; do case $1 in --out) out=$2;; --reuse-from) base=$2;; esac; shift; done
name=$(basename "$asset"); ctl="${ctl}"; gives="${gives}"
echo "start $name $(basename "$out")" >> "$ctl/log"; trap 'echo "end $name $(basename "$out")" >> "$ctl/log"' EXIT; trap 'exit 143' TERM
at() { echo "+ py $1"; while [ "$(cat "$ctl/hold" 2>/dev/null)" = "$2" ]; do sleep 0.05; done; sleep 0.1; }
says() { echo "@progress {\\"step\\": \\"$1\\", \\"done\\": $2, \\"what\\": \\"x\\"\${3:-}}"; }
mkdir -p "$out/concept" "$out/maps"
at "stages/concept/run.py" none; says concept 0.5; at "x" drawing
cp "$gives/sheet.png" "$out/concept/sheet.png"; echo '{"views": []}' > "$out/concept/concept.json"; says concept 1 ', "image": "concept/sheet.png"'
at "stages/generate/run.py" none; says generate 0.1; at "x" early; says generate 0.6; at "x" generate
at "stages/generate/source.py" none
[ -e "$ctl/flat" ] && { echo "  ok    [source] faces: 120,000"; echo "  FAIL  [source] flat card: thinnest side 0.094 of the longest, and 0.12 of the height where the drawing has 0.88 (limit 0.02; setting flat_ratio, null turns it off)"; exit 1; }
at "stages/bake/match.py" none
echo "+ sculta reduce --in x"; cp "$gives/cut.glb" "$out/cut.glb"; echo '{}' > "$out/maps/reduce.json"
echo "+ sculta unwrap --in x"; at "x" unwrap
[ -e "$ctl/mirrored" ] && { echo "ERR: unwrap: the layout failed its own check: 31 charts are mirrored" >&2; echo "step failed (1): sculta unwrap" >&2; exit 1; }
echo "+ sculta bake --low x"; at "x" bake
cp "$gives/model.glb" "$out/$name.glb"; echo "  ok    stand-in"
`,
);
for (const f of ["trellis-cli", "python"]) writeFileSync(join(scratch, f), "");
const settings = join(cfg, "settings.json");
const base0 = { pipeline: checkout, py: "/bin/sh", trellis_cli: join(scratch, "trellis-cli"), concept_py: join(scratch, "python") };
writeFileSync(settings, JSON.stringify(base0));
const hold = (step: string | null) => writeFileSync(join(ctl, "hold"), step ?? "");
const flag = (name: string, on: boolean) => (on ? writeFileSync(join(ctl, name), "") : rmSync(join(ctl, name), { force: true }));

const hf = Bun.serve({ port: port + 2, hostname: "127.0.0.1", fetch: (r) => new Response(decodeURIComponent(new URL(r.url).pathname).split("/resolve/")[1]!.split("/").slice(1).join("/")) });
// its own home and a short PATH: no Claude Code is on this pretend Mac
const startBridge = () =>
  Bun.spawn([resolve(bridgeBin), "--port", String(port), "--settings", settings, "--allow-accept"], {
    env: { PATH: "/usr/bin:/bin", HOME: home, PIPELINE_HF_BASE: `http://127.0.0.1:${port + 2}`, HF_HOME: join(scratch, "hf") },
    stdout: "ignore",
    stderr: Bun.file(join(scratch, "bridge.log")),
  });
let bridge = startBridge();
const vite = Bun.spawn(["bun", "node_modules/vite/bin/vite.js", "--port", String(port + 1), "--host", "127.0.0.1"], {
  cwd: resolve(import.meta.dir, ".."),
  env: { ...process.env, PIPELINE_BRIDGE: String(port) },
  stdout: "ignore",
  stderr: Bun.file(join(scratch, "vite.log")),
});
const base = `http://127.0.0.1:${port + 1}`;
const call = async (cmd: string, args: object = {}) => (await fetch(`${base}/api/${cmd}`, { method: "POST", body: JSON.stringify(args) })).json();
const up = async () => {
  for (let i = 0; i < 100 && !(await fetch(`${base}/api/making`, { method: "POST", body: "{}" }).then((r) => r.ok, () => false)); i++) await wait(100);
};
await up();

const browser = await puppeteer.launch({
  executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width, height, deviceScaleFactor: 1 },
});
try {
  const page = await browser.newPage();
  page.on("pageerror", (e) => must(false, `page error: ${e}`));
  const text = (sel: string) => page.$eval(sel, (e) => (e as HTMLElement).innerText.replace(/\s+/g, " ").trim()).catch(() => "");
  const says = (sel: string, words: string) => page.waitForFunction((s, w) => [...document.querySelectorAll<HTMLElement>(s)].some((e) => e.innerText.replace(/\s+/g, " ").includes(w)), { timeout: 60_000 }, sel, words);
  const press = (words: string, inside = "body") =>
    page.evaluate((w, s) => {
      const b = [...document.querySelectorAll<HTMLElement>(`${s} button`)].find((e) => e.innerText.trim() === w && e.checkVisibility());
      if (!b) throw new Error(`no button "${w}" in ${s}`);
      b.click();
    }, words, inside);
  const shot = async (name: string) => {
    const path = join(out, `${name}-${width}.png`);
    await wait(500);
    await page.screenshot({ path: path as `${string}.png` });
    const c = await page.evaluate(() => ({
      over: document.documentElement.scrollWidth > innerWidth || document.documentElement.scrollHeight > innerHeight,
      cut: [...document.querySelectorAll<HTMLElement>(".stl-steps, .stl-say, .trb-say, .trb-hint, .tpb-needs, .mkl, .tpb-go, .btn")].filter((e) => e.checkVisibility() && (e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().right > innerWidth)).map((e) => e.className),
      yellow: [...document.querySelectorAll("button")].filter((b) => b.checkVisibility({ visibilityProperty: true }) && (getComputedStyle(b).backgroundImage + getComputedStyle(b).backgroundColor).includes("228, 240, 74")).map((b) => b.textContent),
    }));
    must(!c.over && !c.cut.length && c.yellow.length <= 1, `shot ${path}: ${c.over ? "OVERFLOW" : "fits"}${c.cut.length ? `, cut off: ${c.cut.join(", ")}` : ""}, yellow: ${c.yellow.join(", ") || "none"}`);
  };
  const bar = () => page.$eval(".stl [role=progressbar]", (e) => Number(e.getAttribute("aria-valuenow"))).catch(() => -1);
  const titles = () => page.$$eval(".twv-title", (els) => els.map((e) => e.textContent).join(" | "));
  const making = async () => (await call("making")) as { name: string; n: number } | null;
  const until = async (what: string, f: () => Promise<boolean>) => {
    for (let i = 0; i < 1200; i++) {
      if (await f()) return;
      await wait(50);
    }
    throw new Error(`waited for ${what}`);
  };
  const idle = () => until("the make to end", async () => !(await making()));
  const ready = () => page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
  const go = async (hash: string) => {
    await page.evaluate((h) => (location.hash = h), hash);
    await wait(300);
  };

  // everything accepted and ready
  const due = (await call("licences_due")).models as { id: string; licence: { sha256: string } }[];
  await call("accept_licences", { licences: due.map((m) => ({ id: m.id, sha256: m.licence.sha256 })) });
  await call("install_models", { ids: due.map((m) => m.id) });
  await until("the models", async () => ((await call("list_models")) as { state: string }[]).every((m) => m.state === "ready"));

  // ---- 4. the long wait ----
  hold("drawing");
  await page.goto(`${base}/#/`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".stm-words");
  await page.type(".stm-words", "a white hen");
  await page.keyboard.press("Enter");
  await says(".sht", "Drawing four views");
  must((await titles()) === "The drawing it is made from | Now · Version 1", `while it draws: ${await titles()}; left: "${await text(".twv-empty")}"`);
  const bars = [await bar()];
  await shot("1-drawing");
  const sets = join(cfg, "sets/My set");
  const hen = join(sets, "a-white-hen");
  hold("generate");
  await page.waitForSelector('.twv-tile[data-side="before"] .sht-img');
  await says(".stl [data-step=now]", "Building in 3D");
  await wait(500);
  bars.push(await bar());
  must((await text(".stl-say")) === `Can take over an hour.${width < 1320 ? "" : " You can leave it running."}`, `the line: "${await text(".stl")}"`);
  await shot("2-building");
  hold("unwrap");
  await says(".twv-title", "not painted yet");
  await ready();
  bars.push(await bar());
  must((await titles()) === "The drawing it is made from | Now · Version 1 · not painted yet", await titles());
  await shot("3-not-painted");
  // leaving and coming back does not move the bar
  await page.goto("about:blank");
  await page.goto(`${base}/#/asset?asset=${encodeURIComponent(hen)}`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".stl [role=progressbar]");
  bars.push(await bar());
  must(bars.every((b, i) => !i || b >= bars[i - 1]!) && bars[1]! > 10 && bars[3]! > 90, `the one bar: ${bars.join(", ")} (opened again: the last)`);
  hold(null);
  await idle();
  await page.waitForFunction(() => !document.querySelector(".stl"));
  await ready();
  must((await titles()) === "The drawing it is made from | Now · Version 1", `finished: ${await titles()}`);
  await shot("4-first-finished");

  // ---- 5. when it goes wrong ----
  const changeSettings = async (s: object) => call("save_settings", { settings: { ...(await call("get_settings")), ...s } });
  flag("flat", true);
  await changeSettings({ note_agent: `cat > /dev/null; echo '{"settings_change": [{"path": "seed", "to": 77, "reason": "a new drawing with thicker legs"}]}'`, note_agent_name: "Claude Code" });
  await page.type(".dcb-note", "Thicker legs");
  await press("Make Version 2 from this note");
  await says(".trb", "came out flat");
  await page.waitForFunction(() => document.querySelector(".tpb-count")?.textContent !== "0");
  must((await text(".trb")) === "The 3D shape came out flat, like a card. Try again makes a new drawing. Or say below what to change. Try again Details", `failed: "${await text(".trb")}"`);
  must((await text(".chl")).includes("“Thicker legs”"), `the note is still there: "${await text(".chl")}"`);
  await shot("5-failed");
  await press("Details", ".trb");
  await says(".mor-pop", "flat_ratio");
  await shot("6-failed-details");
  await page.keyboard.press("Escape");
  await page.click(".tpb-needs");
  await says(".tpb-needs-menu", "A white hen Version 2 failed");
  await shot("7-needs-you");
  await page.keyboard.press("Escape");
  await wait(300);
  flag("flat", false);
  await press("Try again", ".trb");
  await says(".twv-title", "Version 3");
  await idle();
  await ready();
  const v3 = (await call("list_versions", { asset: hen }))[2];
  must(v3.state === "done" && v3.settings_change[0].path === "seed" && v3.settings_change[0].to !== 77, `Try again made Version 3 with a new seed: "${v3.why.text}"`);
  await wait(400);
  must(!(await text(".tpb-needs")).includes("2"), `Needs you: "${await text(".tpb-needs")}"`);
  await shot("8-tried-again");

  // a failure that has a model: the words stand under it
  flag("mirrored", true);
  await changeSettings({ note_agent: `cat > /dev/null; echo '{"settings_change": [{"path": "seed", "to": 78, "reason": "r"}]}'` });
  await page.type(".dcb-note", "A rounder tail");
  await press("Make Version 4 from this note");
  await says(".trb", "could not be simplified");
  await ready();
  must((await titles()).endsWith("Now · Version 4 · failed"), await titles());
  await shot("9-failed-with-model");
  flag("mirrored", false);

  // nobody here can read a note; then one being read
  await go(`#/asset?asset=${encodeURIComponent(hen)}&before=1&now=3`);
  await changeSettings({ note_agent: null, note_agent_name: null });
  await page.type(".dcb-note", "The comb should be redder");
  await press("Make Version 5 from this note");
  await says(".trb", "Notes need Claude Code");
  must((await titles()).endsWith("Now · Version 5 · not started"), await titles());
  await shot("10-no-agent");
  const agent = join(scratch, "claude");
  writeFileSync(agent, `#!/bin/sh\ncat > /dev/null; while [ -e "${ctl}/reading" ]; do sleep 0.05; done\necho '{"settings_change": [{"path": "match", "to": 0.8, "reason": "The comb keeps more of the red it was drawn with"}]}'\n`, { mode: 0o755 });
  flag("reading", true);
  await changeSettings({ note_agent: agent, note_agent_name: "Claude Code" });
  await press("Try again", ".trb");
  await says(".sht", "Reading your note");
  must((await text(".sht")).includes("“The comb should be redder”") && (await titles()).endsWith("Now · Version 5"), `being read, into the same version: "${await text(".sht")}"`);
  await shot("11-reading");
  hold("bake");
  flag("reading", false);
  await says(".stl [data-step=now]", "Painting");

  // ---- 8. makes wait in line ----
  await page.type(".tpb-words", "a tin milk churn with a dented lid");
  await page.keyboard.press("Enter");
  await says(".msg-say", "waits in line");
  must((await text(".msg-say")) === "“a tin milk churn with a dented lid” waits in line. It starts when A white hen is done.", `"${await text(".msg-say")}"`);
  must(!existsSync(join(sets, "a-tin-milk-churn-with-a")) && page.url().includes("a-white-hen"), "nothing is made for it yet, and the screen stays");
  await page.type(".dcb-note", "Shorter legs");
  await says(".dcb-line", "Makes run one at a time. It starts when Version 5 and a tin milk churn with a dented lid are done.");
  await shot("12-before-queueing");
  await press("Make Version 6 from this note");
  await says(".dcb-line", "Waiting in line: “Shorter legs”");
  await page.type(".tpb-words", "a garden gnome");
  await page.keyboard.press("Enter");
  await says(".mkl", "3 waiting");
  must((await text(".dcb-make")).startsWith("Make Version 7"), `the next note is for "${await text(".dcb-make")}"`);
  await page.click(".mkl");
  await says(".mkl-pop", "garden gnome");
  await shot("13-in-line");
  await page.click('.mkl-x[aria-label="Remove a garden gnome from the line"]');
  await says(".mkl", "2 waiting");
  await wait(200);
  must(await page.evaluate(() => document.activeElement?.classList.contains("mkl-x") ?? false), "one removed, the keyboard on the next one's");
  await page.keyboard.press("Escape");
  // Stop ends this one; the next starts
  hold("early");
  await press("Stop");
  await until("the churn", async () => (await making())?.name === "a-tin-milk-churn-with-a");
  must((await call("list_versions", { asset: hen }))[4].state === "stopped", "Stop stopped Version 5, and the next in line started");
  await says(".mkl", "1 waiting");
  await wait(600);
  must((await text(".msg-say")) === "", "its message is gone");
  await says(".trb", "This version was stopped");
  await shot("14-stopped");

  // Redraw goes before what waits
  const churn = join(sets, "a-tin-milk-churn-with-a");
  await go(`#/asset?asset=${encodeURIComponent(churn)}`);
  await page.waitForSelector('.twv-tile[data-side="before"] .sht-img');
  await page.type(".dcb-note", "No handles");
  await wait(200);
  await shot("15-redraw");
  await press("Redraw with this note");
  await says(".twv-title", "Now · Version 2");
  must((await making())?.n === 2 && (await titles()).startsWith("Before · Version 1 · stopped"), `redrawn at once: ${await titles()}`);
  await shot("16-redrawn");

  // the app is killed while it makes; the next one stops what was left, and nothing starts by itself
  await until("the run", async () => existsSync(join(cfg, "make.json")));
  const left = JSON.parse(readFileSync(join(cfg, "make.json"), "utf8")).pgid as number;
  const alive = () => {
    try {
      process.kill(left, 0);
      return true;
    } catch {
      return false;
    }
  };
  bridge.kill("SIGKILL");
  await bridge.exited;
  must(alive(), "killed: its make is still running by itself");
  bridge = startBridge();
  await up();
  must(!alive(), "opened again: that make is stopped");
  await page.goto("about:blank");
  await page.goto(`${base}/#/asset?asset=${encodeURIComponent(churn)}`, { waitUntil: "domcontentloaded" });
  await says(".trb", "The app closed before this version was finished.");
  await wait(1000);
  must((await making()) === null && (await text(".mkl")) === "1 waiting", `nothing runs; "${await text(".mkl")}"`);
  await shot("17-opened-again");
  await page.click(".tpb-needs");
  await says(".tpb-needs-menu", "A make waits for you to start it");
  await shot("18-needs-you");
  await page.evaluate(() => [...document.querySelectorAll<HTMLElement>(".tpb-need")].find((e) => e.innerText.includes("waits for you"))!.click());
  await says(".mkl-pop", "One was waiting when the app closed");
  await shot("19-held");
  hold(null);
  await press("Start", ".mkl-pop");
  await page.waitForFunction(() => !document.querySelector(".mkl"));
  await idle();
  must((await call("list_versions", { asset: hen }))[5].note === "Shorter legs", "started by hand, it is Version 6 of the hen");
  await press("Start again", ".trb");
  await says(".twv-title", "Now · Version 3");
  await idle();
  await ready();
  await shot("20-started-again");

  const log = readFileSync(join(ctl, "log"), "utf8").trim().split("\n");
  // the killed one wrote no end: it was killed
  let on: string | null = null;
  let two = false;
  for (const l of log) {
    const [w, ...who] = l.split(" ");
    if (w === "start") {
      two ||= on !== null && !on.startsWith("a-tin-milk-churn-with-a 2");
      on = who.join(" ");
    } else if (on === who.join(" ")) on = null;
  }
  must(!two, `never two at once: ${log.filter((l) => l.startsWith("start")).map((l) => l.slice(6)).join(", ")}`);
  must((!existsSync(join(cfg, "line")) || !readdirSync(join(cfg, "line")).length) && !existsSync(join(cfg, "line.json")), "the line's own files are gone with it");
  // the set says how each piece stands
  await go(`#/set?set=${encodeURIComponent(sets)}`);
  await page.waitForSelector(".ssc");
  await shot("21-set");
} catch (e) {
  must(false, `stopped: ${e}`);
  const p = (await browser.pages()).at(-1);
  await p?.screenshot({ path: join(out, `stopped-${width}.png`) as `${string}.png` });
} finally {
  await browser.close();
  await fetch(`http://127.0.0.1:${port}/api/stop_make`, { method: "POST", body: "{}" }).catch(() => undefined);
  await wait(300);
  bridge.kill();
  vite.kill();
  await Promise.all([bridge.exited, vite.exited, hf.stop(true)]);
}
process.exit(code);
