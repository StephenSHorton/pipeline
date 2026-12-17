// Proves the hardware banner (docs/decisions.md D32) in headless Chrome against the dev bridge, on new SCRATCH settings:
// this Mac as it is, then made-up Macs (the bridge's --pretend-hardware): the banner on the start screen, its close
// kept across a reload and dropped when the facts change, Settings' This Mac, and the lines over a model's Download.
// First the agreements screen, before anything is accepted: its one line about this Mac over Accept all, at the window
// given and at the smallest, 1200x760, saved in OUT_DIR/agreements.
//
//   bun scripts/prove-hardware.ts BRIDGE NEW_SCRATCH_DIR OUT_DIR PORT [--window 1440x900]
//
// It starts its own bridge (PORT, again for each made-up Mac) and Vite (PORT + 1), and stops them. The licences are
// accepted on the scratch settings only (--allow-accept). The made-up Macs get an empty Hugging Face cache, so their
// models count as not on the Mac; "this Mac" keeps the real one. No model runs and nothing is downloaded.
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import type { Subprocess } from "bun";
import puppeteer from "puppeteer-core";

const [bridgeBin, scratchArg, out, portArg] = process.argv.slice(2);
const at = process.argv.indexOf("--window");
const [width, height] = (at >= 0 ? process.argv[at + 1]! : "1440x900").split("x").map(Number) as [number, number];
if (!bridgeBin || !scratchArg || !out || !portArg || existsSync(scratchArg)) {
  console.error("usage: bun scripts/prove-hardware.ts BRIDGE NEW_SCRATCH_DIR OUT_DIR PORT [--window WxH]");
  process.exit(2);
}
const scratch = resolve(scratchArg);
const port = Number(portArg);
let code = 0;
const must = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) code = 1;
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
mkdirSync(out, { recursive: true });
mkdirSync(join(scratch, "empty-hf"), { recursive: true });

let bridge: Subprocess | null = null;
const startBridge = async (name: string, pretend: string | null, accept = true) => {
  if (bridge) {
    bridge.kill();
    await bridge.exited;
  }
  const cfg = join(scratch, `cfg-${name}`);
  const settings = join(cfg, "settings.json");
  if (!existsSync(settings)) {
    mkdirSync(cfg, { recursive: true });
    writeFileSync(settings, JSON.stringify({ note_agent: "off" }));
  }
  const args = [resolve(bridgeBin), "--port", String(port), "--settings", settings, "--allow-accept", ...(pretend ? ["--pretend-hardware", pretend] : [])];
  bridge = Bun.spawn(args, {
    env: { ...process.env, ...(pretend ? { HF_HOME: join(scratch, "empty-hf") } : {}) },
    stdout: "ignore",
    stderr: Bun.file(join(scratch, `bridge-${name}.log`)),
  });
  for (let i = 0; i < 100 && !(await call("making").then(() => true, () => false)); i++) await wait(100);
  if (!accept) return;
  // the scratch settings only: Accept all as a person would press it, so the app opens
  const due = (await call("licences_due")) as { models: { id: string; licence: { sha256: string } }[] };
  if (due.models.length) await call("accept_licences", { licences: due.models.map((m) => ({ id: m.id, sha256: m.licence.sha256 })) });
};

const vite = Bun.spawn(["bun", "node_modules/vite/bin/vite.js", "--port", String(port + 1), "--host", "127.0.0.1", "--strictPort"], {
  cwd: resolve(import.meta.dir, ".."),
  env: { ...process.env, PIPELINE_BRIDGE: String(port) },
  stdout: "ignore",
  stderr: Bun.file(join(scratch, "vite.log")),
});
const base = `http://127.0.0.1:${port + 1}`;
// a new page load each time (a change of hash alone keeps the app and what it read)
let loads = 0;
async function call(cmd: string, args: object = {}): Promise<unknown> {
  const r = await fetch(`http://127.0.0.1:${port}/api/${cmd}`, { method: "POST", body: JSON.stringify(args) });
  if (!r.ok) throw new Error(`${cmd}: ${await r.text()}`);
  return r.json();
}
for (let i = 0; i < 100 && !(await fetch(base).then((r) => r.ok, () => false)); i++) await wait(100);

const browser = await puppeteer.launch({
  executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width, height, deviceScaleFactor: 1 },
});
try {
  const page = await browser.newPage();
  page.on("pageerror", (e) => must(false, `page error: ${e}`));
  const banner = () => page.$eval(".hwl", (e) => (e as HTMLElement).innerText.replace(/\s+/g, " ").trim()).catch(() => null);
  const shot = async (name: string) => {
    const path = join(out, `${name}.png`);
    await wait(300);
    await page.screenshot({ path: path as `${string}.png` });
    const c = await page.evaluate(() => ({
      over: document.documentElement.scrollWidth > document.documentElement.clientWidth || document.documentElement.scrollHeight > document.documentElement.clientHeight,
      yellow: [...document.querySelectorAll("button")].filter((b) => b.checkVisibility({ visibilityProperty: true }) && (getComputedStyle(b).backgroundImage + getComputedStyle(b).backgroundColor).includes("228, 240, 74")).map((b) => b.textContent),
    }));
    must(!c.over && c.yellow.length <= 1, `shot ${path}: ${c.over ? "OVERFLOW" : "fits"}, yellow: ${c.yellow.join(", ") || "none"}`);
  };
  /** The start screen, once it has read this Mac. */
  const start = async () => {
    await page.goto(`${base}/?load=${++loads}#/`, { waitUntil: "networkidle2" });
    await page.waitForSelector(".stm-words");
    await wait(400);
  };

  // ---- the agreements screen, before Accept all: one line about this Mac, or none ----
  const agr = join(out, "agreements");
  mkdirSync(agr, { recursive: true });
  const sizes: [number, number][] = [[width, height], ...(width === 1200 && height === 760 ? [] : [[1200, 760] as [number, number]])];
  const RED = "rgb(255, 107, 90)";
  const WARN = "rgb(242, 165, 65)";
  for (const [pretend, name] of [[null, "this-mac"], ["m1-16", "m1-16"], ["intel", "intel"]] as [string | null, string][]) {
    await startBridge(`agr-${name}`, pretend, false);
    const r = (await call("read_hardware")) as { warnings: { say: string; fails: boolean }[] };
    const first = r.warnings[0] ?? null;
    for (const [w, h] of sizes) {
      await page.setViewport({ width: w, height: h, deviceScaleFactor: 1 });
      await page.goto(`${base}/?load=${++loads}#/`, { waitUntil: "networkidle2" });
      await page.waitForSelector(".agr-card .agr-list");
      // the line comes from read_hardware, beside the licences: give it the time it takes
      if (first) await page.waitForSelector(".agr .mfit-say", { timeout: 5000 }).catch(() => undefined);
      await wait(400);
      const seen = await page.evaluate(() => {
        const agr = document.querySelector(".agr")!;
        const card = document.querySelector(".agr-card")!.getBoundingClientRect();
        const line = document.querySelector<HTMLElement>(".agr .mfit-say");
        const accept = [...document.querySelectorAll<HTMLButtonElement>(".agr-foot button")].find((b) => b.textContent?.trim() === "Accept all");
        return {
          scrolls: agr.scrollHeight > agr.clientHeight,
          spare: Math.round(Math.min(card.top, window.innerHeight - card.bottom)),
          line: line ? { say: line.innerText.trim(), fails: line.hasAttribute("data-fails"), color: getComputedStyle(line).color, tall: Math.round(line.getBoundingClientRect().height) } : null,
          before: !!line && !!accept && !!(line.compareDocumentPosition(accept) & Node.DOCUMENT_POSITION_FOLLOWING),
          accept: !!accept && !accept.disabled && accept.getAttribute("aria-disabled") !== "true",
        };
      });
      const tag = `agreements, ${name}, ${w}x${h}`;
      if (first) {
        must(seen.line?.say === first.say, `${tag}: the banner's first warning word for word: ${seen.line?.say ?? "no line"}`);
        must(seen.line?.fails === first.fails && seen.line?.color === (first.fails ? RED : WARN), `${tag}: ${first.fails ? "red, will not work" : "the warn colour, may be slow or fail"} (${seen.line?.color})`);
        must(seen.before, `${tag}: the line stands before Accept all`);
      } else must(seen.line === null, `${tag}: nothing to warn about, no line`);
      must(seen.accept, `${tag}: Accept all can be pressed (warns, never blocks)`);
      must(!seen.scrolls && seen.spare >= 0, `${tag}: fits without scrolling, ${seen.spare} px to spare${seen.line ? `, the line ${seen.line.tall} px tall` : ""}`);
      const path = join(agr, `${name}-${w}x${h}.png`);
      await page.screenshot({ path: path as `${string}.png` });
      console.log(`     shot ${path}`);
    }
  }
  await page.setViewport({ width, height, deviceScaleFactor: 1 });

  // ---- this Mac, as it is ----
  await startBridge("this-mac", null);
  const real = (await call("read_hardware")) as { facts: { chip_name: string; memory: number }; warnings: { say: string }[]; rows: { warn: boolean }[] };
  console.log(`this Mac: ${real.facts.chip_name}, ${Math.round(real.facts.memory / 2 ** 30)} GB; warnings: ${real.warnings.map((w) => w.say).join(" | ") || "none"}`);
  await start();
  must(((await banner()) !== null) === real.warnings.length > 0, `this Mac: ${(await banner()) ?? "no banner"}`);
  await shot("1-this-mac");
  await page.goto(`${base}/?load=${++loads}#/settings`, { waitUntil: "networkidle2" });
  await page.waitForSelector(".mac");
  const warns = real.rows.filter((x) => x.warn).length;
  must((await page.$$(".mac-row[data-warn]")).length === warns, `Settings, This Mac: ${warns} rows warn, as the core says`);
  await shot("2-this-mac-settings");

  // ---- made-up Macs ----
  const cases: [string, string, string][] = [
    ["m1-16", "3-m1-16", "This Mac has 16 GB of memory. Drawing the four views needs about 52 GB, so it will likely fail or be very slow."],
    ["m3-pro-36", "4-m3-pro-36", "This Mac has 36 GB of memory. Drawing the four views needs about 52 GB, so it may be very slow or fail."],
    ["low-disk", "5-low-disk", "A first make from words needs about 111 GB of space for its models and the copy Pipeline saves on its first drawing, and the disk they go on has 40 GB free. Freeing space there makes room."],
    ["intel", "6-intel", "This Mac has an Intel chip. Drawing the four views needs Apple Silicon, so making from a picture or words will not work here. Dropping in a finished 3D model still works."],
    ["old-macos", "7-old-macos", "needs macOS 14 or later, so making from a picture or words will not work until macOS is updated. Dropping in a finished 3D model still works."],
    ["m-64", "8-m-64", ""],
  ];
  for (const [pretend, name, words] of cases) {
    await startBridge(name, pretend);
    await start();
    const said = await banner();
    must(words ? !!said?.includes(words) : said === null, `${pretend}: ${said ?? "no banner"}`);
    await shot(name);
    if (pretend === "intel") {
      // Settings on Intel: the chip row red, and memory not called enough for a step that cannot run there
      await page.goto(`${base}/?load=${++loads}#/settings`, { waitUntil: "networkidle2" });
      await page.waitForSelector(".mac");
      const rows = await page.$$eval(".mac-row", (rs) => rs.map((r) => ({ text: (r as HTMLElement).innerText, fails: r.hasAttribute("data-fails"), warn: r.hasAttribute("data-warn") })));
      must(rows[0]!.fails && rows.filter((r) => r.warn).length === 1, `Intel, Settings: only the chip row is marked, and red`);
      must(!rows[1]!.text.includes("enough"), `Intel, Settings, memory: ${rows[1]!.text.replace(/\s+/g, " ")}`);
      await shot("6b-intel-settings");
    }
  }

  // ---- closing it: kept across a reload, back when the facts change ----
  await startBridge("dismiss", "m1-16");
  await start();
  must(!!(await banner()), "16 GB: the banner stands");
  await page.click(".hwl-x");
  await page.waitForFunction(() => !document.querySelector(".hwl"), { timeout: 5000 });
  await start();
  must((await banner()) === null, "closed, and still closed after the app reads it again");
  await shot("9-dismissed");
  await startBridge("dismiss", "m3-pro-36");
  await start();
  must(!!(await banner())?.includes("36 GB"), "the same settings on a Mac with other memory: the banner is back");

  // ---- Settings and the models screen on a Mac that warns ----
  await startBridge("many", "many");
  await start();
  must(!!(await banner())?.includes("3 more in Settings"), `several at once: ${await banner()}`);
  await shot("10-many");
  await page.click(".hwl-go");
  await page.waitForSelector(".mac");
  must(page.url().includes("#/settings"), "the banner's link opens Settings");
  const marked = (await page.$$(".mac-row[data-warn]")).length;
  must(marked === 4, `Settings, This Mac: ${marked} rows marked, 3 more than the banner's one, as its link says`);
  const red = await page.$$eval(".mac-row[data-fails] .mac-say", (es) => es.map((e) => [(e as HTMLElement).innerText, getComputedStyle(e).color]));
  must(red.length === 1 && red[0]![0]!.includes("macOS 14") && red[0]![1] === "rgb(255, 107, 90)", `Settings: the macOS row is red, as in the banner: ${JSON.stringify(red)}`);
  const room = await page.evaluate(() => ({
    list: document.querySelector(".stg-left .mdl")!.getBoundingClientRect().height,
    column: document.querySelector(".stg-left")!.getBoundingClientRect().height,
    facts: document.querySelector(".mac-scroll .sfs-viewport")!.clientHeight,
  }));
  must(room.list >= room.column * 0.45 && room.facts > 100, `Settings: the models list keeps ${Math.round(room.list)} of ${Math.round(room.column)} px, the facts scroll in ${room.facts} px`);
  must((await banner()) !== null && (await page.$(".hwl-go")) === null, "on Settings the banner has no link");
  await shot("11-settings-many");
  await page.goto(`${base}/?load=${++loads}#/settings?model=qwen-image-2512`, { waitUntil: "networkidle2" });
  await page.waitForSelector(".mfit");
  const fit = await page.$eval(".mfit", (e) => (e as HTMLElement).innerText);
  must(fit.includes("macOS 14") && fit.includes("This download is 58.6 GB") && fit.includes("about 95 GB"), `over Download: ${fit.replace(/\s+/g, " ")}`);
  const fitRed = await page.$$eval(".mfit-say", (es) => es.map((e) => [e.hasAttribute("data-fails"), getComputedStyle(e).color]));
  must(fitRed[0]![0] === true && fitRed[0]![1] === "rgb(255, 107, 90)" && fitRed.slice(1).every((x) => x[0] === false), `over Download: "will not run" red, the rest the warn colour`);
  must((await page.$(".lcp-foot .btn[data-variant=primary]")) !== null, "Download is still there: it warns, never blocks");
  await shot("12-models-screen");
  await startBridge("low-models", "low-disk");
  await page.goto(`${base}/?load=${++loads}#/settings?model=trellis2`, { waitUntil: "networkidle2" });
  await page.waitForSelector(".lcp");
  await wait(300);
  must((await page.$(".mfit")) === null, "TRELLIS.2 (15 GB) fits in 40 GB: nothing over its Download");
  await page.goto(`${base}/?load=${++loads}#/settings?model=qwen-image-edit-2511`, { waitUntil: "networkidle2" });
  await page.waitForSelector(".mfit");
  await shot("13-models-screen-low-disk");

  // the kit part's lab page, every state, whole
  await page.goto(`${base}/?load=${++loads}#/this-mac`, { waitUntil: "networkidle2" });
  await page.waitForSelector(".hwl");
  await wait(300);
  await page.screenshot({ path: join(out, "14-lab-this-mac.png") as `${string}.png`, fullPage: true });
  must((await page.$$(".hwl")).length >= 7 && (await page.$$(".mac")).length === 5, `lab: ${(await page.$$(".hwl")).length} banners, ${(await page.$$(".mac")).length} This Mac sections`);
} catch (e) {
  must(false, String(e));
} finally {
  await browser.close();
  if (bridge) (bridge as Subprocess).kill();
  vite.kill();
}
process.exit(code);
