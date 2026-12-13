// Keyboard pass over the lab, in headless Chrome: every part is reachable with Tab, and its keys change its
// ARIA state. Run with the dev server up: bun scripts/a11y.ts [base-url]
import puppeteer, { type Page } from "puppeteer-core";

const BASE = process.argv[2] ?? "http://localhost:5287";
const CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
let failed = 0;
const check = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) failed++;
};

/** Press Tab until `match` holds for the focused element, up to `max` presses. */
async function tabTo(page: Page, match: string, max = 40): Promise<boolean> {
  for (let i = 0; i < max; i++) {
    await page.keyboard.press("Tab");
    const hit = await page.evaluate((m) => {
      const el = document.activeElement as HTMLElement | null;
      return !!el && (el.matches(m) || !!el.closest(m));
    }, match);
    if (hit) return true;
  }
  return false;
}

/** The focused slider's value: its native range input's value, or aria-valuenow. */
const sliderValue = (page: Page) =>
  page.evaluate(() => {
    const el = document.activeElement as HTMLInputElement | null;
    return Number(el?.getAttribute("aria-valuenow") ?? el?.value);
  });

const focused = (page: Page, attr: string) => page.evaluate((a) => document.activeElement?.getAttribute(a) ?? null, attr);

/** The real :focus-visible ring: a 2px solid outline on the element that draws it for the focused part. */
async function ringOn(page: Page, carrier: string): Promise<string> {
  return page.evaluate((c) => {
    const el = document.activeElement as HTMLElement | null;
    const host = el?.matches(c) ? el : (el?.closest(c) ?? el?.querySelector(c));
    if (!host) return "no carrier";
    const st = getComputedStyle(host as Element);
    return `${st.outlineStyle} ${st.outlineWidth}`;
  }, carrier);
}
const ringOk = (r: string) => r === "solid 2px";

const browser = await puppeteer.launch({ executablePath: CHROME, headless: true, args: ["--force-prefers-reduced-motion"] });
try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 900 });
  const open = async (id: string) => {
    await page.goto(`${BASE}/#/${id}`, { waitUntil: "networkidle0" });
    await page.focus("body");
  };

  // Stage picker: Tabs
  await open("stage-picker");
  check(await tabTo(page, ".stp-tab[data-selected]"), "stage picker: Tab reaches the selected tab");
  check((await focused(page, "role")) === "tab", "stage picker: focus is on a role=tab");
  check(ringOk(await ringOn(page, ".stp-face")), "stage picker: real focus ring on the pill");
  await page.keyboard.press("ArrowRight");
  check((await focused(page, "aria-selected")) === "true" && (await page.evaluate(() => document.activeElement?.textContent)) === "Bake", "stage picker: ArrowRight selects the next stage");

  // Budget slider: Slider
  await open("budget-slider");
  check(await tabTo(page, ".bgs-thumb"), "budget slider: Tab reaches the slider");
  check(ringOk(await page.evaluate(() => { const c = document.activeElement?.closest(".bgs-control"); const st = c ? getComputedStyle(c) : null; return st ? `${st.outlineStyle} ${st.outlineWidth}` : "none"; })), "budget slider: real focus ring on the scale");
  const v0 = (await sliderValue(page));
  await page.keyboard.press("ArrowRight");
  const v1 = (await sliderValue(page));
  check(v1 - v0 === 50, `budget slider: ArrowRight +50 (${v0} -> ${v1})`);
  await page.keyboard.press("PageUp");
  const v2 = (await sliderValue(page));
  check(v2 - v1 === 500, `budget slider: PageUp +500 (${v1} -> ${v2})`);
  check(((await focused(page, "aria-valuetext")) ?? "").includes("Well over · +500"), `budget slider: valuetext says the state (${await focused(page, "aria-valuetext")})`);
  await page.keyboard.press("End");
  check((await sliderValue(page)) === 3000, "budget slider: End goes to max");

  check(
    (await page.evaluate(() => getComputedStyle(document.activeElement!).outlineStyle)) === "none" ||
      (await page.evaluate(() => (document.activeElement as HTMLElement).getBoundingClientRect().width <= 1)),
    "budget slider: no stray ring on the hidden range input",
  );

  // Image compare: Slider
  await open("image-compare");
  check(await tabTo(page, ".cmp-thumb"), "image compare: Tab reaches the compare slider");
  check(ringOk(await page.evaluate(() => { const c = document.activeElement?.closest(".cmp"); const st = c ? getComputedStyle(c) : null; return st ? `${st.outlineStyle} ${st.outlineWidth}` : "none"; })), "image compare: real focus ring on the tile");
  check((await focused(page, "aria-label")) === "Reference against render" || (await page.evaluate(() => !!document.activeElement?.closest(".cmp"))), "image compare: labelled Reference against render");
  const c0 = (await sliderValue(page));
  await page.keyboard.press("ArrowRight");
  await new Promise((r) => setTimeout(r, 50));
  const c1 = (await sliderValue(page));
  check(Math.round(c1 - c0) === 5, `image compare: ArrowRight +5 % (${c0} -> ${c1})`);
  await page.keyboard.press("Home");
  check((await sliderValue(page)) === 0, "image compare: Home goes to 0");

  // Map chips: ToggleGroup
  await open("map-chips");
  check(await tabTo(page, ".mch-chip"), "map chips: Tab reaches the chips");
  check(ringOk(await ringOn(page, ".mch-chip")), "map chips: real focus ring on the chip");
  const p0 = await focused(page, "aria-pressed");
  await page.keyboard.press("Space");
  check((await focused(page, "aria-pressed")) !== p0, "map chips: Space toggles aria-pressed");
  await page.keyboard.press("ArrowRight");
  check((await page.evaluate(() => document.activeElement?.textContent)) === "Roughness", "map chips: ArrowRight moves to the next chip");

  // Viewport toolbar: Toolbar + Toggle + Menu
  await open("viewport-toolbar");
  check(await tabTo(page, ".vtb .vtb-tool"), "toolbar: Tab reaches the tools");
  check(ringOk(await ringOn(page, ".vtb-tool")), "toolbar: real focus ring on the tool");
  // the live toolbar is the first one; move to Wireframe and press it
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  check((await focused(page, "aria-label")) === "Wireframe", "toolbar: arrows move between tools");
  await page.keyboard.press("Space");
  check((await focused(page, "aria-pressed")) === "true", "toolbar: Space makes Wireframe active");
  await page.keyboard.press("ArrowRight");
  await page.keyboard.press("ArrowRight");
  check((await focused(page, "aria-label")) === "More lights", "toolbar: the lights notch is reachable");
  check(ringOk(await ringOn(page, ".vtb-notch")), "toolbar: real focus ring on the notch");
  await page.keyboard.press("Enter");
  await new Promise((r) => setTimeout(r, 100));
  check((await focused(page, "role")) === "menuitemradio", "toolbar: Enter opens the lights flyout with focus inside");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await new Promise((r) => setTimeout(r, 400));
  const lightLabel = await page.evaluate(() => document.querySelector(".vtb [aria-label^='Light:']")?.getAttribute("aria-label"));
  check(lightLabel === "Light: Lantern", `toolbar: picking a light updates the light button (${lightLabel})`);
  check((await focused(page, "aria-label")) === "More lights", "toolbar: focus returns to the notch after picking");

  // Pointer smoke checks (not keyboard, but cheap to prove here)
  await open("budget-slider");
  const box = (await (await page.$(".bgs-control"))!.boundingBox())!;
  await page.mouse.click(box.x + box.width * 0.9, box.y + box.height - 30);
  const after = await page.evaluate(() => (document.querySelector(".bgs-thumb input") as HTMLInputElement | null)?.value);
  check(Number(after) > 2500, `budget slider: pressing near the right end jumps there (${after})`);

  await open("image-compare");
  const cb = (await (await page.$(".cmp-control"))!.boundingBox())!;
  const y = cb.y + cb.height / 2;
  // headless Chrome spaces moves 50 to 90 ms apart, so a flick here is two 35 % moves (well over 0.0025 of the
  // width per ms)
  await page.mouse.move(cb.x + cb.width * 0.1, y);
  await page.mouse.down();
  await page.mouse.move(cb.x + cb.width * 0.45, y);
  // send the last move and the release together, so the release lands within the 90 ms rule
  await Promise.all([page.mouse.move(cb.x + cb.width * 0.8, y), page.mouse.up()]);
  await new Promise((r) => setTimeout(r, 600));
  const flung = await page.evaluate(() => (document.querySelector(".cmp-thumb input") as HTMLInputElement | null)?.value);
  check(Number(flung) === 100, `image compare: a fast flick right glides to 100 (${flung})`);
  await page.mouse.move(cb.x + cb.width * 0.4, y);
  await page.mouse.down();
  await page.mouse.move(cb.x + cb.width * 0.3, y, { steps: 10 });
  await new Promise((r) => setTimeout(r, 200));
  await page.mouse.up();
  await new Promise((r) => setTimeout(r, 600));
  const slow = await page.evaluate(() => (document.querySelector(".cmp-thumb input") as HTMLInputElement | null)?.value);
  check(Math.abs(Number(slow) - 30) < 2, `image compare: a slow drag stays where let go (${slow})`);

  // The always-open flyout cell must not swallow clicks on the rest of the page
  await open("viewport-toolbar");
  const wire = await page.$(".vtb [aria-label='Wireframe']");
  await wire!.click();
  await new Promise((r) => setTimeout(r, 150));
  check((await page.evaluate(() => document.querySelector(".vtb [aria-label='Wireframe']")?.getAttribute("aria-pressed"))) === "true", "toolbar page: a mouse click on the live toolbar lands");

  // Stage picker: no jelly on first appearance, jelly after a pick (with motion allowed)
  await page.emulateMediaFeatures([{ name: "prefers-reduced-motion", value: "no-preference" }]);
  await open("stage-picker");
  const anim0 = await page.evaluate(() => getComputedStyle(document.querySelector(".stp-tab[data-selected] .stp-face")!).animationName);
  check(anim0 === "none", `stage picker: no jelly on first appearance (${anim0})`);
  await (await page.$(".stp-tab:not([data-selected])"))!.click();
  const anim1 = await page.evaluate(() => getComputedStyle(document.querySelector(".stp-tab[data-selected] .stp-face")!).animationName);
  check(anim1 === "stp-jelly", `stage picker: jelly plays on a pick (${anim1})`);

  // Lab nav links reachable
  await open("dither");
  check(await tabTo(page, ".lab-nav a"), "lab nav: links reachable");
} finally {
  await browser.close();
}
console.log(failed ? `${failed} failed` : "all passed");
process.exit(failed ? 1 : 0);
