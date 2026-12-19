// Proves what the app shows while an AI edits (docs/decisions.md D36, design-ui.md "An AI editing it") in headless Chrome,
// against a dev bridge and Vite already running on SCRATCH settings whose set holds a copy of the dog with a saved edit
// (Version 3, from bridge_check.py --replay or replay.py --url). Nothing here opens a window or touches real assets.
//
//   bun scripts/prove-edit.ts VITE_URL BRIDGE_URL ASSET OUT_DIR [--from 2] [--saved 3] [--window 1440x900]
//
// It opens the asset with Version 2 before and Version 3 now, then, with the page open, opens an edit session over
// HTTP as any AI would and makes a cut (the row arrives by edit-event), shoots; loads the page again (the row comes from
// edit_list), shoots; presses the row's Stop (the session closes, nothing is saved), shoots.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import puppeteer from "puppeteer-core";

const args = process.argv.slice(2);
const opt = (k: string, d: string) => {
  const i = args.indexOf(k);
  return i >= 0 ? args[i + 1]! : d;
};
const [viteUrl, bridgeUrl, asset, out] = args;
if (!viteUrl || !bridgeUrl || !asset || !out) {
  console.error("usage: bun scripts/prove-edit.ts VITE_URL BRIDGE_URL ASSET OUT_DIR [--from 2] [--saved 3] [--window WxH]");
  process.exit(2);
}
const from = Number(opt("--from", "2"));
const saved = Number(opt("--saved", "3"));
const [width, height] = opt("--window", "1440x900").split("x").map(Number) as [number, number];
mkdirSync(out, { recursive: true });

let code = 0;
const must = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) code = 1;
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
async function call<T = unknown>(name: string, body: Record<string, unknown> = {}): Promise<T> {
  const r = await fetch(`${bridgeUrl}/api/${name}`, { method: "POST", body: JSON.stringify(body) });
  const v = await r.json();
  if (!r.ok) throw new Error(`${name}: ${v?.error}`);
  return v as T;
}

// the same calls the bark replay starts with (stages/edit/tests/replay.py), fixed numbers for this dog only
const LIP = { point: [0, 0.507, 0.43], normal: [0, 1, -0.15] };
const BOX = { min: [-0.07, 0.46, 0.395], max: [0.07, 0.53, 0.52] };
const SIDE_CAM = { from: [-0.3, 0.5, 0.44], at: [0, 0.5, 0.44] };

const browser = await puppeteer.launch({
  executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width, height, deviceScaleFactor: 1 },
});
let session: string | null = null;
try {
  for (const s of await call<{ session: string; asset: string }[]>("edit_list")) if (s.asset === asset) await call("edit_close", { session: s.session });
  const page = await browser.newPage();
  page.on("pageerror", (e) => must(false, `page error: ${e}`));
  const url = `${viteUrl}/#/asset?${new URLSearchParams({ asset, before: String(from), now: String(saved) })}`;
  const says = (sel: string, words: string, timeout = 60_000) =>
    page
      .waitForFunction((s, w) => [...document.querySelectorAll<HTMLElement>(s)].some((e) => e.innerText.replace(/\s+/g, " ").includes(w)), { timeout }, sel, words)
      .then(() => true, () => false);
  const shot = async (name: string) => {
    await wait(600);
    const path = join(out, `${name}-${width}.png`) as `${string}.png`;
    await page.screenshot({ path });
    const over = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth || document.documentElement.scrollHeight > innerHeight);
    must(!over, `shot ${path}${over ? ": OVERFLOW" : ""}`);
  };
  await page.goto(url, { waitUntil: "networkidle2" });
  await page.waitForSelector(".vcol[data-ready]", { timeout: 60_000 });
  await page.waitForSelector(".twv[data-ready]", { timeout: 60_000 }).catch(() => undefined);
  must(await says(".vcol", `Edited from Version ${from} by`), `Version ${saved}'s row says it was edited from Version ${from}`);
  must(await says(".chl, .asc-main", ":"), "the what-changed line is there");
  // its game files are written after the save (D52): Unreal and Roblox buttons, no s&box, and the height line says why (D53)
  must(await says(".dcb", "Game files for"), "the saved version shows its game files like any version");
  must(await says(".hgt, .asc-main", "No s&box files for a rigged model yet"), "the s&box note is said, not as a failure");
  await shot("edit-saved");

  // an AI starts editing while the page is open: the row comes by edit-event
  const op = await call<{ session: string }>("edit_open", { asset, from, by: "Claude Code" });
  session = op.session;
  must(await says(".vcol-edit", `Claude Code is editing from Version ${from}`, 15_000), "the session row appears by edit-event");
  await call("look", { session, views: [SIDE_CAM], ticks: true });
  await call("select", { session, name: "lower_jaw", where: { and: [{ box: BOX }, { plane: { ...LIP, side: "below" } }] } });
  await call("select", { session, name: "upper_lip", where: { and: [{ box: BOX }, { plane: { ...LIP, side: "above" } }] } });
  await call("cut", { session, between: ["lower_jaw", "upper_lip"], cap: { paint: "darkest", inside: true } });
  await call("look", { session, views: [SIDE_CAM], highlight: "lower_jaw", ticks: true });
  must(await says(".vcol-edit", "cut lower_jaw free; 0 open edges", 15_000), "its last change shows on the row");
  must(await page.waitForSelector(".vcol-edit .vcol-pic img", { timeout: 15_000 }).then(() => true, () => false), "its newest look shows on the row");
  await shot("edit-session-event");
  await page.screenshot({ path: join(out, `edit-session-column-${width}.png`) as `${string}.png`, clip: await page.$eval(".vcol", (e) => { const r = e.getBoundingClientRect(); return { x: r.x, y: r.y, width: r.width, height: r.height }; }) });

  // a page opened later finds it through edit_list
  await page.reload({ waitUntil: "networkidle2" });
  must(await says(".vcol-edit", "cut lower_jaw free; 0 open edges", 15_000), "after a reload the row is read from edit_list");
  must(await page.waitForSelector(".vcol-edit .vcol-pic img", { timeout: 15_000 }).then(() => true, () => false), "and its picture");
  await shot("edit-session-reload");

  // Stop: the session closes without saving
  const count = (await call<unknown[]>("list_versions", { asset })).length;
  await page.evaluate(() => [...document.querySelectorAll<HTMLButtonElement>(".vcol-edit button")].find((b) => b.innerText.trim() === "Stop")!.click());
  must(await page.waitForFunction(() => !document.querySelector(".vcol-edit"), { timeout: 15_000 }).then(() => true, () => false), "Stop takes the row away");
  const left = await call<{ session: string }[]>("edit_list");
  must(!left.some((s) => s.session === session), "the session is closed");
  must((await call<unknown[]>("list_versions", { asset })).length === count, "and nothing was saved");
  session = null;
  await shot("edit-stopped");

  // a save while the page is open: the row goes, and the saved version stands in its place, marked, with no reload
  session = (await call<{ session: string }>("edit_open", { asset, from, by: "Claude Code" })).session;
  must(await says(".vcol-edit", "Claude Code is editing", 15_000), "a second session's row appears");
  await call("look", { session, views: [SIDE_CAM] });
  await call("select", { session, name: "lower_jaw", where: { and: [{ box: BOX }, { plane: { ...LIP, side: "below" } }] } });
  await call("select", { session, name: "upper_lip", where: { and: [{ box: BOX }, { plane: { ...LIP, side: "above" } }] } });
  await call("cut", { session, between: ["lower_jaw", "upper_lip"], cap: { paint: "darkest", inside: true } });
  const { n } = await call<{ n: number }>("edit_save", { session, why: "Cut the mouth open along the lip line", by: "Claude Code" });
  session = null;
  must(await page.waitForFunction(() => !document.querySelector(".vcol-edit"), { timeout: 15_000 }).then(() => true, () => false), "saving takes the row away");
  must(await says(".vcol", `Version ${n}`, 15_000) && (await says(".vcol-edited", `Edited from Version ${from} by Claude Code`, 15_000)), `Version ${n} stands in its place, marked as edited by Claude Code`);
  await page.evaluate((k) => (location.hash = k), `#/asset?${new URLSearchParams({ asset, before: String(from), now: String(n) })}`);
  must(await says(".asc-main", "Claude Code: Cut the mouth open along the lip line.", 15_000), "the what-changed line gives its why with its name");
  await shot("edit-saved-live");
} finally {
  if (session) await call("edit_close", { session }).catch(() => undefined);
  await browser.close();
}
process.exit(code);
