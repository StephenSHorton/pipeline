// Proves the agreements screen (docs/decisions.md D29) end to end in headless Chrome against the dev bridge, on a
// SCRATCH settings folder, a SCRATCH checkout copy (bin/, stages/, licences/) and a COPY of an asset: the screen before
// anything else, each licence read and back, Accept all, landing where the app was heading, opening again without it,
// a refused make naming the missing models, one changed licence bringing back only that one (in front of the open app,
// and at the next start with an agent's show waiting), and a registry that cannot be read.
//
//   bun scripts/prove-agreements.ts BASE ASSET_DIR OUT_DIR CHECKOUT SETTINGS_FILE HF_PORT [--window 1440x900]
//
// Start the bridge with --allow-accept, PIPELINE_HF_BASE=http://127.0.0.1:HF_PORT and an empty HF_HOME: this script
// listens there and fails if anything is asked of it. It deletes the scratch accept records first and puts the scratch
// registry and licence back at the end.
import { createHash } from "node:crypto";
import { existsSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import puppeteer from "puppeteer-core";

const [base, asset, out, checkout, settings, hfPort] = process.argv.slice(2);
const at = process.argv.indexOf("--window");
const win = at >= 0 ? process.argv[at + 1]! : "1440x900";
if (!base || !asset || !out || !checkout || !settings || !hfPort) {
  console.error("usage: bun scripts/prove-agreements.ts BASE ASSET_DIR OUT_DIR CHECKOUT SETTINGS_FILE HF_PORT [--window WxH]");
  process.exit(2);
}
if (settings.includes("dev.pipeline.app")) {
  console.error("never on the app's own settings");
  process.exit(2);
}
const [width, height] = win.split("x").map(Number) as [number, number];
let code = 0;
const must = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) code = 1;
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const call = async (cmd: string, args: object = {}) => (await fetch(`${base}/api/${cmd}`, { method: "POST", body: JSON.stringify(args) })).json();
const records = join(dirname(settings), "licences-accepted.json");
const regFile = join(checkout, "stages/models.json");
const regWas = readFileSync(regFile, "utf8");
const reg = JSON.parse(regWas) as { models: { id: string; licence: { name: string; text: string; sha256: string } }[] };
const dino = join(checkout, "licences/dinov3.txt");
const dinoWas = readFileSync(dino, "utf8");
/** Add a line to the scratch DINOv3 text and pin its new hash in the scratch registry. */
const changeDino = (k: number) => {
  const text = `${dinoWas}\nChanged for a test, ${k}.\n`;
  writeFileSync(dino, text);
  reg.models.find((m) => m.id === "dinov3")!.licence.sha256 = createHash("sha256").update(text).digest("hex");
  writeFileSync(regFile, JSON.stringify(reg, null, 2));
};
const asked: string[] = [];
const hf = Bun.serve({ port: Number(hfPort), hostname: "127.0.0.1", fetch: (r) => (asked.push(r.url), new Response("", { status: 503 })) });
rmSync(records, { force: true });

const browser = await puppeteer.launch({
  executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width, height, deviceScaleFactor: 1 },
});
try {
  const page = await browser.newPage();
  page.on("pageerror", (e) => must(false, `page error: ${e}`));
  const api: string[] = [];
  page.on("request", (r) => {
    const u = new URL(r.url());
    if (u.pathname.startsWith("/api/")) api.push(u.pathname.slice(5));
  });
  // whatever of the app is ever put in the page, however briefly
  await page.evaluateOnNewDocument(() => {
    const w = window as unknown as { seen: string[] };
    w.seen = [];
    new MutationObserver(() => {
      for (const s of [".app", ".tpb", "canvas", "img", "input"]) if (document.querySelector(s) && !w.seen.includes(s)) w.seen.push(s);
    }).observe(document, { childList: true, subtree: true });
  });
  const text = (sel: string) => page.$eval(sel, (e) => (e as HTMLElement).innerText.replace(/\s+/g, " ").trim()).catch(() => "");
  const focus = () => page.evaluate(() => (document.activeElement as HTMLElement)?.innerText?.trim() ?? "");
  const rows = () => page.$$eval(".agr-link", (els) => els.map((e) => e.textContent));
  const shot = async (name: string) => {
    const path = `${out}/${name}-${width}.png`;
    await page.screenshot({ path: path as `${string}.png` });
    const c = await page.evaluate(() => {
      const a = document.querySelector(".agr");
      const d = document.documentElement;
      return {
        over: d.scrollWidth > d.clientWidth || d.scrollHeight > d.clientHeight || (!!a && a.scrollHeight > a.clientHeight),
        yellow: [...document.querySelectorAll("button")].filter((b) => b.checkVisibility({ visibilityProperty: true }) && (getComputedStyle(b).backgroundImage + getComputedStyle(b).backgroundColor).includes("228, 240, 74")).map((b) => b.textContent),
      };
    });
    must(!c.over && c.yellow.length <= 1, `shot ${path}: ${c.over ? "OVERFLOW" : "fits"}, yellow: ${c.yellow.join(", ") || "none"}`);
  };
  const open = async (hash: string) => {
    await page.goto("about:blank");
    api.length = 0;
    await page.goto(`${base}/${hash}`, { waitUntil: "domcontentloaded" });
  };
  const acceptAll = async () => {
    const b = await page.$(".agr .btn[data-variant=primary]");
    await b!.click();
    await page.waitForFunction(() => !document.querySelector(".agr"), { timeout: 10_000 });
  };
  const enc = encodeURIComponent(asset);
  const ns: number[] = (await call("list_versions", { asset })).map((v: { n: number }) => v.n);
  const [first, last] = [ns[0]!, ns.at(-1)!];
  const heading = `#/asset?asset=${enc}&before=${first}&now=${last}`;

  // the first start, on every route: the screen and nothing else, and nothing else asked of the core
  for (const h of ["#/", heading, `#/set?set=${encodeURIComponent(dirname(asset))}`, "#/settings"]) {
    await open(h);
    await page.waitForSelector(".agr");
    await wait(500);
    const seen = await page.evaluate(() => (window as unknown as { seen: string[] }).seen);
    must(seen.length === 0 && [...new Set(api)].join() === "licences_due", `${h.split("?")[0]}: only the agreements (of the app: ${seen.join(", ") || "nothing"}; asked: ${[...new Set(api)].join(", ")})`);
  }
  await open(heading);
  await page.waitForSelector(".agr");
  must((await rows()).length === 5, `it lists: ${(await rows()).join(" | ")}`);
  must((await focus()) === "Accept the licences to start", `focus starts on "${await focus()}"`);
  await shot("1-agreements");

  // each licence, word for word, and back
  for (const [i, name] of (await rows()).entries()) {
    await (await page.$$(".agr-link"))[i]!.click();
    await page.waitForSelector(".agr-reader pre");
    const l = reg.models.find((m) => m.licence.name === name)!.licence;
    const words = (s: string) => s.replace(/<\/?ins>|[#*\s]/g, "");
    const got = await page.$eval(".agr-reader pre", (e) => e.textContent ?? "");
    const want = readFileSync(join(checkout, l.text), "utf8");
    must(words(got) === words(want), `${name}: all ${want.length} characters of ${l.text}`);
    if (l.text.includes("dinov3")) await shot("2-licence-open");
    if (i % 2) await page.keyboard.press("Escape");
    else await page.click(".agr-reader .btn");
    await page.waitForSelector(".agr-list");
    must((await focus()) === name, `back on "${await focus()}"`);
  }

  // Accept all: one record per model, then the asset it was heading to
  must(!existsSync(records), "nothing recorded before Accept all");
  await acceptAll();
  await page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
  const recs = JSON.parse(readFileSync(records, "utf8")).accepted as { model: string; licence_sha256: string }[];
  must(recs.length === 6 && recs.every((r) => reg.models.find((m) => m.id === r.model)?.licence.sha256 === r.licence_sha256), `recorded: ${recs.map((r) => r.model).join(", ")}`);
  must(page.url().endsWith(heading), `landed on ${page.url().split("#")[1]!.split("?")[0]}, Versions ${first} and ${last}`);
  await shot("3-landed");
  await open(heading);
  await page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
  must((await page.$(".agr")) === null && !(await page.evaluate(() => document.body.innerText)).includes("Accept all"), "opened again without the screen");

  // Settings, and a make refused for want of models
  await open("#/settings");
  await page.waitForSelector(".lcp pre");
  await wait(300);
  must(!/agree|needs your ok/i.test(await text(".stg")), `Settings: ${await text(".mdl")}`);
  await shot("4-settings");
  await open(heading);
  await page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
  await page.type(".tpb-words", "a rusty lantern");
  await page.keyboard.press("Enter");
  await page.waitForSelector(".tpb-msg");
  await wait(300);
  must(/^4 models to download first: TRELLIS\.2, DINOv3, BiRefNet, Qwen-Image-2512 · Open Settings$/.test(await text(".tpb-msg")), `refused: "${await text(".tpb-msg")}"`);
  const cut = await page.$eval(".tpb-msg-text", (e) => e.scrollWidth > e.clientWidth || e.scrollHeight > e.clientHeight + 1);
  must(!cut, `the refusal is ${cut ? "CUT OFF" : "shown whole"}`);
  await shot("5-refused");
  await page.click(".tpb-msg-go");
  await page.waitForSelector(".lcp pre");
  await wait(300);
  must((await text(".lcp-head h2")) === "TRELLIS.2" && (await text(".lcp-foot .btn")).startsWith("Download ("), `Open Settings leads to ${await text(".lcp-head h2")}: ${await text(".lcp-foot .btn")}`);
  await shot("6-settings-needed");

  // one licence changes while the app is open: the next refused make brings back only that one, and keeps the words
  changeDino(1);
  await page.click(".tpb-go");
  await page.waitForSelector(".agr");
  must((await rows()).join() === "DINOv3 License", `changed while open, it lists: ${(await rows()).join(" | ")}`);
  for (let i = 0; i < 6; i++) await page.keyboard.press("Tab");
  must(await page.evaluate(() => !document.activeElement?.closest(".app")), "Tab never reaches the app behind it");
  await shot("7-changed");
  await acceptAll();
  must((await page.$eval(".tpb-words", (e) => (e as HTMLInputElement).value)) === "a rusty lantern", "the words are still in the Make field");
  must((await text(".tpb-msg")) === "", "the old refusal is gone");

  // changed between two starts, with an agent's show waiting: the app goes on to the show
  changeDino(2);
  await open("#/");
  await page.waitForSelector(".agr");
  must((await rows()).join() === "DINOv3 License", `at the next start, it lists: ${(await rows()).join(" | ")}`);
  await call("show", { asset, before: first, now: ns[1], by: "Pipeline Lead" });
  await wait(500);
  must((await page.$(".agr")) !== null && (await page.$(".app")) === null, "a show does not get past it");
  await acceptAll();
  await page.waitForFunction((w) => location.hash.includes(w), { timeout: 10_000 }, `before=${first}&now=${ns[1]}`);
  await page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
  must((await call("pending_show")).length === 0, `landed on the show: ${page.url().split("?")[1]!.split("&").slice(1).join(", ")}`);

  // a registry that cannot be read
  writeFileSync(regFile, "{");
  await open(heading);
  await page.waitForSelector(".agr-bad");
  must((await page.$(".app")) === null, `broken registry: "${await text(".agr-card")}"`);
  await shot("8-unreadable");
  writeFileSync(regFile, JSON.stringify(reg));
  await page.click(".agr .btn");
  await page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
  must(true, "Try again opens the app once it reads");
  must(asked.length === 0, `nothing was asked of the download server (${asked.length})`);
} catch (e) {
  must(false, `stopped: ${e}`);
} finally {
  writeFileSync(regFile, regWas);
  writeFileSync(dino, dinoWas);
  await browser.close();
  await hf.stop(true);
}
process.exit(code);
