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
import { existsSync, mkdirSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import puppeteer from "puppeteer-core";
import { standIn } from "./stand-in";

const [bridgeBin, versionArg, scratchArg, out, portArg] = process.argv.slice(2);
const at = process.argv.indexOf("--window");
const [width, height] = (at >= 0 ? process.argv[at + 1]! : "1440x900").split("x").map(Number) as [number, number];
if (!bridgeBin || !versionArg || !scratchArg || !out || !portArg || existsSync(scratchArg)) {
  console.error("usage: bun scripts/prove-making.ts BRIDGE VERSION_DIR NEW_SCRATCH_DIR OUT_DIR PORT [--window WxH]");
  process.exit(2);
}
const version = resolve(versionArg);
const scratch = resolve(scratchArg);
let code = 0;
const must = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) code = 1;
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

mkdirSync(out, { recursive: true });
const mac = await standIn(bridgeBin, version, scratch, Number(portArg));
const { base, cfg, ctl, call, hold, flag, changeSettings, until, idle } = mac;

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
  /** What is being made never lies over Make new. */
  const apart = async () => {
    const [end, start] = [await page.$eval(".tpb-go", (e) => e.getBoundingClientRect().right), await page.$eval(".tpb-status", (e) => e.getBoundingClientRect().left)];
    must(end < start, `Make new ends at ${Math.round(end)}, what is being made starts at ${Math.round(start)}`);
  };
  const bar = () => page.$eval(".stl [role=progressbar]", (e) => Number(e.getAttribute("aria-valuenow"))).catch(() => -1);
  const titles = () => page.$$eval(".twv-title", (els) => els.map((e) => e.textContent).join(" | "));
  const making = async () => (await call("making")) as { name: string; n: number } | null;
  const ready = () => page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
  const go = async (hash: string) => {
    await page.evaluate((h) => (location.hash = h), hash);
    await wait(300);
  };

  // everything accepted and ready
  const due = (await call("licences_due")).models as { id: string; licence: { sha256: string } }[];
  await call("accept_licences", { licences: due.map((m) => ({ id: m.id, sha256: m.licence.sha256 })) });
  await call("install_models", { ids: due.map((m) => m.id) });
  await mac.modelsReady();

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
  // the running step's own words, its clock and why the bar stands still
  const tile = async () => await text(".sht-words");
  const cutting = /^Cutting out drawing 2 of 4 (\d+) s so far, usually 12 to 18 min The bar stands still until this drawing is done\.$/;
  await says(".sht-words", "Cutting out drawing 2 of 4");
  const first = await tile();
  await wait(2200);
  const later = await tile();
  must(cutting.test(first) && cutting.test(later) && Number(cutting.exec(later)![1]) > Number(cutting.exec(first)![1]), `the tile: "${first}", then "${later}"`);
  must((await text(".stl-say")) === `Can take over an hour.${width < 1320 ? "" : " You can leave it running."}`, `the line: "${await text(".stl")}"`);
  await shot("2-building");
  await apart();
  // nothing more is said while the step is held: a screen opened now still says it, by a link in the app and from nothing
  await go(`#/set?set=${encodeURIComponent(sets)}`);
  await page.waitForSelector(".ssc");
  await go(`#/asset?asset=${encodeURIComponent(hen)}`);
  await says(".sht-words", "Cutting out drawing 2 of 4");
  await page.goto("about:blank");
  await page.goto(`${base}/#/asset?asset=${encodeURIComponent(hen)}`, { waitUntil: "domcontentloaded" });
  await says(".sht-words", "Cutting out drawing 2 of 4");
  must(cutting.test(await tile()), `opened again in the middle of it: "${await tile()}"`);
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
  hold("generate");
  await press("Try again", ".trb");
  await says(".twv-title", "Version 3");
  must((await titles()).startsWith("Before · Version 1 |"), `tried again: the finished one stands beside it: ${await titles()}`);
  // the failed one beside it, with no model on either side: nothing is drawn across its words
  await says(".stl [data-step=now]", "Building in 3D");
  await go(`#/asset?asset=${encodeURIComponent(hen)}&before=2&now=3`);
  await says('.twv-tile[data-side="before"] .trb', "came out flat");
  await wait(600);
  const floor = await page.evaluate(() => {
    const r = document.querySelector('.twv-tile[data-side="before"] .twv-view')!.getBoundingClientRect();
    return { x: Math.round(r.x + 12), y: Math.round(r.bottom - 90), width: Math.round(r.width - 24), height: 70 };
  });
  const strip = await page.screenshot({ clip: floor, encoding: "base64" });
  const shades = await page.evaluate(async (b64) => {
    const b = await createImageBitmap(await (await fetch(`data:image/png;base64,${b64}`)).blob());
    const c = new OffscreenCanvas(b.width, b.height);
    const g = c.getContext("2d")!;
    g.drawImage(b, 0, 0);
    const d = g.getImageData(0, 0, b.width, b.height).data;
    let most = 0;
    for (let i = 0; i < d.length; i += 4) most = Math.max(most, d[i]!);
    return most;
  }, strip);
  must(shades < 0x30, `no floor under the failed one's words: the lightest there is ${shades}`);
  await shot("7b-failed-beside-a-new-one");
  hold(null);
  await idle();
  await ready();
  const v3 = (await call("list_versions", { asset: hen }))[2];
  must(v3.why.text.endsWith("Your note for Version 2: “Thicker legs”"), "Version 3 keeps the note Version 2 was made from");
  must(v3.state === "done" && v3.settings_change[0].path === "seed" && v3.settings_change[0].to !== 77, `Try again made Version 3 with a new seed: "${v3.why.text}"`);
  await wait(400);
  must(!(await text(".tpb-needs")).includes("2"), `Needs you: "${await text(".tpb-needs")}"`);
  await shot("8-tried-again");

  // a failure that has a model: the words stand under it
  flag("mirrored", true);
  await changeSettings({ note_agent: `cat > /dev/null; echo '{"settings_change": [{"path": "seed", "to": 78, "reason": "r"}]}'` });
  await page.type(".dcb-note", "A rounder tail");
  await press("Make Version 4 from this note");
  await says(".trb", "could not be made ready for painting");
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
  must(!existsSync(join(sets, "a-tin-milk-churn")) && page.url().includes("a-white-hen"), "nothing is made for it yet, and the screen stays");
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
  await apart();
  await page.click('.mkl-x[aria-label="Remove a garden gnome from the line"]');
  await says(".mkl", "2 waiting");
  await wait(200);
  must(await page.evaluate(() => document.activeElement?.classList.contains("mkl-x") ?? false), "one removed, the keyboard on the next one's");
  await page.keyboard.press("Escape");
  // Stop ends this one; the next starts
  hold("early");
  // a press a little below the small button counts too
  const stop = await page.$eval(".stl-stop", (e) => e.getBoundingClientRect().toJSON() as DOMRect);
  await page.mouse.click(stop.x + stop.width / 2, stop.bottom + 5);
  await until("the churn", async () => (await making())?.name === "a-tin-milk-churn");
  must((await call("list_versions", { asset: hen }))[4].state === "stopped", "Stop stopped Version 5, and the next in line started");
  await says(".mkl", "1 waiting");
  await wait(600);
  must((await text(".msg-say")) === "", "its message is gone");
  await says(".trb", "This version was stopped");
  await shot("14-stopped");

  // Redraw goes before what waits
  const churn = join(sets, "a-tin-milk-churn");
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
  await mac.kill();
  must(alive(), "killed: its make is still running by itself");
  await mac.startAgain();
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
      two ||= on !== null && !on.startsWith("a-tin-milk-churn 2");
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
  await mac.close();
}
process.exit(code);
