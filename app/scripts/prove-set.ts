// Proves the game files line and the set screen (docs/decisions.md D30, changes 6 and 7) in headless Chrome against the dev
// bridge, on SCRATCH settings and a COPY of a set. It accepts, undoes, makes a new set and saves a style line there.
//
//   bun scripts/prove-set.ts BASE SET_DIR OUT_DIR [--many SET_DIR] [--window 1440x900]
//
// SET_DIR: a set with one piece to judge (it is accepted here, and the accept undone) and at least two accepted ones.
// --many: a set of about thirty pieces: its pictures are made one at a time, the ones on screen first, with no 3D view and
// no other file read, and the scroll stays free meanwhile.
import puppeteer from "puppeteer-core";

const [base, set, out] = process.argv.slice(2);
const opt = (k: string) => (process.argv.includes(k) ? process.argv[process.argv.indexOf(k) + 1] : undefined);
if (!base || !set || !out) {
  console.error("usage: bun scripts/prove-set.ts BASE SET_DIR OUT_DIR [--many SET_DIR] [--window WxH]");
  process.exit(2);
}
const [width, height] = (opt("--window") ?? "1440x900").split("x").map(Number) as [number, number];
let code = 0;
const must = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) code = 1;
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
const call = async (cmd: string, args: object = {}) => (await fetch(`${base}/api/${cmd}`, { method: "POST", body: JSON.stringify(args) })).json();
type Piece = { asset: string; name: string; accepted: number | null; to_judge: number | null };

const browser = await puppeteer.launch({
  executablePath: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width, height, deviceScaleFactor: 1 },
});
try {
  const page = await browser.newPage();
  page.on("pageerror", (e) => must(false, `page error: ${e}`));
  const files: string[] = [];
  page.on("request", (r) => r.url().includes("/api/file?") && files.push(new URL(r.url()).searchParams.get("rel")!));
  await page.evaluateOnNewDocument(() => {
    // how many 3D drawing surfaces the page ever asks for, and how long it was ever held up
    const w = window as unknown as { gl: number; held: number };
    w.gl = 0;
    w.held = 0;
    const get = HTMLCanvasElement.prototype.getContext;
    const had = new WeakSet();
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, kind: string, ...a: unknown[]) {
      const c = (get as (...x: unknown[]) => unknown).call(this, kind, ...a);
      if (kind.startsWith("webgl") && c && !had.has(this)) {
        had.add(this);
        w.gl++;
      }
      return c as never;
    } as never;
    new PerformanceObserver((l) => {
      for (const e of l.getEntries()) w.held = Math.max(w.held, e.duration);
    }).observe({ type: "longtask", buffered: true });
  });
  const text = (sel: string) => page.$eval(sel, (e) => (e as HTMLElement).innerText.replace(/\s+/g, " ").trim()).catch(() => "");
  const says = (sel: string, words: string) => page.waitForFunction((s, w) => [...document.querySelectorAll<HTMLElement>(s)].some((e) => e.innerText.replace(/\s+/g, " ").includes(w)), { timeout: 30_000 }, sel, words);
  const press = (words: string, inside = "body") =>
    page.evaluate((w, s) => {
      const b = [...document.querySelectorAll<HTMLElement>(`${s} button, ${s} [role=tab], ${s} [role^=menuitem]`)].find((e) => e.innerText.trim().split("\n")[0] === w && e.checkVisibility());
      if (!b) throw new Error(`no button "${w}" in ${s}`);
      b.click();
    }, words, inside);
  const shot = async (name: string) => {
    const path = `${out}/${name}-${width}.png`;
    await wait(400);
    await page.screenshot({ path: path as `${string}.png` });
    const c = await page.evaluate(() => ({
      over: document.documentElement.scrollWidth > innerWidth || document.documentElement.scrollHeight > innerHeight,
      cut: [...document.querySelectorAll<HTMLElement>(".btn, .gmf, .dcb-under, .tpb-needs, .lnp-brief, .tpb")].filter((e) => e.checkVisibility() && (e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().right > innerWidth)).map((e) => e.className),
      yellow: [...document.querySelectorAll("button")].filter((b) => b.checkVisibility({ visibilityProperty: true }) && (getComputedStyle(b).backgroundImage + getComputedStyle(b).backgroundColor).includes("228, 240, 74")).length,
    }));
    must(!c.over && !c.cut.length && c.yellow <= 1, `shot ${path}: ${c.over ? "OVERFLOW" : "fits"}${c.cut.length ? `, cut off: ${c.cut.join(", ")}` : ""}, yellow buttons: ${c.yellow}`);
  };
  const open = async (hash: string) => {
    await page.goto("about:blank");
    files.length = 0;
    await page.goto(`${base}/#/${hash}`, { waitUntil: "domcontentloaded" });
  };
  const setHash = (s: string) => `set?set=${encodeURIComponent(s)}`;
  const pictures = () => page.waitForSelector(".pcs-list[data-ready]", { timeout: 120_000 });

  // ---- 6. game files ----
  const pieces = (await call("list_set", { set })) as Piece[];
  const judge = pieces.find((p) => p.to_judge != null)!;
  const name = (await call("read_set", { set })).name as string;
  await open(`asset?asset=${encodeURIComponent(judge.asset)}`);
  await page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
  await page.waitForSelector(".gmf");
  must((await text(".gmf")) === `Accept puts it in the ${name} set · Game files for s&box Unreal Roblox All files`, `before: "${await text(".gmf")}"`);
  await shot("1-before-accept");
  await page.click(".dcb-accept");
  await says(".gmf", `In the ${name} set`);
  must((await text(".gmf")) === `In the ${name} set · Game files for s&box Unreal Roblox All files`, `after Accept: "${await text(".gmf")}"`);
  must(!(await text("body")).includes("ResampleMode"), "nothing about Roblox until Roblox is pressed");
  await shot("2-accepted");
  // the bridge opens nothing and says where the folder is
  await press("Unreal", ".gmf");
  await says(".gmf-told", "Unreal files are here");
  must((await text(".gmf-told")).includes("/unreal"), `in a browser it says where: "${(await text(".gmf-told")).slice(0, 24)}..."`);
  await page.keyboard.press("Escape");
  // as the app's window answers: Finder opened it
  await page.setRequestInterception(true);
  const asWindow = (r: import("puppeteer-core").HTTPRequest) =>
    r.url().endsWith("/api/open_files") ? void r.respond({ contentType: "application/json", body: JSON.stringify({ folder: "x", opened: true }) }) : void r.continue();
  page.on("request", asWindow);
  await press("s&box", ".gmf");
  await wait(300);
  must((await page.$(".gmf-told")) === null, "s&box: the folder opens, and there is nothing to add");
  await press("Roblox", ".gmf");
  await says(".gmf-told", "Roblox files opened in Finder");
  must((await text(".gmf-told")).endsWith("After import, set ResampleMode to Pixelated."), `Roblox: "${await text(".gmf-told")}"`);
  // Finder in front takes the window's focus: the note is still there when the person is back
  await page.evaluate(() => window.dispatchEvent(new Event("blur")));
  await wait(300);
  must((await page.$(".gmf-told")) !== null, "it stays while the person is in Finder");
  await shot("3-roblox");
  await page.keyboard.press("Escape");
  await wait(250);
  must((await page.$(".gmf-told")) === null, "Escape closes it");
  page.off("request", asWindow);
  await page.setRequestInterception(false);
  await press("Undo", ".dcb");
  await says(".gmf", "Accept puts it in");

  // ---- 7. the set ----
  await page.click(".stn");
  await page.waitForSelector(".stn-menu");
  await shot("4-menu-on-asset");
  await page.keyboard.press("Escape");
  await wait(250);
  // by keyboard: Enter opens it on the open set, Enter goes there
  await page.focus(".stn");
  await page.keyboard.press("Enter");
  await wait(250);
  must((await page.evaluate(() => document.activeElement?.getAttribute("aria-checked"))) === "true", "the keyboard starts on the open set");
  await page.keyboard.press("Enter");
  await page.waitForSelector(".ssc");
  must(page.url().includes(setHash(set)), "the set's own row in its menu goes to the set");
  await open(setHash(set));
  await pictures();
  const cards = await page.$$eval(".pcs-card", (els) => els.map((e) => ({ name: e.querySelector(".pcs-name")!.textContent, words: e.querySelector(".pcs-words")!.textContent, needs: e.hasAttribute("data-needs"), pic: !!e.querySelector("img") })));
  must(cards.length === pieces.length && cards.every((c) => c.pic), `${cards.length} pieces, each with its picture`);
  must(cards[0]!.needs && cards[0]!.words === `Ready to judge · Version ${judge.to_judge}` && cards.slice(1).every((c) => !c.needs), `what waits comes first: ${cards.map((c) => `${c.name} (${c.words})`).join(", ")}`);
  must(files.length === pieces.length && files.every((f) => f.endsWith(".glb")), `read: ${files.length} models, nothing for Lineup or Sheets`);
  await shot("5-set");
  await page.click(".stn");
  await page.waitForSelector(".stn-menu");
  await shot("6-set-menu");
  await page.keyboard.press("Escape");
  await press("Lineup", ".lnp-tablist");
  await page.waitForSelector(".lnp-floor[data-ready]", { timeout: 60_000 });
  await shot("7-lineup");
  await press("Sheets", ".lnp-tablist");
  await page.waitForFunction((n) => document.querySelectorAll(".lnp-sheet img").length === n, { timeout: 30_000 }, pieces.length).catch(() => undefined);
  await shot("8-sheets");
  await press("Pieces", ".lnp-tablist");
  await page.waitForSelector(".pcs-card");
  await page.click(".pcs-card");
  await page.waitForSelector(".dcb");
  must(new URL(page.url()).hash.includes(`now=${judge.to_judge}`), "a piece opens on the version to judge");
  // a new set, its style, and back by the menu
  await press("New set", (await page.click(".stn"), await page.waitForSelector(".stn-menu"), ".stn-menu"));
  await says(".pcs-none", "Nothing in this set yet");
  const made = await text(".stn");
  await page.click(".lnp-brief-text");
  await page.keyboard.type("Rusty harbour metal, cold greens");
  await page.keyboard.press("Enter");
  await wait(400);
  const at = new URLSearchParams(new URL(page.url()).hash.split("?")[1]).get("set")!;
  must((await call("read_set", { set: at })).brief === "Rusty harbour metal, cold greens", `New set made "${made}", and Enter saves its style`);
  await shot("9-new-set");
  await page.click(".stn");
  await says(".stn-menu", name);
  await press(name, ".stn-menu");
  await page.waitForFunction((h) => decodeURIComponent(location.hash).includes(h), { timeout: 10_000 }, set);
  must(((await call("list_sets")) as { path: string }[])[0]!.path === set, "the menu goes back to the first set, and the app remembers it");

  // ---- thirty ----
  const many = opt("--many");
  if (many) {
    const n = ((await call("list_set", { set: many })) as Piece[]).length;
    const t = Date.now();
    await open(setHash(many));
    await page.waitForFunction((k) => document.querySelectorAll(".pcs-card").length === k, { timeout: 30_000 }, n);
    const listed = Date.now() - t;
    // the ones on screen have theirs before any further down
    await page.waitForFunction(() => {
      const seen = [...document.querySelectorAll(".pcs-card")].filter((e) => e.getBoundingClientRect().top < innerHeight - 20);
      return seen.every((e) => e.querySelector("img"));
    }, { timeout: 60_000 });
    const first = Date.now() - t;
    const early = await page.$$eval(".pcs-card", (els) => ({ on: els.filter((e) => e.getBoundingClientRect().top < innerHeight - 20).length, made: els.filter((e) => e.querySelector("img")).length }));
    must(early.made <= early.on + 2, `on screen first: ${early.on} in view, ${early.made} made`);
    await shot("10-thirty");
    await pictures();
    const all = Date.now() - t;
    const c = await page.evaluate(() => ({ gl: (window as unknown as { gl: number }).gl, held: Math.round((window as unknown as { held: number }).held), canvas: document.querySelectorAll("canvas").length }));
    must(files.length === n && c.gl === 1 && c.canvas === 0, `${n} pieces: ${files.length} files read, ${c.gl} small drawing surface, ${c.canvas} 3D views on the page`);
    console.log(`     cards after ${listed} ms, those in view pictured after ${first} ms, all after ${all} ms; the page was never held up longer than ${c.held} ms`);
    await page.$eval(".pcs .sfs-viewport", (e) => e.scrollTo(0, 1e6));
    await shot("11-thirty-end");
    // as many waiting: Needs you stays in the window and scrolls, with the wheel and with the keyboard
    await page.click(".tpb-needs");
    await page.waitForSelector(".tpb-needs-menu [role=menuitem]");
    await wait(400);
    const menu = () =>
      page.$eval(".tpb-needs-menu", (m) => {
        const r = m.getBoundingClientRect();
        const at = document.activeElement!.getBoundingClientRect();
        return { n: m.querySelectorAll("[role=menuitem]").length, bottom: Math.round(r.bottom), more: m.scrollHeight - m.clientHeight, top: Math.round(m.scrollTop), seen: at.top >= r.top && at.bottom <= r.bottom, squashed: [...m.querySelectorAll("[role=menuitem]")].some((e) => e.scrollHeight > e.clientHeight + 1), x: r.x + 60, y: r.y + 60 };
      });
    const m = await menu();
    must(m.bottom <= height && !m.squashed, `Needs you with ${m.n} entries ends at ${m.bottom} of ${height}, ${m.more} px to scroll`);
    await shot("13-needs-you");
    if (m.more > 0) {
      await page.mouse.move(m.x, m.y);
      await page.mouse.wheel({ deltaY: 200 });
      await wait(300);
      must((await menu()).top > 0, `the wheel scrolls it: ${(await menu()).top} px`);
      await page.keyboard.press("End");
      await wait(300);
      const e = await menu();
      must(e.seen && e.top >= e.more - 8, `End goes to the last one, in sight: ${e.top} of ${e.more} px`);
      await shot("14-needs-you-end");
    }
    await page.keyboard.press("Escape");
    await wait(300);

    await press("Lineup", ".lnp-tablist");
    await page.waitForSelector(".lnp-floor[data-ready]", { timeout: 120_000 });
    await page.waitForSelector(".lnp-many", { timeout: 10_000 });
    must((await page.$$(".lnp-labels li")).length === 0 && (await text(".lnp-off")).includes("The Pieces tab has their names"), `a full floor prints no names: "${await text(".lnp-off")}"`);
    await shot("12-thirty-lineup");
  }
} catch (e) {
  must(false, `stopped: ${e}`);
  await (await browser.pages()).at(-1)?.screenshot({ path: `${out}/stopped-${width}.png` });
} finally {
  await browser.close();
}
process.exit(code);
