// Proves the look under the skin (docs/decisions.md D77) in headless Chrome: Skin / Half / Inside under the light table's two
// views and in a presentation. It starts its own bridge and Vite on new scratch settings. No model runs, no window opens; give
// it a COPY of an asset: a rigged version without game files gets them written.
//
//   bun scripts/prove-inside.ts BRIDGE_BINARY NEW_SCRATCH_DIR OUT_DIR PORT ASSET --py PYTHON --plain N --opened M [--file GLB]
//
// ASSET is an asset folder inside a set. Version N was saved without inside parts, Version M with them. GLB: a file with
// inside parts, presented as a file. PORT is the bridge's; Vite takes the next.
import { existsSync, mkdirSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import puppeteer from "puppeteer-core";

const args = process.argv.slice(2);
const opt = (k: string) => (args.includes(k) ? args[args.indexOf(k) + 1] : undefined);
const [bin, scratch, out, port, asset] = args;
const [py, plain, opened, file] = [opt("--py"), Number(opt("--plain")), Number(opt("--opened")), opt("--file")];
if (!asset || !py || !plain || !opened || existsSync(scratch!)) {
  console.error("usage: bun scripts/prove-inside.ts BRIDGE_BINARY NEW_SCRATCH_DIR OUT_DIR PORT ASSET --py PYTHON --plain N --opened M [--file GLB]");
  process.exit(2);
}
const dir = resolve(scratch!);
const p = Number(port);
mkdirSync(dir, { recursive: true });
mkdirSync(out!, { recursive: true });
writeFileSync(join(dir, "settings.json"), JSON.stringify({ pipeline: resolve(import.meta.dir, "../.."), py, note_agent: "off" }));

let code = 0;
const must = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) code = 1;
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const bridge = Bun.spawn([resolve(bin!), "--port", String(p), "--settings", join(dir, "settings.json"), "--allow-accept"], { stdout: "ignore", stderr: Bun.file(join(dir, "bridge.log")) });
const vite = Bun.spawn(["bun", "node_modules/vite/bin/vite.js", "--port", String(p + 1), "--host", "127.0.0.1"], { cwd: resolve(import.meta.dir, ".."), env: { ...process.env, PIPELINE_BRIDGE: String(p) }, stdout: "ignore", stderr: Bun.file(join(dir, "vite.log")) });
const url = `http://127.0.0.1:${p + 1}`;
const call = async (name: string, body: Record<string, unknown> = {}) => {
  const r = await fetch(`http://127.0.0.1:${p}/api/${name}`, { method: "POST", body: JSON.stringify(body) });
  const v = await r.json();
  if (!r.ok) throw new Error(`${name}: ${v?.error}`);
  return v;
};
const up = async (u: string) => {
  for (let i = 0; i < 150; i++) {
    if (await fetch(u).then((r) => r.ok, () => false)) return;
    await wait(200);
  }
  throw new Error(`${u} did not start: see ${dir}`);
};
const browser = await puppeteer.launch({
  executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width: 1440, height: 900, deviceScaleFactor: 1 },
});
try {
  await up(`http://127.0.0.1:${p}/api`);
  await up(url);
  const due = (await call("licences_due")) as { models: { id: string; licence: { sha256: string } }[] };
  await call("accept_licences", { licences: due.models.map((m) => ({ id: m.id, sha256: m.licence.sha256 })) });
  const page = await browser.newPage();
  page.on("pageerror", (e) => must(false, `page error: ${e}`));
  let read = 0;
  let lost = false;
  await page.setRequestInterception(true);
  page.on("request", (r) => {
    const parts = r.url().includes("with_inside.glb");
    if (parts) read++;
    void (parts && lost ? r.abort() : r.continue());
  });
  const SWITCH = '[aria-label="Under the skin"]';
  const shot = async (name: string) => {
    await wait(400);
    const path = join(resolve(out!), `${name}.png`) as `${string}.png`;
    await page.screenshot({ path });
    const over = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth || [...document.querySelectorAll(".vcl")].some((e) => [e, ...e.querySelectorAll(".dgs")].some((x) => x.scrollWidth > x.clientWidth)));
    must(!over, `shot ${path}${over ? ": OVERFLOW" : ""}`);
  };
  /** What the canvas shows in one tile, so two looks can be told apart without a person. */
  const drawn = async (tile: string) => {
    await wait(400);
    return Buffer.from((await (await page.$(tile))!.screenshot()) as Uint8Array).toString("base64");
  };
  const press = (word: string) => page.evaluate((s, w) => [...document.querySelectorAll<HTMLElement>(`${s} [role=radio]`)].find((x) => x.innerText.trim() === w)!.click(), SWITCH, word);
  const there = async () => (await page.$(SWITCH)) != null;
  const open = async (before: number, now: number) => {
    await page.goto(`${url}/#/asset?asset=${encodeURIComponent(resolve(asset))}&before=${before}&now=${now}`, { waitUntil: "load", timeout: 90_000 });
    await page.reload({ waitUntil: "load", timeout: 90_000 });
    await page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
    await wait(500);
  };
  const facts = () => page.evaluate(() => [...document.querySelectorAll(".twv-tris")].map((e) => (e as HTMLElement).innerText).join(" | "));

  await open(plain, opened);
  must(await there(), "the control is there when one version has inside parts");
  must(read === 0, "its file is not read while Skin shows");
  const [B, N] = ['.twv-tile[data-side="before"] .twv-view', '.twv-tile[data-side="now"] .twv-view'];
  const says = await facts();
  const skin = [await drawn(B), await drawn(N)];
  await shot("1-skin");
  await press("Half");
  await wait(1500);
  const half = [await drawn(B), await drawn(N)];
  await shot("2-half");
  must(read === 1, `Half reads its file once (${read})`);
  must(half[0] === skin[0], "the version without inside parts keeps its skin");
  must(half[1] !== skin[1], "the other one is half open");
  // from the keyboard, as the control beside it
  await page.focus(`${SWITCH} [role=radio][aria-checked=true]`);
  await page.keyboard.press("ArrowRight");
  const parts = await drawn(N);
  must((await page.$eval(`${SWITCH} [aria-checked=true]`, (e) => (e as HTMLElement).innerText)) === "Inside", "the right arrow goes on to Inside");
  must(parts !== half[1] && parts !== skin[1], "Inside shows something else again");
  await shot("3-inside");
  must((await facts()) === says, `the readouts stay the skin's (${says})`);
  await press("Skin");
  await page.evaluate(() => (document.activeElement as HTMLElement)?.blur());
  must((await drawn(N)) === skin[1], "Skin is as it was, to the pixel: nothing moved");
  must(read === 1, "and the file was not read again");
  await press("Half");
  await page.setViewport({ width: 1200, height: 760, deviceScaleFactor: 1 });
  await shot("4-half-1200");
  await page.setViewport({ width: 1440, height: 900, deviceScaleFactor: 1 });
  const tick = async (word: string) => {
    await page.click(".vcl-shaded");
    await wait(300);
    await page.evaluate((w) => [...document.querySelectorAll<HTMLElement>("[role=menuitemcheckbox]")].find((x) => x.innerText.trim() === w)!.click(), word);
    await page.keyboard.press("Escape");
    await wait(300);
  };
  const look = (word: string) => page.evaluate((w) => [...document.querySelectorAll<HTMLElement>('[aria-label="Look"] [role=radio]')].find((x) => x.innerText.trim() === w)!.click(), word);
  for (const [name, on, off] of [["Grey", () => look("Grey"), () => look("Colour")], ["Normals", () => tick("Normals"), () => tick("Normals")]] as const) {
    await open(plain, opened);
    await on();
    await press("Inside");
    await wait(1500);
    await press("Half");
    await wait(500);
    await off();
    // off the menu's button, as it was for the first picture
    await page.evaluate(() => (document.activeElement as HTMLElement)?.blur());
    must((await drawn(N)) === half[1], `a half first cut under ${name} is in its own colours again after it`);
  }
  await page.setViewport({ width: 1200, height: 760, deviceScaleFactor: 1 });
  await tick("Wire");
  await shot("9-half-1200-wire");
  await tick("Normals");
  await shot("10-half-1200-wire-normals");
  await page.setViewport({ width: 1440, height: 900, deviceScaleFactor: 1 });
  const line = () => page.evaluate(() => (document.querySelector(".msg-text") as HTMLElement | null)?.innerText ?? null);
  await open(plain, opened);
  lost = true;
  await press("Half");
  await wait(800);
  must((await line()) === `The inside parts of Version ${opened} could not be shown`, `an unread file says so (${await line()})`);
  lost = false;
  await press("Skin");
  await wait(300);
  must((await line()) == null, "Skin takes that line away");
  await press("Half");
  await wait(1500);
  must((await line()) == null && (await drawn(N)) === half[1], "and the next try shows the half");
  await open(plain, plain - 1);
  must(!(await there()), "with no inside parts on view there is no control");

  const items = [
    { name: "Version", before: { asset: resolve(asset), n: plain }, now: { asset: resolve(asset), n: opened } },
    ...(file ? [{ name: "File", now: { file: resolve(file) } }] : []),
  ];
  const shown = await call("present", { title: "Under the skin", by: "prove-inside", items });
  await page.goto(`${url}/#/present?id=${shown.id}`);
  await page.waitForSelector(".prs[data-ready]", { timeout: 60_000 });
  await wait(500);
  must(await there(), "a presentation with a model that has inside parts has the control");
  for (const [i, w] of ["Skin", "Half", "Inside"].entries()) {
    await press(w);
    await shot(`${5 + i}-present-${w.toLowerCase()}`);
  }
  await press("Half");
  const PLAYS = '.prs-view[data-side="now"]';
  const still = await drawn(PLAYS);
  await page.click(".prs-toggle");
  await wait(700);
  const moving = [await drawn(PLAYS), await drawn(PLAYS)];
  must(new Set([still, ...moving]).size === 3, "the clip plays on while it is half open");
  await shot("8-present-half-playing");
  await press("Inside");
  must((await drawn(PLAYS)) !== (await drawn(PLAYS)), "and goes on when the view changes");
} catch (e) {
  must(false, String(e));
} finally {
  await browser.close();
  vite.kill();
  bridge.kill();
}
process.exit(code);
