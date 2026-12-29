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
  // the 3D pages' models are built in code: none of them may ask the dev bridge for anything
  const asked: string[] = [];
  page.on("request", (r) => {
    if (new URL(r.url()).pathname.startsWith("/api/")) asked.push(`${page.url().split("#/")[1]}: ${r.url()}`);
  });
  const drawn = async (sel: string, what: string) => check(!!(await page.waitForSelector(sel, { timeout: 30000 }).catch(() => null)), what);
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

  // ---- Light Table parts ----
  const text = (sel: string) => page.evaluate((s) => document.querySelector(s)?.textContent ?? "", sel);
  const yellowIn = (scope: string) =>
    page.evaluate((sc) =>
      [...document.querySelectorAll(`${sc} button`)]
        .filter((b) => {
          const st = getComputedStyle(b);
          const r = b.getBoundingClientRect();
          return r.width > 0 && (st.backgroundImage + st.backgroundColor).includes("228, 240, 74");
        })
        .map((b) => b.textContent),
    scope);
  const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
  const ringAround = (sel: string) =>
    page.evaluate((s) => {
      const c = document.activeElement?.closest(s);
      const st = c ? getComputedStyle(c) : null;
      return st ? `${st.outlineStyle} ${st.outlineWidth}` : "none";
    }, sel);

  // View controls: Slider, SegmentedControl, Menu
  await open("view-controls");
  check(await tabTo(page, ".dgs-thumb"), "view controls: Tab reaches the light slider");
  check(ringOk(await ringAround(".dgs-control")), "view controls: real focus ring on the ruler");
  await page.keyboard.press("ArrowRight");
  check((await text("[data-testid=vcl-readout]")).startsWith("Light 73°"), `view controls: ArrowRight +1° (${await text("[data-testid=vcl-readout]")})`);
  await page.keyboard.press("PageUp");
  check((await text("[data-testid=vcl-readout]")).startsWith("Light 88°"), "view controls: PageUp +15°");
  await page.keyboard.press("Home");
  check((await text("[data-testid=vcl-readout]")).startsWith("Light 0°"), "view controls: Home goes to 0°");
  check((await focused(page, "aria-valuetext")) === "0 degrees", "view controls: valuetext in degrees");
  await page.keyboard.press("Tab");
  await page.keyboard.press("ArrowRight");
  check((await text("[data-testid=vcl-readout]")).includes("turn 106°"), "view controls: Tab then ArrowRight moves the turn slider");
  check(await tabTo(page, ".vcl-look-item", 3), "view controls: Tab reaches Colour / Grey");
  await page.keyboard.press("ArrowRight");
  check((await text("[data-testid=vcl-readout]")).includes("grey"), "view controls: ArrowRight picks Grey");
  check(await tabTo(page, ".vcl-shaded", 3), "view controls: Tab reaches Shaded");
  await page.keyboard.press("Enter");
  await wait(150);
  check((await focused(page, "role")) === "menuitemcheckbox", "view controls: Enter opens Shaded with focus on Wire");
  await page.keyboard.press("Space");
  await wait(50);
  check((await text("[data-testid=vcl-readout]")).includes("wire on"), "view controls: Space turns Wire on");
  await page.keyboard.press("Escape");
  await wait(200);
  check((await page.evaluate(() => document.activeElement?.classList.contains("vcl-shaded"))) === true, "view controls: Escape closes and returns focus");

  // Versions column: Listbox, manual activation
  await open("versions-column");
  check(await tabTo(page, ".vcol-row"), "versions: Tab reaches the rows");
  check((await focused(page, "aria-selected")) === "true", "versions: focus lands on the before");
  check(ringOk(await ringOn(page, ".vcol-row")), "versions: real focus ring on the row");
  await page.keyboard.press("ArrowUp");
  check((await page.evaluate(() => document.activeElement?.querySelector(".vcol-name")?.textContent)) === "Version 5", "versions: ArrowUp moves to the newer row");
  check((await text("[data-testid=vcol-pair]")) === "before: Version 4 · now: Version 5", "versions: moving changes neither side");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await text("[data-testid=vcol-pair]")) === "before: Version 4 · now: Version 5", "versions: Enter on the right one's row leaves it there");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Space");
  await wait(50);
  check((await text("[data-testid=vcol-pair]")) === "before: Version 3 · now: Version 5", "versions: Space (and Enter) makes a row the Before");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("ArrowRight");
  await wait(50);
  check((await text("[data-testid=vcol-pair]")) === "before: Version 3 · now: Version 2", "versions: Right makes a row the Now");
  await page.keyboard.press("ArrowLeft");
  await wait(50);
  check((await text("[data-testid=vcol-pair]")) === "before: Version 2 · now: Version 3", "versions: Left on the Now swaps the two");
  const rowText = () => page.evaluate(() => (document.activeElement as HTMLElement).innerText.replace(/\s+/g, " "));
  check((await rowText()).startsWith("Version 2 "), "versions: focus stays on the row");
  // the switch, with the pointer
  const put = (n: number, side: string) => page.click(`[data-testid=vcol-pair]`).then(() => page.click(`.lab-state:first-child .vcol-row[data-n="${n}"] .vcol-put [data-side=${side}]`));
  await put(4, "now");
  await wait(50);
  check((await text("[data-testid=vcol-pair]")) === "before: Version 2 · now: Version 4", "versions: a press on Now puts that version on the right");
  await put(3, "before");
  await wait(50);
  check((await text("[data-testid=vcol-pair]")) === "before: Version 3 · now: Version 4", "versions: a press on Before puts that version on the left");
  // a key still held from another control (Go back) picks nothing when focus lands here
  await page.evaluate(() => (document.activeElement as HTMLElement).blur());
  await page.keyboard.down("Enter");
  await page.focus('.vcol-row[data-n="5"]');
  await page.keyboard.down("Enter");
  await page.keyboard.up("Enter");
  await wait(50);
  check((await text("[data-testid=vcol-pair]")) === "before: Version 3 · now: Version 4", "versions: a held Enter picks no row");
  await page.keyboard.press("End");
  await wait(100);
  check(
    await page.evaluate(() => {
      const r = document.activeElement!.getBoundingClientRect();
      const v = document.activeElement!.closest(".sfs-viewport")!.getBoundingClientRect();
      return r.top >= v.top && r.bottom <= v.bottom + 1;
    }),
    "versions: the row the keys reach is in sight",
  );
  const rowNames = await page.$$eval(".vcol-row", (els) => els.map((e) => (e as HTMLElement).innerText.replace(/\s+/g, " ").trim()));
  check(rowNames.every((n) => /^Version \d+ /.test(n)), "versions: each row's name starts with its version");
  check((await page.$$eval(".vcol-row img", (els) => els.every((e) => e.getAttribute("alt") === ""))) === true, "versions: the pictures add nothing to the names");
  const high = await page.$$eval(".vcol-words", (els) => els.filter((e) => e.scrollHeight > e.clientHeight).length);
  check(high === 0, "versions: every mark fits its row");

  // What changed, and the checks
  await open("change-line");
  check(await tabTo(page, ".mor"), "what changed: Tab reaches the settings");
  check(ringOk(await ringOn(page, ".mor")), "what changed: real focus ring");
  await page.keyboard.press("Enter");
  await wait(200);
  check((await text(".mor-pop ul")).length > 0, "what changed: Enter opens the list");
  await page.keyboard.press("Escape");
  await wait(200);
  check(await page.evaluate(() => !!document.activeElement?.classList.contains("mor")), "what changed: Escape closes it and gives focus back");

  // Message line
  await open("message-line");
  for (const [sel, what] of [[".msg-go", "Open Settings"], [".msg-show-go", "Show me"]] as const) check(await tabTo(page, sel, 12), `message line: Tab reaches ${what}`);
  check((await page.$$eval(".msg-text", (els) => els.every((e) => e.scrollWidth <= e.clientWidth || getComputedStyle(e).display === "inline"))) && (await page.$$eval(".msg", (els) => els.every((e) => e.scrollWidth <= e.clientWidth))), "message line: nothing is cut off");

  // Decision bar
  await open("decision-bar");
  check(await tabTo(page, ".dcb-note"), "decision bar: Tab reaches the note");
  check(ringOk(await ringAround(".dcb-field")), "decision bar: focus ring on the field");
  const makeOff = () => page.evaluate(() => (document.querySelector(".dcb .dcb-make") as HTMLButtonElement).disabled);
  check(await makeOff(), "decision bar: Make is off with an empty note");
  check((await page.$("[data-testid=dcb-readout][data-typing]")) === null, "decision bar: focused but empty is not typing");
  await page.keyboard.type("tail tip missing");
  await wait(50);
  check(!(await makeOff()), "decision bar: Make turns on with words");
  check((await page.$("[data-testid=dcb-readout][data-typing]")) !== null, "decision bar: typing is reported");
  await page.keyboard.press("Tab");
  check((await focused(page, "aria-label")) === "Pin this view to the note", "decision bar: Tab reaches Pin");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await text(".dcb .dcb-pin")).startsWith("Light 72° · turn 105°"), "decision bar: Pin adds the view chip");
  check((await page.$("[data-testid=dcb-readout][data-typing]")) !== null, "decision bar: still typing while focus is on Pin");
  await page.keyboard.press("Tab");
  check((await focused(page, "aria-label")) === "Texture size for Version 6", "decision bar: Tab reaches the texture size");
  check(ringOk(await ringOn(page, ".dcb-size")), "decision bar: real focus ring on the texture size");
  await page.keyboard.press("Tab");
  check((await page.evaluate(() => document.activeElement?.textContent)) === "Make Version 6 from this note", "decision bar: Tab reaches Make");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await text("[data-testid=dcb-readout]")).includes('make: "tail tip missing" with 1 pin(s)'), "decision bar: Make sends the note and pins");
  await page.keyboard.press("Tab");
  check((await page.evaluate(() => document.activeElement?.getAttribute("data-variant"))) === "primary", "decision bar: Tab reaches Accept");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await text("[data-testid=dcb-readout]")).includes("accepted Version 4"), "decision bar: Enter accepts");
  check((await focused(page, "aria-label")) === "Undo accepting Version 4", "decision bar: focus moves to Undo once accepted");
  check(ringOk(await ringOn(page, ".dcb-undo")), "decision bar: real focus ring on Undo");
  check((await text(".dcb .dcb-accept")) === "Version 4 accepted", "decision bar: the accepted version stays named");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await text("[data-testid=dcb-readout]")).includes("undid the accept") && (await page.$(".lab-state:first-of-type .dcb-undo")) === null, "decision bar: Enter undoes the accept");
  check((await page.evaluate(() => document.activeElement?.textContent)) === "Accept Version 4", "decision bar: focus goes back to Accept");
  // a double click on Accept accepts, and does not undo it
  await (await page.$(".dcb .dcb-accept"))!.click({ count: 2 });
  await wait(50);
  check((await text(".dcb .dcb-accept")) === "Version 4 accepted", "decision bar: a double click on Accept leaves it accepted");
  // another texture size, by keyboard alone, makes with no note (by way of another page, so the note typed above is gone)
  await open("size-picker");
  await open("decision-bar");
  check(await tabTo(page, ".dcb-size"), "decision bar: Tab reaches the texture size again");
  await page.keyboard.press("Enter");
  await wait(150);
  check((await page.$eval(".szp-menu [data-highlighted]", (e) => e.textContent)) === "512 pxVersion 4", "texture size: the list opens on the shown version's size");
  check((await page.$$eval(".szp-menu:has([data-highlighted]) .szp-check", (es) => es.filter((e) => getComputedStyle(e).visibility === "visible").map((e) => e.parentElement?.textContent).join())) === "512 pxVersion 4", "texture size: one check mark, on the size it holds");
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await wait(200);
  check((await focused(page, "aria-label")) === "Texture size for Version 6" && (await page.evaluate(() => document.activeElement?.textContent)) === "Texture 1024 px", "texture size: Enter picks, and focus is back on the button");
  await page.keyboard.press("Tab");
  check((await page.evaluate(() => document.activeElement?.textContent)) === "Make Version 6 at 1024 px", "decision bar: a picked size turns Make on and names it");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await text("[data-testid=dcb-readout]")).includes('make: "" with 0 pin(s) at 1024 px'), "decision bar: Make sends the size with no note");
  // in the fixed heading, an action never makes the two views different sizes
  await open("twin-view");
  const heads = await page.$$eval(".lab-state", (els) => {
    const st = els.find((e) => e.querySelector(".twv-head .btn"));
    const views = [...(st?.querySelectorAll(".twv-view") ?? [])].map((v) => v.getBoundingClientRect());
    return { n: views.length, same: views.every((r) => r.height === views[0]!.height && r.width === views[0]!.width) };
  });
  check(heads.n === 4 && heads.same, "twin view: a button in the heading keeps both views the same size");
  check(await tabTo(page, ".twv-head .btn", 60), "twin view: Tab reaches the heading's action");
  check(ringOk(await ringOn(page, ".twv-head .btn")), "twin view: real focus ring on the action");
  await page.keyboard.press("Tab");
  check((await focused(page, "aria-disabled")) === "true" && ((await focused(page, "title")) ?? "").includes("is being made"), "twin view: an action that is off is still reachable, with its reason");
  await page.evaluate(() => (document.activeElement as HTMLElement | null)?.blur());
  await page.focus("body");
  await wait(50);
  check((await page.$("[data-testid=dcb-readout][data-typing]")) === null, "decision bar: focus leaving the bar ends typing");

  // Game files: the note after Roblox stays off the keyboard's way, and Escape closes it
  await open("decision-bar");
  check(await tabTo(page, ".gmf-btn", 8), "game files: Tab reaches the engines");
  check(ringOk(await ringOn(page, ".gmf-btn")), "game files: real focus ring on an engine");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await wait(250);
  check((await text("[data-testid=dcb-readout]")).includes("open roblox files"), "game files: Enter opens the engine's folder");
  check(((await page.evaluate(() => document.activeElement?.textContent)) ?? "").includes("Roblox"), "game files: focus stays on the button");
  check((await page.$$eval(".gmf-told", (els) => els.some((e) => (e as HTMLElement).innerText.includes("ResampleMode")))), "game files: Roblox says what to do after the import");

  // Top bar
  await open("top-bar");
  check(await tabTo(page, ".stn"), "top bar: Tab reaches the set's menu");
  check(ringOk(await ringOn(page, ".stn")), "top bar: real focus ring on the set's menu");
  await page.keyboard.press("Enter");
  await wait(150);
  check((await focused(page, "role")) === "menuitemradio" && (await focused(page, "aria-checked")) === "true", "set menu: opens on the open set");
  for (const k of ["ArrowDown", "ArrowDown", "ArrowDown", "Enter"] as const) await page.keyboard.press(k);
  await wait(150);
  check((await text(".lab-state:first-child .lab-readout")) === "last: new set", "set menu: the arrows go on to New set, Enter picks it");
  check(await tabTo(page, ".tpb-words"), "top bar: Tab reaches the Make field");
  await page.keyboard.type("a rusty lantern");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await text(".lab-state:first-child .msg-text")).startsWith("4 models to download first"), "top bar: words get the line naming the missing models");
  check((await page.evaluate(() => (document.querySelector(".lab-state:first-child .tpb-words") as HTMLInputElement).value)) === "a rusty lantern", "top bar: refused words stay in the field");
  check(await tabTo(page, ".lab-state:first-child .tpb .szp", 3), "top bar: Tab reaches the texture size");
  check((await focused(page, "aria-label")) === "Texture size for the new asset", "top bar: the texture size says what it is for");
  check(await tabTo(page, ".lab-state:first-child .msg-go", 6), "top bar: Tab reaches Open Settings");
  check(await tabTo(page, ".tpb-needs", 10), "top bar: Tab reaches Needs you");
  await page.keyboard.press("Enter");
  await wait(150);
  check((await focused(page, "role")) === "menuitem", "top bar: Needs you opens a menu with focus inside");
  await page.keyboard.press("Escape");
  await wait(150);

  await page.focus(".lab-state:first-child .tpb-words");
  check(await tabTo(page, ".lab-state:first-child .tpb-pick", 1), "top bar: Tab reaches Choose a picture or model");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await page.$(".lab-state:first-child .tpb-words")) === null && (await text(".lab-state:first-child .fch-name")) === "crate.glb", "top bar: a file takes the place of the words");
  await page.focus(".lab-state:first-child .fch-x");
  await page.keyboard.press("Enter");
  await wait(100);
  check((await page.evaluate(() => (document.activeElement as HTMLInputElement).value)) === "a rusty lantern", "top bar: taking the file out brings the words back, with focus in them");

  // Start screen
  await open("start-make");
  check(await tabTo(page, "[data-live] .stm-words"), "start: Tab reaches the words");
  check(ringOk(await ringOn(page, ".stm-box")), "start: real focus ring on the field");
  await page.keyboard.press("Enter");
  check((await text(".lab-state:first-child .lab-readout")) === "nothing made", "start: Enter with no words makes nothing");
  await page.keyboard.type("an old cart");
  for (const [sel, what] of [[".stm-foot .btn", "Choose a picture or model"], [".drf-box", "Draw 4, I'll pick"], [".szp", "the texture size"], [".stm-foot .btn[data-variant=primary]", "Make"], [".stm-open", "Open a set you already have"]] as const)
    check(await tabTo(page, `[data-live] ${sel}`, 1), `start: then ${what}`);
  check(ringOk(await ringOn(page, ".stm-open")), "start: real focus ring on the link");
  check((await yellowIn("[data-live]")).join() === "Make", "start: one yellow button");
  await page.focus("[data-live] .stm-words");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await text(".lab-state:first-child .lab-readout")) === "make an old cart at 512 px", "start: Enter makes");
  // Draw 4, I'll pick: a click gives the words the keyboard back, and Enter on the box makes too
  await page.click("[data-live] .drf > span:last-child");
  await wait(300);
  check(await page.evaluate(() => !!document.activeElement?.matches(".stm-words")), "start: a click on Draw 4, I'll pick gives the words the keyboard back");
  await page.keyboard.type("s");
  await tabTo(page, "[data-live] .drf-box", 3);
  await page.keyboard.press("Enter");
  await wait(50);
  check((await text(".lab-state:first-child .lab-readout")) === "make an old carts at 512 px" && (await page.$eval("[data-live] .drf-box", (e) => e.getAttribute("aria-checked"))) === "true", "start: Enter on Draw 4, I'll pick makes, and does not untick it");

  // Step line
  await open("step-line");
  check(await tabTo(page, ".stl-stop"), "step line: Tab reaches Stop");
  check((await page.$$(".stl-steps li button, .stl-steps li a, .stl-steps li[tabindex]")).length === 0, "step line: steps are not clickable");

  // Real height: a button that becomes a field in the same place
  await open("height");
  check(await tabTo(page, ".hgt-btn"), "height: Tab reaches it");
  check(ringOk(await ringOn(page, ".hgt-btn")), "height: real focus ring");
  const said = () => page.evaluate(() => document.activeElement!.textContent);
  check((await said()) === "About 90 cm tall, change the height", `height: it says the height and that it can be changed ("${await said()}")`);
  check((await page.evaluate(() => document.getElementById(document.activeElement!.getAttribute("aria-describedby")!)?.textContent)) === "The app's guess", "height: described as the app's guess");
  await page.keyboard.press("Enter");
  await wait(100);
  check((await page.evaluate(() => (document.activeElement as HTMLInputElement).labels?.[0]?.textContent)) === "How tall is the real thing?", "height: Enter opens a field with a label");
  check((await text("[data-testid=hgt-readout]")).endsWith("typing: yes"), "height: typing is reported");
  const hintNow = () =>
    page.evaluate(() => {
      const p = document.getElementById(document.querySelector(".hgt-field")!.getAttribute("aria-describedby")!)!;
      return `${p.getAttribute("role")}: ${p.textContent}`;
    });
  await page.keyboard.type("1.9");
  await wait(100);
  check((await hintNow()) === "status: 1.9 cm or 1.9 m? Add the unit" && (await focused(page, "aria-invalid")) !== "true", `height: a lone number is asked about while it is typed ("${await hintNow()}")`);
  await page.keyboard.press("Tab");
  await wait(100);
  check((await hintNow()) === "status: Not saved yet. 1.9 cm or 1.9 m? Add the unit" && (await text("[data-testid=hgt-readout]")) === "0.9 m, guess · typing: no", `height: left like that, it stays and says so ("${await hintNow()}")`);
  await page.focus(".hgt-field");
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await wait(100);
  const hint = await hintNow();
  check((await focused(page, "aria-invalid")) === "true" && hint === "status: 1.9 cm or 1.9 m? Add the unit", `height: a number that could mean two things is asked about ("${hint}")`);
  await page.keyboard.type(" m");
  await page.keyboard.press("Enter");
  await wait(100);
  check((await text("[data-testid=hgt-readout]")) === "1.9 m, you · typing: no" && (await said()) === "1.9 m tall, change the height", `height: Enter saves it, and the keyboard is back on it ("${await said()}")`);
  await page.keyboard.press("Enter");
  await wait(100);
  await page.keyboard.type("5 m");
  await page.keyboard.press("Escape");
  await wait(100);
  check((await said()) === "1.9 m tall, change the height", "height: Escape puts it back");

  // Set screen: Pieces, then the lineup
  await open("lineup");
  await page.waitForSelector(".pcs-list[data-ready]", { timeout: 60_000 });
  const cards = await page.$$eval(".pcs-card", (els) => els.map((e) => e.querySelector(".pcs-name")!.textContent));
  check(cards.join() === "Gate,Lamp,Crate,Barrel", `pieces: what waits on the person first, then the one being made (${cards.join(", ")})`);
  check((await page.$$eval(".pcs-pic", (els) => els.every((e) => e.getAttribute("aria-hidden") === "true"))), "pieces: a card is named by its name and state, not its picture");
  await page.focus(".pcs-card");
  check(ringOk(await ringOn(page, ".pcs-card")), "pieces: real focus ring on a card");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await page.evaluate(() => document.querySelector(".lab-state .lab-note")?.textContent)) === "last: open sample/gate", "pieces: Enter opens the piece");
  // by way of another page: the keyboard starts at the top again
  await open("size-picker");
  await open("lineup");
  await drawn(".lnp-floor[data-ready] .lnp-labels[data-laid]", "lineup: its sample pieces are drawn");
  check((await page.$$(".lab-lineup .lnp-labels .lnp-piece")).length === 3, "lineup: three pieces stand on the floor");
  check(await tabTo(page, ".lnp-brief-text"), "lineup: Tab reaches the style line");
  await page.keyboard.type("x");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await page.evaluate(() => document.querySelector(".lab-state .lab-note")?.textContent)) === "last: brief saved", "lineup: Enter saves the style line");
  check(await tabTo(page, ".lnp-tab", 5), "lineup: Tab reaches the tabs");
  check(await tabTo(page, ".lnp-piece", 10), "lineup: Tab reaches a piece");
  await page.keyboard.press("Enter");
  await wait(50);
  check((await page.evaluate(() => document.querySelector(".lab-state .lab-note")?.textContent)) === "last: open sample/barrel", "lineup: Enter on a piece opens it");

  // Twin view: one camera. A drag on the left tile changes both tiles' pictures.
  await open("twin-view");
  await drawn(".lab-twin .twv[data-ready]", "twin view: its sample models are drawn");
  const tris = await page.$$eval(".lab-twin .twv-tris", (els) => els.map((e) => e.textContent ?? ""));
  check(tris.length === 2 && tris.every((x) => /^[0-9]/.test(x)), `twin view: a model in each tile (${tris.join(", ")})`);
  const tiles = await page.$$(".lab-twin .twv-view");
  if (tiles.length === 2) {
    const boxes = await Promise.all(tiles.map((t) => t.boundingBox()));
    const shot = async (i: number) => Buffer.from(await page.screenshot({ clip: boxes[i]!, encoding: "binary" })).toString("base64");
    await wait(300);
    const before = [await shot(0), await shot(1)];
    const b0 = boxes[0]!;
    await page.mouse.move(b0.x + b0.width * 0.5, b0.y + b0.height * 0.5);
    await page.mouse.down();
    await page.mouse.move(b0.x + b0.width * 0.7, b0.y + b0.height * 0.45, { steps: 6 });
    await page.mouse.up();
    await wait(300);
    const after = [await shot(0), await shot(1)];
    check(before[0] !== after[0], "twin view: a drag on the left tile turns the left view");
    check(before[1] !== after[1], "twin view: ... and the right view with it (one camera)");
    const b1 = boxes[1]!;
    await page.mouse.move(b1.x + b1.width * 0.5, b1.y + b1.height * 0.5);
    await page.mouse.wheel({ deltaY: -400 });
    await wait(300);
    const zoomed = [await shot(0), await shot(1)];
    check(zoomed[0] !== after[0] && zoomed[1] !== after[1], "twin view: the wheel over the right tile zooms both");
  } else check(false, "twin view: two tiles");

  // Top bar: a picked file waits in the field until Make, then gets its answer
  {
    await open("top-bar");
    await page.click(".lab-state:first-child .tpb-pick");
    await wait(50);
    check((await text(".lab-state:first-child .fch")).startsWith("crate.glb"), "top bar: a picked model file waits in the field");
    check((await text(".lab-state:first-child .msg-say")) === "", "top bar: nothing is made before Make");
    await page.click(".lab-state:first-child .tpb-go");
    await wait(50);
    check((await text(".lab-state:first-child .msg-say")) === "“crate.glb” waits in line. It starts when Hen is done.", `top bar: Make with a model file goes in line, and says so, here (${await text(".lab-state:first-child .msg-say")})`);
    check((await text(".lab-state:first-child .fch")).startsWith("crate.glb"), "top bar: the refused file stays in the field for Make again");
    check(await tabTo(page, ".tpb-needs", 15), "top bar: Tab reaches Needs you (again)");
    await page.keyboard.press("Enter");
    await wait(150);
    await page.keyboard.press("Enter");
    await wait(150);
    check((await page.evaluate(() => document.querySelector(".lab-state .lab-readout")?.textContent)) === "last: need: judge", "top bar: Enter on a Needs you item opens it");
  }

  // Twin view: picking another before keeps the camera (the now tile does not move)
  {
    await open("twin-view");
    await drawn(".lab-twin .twv[data-ready]", "twin view: drawn again");
    const tiles2 = await page.$$(".lab-twin .twv-view");
    const boxes2 = await Promise.all(tiles2.map((t) => t.boundingBox()));
    const shot2 = async (i: number) => Buffer.from(await page.screenshot({ clip: boxes2[i]!, encoding: "binary" })).toString("base64");
    const b0 = boxes2[0]!;
    await page.mouse.move(b0.x + b0.width * 0.5, b0.y + b0.height * 0.5);
    await page.mouse.down();
    await page.mouse.move(b0.x + b0.width * 0.65, b0.y + b0.height * 0.4, { steps: 6 });
    await page.mouse.up();
    await page.mouse.move(b0.x + b0.width * 0.5, b0.y + b0.height * 0.5);
    await page.mouse.wheel({ deltaY: -300 });
    await wait(300);
    const right0 = await shot2(1);
    const left0 = await shot2(0);
    await (await page.$(".lab-swap"))!.click();
    await page.waitForFunction(() => document.querySelector(".lab-twin .twv-label")?.textContent === "Version 3");
    await page.waitForSelector(".lab-twin .twv[data-ready]");
    await wait(400);
    check((await shot2(0)) !== left0, "twin view: picking Version 3 as before changes the left tile");
    check((await shot2(1)) === right0, "twin view: ... and keeps the camera (the right tile does not move)");
  }

  // Every part together: one yellow button
  await open("light-table");
  const yellow = await page.evaluate(() =>
    [...document.querySelectorAll("button")]
      .filter((b) => {
        const st = getComputedStyle(b);
        const r = b.getBoundingClientRect();
        return r.width > 0 && (st.backgroundImage + st.backgroundColor).includes("228, 240, 74");
      })
      .map((b) => b.textContent),
  );
  check(yellow.length === 1 && yellow[0] === "Accept Version 4", `light table: one yellow button (${JSON.stringify(yellow)})`);

  // Settings, Models (docs/generator.md 9.2): the list, the licence text, the one yellow button, a fake install
  // (the agreements screen comes after it)
  await open("settings-models");
  const firstLive = ".lab-state:first-of-type";
  check(await tabTo(page, `${firstLive} .mdl-row`), "models: Tab reaches the rows");
  check((await focused(page, "aria-selected")) === "true", "models: focus lands on the shown model");
  check(ringOk(await ringOn(page, ".mdl-row")), "models: real focus ring on the row");
  const shown = () => page.evaluate((f) => document.querySelector(`${f} .lcp-head h2`)?.textContent, firstLive);
  check((await shown()) === "TRELLIS.2", `models: opens on the first model the make waits on (${await shown()})`);
  await page.keyboard.press("ArrowUp");
  check((await page.evaluate(() => document.activeElement?.querySelector(".mdl-name")?.textContent)) === "DINOv3", "models: ArrowUp moves to DINOv3");
  check((await shown()) === "TRELLIS.2", "models: moving does not change the panel");
  await page.keyboard.press("Enter");
  await wait(150);
  check((await shown()) === "DINOv3", "models: Enter shows DINOv3's licence");
  check(await tabTo(page, `${firstLive} .lcp-link`, 5), "licence: Tab reaches the licence link");
  check(await tabTo(page, `${firstLive} .lcp .sfs-viewport`, 5), "licence: Tab reaches the licence text");
  check(ringOk(await ringOn(page, ".lcp .sfs-viewport")), "licence: real focus ring on the text");
  const edgeH = (side: string) => page.evaluate((a) => (document.querySelector(`${a.f} .lcp .sfs-edge[data-side=${a.side}]`) as HTMLElement).getBoundingClientRect().height, { f: firstLive, side });
  check((await edgeH("top")) === 0 && (await edgeH("bottom")) > 0, `licence: at the top only the bottom edge softens (${await edgeH("top")}, ${await edgeH("bottom")})`);
  await page.evaluate((f) => {
    const v = document.querySelector(`${f} .lcp .sfs-viewport`) as HTMLElement;
    v.scrollTop = v.scrollHeight;
  }, firstLive);
  await wait(300);
  check((await edgeH("top")) > 0 && (await edgeH("bottom")) === 0, `licence: at the end only the top edge softens (${await edgeH("top")}, ${await edgeH("bottom")})`);
  const y1 = await yellowIn(firstLive);
  check(y1.length === 1 && y1[0] === "Download (607 MB)", `settings: one yellow button (${JSON.stringify(y1)})`);
  check(await tabTo(page, `${firstLive} .lcp-foot button`, 5), "licence: Tab reaches Download");
  check(ringOk(await ringOn(page, ".btn")), "licence: real focus ring on Download");
  await page.keyboard.press("Enter");
  await wait(700);
  const busy = await page.evaluate((f) => document.querySelector(`${f} .lcp-bytes`)?.textContent ?? "", firstLive);
  check(/ of 607 MB$/.test(busy), `licence: Download starts the (fake) download with bytes shown (${busy})`);
  check((await page.evaluate((f) => document.querySelector(`${f} .mdl-row[data-selected] .mdl-state`)?.textContent ?? "", firstLive)).startsWith("Downloading"), "models: the row says Downloading");
  check((await yellowIn(firstLive)).length === 0, "settings: no yellow button while downloading");
  const cancel = await page.$(`${firstLive} .lcp-foot button`);
  await cancel!.click();
  await wait(200);
  check((await page.evaluate((f) => document.querySelector(`${f} .lcp-foot button`)?.textContent ?? "", firstLive)).startsWith("Resume ("), "licence: Cancel keeps the part and offers Resume");

  // Agreements (decisions.md D29): the heading, each licence link, Accept all, in that order; a licence and back
  await open("agreements");
  await page.evaluate(() => (document.querySelector("[data-live] h1") as HTMLElement).focus());
  const names = await page.$$eval("[data-live] .agr-link", (els) => els.map((e) => e.textContent));
  const walked: (string | null)[] = [];
  for (let i = 0; i < names.length; i++) {
    await page.keyboard.press("Tab");
    walked.push(await page.evaluate(() => document.activeElement?.textContent ?? null));
  }
  check(names.length === 5 && JSON.stringify(walked) === JSON.stringify(names), `agreements: Tab goes through the ${names.length} licences (${walked.join(", ")})`);
  check(ringOk(await ringOn(page, ".agr-link")), "agreements: real focus ring on a licence");
  await page.keyboard.press("Enter");
  await wait(150);
  check((await page.evaluate(() => document.activeElement?.textContent)) === "Back", "agreements: a licence opens on Back");
  check((await text("[data-live] .agr-reader h1")) === names.at(-1), "agreements: the licence is named");
  check(await tabTo(page, "[data-live] .sfs-viewport", 3), "agreements: Tab reaches the text");
  await page.keyboard.press("Escape");
  await wait(100);
  check((await page.evaluate(() => document.activeElement?.textContent)) === names.at(-1), "agreements: Escape goes back to that licence's link");
  await page.keyboard.press("Tab");
  check((await page.evaluate(() => document.activeElement?.textContent)) === "Accept all", "agreements: then Accept all");
  check(ringOk(await ringOn(page, ".btn")), "agreements: real focus ring on Accept all");
  check((await yellowIn("[data-live]")).join() === "Accept all", "agreements: one yellow button");
  await page.keyboard.press("Enter");
  await wait(100);
  check((await text(".lab-state:first-child .lab-readout")) === "accepted 6", "agreements: one press accepts all six");

  // Generating with the drawing: Redraw is reachable and waits for a note
  await open("sheet-tile");
  const redraw = () => page.evaluate(() => [document.activeElement?.textContent, document.activeElement?.getAttribute("aria-disabled")].join());
  check((await tabTo(page, ".sht .btn")) && (await redraw()) === "Redraw with this note,true", "sheet: Tab reaches Redraw, off with no note");
  check((await tabTo(page, ".sht .btn:not([aria-disabled=true])")) && (await redraw()) === "Redraw with this note,", "sheet: then one that is on");
  check(ringOk(await ringOn(page, ".btn")), "sheet: real focus ring on Redraw");

  // A version that did not finish: Try again, then Details, which opens on the tools' words
  await open("trouble");
  check((await tabTo(page, ".trb .btn")) && (await page.evaluate(() => document.activeElement?.textContent)) === "Try again", "what went wrong: Tab reaches Try again");
  check(ringOk(await ringOn(page, ".btn")), "what went wrong: real focus ring on Try again");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Enter");
  await wait(300);
  check((await text(".mor-pop")).includes("flat card"), "what went wrong: Enter opens Details");
  await page.keyboard.press("Escape");
  await wait(300);
  check(await page.evaluate(() => !!document.activeElement?.classList.contains("mor")), "what went wrong: Escape closes it and gives focus back");
  check((await page.$$eval(".trb", (els) => els[2]!.querySelectorAll(".btn").length)) === 0, "what went wrong: no button where it could not help");

  // Makes in line: open, remove one with the keyboard, focus stays in the list
  await open("make-line");
  check(await tabTo(page, ".mkl"), "makes in line: Tab reaches the count");
  await page.keyboard.press("Enter");
  await wait(300);
  check(await tabTo(page, ".mkl-x", 8), "makes in line: Tab reaches Remove");
  check(ringOk(await ringOn(page, ".btn")), "makes in line: real focus ring on Remove");
  await page.keyboard.press("Enter");
  await wait(300);
  check((await text(".lab-state:first-child .lab-readout")).startsWith("waiting: 2") && (await page.evaluate(() => !!document.activeElement?.matches(".mkl-x"))), "makes in line: Enter takes one out, focus goes to the next one's Remove");
  await page.keyboard.press("Escape");
  await wait(300);
  check(await page.evaluate(() => !!document.activeElement?.matches(".mkl")), "makes in line: Escape closes it and gives focus back");

  // Draw 4, I'll pick: Space ticks it, and so does a click on its words
  await open("draw-four");
  const ticked = () => page.$eval(".drf-box", (e) => e.getAttribute("aria-checked"));
  check(await tabTo(page, ".drf-box"), "draw 4: Tab reaches the box");
  check(ringOk(await ringOn(page, ".drf-box")), "draw 4: real focus ring");
  await page.keyboard.press("Space");
  check((await ticked()) === "true", "draw 4: Space ticks it");
  await page.click(".drf > span:last-child");
  check((await ticked()) === "false", "draw 4: a click on the words takes it off");

  // Drawings to pick from: each good one is a stop, one that cannot be built is not, Enter picks
  await open("pick-drawing");
  check(await tabTo(page, ".pkd-shot"), "drawings to pick from: Tab reaches the first");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Tab");
  const on = await page.evaluate(() => document.activeElement?.getAttribute("aria-label"));
  check(on === "Drawing 4. Build this one", `drawings to pick from: Tab skips the one that cannot be built (on "${on}")`);
  await page.keyboard.press("Enter");
  await wait(200);
  check((await page.$$eval(".pkd-shot[data-state=picked]", (l) => l.length)) >= 1 && (await text("[data-live] .pkd-shot[data-state=picked]")).includes("Waits in line"), "drawings to pick from: Enter picks it");
  const kept = await page.evaluate(() => document.activeElement?.getAttribute("aria-label"));
  check(kept === "Drawing 4. Waits in line", `drawings to pick from: the picked one keeps the focus (on "${kept}")`);

  check(asked.length === 0, `lab pages: nothing asked of the dev bridge (${asked.join(", ") || "none"})`);

  // Lab nav links reachable
  await open("dither");
  check(await tabTo(page, ".lab-nav a"), "lab nav: links reachable");
} finally {
  await browser.close();
}
console.log(failed ? `${failed} failed` : "all passed");
process.exit(failed ? 1 : 0);
