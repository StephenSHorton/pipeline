// Proves the app screens end to end in headless Chrome against the dev bridge, on a COPY of an asset folder
// (never Stephen's own; never a window on the desktop). Each phase takes shots into OUT and prints one timed line per
// step; every shot is checked for sideways overflow and for more than one yellow button.
//
//   bun scripts/prove-screens.ts BASE ASSET_DIR OUT_DIR PHASE [--note "words"]
//
// Phases:
//   open     the asset's light table as it opens
//   make     type a note, pin the view, press "Make Version N from this note", then watch the step line until the
//            make ends (shot on every change). This runs the WHOLE flow: check nothing else heavy runs first.
//   judge    the light table after the make: light and turn move both tiles, then Accept
//   back     press "Go back to Version N" on the left tile with the keyboard: a new, marked version; the one left stays
//            beside it; then Accept and Undo. Go back, Accept and Undo are each refused once first (the answer is
//            faked in the page, nothing reaches the core): the press that goes through must clear the refusal
//   set      the set screen (the asset's parent folder)
//   hold     type in the note, then an agent's `pipeline show` (POST /api/show) waits in the top bar; Show me opens it
import puppeteer, { type Page } from "puppeteer-core";

const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const [base, asset, out, phase] = process.argv.slice(2);
const opt = (k: string, d: string) => {
  const i = process.argv.indexOf(k);
  return i >= 0 ? process.argv[i + 1]! : d;
};
if (!base || !asset || !out || !phase) {
  console.error("usage: bun scripts/prove-screens.ts BASE ASSET_DIR OUT_DIR open|make|judge|back|set|hold [--note words]");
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

const browser = await puppeteer.launch({
  executablePath: CHROME,
  headless: true,
  args: ["--force-prefers-reduced-motion", "--hide-scrollbars", "--use-angle=swiftshader", "--enable-unsafe-swiftshader"],
  defaultViewport: { width: 1440, height: 900, deviceScaleFactor: 1 },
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
    const refused = () => page.$eval(".tpb-msg", (e) => e.textContent ?? "").catch(() => "");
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
      await page.waitForSelector(".tpb-msg", { timeout: 10_000 });
      must((await refused()).includes(why), `refused, the top bar says "${await refused()}"`);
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
    await page.keyboard.press("Enter");
    const n = now + 1;
    await page.waitForFunction((w) => [...document.querySelectorAll(".twv-label")].map((e) => e.textContent).join() === w, { timeout: 30_000 }, `Version ${now},Version ${n}`);
    await ready(page);
    await new Promise((r) => setTimeout(r, 800));
    must((await labels()).join() === `Version ${now},Version ${n}`, `left and right now ${(await labels()).join(" and ")}`);
    const after: { n: number; went_back_to?: number }[] = await call("list_versions", { asset });
    must(JSON.stringify(after.slice(0, -1)) === JSON.stringify(vs), `all ${vs.length} versions are still there, unchanged`);
    must(after.length === vs.length + 1 && after[after.length - 1]!.went_back_to === to, `one new version, marked as Version ${to}`);
    must((await focus()).includes(`Went back to Version ${to}`), `focus is on the new row: "${await focus()}"`);
    must((await refused()) === "", "the refusal is gone from the top bar");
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

  if (phase === "set") {
    await page.goto(`${base}/#/set?set=${encodeURIComponent(set)}`, { waitUntil: "networkidle2" });
    await page.waitForSelector(".lnp-floor[data-ready]", { timeout: 60_000 });
    log(`pieces: ${(await text(page, ".lnp")).replace(/\s+/g, " ").slice(0, 300)}`);
    await page.click(".lnp-brief-text");
    await page.keyboard.type("Farmyard animals, chalky whites and barn reds, worn by weather");
    await page.keyboard.press("Tab");
    await new Promise((r) => setTimeout(r, 500));
    log(`brief saved in set.json: ${JSON.stringify((await call("read_set", { set })).brief)}`);
    await shot(page, "d-set");
    await page.focus('.lnp [aria-label="Light"]');
    for (let k = 0; k < 6; k++) await page.keyboard.press("PageUp");
    await new Promise((r) => setTimeout(r, 400));
    await shot(page, "d-set-light");
    await page.click('.lnp-tab[value="sheets"], .lnp-tablist [role="tab"]:nth-child(2)');
    await shot(page, "d-sheets");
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
    await page.waitForSelector(".tpb-show", { timeout: 10_000 });
    const url1 = page.url();
    log(`top bar: ${(await text(page, ".tpb-show")).replace(/\s+/g, " ")}; route unchanged: ${url1 === assetUrl(`&now=${b}`)}; note still: "${await page.$eval(".dcb-note", (e) => (e as HTMLInputElement).value)}"`);
    await shot(page, "e-held");
    await page.click(".tpb-show-go");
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
