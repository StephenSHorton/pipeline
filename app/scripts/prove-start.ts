// Proves the first Make (docs/decisions.md D30, change 1) end to end in headless Chrome against the dev bridge, on new
// SCRATCH settings: Accept all, the start screen, a Make refused for want of models and made again once they are ready,
// the set the app makes for it, the paperclip, a drop anywhere on the window, notes kept per asset, the agreements
// coming back, and opening a set.
//
//   bun scripts/prove-start.ts BRIDGE MODEL.glb SCRATCH_DIR OUT_DIR PORT [--window 1440x900]
//
// It starts its own bridge (PORT), Vite (PORT + 1) and download server (PORT + 2, tiny made-up files) and stops them.
// SCRATCH_DIR must not exist yet. No model runs and nothing is downloaded from outside: the scratch checkout has a
// stand-in bin/make-asset that copies MODEL.glb, so the pictures of versions say nothing about what a make gives.
import { createHash } from "node:crypto";
import { chmodSync, cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import puppeteer from "puppeteer-core";

const [bridgeBin, model, scratchArg, out, portArg] = process.argv.slice(2);
const at = process.argv.indexOf("--window");
const [width, height] = (at >= 0 ? process.argv[at + 1]! : "1440x900").split("x").map(Number) as [number, number];
if (!bridgeBin || !model || !scratchArg || !out || !portArg || existsSync(scratchArg)) {
  console.error("usage: bun scripts/prove-start.ts BRIDGE MODEL.glb NEW_SCRATCH_DIR OUT_DIR PORT [--window WxH]");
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

// ---- a scratch checkout: the real registry and licences, with one tiny file per model ----
const repo = resolve(import.meta.dir, "../..");
const checkout = join(scratch, "checkout");
const cfg = join(scratch, "cfg");
for (const d of [join(checkout, "bin"), cfg, out]) mkdirSync(d, { recursive: true });
for (const d of ["stages/flow.json", "stages/models.json", "licences"]) cpSync(join(repo, d), join(checkout, d), { recursive: true });
const regFile = join(checkout, "stages/models.json");
const reg = JSON.parse(readFileSync(regFile, "utf8")) as { models: { id: string; licence: { text: string; sha256: string }; files: { path: string; size: number; sha256: string }[] }[] };
const sha = (s: string) => createHash("sha256").update(s).digest("hex");
for (const m of reg.models) m.files = m.files.slice(0, 1).map((f) => ({ ...f, size: f.path.length, sha256: sha(f.path) }));
const saveReg = () => writeFileSync(regFile, JSON.stringify(reg, null, 2));
saveReg();
writeFileSync(
  join(checkout, "bin/make-asset"),
  `#!/bin/sh\nasset=$1\nwhile [ $# -gt 0 ]; do [ "$1" = --out ] && out=$2; shift; done\necho "+ sculta reduce x"; sleep 1\ncp "${resolve(model)}" "$out/$(basename "$asset").glb"\necho "  ok    stand-in"\n`,
);
for (const f of ["trellis-cli", "python"]) writeFileSync(join(scratch, f), "");
const settings = join(cfg, "settings.json");
writeFileSync(settings, JSON.stringify({ pipeline: checkout, py: "/bin/sh", note_agent: "off", trellis_cli: join(scratch, "trellis-cli"), concept_py: join(scratch, "python") }));

const hf = Bun.serve({ port: port + 2, hostname: "127.0.0.1", fetch: (r) => new Response(decodeURIComponent(new URL(r.url).pathname).split("/resolve/")[1]!.split("/").slice(1).join("/")) });
const bridge = Bun.spawn([resolve(bridgeBin), "--port", String(port), "--settings", settings, "--allow-accept"], {
  env: { ...process.env, PIPELINE_HF_BASE: `http://127.0.0.1:${port + 2}`, HF_HOME: join(scratch, "hf") },
  stdout: "ignore",
  stderr: Bun.file(join(scratch, "bridge.log")),
});
const vite = Bun.spawn(["bun", "node_modules/vite/bin/vite.js", "--port", String(port + 1), "--host", "127.0.0.1"], {
  cwd: resolve(import.meta.dir, ".."),
  env: { ...process.env, PIPELINE_BRIDGE: String(port) },
  stdout: "ignore",
  stderr: Bun.file(join(scratch, "vite.log")),
});
const base = `http://127.0.0.1:${port + 1}`;
const call = async (cmd: string, args: object = {}) => (await fetch(`${base}/api/${cmd}`, { method: "POST", body: JSON.stringify(args) })).json();
for (let i = 0; i < 100 && !(await fetch(`${base}/api/making`, { method: "POST", body: "{}" }).then((r) => r.ok, () => false)); i++) await wait(100);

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
  const value = (sel: string) => page.$eval(sel, (e) => (e as HTMLInputElement).value).catch(() => null);
  const focus = () => page.evaluate(() => [document.activeElement?.className, (document.activeElement as HTMLElement)?.innerText].join(" ").trim());
  const says = (sel: string, words: string) => page.waitForFunction((s, w) => (document.querySelector(s) as HTMLElement | null)?.innerText.includes(w), { timeout: 20_000 }, sel, words);
  const idle = async () => {
    while (await call("making")) await wait(100);
    await wait(300);
  };
  const shot = async (name: string) => {
    const path = join(out, `${name}-${width}.png`);
    await wait(250);
    await page.screenshot({ path: path as `${string}.png` });
    const c = await page.evaluate(() => ({
      over: document.documentElement.scrollWidth > document.documentElement.clientWidth || document.documentElement.scrollHeight > document.documentElement.clientHeight || [...document.querySelectorAll(".agr, .stm")].some((e) => e.scrollHeight > e.clientHeight),
      yellow: [...document.querySelectorAll("button")].filter((b) => b.checkVisibility({ visibilityProperty: true }) && (getComputedStyle(b).backgroundImage + getComputedStyle(b).backgroundColor).includes("228, 240, 74")).map((b) => b.textContent),
    }));
    must(!c.over && c.yellow.length <= 1, `shot ${path}: ${c.over ? "OVERFLOW" : "fits"}, yellow: ${c.yellow.join(", ") || "none"}`);
  };
  const sets = join(cfg, "sets");

  // loading the licences: nothing but the ground, no hairline
  const held: (() => void)[] = [];
  let hold = true;
  await page.setRequestInterception(true);
  page.on("request", (r) => {
    if (hold && r.url().endsWith("/api/licences_due")) held.push(() => void r.continue());
    else void r.continue();
  });
  await page.goto(`${base}/#/`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("main[aria-busy]");
  must(await page.$eval("main[aria-busy]", (e) => getComputedStyle(e).borderTopWidth === "0px" && !e.childElementCount), "while the licences load: no hairline, nothing drawn");
  hold = false;
  for (const go of held) go();
  await page.waitForSelector(".agr .btn[data-variant=primary]");
  const acceptAll = () => page.click(".agr .btn[data-variant=primary]");
  await acceptAll();

  // nothing open: the Make field in the middle, with the keyboard in it
  await page.waitForSelector(".stm-words");
  await wait(200);
  must((await focus()).startsWith("stm-words"), `after Accept all the keyboard is in "${(await focus()).slice(0, 20)}"`);
  must((await page.$(".tpb-words")) === null, "no second Make field in the top bar");
  await shot("1-start");
  await page.keyboard.type("an old wooden barrel cart");
  await shot("2-start-typed");
  await page.keyboard.press("Enter");
  await says(".stm-say", "to download first");
  must((await value(".stm-words")) === "an old wooden barrel cart", `refused "${await text(".stm-say")}", and the words stay`);
  must(!existsSync(sets), "a refused make leaves no set");
  await shot("3-start-refused");
  await page.click(".stm-say button");
  await page.waitForSelector(".lcp");
  must((await value(".tpb-words")) === "an old wooden barrel cart", "Settings: the same words are in the top bar");
  await shot("4-settings");
  await page.click(".tpb-settings");
  await page.waitForSelector(".stm-words");
  const due = (await call("list_models")).filter((m: { id: string }) => ["trellis2", "dinov3", "birefnet", "qwen-image-2512"].includes(m.id));
  await call("install_models", { ids: due.map((m: { id: string }) => m.id) });
  await says(".stm-say", "Make again");
  await shot("5-models-ready");

  // the first make: its set is made, and it starts
  await page.click(".stm-say button");
  await page.waitForSelector(".asc");
  const cart = join(sets, "My set/an-old-wooden-barrel-cart");
  must(existsSync(join(sets, "My set/set.json")) && existsSync(join(cart, "takes/1")), `made ${readdirSync(sets).join()}/${readdirSync(join(sets, "My set")).join(", ")}`);
  must((await value(".tpb-words")) === "", "the field is empty once the make started");
  await shot("6-first-make");
  await idle();
  await page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });

  // the paperclip: a real path reaches the core
  const png = join(scratch, "my hen.png");
  await page.screenshot({ path: png as `${string}.png` });
  const [chooser] = await Promise.all([page.waitForFileChooser(), page.click(".tpb-pick")]);
  await chooser.accept([png]);
  await page.waitForSelector(".fch");
  await call("install_models", { ids: ["qwen-image-edit-2511"] });
  while ((await call("list_models")).find((m: { id: string }) => m.id === "qwen-image-edit-2511").state !== "ready") await wait(100);
  await shot("7-picked");
  await page.click(".tpb-go");
  await page.waitForFunction(() => location.hash.includes("my-hen"), { timeout: 10_000 });
  const hen = join(sets, "My set/my-hen");
  must(readFileSync(join(hen, "reference.png")).equals(readFileSync(png)), "the picture chosen with the paperclip is the new asset's reference, in the same set");
  must(await page.$eval(".app", () => !document.querySelector(".fch")), "the field is empty again");
  await idle();

  // a drop: over the window the field says so, anywhere it lands it goes in the field
  const drag = (type: string) =>
    page.evaluate(
      (t, b64) => {
        const d = new DataTransfer();
        d.items.add(new File([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], "crate.glb"));
        document.querySelector(".asc")!.dispatchEvent(new DragEvent(t, { dataTransfer: d, bubbles: true, cancelable: true }));
      },
      type,
      Buffer.from("glb").toString("base64"),
    );
  await drag("dragover");
  await page.waitForSelector(".tpb-drop[data-dragging]");
  await shot("8-dragging");
  await drag("drop");
  await page.waitForSelector(".fch");
  must((await text(".fch")) === "crate.glb" && (await page.$(".tpb-drop[data-dragging]")) === null, "dropped on the pictures, it is in the Make field");
  await page.click(".tpb-go");
  await page.waitForFunction(() => location.hash.includes("crate"), { timeout: 10_000 });
  must(existsSync(join(sets, "My set/crate/source.glb")), "and Make makes from it");
  await idle();

  // an unsent note and its pin stay with their asset
  const openAsset = async (dir: string) => {
    await page.evaluate((h) => (location.hash = h), `#/asset?asset=${encodeURIComponent(dir)}`);
    await page.waitForFunction((n) => document.querySelector(".tpb-crumb[aria-current]")?.getAttribute("title") === n && !!document.querySelector(".dcb-note"), { timeout: 10_000 }, dir.split("/").at(-1)!);
  };
  await openAsset(cart);
  await page.type(".dcb-note", "the wheels are too thin");
  await page.click(".dcb-pin-btn");
  await openAsset(hen);
  must((await value(".dcb-note")) === "", "another asset has its own, empty note");
  await page.evaluate((h) => (location.hash = h), `#/set?set=${encodeURIComponent(join(sets, "My set"))}`);
  await page.waitForSelector(".ssc");
  await openAsset(cart);
  must((await value(".dcb-note")) === "the wheels are too thin" && (await page.$$(".dcb-pin")).length === 1, "back on the first asset: the note and its pin are still there");
  await shot("9-note-kept");
  await page.waitForFunction(() => !(document.querySelector(".dcb-make") as HTMLButtonElement).disabled);
  await page.click(".dcb-make");
  await page.waitForFunction(() => (document.querySelector(".dcb-note") as HTMLInputElement)?.value === "", { timeout: 10_000 });
  must(true, "sending it clears it");
  await idle();

  // a licence that can no longer be read, while the app is open
  const dino = reg.models.find((m) => m.id === "dinov3")!.licence;
  const dinoFile = join(checkout, dino.text);
  const dinoWas = readFileSync(dinoFile, "utf8");
  await page.type(".tpb-words", "a milk churn");
  rmSync(dinoFile);
  await page.keyboard.press("Enter");
  await page.waitForSelector(".agr-bad");
  must((await focus()).includes("could not read its model licences"), `unreadable while open: "${await text(".agr-bad")}", the keyboard on its heading`);
  await shot("10-unreadable");
  await page.click(".agr .btn");
  await wait(400);
  must((await text(".agr h1")).startsWith("Pipeline could not") && (await focus()).endsWith("Try again"), "still unreadable: it stays, the keyboard on Try again");
  writeFileSync(dinoFile, dinoWas);
  await page.click(".agr .btn");
  await page.waitForFunction(() => !document.querySelector(".agr"));
  await wait(100);
  must((await value(".tpb-words")) === "a milk churn" && (await focus()).startsWith("tpb-words"), "readable again: the app as it was, the keyboard back in the words");

  // an accept that cannot be saved, then a list that changed meanwhile
  const change = (k: number) => {
    const t = `${dinoWas}\nChanged for a test, ${k}.\n`;
    writeFileSync(dinoFile, t);
    dino.sha256 = sha(t);
    saveReg();
  };
  change(1);
  await page.keyboard.press("Enter");
  await page.waitForSelector(".agr-link");
  chmodSync(cfg, 0o555);
  await acceptAll();
  await page.waitForSelector(".agr-bad");
  const bad = await text(".agr-bad");
  must(bad.startsWith("Pipeline could not save your answer") && !bad.includes("Permission"), `not saved: "${bad}"`);
  must((await focus()).endsWith("Accept all"), "the keyboard stays on Accept all");
  await shot("11-not-saved");
  await page.click(".dtl-go");
  await wait(250);
  must((await text(".dtl-text")).includes("Permission denied"), "the tool's own words are under Details");
  await shot("12-not-saved-details");
  chmodSync(cfg, 0o755);
  change(2);
  await acceptAll();
  await says(".agr-bad", "press Accept all again");
  must(true, `changed meanwhile: "${await text(".agr-bad")}"`);
  await shot("13-list-changed");
  await acceptAll();
  await page.waitForFunction(() => !document.querySelector(".agr"));
  await wait(100);
  must((await focus()).startsWith("tpb-words") && (await value(".tpb-words")) === "a milk churn", "accepted: back where it was");

  // the last asset is gone: its set opens; nothing left: the start screen, and the link opens a set
  const fresh = async () => {
    await page.goto("about:blank");
    await page.goto(`${base}/#/`, { waitUntil: "domcontentloaded" });
  };
  rmSync(cart, { recursive: true });
  await fresh();
  await page.waitForSelector(".ssc");
  must(page.url().includes("/set?"), "the last asset is gone: its set opens");
  const farm = join(scratch, "farm");
  cpSync(join(sets, "My set"), farm, { recursive: true });
  rmSync(sets, { recursive: true });
  await fresh();
  await page.waitForSelector(".stm-open");
  let folder = checkout;
  page.on("dialog", (d) => void d.accept(folder));
  await page.click(".stm-open");
  await says(".stm-say", "There are no assets in");
  must(true, `a wrong folder: "${await text(".stm-say")}"`);
  await shot("14-wrong-folder");
  folder = farm;
  await page.click(".stm-open");
  await page.waitForSelector(".ssc");
  // the copy kept its set.json, so its name
  await says(".tpb-crumbs", "My set");
  must(page.url().includes(encodeURIComponent(farm)), `opened: ${await text(".tpb-crumbs")}, at the folder picked`);
  await shot("15-opened-set");
} catch (e) {
  must(false, `stopped: ${e}`);
} finally {
  chmodSync(cfg, 0o755);
  await browser.close();
  bridge.kill();
  vite.kill();
  await Promise.all([bridge.exited, vite.exited, hf.stop(true)]);
}
process.exit(code);
