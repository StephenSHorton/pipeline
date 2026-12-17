// Proves real heights on the screens (docs/decisions.md D31) in headless Chrome: the Lineup with every piece at its height,
// and the height on the asset screen, read, changed, refused and followed into the game files by the real exporter.
// It starts its own bridge and Vite, on new settings and a COPY of each piece's accepted version. No model runs.
//
//   bun scripts/prove-heights.ts BRIDGE SET_DIR NEW_SCRATCH_DIR OUT_DIR PORT --py PYTHON --heights m,m,... [--window 1440x900] [--ask]
//
// SET_DIR is only read: a set whose accepted pieces, in the order of their names, get --heights. Two are treated apart: the
// first is left unknown at the start, the tallest is set by typing on its asset screen. --ask: the real note agent guesses all
// of them first (one question, on the copy), and the Lineup is drawn with its answers too.
import { cpSync, existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { basename, join, resolve } from "node:path";
import puppeteer, { type Page } from "puppeteer-core";
import { heightWords } from "../src/kit/height/height";

const [bridgeBin, from, scratchArg, out, port] = process.argv.slice(2);
const opt = (k: string) => (process.argv.includes(k) ? process.argv[process.argv.indexOf(k) + 1] : undefined);
const want = (opt("--heights") ?? "").split(",").map(Number);
const [width, height] = (opt("--window") ?? "1440x900").split("x").map(Number) as [number, number];
const py = opt("--py");
if (!bridgeBin || !from || !scratchArg || !out || !port || !py || !want.every((m) => m > 0) || existsSync(scratchArg)) {
  console.error("usage: bun scripts/prove-heights.ts BRIDGE SET_DIR NEW_SCRATCH_DIR OUT_DIR PORT --py PYTHON --heights m,m,... [--window WxH] [--ask]");
  process.exit(2);
}
const scratch = resolve(scratchArg);
let code = 0;
const must = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) code = 1;
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
mkdirSync(out, { recursive: true });

// ---- the copy: what the screens and the exporters read of each accepted version, not what it was made with ----
const LEFT = ["work", "generate", "source"];
const copySet = (to: string) => {
  mkdirSync(to, { recursive: true });
  if (existsSync(join(from, "set.json"))) cpSync(join(from, "set.json"), join(to, "set.json"));
  for (const name of readdirSync(from).sort()) {
    const takes = join(from, name, "takes");
    if (!existsSync(takes)) continue;
    const n = readdirSync(takes)
      .filter((v) => existsSync(join(takes, v, "version.json")) && JSON.parse(readFileSync(join(takes, v, "version.json"), "utf8")).accepted)
      .sort((a, b) => Number(b) - Number(a))[0];
    if (!n) continue;
    cpSync(join(from, name, "settings.json"), join(to, name, "settings.json"));
    cpSync(join(takes, n), join(to, name, "takes", n), { recursive: true, filter: (p) => !LEFT.some((l) => p === join(takes, n, l)) });
  }
  return to;
};
const set = copySet(join(scratch, "sets/farm"));
const assets = readdirSync(set).sort().filter((d) => existsSync(join(set, d, "takes"))).map((d) => join(set, d));
if (assets.length !== want.length) throw new Error(`${assets.length} accepted pieces, ${want.length} heights`);

const start = async (p: number, dir: string, settings: object) => {
  mkdirSync(dir, { recursive: true });
  writeFileSync(join(dir, "settings.json"), JSON.stringify({ pipeline: resolve(import.meta.dir, "../.."), py, ...settings }));
  const bridge = Bun.spawn([resolve(bridgeBin), "--port", String(p), "--settings", join(dir, "settings.json"), "--allow-accept"], { stdout: "ignore", stderr: Bun.file(join(dir, "bridge.log")) });
  const vite = Bun.spawn(["bun", "node_modules/vite/bin/vite.js", "--port", String(p + 1), "--host", "127.0.0.1"], { cwd: resolve(import.meta.dir, ".."), env: { ...process.env, PIPELINE_BRIDGE: String(p) }, stdout: "ignore", stderr: Bun.file(join(dir, "vite.log")) });
  const base = `http://127.0.0.1:${p + 1}`;
  const call = async (cmd: string, args: object = {}) => (await fetch(`${base}/api/${cmd}`, { method: "POST", body: JSON.stringify(args) })).json();
  const close = async () => (bridge.kill(), vite.kill(), await Promise.all([bridge.exited, vite.exited]));
  const up = () => fetch(`${base}/api/making`, { method: "POST", body: "{}" }).then((r) => r.ok, () => false);
  for (let i = 0; i < 150 && !(await up()); i++) await wait(100);
  if (!(await up())) {
    await close();
    throw new Error(`the bridge or Vite did not start: see ${dir}`);
  }
  const due = (await call("licences_due")) as { models: { id: string; licence: { sha256: string } }[] };
  await call("accept_licences", { licences: due.models.map((m) => ({ id: m.id, sha256: m.licence.sha256 })) });
  return { base, call, close };
};

const browser = await puppeteer.launch({
  executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width, height, deviceScaleFactor: 1 },
});
let no = 0;
const shot = async (page: Page, name: string) => {
  const path = `${out}/${++no}-${name}-${width}.png`;
  await wait(500);
  await page.screenshot({ path: path as `${string}.png` });
  const c = await page.evaluate(() => ({
    over: document.documentElement.scrollWidth > innerWidth || document.documentElement.scrollHeight > innerHeight,
    cut: [...document.querySelectorAll<HTMLElement>(".btn, .gmf, .dcb-under, .hgt, .hgt-btn, .hgt-val, .lnp-tall, .lnp-off")].filter((e) => e.checkVisibility() && (e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().right > innerWidth)).map((e) => e.className),
  }));
  must(!c.over && !c.cut.length, `shot ${path}: ${c.over ? "OVERFLOW" : "fits"}${c.cut.length ? `, cut off: ${c.cut.join(", ")}` : ""}`);
};
const text = (page: Page, sel: string) => page.$eval(sel, (e) => (e as HTMLElement).innerText.replace(/\s+/g, " ").trim()).catch(() => "");
const says = (page: Page, sel: string, words: string) =>
  page.waitForFunction((s, w) => [...document.querySelectorAll<HTMLElement>(s)].some((e) => e.innerText.replace(/\s+/g, " ").includes(w)), { timeout: 60_000 }, sel, words);

/** How tall each piece is on screen, in px, from a picture of the page: the stretch over its name that is not floor or wall. */
const drawn = (page: Page, picture: string, mids: number[]) =>
  page.evaluate(async (src, at) => {
    const img = new Image();
    img.src = src;
    await img.decode();
    const k = document.createElement("canvas");
    [k.width, k.height] = [img.width, img.height];
    const x = k.getContext("2d")!;
    x.drawImage(img, 0, 0);
    const v = document.querySelector(".lnp-view")!.getBoundingClientRect();
    const [left, w, h] = [Math.ceil(v.left) + 2, Math.floor(v.width) - 4, Math.floor(v.height) - 4];
    const { data } = x.getImageData(left, Math.ceil(v.top) + 2, w, h);
    // the floor and the wall are plain dark greys; a model is coloured, or lighter
    const column = (i: number) => {
      const l: number[] = [];
      for (let j = 0; j < h; j++) {
        const [r, g, b] = data.slice((j * w + i) * 4);
        if (Math.max(r!, g!, b!) >= 85 || Math.max(r!, g!, b!) - Math.min(r!, g!, b!) > 8) l.push(j);
      }
      return l;
    };
    return at.map((mid) => {
      const rows: number[] = [];
      // out from the middle to the first bare stretch on each side
      for (const step of [1, -1])
        for (let i = Math.round(mid) - left, bare = 0; bare < 8 && i >= 0 && i < w; i += step) {
          const l = column(i);
          bare = l.length ? 0 : bare + 1;
          if (l.length) rows.push(l[0]!, l.at(-1)!);
        }
      return Math.max(...rows) - Math.min(...rows) + 1;
    });
  }, picture, mids);

type Label = { name: string; tall: string; left: number; right: number; mid: number };
const labels = (page: Page): Promise<Label[]> =>
  page.$$eval(".lnp-labels li:not([hidden])", (ls) => ls.map((l) => {
    const r = l.querySelector(".lnp-piece")!.getBoundingClientRect();
    return { name: l.querySelector(".lnp-name")!.textContent!, tall: l.querySelector(".lnp-tall")!.textContent!, left: r.left, right: r.right, mid: (r.left + r.right) / 2 };
  }));
const lineup = async (page: Page, base: string, dir: string) => {
  await page.goto("about:blank");
  await page.goto(`${base}/#/set?set=${encodeURIComponent(dir)}`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".pcs-card");
  await page.evaluate(() => [...document.querySelectorAll<HTMLElement>(".lnp-tab")].find((t) => t.innerText === "Lineup")!.click());
  await page.waitForSelector(".lnp-floor[data-ready] .lnp-labels[data-laid]", { timeout: 60_000 });
  await wait(300);
};
const apart = (l: Label[]) => l.every((a, i) => i === 0 || l[i - 1]!.right <= a.left) && l[0]!.left >= 0 && l.at(-1)!.right <= width;

let mac: Awaited<ReturnType<typeof start>> | null = null;
let asked: Awaited<ReturnType<typeof start>> | null = null;
try {
  const page = await browser.newPage();
  page.on("pageerror", (e) => must(false, `page error: ${e}`));
  type Piece = { asset: string; name: string; height: { metres: number | null; by: string | null } };

  mac = await start(Number(port), join(scratch, "cfg"), { note_agent: "off" });
  const { base, call } = mac;
  const tallest = want.indexOf(Math.max(...want));
  // everything but the first has the height that was asked for; the first's is not known (an agent could not tell)
  for (const [i, a] of assets.entries()) {
    if (i === 0) writeFileSync(join(a, "height.json"), JSON.stringify({ metres: null, by: "guess", said_by: "Claude Code", at: "" }));
    else if (i !== tallest) await call("set_height", { asset: a, metres: want[i] });
    else writeFileSync(join(a, "height.json"), JSON.stringify({ metres: 2.1, by: "guess", said_by: "Claude Code", at: "" }));
  }

  // ---- a piece with no height ----
  await lineup(page, base, set);
  must((await text(page, ".lnp-unsized")).includes("has no height yet, so it stands at the size it was made, not the real one"), `one has no height: "${await text(page, ".lnp-unsized")}"`);
  await shot(page, "lineup-one-unknown");

  // ---- the asset screen: a guess, changed by keyboard ----
  const open = async (i: number) => {
    await page.goto("about:blank");
    await page.goto(`${base}/#/asset?asset=${encodeURIComponent(assets[i]!)}`, { waitUntil: "domcontentloaded" });
    await page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
    await page.waitForSelector(".hgt-btn:not([disabled])");
    await wait(300);
  };
  const type = async (words: string) => {
    await page.click(".hgt-field", { count: 3 });
    await page.keyboard.type(words);
    await wait(60);
  };
  await open(tallest);
  const tall = want[tallest]!;
  must((await text(page, ".hgt")).startsWith("About 2.1 m tall") && (await text(page, ".hgt-who")) === "The app's guess", `a guess says so: "${await text(page, ".hgt")}"`);
  must((await text(page, ".hgt-files")).includes("game files are still"), `its files: "${await text(page, ".hgt-files")}"`);
  await shot(page, "asset-a-guess");
  await page.focus(".hgt-btn");
  await page.keyboard.press("Enter");
  await page.waitForSelector(".hgt-field");
  must(await page.$eval(".hgt-field", (e) => document.activeElement === e && (e as HTMLInputElement).value === "2.1 m" && (e as HTMLInputElement).selectionEnd === 5), "Enter opens the field on the height, all of it selected");
  const cm = String(Math.round(tall * 100));
  await page.keyboard.type(cm);
  await page.keyboard.press("Enter");
  await wait(100);
  must((await text(page, ".hgt-say")) === `${cm} cm or ${cm} m? Add the unit`, `a number that could be either is asked about: "${await text(page, ".hgt-say")}"`);
  await page.keyboard.type(" cm");
  await wait(100);
  must((await text(page, ".hgt-say")) === `That is ${heightWords(tall)}`, `it says what it reads: "${await text(page, ".hgt-say")}"`);
  await shot(page, "asset-typing");
  await page.keyboard.press("Enter");
  await says(page, ".hgt-files", "Writing Version");
  must((await text(page, ".hgt-val")) === `${heightWords(tall)} tall` && (await text(page, ".hgt-who")) === "You set this", `saved: "${await text(page, ".hgt")}"`);
  must(await page.evaluate(() => document.activeElement?.classList.contains("hgt-btn") === true), "the keyboard is back on the height");
  await shot(page, "asset-writing");
  await says(page, ".hgt-files", "game files are this tall");
  await shot(page, "asset-files-right");
  const files = async (i: number) => ((await call("list_versions", { asset: assets[i] })) as { files: { height: number; state: string } }[]).at(-1)!.files;
  const f = await files(tallest);
  must(f.state === "right" && Math.abs(f.height - tall) < 1e-6, `the files' own manifests say ${f.height} m, ${f.state}`);

  // Escape keeps it, leaving saves it, feet are read
  await page.keyboard.press("Enter");
  await page.waitForSelector(".hgt-field");
  await page.keyboard.type("3 m");
  await page.keyboard.press("Escape");
  await wait(200);
  must((await text(page, ".hgt-val")) === `${heightWords(tall)} tall`, "Escape puts it back");
  await page.click(".hgt-btn");
  await page.waitForSelector(".hgt-field");
  await type("6 ft 2");
  must((await text(page, ".hgt-say")) === "That is 1.88 m", "6 ft 2 is read as 1.88 m");
  await page.click(".vcol-head");
  await says(page, ".hgt-val", "1.88 m tall");
  must(true, "a press elsewhere saves it");

  // a number that could be either, and a press elsewhere: it stays, and says it was not saved
  await page.click(".hgt-btn");
  await page.waitForSelector(".hgt-field");
  await page.keyboard.type("170");
  await wait(100);
  must((await text(page, ".hgt-say")) === "170 cm or 170 m? Add the unit", `asked while it is typed: "${await text(page, ".hgt-say")}"`);
  await page.click(".vcol-head");
  await wait(300);
  must((await text(page, ".hgt-say")) === "Not saved yet. 170 cm or 170 m? Add the unit" && (await page.$eval(".hgt-field", (e) => (e as HTMLInputElement).value)) === "170", `left like that: "${await text(page, ".hgt-say")}"`);
  await shot(page, "asset-not-saved-yet");
  await page.focus(".hgt-field");
  await page.keyboard.press("Escape");
  await wait(200);
  must((await text(page, ".hgt-val")) === "1.88 m tall", "Escape puts the height back");
  await says(page, ".hgt-files", "game files are this tall");

  // a height, and at once a game file button: the files get it before they open
  const asks: string[] = [];
  const note = (q: { url(): string }) => void (/\/api\/(set_height|write_files|open_files)$/.test(q.url()) && asks.push(q.url().split("/").at(-1)!));
  const unreal = () => page.evaluate(() => {
    const b = [...document.querySelectorAll<HTMLElement>(".gmf-btn")].find((x) => x.innerText.trim() === "Unreal")!.getBoundingClientRect();
    return [b.x + b.width / 2, b.y + b.height / 2] as const;
  });
  page.on("request", note);
  await page.click(".hgt-btn");
  await page.waitForSelector(".hgt-field");
  await page.keyboard.type("1.5 m");
  await page.mouse.click(...(await unreal()));
  await page.waitForSelector(".gmf-told", { timeout: 60_000 });
  const typed = await files(tallest);
  must(asks.join(" ") === "set_height write_files open_files" && typed.state === "right" && typed.height === 1.5, `1.5 m typed, then Unreal pressed: ${asks.join(", ")}; the files were ${typed.height} m, ${typed.state}, when the folder opened`);
  await shot(page, "asset-typed-then-unreal");
  asks.length = 0;
  await page.keyboard.press("Escape");
  await page.mouse.click(...(await unreal()));
  await page.waitForSelector(".gmf-told", { timeout: 60_000 });
  must(asks.join(" ") === "open_files", `files that are right are only opened: ${asks.join(", ")}`);
  page.off("request", note);
  await page.keyboard.press("Escape");
  await page.click(".hgt-btn");
  await page.waitForSelector(".hgt-field");
  await type(heightWords(tall));
  await page.keyboard.press("Enter");
  await says(page, ".hgt-files", "game files are this tall");

  // ---- not known: the files wait for a press, and get it before they open ----
  await open(0);
  must((await text(page, ".hgt-btn")).startsWith("Say how tall it is"), `not known: "${await text(page, ".hgt")}"`);
  await shot(page, "asset-unknown");
  // as a guess would come in: the height alone, with the files as they were
  writeFileSync(join(assets[0]!, "height.json"), JSON.stringify({ metres: want[0], by: "guess", said_by: "Claude Code", at: "" }));
  await open(0);
  must((await text(page, ".hgt-files")).includes("until you open them"), `"${await text(page, ".hgt-files")}"`);
  const old = await files(0);
  await page.evaluate(() => [...document.querySelectorAll<HTMLElement>(".gmf-btn")].find((b) => b.innerText.trim() === "Unreal")!.click());
  await says(page, ".hgt-files", "Writing Version");
  must((await page.$(".gmf-told")) === null, `while it is written it says so: "${await text(page, ".hgt-files")}"`);
  await says(page, ".gmf-told", "Unreal files are here");
  const fresh = await files(0);
  must(old.state === "old" && fresh.state === "right" && Math.abs(fresh.height - want[0]!) < 1e-6, `pressing Unreal wrote them first: ${old.height} m before, ${fresh.height} m when the folder opened`);
  // a write that fails says so, keeps the old ones, and they can still be opened
  writeFileSync(join(assets[0]!, "height.json"), JSON.stringify({ metres: want[0]! * 2, by: "guess", said_by: "Claude Code", at: "" }));
  const s0 = (await call("get_settings")) as object;
  await call("save_settings", { settings: { ...s0, py: "/usr/bin/false" } });
  await open(0);
  await page.evaluate(() => [...document.querySelectorAll<HTMLElement>(".gmf-btn")].find((b) => b.innerText.trim() === "Unreal")!.click());
  await says(page, ".msg-go", "Open them");
  await says(page, ".hgt-do", "Try again");
  must((await text(page, ".msg-go")) === `Open them at ${heightWords(want[0]!)}`, `a failure: "${await text(page, ".msg-say")}"`);
  await shot(page, "asset-write-failed");
  await page.click(".msg-go");
  await says(page, ".msg-text", "The files are in");
  await call("save_settings", { settings: s0 });
  await page.click(".hgt-do .btn");
  await says(page, ".hgt-files", "game files are this tall");
  must((await page.$(".hgt-do")) === null, "Try again writes them, and the failure is gone");
  await call("set_height", { asset: assets[0], metres: want[0] });
  await says(page, ".hgt-val", heightWords(want[0]!));
  must(true, "a height set elsewhere shows by itself");

  // ---- the Lineup at real heights ----
  await lineup(page, base, set);
  const l = await labels(page);
  const heights = new Map(((await call("list_set", { set })) as Piece[]).map((p) => [basename(p.asset), p.height.metres!]));
  const byLabel = l.map((x) => [...heights].find(([k]) => k.replace(/[-_]+/g, " ").toLowerCase() === x.name.toLowerCase())![1]);
  must(apart(l), `names apart: ${l.map((x) => `${x.name} ${x.tall}`).join(" | ")}`);
  must((await page.$(".lnp-unsized")) === null, "nothing is said about sizes when all are known");
  await shot(page, "lineup-real");
  const tallNow = async () => drawn(page, `data:image/png;base64,${await page.screenshot({ encoding: "base64" })}`, (await labels(page)).map((x) => x.mid));
  const px = await tallNow();
  // seen a little from above, a deep piece takes a little more than its height: one scale to within a sixth
  const each = px.map((x, i) => x / byLabel[i]!);
  must(Math.max(...each) / Math.min(...each) < 1.17, `one scale for all: ${l.map((x, i) => `${x.name} ${px[i]} px (${Math.round(each[i]!)} a metre)`).join(", ")}`);
  must(Math.min(...px) >= 48, `the smallest is ${Math.min(...px)} px tall`);

  // ---- closer, a notch at a time: only a name at or past the edge goes; turned, the line says what is so ----
  const box = (await (await page.$(".lnp-view"))!.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  const notches: number[] = [];
  for (let i = 1; i <= 6; i++) {
    await page.mouse.wheel({ deltaY: -100 });
    await wait(250);
    const near = await labels(page);
    notches.push(near.length);
    if (i === 1) await shot(page, "lineup-one-notch");
    const cut = await page.$$eval(".lnp-labels li:not([hidden]) .lnp-words", (ws) => ws.filter((w) => w.scrollWidth > w.clientWidth).length);
    if (cut) must(false, `notch ${i}: ${cut} "Version" cut off`);
    if ((await page.$(".lnp-many")) || (near.length > 0 && !apart(near))) must(false, `notch ${i}: names touch, leave the view or are all gone`);
  }
  must(notches[0]! >= l.length - 1 && notches.at(-1)! > 0, `names after each notch of zoom: ${notches.join(", ")} of ${l.length}`);
  for (let i = 0; i < 6; i++) await page.mouse.wheel({ deltaY: 100 });
  await wait(300);
  must((await labels(page)).length === l.length, "all of them again, zoomed back out");
  await page.mouse.down();
  await page.mouse.move(box.x + box.width / 2 + 250, box.y + box.height / 2 + 40, { steps: 5 });
  await page.mouse.up();
  await wait(300);
  must((await labels(page)).length > 0 || (await text(page, ".lnp-many")).startsWith("The pieces are too close together in this view"), `turned: ${(await labels(page)).length} names, "${await text(page, ".lnp-many")}"`);
  await shot(page, "lineup-turned");

  // ---- a set opened for the first time: the guesses come in while the Lineup is open (a stand-in for the agent) ----
  const heard = JSON.stringify({ heights: want.map((m, i) => ({ n: i + 1, height_m: m })) });
  await call("save_settings", { settings: { ...s0, note_agent: `cat > /dev/null; sleep 12; echo '${heard}'`, note_agent_name: "Claude Code" } });
  const fresh2 = copySet(join(scratch, "new/farm"));
  await lineup(page, base, fresh2);
  must((await text(page, ".lnp-unsized")).startsWith("The app is guessing how tall"), `while it guesses: "${await text(page, ".lnp-unsized")}"`);
  await shot(page, "lineup-guessing");
  const made = await tallNow();
  await page.waitForFunction(() => !document.querySelector(".lnp-unsized"), { timeout: 60_000 });
  await wait(500);
  const l2 = await labels(page);
  const grown = await tallNow();
  must(l2.every((x) => x.tall.startsWith("About")) && apart(l2), `they come in by themselves: ${l2.map((x) => x.tall).join(", ")}`);
  must(grown.every((x, i) => Math.abs(x - px[i]!) <= 4), `and the pieces take their sizes: ${made.join(", ")} px, then ${grown.join(", ")} px`);
  await call("set_height", { asset: join(fresh2, basename(assets[0]!)), metres: tall });
  await says(page, ".lnp-labels li:first-child .lnp-tall", heightWords(tall));
  await wait(500);
  const l3 = await labels(page);
  const big = await tallNow();
  must(apart(l3) && big[0]! / big[tallest]! > 0.85, `the first one at ${heightWords(tall)}: ${big.join(", ")} px, names apart`);
  await call("save_settings", { settings: s0 });

  // ---- what the agent itself says ----
  if (process.argv.includes("--ask")) {
    // one Vite at a time
    await mac.close();
    mac = null;
    const own = copySet(join(scratch, "asked/farm"));
    const two = (asked = await start(Number(port) + 2, join(scratch, "asked-cfg"), {}));
    const t = Date.now();
    let ps = (await two.call("list_set", { set: own })) as Piece[];
    while (ps.some((p) => p.height.by == null) && Date.now() - t < 130_000) {
      await wait(500);
      ps = (await two.call("list_set", { set: own })) as Piece[];
    }
    console.log(`     asked, ${Math.round((Date.now() - t) / 1000)} s: ${ps.map((p) => `${p.name} ${p.height.metres} (${(p.height as { said_by?: string }).said_by})`).join(", ")}`);
    await lineup(page, two.base, own);
    must(apart(await labels(page)), "names apart with the guesses");
    await shot(page, "lineup-own-guesses");
  }
} catch (e) {
  must(false, `stopped: ${e}`);
  await (await browser.pages()).at(-1)?.screenshot({ path: `${out}/stopped-${width}.png` });
} finally {
  await browser.close();
  await mac?.close();
  await asked?.close();
}
if (!code) rmSync(scratch, { recursive: true, force: true });
process.exit(code);
