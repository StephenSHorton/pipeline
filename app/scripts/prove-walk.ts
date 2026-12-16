// Walks the whole app once as a new person, in headless Chrome against the dev bridge (docs/decisions.md D30): the
// agreements, the first Make and its models, the wait, a note, two versions side by side, Accept, the game files, a second
// asset in line, and the set. Everything is pressed in the page; a stand-in plays the makes back (scripts/stand-in.ts).
//
//   bun scripts/prove-walk.ts BRIDGE VERSION_DIR NEW_SCRATCH_DIR OUT_DIR PORT [--window 1440x900]
//
// VERSION_DIR: a finished version with a drawing, a cut and game files (takes/<n>/). It is only read.
import { existsSync, mkdirSync, readdirSync, writeFileSync } from "node:fs";
import { join, resolve } from "node:path";
import puppeteer from "puppeteer-core";
import { standIn } from "./stand-in";

const [bridgeBin, version, scratch, out, port] = process.argv.slice(2);
const w = process.argv.indexOf("--window");
const [width, height] = (w >= 0 ? process.argv[w + 1]! : "1440x900").split("x").map(Number) as [number, number];
if (!bridgeBin || !version || !scratch || !out || !port || existsSync(scratch)) {
  console.error("usage: bun scripts/prove-walk.ts BRIDGE VERSION_DIR NEW_SCRATCH_DIR OUT_DIR PORT [--window WxH]");
  process.exit(2);
}
let code = 0;
const must = (ok: boolean, what: string) => {
  console.log(`${ok ? "ok  " : "FAIL"} ${what}`);
  if (!ok) code = 1;
};
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));
mkdirSync(out, { recursive: true });
const mac = await standIn(bridgeBin, resolve(version), resolve(scratch), Number(port));
const { base, sets, hold, flag, changeSettings, idle, until, call } = mac;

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
  const says = (sel: string, words: string) => page.waitForFunction((s, t) => [...document.querySelectorAll<HTMLElement>(s)].some((e) => e.innerText.replace(/\s+/g, " ").includes(t)), { timeout: 60_000 }, sel, words);
  const press = (words: string, inside = "body") =>
    page.evaluate((t, s) => {
      const b = [...document.querySelectorAll<HTMLElement>(`${s} button, ${s} [role=tab], ${s} [role^=menuitem]`)].find((e) => e.innerText.trim().startsWith(t) && e.checkVisibility());
      if (!b) throw new Error(`no button "${t}" in ${s}`);
      b.click();
    }, words, inside);
  let i = 0;
  const shot = async (name: string) => {
    const path = join(out, `${String(++i).padStart(2, "0")}-${name}-${width}.png`);
    await wait(500);
    await page.screenshot({ path: path as `${string}.png` });
    const c = await page.evaluate(() => ({
      over: document.documentElement.scrollWidth > innerWidth || document.documentElement.scrollHeight > innerHeight,
      cut: [...document.querySelectorAll<HTMLElement>(".btn, .gmf, .dcb-under, .tpb, .tpb-needs, .mkl, .stl-steps, .trb-say")].filter((e) => e.checkVisibility() && (e.scrollWidth > e.clientWidth + 1 || e.getBoundingClientRect().right > innerWidth)).map((e) => e.className),
      yellow: [...document.querySelectorAll("button")].filter((b) => b.checkVisibility({ visibilityProperty: true }) && (getComputedStyle(b).backgroundImage + getComputedStyle(b).backgroundColor).includes("228, 240, 74")).map((b) => b.textContent),
    }));
    must(!c.over && !c.cut.length && c.yellow.length <= 1, `shot ${path}: ${c.over ? "OVERFLOW" : "fits"}${c.cut.length ? `, cut off: ${c.cut.join(", ")}` : ""}, yellow: ${c.yellow.join(", ") || "none"}`);
  };
  const ready = () => page.waitForSelector(".twv[data-ready]", { timeout: 60_000 });
  const pictures = () => page.waitForFunction(() => !document.querySelector(".vcol") || document.querySelector(".vcol[data-ready]"), { timeout: 60_000 });

  // 1. the agreements, then one field
  await page.goto(`${base}/#/`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".agr .btn[data-variant=primary]");
  must((await page.$(".stm-words, .tpb-words")) === null || !(await page.$eval(".stm-words, .tpb-words", (e) => e.checkVisibility({ visibilityProperty: true }))), "nothing of the app is there before Accept all");
  await shot("agreements");
  await press("Accept all");
  await page.waitForSelector(".stm-words");
  await shot("start");

  // 2. words, Make; the models it needs, in Settings
  await page.keyboard.type("an old wooden milk churn cart");
  await press("Make");
  await says(".stm-say", "to download first");
  await shot("models-needed");
  await press("Open Settings");
  await page.waitForSelector(".lcp");
  await shot("settings");
  for (let k = 0; k < 8; k++) {
    if (await page.$eval(".msg-say", (e) => (e as HTMLElement).innerText.includes("Models ready")).catch(() => false)) break;
    const b = await page.$(".lcp .btn[data-variant=primary]:not([disabled])");
    if (b) {
      console.log(`     ${await text(".lcp .btn[data-variant=primary]")}`);
      await b.click();
    } else await page.evaluate(() => [...document.querySelectorAll<HTMLElement>(".mdl [role=option]")].find((e) => e.innerText.includes("Not downloaded"))?.click());
    await wait(500);
  }
  await says(".msg-say", "Models ready");
  hold("drawing");
  await shot("models-ready");
  await press("Make again");

  // 3. the wait
  await says(".sht", "Drawing four views");
  const set = join(sets, readdirSync(sets)[0]!);
  must((await text(".stn")) === "My set" && set.endsWith("My set"), `its set is made: "${await text(".stn")}"`);
  must((await text(".dcb-files")) === "Game files are written when the version finishes", `the bar: "${await text(".dcb-files")}"`);
  await shot("drawing");
  hold("unwrap");
  await says(".twv-title", "not painted yet");
  await ready();
  await shot("not-painted-yet");
  hold(null);
  await idle();
  await says(".gmf", "Accept puts it in My set");
  await ready();
  await pictures();
  await shot("first-version");

  // 4. a note, a second version, side by side
  await changeSettings({ note_agent: `cat > /dev/null; echo '{"settings_change": [{"path": "faces", "to": 2000, "reason": "The spokes need more triangles to read as round"}]}'`, note_agent_name: "Claude Code" });
  await page.type(".dcb-note", "The wheels should be rounder");
  await press("Make Version 2 from this note");
  await says(".chl", "The wheels should be rounder");
  await idle();
  await page.waitForFunction(() => document.querySelector(".twv-title + *") !== undefined && !document.querySelector(".stl"));
  await says(".gmf", "Accept puts it in My set");
  await ready();
  await pictures();
  must((await text(".chl")).includes("You asked: “The wheels should be rounder”"), `what changed: "${await text(".chl")}"`);
  await shot("two-versions");

  // 5. Accept, and the game files
  await page.click(".dcb-accept");
  await says(".gmf", "In My set");
  must((await text(".tpb-count")) === "0" || (await page.waitForFunction(() => document.querySelector(".tpb-count")?.textContent === "0").then(() => true)), "nothing waits on the person any more");
  await shot("accepted");
  await page.setRequestInterception(true);
  page.on("request", (r) => void (r.url().endsWith("/api/open_files") ? r.respond({ contentType: "application/json", body: JSON.stringify({ folder: "x", opened: true }) }) : r.continue())); // as the app's window answers
  await press("Roblox", ".gmf");
  await says(".gmf-told", "ResampleMode");
  await shot("roblox-files");
  await page.keyboard.press("Escape");
  // an older version says which one is in the set
  await press("Undo");
  await says(".gmf", "Accept puts it in");
  await page.click(".dcb-accept");
  await says(".gmf", "In My set");

  // 6. a second and a third asset: one is made, one waits; the first fails
  flag("flat", true);
  hold("generate");
  await page.type(".tpb-words", "an old farm gate");
  await press("Make new");
  await says(".twv-title", "The drawing it is made from");
  await page.type(".tpb-words", "a white hen");
  await press("Make new");
  await says(".msg-say", "waits in line");
  await says(".mkl", "1 waiting");
  await shot("one-waits");
  await page.click(".stn");
  await page.waitForSelector(".stn-menu");
  await press("My set", ".stn-menu");
  await page.waitForSelector(".pcs-list[data-ready]");
  must((await text(".pcs-card")) === "An old farm gate Making · building in 3d" || (await text(".pcs-card")).includes("Making"), `the set while it makes: "${await text(".pcs-list")}"`);
  await shot("set-while-making");
  hold(null);
  await until("the gate to fail", async () => ((await call("making")) as { name: string } | null)?.name !== "an-old-farm-gate");
  flag("flat", false);
  await idle();
  await says(".pcs-words", "Version 1 failed");
  await says(".pcs-words", "Ready to judge");
  await page.waitForSelector(".pcs-list[data-ready]");
  must((await text(".msg-say")) === "", `no old message is left: "${await text(".msg-say")}"`);
  await shot("set");
  await page.click(".tpb-needs");
  await page.waitForSelector(".tpb-needs-menu");
  console.log(`     Needs you: ${await text(".tpb-needs-menu")}`);
  await shot("needs-you");
  await page.keyboard.press("Escape");
  await wait(250);
  await page.evaluate(() => [...document.querySelectorAll<HTMLElement>(".pcs-card")].find((e) => e.innerText.includes("An old farm gate"))!.click());
  await says(".trb", "came out flat");
  await shot("failed");
  await press("Try again", ".trb");
  await says(".twv-title", "Version 2");
  await idle();
  await says(".gmf", "Accept puts it in My set");
  await ready();
  await page.click(".dcb-accept");
  await says(".gmf", "In My set");
  await page.click(".stn");
  await page.waitForSelector(".stn-menu");
  await press("My set", ".stn-menu");
  await page.waitForSelector(".pcs-list[data-ready]");
  await press("Lineup", ".lnp-tablist");
  await page.waitForSelector(".lnp-floor[data-ready]", { timeout: 60_000 });
  await shot("lineup");

  // 7. opened again: where the person was
  await page.goto("about:blank");
  await page.goto(`${base}/#/`, { waitUntil: "domcontentloaded" });
  await page.waitForSelector(".dcb, .ssc");
  console.log(`     opened again: ${decodeURIComponent(new URL(page.url()).hash).split("/").slice(-2).join("/")}`);
  writeFileSync(join(scratch, "done"), "");
} catch (e) {
  must(false, `stopped: ${e}`);
  await (await browser.pages()).at(-1)?.screenshot({ path: join(out, `stopped-${width}.png`) as `${string}.png` });
} finally {
  await browser.close();
  await mac.close();
}
process.exit(code);
