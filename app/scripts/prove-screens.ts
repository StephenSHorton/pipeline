// Proves the app screens end to end in headless Chrome against the dev bridge, on a COPY of an asset folder
// (never Stephen's own; never a window on the desktop). Each phase takes shots into OUT and prints one timed line per
// step; every shot is checked for sideways overflow and for more than one yellow button.
//
//   bun scripts/prove-screens.ts BASE ASSET_DIR OUT_DIR PHASE [--note "words"] [--window 1440x900]
//
// Phases:
//   open     the asset's light table as it opens
//   make     type a note, pin the view, press "Make Version N from this note", then watch the step line until the
//            make ends (shot on every change). This runs the WHOLE flow: check nothing else heavy runs first.
//   judge    the light table after the make: light and turn move both tiles, then Accept
//   back     press "Go back to Version N" on the left tile with the keyboard: a new, marked version; the one left stays
//            beside it; then Accept and Undo. Go back, Accept and Undo are each refused once first (the answer is
//            faked in the page, nothing reaches the core): the press that goes through must clear the refusal
//   thumbs   the pictures in the versions list: rows keep their size from the first paint, the rows on screen get theirs
//            first, an orbit changes none of them, each row's name, typing a name finds its row, what each failed or
//            stopped version's tile says, no WebGL context or memory left over, and the longest the page was held up
//   compare  every pair --pairs names ("7-8,5-8,8-7"; default: the newest two): the headings, what stands under the two
//            pictures, the what-changed line and its lists; the Before / Now switch with the pointer and the keys; then, with
//            a running make faked in the page, Make new put in line and said so on its own line, and what the note's Make
//            would wait for
//   set      the set screen (the asset's parent folder)
//   size     the texture size pickers (D28): the top bar's menu, then the decision bar's, with another size picked by
//            keyboard (--size N, default 1024), kept by a refused make and dropped by showing another version. With --make,
//            Make is pressed with no note and watched to its end, then the version it was picked on says its own size
//   hold     type in the note, then an agent's `pipeline show` (POST /api/show) waits in the top bar; Show me opens it
import puppeteer, { type Page } from "puppeteer-core";

const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const [base, asset, out, phase] = process.argv.slice(2);
const opt = (k: string, d: string) => {
  const i = process.argv.indexOf(k);
  return i >= 0 ? process.argv[i + 1]! : d;
};
if (!base || !asset || !out || !phase) {
  console.error("usage: bun scripts/prove-screens.ts BASE ASSET_DIR OUT_DIR open|make|judge|back|thumbs|compare|set|size|hold [--note words] [--window WxH]");
  process.exit(2);
}
const t0 = Date.now();
const stamp = () => `${((Date.now() - t0) / 1000).toFixed(1).padStart(7)} s`;
const log = (s: string) => console.log(`${stamp()}  ${s}`);
const set = asset.replace(/\/+$/, "").replace(/\/[^/]+$/, "");
const assetUrl = (q = "") => `${base}/#/asset?asset=${encodeURIComponent(asset)}${q}`;
const call = async (cmd: string, args: object = {}) => {
  const r = await fetch(`${base}/api/${cmd}`, { method: "POST", body: JSON.stringify(args) });
  return r.json();
};

/** Shot plus the two layout checks every shot must pass. */
async function shot(page: Page, name: string) {
  const path = `${out}/${name}.png`;
  await page.screenshot({ path: path as `${string}.png` });
  const c = await page.evaluate(() => {
    const over = [...document.querySelectorAll<HTMLElement>("body *")]
      .filter((e) => e.scrollWidth > e.clientWidth + 1 && getComputedStyle(e).overflowX === "visible" && e.clientWidth > 0)
      .map((e) => e.className)
      .slice(0, 3);
    const yellow = [...document.querySelectorAll<HTMLElement>("button")].filter((b) => {
      const r = b.getBoundingClientRect();
      const st = getComputedStyle(b);
      return r.width > 0 && (st.backgroundImage + st.backgroundColor).includes("228, 240, 74");
    }).length;
    return { page: document.documentElement.scrollWidth > document.documentElement.clientWidth, over, yellow };
  });
  const bad = c.page || c.yellow > 1;
  log(`shot ${path}  overflow:${c.page ? "PAGE" : "none"}${c.over.length ? ` (inner: ${c.over.join(", ")})` : ""}  yellow buttons:${c.yellow}${bad ? "  <-- CHECK" : ""}`);
}

const ready = (page: Page) => page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
const text = (page: Page, sel: string) => page.$eval(sel, (e) => (e as HTMLElement).innerText).catch(() => "");

/** A tile's pixels, to show a control changed both tiles. */
async function tiles(page: Page): Promise<[string, string]> {
  const els = await page.$$(".twv-tile");
  const h = async (i: number) => {
    const b = await els[i]!.screenshot({ encoding: "base64" });
    return Bun.hash(b).toString(16);
  };
  return [await h(0), await h(1)];
}

const [width, height] = opt("--window", "1440x900").split("x").map(Number) as [number, number];
const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width, height, deviceScaleFactor: 1 },
});
let code = 0;
try {
  const page = await browser.newPage();
  page.on("pageerror", (e) => log(`page error: ${e}`));
  page.on("console", (m) => m.type() === "error" && !m.text().includes("404") && log(`console: ${m.text()}`));

  if (phase === "open") {
    await page.goto(assetUrl(), { waitUntil: "networkidle2" });
    await ready(page);
    log(`versions: ${(await text(page, ".vcol")).replace(/\s+/g, " ")}`);
    await shot(page, "a-open");
  }

  if (phase === "make") {
    const note = opt("--note", "The feathers read flat under a low light; give the baked relief more depth.");
    await page.goto(assetUrl(), { waitUntil: "networkidle2" });
    await ready(page);
    await page.click(".dcb-note");
    await page.keyboard.type(note);
    await page.click(".dcb-pin-btn");
    await shot(page, "b-note");
    const before = (await call("list_versions", { asset })).length;
    await page.click(".dcb-make");
    log(`pressed Make (${before} version(s) before)`);
    let last = "";
    let i = 0;
    for (;;) {
      await new Promise((r) => setTimeout(r, 1000));
      const making = await call("making");
      const steps = await page
        .$eval(".stl-steps", (e) => [...e.querySelectorAll("li")].map((li) => `${li.dataset.step === "done" ? "✓ " : li.dataset.step === "now" ? "> " : ""}${li.textContent}`).join(" · "))
        .catch(() => "");
      const row = (await text(page, ".vcol-row")).replace(/\s+/g, " ").trim();
      const now = `${steps} | ${row.slice(0, 40)}`;
      if (now !== last) {
        last = now;
        log(`step line: ${steps || "(none)"} | newest row: ${row.slice(0, 160)}`);
        await shot(page, `b-step-${String(++i).padStart(2, "0")}`);
      }
      if (!making) break;
    }
    const vs = await call("list_versions", { asset });
    const v = vs[vs.length - 1];
    log(`make ended: Version ${v.n} ${v.state}; checks ${JSON.stringify(v.checks)}; message ${v.message ?? "-"}`);
    log(`settings change: ${JSON.stringify(v.settings_change)}`);
    await new Promise((r) => setTimeout(r, 2000));
    await ready(page).catch(() => undefined);
    await shot(page, "b-ended");
    if (v.state !== "done") code = 1;
  }

  if (phase === "judge") {
    await page.goto(assetUrl(), { waitUntil: "networkidle2" });
    await ready(page);
    await new Promise((r) => setTimeout(r, 500));
    await shot(page, "c-pair");
    const t1 = await tiles(page);
    await page.focus('[aria-label="Light"]');
    for (let k = 0; k < 6; k++) await page.keyboard.press("PageUp");
    await new Promise((r) => setTimeout(r, 400));
    const t2 = await tiles(page);
    log(`light moved: before tile ${t1[0] !== t2[0] ? "changed" : "SAME"}, now tile ${t1[1] !== t2[1] ? "changed" : "SAME"}`);
    await shot(page, "c-light");
    await page.focus('[aria-label="Turn"]');
    for (let k = 0; k < 6; k++) await page.keyboard.press("PageUp");
    await new Promise((r) => setTimeout(r, 400));
    const t3 = await tiles(page);
    log(`turn moved: before tile ${t2[0] !== t3[0] ? "changed" : "SAME"}, now tile ${t2[1] !== t3[1] ? "changed" : "SAME"}`);
    await shot(page, "c-turn");
    log(`decision bar: ${(await text(page, ".dcb")).replace(/\s+/g, " ")}`);
    await page.click(".dcb-accept");
    await page.waitForFunction(() => document.querySelector(".dcb-accept")?.textContent?.includes("accepted"), { timeout: 10_000 });
    log(`after Accept: ${(await text(page, ".dcb")).replace(/\s+/g, " ")}`);
    await shot(page, "c-accepted");
  }

  if (phase === "back") {
    const focus = () => page.evaluate(() => document.activeElement?.getAttribute("aria-label") ?? (document.activeElement as HTMLElement)?.innerText?.replace(/\s+/g, " ") ?? "");
    const must = (ok: boolean, what: string) => {
      log(`${ok ? "ok  " : "FAIL"} ${what}`);
      if (!ok) code = 1;
    };
    const refused = () => page.$eval(".msg-say", (e) => e.textContent ?? "").catch(() => "");
    // the next call of `cmd` answers as the bridge answers a refusal; every later one goes through
    const refuse = new Map<string, string>();
    await page.setRequestInterception(true);
    page.on("request", (q) => {
      const cmd = new URL(q.url()).pathname.replace("/api/", "");
      const error = refuse.get(cmd);
      if (!error) return void q.continue();
      refuse.delete(cmd);
      void q.respond({ status: 400, contentType: "application/json", body: JSON.stringify({ error }) });
    });
    /** Press Enter on `sel` with `cmd` refused, and see the refusal in the top bar; focus must stay on the button. */
    const pressRefused = async (cmd: string, sel: string, why: string) => {
      refuse.set(cmd, why);
      await page.focus(sel);
      const on = await focus();
      await page.keyboard.press("Enter");
      await page.waitForSelector(".msg-say", { timeout: 10_000 });
      must((await refused()).includes(why), `refused, the line under it says "${await refused()}"`);
      must((await focus()) === on, `focus stays on "${await focus()}"`);
    };
    const labels = () => page.$$eval(".twv-label", (els) => els.map((e) => e.textContent));
    const vs: { n: number }[] = await call("list_versions", { asset });
    const now = vs[vs.length - 1]!.n;
    const to = Number(opt("--to", String(vs[vs.length - 2]!.n)));
    await page.goto(assetUrl(`&before=${to}&now=${now}`), { waitUntil: "networkidle2" });
    await ready(page);
    await new Promise((r) => setTimeout(r, 500));
    const size = await page.$$eval(".twv-view", (els) => els.map((e) => Math.round(e.getBoundingClientRect().height)));
    must(size[0] === size[1], `both views ${size[0]} px high`);
    await shot(page, "f-before");
    await page.focus(".twv-head .btn");
    must((await focus()) === `Go back to Version ${to}`, `the left tile offers "${await focus()}"`);
    await pressRefused("go_back_to_version", ".twv-head .btn", `${asset.split("/").pop()} has no Version ${to}`);
    await shot(page, "f-refused");
    // held down, as a slow finger does: it goes back once, and picks no row when focus lands on the new one
    const n = now + 1;
    for (let k = 0; k < 5; k++) await page.keyboard.down("Enter");
    const landed = () => page.evaluate((w) => (document.activeElement as HTMLElement | null)?.dataset.n === w, String(n));
    for (let k = 0; k < 200 && !(await landed()); k++) {
      await page.keyboard.down("Enter");
      await new Promise((r) => setTimeout(r, 50));
    }
    for (let k = 0; k < 10; k++) await page.keyboard.down("Enter");
    await page.keyboard.up("Enter");
    await page.waitForFunction((w) => [...document.querySelectorAll(".twv-label")].map((e) => e.textContent).join() === w, { timeout: 30_000 }, `Version ${now},Version ${n}`);
    await ready(page);
    await new Promise((r) => setTimeout(r, 800));
    must((await labels()).join() === `Version ${now},Version ${n}`, `left and right now ${(await labels()).join(" and ")}`);
    const after: { n: number; went_back_to?: number }[] = await call("list_versions", { asset });
    must(JSON.stringify(after.slice(0, -1)) === JSON.stringify(vs), `all ${vs.length} versions are still there, unchanged`);
    must(after.length === vs.length + 1 && after[after.length - 1]!.went_back_to === to, `one new version, marked as Version ${to}`);
    must((await focus()).includes(`Went back to Version ${to}`), `focus is on the new row: "${await focus()}"`);
    must((await refused()) === "", "the refusal is gone");
    await shot(page, "f-after");
    await pressRefused("accept_version", ".dcb-accept", "could not write version.json");
    await page.click(".dcb-accept");
    await page.waitForSelector(".dcb-undo", { timeout: 10_000 });
    await new Promise((r) => setTimeout(r, 300));
    must((await focus()) === `Undo accepting Version ${n}`, `after Accept, focus is on "${await focus()}"`);
    const accepted = async () => (await call("list_set", { set })).find((p: { asset: string }) => p.asset === asset)?.accepted ?? null;
    must((await accepted()) === n, `the lineup holds Version ${await accepted()}`);
    must((await refused()) === "", "the refusal is gone after Accept");
    await shot(page, "f-accepted");
    await pressRefused("unaccept_version", ".dcb-undo", "could not write version.json");
    await page.keyboard.press("Enter");
    await page.waitForFunction(() => !document.querySelector(".dcb-undo"), { timeout: 10_000 });
    must((await focus()) === `Accept Version ${n}`, `after Undo, focus is on "${await focus()}"`);
    must((await refused()) === "", "the refusal is gone after Undo");
    log(`the lineup falls back to ${(await accepted()) ?? "no version"}`);
    await shot(page, "f-undone");
  }

  if (phase === "thumbs") {
    const must = (ok: boolean, what: string) => {
      log(`${ok ? "ok  " : "FAIL"} ${what}`);
      if (!ok) code = 1;
    };
    const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
    await page.evaluateOnNewDocument(() => {
      const w = window as unknown as { gl: WebGLRenderingContext[]; long: number[]; first: number[] | null; order: number[] };
      Object.assign(w, { gl: [], long: [], first: null, order: [] });
      const get = HTMLCanvasElement.prototype.getContext;
      HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, ...a: unknown[]) {
        const c = (get as (...x: unknown[]) => unknown).apply(this, a);
        if (String(a[0]).startsWith("webgl") && c && !w.gl.includes(c as WebGLRenderingContext)) w.gl.push(c as WebGLRenderingContext);
        return c;
      } as typeof get;
      new PerformanceObserver((l) => w.long.push(...l.getEntries().map((e) => Math.round(e.duration)))).observe({ entryTypes: ["longtask"] });
      new MutationObserver(() => {
        const rows = [...document.querySelectorAll<HTMLElement>(".vcol-row")];
        if (rows.length && !w.first) w.first = rows.map((r) => r.offsetHeight);
        for (const r of rows) if (r.querySelector("img") && !w.order.includes(Number(r.dataset.n))) w.order.push(Number(r.dataset.n));
      }).observe(document, { childList: true, subtree: true });
    });
    const url = assetUrl(opt("--query", ""));
    await page.goto(url, { waitUntil: "domcontentloaded" });
    await ready(page);
    log("both views are drawn");
    const onScreen = await page.$$eval(".vcol-row", (els) => els.filter((e) => {
      const p = e.closest(".sfs-viewport")!.getBoundingClientRect();
      const r = e.getBoundingClientRect();
      return r.top < p.bottom && r.bottom > p.top;
    }).map((e) => Number((e as HTMLElement).dataset.n)));
    await page.waitForSelector(".vcol[data-ready]", { timeout: 300_000 });
    log("every picture is made");
    const seen = await page.evaluate(() => {
      const w = window as unknown as { gl: WebGLRenderingContext[]; long: number[]; first: number[]; order: number[] };
      return { first: w.first, order: w.order, long: [...w.long].sort((a, b) => b - a).slice(0, 5), now: [...document.querySelectorAll<HTMLElement>(".vcol-row")].map((r) => r.offsetHeight) };
    });
    must(JSON.stringify(seen.first) === JSON.stringify(seen.now) && new Set(seen.now).size === 1, `${seen.now.length} rows, each ${seen.now[0]} px high from the first paint on`);
    const firstOnes = seen.order.slice(0, onScreen.filter((n) => seen.order.includes(n)).length);
    must(firstOnes.every((n) => onScreen.includes(n)), `on screen: ${onScreen.join(", ")}; pictures made in this order: ${seen.order.slice(0, 12).join(", ")}${seen.order.length > 12 ? ", ..." : ""}`);
    log(`longest the page was held up while opening (ms): ${seen.long.join(", ") || "under 50"}`);
    await wait(400);
    await shot(page, "g-open");
    const pics = () => page.$$eval(".vcol-pic img", (els) => els.map((e) => (e as HTMLImageElement).src).join());
    const was = await pics();
    const t1 = await tiles(page);
    const view = (await (await page.$(".twv-view"))!.boundingBox())!;
    await page.mouse.move(view.x + 200, view.y + 200);
    await page.mouse.down();
    await page.mouse.move(view.x + 320, view.y + 260, { steps: 6 });
    await page.mouse.up();
    await wait(800);
    const t2 = await tiles(page);
    must(t1[1] !== t2[1] && (await pics()) === was, "an orbit moves the views and changes no picture");
    const ax = await page.accessibility.snapshot({ interestingOnly: true });
    const names: string[] = [];
    const walk = (x: typeof ax) => {
      if (!x) return;
      if (x.role === "option") names.push(x.name ?? "");
      for (const c of x.children ?? []) walk(c);
    };
    walk(ax);
    for (const n of names.slice(0, 12)) log(`row name: "${n}"`);
    must(names.every((n) => (n.match(/Version \d+/g) ?? []).length === (n.includes("Went back") ? 2 : 1)), "each row names its version once");
    const vs: { n: number; state: string; message?: string | null }[] = await call("list_versions", { asset });
    const oldest = vs[0]!.n;
    await page.focus(".vcol-row");
    await page.keyboard.type(`version ${oldest}`, { delay: 20 });
    await wait(200);
    const at = await page.evaluate(() => (document.activeElement as HTMLElement).dataset.n);
    must(!!at && String(at).startsWith(String(oldest)), `typing "version ${oldest}" moves to Version ${at}`);
    await shot(page, "g-typed");
    for (const v of vs.filter((x) => x.state === "failed" || x.state === "stopped")) {
      await page.evaluate((n) => (document.querySelector(`.vcol-row[data-n="${n}"]`) as HTMLElement).click(), v.n);
      await page.waitForFunction((l) => document.querySelector(".twv-label")?.textContent === l, {}, `Version ${v.n}`);
      await ready(page);
      await wait(500);
      const tile = (await text(page, ".twv-tile")).replace(/\s+/g, " ");
      const t = (v as { trouble?: { say: string } }).trouble;
      must(!!t && tile.includes(t.say) && tile.includes(`· ${v.state}`), `Version ${v.n} ${v.state}: its tile says "${tile}"`);
      const high = await page.$$eval(".twv-view", (els) => els.map((e) => Math.round(e.getBoundingClientRect().height)));
      must(high[0] === high[1], `both views ${high[0]} px high`);
      await shot(page, `g-${v.state}-${v.n}`);
    }
    // to the set and back, a few times: one renderer for the pictures, and nothing left in it
    for (let k = 0; k < 4; k++) {
      await page.evaluate((h) => (location.hash = h), `#/set?set=${encodeURIComponent(set)}`);
      await page.waitForSelector(".ssc", { timeout: 60_000 });
      await page.evaluate((h) => (location.hash = h), url.split("#")[1]!);
      const t = Date.now();
      await page.waitForSelector(".vcol[data-ready]", { timeout: 60_000 });
      if (k === 0) log(`opened again: every picture is there after ${Date.now() - t} ms`);
      await ready(page);
    }
    const gl = await page.evaluate(async () => {
      const file = "/src/kit/version-thumbs/draw.ts";
      const { held } = (await import(/* @vite-ignore */ file)) as { held: () => unknown };
      const all = (window as unknown as { gl: WebGLRenderingContext[] }).gl;
      return { held: held() as { geometries: number; textures: number } | null, off: all.filter((c) => (c.canvas as HTMLCanvasElement).width === 116).length, alive: all.filter((c) => !c.isContextLost()).length };
    });
    // one texture stays, however many pictures were made: not a model's, which are all freed
    must(gl.off === 1 && gl.held?.geometries === 0 && gl.held.textures <= 1, `pictures: ${gl.off} context, holding ${JSON.stringify(gl.held)}; contexts still alive: ${gl.alive}`);
  }

  if (phase === "compare") {
    const must = (ok: boolean, what: string) => {
      log(`${ok ? "ok  " : "FAIL"} ${what}`);
      if (!ok) code = 1;
    };
    const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
    const said = async (sel: string) => (await text(page, sel)).replace(/\s+/g, " ").trim();
    const name = (s: string) => `i-${s}-${width}`;
    const sides = () => page.$$eval(".twv-title", (els) => els.map((e) => e.textContent).join(" | "));
    const on = () => page.$$eval(".vcol-put [data-on]", (els) => els.map((e) => `${e.textContent} ${(e.closest(".vcol-row") as HTMLElement).dataset.n}`).sort().join(", "));
    const drawn = async () => {
      await ready(page);
      await wait(500);
    };
    let busy: object | null = null;
    let line: object[] | null = null;
    await page.setRequestInterception(true);
    page.on("request", (q) => {
      const fake = (b: unknown) => void q.respond({ status: 200, contentType: "application/json", body: JSON.stringify(b) });
      if (busy && q.url().endsWith("/api/making")) return fake(busy);
      if (busy && q.url().endsWith("/api/start_make_from_file")) return fake({ ok: true, message: null, asset: null, n: null, waits: "1", needs: [] });
      if (busy && q.url().endsWith("/api/waiting_makes") && line) return fake(line);
      void q.continue();
    });
    const vs: { n: number }[] = await call("list_versions", { asset });
    const last = vs.slice(-2).map((v) => v.n).join("-");
    for (const pair of opt("--pairs", last).split(",")) {
      const [b, n] = pair.split("-").map(Number);
      await page.goto("about:blank");
      await page.goto(assetUrl(`&before=${b}&now=${n}`), { waitUntil: "networkidle2" });
      await drawn();
      must((await sides()) === `Before · Version ${b} | Now · Version ${n}` && (await on()) === `Before ${b}, Now ${n}`, `${await sides()}; on the rows: ${await on()}`);
      log(`under them: ${await page.$$eval(".twv-facts", (els) => els.map((e) => e.innerHTML.replace(/<(?!\/?b>)[^>]+>/g, "")).join(" | "))}`);
      log(`the line: ${await said(".chl")}`);
      must((await page.$eval(".dcb-note", (e) => (e as HTMLInputElement).placeholder)) === `What's still wrong with Version ${n}?`, "the note names the right one");
      await shot(page, name(pair));
      for (const [sel, what] of [[".chl .mor", "settings"], [".chk", "checks"]] as const) {
        if (!(await page.$(sel))) continue;
        await page.click(sel);
        await wait(300);
        log(`${what}: ${(await said(".mor-pop")).slice(0, 400)}`);
        await shot(page, name(`${pair}-${what}`));
        await page.keyboard.press("Escape");
        await wait(300);
      }
    }
    // any version on either side: the pointer, then the keys
    const [b, n] = last.split("-").map(Number) as [number, number];
    await page.evaluate((h) => void (location.hash = h), assetUrl(`&before=${b}&now=${n}`).split("#")[1]!);
    await drawn();
    const old = [...vs].reverse().find((v) => v.n !== b && v.n !== n)?.n;
    if (old != null) {
      await page.click(`.vcol-row[data-n="${old}"] .vcol-put [data-side=now]`);
      await drawn();
      must((await on()) === `Before ${b}, Now ${old}`, `a press on Now of Version ${old}: ${await sides()}`);
      log(`the line: ${await said(".chl")}`);
      await shot(page, name("older-on-the-right"));
      await page.focus(`.vcol-row[data-n="${n}"]`);
      await page.keyboard.press("ArrowRight");
      await drawn();
    }
    await page.focus(`.vcol-row[data-n="${b}"]`);
    await page.keyboard.press("ArrowRight");
    await drawn();
    must((await on()) === `Before ${n}, Now ${b}`, `Right on the Before swaps the two: ${await sides()}`);
    await page.keyboard.press("ArrowLeft");
    await drawn();
    must((await on()) === `Before ${b}, Now ${n}`, `Left swaps them back: ${await sides()}`);
    // a make runs somewhere else (faked in the page)
    busy = { asset: `${set}/an-old-wooden-barrel-cart`, name: "an-old-wooden-barrel-cart", n: 1, phase: "run", run: 1, step: "bake", started: new Date(Date.now() - 134_000).toISOString(), steps: ["source", "reduce", "bake", "master"], note: false, done: 0.9, long: false };
    await page.reload({ waitUntil: "networkidle2" });
    await drawn();
    const words = "a tin milk churn";
    line = [{ id: "1", asset: null, name: words, note: null, from: null, again: null, size: 512, by: "you", since: new Date().toISOString(), held: false, problem: null }];
    await page.type(".tpb-words", words);
    await page.keyboard.press("Enter");
    await page.waitForSelector(".msg-say", { timeout: 10_000 });
    must((await said(".msg-say")) === `“${words}” waits in line. It starts when An old wooden barrel cart is done.`, `under the bar: "${await said(".msg-say")}"`);
    must((await page.$eval(".tpb-words", (e) => (e as HTMLInputElement).value)) === "", "and the field is empty again");
    await page.type(".dcb-note", "Make the comb taller");
    await wait(200);
    must((await said(".dcb-line")) === "Makes run one at a time. It starts when An old wooden barrel cart and a tin milk churn are done.", `under Make: "${await said(".dcb-line")}"`);
    const cut = await page.$$eval(".tpb-go, .tpb-status, .mkl, .tpb-needs, .msg-say, .dcb-line", (els) => els.filter((e) => e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().right > innerWidth).map((e) => e.className));
    must(!cut.length, `nothing cut off${cut.length ? `, but ${cut.join(", ")}` : ""}`);
    const past = await page.$$eval(".dcb-accept, .asc-main, .dcb", (els) => els.filter((e) => e.getBoundingClientRect().right > innerWidth).map((e) => e.className));
    const apart = await page.evaluate(() => document.querySelector(".tpb-status")!.getBoundingClientRect().left - document.querySelector(".tpb-go")!.getBoundingClientRect().right);
    must(!past.length && apart >= 8, `the screen ends at the window's edge${past.length ? `, but ${past.join(", ")}` : ""}, and ${Math.round(apart)} px stand between Make new and what is being made`);
    await shot(page, name("busy"));
    const hint = await page.$eval(".tpb-words", (e) => {
      const c = document.createElement("canvas").getContext("2d")!;
      c.font = getComputedStyle(e).font;
      return { need: Math.ceil(c.measureText((e as HTMLInputElement).placeholder).width), has: e.clientWidth };
    });
    must(hint.need <= hint.has, `the field's hint takes ${hint.need} of ${hint.has} px`);
    await page.click(".msg-x");
    await wait(100);
    must(!(await page.$(".msg-say")), "the line closes");
    await shot(page, name("busy-hint"));
  }

  if (phase === "set") {
    await page.goto(`${base}/#/set?set=${encodeURIComponent(set)}`, { waitUntil: "networkidle2" });
    await page.waitForSelector(".pcs-list[data-ready]", { timeout: 60_000 });
    await page.click('.lnp-tablist [role="tab"]:nth-child(2)');
    await page.waitForSelector(".lnp-floor[data-ready]", { timeout: 60_000 });
    log(`pieces: ${(await text(page, ".lnp")).replace(/\s+/g, " ").slice(0, 300)}`);
    await page.click(".lnp-brief-text", { count: 3 }); // in place of what is there
    await page.keyboard.type("Farmyard animals, chalky whites and barn reds, worn by weather");
    await page.keyboard.press("Tab");
    await new Promise((r) => setTimeout(r, 500));
    log(`brief saved in set.json: ${JSON.stringify((await call("read_set", { set })).brief)}`);
    await shot(page, "d-set");
    await page.focus('.lnp [aria-label="Light"]');
    for (let k = 0; k < 6; k++) await page.keyboard.press("PageUp");
    await new Promise((r) => setTimeout(r, 400));
    await shot(page, "d-set-light");
    await page.click('.lnp-tablist [role="tab"]:nth-child(3)');
    await shot(page, "d-sheets");
  }

  if (phase === "size") {
    const must = (ok: boolean, what: string) => {
      log(`${ok ? "ok  " : "FAIL"} ${what}`);
      if (!ok) code = 1;
    };
    const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
    const px = Number(opt("--size", "1024"));
    const name = (s: string) => `h-${s}-${width}`;
    const said = (sel: string) => page.$eval(sel, (e) => `${e.getAttribute("aria-label")}: ${e.textContent}`).catch(() => "");
    const focus = () => page.evaluate(() => (document.activeElement?.getAttribute("aria-label") ?? (document.activeElement as HTMLElement)?.innerText ?? "").replace(/\s+/g, " "));
    const at = () => page.$eval(".szp-menu [data-highlighted]", (e) => (e as HTMLElement).innerText.replace(/\s+/g, " ")).catch(() => "nothing");
    const vs: { n: number }[] = await call("list_versions", { asset });
    const now = Number(opt("--now", String(vs[vs.length - 1]!.n)));
    const next = vs[vs.length - 1]!.n + 1;
    const own = (await call("read_version", { asset, n: now })).outputs.settings.size;
    await page.goto(assetUrl(`&now=${now}`), { waitUntil: "networkidle2" });
    await ready(page);
    await page.waitForSelector(".vcol[data-ready]", { timeout: 60_000 });
    must((await said(".tpb .szp")) === "Texture size for the new asset: Texture 512 px", `top bar: "${await said(".tpb .szp")}"`);
    must((await said(".dcb-size")) === `Texture size for Version ${next}: Texture ${own} px`, `decision bar: "${await said(".dcb-size")}"`);
    must(await page.$eval(".dcb-make", (e) => (e as HTMLButtonElement).disabled), "Make is off with no note and no other size");
    await shot(page, name("closed"));
    await page.focus(".tpb .szp");
    await page.keyboard.press("Enter");
    await wait(300);
    must((await at()) === "512 px", `top list: ${(await text(page, ".szp-menu")).replace(/\s+/g, " ")}; opens on "${await at()}"`);
    await shot(page, name("top-open"));
    await page.keyboard.press("Escape");
    await wait(200);
    await page.focus(".dcb-size");
    await page.keyboard.press("Enter");
    await wait(300);
    must((await at()) === `${own} px Version ${now}`, `decision list: ${(await text(page, ".szp-menu")).replace(/\s+/g, " ")}; opens on "${await at()}"`);
    await shot(page, name("bar-open"));
    await page.keyboard.type(String(px));
    await page.keyboard.press("Enter");
    await wait(300);
    must((await focus()) === `Texture size for Version ${next}` && (await said(".dcb-size")).endsWith(`${px} px`), `picked by keyboard, focus on "${await focus()}"`);
    const make = await text(page, ".dcb-make");
    must(make === `Make Version ${next} at ${px} px`, `Make says "${make}"`);
    await shot(page, name("picked"));
    // the pick is for this make only: a refused make keeps it, showing another version or making one drops it
    const show = async (n: number) => {
      await page.evaluate((h) => void (location.hash = h), assetUrl(`&now=${n}`).split("#")[1]!);
      await wait(1500);
      await ready(page);
    };
    const unpicked = async (when: string) => {
      const off = await page.$eval(".dcb-make", (e) => (e as HTMLButtonElement).disabled);
      must((await said(".dcb-size")).endsWith(`Texture ${own} px`) && off, `${when}: "${await said(".dcb-size")}", Make ${off ? "off" : `on as "${await text(page, ".dcb-make")}"`}`);
    };
    const pickPx = async () => {
      await page.focus(".dcb-size");
      await page.keyboard.press("Enter");
      await wait(300);
      await page.keyboard.type(String(px));
      await page.keyboard.press("Enter");
      await wait(300);
    };
    let refuse = !process.argv.includes("--make");
    if (refuse) {
      await page.setRequestInterception(true);
      page.on("request", (q) => {
        if (!refuse || !q.url().endsWith("/api/make_version")) return void q.continue();
        refuse = false;
        void q.respond({ status: 400, contentType: "application/json", body: JSON.stringify({ error: "refused for the test" }) });
      });
      await page.click(".dcb-make");
      await wait(500);
      must(!refuse && (await text(page, ".dcb-make")) === make, `after a refused make: "${await text(page, ".dcb-make")}"`);
    }
    const other = vs.find((v) => v.n !== now);
    if (other) {
      await show(other.n);
      await show(now);
      await unpicked(`back on Version ${now} after looking at Version ${other.n}`);
      await pickPx();
    }
    if (process.argv.includes("--make")) {
      await page.click(".dcb-make");
      await page.waitForSelector(".stl-steps", { timeout: 30_000 });
      log(`top bar: ${await text(page, ".tpb-status")}`);
      await shot(page, name("making"));
      while (await call("making")) await wait(1000);
      const v = (await call("list_versions", { asset })).at(-1);
      must(v.n === next && v.state === "done", `Version ${v.n} ${v.state}; checks ${JSON.stringify(v.checks)}; message ${v.message ?? "-"}`);
      log(`settings change: ${JSON.stringify(v.settings_change)}; from ${v.from}; note ${v.note}`);
      await wait(1500);
      await ready(page);
      must((await said(".dcb-size")) === `Texture size for Version ${next + 1}: Texture ${px} px`, `the new version's size: "${await said(".dcb-size")}"`);
      await shot(page, name("made"));
      await show(now);
      await unpicked(`back on Version ${now} after making Version ${next}`);
      await page.focus(".dcb-note");
      await page.keyboard.type("Darker wood");
      must((await text(page, ".dcb-make")) === `Make Version ${next + 1} from this note` && (await said(".dcb-size")).endsWith(`${own} px`), `with a fresh note: "${await text(page, ".dcb-make")}", ${await said(".dcb-size")}`);
      await shot(page, name("back"));
    }
  }

  if (phase === "hold") {
    const vs = await call("list_versions", { asset });
    const ns: number[] = vs.map((v: { n: number }) => v.n);
    const [b, n] = [ns[0]!, ns[ns.length - 1]!];
    // open the light table on another pair, so "Show me" visibly changes it
    await page.goto(assetUrl(`&now=${b}`), { waitUntil: "networkidle2" });
    await ready(page);
    await page.click(".dcb-note");
    await page.keyboard.type("the comb looks flat");
    await new Promise((r) => setTimeout(r, 500));
    const req = await call("show", { args: ["show", asset, "--before", String(b), "--now", String(n), "--by", "Pipeline Lead"], cwd: set });
    log(`pipeline show answered: held ${req.held}, id ${req.id}`);
    await page.waitForSelector(".msg[data-show]", { timeout: 10_000 });
    const url1 = page.url();
    log(`top bar: ${(await text(page, ".msg[data-show]")).replace(/\s+/g, " ")}; route unchanged: ${url1 === assetUrl(`&now=${b}`)}; note still: "${await page.$eval(".dcb-note", (e) => (e as HTMLInputElement).value)}"`);
    await shot(page, "e-held");
    await page.click(".msg-show-go");
    await page.waitForFunction((want) => location.hash.includes(want), { timeout: 10_000 }, `before=${b}&now=${n}`);
    await ready(page);
    await new Promise((r) => setTimeout(r, 500));
    log(`after Show me: ${page.url().split("#")[1]}; pending ${JSON.stringify(await call("pending_show"))}`);
    await shot(page, "e-shown");
    if (!req.held) code = 1;
  }
} catch (e) {
  log(`FAILED: ${e}`);
  code = 1;
} finally {
  await browser.close();
}
process.exit(code);
